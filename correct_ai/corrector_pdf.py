"""Compile a class-summary PDF from the current corrector snapshot."""

import json
import os
import shutil
import tempfile
from contextlib import closing
from pathlib import Path

import matplotlib
import typst

matplotlib.use("Agg")
import sqlite3

import matplotlib.pyplot as plt
import numpy as np

from correct_ai.database import get_db
from correct_ai.pdf_builder import _markdown_to_typst

TEMPLATE_PATH = Path(__file__).resolve().parent / "templates" / "corrector_report.typ"


def _number(value):
    if value is None:
        return "—"
    if value == "":
        value = 0
    value = round(float(value), 2)
    return f"{value}".rstrip("0").rstrip(".").replace(".", ",")


def _summary_text(item, missing):
    if item["resume"]:
        return item["resume"]
    return "Synthèse périmée : génération à relancer." if item["perime"] else missing


def _rich_summary_text(item, missing):
    text = _summary_text(item, missing)
    return _markdown_to_typst(text, allow_raw_typst=False)


def _export_corrector_typst_source(
    project_dir: Path,
    work_dir: Path,
    data: dict,
) -> Path:
    """Save a standalone Typst source tree for manual recompilation."""
    export_dir = project_dir / "rapports_typst" / "synthese"
    export_dir.mkdir(parents=True, exist_ok=True)

    data_filename = "data_synthese.json"
    (export_dir / data_filename).write_text(
        json.dumps(data, ensure_ascii=False),
        encoding="utf-8",
    )

    template = TEMPLATE_PATH.read_text(encoding="utf-8")
    template = template.replace(
        '#let data = json(sys.inputs.at("report-data-path"))',
        f'#let data = json("{data_filename}")',
        1,
    )
    (export_dir / "corrector_report.typ").write_text(template, encoding="utf-8")

    for extension in ("*.png", "*.jpg", "*.jpeg", "*.svg", "*.webp"):
        for source in work_dir.glob(extension):
            shutil.copyfile(source, export_dir / source.name)
    return export_dir


