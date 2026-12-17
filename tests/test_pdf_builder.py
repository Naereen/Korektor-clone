"""Integration tests for the student Typst PDF generated from SQLite."""

import json
import re
import shutil
from pathlib import Path

import pymupdf
import pytest
import typst
from PIL import Image

from correct_ai.database import get_db, init_db
from correct_ai.pdf_builder import (
    TEMPLATE_PATH,
    _SUBJECT_MARKER,
    _markdown_to_typst,
    _section_titles,
    _image_path,
    generate_student_pdf,
)


def test_section_titles_follow_the_next_real_question():
    subject = (
        "## Ex.1 : Cours\n"
        "- **Q5.** Question cinq\n"
        "- **Q6.** Question six\n"
        "## Ex.2 : Primalité\n"
        "(--Q6)\n"
        "- **Q7.** Question sept\n"
        "(--Q7)\n"
    )

    assert _section_titles(subject, _SUBJECT_MARKER) == {
        "Q5": ["Ex.1 : Cours"],
        "Q7": ["Ex.2 : Primalité"],
    }


def test_markdown_typst_stops_emphasis_from_becoming_a_function_call():
    converted = _markdown_to_typst("La bibliothèque *header*(s) est requise.")

    assert "#emph[header](s)" not in converted
    assert "#emph[header] (s)" in converted


def test_markdown_typst_copies_local_image_into_report_workdir(tmp_path):
    project_dir = tmp_path / "project"
    work_dir = tmp_path / "work"
    project_dir.mkdir()
    work_dir.mkdir()
    Image.new("RGB", (20, 20), "white").save(project_dir / "figure.png")

    converted = _markdown_to_typst(
        "![Figure](figure.png)",
        project_dir=project_dir,
        work_dir=work_dir,
    )

    assert '#image("figure.png"' in converted
    assert (work_dir / "figure.png").is_file()


