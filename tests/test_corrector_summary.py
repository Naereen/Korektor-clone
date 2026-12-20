"""Class-summary API tests with an isolated project and a fake LLM."""

import json
import sys
from pathlib import Path

import pymupdf
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "correct_ai"))


def test_summary_api_exposes_typed_safe_llm_error(summary_project, monkeypatch):
    import app
    from llm_providers import LLMErrorCategory, LLMProviderError

    client, project = summary_project
    secret = "sk-integration-secret"
    state = client.get("/api/resume_correcteur").get_json()

    def fail_llm(*args, **kwargs):
        raise LLMProviderError(
            category=LLMErrorCategory.QUOTA,
            message="Quota ou crédits du fournisseur LLM épuisés.",
            technical_message=f"Authorization: Bearer {secret}; quota exhausted",
            provider="ILAAS_OSS_GEMMA",
            status_code=429,
            retryable=True,
        )

    monkeypatch.setattr(app, "ask_llm", fail_llm)
    response = client.post(
        "/api/resume_correcteur",
        json={"project_key": state["project_key"], "question_id": 1},
    )

    assert response.status_code == 429
    body = response.get_json()
    assert body["category"] == LLMErrorCategory.QUOTA
    assert body["retryable"] is True
    assert secret not in json.dumps(body)
    assert "Traceback" not in json.dumps(body)

    log_path = Path(project) / "logs" / "resume_correcteur.log"
    log_text = log_path.read_text(encoding="utf-8") if log_path.exists() else ""
    assert secret not in log_text


@pytest.fixture
def summary_project(tmp_path, monkeypatch):
    from app import app, config
    from database import get_db, init_db

    monkeypatch.setattr(config, "project_dir", str(tmp_path))
    db = get_db(str(tmp_path))
    init_db(db)
    db.executemany(
        "INSERT INTO bareme (question, texte_question, type_qcm, points) VALUES (?, ?, 0, ?)",
        [("Q1", "Première question", 2), ("Q2", "Seconde question", 3)],
    )
    db.executemany(
        "INSERT INTO copies (id, nom) VALUES (?, ?)",
        [(1, "NOM SECRET"), (2, "AUTRE NOM"), (3, "SANS CORRECTION")],
    )
    db.executemany(
        """INSERT INTO corrections
           (copie_id, bareme_id, reponse_etudiant, note_llm, commentaire_llm,
            validee_par_prof, note_prof, commentaire_prof)
           VALUES (?, ?, '', ?, ?, ?, ?, ?)""",
        [
            (1, 1, 1, "Bien", 1, 2, "Avis professeur"),
            (1, 2, 2, "À revoir", 0, None, None),
            (2, 1, 0, "Incomplet", 0, None, None),
        ],
    )
    db.commit()
    db.close()
    return app.test_client(), str(tmp_path)


def test_summary_generation_and_invalidation(summary_project, monkeypatch):
    import app
    from database import get_db

    client, project = summary_project
    prompts = []

    def fake_llm(provider, prompt, **kwargs):
        prompts.append(prompt)
        return f"Synthèse {len(prompts)}"

    monkeypatch.setattr(app, "ask_llm", fake_llm)
    state = client.get("/api/resume_correcteur").get_json()
    key = state["project_key"]
    assert state["questions"][0]["nombre_commentaires"] == 2
    assert state["global"]["inputs"]["notes_totales"] == [4]
    assert state["global"]["inputs"]["copies_incompletes"] == 2
    assert not state["global"]["pret"]
    assert (
        client.post(
            "/api/resume_correcteur", json={"project_key": key, "question_id": "global"}
        ).status_code
        == 400
    )

    for question_id in (1, 2, "global"):
        response = client.post(
            "/api/resume_correcteur", json={"project_key": key, "question_id": question_id}
        )
        assert response.status_code == 200
    assert "Bien" in prompts[0] and "Incomplet" in prompts[0]
    assert "Avis professeur" not in prompts[0]
    assert "Synthèse 1" in prompts[2] and "Synthèse 2" in prompts[2]
    assert "NOM SECRET" not in json.dumps(prompts, ensure_ascii=False)
    state = client.get("/api/resume_correcteur").get_json()
    assert state["questions"][0]["resume"] == "Synthèse 1"
    assert state["global"]["resume"] == "Synthèse 3"

    db = get_db(project)
    db.execute("UPDATE corrections SET note_prof = 1.5 WHERE copie_id = 1 AND bareme_id = 1")
    db.commit()
    db.close()
    state = client.get("/api/resume_correcteur").get_json()
    assert state["questions"][0]["resume"] == "Synthèse 1"
    assert state["global"]["perime"] and state["global"]["resume"] is None
    assert state["global"]["inputs"]["notes_totales"] == [3.5]

    db = get_db(project)
    db.execute(
        "UPDATE corrections SET commentaire_llm = 'Modifié' WHERE copie_id = 1 AND bareme_id = 1"
    )
    db.commit()
    db.close()
    state = client.get("/api/resume_correcteur").get_json()
    assert state["questions"][0]["perime"] and state["questions"][0]["resume"] is None
    assert not state["global"]["pret"]