def _generate_bilan_graphs(project_dir):
    """Generate the class charts used by the Bilan and save them as PNG."""
    project_dir = Path(project_dir)
    output_dir = project_dir / "graphiques_notes"
    output_dir.mkdir(parents=True, exist_ok=True)
    db_path = project_dir / "korektor.db"
    if not db_path.is_file():
        return []

    with closing(get_db(str(project_dir))) as db:
        rubric = db.execute("SELECT id, question, points FROM bareme ORDER BY id").fetchall()
        copies = db.execute("SELECT id, nom, prenom FROM copies ORDER BY id").fetchall()
        correction_rows = db.execute("""SELECT c.copie_id, c.bareme_id,
                      CASE WHEN c.validee_par_prof THEN c.note_prof ELSE c.note_llm END AS note
               FROM corrections c
               ORDER BY c.copie_id, c.bareme_id""").fetchall()
        max_points = sum(float(row["points"]) for row in rubric)

    copy_totals = {}
    question_notes = {row["id"]: [] for row in rubric}
    question_values = {}
    for row in correction_rows:
        if row["note"] is None:
            continue
        copy_totals[row["copie_id"]] = copy_totals.get(row["copie_id"], 0) + float(row["note"])
        if row["bareme_id"] in question_notes:
            question_notes[row["bareme_id"]].append(float(row["note"]))
            question_values.setdefault(row["copie_id"], {})[row["bareme_id"]] = float(row["note"])

    names = [
        ("distribution-des-notes.png", "Distribution des notes / 20"),
        ("difficulte-des-questions.png", "Difficulté des questions"),
        ("profil-moyen-de-la-classe.png", "Profil moyen de la classe"),
        ("dispersion-par-question.png", "Dispersion par question"),
        # ("resultats-detailes.png", "Résultats détaillés"),
    ]

    scores20 = [total / max_points * 20 for total in copy_totals.values() if max_points > 0]
    fig, ax = plt.subplots(figsize=(8, 4.8))
    counts = [
        sum(
            1
            for score in scores20
            if (
                score >= index and (index == 20 and score <= 20 or index < 20 and score < index + 1)
            )
        )
        for index in range(21)
    ]
    ax.bar(range(21), counts, color="#355c7d")
    ax.set(xlabel="Note / 20", ylabel="Nombre de copies", title="Distribution des notes / 20")
    ax.set_xticks(range(0, 21, 2))
    ax.grid(axis="y", alpha=0.22)
    fig.tight_layout()
    fig.savefig(output_dir / names[0][0], dpi=150, bbox_inches="tight")
    plt.close(fig)

    rates = []
    labels = []
    for row in rubric:
        notes = question_notes[row["id"]]
        average = sum(notes) / len(notes) if notes else 0
        points = float(row["points"])
        rates.append(average / points * 100 if points else 0)
        labels.append(row["question"])
    order = sorted(range(len(labels)), key=lambda index: rates[index])
    fig, ax = plt.subplots(figsize=(8, max(3.8, 0.45 * len(labels))))
    ax.barh([labels[index] for index in order], [rates[index] for index in order], color="#8b1e2d")
    ax.set(xlabel="Pourcentage des points obtenus", xlim=(0, 100), title="Difficulté des questions")
    ax.grid(axis="x", alpha=0.22)
    fig.tight_layout()
    fig.savefig(output_dir / names[1][0], dpi=150, bbox_inches="tight")
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(8, 4.8))
    x = list(range(len(rubric)))
    ax.plot(
        x, [float(row["points"]) for row in rubric], marker="o", label="Barème", color="#1769aa"
    )
    averages = [
        (
            sum(question_notes[row["id"]]) / len(question_notes[row["id"]])
            if question_notes[row["id"]]
            else 0
        )
        for row in rubric
    ]
    ax.plot(x, averages, marker="o", label="Moyenne de la classe", color="#1f6f4a")
    ax.set_xticks(x, [row["question"] for row in rubric])
    ax.set(ylabel="Points", title="Profil moyen de la classe")
    ax.grid(alpha=0.22)
    ax.legend()
    fig.tight_layout()
    fig.savefig(output_dir / names[2][0], dpi=150, bbox_inches="tight")
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(8, max(4.2, 0.7 * len(rubric))))
    y = [question_notes[row["id"]] for row in rubric]
    labels = [row["question"] for row in rubric]
    if any(len(notes) for notes in y):
        ax.boxplot(
            [notes if notes else [0] for notes in y],
            tick_labels=labels,
            orientation="horizontal",
            patch_artist=True,
            boxprops={"facecolor": "#dce8e3", "edgecolor": "#355c7d"},
            medianprops={"color": "#8b1e2d"},
        )
    ax.set(xlabel="Points obtenus", title="Dispersion par question")
    ax.grid(axis="x", alpha=0.22)
    fig.tight_layout()
    fig.savefig(output_dir / names[3][0], dpi=150, bbox_inches="tight")
    plt.close(fig)

    matrix = np.full((len(copies), len(rubric)), np.nan)
    copy_labels = []
    for copy_index, copy in enumerate(copies):
        copy_labels.append(f"{copy['id']}")
        for question_index, row in enumerate(rubric):
            note = question_values.get(copy["id"], {}).get(row["id"])
            points = float(row["points"])
            if note is not None and points:
                matrix[copy_index, question_index] = float(note) / points
    fig, ax = plt.subplots(figsize=(max(6, 0.9 * len(rubric)), max(4.5, 0.35 * len(copies))))
    # if rubric and copies:
    #     image = ax.imshow(matrix, aspect="auto", cmap="RdYlGn", vmin=0, vmax=1)
    #     ax.set_xticks(range(len(rubric)), [row["question"] for row in rubric], rotation=45, ha="right")
    #     ax.set_yticks(range(len(copies)), copy_labels)
    #     ax.set(xlabel="Questions", ylabel="Copies", title="Résultats détaillés")
    #     fig.colorbar(image, ax=ax, label="Taux de réussite")
    # else:
    #     ax.text(0.5, 0.5, "Aucune donnée disponible", ha="center", va="center")
    #     ax.set_axis_off()
    #     ax.set_title("Résultats détaillés")
    # fig.tight_layout()
    # fig.savefig(output_dir / names[4][0], dpi=150, bbox_inches="tight")
    # plt.close(fig)

    return [{"titre": title, "fichier": filename} for filename, title in names]