def test_generate_student_pdf_with_unicode_and_crop(tmp_path, monkeypatch):
    """Teacher priority, class average, Unicode, and cropped images reach the PDF."""
    db = get_db(str(tmp_path))
    init_db(db)
    db.execute(
        "INSERT INTO sujet (contenu) VALUES (?)",
        ("# Évaluation ∑\n## Thème **test**\n**Q1.** Énoncé Q1 (--Q1)",),
    )
    db.execute(
        "INSERT INTO corrige (contenu) VALUES (?)",
        (
            "**Q1.** "
            + r"\underline{\emph{Nom}:} \hfill{}"
            + "\n\n**Choisir** :\n\n- une\n  option\n\n```cpp\nint x = 1;\n```\n\n"
            "**Réponse :**\n\n**Réponse**\n\nDémontrer ∀ x ∈ ℝ.\n\n"
            "Une réponse détaillée reste visible.\n\n"
            "> **Explication :** Argument décisif.\n\n---\n",
        ),
    )
    db.execute(
        "INSERT INTO bareme (id, question, type_qcm, texte_question, points) VALUES (?, ?, ?, ?, ?)",
        (
            1,
            "Q1",
            0,
            "## Thème **test**\n**Q1.** "
            + r"\underline{\emph{Nom}:} \hfill{}"
            + "\n\n**Choisir** :\n\n- une option\n\n```cpp\nint x = 1;\n```",
            2,
        ),
    )
    db.execute(
        "INSERT INTO bareme (id, question, type_qcm, reponse_attendue, points) "
        "VALUES (2, 'Q2', 1, 'B', 1)"
    )
    db.execute("INSERT INTO copies (id, nom, prenom) VALUES (1, 'Éloi', 'Anaïs')")
    db.execute("INSERT INTO copies (id, nom, prenom) VALUES (2, 'Autre', 'Étudiant')")
    image_dir = tmp_path / "cropped_questions"
    image_dir.mkdir()
    Image.new("RGB", (160, 80), "white").save(image_dir / "q1.png")
    db.execute(
        r"""INSERT INTO corrections
           (copie_id, bareme_id, reponse_etudiant, note_llm, commentaire_llm,
            validee_par_prof, note_prof, commentaire_prof, crop_image_path, bounding_boxes)
           VALUES (1, 1, 'x', 0, 'IA', 1, 1.5, 'Attention : si $n = 0$, alors $p + 1$ et $\sum_{i=1}^{n-1} i = \frac{n(n-1)}{2}$.',
                   'cropped_questions/q1.png', ?)""",
        (json.dumps([{"bbox_2d": [100, 100, 500, 500], "label": "Bonne idée"}]),),
    )
    db.execute(
        "INSERT INTO corrections (copie_id, bareme_id, reponse_etudiant, note_llm, commentaire_llm) "
        "VALUES (1, 2, 'B', 0.5, 'Une **appréciation IA** avec :\n\n- un point fort\n- une piste d’amélioration')"
    )
    db.execute(
        "INSERT INTO corrections (copie_id, bareme_id, reponse_etudiant, note_llm) "
        "VALUES (2, 1, 'x', 1)"
    )
    db.commit()
    db.close()

    captured = {}
    real_compile = typst.compile

    def capture_compile(input_path, **kwargs):
        data_path = Path(input_path).parent / "data.json"
        if data_path.is_file():
            captured.update(json.loads(data_path.read_text(encoding="utf-8")))
        return real_compile(input_path, **kwargs)

    monkeypatch.setattr("correct_ai.pdf_builder.typst.compile", capture_compile)
    monkeypatch.setattr(
        "correct_ai.pdf_builder.ask_llm",
        lambda provider, prompt, **kwargs: "Synthèse générale de la copie.",
    )
    result = generate_student_pdf(
        1,
        str(tmp_path / "korektor.db"),
        "rapports_pdf/Copie_01.pdf",
        provider="fake",
        alpha=1,
        beta=2,
        gamma=1,
    )

    assert result == str(tmp_path / "rapports_pdf" / "Copie_01.pdf")
    assert captured["nom"] == "Éloi" and captured["prenom"] == "Anaïs"
    assert captured["note_globale"] == "2.00 / 3"
    assert captured["moyenne_promotion"] == "1.50 / 3"
    assert captured["note_sur_20_brute"] == "13.33 / 20"
    assert captured["note_sur_20_transformee"] == "15.33 / 20"
    assert captured["moyenne_sur_20_brute"] == "10.00 / 20"
    assert captured["moyenne_sur_20_transformee"] == "12.00 / 20"
    assert captured["questions"][0]["section_titles"] == ["Thème #strong[test]"]
    assert (
        "#underline[#emph[Nom]:]" in captured["questions"][0]["enonce"]
        or "#underline[#emph[Nom];:]" in captured["questions"][0]["enonce"]
    )
    assert "Thème" not in captured["questions"][0]["enonce"]
    assert "Démontrer" in captured["questions"][0]["corrige"]
    assert "Choisir" not in captured["questions"][0]["corrige"]
    assert "int x = 1;" not in captured["questions"][0]["corrige"]
    assert captured["questions"][0]["appreciation"] in (
        "Attention : si $n = 0$, alors $p + 1$ et\n$sum_(i = 1)^(n - 1) i = frac(n lr((n - 1)), 2)$.",
        r"Attention : si $n = 0$, alors $p + 1$ et"
        "\n"
        r"$sum_(i = 1)^(n - 1) i = frac(n \( n - 1 \), 2)$.",
    )
    assert captured["questions"][0]["note"] == "1.5 / 2"
    assert captured["questions"][0]["crop_image_path"] == "question-1.png"
    assert captured["questions"][1]["crop_image_path"] == ""
    assert captured["performance_chart_path"] == "performance-chart.png"
    assert captured["appreciation_generale"] == "Synthèse générale de la copie."
    source_dir = tmp_path / "rapports_typst" / "copie_01"
    assert (source_dir / "student_report.typ").is_file()
    assert (source_dir / "data_copie_01.json").is_file()
    assert (source_dir / "performance-chart.png").is_file()
    assert "data_copie_01.json" in (source_dir / "student_report.typ").read_text(encoding="utf-8")
    standalone = typst.compile(
        str(source_dir / "student_report.typ"),
        root=str(source_dir),
    )
    with pymupdf.open(stream=standalone, filetype="pdf") as document:
        assert "Appréciation générale" in "\n".join(page.get_text() for page in document)
    with pymupdf.open(result) as document:
        page_texts = [page.get_text() for page in document]
        text = "\n".join(page_texts)
        assert "Éloi" in text and "Anaïs" in text
        assert "Nom:" in text
        assert r"\underline" not in text
        assert "Attention" in text
        assert "$" not in text
        assert r"\sum" not in text
        assert "appréciation IA" in text
        assert "un point fort" in text
        assert "une piste d’amélioration" in text
        assert "Appréciation générale" in text
        assert "Appréciation de la correction" in text
        assert "Synthèse générale de la copie." in text
        assert "Résultats détaillés" in text
        assert text.index("Thème test") < text.index("Q1") < text.index("Énoncé")
        assert text.count("Choisir") == 1
        assert text.count("une option") == 1
        assert text.count("int x = 1;") == 1
        assert "Explication :" in text and "Argument décisif." in text
        assert "Réponse :" not in text
        assert not re.search(r"(?m)^Réponse\s*$", text)
        assert "Une réponse détaillée reste visible." in text
        assert "∀" in text
        assert any(page.get_images() for page in document)
        assert any(page.get_fonts() for page in document)
        total_pages = len(document)
        for page_number, page_text in enumerate(page_texts, start=1):
            assert "Bilan individuel de correction : Éloi Anaïs" in page_text
            assert re.search(r"\d{2}/\d{2}/\d{4}", page_text)
            assert f"{page_number} / {total_pages}" in page_text