def test_manual_markdown_summary_can_be_saved(summary_project, monkeypatch):
    import app

    client, _ = summary_project
    monkeypatch.setattr(app, "ask_llm", lambda *args, **kwargs: "Synthèse initiale")
    key = client.get("/api/resume_correcteur").get_json()["project_key"]
    assert (
        client.post(
            "/api/resume_correcteur",
            json={"project_key": key, "question_id": 1},
        ).status_code
        == 200
    )

    response = client.post(
        "/api/resume_correcteur",
        json={
            "project_key": key,
            "question_id": 1,
            "content": "**Synthèse éditée**\n\n- Point 1\n- Point 2",
        },
    )
    assert response.status_code == 200
    state = client.get("/api/resume_correcteur").get_json()
    assert state["questions"][0]["resume"] == "**Synthèse éditée**\n\n- Point 1\n- Point 2"
    assert (
        client.post(
            "/api/resume_correcteur",
            json={"project_key": key, "question_id": 1, "content": "   "},
        ).status_code
        == 400
    )


def test_empty_comments_and_generation_errors(summary_project, monkeypatch):
    import app
    from database import get_db

    client, project = summary_project
    db = get_db(project)
    db.execute("UPDATE corrections SET commentaire_llm = NULL WHERE bareme_id = 1")
    db.commit()
    db.close()
    key = client.get("/api/resume_correcteur").get_json()["project_key"]
    assert (
        client.post(
            "/api/resume_correcteur", json={"project_key": key, "question_id": 1}
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/api/resume_correcteur", json={"project_key": "incorrect", "question_id": 2}
        ).status_code
        == 409
    )
    monkeypatch.setattr(app, "ask_llm", lambda *args, **kwargs: "  ")
    assert (
        client.post(
            "/api/resume_correcteur", json={"project_key": key, "question_id": 2}
        ).status_code
        == 502
    )
    assert client.get("/api/resume_correcteur").get_json()["questions"][1]["resume"] is None


def test_changed_data_during_generation_is_not_saved(summary_project, monkeypatch):
    import app
    from database import get_db

    client, project = summary_project
    key = client.get("/api/resume_correcteur").get_json()["project_key"]

    def modify_during_call(*args, **kwargs):
        db = get_db(project)
        db.execute("UPDATE corrections SET commentaire_llm = 'Nouveau' WHERE bareme_id = 1")
        db.commit()
        db.close()
        return "Ancienne synthèse"

    monkeypatch.setattr(app, "ask_llm", modify_during_call)
    assert (
        client.post(
            "/api/resume_correcteur", json={"project_key": key, "question_id": 1}
        ).status_code
        == 409
    )
    assert client.get("/api/resume_correcteur").get_json()["questions"][0]["resume"] is None


