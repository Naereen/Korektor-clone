"""Second-pass multimodal OCR refinement helpers."""

from dataclasses import dataclass
from pathlib import Path
import re
from typing import Callable, Optional

try:
    from .llm_providers import ProviderConfig, ask_llm_with_image_data
except ImportError:
    from llm_providers import ProviderConfig, ask_llm_with_image_data


OCR_REFINEMENT_SYSTEM_PROMPT = """Tu es un expert en transcription manuscrite et en mise en forme Markdown.

Fidélité absolue à l'image :
- La transcription passe 1 est une donnée, pas une vérité à corriger.
- Ne corrige jamais les fautes d'algorithmique, de raisonnement, de syntaxe ou de calcul de l'étudiant.
- Préserve 1/k, rec, les variables non déclarées, les cases vides et les ratures visibles.

Code :
- Utilise uniquement les blocs typés appropriés : ```ocaml, ```c, ```python, ```makefile, ```sql ou ```text.
- Préserve l'indentation, les opérateurs exacts (->, <>, <=, >=, +., *., ::, :=, !, '\\0', &) et le contenu exact.

Ratures et zones douteuses :
- Utilise [raturé: ...] pour une rature lisible.
- Utilise [?] pour une zone incertaine.
- N'invente jamais une partie illisible.

Tableaux :
- Utilise la syntaxe Markdown.
- Préserve exactement les cellules vides.

Figures, schémas et graphes :
- Ne les convertis jamais en ASCII ou en code inventé.
- Utilise uniquement :
  > **[Schéma/Figure]** : description factuelle courte (éléments visibles, labels, flèches/relations) + incertitudes éventuelles.

Sortie :
- Retourne uniquement le Markdown final de la page.
- Aucun commentaire avant ou après.
"""


@dataclass(frozen=True)
class RefinementResult:
    markdown: str
    applied: bool
    model_used: str
    reason: str = ""


def is_doubtful_page(raw_markdown: str) -> bool:
    """Return whether a page looks likely to benefit from selective refinement."""
    text = raw_markdown.strip()
    if not text:
        return True
    if "\ufffd" in text or "�" in text:
        return True
    if len(text) < 80:
        return True
    fences = len(re.findall(r"```", text))
    if fences % 2:
        return True
    if text.count("[?]") > 0:
        return True
    return False


def _question_markers(text: str) -> set[str]:
    patterns = re.findall(
        r"(?i)(?:\bQ\s*[-_.]?\s*\d+(?:\.\d+)*\b|\bQuestion\s+\d+\b|\bExercice\s+\d+\b)",
        text,
    )
    return {re.sub(r"\s+", "", marker).upper() for marker in patterns}


def _extract_markdown(response: str) -> str:
    text = response.strip()
    tagged = re.search(r"<markdown>(.*?)</markdown>", text, flags=re.DOTALL | re.IGNORECASE)
    if tagged:
        return tagged.group(1).strip()
    return text


def refine_ocr_page(
    image_path: str,
    raw_markdown: str,
    model_config: ProviderConfig,
    enabled: bool = True,
    mode: str = "all",
    inference_callback: Optional[Callable[[bool], None]] = None,
) -> RefinementResult:
    """Refine one OCR page, falling back safely to the pass-1 Markdown."""
    model_used = model_config.model
    if not enabled:
        return RefinementResult(raw_markdown, False, model_used, "disabled")

    if mode not in ("all", "selective"):
        mode = "all"
    if mode == "selective" and not is_doubtful_page(raw_markdown):
        return RefinementResult(raw_markdown, False, model_used, "not_doubtful")

    try:
        image_file = Path(image_path)
        image_data = image_file.read_bytes()
        suffix = image_file.suffix.lower()
        mime_type = "image/png" if suffix == ".png" else "image/jpeg"
        prompt = (
            "Voici le texte Markdown issu de la passe OCR 1 et l'image de la page correspondante.\n"
            "Raffine uniquement la mise en forme et la lecture fidèle de cette image.\n"
            "<markdown-passe-1>\n"
            f"{raw_markdown}\n"
            "</markdown-passe-1>"
        )
        response = ask_llm_with_image_data(
            model_config,
            image_data,
            mime_type,
            prompt,
            OCR_REFINEMENT_SYSTEM_PROMPT,
            inference_callback=inference_callback,
            timeout=600,
        )
    except Exception as error:
        return RefinementResult(
            raw_markdown,
            False,
            model_used,
            f"error:{type(error).__name__}",
        )

    refined = _extract_markdown(response)
    if not refined:
        return RefinementResult(raw_markdown, False, model_used, "empty_response")

    raw_markers = _question_markers(raw_markdown)
    refined_markers = _question_markers(refined)
    if raw_markers and not raw_markers.issubset(refined_markers):
        return RefinementResult(raw_markdown, False, model_used, "question_markers_lost")

    raw_length = len(raw_markdown.strip())
    refined_length = len(refined.strip())
    if raw_length >= 120 and refined_length < raw_length * 0.6:
        return RefinementResult(raw_markdown, False, model_used, "massive_truncation")

    return RefinementResult(refined, True, model_used, "applied")