def test_student_report_template_has_fallback_without_data():
    """The template alone must render an explicit placeholder report."""
    template = Path("correct_ai/templates/student_report.typ").resolve()

    compiled = typst.compile(str(template), root=str(template.parent))

    with pymupdf.open(stream=compiled, filetype="pdf") as document:
        text = "\n".join(page.get_text() for page in document)
    assert "Aucune donnée de rapport fournie" in text
    assert "Non renseigné" in text


@pytest.mark.parametrize(
    ("payload", "expected_question", "expected_note"),
    [
        ({"questions": [{"titre": "Q1", "enonce": None}]}, "Q1", "Non notée"),
        ({"questions": None}, None, None),
        ({}, None, None),
    ],
)
def test_student_report_template_accepts_partial_json(
    tmp_path, payload, expected_question, expected_note
):
    """Missing and null report fields use their Typst fallbacks."""
    template = Path("correct_ai/templates/student_report.typ").resolve()
    shutil.copyfile(template, tmp_path / template.name)
    shutil.copytree(template.parent / "vendor", tmp_path / "vendor")
    (tmp_path / "data.json").write_text(json.dumps(payload), encoding="utf-8")

    compiled = typst.compile(
        str(tmp_path / template.name),
        root=str(tmp_path),
        sys_inputs={"report-data-path": "data.json"},
    )

    with pymupdf.open(stream=compiled, filetype="pdf") as document:
        text = "\n".join(page.get_text() for page in document)
    assert "Non renseigné" in text
    if expected_question:
        assert expected_question in text
    if expected_note:
        assert expected_note in text