def test_missing_comments_do_not_prevent_global_summary(summary_project, monkeypatch):
    import app
    from database import get_db

    client, project = summary_project
    db = get_db(project)
    db.execute("UPDATE corrections SET commentaire_llm = NULL WHERE bareme_id = 1")
    db.commit()
    db.close()
    prompts = []
    monkeypatch.setattr(
        app, "ask_llm", lambda provider, prompt, **kwargs: prompts.append(prompt) or "Résumé"
    )
    key = client.get("/api/resume_correcteur").get_json()["project_key"]
    assert (
        client.post(
            "/api/resume_correcteur", json={"project_key": key, "question_id": 2}
        ).status_code
        == 200
    )
    state = client.get("/api/resume_correcteur").get_json()
    assert state["global"]["pret"]
    assert (
        client.post(
            "/api/resume_correcteur", json={"project_key": key, "question_id": "global"}
        ).status_code
        == 200
    )
    assert '"nombre_commentaires": 0' in prompts[-1]
    assert '"resume": null' in prompts[-1]


def test_llm_failure_is_reported_without_saving(summary_project, monkeypatch):
    import app

    client, _ = summary_project
    key = client.get("/api/resume_correcteur").get_json()["project_key"]

    def fail(*args, **kwargs):
        raise RuntimeError("Fournisseur indisponible")

    monkeypatch.setattr(app, "ask_llm", fail)
    response = client.post("/api/resume_correcteur", json={"project_key": key, "question_id": 1})
    assert response.status_code == 502
    assert response.get_json()["error"]
    assert client.get("/api/resume_correcteur").get_json()["questions"][0]["resume"] is None
    logs = client.get("/api/resume_correcteur/logs").get_json()["logs"]
    assert any(entry["level"] == "error" and "unknown_error" in entry["message"] for entry in logs)
    assert any(entry["details"] for entry in logs)


def test_summary_page_navigation(summary_project):
    client, _ = summary_project
    response = client.get("/resume_correcteur")
    assert response.status_code == 200
    page = response.get_data(as_text=True)
    assert (
        page.index('href="/bilan"')
        < page.index('href="/resume_correcteur"')
        < page.index('href="/rapports"')
    )
    assert "Appréciation globale de la classe" in page
    assert 'id="downloadSummaryPdf"' in page
    assert 'id="summaryLogList"' in page
    assert 'id="clearSummaryLogs"' in page
    assert 'id="refreshSummaryLogs"' in page


def test_summary_log_file_persists_refreshes_and_clears(summary_project):
    client, project = summary_project
    assert client.get("/api/resume_correcteur").status_code == 200
    log_path = Path(project) / "logs" / "resume_correcteur.log"
    assert log_path.is_file()
    logs = client.get("/api/resume_correcteur").get_json()
    key = logs["project_key"]
    response = client.post(
        "/api/resume_correcteur",
        json={"project_key": key, "question_id": "global"},
    )
    assert response.status_code == 400
    entries = client.get("/api/resume_correcteur/logs").get_json()["logs"]
    assert entries
    assert any(entry["action"] == "synthèse globale" for entry in entries)
    assert '"timestamp"' in log_path.read_text(encoding="utf-8")

    clear = client.delete("/api/resume_correcteur/logs")
    assert clear.status_code == 200
    assert not log_path.exists()
    assert client.get("/api/resume_correcteur/logs").get_json()["logs"] == []


def test_question_statistics_use_final_available_notes(summary_project):
    from database import get_db

    client, project = summary_project
    stats = client.get("/api/resume_correcteur").get_json()["questions"]
    assert stats[0]["statistiques"] == {
        "minimum": 0,
        "moyenne": 1,
        "maximum": 2,
        "nombre_notes": 2,
    }
    assert stats[1]["statistiques"] == {
        "minimum": 2,
        "moyenne": 2,
        "maximum": 2,
        "nombre_notes": 1,
    }
    db = get_db(project)
    db.execute("UPDATE corrections SET validee_par_prof = 1, note_prof = NULL WHERE bareme_id = 2")
    db.commit()
    db.close()
    stats = client.get("/api/resume_correcteur").get_json()["questions"][1]["statistiques"]
    assert stats == {"minimum": None, "moyenne": None, "maximum": None, "nombre_notes": 0}


