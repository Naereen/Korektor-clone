"""Build an individual Typst PDF from a Korektor SQLite project."""

import json
import math
import os
import re
import shutil
import sqlite3
import subprocess
import tempfile
from contextlib import closing
from pathlib import Path
from typing import Any

import matplotlib
import typst

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from correct_ai import corrector_summary
from correct_ai.database import begin_immediate, commit_transaction, get_db, rollback_transaction
from correct_ai.image_processing import is_valid_question_box
from correct_ai.llm_providers import ask_llm

TEMPLATE_PATH = Path(__file__).resolve().parent / "templates" / "student_report.typ"
_QUESTION_HEADING = re.compile(r"(?m)^\s*(?:[-*+]\s+)?\*\*(Q[\w.-]+)\.\*\*\s*")
_SUBJECT_MARKER = re.compile(r"\(--(Q[\w.-]+)\)")
_ATX_HEADING = re.compile(r"(?m)^(#{1,6})[ \t]+(.+?)\s*$")

def my_float(f: str) -> float:
    """Convert a string to float, returning 0.0 for empty strings."""
    if f == "":
        return 0.0
    else:
        return float(f)


def _sections(content: str, pattern: re.Pattern[str]) -> dict[str, str]:
    """Map question markers to their preceding subject or following key text."""
    matches = list(pattern.finditer(content))
    if pattern is _SUBJECT_MARKER:
        return {
            match.group(1): content[
                matches[index - 1].end() if index else 0 : match.start()
            ].strip()
            for index, match in enumerate(matches)
        }
    return {
        match.group(1): content[
            match.end() : matches[index + 1].start() if index + 1 < len(matches) else len(content)
        ].strip()
        for index, match in enumerate(matches)
    }


def _section_titles(content: str, pattern: re.Pattern[str]) -> dict[str, list[str]]:
    """Map questions to level-two-or-lower headings that introduce them."""
    question_matches = list(_QUESTION_HEADING.finditer(content))
    if pattern is _SUBJECT_MARKER and not question_matches:
        question_matches = list(pattern.finditer(content))

    titles: dict[str, list[str]] = {}
    for heading in _ATX_HEADING.finditer(content):
        if len(heading.group(1)) < 2:
            continue
        following_question = next(
            (
                question
                for question in question_matches
                if question.start() >= heading.end()
            ),
            None,
        )
        if following_question is None:
            continue
        question = following_question.group(1)
        title = heading.group(2).strip()
        if title not in titles.setdefault(question, []):
            titles[question].append(title)
    return titles


def _strip_section_markers(content: str) -> str:
    """Remove headings and a leading question label from panel content."""
    without_headings = _ATX_HEADING.sub("", content)
    return _QUESTION_HEADING.sub("", without_headings, count=1).strip()


def _strip_repeated_statement(answer: str, statement: str) -> str:
    """Remove a repeated Markdown statement at the start of an answer key."""
    if not statement:
        return answer
    compact_statement = "".join(statement.split())
    source_index = 0
    for character in compact_statement:
        while source_index < len(answer) and answer[source_index].isspace():
            source_index += 1
        if source_index == len(answer) or answer[source_index] != character:
            return answer
        source_index += 1
    remainder = answer[source_index:]
    if remainder and not remainder[0].isspace():
        return answer
    return remainder.lstrip()


def _score(value: Any, total: float) -> str:
    """Format a score against the complete rubric without rounding away points."""
    return f"{my_float(value):g} / {total:g}" if value is not None else "Non notée"


def _report_text(value: Any) -> str:
    """Normalize optional report text before JSON serialization."""
    return "" if value is None else str(value)


def _score_out_of_20(value: Any, total: float) -> str:
    """Normalize a score to 20 while preserving unavailable grades."""
    if value is None or total <= 0:
        return "Non disponible"
    return f"{my_float(value) / total * 20:.2f} / 20"


def _transform_score(score: Any, alpha: float, beta: float, gamma: float) -> float | None:
    """Transform a /20 score and clamp it to the 0–20 interval."""
    if score is None:
        return None
    try:
        raw = my_float(score)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(raw):
        return None
    raw = max(0.0, min(20.0, raw))
    transformed = alpha * (raw ** gamma) + beta
    return max(0.0, min(20.0, transformed))