def test_generate_short_student_pdf(tmp_path):
    db = get_db(str(tmp_path))
    init_db(db)
    db.execute("INSERT INTO sujet (contenu) VALUES ('# Évaluation')")
    db.execute("INSERT INTO corrige (contenu) VALUES ('**Q1.** Corrigé visible en court')")
    db.execute(
        "INSERT INTO bareme (id, question, texte_question, reponse_attendue, type_qcm, points) "
        "VALUES (1, 'Q1', 'Énoncé visible en court', 'Corrigé visible en court', 0, 2)"
    )
    db.execute("INSERT INTO copies (id, nom, prenom) VALUES (1, 'Court', 'Étudiant')")
    db.execute(
        "INSERT INTO corrections (copie_id, bareme_id, reponse_etudiant, note_llm, commentaire_llm) "
        "VALUES (1, 1, 'Réponse', 1.5, 'Remarque courte')"
    )
    db.commit()
    db.close()

    result = generate_student_pdf(
        1,
        str(tmp_path / "korektor.db"),
        "Rapport_court_copie_01.pdf",
        report_mode="short",
    )
    with pymupdf.open(result) as document:
        text = "\n".join(page.get_text() for page in document)
    assert "Remarque courte" in text
    assert "Énoncé visible en court" in text
    assert "Corrigé visible en court" in text
    source_dir = tmp_path / "rapports_typst" / "copie_01"
    source_data = json.loads(
        (source_dir / "data_copie_01.json").read_text(encoding="utf-8")
    )
    assert source_data["questions"][0]["note"] == "1.5 / 2"
    assert all(
        question["crop_image_path"] == ""
        for question in source_data["questions"]
    )


def test_generate_student_pdf_rejects_unknown_copy(tmp_path):
    """A missing copy must not leave an empty report behind."""
    db = get_db(str(tmp_path))
    init_db(db)
    db.close()
    with pytest.raises(FileNotFoundError, match="Copie 42"):
        generate_student_pdf(42, str(tmp_path / "korektor.db"), "rapports_pdf/Copie_42.pdf")
    assert not (tmp_path / "rapports_pdf" / "Copie_42.pdf").exists()


def test_generate_student_pdf_cleans_workdir_and_preserves_output_on_typst_error(
    tmp_path, monkeypatch
):
    """A failed Typst compile removes its workdir and leaves the previous PDF intact."""
    db = get_db(str(tmp_path))
    init_db(db)
    db.execute("INSERT INTO copies (id, nom) VALUES (1, 'Doe')")
    db.commit()
    db.close()

    output = tmp_path / "rapports_pdf" / "Copie_01.pdf"
    output.parent.mkdir()
    output.write_bytes(b"previous-pdf")
    workdirs_before = set(TEMPLATE_PATH.parent.glob(".student-report-*"))

    def fail_compile(*args, **kwargs):
        raise typst.TypstError("synthetic compilation failure")

    monkeypatch.setattr("correct_ai.pdf_builder.typst.compile", fail_compile)

    with pytest.raises(RuntimeError, match="Compilation Typst impossible"):
        generate_student_pdf(1, str(tmp_path / "korektor.db"), str(output))

    assert output.read_bytes() == b"previous-pdf"
    assert set(TEMPLATE_PATH.parent.glob(".student-report-*")) == workdirs_before


def test_image_path_rejects_paths_outside_project(tmp_path):
    """Only crops located inside the project can enter the Typst work directory."""
    project = tmp_path / "project"
    workdir = tmp_path / "work"
    project.mkdir()
    workdir.mkdir()
    inside = project / "cropped_questions" / "answer.png"
    inside.parent.mkdir()
    inside.write_bytes(b"crop")
    outside = tmp_path / "outside.png"
    outside.write_bytes(b"outside")
    (project / "linked.png").symlink_to(outside)

    assert _image_path(project, "cropped_questions/answer.png", workdir, 1) == "question-1.png"
    assert (workdir / "question-1.png").read_bytes() == b"crop"
    assert _image_path(project, "../outside.png", workdir, 2) == ""
    assert not (workdir / "question-2.png").exists()
    assert _image_path(project, "linked.png", workdir, 3) == ""
    assert not (workdir / "question-3.png").exists()
