"""Rendering and contract tests for OCR and correction batch pages.

The Flask test client checks that controls, polling hooks, progress displays,
and force-processing options are present in the rendered HTML.
"""

import json
import os
import sys
from html import escape

import pytest

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(PROJECT_ROOT, "correct_ai"))


@pytest.fixture
def client():
    """Return a Flask test client for UI rendering tests."""
    from app import app

    return app.test_client()


class TestOcrPage:
    def test_page_loads(self, client):
        """Ensure the OCR page renders successfully."""
        resp = client.get("/ocr")
        assert resp.status_code == 200

    def test_page_has_elements(self, client):
        """Check that OCR controls and progress elements are present."""
        resp = client.get("/ocr")
        content = resp.data.decode("utf-8")
        assert "Lancer l'extraction OCR" in content
        assert "Annuler" in content
        assert "log-console" in content
        assert "progress-bar" in content
        assert "data.elapsed_seconds" in content
        assert "data.eta_seconds" in content
        assert "force-ocr" in content
        assert "forceVal" in content

    def test_page_resumes_polling_on_load(self, client):
        """Check that OCR resumes polling an active batch."""
        # Vérifier que le JS de reprise existe
        resp = client.get("/ocr")
        content = resp.data.decode("utf-8")
        assert "/api/batch/status" in content
        assert "data.running" in content

    def test_page_has_preflight_modal_and_recalculation(self, client):
        content = client.get("/ocr").get_data(as_text=True)
        assert 'id="preflight-modal"' in content
        assert "/api/batch/preflight" in content
        assert "Avertissements" in content
        assert "Erreurs bloquantes" in content
        assert "Dernière sauvegarde" in content
        assert "runPreflight()" in content
        assert 'id="granular-control"' in content
        assert 'id="granular-selection"' in content
        assert 'id="toggle-all-copies"' in content
        assert "/api/ocr/copy-choices" in content
        assert "btn-launch-preflight" in content
        assert 'id="granular-control"' in content
        assert 'id="granular-selection"' in content
        assert 'id="toggle-all-copies"' in content
        assert "loadCopyChoices()" in content
        assert "/api/ocr/copy-choices" in content

    def test_successful_batch_advances_to_ocr_verification(self, client):
        """Ensure only a completed OCR batch advances to verification."""
        content = client.get("/ocr").data.decode("utf-8")

        assert "data.action === 'Terminé'" in content
        assert "window.location.href = '/verify_ocr';" in content

    def test_successful_batch_uses_browser_notification(self, client):
        """OCR completion requests browser permission and sends a native notification."""
        content = client.get("/ocr").data.decode("utf-8")

        assert "Notification.requestPermission()" in content
        assert "new Notification('Extraction OCR terminée'" in content
        assert "notifyJobComplete(data);" in content
        assert "Notification système non autorisée ou indisponible." in content


class TestVerifyOcrPage:
    def test_keyboard_shortcuts_navigate_adjacent_copies(self, client):
        content = client.get("/verify_ocr").get_data(as_text=True)

        assert 'title="Copie précédente (Z)"' in content
        assert 'title="Copie suivante (S)"' in content
        assert "switchToAdjacentCopy(-1)" in content
        assert "switchToAdjacentCopy(1)" in content
        assert "key === 'z'" in content
        assert "key === 's'" in content
        assert "switchToAdjacentPage(-1)" in content
        assert "switchToAdjacentPage(1)" in content
        assert "key === 'q'" in content
        assert "key === 'd'" in content

    def test_displays_rebuild_time_near_student(self, client):
        content = client.get("/verify_ocr").get_data(as_text=True)
        assert 'id="ocr-built-at"' in content
        assert "showOcrBuiltAt(data.built_at);" in content
        assert ".page-btn.empty-extraction" in content
        assert "emptyPages = new Set" in content

    def test_markdown_editor_uses_codemirror(self, client):
        """Ensure OCR text editing uses CodeMirror in Markdown mode."""
        response = client.get("/verify_ocr")
        content = response.data.decode("utf-8")

        assert response.status_code == 200
        assert "codemirror/5.65.16/codemirror.min.css" in content
        assert "codemirror/5.65.16/codemirror.min.js" in content
        assert "CodeMirror.fromTextArea(markdownEditor" in content
        assert "mode: 'markdown'" in content

    def test_markdown_preview_highlights_fenced_code(self, client):
        content = client.get("/verify_ocr").get_data(as_text=True)

        assert "highlight.js/11.11.1/styles/github-dark.min.css" in content
        assert "highlight.js/11.11.1/highlight.min.js" in content
        assert "highlight.js/11.11.1/languages/ocaml.min.js" in content
        assert "highlight.js/11.11.1/languages/latex.min.js" in content
        assert "function renderMarkdownPreview(markdownText)" in content
        assert "hljs.highlightElement(block)" in content
        assert "hljs.getLanguage(requestedLanguage)" in content
        assert "block.classList.add(`language-${language}`)" in content
        assert "renderMarkdownPreview(editor.getValue())" in content

    def test_finish_action_advances_to_correction(self, client):
        """Ensure OCR review has an explicit save-aware next action."""
        content = client.get("/verify_ocr").data.decode("utf-8")

        assert 'id="finish-btn"' in content
        assert "window.location.href = '/correction';" in content