def test_pdf_export_uses_current_summaries_and_statistics(summary_project):
    import corrector_summary
    from database import get_db

    client, project = summary_project
    db = get_db(project)
    state = corrector_summary.snapshot(db)
    for question in state["questions"]:
        db.execute(
            "INSERT INTO resumes_correcteur (cle, empreinte, contenu) VALUES (?, ?, ?)",
            (
                f"question:{question['id']}",
                corrector_summary.fingerprint(question["inputs"]),
                f"Appréciation {question['question']} : progrès en français.",
            ),
        )
    state = corrector_summary.snapshot(db)
    db.execute(
        "INSERT INTO resumes_correcteur (cle, empreinte, contenu) VALUES (?, ?, ?)",
        (
            "global",
            corrector_summary.fingerprint(state["global"]["inputs"]),
            "Ensemble satisfaisant.\nAttention aux erreurs.",
        ),
    )
    db.commit()
    db.close()

    key = client.get("/api/resume_correcteur").get_json()["project_key"]
    response = client.post("/api/resume_correcteur/pdf", json={"project_key": key})
    assert response.status_code == 200 and response.mimetype == "application/pdf"
    output = Path(project) / "exports_pdf" / "Resume_correcteur.pdf"
    assert output.read_bytes() == response.data
    with pymupdf.open(stream=response.data, filetype="pdf") as document:
        pages = [page.get_text() for page in document]
        text = "\n".join(pages)
        assert all(page.rect.height > page.rect.width for page in document)
    assert "Résumé du correcteur" in text
    assert "Appréciation Q1 : progrès en français." in text
    assert "Appréciation Q2 : progrès en français." in text
    assert "Ensemble satisfaisant." in text and "Attention aux erreurs." in text
    assert "copies incomplètes" in text
    assert "2 notes" in text and "2 commentaires" in text
    assert "LLM" not in text
    assert any("Q2" in page and "Appréciation Q2" in page for page in pages)
    assert "NOM SECRET" not in text
    assert "Appréciation globale de la classe" in text
    assert "Graphiques du bilan" in text
    assert "Distribution des notes / 20" in text
    assert text.index("Appréciation globale de la classe") < text.index("Graphiques du bilan")
    assert text.index("Graphiques du bilan") < text.index("Q1")
    assert len(graphs := list((Path(project) / "graphiques_notes").glob("*.png"))) == 4
    with pymupdf.open(output) as document:
        assert sum(len(page.get_images()) for page in document) >= 4

    db = get_db(project)
    db.execute("UPDATE corrections SET commentaire_llm = 'Changé' WHERE bareme_id = 1")
    db.commit()
    db.close()
    response = client.post("/api/resume_correcteur/pdf", json={"project_key": key})
    with pymupdf.open(stream=response.data, filetype="pdf") as document:
        stale_text = "\n".join(page.get_text() for page in document)
    assert stale_text.count("Synthèse périmée") == 2
    assert "Appréciation Q1 : progrès" not in stale_text


def test_pdf_export_without_notes_or_summaries_and_wrong_project(summary_project):
    from database import get_db

    client, project = summary_project
    db = get_db(project)
    db.execute("DELETE FROM corrections")
    db.commit()
    db.close()
    key = client.get("/api/resume_correcteur").get_json()["project_key"]
    assert (
        client.post("/api/resume_correcteur/pdf", json={"project_key": "autre"}).status_code == 409
    )
    response = client.post("/api/resume_correcteur/pdf", json={"project_key": key})
    assert response.status_code == 200
    with pymupdf.open(stream=response.data, filetype="pdf") as document:
        text = "\n".join(page.get_text() for page in document)
    assert "Aucun commentaire LLM disponible." in text
    assert "Appréciation globale non générée." in text
    assert "0 notes" in text


def test_pdf_export_failure_is_reported_without_replacing_existing_file(
    summary_project, monkeypatch
):
    import corrector_pdf
    import typst

    client, project = summary_project
    output = Path(project) / "exports_pdf" / "Resume_correcteur.pdf"
    output.parent.mkdir()
    output.write_bytes(b"ancien PDF")

    def fail(*args, **kwargs):
        raise typst.TypstError("échec de compilation")

    monkeypatch.setattr(corrector_pdf.typst, "compile", fail)
    key = client.get("/api/resume_correcteur").get_json()["project_key"]
    response = client.post("/api/resume_correcteur/pdf", json={"project_key": key})
    assert response.status_code == 500
    assert response.get_json()["error"]
    assert output.read_bytes() == b"ancien PDF"


