"""Compile a class-summary PDF from the current corrector snapshot."""

import json
import os
import shutil
import tempfile
from pathlib import Path

import typst

from correct_ai.pdf_builder import _markdown_to_typst

TEMPLATE_PATH = Path(__file__).resolve().parent / "templates" / "corrector_report.typ"


def _number(value):
    if value is None:
        return "—"
    return f"{value:.2f}".rstrip("0").rstrip(".").replace(".", ",")


def _summary_text(item, missing):
    if item["resume"]:
        return item["resume"]
    return "Synthèse périmée : génération à relancer." if item["perime"] else missing


def _rich_summary_text(item, missing):
    text = _summary_text(item, missing)
    return _markdown_to_typst(text, allow_raw_typst=False)


def generate_corrector_pdf(state, project_name, output_path):
    """Render the saved, current summaries and scores without calling an LLM."""
    overview = state["global"]["inputs"]
    totals = overview["notes_totales"]
    questions = []
    for question in state["questions"]:
        stats = question["statistiques"]
        questions.append({
            "titre": question["question"],
            "enonce": _markdown_to_typst(question["texte_question"], allow_raw_typst=False)
            if question["texte_question"] else "",
            "points": _number(question["points"]),
            "minimum": _number(stats["minimum"]),
            "moyenne": _number(stats["moyenne"]),
            "maximum": _number(stats["maximum"]),
            "nombre_notes": str(stats["nombre_notes"]),
            "nombre_commentaires": str(question["nombre_commentaires"]),
            "nombre_corrections": str(question["nombre_corrections"]),
            "appreciation": _rich_summary_text(
                question,
                "Aucun commentaire LLM disponible." if not question["nombre_commentaires"]
                else "Synthèse non générée.",
            ),
        })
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
        "questions": questions,
    }

    output = Path(output_path)
    with tempfile.TemporaryDirectory(prefix="corrector-report-") as temp:
        work_dir = Path(temp)
        shutil.copyfile(TEMPLATE_PATH, work_dir / TEMPLATE_PATH.name)
        (work_dir / "data.json").write_text(
            json.dumps(data, ensure_ascii=False), encoding="utf-8"
        )
        try:
            compiled = typst.compile(
                str(work_dir / TEMPLATE_PATH.name),
                root=str(work_dir),
                sys_inputs={"report-data-path": "data.json"},
            )
        except typst.TypstError as error:
            raise RuntimeError(f"Compilation Typst impossible : {error}") from error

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
