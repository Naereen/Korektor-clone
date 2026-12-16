"""Tests for the Bilan page and validation-related SQLite endpoints.

These tests verify dashboard rendering, statistics response shape, student
metadata returned to the validator, and teacher score persistence.
"""

import json
import os
import sys

import pytest

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(PROJECT_ROOT, "correct_ai"))


@pytest.fixture
def client():
    """Return a Flask test client for the application."""
    from app import app, config

    config.project_dir = os.path.join(PROJECT_ROOT, "exemple")
    return app.test_client()


class TestBilanPage:
    def test_page_loads(self, client):
        """Ensure the dashboard route renders successfully."""
        resp = client.get("/bilan")
        assert resp.status_code == 200

    def test_page_has_expected_elements(self, client):
        """Check that the dashboard exposes its primary sections."""
        resp = client.get("/bilan")
        content = resp.data.decode("utf-8")
        assert "Copies" in content
        assert "Entièrement corrigées" in content
        assert "Copies problématiques" in content
        assert "Note / 20" in content
        assert "scoreOutOfTwenty" in content
        assert 'href="/rapports"' in content
        assert 'id="export-bilan-csv"' in content
        assert "updateCsvExportLink()" in content

    def test_student_pdf_actions_are_available(self, client):
        """The dashboard offers a batch action and a PDF link for each copy."""
        content = client.get("/bilan").data.decode("utf-8")
        assert 'id="generate-all-short-pdfs-button"' in content
        assert 'id="generate-all-long-pdfs-button"' in content
        assert "Générer les rapports courts" in content
        assert "Générer les rapports longs" in content
        assert "generateAllStudentPdfs('short')" in content
        assert "generateAllStudentPdfs('long')" in content
        assert 'id="bilan-report-progress"' in content
        assert 'id="bilan-report-progress-stop"' in content
        assert "Temps restant estimé" in content
        assert "/api/bilan/reports/batch/start" in content
        assert "/api/bilan/reports/batch" in content
        assert "/api/copies/${copyId}/pdf" in content
        assert "PDF élève" in content
        assert 'id="report-compare-modal"' in content
        assert 'id="include-incomplete-reports"' in content
        assert 'id="download-reports-zip"' in content
        assert 'id="open-reports-folder-button"' in content
        assert "Rapport court" in content
        assert "Rapport long" in content

    def test_question_dispersion_reserves_space_for_title(self, client):
        """Ensure the Plotly title is not clipped by the chart boundary."""
        content = client.get("/bilan").data.decode("utf-8")

        assert "margin: { t: 70, r: 10, b: 70, l: 45 }" in content
        assert "y: 0.97" in content

    def test_question_charts_keep_each_rubric_scale(self, client):
        """The profile, violin and detailed charts must use the original question points."""
        content = client.get("/bilan").data.decode("utf-8")

        assert "label: 'Barème'" in content
        assert "text: 'Points'" in content
        assert "Barème / 20" not in content

    def test_score_transformation_controls_are_available(self, client):
        """The dashboard exposes affine/power sliders and the range fitting modal."""
        content = client.get("/bilan").data.decode("utf-8")

        assert 'id="alpha-range"' in content
        assert 'id="beta-range"' in content
        assert 'id="gamma-range"' in content
        assert 'id="score-range-modal"' in content
        assert "function transformScore(score)" in content
        assert "function refreshTransformedBilan()" in content
        assert "korektor.bilan.score-transform" in content
        assert "persistScoreTransform()" in content
        assert "loadPersistedScoreTransform()" in content
        assert "setScoreTransform(alpha, beta, gamma, true)" in content
        assert 'id="score-average-modal"' in content
        assert 'id="apply-score-average"' in content
        assert "function applyWantedAverageAndMaximum()" in content
        assert 'id="score-transform-chart"' in content
        assert "function renderScoreScatter" in content
        assert "Notes brutes / 20" in content
        assert "Notes transformées du i-ème meilleur étudiant" in content
        assert "Rang (1er étudiant au meilleur)" in content
        assert "truncateTwo" in content
        assert "Régression : y =" in content
        assert "R² =" in content
        assert "RMSE =" in content
        assert 'id="previous-student-chart"' in content
        assert 'id="next-student-chart"' in content
        assert "function navigateStudentChart" in content