def test_pdf_handles_long_multiline_feedback_without_executing_typst(summary_project):
    import corrector_pdf
    import corrector_summary
    from database import get_db

    _, project = summary_project
    db = get_db(project)
    state = corrector_summary.snapshot(db)
    db.close()
    state["questions"][0]["resume"] = (
        "Début du commentaire.\n"
        + "Ligne détaillée et pédagogique.\n" * 100
        + '#panic("non exécuté") — fin du commentaire.'
    )
    output = Path(project) / "long.pdf"
    corrector_pdf.generate_corrector_pdf(state, "Évaluation", output)
    with pymupdf.open(output) as document:
        text = "\n".join(page.get_text() for page in document)
        assert len(document) > 1
    compact_text = " ".join(text.split())
    assert "Début du commentaire." in compact_text
    assert "fin du commentaire." in compact_text
    assert "#panic" in text


def test_pdf_export_with_empty_rubric(summary_project):
    from database import get_db

    client, project = summary_project
    db = get_db(project)
    db.execute("DELETE FROM corrections")
    db.execute("DELETE FROM bareme")
    db.commit()
    db.close()
    key = client.get("/api/resume_correcteur").get_json()["project_key"]
    response = client.post("/api/resume_correcteur/pdf", json={"project_key": key})
    assert response.status_code == 200
    with pymupdf.open(stream=response.data, filetype="pdf") as document:
        text = "\n".join(page.get_text() for page in document)
    assert "Aucune question disponible." in text


def test_pdf_renders_question_markdown_and_math(summary_project):
    from database import get_db

    client, project = summary_project
    db = get_db(project)
    db.execute(
        "UPDATE bareme SET texte_question = ? WHERE question = 'Q1'",
        (
            "Calculer **valeur importante** pour $x^2$.\n\n- Première option\n- Deuxième option\n\n"
            "Une `expression` en code.\n\n> Remarque importante\n\n---",
        ),
    )
    db.commit()
    db.close()
    key = client.get("/api/resume_correcteur").get_json()["project_key"]
    response = client.post("/api/resume_correcteur/pdf", json={"project_key": key})
    assert response.status_code == 200
    with pymupdf.open(stream=response.data, filetype="pdf") as document:
        spans = [
            span
            for page in document
            for block in page.get_text("dict")["blocks"]
            if "lines" in block
            for line in block["lines"]
            for span in line["spans"]
        ]
    text = " ".join(span["text"] for span in spans)
    assert "valeur importante" in text
    assert "**valeur importante**" not in text
    assert any(
        "valeur importante" in span["text"] and "bold" in span["font"].lower() for span in spans
    )
    assert "Première option" in text and "Deuxième option" in text
    assert "`expression`" not in text
    assert "$x^2$" not in text
    assert "Remarque importante" in text