class TestCorrectionPage:
    def test_page_loads(self, client):
        """Ensure the correction page renders successfully."""
        resp = client.get("/correction")
        assert resp.status_code == 200

    def test_page_has_elements(self, client):
        """Check that correction controls and force options are present."""
        resp = client.get("/correction")
        content = resp.data.decode("utf-8")
        assert "Lancer la correction" in content
        assert "Annuler" in content
        assert "log-console" in content
        assert "progress-bar" in content
        assert "data.elapsed_seconds" in content
        assert "data.eta_seconds" in content
        assert "force-correct" in content
        assert "use-previous-corrections" in content
        assert "previous-corrections-max" in content

    def test_page_validates_force_submission(self, client):
        """Check that correction force state is sent to the batch API."""
        resp = client.get("/correction")
        content = resp.data.decode("utf-8")
        assert "forceVal" in content
        assert "force: forceVal" in content

    def test_page_resumes_polling_on_load(self, client):
        """Check that correction resumes polling an active batch."""
        resp = client.get("/correction")
        content = resp.data.decode("utf-8")
        assert "/api/batch/status" in content
        assert "data.running" in content

    def test_page_has_preflight_modal_and_recalculation(self, client):
        content = client.get("/correction").get_data(as_text=True)
        assert 'id="preflight-modal"' in content
        assert 'id="copies-to-process-label"' in content
        assert "updateCopiesToProcessCount()" in content
        assert "/api/batch/preflight" in content
        assert "Avertissements" in content
        assert "Erreurs bloquantes" in content
        assert "Dernière sauvegarde" in content
        assert "runPreflight()" in content

    def test_successful_batch_advances_to_validation(self, client):
        """Ensure only a completed correction batch advances to validation."""
        content = client.get("/correction").data.decode("utf-8")

        assert "data.action === 'Terminé'" in content
        assert "window.location.href = '/verify';" in content

    def test_successful_batch_uses_browser_notification(self, client):
        """Correction completion requests browser permission and sends a native notification."""
        content = client.get("/correction").data.decode("utf-8")

        assert "Notification.requestPermission()" in content
        assert "new Notification('Correction terminée'" in content
        assert "notifyJobComplete(data);" in content
        assert "Notification système non autorisée ou indisponible." in content


@pytest.mark.parametrize("page", ["/ocr", "/correction"])
def test_console_copy_control(client, page):
    """Both batch pages expose a working clipboard action for their logs."""
    content = client.get(page).data.decode("utf-8")

    assert 'id="btn-copy-console"' in content
    assert 'onclick="copyConsoleOutput()"' in content
    assert "document.getElementById('log-console').innerText" in content
    assert "navigator.clipboard.writeText(text)" in content
    assert "document.execCommand('copy')" in content


