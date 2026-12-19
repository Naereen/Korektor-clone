"""Tests for project setup, import-page rendering, and rubric generation.

The Flask client is used to verify JSON API contracts for project discovery,
directory selection, and generated rubric output without starting a server.
"""

import csv
import io
import json
import os
import sys
from unittest.mock import patch

import pytest
from pypdf import PdfWriter

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(PROJECT_ROOT, "correct_ai"))


@pytest.fixture
def client():
    """Return a Flask test client for import routes."""
    from app import app

    return app.test_client()


@pytest.fixture
def original_dir(monkeypatch):
    """Keep import tests from writing the real project selection to disk."""
    from app import config

    old = config.project_dir
    old_name = config.project_name
    monkeypatch.setattr(config, "save", lambda: None)
    yield old
    config.project_dir = old
    config.project_name = old_name


class TestImportPage:
    def test_page_loads(self, client):
        """Ensure the import page renders successfully."""
        resp = client.get("/import")
        assert resp.status_code == 200
        assert resp.data

    def test_page_has_sections(self, client):
        """Check that the import page exposes its main sections."""
        resp = client.get("/import")
        content = resp.data.decode("utf-8")
        assert "Dossier du projet" in content
        assert "Barème" in content
        assert "Import du PDF" in content

    def test_project_selection_updates_navbar_project(self, client):
        """Ensure selecting a project refreshes its navbar label and path tooltip."""
        content = client.get("/import").data.decode("utf-8")
        assert 'id="currentProjectName"' in content
        assert "currentProjectName.textContent = data.project_name" in content
        assert "currentProjectName.parentElement.title = data.project_dir" in content

    def test_project_directory_history_controls(self, client):
        """Validated paths can be recalled from the project field by mouse or keyboard."""
        content = client.get("/import").data.decode("utf-8")
        assert 'id="projectDirHistory"' in content
        assert "projectDirInput.addEventListener('dblclick'" in content
        assert "event.key === 'ArrowDown'" in content
        assert "localStorage.setItem" in content

    def test_page_defaults_to_preserving_a4_pdf(self, client):
        """Ensure A4 imports are preserved by default in the UI."""
        content = client.get("/import").data.decode("utf-8")
        assert 'id="alreadyA4"' in content
        assert 'id="alreadyA4" checked' in content


class TestPdfImport:
    def test_a4_pdf_is_copied_without_a3_split(self, client, original_dir, tmp_path):
        """Verify an A4 upload bypasses the A3 splitting pipeline."""
        from app import config

        config.project_dir = str(tmp_path)
        with patch("app.process_a3_split") as split:
            resp = client.post(
                "/api/import",
                data={
                    "file": (io.BytesIO(b"PDF already in A4"), "copies.pdf"),
                    "already_a4": "true",
                    "sort_booklet": "true",
                },
                content_type="multipart/form-data",
            )

        assert resp.status_code == 200
        assert (tmp_path / "copiesA4_sorted.pdf").read_bytes() == b"PDF already in A4"
        split.assert_not_called()

    def test_two_page_a4_copies_create_three_split_cards(self, client, original_dir, tmp_path):
        """Verify six A4 pages are presented as three two-page copies."""
        from app import config

        pdf = io.BytesIO()
        writer = PdfWriter()
        for _ in range(6):
            writer.add_blank_page(width=595, height=842)
        writer.write(pdf)
        pdf.seek(0)

        config.project_dir = str(tmp_path)
        response = client.post(
            "/api/import",
            data={
                "file": (pdf, "copies.pdf"),
                "already_a4": "true",
                "sort_booklet": "false",
                "pages_per_copy": "2",
            },
            content_type="multipart/form-data",
        )

        assert response.status_code == 200
        content = client.get("/split").data.decode("utf-8")
        assert 'data-total-items="3"' in content
        assert 'data-pages-per-copy="2"' in content
        assert "const pageNum = i * pagesPerCopy + 1;" in content
        assert "window.location.href = '/ocr';" in content

        split_response = client.post(
            "/api/split/process",
            json=[
                {"page_num": 1, "is_continuation": False, "student_id": None},
                {"page_num": 3, "is_continuation": False, "student_id": None},
                {"page_num": 5, "is_continuation": False, "student_id": None},
            ],
        )

        assert split_response.status_code == 200
        assert split_response.get_json()["message"] == "3 copies générées."
        for copy_number in range(1, 4):
            copy_path = tmp_path / "copies_anonymes_validees" / f"Copie_{copy_number:02d}.pdf"
            with open(copy_path, "rb") as copy_file:
                assert len(PdfWriter(clone_from=copy_file).pages) == 2

    def test_a3_pdf_still_uses_splitter(self, client, original_dir, tmp_path):
        """Verify disabling A4 mode preserves the existing A3 workflow."""
        from app import config

        config.project_dir = str(tmp_path)
        with patch("app.process_a3_split") as split:
            resp = client.post(
                "/api/import",
                data={
                    "file": (io.BytesIO(b"PDF in A3"), "copies.pdf"),
                    "already_a4": "false",
                    "sort_booklet": "true",
                },
                content_type="multipart/form-data",
            )

        assert resp.status_code == 200
        split.assert_called_once_with(
            str(tmp_path / "temp_import.pdf"),
            str(tmp_path / "copiesA4_sorted.pdf"),
            True,
        )