def test_pdf_renders_markdown_in_question_and_global_appreciations(summary_project):
    import corrector_summary
    from database import get_db

    client, project = summary_project
    db = get_db(project)
    db.execute(
        "UPDATE bareme SET reponse_attendue = 'Correction attendue pour Q1' WHERE question = 'Q1'"
    )
    state = corrector_summary.snapshot(db)
    for question in state["questions"]:
        db.execute(
            "INSERT INTO resumes_correcteur (cle, empreinte, contenu) VALUES (?, ?, ?)",
            (
                f"question:{question['id']}",
                corrector_summary.fingerprint(question["inputs"]),
                f"### Synthèse {question['question']}\n\n"
                "**Point fort** et $x^2$.\n\n- Première remarque",
            ),
        )
    state = corrector_summary.snapshot(db)
    db.execute(
        "INSERT INTO resumes_correcteur (cle, empreinte, contenu) VALUES (?, ?, ?)",
        (
            "global",
            corrector_summary.fingerprint(state["global"]["inputs"]),
            "## Bilan général\n\nLa classe maîtrise **les bases**.",
        ),
    )
    db.commit()
    db.close()

    key = client.get("/api/resume_correcteur").get_json()["project_key"]
    response = client.post("/api/resume_correcteur/pdf", json={"project_key": key})
    assert response.status_code == 200
    with pymupdf.open(stream=response.data, filetype="pdf") as document:
        text = "\n".join(page.get_text() for page in document)
    assert "Synthèse Q1" in text
    assert "Point fort" in text and "Première remarque" in text
    assert "Énoncé" in text
    assert "Correction" in text
    assert "Correction attendue pour Q1" in text
    assert "Synthèse des appréciations" in text
    assert (
        text.index("Énoncé") < text.index("Correction") < text.index("Synthèse des appréciations")
    )
    source_dir = Path(project) / "rapports_typst" / "synthese"
    assert (source_dir / "corrector_report.typ").is_file()
    assert (source_dir / "data_synthese.json").is_file()
    assert "data_synthese.json" in (source_dir / "corrector_report.typ").read_text(encoding="utf-8")
    import typst

    standalone = typst.compile(
        str(source_dir / "corrector_report.typ"),
        root=str(source_dir),
    )
    with pymupdf.open(stream=standalone, filetype="pdf") as document:
        standalone_text = "\n".join(page.get_text() for page in document)
    assert "Analyse par question" in standalone_text
    assert "Bilan général" in text and "les bases" in text
    assert "### Synthèse" not in text and "## Bilan" not in text
    assert "les bases" in text


def test_summary_page_renders_safe_markdown_and_plural_labels(summary_project):
    client, _ = summary_project
    html = client.get("/resume_correcteur").get_data(as_text=True)
    assert "DOMPurify.sanitize(marked.parse(" in html
    assert "MathJax.typesetPromise([target])" in html
    assert "renderQuestionMarkdown(question?.texte_question" in html
    assert "function setSummaryEditor(" in html
    assert "status-success" in html
    assert "status-progress" in html
    assert "status-empty" in html
    assert "status-failed" in html
    assert 'id="regenerateOne"' in html
    assert "Synthèse globale" in html
    assert "function renderSummaries()" in html
    assert 'id="summaryMarkdownTab"' in html
    assert 'id="summaryPreviewTab"' in html
    assert 'id="summaryMarkdownEditor"' in html
    assert 'id="saveSummaryMarkdown"' in html
    assert 'class="btn btn-sm btn-outline-secondary active" id="summaryPreviewTab"' in html
    assert 'class="summary-editor-pane d-none" id="summaryMarkdownPane"' in html
    assert 'class="summary-editor-pane" id="summaryPreviewPane"' in html
    assert "Éditer" in html
    assert "Aperçu" in html
    assert "/cdn/codemirror/codemirror.min.css" in html
    assert "/cdn/codemirror/codemirror.min.js" in html
    assert "CodeMirror.fromTextArea(summaryTextarea" in html
    assert "mode: 'markdown'" in html
    assert "setSummaryEditorView('preview')" in html
    assert "function updateGenerateButtonState()" in html
    assert "generateButton.removeAttribute('disabled')" in html
    assert "pdfButton.classList.toggle('btn-success', allSynthesesComplete)" in html
    assert ".summary-detail { max-height: 65vh; overflow-y: auto; }" in html
    assert "note(s)" not in html and "commentaire(s)" not in html


def test_pdf_question_does_not_execute_raw_typst(summary_project):
    from database import get_db

    client, project = summary_project
    db = get_db(project)
    db.execute(
        "UPDATE bareme SET texte_question = ? WHERE question = 'Q1'",
        ('```{=typst}\n#panic("ne pas exécuter")\n```',),
    )
    db.commit()
    db.close()
    key = client.get("/api/resume_correcteur").get_json()["project_key"]
    response = client.post("/api/resume_correcteur/pdf", json={"project_key": key})
    assert response.status_code == 200
    with pymupdf.open(stream=response.data, filetype="pdf") as document:
        text = "\n".join(page.get_text() for page in document)
    assert "#panic" in text