class TestVerifyCorrectionPage:
    def test_markdown_fields_use_codemirror(self, client):
        content = client.get("/verify").get_data(as_text=True)
        assert "/cdn/codemirror/codemirror.min.css" in content
        assert "/cdn/codemirror/codemirror.min.js" in content
        assert "CodeMirror.fromTextArea(fCommentaire" in content
        assert "CodeMirror.fromTextArea(fRaisonnementCode" in content
        assert "mode: 'markdown'" in content
        assert ">Éditer</button>" in content
        assert ">Aperçu</button>" in content

    def test_copy_navigation_uses_previous_and_next_options(self, client):
        """The correction validator exposes bounded copy navigation controls."""
        content = client.get("/verify").get_data(as_text=True)

        assert 'id="prev-copy-btn"' in content
        assert 'id="next-copy-btn"' in content
        assert "function navigateCopy(delta)" in content
        assert "copySelect.dispatchEvent(new Event('change'))" in content
        assert "prevCopyBtn.disabled = index <= 1" in content
        assert "nextCopyBtn.disabled = index < 1 || index >= lastIndex" in content

    def test_verify_keyboard_navigation_and_titles(self, client):
        content = client.get("/verify").get_data(as_text=True)

        assert 'title="Copie précédente (Z)"' in content
        assert 'title="Copie suivante (S)"' in content
        assert 'title="Question précédente (Q)"' in content
        assert 'title="Question suivante (D)"' in content
        assert "document.addEventListener('keydown'" in content
        assert "target.closest('textarea, input, select')" in content
        assert "navigateCopy(-1)" in content
        assert "navigateCopy(1)" in content
        assert "navigateQuestion(-1)" in content
        assert "navigateQuestion(1)" in content

    def test_copy_change_preserves_question_position(self, client):
        content = client.get("/verify").get_data(as_text=True)

        assert "let retainedQuestionId = null;" in content
        assert "let retainedQuestionIndex = -1;" in content
        assert "populateQuestionsMap(retainedQuestionId, retainedQuestionIndex);" in content
        assert (
            "function populateQuestionsMap(preferredQuestionId = retainedQuestionId, preferredQuestionIndex = retainedQuestionIndex)"
            in content
        )
        assert (
            "[...questionSelect.options].findIndex(option => option.value === preferredQuestionId)"
            in content
        )
        assert "Math.min(preferredQuestionIndex, questionSelect.options.length - 1)" in content

    def test_displays_llm_time_near_student(self, client):
        content = client.get("/verify").get_data(as_text=True)
        assert 'id="correction-built-at"' in content
        assert "row.date_correction_llm" in content

    def test_finish_action_advances_to_bilan(self, client):
        """Ensure correction review saves before advancing to the dashboard."""
        response = client.get("/verify")
        content = response.data.decode("utf-8")

        assert response.status_code == 200
        assert 'id="finish-btn"' in content
        assert "window.location.href = '/bilan';" in content


def test_split_page_uses_persisted_header_ratio(client, monkeypatch):
    """The split slider should render the saved value with the supported maximum."""
    from app import config, get_splitter_doc

    class FakeDocument:
        def __len__(self):
            return 1

    monkeypatch.setattr("app.get_splitter_doc", lambda: FakeDocument())
    monkeypatch.setattr("app.load_students", lambda: [])
    monkeypatch.setattr("app.load_saved_split_settings", lambda: {"copies": {}, "ratios": {}})
    monkeypatch.setattr(config, "get_pages_per_copy", lambda: 1)
    monkeypatch.setattr(config, "header_ratio", 0.32)

    content = client.get("/split").data.decode("utf-8")
    assert 'id="header-ratio" type="range" min="0" max="50" value="32"' in content