def _markdown_to_typst(
    content: str,
    *,
    allow_raw_typst: bool = True,
    project_dir: Path | None = None,
    work_dir: Path | None = None,
) -> str:
    """Convert Markdown and embedded LaTeX fragments to Typst markup with Pandoc."""
    try:
        result = subprocess.run(
            [
                "pandoc",
                "--from=markdown+raw_tex" + ("" if allow_raw_typst else "-raw_attribute"),
                "--to=typst",
                f"--lua-filter={TEMPLATE_PATH.parent / 'latex_to_typst.lua'}",
            ],
            input=content,
            text=True,
            capture_output=True,
            check=True,
        )
    except FileNotFoundError as error:
        raise RuntimeError("Pandoc est requis pour convertir le Markdown du rapport") from error
    except subprocess.CalledProcessError as error:
        detail = error.stderr.strip() or "erreur inconnue"
        raise RuntimeError(f"Conversion Markdown vers Typst impossible : {detail}") from error
    converted = result.stdout.strip()

    # Pandoc 3 serializes some common mathematical operators as Typst
    # identifiers (eq, plus, gt.eq). Typst can render those as ordinary words;
    # replace them inside inline math spans with their actual operators.
    operators = {
        "gt.eq": ">=",
        "lt.eq": "<=",
        "neq": "!=",
        "eq": "=",
        "plus": "+",
        "minus": "-",
        "times": "*",
    }
    inline_math = re.compile(r"(?<!\$)\$([^$\n]+)\$(?!\$)")

    def normalize_math(match: re.Match[str]) -> str:
        expression = match.group(1)
        for operator, symbol in operators.items():
            expression = re.sub(rf"\b{re.escape(operator)}\b", symbol, expression)
        return f"${expression}$"

    converted = inline_math.sub(normalize_math, converted)

    # Pandoc may serialize emphasis immediately followed by parentheses as
    # "#emph[header](s)". In Typst, the parentheses then become a call on the
    # rendered content. Insert a space so "(s)" remains literal prose.
    converted = re.sub(
        r"(#(?:emph|strong|underline)\[[^\]]*\]);?(\()",
        r"\1 \2",
        converted,
    )

    if project_dir is not None and work_dir is not None:
        def copy_markdown_image(match: re.Match[str]) -> str:
            prefix = match.group(1)
            filename = match.group(2)
            suffix = match.group(3)
            try:
                source = (project_dir / filename).resolve()
                if not source.is_relative_to(project_dir.resolve()) or not source.is_file():
                    return ""
                destination = work_dir / source.name
                shutil.copyfile(source, destination)
            except (OSError, RuntimeError, ValueError):
                return ""
            return f'{prefix}image("{source.name}"{suffix})'

        converted = re.sub(
            r'(#?)\bimage\("([^"]+)"((?:,\s*[^)]*)?)\)',
            copy_markdown_image,
            converted,
        )

    return converted


def _image_path(project_dir: Path, crop_path: str | None, work_dir: Path, index: int) -> str:
    """Copy an existing in-project crop into Typst's isolated working directory."""
    if not crop_path:
        return ""
    try:
        source = (project_dir / crop_path).resolve()
        if not source.is_relative_to(project_dir) or not source.is_file():
            return ""
        destination = work_dir / f"question-{index}{source.suffix.lower()}"
        shutil.copyfile(source, destination)
    except (OSError, RuntimeError, ValueError):
        return ""
    return destination.name


def _has_usable_crop_metadata(value: str | None) -> bool:
    """Accept valid Qwen boxes and explicitly generated fallback crops."""
    try:
        boxes = json.loads(value or "[]")
    except (json.JSONDecodeError, TypeError):
        return False
    return isinstance(boxes, list) and any(
        isinstance(box, dict)
        and (is_valid_question_box(box.get("bbox_2d")) or box.get("fallback") is True)
        for box in boxes
    )


def _export_student_typst_source(
    project_dir: Path,
    copie_id: int,
    work_dir: Path,
    data: dict[str, Any],
) -> Path:
    """Save a standalone Typst source tree for manual recompilation."""
    export_dir = project_dir / "rapports_typst" / f"copie_{copie_id:02d}"
    export_dir.mkdir(parents=True, exist_ok=True)

    data_filename = f"data_copie_{copie_id:02d}.json"
    (export_dir / data_filename).write_text(
        json.dumps(data, ensure_ascii=False),
        encoding="utf-8",
    )

    template = TEMPLATE_PATH.read_text(encoding="utf-8")
    template = template.replace(
        '#let data-path = sys.inputs.at("report-data-path", default: none)\n'
        "#let data = if data-path == none { default-data } else { json(data-path) }",
        f'#let data-path = "{data_filename}"\n#let data = json(data-path)',
        1,
    )
    (export_dir / "student_report.typ").write_text(template, encoding="utf-8")

    vendor_src = TEMPLATE_PATH.parent / "vendor"
    if vendor_src.is_dir():
        shutil.copytree(vendor_src, export_dir / "vendor", dirs_exist_ok=True)
    for extension in ("*.png", "*.jpg", "*.jpeg", "*.svg", "*.webp"):
        for source in work_dir.glob(extension):
            shutil.copyfile(source, export_dir / source.name)
    return export_dir