class TestProjectCheck:
    def test_check_returns_structure(self, client, original_dir):
        """Verify project inspection returns files and copy counters."""
        from app import config

        config.project_dir = os.path.join(PROJECT_ROOT, "exemple")
        config.save()

        resp = client.get("/api/project/check")
        assert resp.status_code == 200
        data = json.loads(resp.data)
        assert "files" in data
        assert "nb_copies_pdf" in data
        assert "nb_extractions" in data
        assert data["files"]["sujet.md"] is True
        assert data["files"]["corrige.md"] is True

    def test_check_missing_files(self, client, original_dir):
        """Verify project inspection reports absent required files."""
        import tempfile

        from app import config

        with tempfile.TemporaryDirectory() as td:
            config.project_dir = td
            config.save()
            resp = client.get("/api/project/check")
            assert resp.status_code == 200
            data = json.loads(resp.data)
            assert data["files"]["sujet.md"] is False

    def test_check_detects_a4_original_without_a3(self, client, original_dir):
        """Verify an original A4 PDF is reported when no A3 PDF is present."""
        import tempfile

        from app import config

        with tempfile.TemporaryDirectory() as td:
            open(os.path.join(td, "copiesA4.pdf"), "wb").close()
            config.project_dir = td
            config.save()
            resp = client.get("/api/project/check")
            assert resp.status_code == 200
            data = json.loads(resp.data)
            assert data["files"]["copiesA3.pdf"] is False
            assert data["files"]["copiesA4.pdf"] is True


class TestProjectSet:
    def test_set_valid_dir(self, client, original_dir):
        """Verify a valid project directory can be selected."""
        import tempfile

        with tempfile.TemporaryDirectory() as td:
            resp = client.post("/api/project/set", json={"project_dir": td})
            assert resp.status_code == 200
            data = json.loads(resp.data)
            assert data["success"] is True

    def test_set_invalid_dir(self, client, original_dir):
        """Verify invalid project directories are rejected."""
        resp = client.post("/api/project/set", json={"project_dir": "/nonexistent/path/xyz"})
        assert resp.status_code == 400
        data = json.loads(resp.data)
        assert data["success"] is False