class TestBilanApi:
    def test_stats_returns_data(self, client):
        """Verify the statistics endpoint returns its documented fields."""
        resp = client.get("/api/bilan/stats")
        assert resp.status_code == 200
        data = json.loads(resp.data)
        assert "nb_copies" in data
        assert "nb_questions" in data
        assert "nb_corrections" in data
        assert "nb_fully_corrected" in data
        assert "max_points" in data
        assert "notes" in data
        assert "problematic" in data

    def test_stats_consistency(self, client):
        """Verify returned copy and correction counts remain consistent."""
        resp = client.get("/api/bilan/stats")
        data = json.loads(resp.data)
        # Les notes doivent correspondre aux copies
        assert len(data["notes"]) <= data["nb_copies"]
        # Le total des corrections par copie ne peut pas dépasser nb_questions
        for note in data["notes"]:
            assert note["nb_corr"] <= data["nb_questions"]

    def test_report_status_and_open_directory(self, client):
        status = client.get("/api/bilan/reports/status")
        assert status.status_code == 200
        assert "reports" in status.get_json()

        batch_status = client.get("/api/bilan/reports/batch/status")
        assert batch_status.status_code == 200
        assert "progress" in batch_status.get_json()

        invalid_batch = client.post(
            "/api/bilan/reports/batch/start",
            json={"formats": ["pdf"]},
        )
        assert invalid_batch.status_code == 400

        opened = client.get("/api/bilan/reports/open")
        assert opened.status_code == 200
        assert opened.get_json()["success"] is True
        assert opened.get_json()["directory"].endswith("exports_pdf")

        zipped = client.post(
            "/api/bilan/reports/zip",
            json={"formats": ["long"], "include_incomplete": False},
        )
        assert zipped.status_code in (200, 404)

    def test_report_batch_can_exclude_incomplete_copies(self, client, tmp_path, monkeypatch):
        from app import config
        from database import get_db, init_db

        monkeypatch.setattr(config, "project_dir", str(tmp_path))
        db = get_db(str(tmp_path))
        init_db(db)
        db.executemany(
            "INSERT INTO bareme (id, question, type_qcm, points) VALUES (?, ?, ?, ?)",
            [(1, "Q1", 0, 2), (2, "Q2", 0, 2)],
        )
        db.executemany(
            "INSERT INTO copies (id) VALUES (?)",
            [(1,), (2,)],
        )
        db.execute(
            "INSERT INTO corrections (copie_id, bareme_id, reponse_etudiant, note_llm) "
            "VALUES (1, 1, 'x', 1)"
        )
        db.commit()
        db.close()

        response = client.post(
            "/api/bilan/reports/batch",
            json={"formats": ["long"], "include_incomplete": False},
        )
        assert response.status_code == 200
        data = response.get_json()
        assert data["generated"] == 0
        assert data["requested"] == 0

    def test_csv_contains_transformed_score_column(self, client):
        """The CSV export accepts alpha/beta/gamma and includes the transformed score."""
        response = client.get(
            "/api/bilan/export-csv",
            query_string={"alpha": "1", "beta": "1", "gamma": "1"},
        )
        assert response.status_code == 200
        csv_text = response.data.decode("utf-8-sig")
        header = csv_text.splitlines()[0]
        assert "Note_transformée_sur_20" in header


class TestValidationApi:
    @pytest.fixture
    def database_client(self, client, tmp_path, monkeypatch):
        """Build a temporary SQLite project and return its Flask client."""
        from app import config
        from database import get_db, init_db

        monkeypatch.setattr(config, "project_dir", str(tmp_path))
        db = get_db(str(tmp_path))
        init_db(db)
        db.execute(
            "INSERT INTO bareme "
            "(question, texte_question, type_qcm, reponse_attendue, points) "
            "VALUES (?, ?, ?, ?, ?)",
            ["Q1", "Question", 0, "Attendu", 2.0],
        )
        db.execute(
            "INSERT INTO copies (id, etudiant_id, nom, prenom) VALUES (?, ?, ?, ?)",
            [1, "42", "DUPONT", "Alice"],
        )
        db.execute(
            "INSERT INTO corrections "
            "(copie_id, bareme_id, reponse_etudiant, note_llm, commentaire_llm) "
            "VALUES (?, ?, ?, ?, ?)",
            [1, 1, "Réponse", 1.0, "LLM"],
        )
        db.commit()
        db.close()
        return client

    def test_copies_include_student_metadata(self, database_client):
        """Ensure validator copy listings include student identity fields."""
        response = database_client.get("/api/db/copies")

        assert response.status_code == 200
        assert response.get_json() == [
            {"id": 1, "etudiant_id": "42", "nom": "DUPONT", "prenom": "Alice"}
        ]

    def test_correction_build_time_survives_professor_validation(self, database_client):
        """Teacher validation must not replace the LLM construction time."""
        before = database_client.get("/api/db/corrections/1").get_json()[0]
        assert before["date_correction_llm"]
        database_client.post("/api/db/corrections/1", json=[{"question": "Q1", "note": "1.5"}])
        after = database_client.get("/api/db/corrections/1").get_json()[0]
        assert after["date_correction_llm"] == before["date_correction_llm"]

    def test_professor_note_becomes_final_note(self, database_client):
        """Ensure a saved teacher score overrides the LLM score."""
        response = database_client.post(
            "/api/db/corrections/1",
            json=[
                {
                    "question": "Q1",
                    "note": "1.75",
                    "commentaires eventuels du correcteur": "Prof",
                    "reponses etudiant": "Réponse corrigée",
                }
            ],
        )

        assert response.status_code == 200
        correction = database_client.get("/api/db/corrections/1").get_json()[0]
        assert correction["note"] == 1.75
        assert correction["validee_par_prof"] == 1

    def test_corrections_expose_crop_metadata(self, database_client):
        """The validator receives the ID and error zones needed for each preview."""
        from app import config
        from database import get_db

        db = get_db(config.project_dir)
        db.execute(
            "UPDATE corrections SET crop_image_path = ?, bounding_boxes = ? WHERE copie_id = 1",
            (
                "cropped_questions/q1.png",
                '[{"bbox_2d": [100, 200, 300, 400], "label": "Erreur"}]',
            ),
        )
        db.commit()
        db.close()

        correction = database_client.get("/api/db/corrections/1").get_json()[0]
        assert isinstance(correction["id"], int)
        assert correction["crop_image_path"] == "cropped_questions/q1.png"
        assert correction["bounding_boxes"][0]["label"] == "Erreur"