def _performance_chart_path(
    rubric: list[sqlite3.Row],
    work_dir: Path,
    alpha: float,
    beta: float,
    gamma: float,
) -> str:
    """Create a compact rubric-versus-score bar chart for the student report."""
    labels = [str(row["question"]) for row in rubric]
    maximums = [my_float(row["points"] or 0) for row in rubric]
    scores = []
    for row in rubric:
        raw_grade = row["note_prof"] if row["validee_par_prof"] else row["note_llm"]
        if raw_grade is None:
            scores.append(0.0)
            continue
        maximum = my_float(row["points"] or 0)
        raw_score20 = my_float(raw_grade) / maximum * 20 if maximum > 0 else 0.0
        transformed_score20 = _transform_score(raw_score20, alpha, beta, gamma)
        scores.append(
            transformed_score20 / 20 * maximum
            if transformed_score20 is not None
            else 0.0
        )
    if not labels:
        return ""

    fig, ax = plt.subplots(figsize=(max(6, 0.55 * len(labels)), 3.2))
    x = np.arange(len(labels))
    width = 0.36
    ax.bar(x - width / 2, maximums, width, label="Barème", color="#1769aa")
    ax.bar(x + width / 2, scores, width, label="Points obtenus", color="#72be8f")
    ax.set_xticks(x, labels, rotation=45, ha="right")
    ax.set_ylabel("Points")
    ax.set_ylim(bottom=0)
    ax.grid(axis="y", alpha=0.22)
    ax.legend(loc="upper center", ncol=2, frameon=False)
    fig.tight_layout()
    path = work_dir / "performance-chart.png"
    fig.savefig(path, dpi=150, bbox_inches="tight")
    plt.close(fig)
    return path.name


def _student_general_appreciation(database_path: Path, copie_id: int, provider=None) -> str:
    """Return a saved or newly generated general appreciation for a copy."""
    key = f"copie:{copie_id}"
    project_dir = database_path.parent
    with closing(get_db(str(project_dir))) as db:
        inputs = corrector_summary.student_appreciation_inputs(db, copie_id)
        fingerprint = corrector_summary.fingerprint(inputs)
        saved = db.execute(
            "SELECT empreinte, contenu FROM resumes_correcteur WHERE cle = ?", (key,)
        ).fetchone()
        if saved and saved["empreinte"] == fingerprint:
            return str(saved["contenu"]).strip()

    if provider is None:
        return "Appréciation générale non générée."

    try:
        feedback = ask_llm(
            provider,
            corrector_summary.student_appreciation_prompt(inputs),
            system_prompt="Tu es un enseignant qui rédige un bilan pédagogique précis et bienveillant.",
            thinking=False,
        )
    except Exception:
        return "Appréciation générale non disponible : le fournisseur LLM n’a pas répondu."
    if not isinstance(feedback, str) or not feedback.strip():
        return "Appréciation générale non disponible : réponse LLM vide."

    with closing(get_db(str(project_dir))) as db:
        begin_immediate(db)
        try:
            db.execute(
                """INSERT INTO resumes_correcteur (cle, empreinte, contenu, date_generation)
                   VALUES (?, ?, ?, CURRENT_TIMESTAMP)
                   ON CONFLICT(cle) DO UPDATE SET empreinte = excluded.empreinte,
                   contenu = excluded.contenu, date_generation = CURRENT_TIMESTAMP""",
                (key, fingerprint, feedback.strip()),
            )
            commit_transaction(db)
        except BaseException:
            rollback_transaction(db)
            raise
    return feedback.strip()