class TestBaremeEditor:
    def test_built_at_tracks_rubric_file(self, client, original_dir, tmp_path):
        """The rubric build time follows the CSV, including after a save."""
        from datetime import datetime, timezone

        from app import config

        config.project_dir = str(tmp_path)
        path = tmp_path / "bareme.csv"
        path.write_text(
            "question,qcm (oui/non),réponse attendue,points\nQ1,Non,Oui,1\n", encoding="utf-8"
        )
        timestamp = 1700000000
        os.utime(path, (timestamp, timestamp))
        initial = client.get("/api/bareme/editor").get_json()
        assert initial["built_at"] == datetime.fromtimestamp(timestamp, timezone.utc).isoformat()

        saved = client.put(
            "/api/bareme/editor",
            json={
                "revision": initial["revision"],
                "fields": initial["fields"],
                "rows": initial["rows"],
            },
        )
        assert saved.status_code == 200
        assert (
            saved.get_json()["built_at"] == client.get("/api/bareme/editor").get_json()["built_at"]
        )

    def test_missing_rubric_points_back_to_import(self, client, original_dir, tmp_path):
        """A new project shows a useful empty state before rubric generation."""
        from app import config

        config.project_dir = str(tmp_path)
        response = client.get("/api/bareme/editor")
        assert response.status_code == 404
        assert "Import" in response.get_json()["error"]
        page = client.get("/verify_bareme").data.decode("utf-8")
        assert 'id="baremeEmpty"' in page
        assert 'href="/import"' in page

    def test_verification_page_is_between_import_and_split(self, client):
        """The rubric editor is reachable in the intended workflow order."""
        response = client.get("/verify_bareme")
        assert response.status_code == 200
        content = response.data.decode("utf-8")
        assert content.index('href="/import"') < content.index('href="/verify_bareme"')
        assert content.index('href="/verify_bareme"') < content.index('href="/split"')
        assert 'id="baremeList"' in content
        assert 'id="saveBareme"' in content

    def test_expected_answer_uses_multiline_codemirror(self, client):
        """The answer editor uses the OCR page's CodeMirror and a tall fallback."""
        content = client.get("/verify_bareme").data.decode("utf-8")
        assert 'id="answerField"' in content
        assert 'rows="10"' in content
        assert "CodeMirror.fromTextArea(answerField" in content
        assert 'id="answerMarkdownTab"' in content
        assert 'id="answerPreviewTab"' in content
        assert 'id="answerPreviewPane"' in content
        assert "DOMPurify.sanitize(marked.parse" in content
        assert "answerEditor.on('change'" in content
        assert ".rubric-detail .CodeMirror { height: 18rem;" in content

    def test_import_leads_to_rubric_verification(self, client):
        """Generation and successful PDF import point to rubric review."""
        content = client.get("/import").data.decode("utf-8")
        assert 'id="reviewBaremeLink" href="/verify_bareme"' in content
        assert "window.location.href = '/verify_bareme'" in content

    def test_edit_preserves_columns_multiline_values_and_rejects_stale_save(
        self, client, original_dir, tmp_path
    ):
        """The editor round-trips a real CSV and refuses concurrent overwrites."""
        from app import config

        config.project_dir = str(tmp_path)
        path = tmp_path / "bareme.csv"
        path.write_text(
            "question,qcm (oui/non),réponse attendue,points,note,commentaires\n"
            'Q22a,Non,"Ligne 1\ncode { return 2; }",2,,\n',
            encoding="utf-8",
        )

        initial = client.get("/api/bareme/editor")
        assert initial.status_code == 200
        payload = initial.get_json()
        assert payload["fields"] == [
            "question",
            "qcm (oui/non)",
            "réponse attendue",
            "points",
            "note",
            "commentaires",
        ]
        assert payload["rows"][0]["réponse attendue"] == "Ligne 1\ncode { return 2; }"
        assert payload["revision"]

        updated = payload["rows"]
        updated[0]["réponse attendue"] += "\nConclusion"
        updated[0]["points"] = "2.5"
        saved = client.put(
            "/api/bareme/editor",
            json={"revision": payload["revision"], "fields": payload["fields"], "rows": updated},
        )
        assert saved.status_code == 200
        assert saved.get_json()["revision"] != payload["revision"]
        with path.open(newline="", encoding="utf-8") as file:
            assert next(csv.DictReader(file))["réponse attendue"] == (
                "Ligne 1\ncode { return 2; }\nConclusion"
            )

        stale = client.put(
            "/api/bareme/editor",
            json={"revision": payload["revision"], "fields": payload["fields"], "rows": updated},
        )
        assert stale.status_code == 409

    def test_edit_updates_loaded_sqlite_rubric(self, client, original_dir, tmp_path):
        """Editing CSV also updates a rubric already loaded for correction."""
        from app import config
        from database import get_db, init_db

        config.project_dir = str(tmp_path)
        path = tmp_path / "bareme.csv"
        path.write_text(
            "question,qcm (oui/non),réponse attendue,points\n" "Q1,Oui,A,1\nQ2,Non,Explication,2\n",
            encoding="utf-8",
        )
        (tmp_path / "sujet.md").write_text(
            "Texte de Q1 (--Q1)\nTexte de Q2 (--Q2)\n", encoding="utf-8"
        )
        db = get_db(str(tmp_path))
        init_db(db)
        db.execute("INSERT INTO bareme (question, type_qcm, points) VALUES ('Q1', 0, 1)")
        db.execute("INSERT INTO bareme (question, type_qcm, points) VALUES ('Q2', 0, 2)")
        db.commit()

        payload = client.get("/api/bareme/editor").get_json()
        edited = [dict(payload["rows"][0], points="3.5")]
        response = client.put(
            "/api/bareme/editor",
            json={"revision": payload["revision"], "fields": payload["fields"], "rows": edited},
        )
        assert response.status_code == 200
        stored = db.execute(
            "SELECT question, points, type_qcm, texte_question FROM bareme"
        ).fetchall()
        assert [tuple(row) for row in stored] == [("Q1", 3.5, 1, "Texte de Q1")]
        db.close()

    def test_edit_rejects_invalid_points_and_corrected_question_removal(
        self, client, original_dir, tmp_path
    ):
        """Rejected edits leave the CSV and existing correction links unchanged."""
        from app import config
        from database import get_db, init_db

        config.project_dir = str(tmp_path)
        path = tmp_path / "bareme.csv"
        original = "question,qcm (oui/non),réponse attendue,points\n" "Q1,Oui,A,1\nQ2,Non,Texte,2\n"
        path.write_text(original, encoding="utf-8")
        db = get_db(str(tmp_path))
        init_db(db)
        db.execute("INSERT INTO bareme (id, question, type_qcm, points) VALUES (1, 'Q1', 1, 1)")
        db.execute("INSERT INTO copies (id) VALUES (1)")
        db.execute(
            "INSERT INTO corrections (copie_id, bareme_id, reponse_etudiant) VALUES (1, 1, 'A')"
        )
        db.commit()

        payload = client.get("/api/bareme/editor").get_json()
        invalid = [dict(payload["rows"][0], points="-1"), payload["rows"][1]]
        assert (
            client.put(
                "/api/bareme/editor",
                json={
                    "revision": payload["revision"],
                    "fields": payload["fields"],
                    "rows": invalid,
                },
            ).status_code
            == 400
        )
        assert (
            client.put(
                "/api/bareme/editor",
                json={
                    "revision": payload["revision"],
                    "fields": payload["fields"],
                    "rows": [payload["rows"][1]],
                },
            ).status_code
            == 409
        )
        renamed = [dict(payload["rows"][0], question="q1"), payload["rows"][1]]
        assert (
            client.put(
                "/api/bareme/editor",
                json={
                    "revision": payload["revision"],
                    "fields": payload["fields"],
                    "rows": renamed,
                },
            ).status_code
            == 409
        )
        assert path.read_text(encoding="utf-8") == original
        assert db.execute("SELECT COUNT(*) FROM corrections").fetchone()[0] == 1
        db.close()


