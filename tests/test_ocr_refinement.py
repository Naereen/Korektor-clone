"""Unit tests for the optional multimodal OCR refinement pass."""

from pathlib import Path

import pytest

from correct_ai import ocr_refinement
from correct_ai.llm_providers import ProviderConfig


def _provider():
    return ProviderConfig("TEST", "https://example.invalid", "qwen-test")


def test_refinement_disabled_keeps_raw_markdown(tmp_path, monkeypatch):
    image = tmp_path / "page.png"
    image.write_bytes(b"png")
    calls = []
    monkeypatch.setattr(
        ocr_refinement,
        "ask_llm_with_image_data",
        lambda *args, **kwargs: calls.append(args) or "unused",
    )

    result = ocr_refinement.refine_ocr_page(
        str(image),
        "**Q1.** Une réponse.",
        _provider(),
        enabled=False,
    )

    assert result.applied is False
    assert result.markdown == "**Q1.** Une réponse."
    assert result.reason == "disabled"
    assert calls == []


def test_refinement_applies_improved_markdown(tmp_path, monkeypatch):
    image = tmp_path / "page.png"
    image.write_bytes(b"png")
    monkeypatch.setattr(
        ocr_refinement,
        "ask_llm_with_image_data",
        lambda *args, **kwargs: "**Q1.**\n\n```ocaml\nlet rec f x = x\n```",
    )

    result = ocr_refinement.refine_ocr_page(
        str(image),
        "**Q1.** let rec f x=x",
        _provider(),
        enabled=True,
    )

    assert result.applied is True
    assert "```ocaml" in result.markdown
    assert result.model_used == "qwen-test"


@pytest.mark.parametrize(
    ("response", "reason"),
    [
        ("", "empty_response"),
        ("Court", "massive_truncation"),
    ],
)
def test_refinement_empty_or_truncated_falls_back(tmp_path, monkeypatch, response, reason):
    image = tmp_path / "page.png"
    image.write_bytes(b"png")
    raw = ("Texte manuscrit détaillé. " * 12).strip()
    monkeypatch.setattr(
        ocr_refinement,
        "ask_llm_with_image_data",
        lambda *args, **kwargs: response,
    )

    result = ocr_refinement.refine_ocr_page(
        str(image),
        raw,
        _provider(),
        enabled=True,
    )

    assert result.applied is False
    assert result.markdown == raw
    assert result.reason == reason


def test_refinement_network_exception_falls_back(tmp_path, monkeypatch):
    image = tmp_path / "page.png"
    image.write_bytes(b"png")
    raw = "**Q2.** Contenu original."

    def fail(*args, **kwargs):
        raise TimeoutError("timeout")

    monkeypatch.setattr(ocr_refinement, "ask_llm_with_image_data", fail)
    result = ocr_refinement.refine_ocr_page(
        str(image),
        raw,
        _provider(),
        enabled=True,
    )

    assert result.applied is False
    assert result.markdown == raw
    assert result.reason == "error:TimeoutError"


def test_refinement_preserves_question_markers(tmp_path, monkeypatch):
    image = tmp_path / "page.png"
    image.write_bytes(b"png")
    raw = "**Q1.** Réponse une.\n\n**Q2.** " + ("Texte " * 30)
    monkeypatch.setattr(
        ocr_refinement,
        "ask_llm_with_image_data",
        lambda *args, **kwargs: "**Q1.** " + ("Réponse nettoyée " * 30),
    )

    result = ocr_refinement.refine_ocr_page(
        str(image),
        raw,
        _provider(),
        enabled=True,
    )

    assert result.applied is False
    assert result.markdown == raw
    assert result.reason == "question_markers_lost"


def test_selective_mode_skips_clean_page():
    result = ocr_refinement.is_doubtful_page("**Q1.** " + ("Une réponse claire et complète. " * 10))
    assert result is False