def generate_student_pdf(
    copie_id: int,
    db_path: str,
    output_pdf_path: str,
    provider=None,
    report_mode="long",
    alpha=1.0,
    beta=0.0,
    gamma=1.0,
) -> str:
    """Compile a student's illustrated feedback PDF and return its output path.

    Scores use the teacher's validated mark when available, otherwise the AI
    mark. The promotion mean includes copies with at least one graded question.
    Relative output paths are interpreted from the project directory.

    Raises:
        FileNotFoundError: The database or requested copy does not exist.
        RuntimeError: Typst cannot compile the report.
    """
    database_path = Path(db_path).resolve(strict=True)
    project_dir = database_path.parent
    output = Path(output_pdf_path)
    if not output.is_absolute():
        output = project_dir / output
    output = output.resolve()

    with closing(get_db(str(project_dir))) as db:
        student = db.execute(
            "SELECT id, nom, prenom FROM copies WHERE id = ?", (copie_id,)
        ).fetchone()
        if student is None:
            raise FileNotFoundError(f"Copie {copie_id} introuvable dans {database_path}")

        rubric = db.execute(
            """SELECT b.id, b.question, b.texte_question, b.reponse_attendue, b.points,
                      c.commentaire_llm, c.commentaire_prof, c.validee_par_prof,
                      c.note_llm, c.note_prof, c.crop_image_path, c.bounding_boxes
               FROM bareme b LEFT JOIN corrections c
                 ON c.bareme_id = b.id AND c.copie_id = ? ORDER BY b.id""",
            (copie_id,),
        ).fetchall()
        max_points = sum(my_float(row["points"]) for row in rubric)
        subject_row = db.execute("SELECT contenu FROM sujet LIMIT 1").fetchone()
        answer_row = db.execute("SELECT contenu FROM corrige LIMIT 1").fetchone()
        subject = _report_text(subject_row[0] if subject_row else "")
        answer_key = _report_text(answer_row[0] if answer_row else "")
        totals = db.execute(
            """SELECT SUM(CASE WHEN validee_par_prof = 1 THEN note_prof ELSE note_llm END) AS total
               FROM corrections GROUP BY copie_id
               HAVING COUNT(CASE WHEN validee_par_prof = 1 THEN note_prof ELSE note_llm END) > 0"""
        ).fetchall()
        averages = [my_float(row["total"]) for row in totals]

    raw_subject_sections = _sections(subject, _SUBJECT_MARKER)
    raw_answer_sections = _sections(answer_key, _QUESTION_HEADING)
    subject_titles = _section_titles(subject, _SUBJECT_MARKER)
    answer_titles = _section_titles(answer_key, _QUESTION_HEADING)
    subject_sections = {
        question: _strip_section_markers(section)
        for question, section in raw_subject_sections.items()
    }
    answer_sections = {
        question: _strip_section_markers(section)
        for question, section in raw_answer_sections.items()
    }

    raw_scores = [
        my_float(row["note_prof"] if row["validee_par_prof"] else row["note_llm"])
        for row in rubric
        if (row["note_prof"] if row["validee_par_prof"] else row["note_llm"]) is not None
    ]
    total_score = sum(raw_scores) if raw_scores else None
    raw_total_score20 = (
        total_score / max_points * 20
        if total_score is not None and max_points > 0
        else None
    )
    transformed_total_score20 = (
        _transform_score(total_score / max_points * 20, alpha, beta, gamma)
        if total_score is not None and max_points > 0
        else None
    )
    with tempfile.TemporaryDirectory(prefix=".student-report-", dir=TEMPLATE_PATH.parent) as temp:
        work_dir = Path(temp)
        shutil.copyfile(TEMPLATE_PATH, work_dir / TEMPLATE_PATH.name)
        shutil.copytree(TEMPLATE_PATH.parent / "vendor", work_dir / "vendor")
        performance_chart = _performance_chart_path(rubric, work_dir, alpha, beta, gamma)
        general_appreciation = _student_general_appreciation(database_path, copie_id, provider)
        questions = []
        for index, row in enumerate(rubric, start=1):
            grade = row["note_prof"] if row["validee_par_prof"] else row["note_llm"]
            comment = row["commentaire_prof"] if row["validee_par_prof"] else row["commentaire_llm"]
            maximum = my_float(row["points"] or 0)
            statement = _strip_section_markers(
                row["texte_question"]
                or subject_sections.get(row["question"])
                or "Énoncé indisponible."
            )
            answer = _strip_section_markers(
                answer_sections.get(row["question"])
                or row["reponse_attendue"]
                or "Corrigé indisponible."
            )
            answer = _strip_repeated_statement(answer, statement)
            if not answer:
                answer = "Corrigé indisponible."
            questions.append(
                {
                    "titre": _report_text(row["question"]),
                    "section_titles": [
                        _markdown_to_typst(
                            _report_text(title),
                            project_dir=project_dir,
                            work_dir=work_dir,
                        )
                        for title in (
                            subject_titles.get(row["question"])
                            or answer_titles.get(row["question"])
                            or []
                        )
                    ],
                    "enonce": _markdown_to_typst(
                        _report_text(statement),
                        project_dir=project_dir,
                        work_dir=work_dir,
                    ),
                    "corrige": _markdown_to_typst(
                        _report_text(answer),
                        project_dir=project_dir,
                        work_dir=work_dir,
                    ),
                    "appreciation": (
                        _markdown_to_typst(
                            _report_text(comment),
                            allow_raw_typst=False,
                            project_dir=project_dir,
                            work_dir=work_dir,
                        )
                        if comment
                        else "Aucune appréciation."
                    ),
                    "appreciation_markdown": _report_text(comment) if comment else "Aucune appréciation.",
                    "note": _score(grade, maximum) if maximum > 0 else "Non notée",
                    "crop_image_path": "" if report_mode == "short" else _image_path(
                        project_dir,
                        (
                            row["crop_image_path"]
                            if _has_usable_crop_metadata(row["bounding_boxes"])
                            else None
                        ),
                        work_dir,
                        index,
                    ),
                }
            )

        data = {
            "copie_id": str(copie_id),
            "nom": _report_text(student["nom"]) or "Non renseigné",
            "prenom": _report_text(student["prenom"]) or "Non renseigné",
            "note_globale": (
                f"{total_score:.2f} / {max_points:g}"
                if total_score is not None
                else "Non notée"
            ),
            "moyenne_promotion": (
                f"{sum(averages) / len(averages):.2f} / {max_points:g}"
                if averages and max_points > 0
                else "Non disponible"
            ),
            "note_sur_20": (
                f"{raw_total_score20:.2f} / 20"
                if raw_total_score20 is not None
                else "Non disponible"
            ),
            "moyenne_sur_20": (
                f"{(sum(averages) / len(averages)) / max_points * 20:.2f} / 20"
                if averages and max_points > 0
                else "Non disponible"
            ),
            "note_sur_20_brute": (
                f"{raw_total_score20:.2f} / 20"
                if raw_total_score20 is not None
                else "Non disponible"
            ),
            "note_sur_20_transformee": (
                f"{transformed_total_score20:.2f} / 20"
                if transformed_total_score20 is not None
                else "Non disponible"
            ),
            "moyenne_sur_20_brute": (
                f"{(sum(averages) / len(averages)) / max_points * 20:.2f} / 20"
                if averages and max_points > 0
                else "Non disponible"
            ),
            "moyenne_sur_20_transformee": (
                f"{_transform_score((sum(averages) / len(averages)) / max_points * 20, alpha, beta, gamma):.2f} / 20"
                if averages and max_points > 0
                else "Non disponible"
            ),
            "titre": next(
                (
                    _report_text(line.lstrip("# ").strip())
                    for line in subject.splitlines()
                    if line.startswith("# ")
                ),
                "Correction de copie",
            ),
            "performance_chart_path": performance_chart,
            "report_mode": report_mode,
            "appreciation_generale": _markdown_to_typst(
                general_appreciation,
                allow_raw_typst=False,
                project_dir=project_dir,
                work_dir=work_dir,
            ),
            "appreciation_generale_markdown": _report_text(general_appreciation),
            "questions": questions,
        }
        serialized_data = json.dumps(data, ensure_ascii=False)
        (work_dir / "data.json").write_text(serialized_data, encoding="utf-8")

        # Copier le dossier vendor/ dans le répertoire temporaire work_dir
        vendor_src = TEMPLATE_PATH.parent / "vendor"
        if vendor_src.exists():
            print(f"Copying vendor directory from {vendor_src} to {work_dir / 'vendor'}")
            shutil.copytree(vendor_src, work_dir / "vendor", dirs_exist_ok=True)

        try:
            compiled_pdf = typst.compile(
                str(work_dir / TEMPLATE_PATH.name),
                root=str(work_dir),
                sys_inputs={"report-data-path": "data.json"},
            )
        except typst.TypstError as error:
            raise RuntimeError(f"Compilation Typst impossible : {error}") from error

        _export_student_typst_source(project_dir, copie_id, work_dir, data)

        output.parent.mkdir(parents=True, exist_ok=True)
        staging_path = None
        try:
            with tempfile.NamedTemporaryFile(
                dir=output.parent, suffix=".pdf", delete=False
            ) as staging:
                staging_path = Path(staging.name)
                staging.write(compiled_pdf)
            os.replace(staging_path, output)
        finally:
            if staging_path is not None:
                staging_path.unlink(missing_ok=True)
    return str(output)