class TestBaremeGenerate:
    def test_generate_bareme(self, client, original_dir, tmp_path, monkeypatch):
        """Verify rubric generation returns the expected CSV fields."""
        from app import config

        config.project_dir = str(tmp_path)

        def generate_in_temp_project(*args, **kwargs):
            (tmp_path / "bareme.csv").write_text(
                "question,qcm (oui/non),réponse attendue,points,note,commentaires\n"
                'Q22a,Non,"Première ligne\nSeconde ligne",2,,\n',
                encoding="utf-8",
            )
            return type("Result", (), {"returncode": 0, "stdout": "OK", "stderr": ""})()

        monkeypatch.setattr("subprocess.run", generate_in_temp_project)

        resp = client.post("/api/bareme/generate")
        assert resp.status_code == 200
        data = json.loads(resp.data)
        assert data["success"] is True
        assert len(data["bareme"]) > 0
        # Vérifier les colonnes attendues
        row = data["bareme"][0]
        assert "question" in row
        assert "réponse attendue" in row
        assert "points" in row
        assert row["réponse attendue"] == "Première ligne\nSeconde ligne"

    def test_generate_bareme_no_subject(self, client, original_dir):
        """Verify rubric generation reports a missing subject as an error."""
        import tempfile

        from app import config

        with tempfile.TemporaryDirectory() as td:
            config.project_dir = td
            config.save()
            resp = client.post("/api/bareme/generate")
            assert resp.status_code == 500
            data = json.loads(resp.data)
            assert data["success"] is False

    def test_page_checks_existing_bareme_before_generation(self, client):
        """Verify the UI checks for an existing rubric before generating one."""
        content = client.get("/import").data.decode("utf-8")
        assert "bareme.csv existe déjà" in content
        assert "window.confirm" in content