def test_split_page_exposes_vertical_anonymisation_margins(client, monkeypatch):
    from app import config, get_splitter_doc

    class FakeDocument:
        def __len__(self):
            return 1

    monkeypatch.setattr("app.get_splitter_doc", lambda: FakeDocument())
    monkeypatch.setattr("app.load_students", lambda: [])
    monkeypatch.setattr("app.load_saved_split_settings", lambda: {"copies": {}, "ratios": {}})
    monkeypatch.setattr(config, "get_pages_per_copy", lambda: 1)
    monkeypatch.setattr(config, "header_ratio", 0.32)
    monkeypatch.setattr(config, "left_margin_ratio", 0.12)
    monkeypatch.setattr(config, "right_margin_ratio", 0.08)

    content = client.get("/split").data.decode("utf-8")
    assert 'id="left-margin-ratio"' in content
    assert 'id="right-margin-ratio"' in content
    assert 'value="12"' in content
    assert 'value="8"' in content
    assert 'id="header-ratio-value">32 %</strong>' in content
    assert "dragLeftMargin" in content
    assert "dragRightMargin" in content
    assert "setRightMarginWidth(index, 1, false)" in content
    assert "anonymisation-corner" in content
    assert "grid-template-columns: repeat(auto-fill, minmax(520px, 1fr));" in content
    assert "grid-template-columns: minmax(220px, 1.15fr) minmax(220px, 0.85fr);" in content
    assert "margin-input-row" in content
    assert "margin-reset-row" in content
    assert "cursor: default;" in content
    assert "anonymisation-corner-right" in content
    assert "Réinitialiser verticale" in content
    assert "position: sticky;" in content
    assert ".left-margin-state.text-danger" in content
    assert "api/split/header-ratio" in content
    assert "select.value = currentVal" in content
    assert "select.value = val" in content

    def test_crop_preview_and_student_pdf_action(self, client):
        """Correction review exposes an accessible crop preview and PDF action."""
        content = client.get("/verify").data.decode("utf-8")
        assert 'id="student-pdf-btn"' in content
        assert 'id="crop-preview"' in content
        assert 'id="crop-zones"' in content
        assert 'id="commentMarkdownTab"' in content
        assert 'id="commentPreviewTab"' in content
        assert 'id="reasonMarkdownTab"' in content
        assert 'id="reasonPreviewTab"' in content
        assert "DOMPurify.sanitize(html)" in content
        assert "/api/corrections/${row.id}/crop" in content
        assert "/api/copies/${currentCopy}/pdf" in content

    def test_question_selection_navigates_pdf_to_annotated_page(self, client):
        """Selecting a question navigates the PDF viewer to its bounding-box page."""
        content = client.get("/verify").data.decode("utf-8")

        assert "function scrollPdfToQuestion(row)" in content
        assert "row?.bounding_boxes" in content
        assert "page=${page}" in content
        assert "scrollPdfToQuestion(row);" in content


def test_student_report_pdf_stops_when_saving_fails(client):
    """PDF generation must not proceed with an older saved Markdown report."""
    content = client.get("/rapports").get_data(as_text=True)

    assert "async function saveReport()" in content
    assert "if (!await saveReport()) return;" in content


class TestDocumentationPage:
    """Verify the in-application documentation route and navigation entry."""

    def test_page_loads(self, client):
        """Ensure the documentation page renders successfully."""
        response = client.get("/documentation")
        assert response.status_code == 200

    def test_page_contains_readme_sections(self, client):
        """Ensure the page exposes the main README documentation sections."""
        response = client.get("/documentation")
        content = response.data.decode("utf-8")
        assert "Fonctionnalités" in content
        assert "Installation" in content
        assert "Structure des données" in content
        assert "Commandes CLI" in content

    def test_page_covers_recent_readme_features(self, client):
        """The in-app guide includes the rubric, crop data, and Typst booklet."""
        content = client.get("/documentation").data.decode("utf-8")
        assert "Vérif Barème" in content
        assert "Import vers Vérif Barème" in content
        assert "Double-cliquez" in content
        assert "bounding_boxes" in content
        assert "crop_image_path" in content
        assert "Livret PDF individuel (Typst)" in content
        assert "correct_ai.pdf_builder" in content
        assert "generate_student_pdf" in content
        assert "Rapport_long_copie_01.pdf" in content
        assert "Rapport_court_copie_01.pdf" in content

    def test_navigation_contains_documentation_after_bilan(self, client):
        """Ensure Documentation appears after Bilan in the shared navigation."""
        content = client.get("/documentation").data.decode("utf-8")
        assert content.index("Bilan") < content.index("Documentation")

    def test_navigation_displays_current_project_directory(self, client):
        """Ensure the navbar shows the project and exposes its full path."""
        from app import config

        content = client.get("/documentation").data.decode("utf-8")
        assert '<a href="/settings">Projet :</a>' in content
        assert 'class="project-dir-path" id="currentProjectName"' in content
        assert f'title="{escape(config.project_dir, quote=True)}"' in content

    def test_footer_contains_project_and_repository_information(self, client):
        """Ensure the shared footer exposes project, navigation, and version data."""
        content = client.get("/documentation").data.decode("utf-8")
        assert "site-footer" in content
        assert "Projet actif" in content
        assert "Philippe HELLUY" in content
        assert "Commit" in content
        assert "/documentation" in content