def generate_corrector_pdf(state, project_name, output_path, project_dir=None):
    """Render the saved, current summaries and scores without calling an LLM."""
    output = Path(output_path)
    if project_dir is None:
        project_dir = output.parent.parent if output.parent.name == "exports_pdf" else output.parent
    project_dir = Path(project_dir)
    try:
        graph_specs = _generate_bilan_graphs(project_dir)
    except Exception:
        graph_specs = []

    overview = state["global"]["inputs"]
    totals = overview["notes_totales"]
    corrections_by_question = {}
    db_path = project_dir / "korektor.db"
    if db_path.is_file():
        try:
            with closing(get_db(str(project_dir))) as db:
                for row in db.execute("SELECT question, reponse_attendue FROM bareme"):
                    corrections_by_question[row["question"]] = row["reponse_attendue"] or ""
        except sqlite3.Error:
            corrections_by_question = {}

    questions = []
    for question in state["questions"]:
        stats = question["statistiques"]
        questions.append(
            {
                "titre": question["question"],
                "enonce": (
                    _markdown_to_typst(question["texte_question"], allow_raw_typst=False)
                    if question["texte_question"]
                    else ""
                ),
                "corrige": _markdown_to_typst(
                    corrections_by_question.get(question["question"], ""),
                    allow_raw_typst=False,
                ),
                "points": _number(question["points"]),
                "minimum": _number(stats["minimum"]),
                "moyenne": _number(stats["moyenne"]),
                "maximum": _number(stats["maximum"]),
                "nombre_notes": str(stats["nombre_notes"]),
                "nombre_commentaires": str(question["nombre_commentaires"]),
                "nombre_corrections": str(question["nombre_corrections"]),
                "appreciation": _rich_summary_text(
                    question,
                    (
                        "Aucun commentaire LLM disponible."
                        if not question["nombre_commentaires"]
                        else "Synthèse non générée."
                    ),
                ),
            }
        )
    data = {
        "titre": project_name,
        "nombre_copies": str(overview["nombre_copies"]),
        "copies_completes": str(overview["copies_completes"]),
        "copies_incompletes": str(overview["copies_incompletes"]),
        "bareme_total": _number(overview["bareme_total"]),
        "minimum": _number(min(totals) if totals else None),
        "moyenne": _number(sum(totals) / len(totals) if totals else None),
        "maximum": _number(max(totals) if totals else None),
        "appreciation_globale": _rich_summary_text(
            state["global"], "Appréciation globale non générée."
        ),
        "graphiques": graph_specs,
        "questions": questions,
    }

    with tempfile.TemporaryDirectory(prefix="corrector-report-") as temp:
        work_dir = Path(temp)
        shutil.copyfile(TEMPLATE_PATH, work_dir / TEMPLATE_PATH.name)
        for graph in graph_specs:
            source = project_dir / "graphiques_notes" / graph["fichier"]
            if source.is_file():
                shutil.copyfile(source, work_dir / graph["fichier"])
        (work_dir / "data.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        try:
            compiled = typst.compile(
                str(work_dir / TEMPLATE_PATH.name),
                root=str(work_dir),
                sys_inputs={"report-data-path": "data.json"},
            )
        except typst.TypstError as error:
            raise RuntimeError(f"Compilation Typst impossible : {error}") from error

        _export_corrector_typst_source(project_dir, work_dir, data)

    output.parent.mkdir(parents=True, exist_ok=True)
    staging_path = None
    try:
        with tempfile.NamedTemporaryFile(dir=output.parent, suffix=".pdf", delete=False) as staging:
            staging_path = Path(staging.name)
            staging.write(compiled)
        os.replace(staging_path, output)
    finally:
        if staging_path is not None:
            staging_path.unlink(missing_ok=True)
    return str(output)
