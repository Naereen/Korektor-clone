"""Configuration and transport helpers for Korektor's LLM providers.

This module centralizes the OpenAI-compatible HTTP contract used by OCR,
subject analysis, and automatic correction.  ``ProviderConfig`` stores an
endpoint, model name, authentication environment variable, and TLS policy;
``get_provider`` resolves named configurations while allowing callers to
override a model or URL for local deployments.

The transport helpers cover three payload shapes: text-only chat requests,
vision requests where PDF pages are rendered as base64 JPEG images, and
streaming chat requests that report progress through a callback.  Keeping
these concerns here prevents the workflow modules from duplicating headers,
timeouts, Qwen thinking options, response validation, and token estimation.
Provider-specific failures are deliberately propagated to the batch layers,
which decide whether to retry, reduce context, or stop processing.
"""

import base64
import io
import json
import logging
import os
import re
import time
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional, cast

import pymupdf
import requests
from PIL import Image

logger = logging.getLogger("korektor")


class LLMErrorCategory:
    MISSING_API_KEY = "missing_api_key"
    MODEL_NOT_FOUND = "model_not_found"
    TIMEOUT = "timeout"
    QUOTA = "quota"
    INVALID_JSON = "invalid_json"
    EMPTY_RESPONSE = "empty_response"
    CONTEXT_LENGTH_EXCEEDED = "context_length_exceeded"
    PROVIDER_REFUSAL = "provider_refusal"
    NETWORK_ERROR = "network_error"
    PROVIDER_UNAVAILABLE = "provider_unavailable"
    STREAMING_ERROR = "streaming_error"
    UNKNOWN_ERROR = "unknown_error"


@dataclass
class LLMProviderError(RuntimeError):
    """Safe, typed transport error exposed by Korektor's LLM helpers."""

    category: str
    message: str
    technical_message: str
    provider: str
    status_code: Optional[int] = None
    retryable: bool = False
    cause: Optional[BaseException] = None

    def __post_init__(self) -> None:
        self.message = truncate_technical_text(self.message, 500)
        self.technical_message = redact_llm_secrets(self.technical_message)
        RuntimeError.__init__(self, self.message)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "error": self.message,
            "category": self.category,
            "retryable": self.retryable,
        }


_SECRET_PATTERNS = (
    re.compile(r"(?i)(authorization\s*[:=]\s*)(?:bearer\s+)?[^\s,\"']+", re.ASCII),
    re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._~+/=-]+", re.ASCII),
    re.compile(r"(?i)((?:api[_ -]?key|token|secret)\s*[:=]\s*)[^\s,\"']+", re.ASCII),
)


def truncate_technical_text(text: Any, limit: int = 1000) -> str:
    """Return short, single-line technical text safe for logs."""
    if text is None:
        return ""
    value = str(text).replace("\r", " ").replace("\n", " ").strip()
    if len(value) > limit:
        return value[:limit] + "...[tronqué]"
    return value


def redact_llm_secrets(text: Any, provider: Optional["ProviderConfig"] = None) -> str:
    """Redact credentials and authorization material from technical text."""
    value = truncate_technical_text(text)
    for pattern in _SECRET_PATTERNS:
        value = pattern.sub(r"\1[MASQUÉ]", value)

    if provider is not None:
        api_key_env = getattr(provider, "api_key_env", None)
        if api_key_env:
            api_key = os.getenv(api_key_env)
            if api_key:
                value = value.replace(api_key, "[MASQUÉ]")
        if provider.name == "GOOGLE_GEMINI":
            api_key = os.getenv("GEMINI_API_KEY")
            if api_key:
                value = value.replace(api_key, "[MASQUÉ]")

    return value


def log_llm_provider_error(error: LLMProviderError) -> None:
    """Log a typed LLM error without response payloads or traceback text."""
    logger.error(
        "LLM provider error provider=%s category=%s status=%s retryable=%s technical=%s",
        error.provider,
        error.category,
        error.status_code if error.status_code is not None else "-",
        error.retryable,
        redact_llm_secrets(error.technical_message),
    )


def llm_error_http_status(error: LLMProviderError) -> int:
    """Map a provider category to a safe HTTP status for Korektor API responses."""
    return {
        LLMErrorCategory.MISSING_API_KEY: 401,
        LLMErrorCategory.MODEL_NOT_FOUND: 404,
        LLMErrorCategory.TIMEOUT: 504,
        LLMErrorCategory.QUOTA: 429,
        LLMErrorCategory.INVALID_JSON: 502,
        LLMErrorCategory.EMPTY_RESPONSE: 502,
        LLMErrorCategory.CONTEXT_LENGTH_EXCEEDED: 413,
        LLMErrorCategory.PROVIDER_REFUSAL: 422,
        LLMErrorCategory.NETWORK_ERROR: 502,
        LLMErrorCategory.PROVIDER_UNAVAILABLE: 503,
        LLMErrorCategory.STREAMING_ERROR: 502,
        LLMErrorCategory.UNKNOWN_ERROR: 502,
    }.get(error.category, 502)


@dataclass
class ProviderConfig:
    name: str
    url: str
    model: str
    api_key_env: Optional[str] = None
    verify_ssl: bool = True

    def api_key(self) -> str:
        """Return the configured API key, or a dummy key for local providers."""
        if not self.api_key_env:
            return "sk-dummy"  # Some providers require a non-empty string even if not checked
        api_key_from_env = os.getenv(self.api_key_env, "sk-dummy")
        # DEBUG:
        # print(f"Using API key from environment variable '{self.api_key_env}'")
        return api_key_from_env


# Registre des providers connus
PROVIDERS: Dict[str, ProviderConfig] = {
    "MISTRAL_LARGE": ProviderConfig(
        name="MISTRAL_LARGE",
        url="https://api.mistral.ai/v1/chat/completions",
        model="mistral-large-latest",
        # model="pixtral-12b-2409", # Using Pixtral for Vision capabilities
        api_key_env="MISTRAL_API_KEY",
    ),
    "MISTRAL_NEMO": ProviderConfig(
        name="MISTRAL_NEMO",
        url="https://api.mistral.ai/v1/chat/completions",
        model="open-mistral-nemo",
        api_key_env="MISTRAL_API_KEY",
    ),
    "MISTRAL_CODESTRAL": ProviderConfig(
        name="MISTRAL_CODESTRAL",
        url="https://codestral.mistral.ai/v1/chat/completions",
        model="codestral-latest",
        api_key_env="CODESTRAL_API_KEY",
    ),
    "LOCAL_QWEN_CODER": ProviderConfig(
        name="LOCAL_QWEN_CODER",
        url="http://127.0.0.1:8080/v1/chat/completions",
        model="qwen3-32b-instruct",
        api_key_env=None,
    ),
    "IRMA_LLMCODE": ProviderConfig(
        name="IRMA_LLMCODE",
        url="http://llmcode.math.unistra.fr:8090/v1/chat/completions",
        model="qwen2.5-coder-instruct",
        api_key_env=None,
    ),
    # "PALGANIA_QWEN3": ProviderConfig(
    #     name="PALGANIA_QWEN3",
    #     url="https://palgania.ovh:8106/v1/chat/completions",
    #     model="Qwen3-30B",
    #     api_key_env="TEXTSYNTH_API_KEY",
    #     verify_ssl=False,
    # ),
    # https://www.ilaas.fr/liste-des-modeles-llms/
    "ILAAS_OSS_GEMMA": ProviderConfig(
        name="ILAAS_OSS_GEMMA",
        url="https://llm.ilaas.fr/v1/chat/completions",
        model="gemma-4-31b",
        api_key_env="ILAAS_API_KEY",
    ),
    "ILAAS_OSS_MISTRAL": ProviderConfig(
        name="ILAAS_OSS_MISTRAL",
        url="https://llm.ilaas.fr/v1/chat/completions",
        model="mistral-small-4-119b",
        api_key_env="ILAAS_API_KEY",
    ),
    "ILAAS_OSS_QWEN": ProviderConfig(
        name="ILAAS_OSS_QWEN",
        url="https://llm.ilaas.fr/v1/chat/completions",
        model="qwen-3.6-35b-instruct",
        api_key_env="ILAAS_API_KEY",
    ),
    # https://aistudio.google.com/docs/latest-model
    "GOOGLE_GEMINI_NEON": ProviderConfig(
        name="GOOGLE_GEMINI_NEON",
        url="https://generativelanguage.googleapis.com",
        model="gemini-4-neon",
        api_key_env="GEMINI_API_KEY",
    ),
    "GOOGLE_GEMINI_CARBON": ProviderConfig(
        name="GOOGLE_GEMINI_CARBON",
        url="https://generativelanguage.googleapis.com",
        model="gemini-4-carbon",
        api_key_env="GEMINI_API_KEY",
    ),
    "GOOGLE_GEMINI_HYDROGEN": ProviderConfig(
        name="GOOGLE_GEMINI_HYDROGEN",
        url="https://generativelanguage.googleapis.com",
        model="gemini-4-hydrogen",
        api_key_env="GEMINI_API_KEY",
    ),
    "GOOGLE_GEMINI": ProviderConfig(
        name="GOOGLE_GEMINI",
        url="https://generativelanguage.googleapis.com",
        model="gemini-3.5-flash-lite",
        api_key_env="GEMINI_API_KEY",
    ),
    "OPENAI_MODEL": ProviderConfig(
        name="OPENAI_MODEL",
        url="https://api.openai.com/v1/chat/completions",
        model="gpt-4.1",
        api_key_env="OPENAI_API_KEY",
    ),
    "NVIDIA_MODEL": ProviderConfig(
        name="NVIDIA_MODEL",
        url="https://integrate.api.nvidia.com/v1/chat/completions",
        model="nvidia/nemotron-3-nano-30b-a3b",
        api_key_env="NVIDIA_API_KEY",
    ),
    "UNISTRA_QWEN": ProviderConfig(
        name="UNISTRA_QWEN",
        url="https://conversation.ia.unistra.fr/api/v1/chat/completions",
        model="chat-qwen",
        api_key_env="UNISTRA_API_KEY",
    ),
    "GB10B_QWEN36": ProviderConfig(
        name="GB10B_QWEN36",
        url="http://127.0.0.1:6806/v1/chat/completions",
        model="qwen36",
        api_key_env=None,
    ),
    "GB10B_QWEN": ProviderConfig(
        name="GB10B_QWEN",
        url="http://localhost:6806/v1/chat/completions",
        model="qwen36",
        api_key_env=None,
    ),
}

# DEFAULT_PROVIDER = "MISTRAL_CODESTRAL"
# DEFAULT_PROVIDER = "IRMA_LLMCODE"
# DEFAULT_PROVIDER = "UNISTRA_QWEN"
# DEFAULT_PROVIDER = "GB10B_QWEN"
# DEFAULT_PROVIDER = "MISTRAL_NEMO"
# DEFAULT_PROVIDER = "LOCAL_QWEN_CODER"
# DEFAULT_PROVIDER = "MISTRAL_LARGE"
# # DEFAULT_PROVIDER = "PALGANIA_QWEN3"

DEFAULT_PROVIDER = "ILAAS_OSS_GEMMA"
DEFAULT_PROVIDER = "ILAAS_OSS_MISTRAL"
DEFAULT_PROVIDER = "ILAAS_OSS_QWEN"
DEFAULT_PROVIDER = "ILAAS_OSS_GEMMA"

DEFAULT_PROVIDER = "GOOGLE_GEMINI_CARBON"
DEFAULT_PROVIDER = "GOOGLE_GEMINI_HYDROGEN"
DEFAULT_PROVIDER = "GOOGLE_GEMINI_NEON"
DEFAULT_PROVIDER = "GOOGLE_GEMINI"

ACTIVE_PROVIDER = DEFAULT_PROVIDER


def get_provider(
    name: Optional[str] = None,
    override_model: Optional[str] = None,
    override_url: Optional[str] = None,
    api_key: Optional[str] = None,
) -> ProviderConfig:
    """Retourne la configuration d'un provider.

    Args:
        name: Nom du provider dans PROVIDERS (None => provider par défaut actif)
        override_model: Remplace le nom de modèle si fourni
        override_url: Remplace l'URL si fourni
        api_key: Forcer une clé spécifique (sinon variable d'env)
    """
    if name is None:
        name = ACTIVE_PROVIDER
    if name not in PROVIDERS:
        raise ValueError(
            f"Provider inconnu: {name}. Providers disponibles: {list(PROVIDERS.keys())}"
        )

    base = PROVIDERS[name]
    model = override_model or base.model
    url = override_url or base.url

    # Create a new instance, but we can't just pass api_key to __init__ because it's not a field
    # We'll rely on the property or the user manual check.
    # To support overrides, we might return a customized object or just use the base.
    # For now, we return base modified.

    return ProviderConfig(
        name=name,
        url=url,
        model=model,
        api_key_env=base.api_key_env,
        verify_ssl=base.verify_ssl,
    )


def set_default_provider(name: str) -> None:
    """Set the application-wide provider used by calls without an explicit name."""
    if name not in PROVIDERS:
        raise ValueError(f"Provider inconnu: {name}")
    global ACTIVE_PROVIDER
    ACTIVE_PROVIDER = name


def _is_gemini(provider: ProviderConfig) -> bool:
    return provider.name == "GOOGLE_GEMINI"


def _required_api_key(provider: ProviderConfig) -> str:
    api_key_env = getattr(provider, "api_key_env", None)
    if not api_key_env:
        api_key_method = getattr(provider, "api_key", None)
        if callable(api_key_method):
            return str(cast(Callable[[], str], api_key_method)())
        return "sk-dummy"
    api_key = os.getenv(api_key_env)
    if not api_key or api_key == "sk-dummy":
        raise LLMProviderError(
            category=LLMErrorCategory.MISSING_API_KEY,
            message=f"Clé API {provider.name} absente ou non configurée.",
            technical_message=f"Variable d'environnement {api_key_env} absente.",
            provider=provider.name,
            retryable=False,
        )
    return api_key


def _status_code_from(error: BaseException, response_payload: Any = None) -> Optional[int]:
    for candidate in (
        getattr(error, "status_code", None),
        getattr(error, "http_status", None),
        getattr(error, "code", None),
    ):
        if isinstance(candidate, int):
            return candidate
        if isinstance(candidate, str) and candidate.isdigit():
            return int(candidate)

    response = getattr(error, "response", None)
    candidate = getattr(response, "status_code", None)
    if isinstance(candidate, int):
        return candidate

    if isinstance(response_payload, dict):
        candidate = response_payload.get("status")
        if isinstance(candidate, int):
            return candidate
        candidate = response_payload.get("code")
        if isinstance(candidate, int):
            return candidate
    return None


def _error_payload_text(payload: Any) -> str:
    if isinstance(payload, dict):
        error_payload = payload.get("error")
        if isinstance(error_payload, dict):
            parts = (
                error_payload.get("message"),
                error_payload.get("type"),
                error_payload.get("code"),
                error_payload.get("status"),
            )
            return " ".join(str(part) for part in parts if part)
        for key in ("message", "detail", "error", "status", "code"):
            if payload.get(key):
                return str(payload[key])
    if isinstance(payload, list):
        return " ".join(str(item) for item in payload[:3])
    return truncate_technical_text(payload)


def classify_llm_error(
    error: BaseException,
    provider: ProviderConfig,
    status_code: Optional[int] = None,
    response_payload: Any = None,
) -> LLMProviderError:
    """Classify provider and transport failures into a safe typed error."""
    if isinstance(error, LLMProviderError):
        return error

    effective_status = status_code or _status_code_from(error, response_payload)
    text = " ".join(
        part
        for part in (
            str(error),
            _error_payload_text(response_payload),
        )
        if part
    ).lower()

    technical = redact_llm_secrets(
        f"{type(error).__name__}: {truncate_technical_text(text)}",
        provider,
    )

    if effective_status in (401,):
        category = LLMErrorCategory.MISSING_API_KEY
        message = f"Authentification refusée par le fournisseur {provider.name}."
        retryable = False
    elif effective_status == 404 or any(
        marker in text
        for marker in ("model_not_found", "model does not exist", "unknown model", "not found")
    ):
        category = LLMErrorCategory.MODEL_NOT_FOUND
        message = f"Le modèle « {provider.model} » est introuvable chez le fournisseur."
        retryable = False
    elif effective_status == 429 or any(
        marker in text
        for marker in ("resource exhausted", "quota", "credit", "rate limit", "too many requests")
    ):
        category = LLMErrorCategory.QUOTA
        message = "Quota ou crédits du fournisseur LLM épuisés. Réessayez plus tard."
        retryable = True
    elif effective_status == 413 or any(
        marker in text
        for marker in (
            "context length",
            "context window",
            "too many tokens",
            "maximum context",
            "request entity too large",
            "payload too large",
            "input is too long",
        )
    ):
        category = LLMErrorCategory.CONTEXT_LENGTH_EXCEEDED
        message = "Le contenu envoyé dépasse la taille maximale acceptée par le modèle."
        retryable = True
    elif any(
        marker in text
        for marker in (
            "safety",
            "blocked",
            "block_reason",
            "finish_reason",
            "prompt_feedback",
            "refus",
            "filtered",
            "policy violation",
            "content filter",
        )
    ):
        category = LLMErrorCategory.PROVIDER_REFUSAL
        message = "Le fournisseur a refusé ou filtré cette demande."
        retryable = False
    elif isinstance(error, (requests.exceptions.Timeout, TimeoutError)):
        category = LLMErrorCategory.TIMEOUT
        message = "Le fournisseur LLM met trop longtemps à répondre."
        retryable = True
    elif isinstance(error, requests.exceptions.ConnectionError) or any(
        marker in text
        for marker in (
            "connection refused",
            "connection reset",
            "name resolution",
            "dns",
            "network unreachable",
            "network unavailable",
            "temporary failure",
            "broken pipe",
        )
    ):
        category = LLMErrorCategory.NETWORK_ERROR
        message = "Impossible de joindre le fournisseur LLM."
        retryable = True
    elif effective_status in (502, 503, 504) or any(
        marker in text
        for marker in ("bad gateway", "service unavailable", "upstream", "server error")
    ):
        category = LLMErrorCategory.PROVIDER_UNAVAILABLE
        message = "Le fournisseur LLM est temporairement indisponible."
        retryable = True
    elif isinstance(error, (json.JSONDecodeError, UnicodeDecodeError)):
        category = LLMErrorCategory.INVALID_JSON
        message = "Le fournisseur a renvoyé une réponse JSON invalide."
        retryable = True
    elif effective_status == 403:
        if any(
            marker in text for marker in ("api key", "authorization", "unauthorized", "permission")
        ):
            category = LLMErrorCategory.MISSING_API_KEY
            message = f"Clé API {provider.name} absente ou invalide."
            retryable = False
        else:
            category = LLMErrorCategory.PROVIDER_REFUSAL
            message = "Le fournisseur a refusé cette demande."
            retryable = False
    else:
        category = LLMErrorCategory.UNKNOWN_ERROR
        message = "Le fournisseur LLM a rencontré une erreur."
        retryable = False

    return LLMProviderError(
        category=category,
        message=message,
        technical_message=technical,
        provider=provider.name,
        status_code=effective_status,
        retryable=retryable,
        cause=error,
    )


def _http_error(
    provider: ProviderConfig,
    response: Any,
) -> LLMProviderError:
    status_code = getattr(response, "status_code", None)
    payload = None
    try:
        payload = response.json()
    except (ValueError, TypeError, json.JSONDecodeError):
        payload = getattr(response, "text", None)
    text = _error_payload_text(payload)
    return classify_llm_error(
        requests.HTTPError(f"HTTP {status_code}: {text}", response=response),
        provider,
        status_code=status_code if isinstance(status_code, int) else None,
        response_payload=payload,
    )


def _ask_gemini(
    provider: ProviderConfig,
    prompt_text: str,
    system_prompt: str,
    image_parts: Optional[List[tuple[bytes, str]]] = None,
) -> str:
    """Call the official Gemini SDK without exposing credentials in failures."""
    contents: List[Any] = [prompt_text]
    for image_data, mime_type in image_parts or []:
        contents.append((image_data, mime_type))
    return _ask_gemini_contents(provider, contents, system_prompt)


def _ask_gemini_contents(
    provider: ProviderConfig,
    content_parts: List[Any],
    system_prompt: str,
) -> str:
    """Call Gemini with text and binary image parts in their original order."""
    api_key = _required_api_key(provider)

    try:
        from google import genai
        from google.genai import types

        contents = [
            (
                types.Part.from_bytes(data=part[0], mime_type=part[1])
                if isinstance(part, tuple)
                else part
            )
            for part in content_parts
        ]

        client = genai.Client(api_key=api_key)
        response = client.models.generate_content(
            model=provider.model,
            contents=contents,
            config=types.GenerateContentConfig(system_instruction=system_prompt),
        )
        text = getattr(response, "text", None)
        if text is None or not str(text).strip():
            structured = {
                "prompt_feedback": getattr(response, "prompt_feedback", None),
                "candidates": getattr(response, "candidates", None),
            }
            refusal_text = truncate_technical_text(
                repr(structured),
                500,
            )
            if any(
                marker in refusal_text.lower()
                for marker in ("safety", "blocked", "recitation", "finishreason")
            ):
                raise LLMProviderError(
                    category=LLMErrorCategory.PROVIDER_REFUSAL,
                    message="Le fournisseur a refusé ou filtré cette demande.",
                    technical_message=redact_llm_secrets(refusal_text, provider),
                    provider=provider.name,
                    retryable=False,
                )
            raise LLMProviderError(
                category=LLMErrorCategory.EMPTY_RESPONSE,
                message="Le fournisseur LLM a renvoyé une réponse vide.",
                technical_message="Gemini response.text was None or empty.",
                provider=provider.name,
                retryable=True,
            )
        return str(text)
    except LLMProviderError as error:
        log_llm_provider_error(error)
        raise
    except ImportError as error:
        classified = classify_llm_error(error, provider)
        classified.category = LLMErrorCategory.PROVIDER_UNAVAILABLE
        classified.message = "Le fournisseur Gemini n'est pas disponible dans l'environnement."
        classified.retryable = True
        log_llm_provider_error(classified)
        raise classified from None
    except Exception as error:
        classified = classify_llm_error(error, provider)
        log_llm_provider_error(classified)
        raise classified from None


def ask_llm_with_image_data(
    provider: ProviderConfig,
    image_data: bytes,
    mime_type: str,
    prompt_text: str,
    system_prompt: str,
    inference_callback: Optional[Callable[[bool], None]] = None,
    timeout: int = 600,
) -> str:
    """Send prompt and image bytes through the selected provider transport."""
    return ask_llm_with_user_content(
        provider,
        [
            {"type": "text", "text": prompt_text},
            {"type": "image_data", "data": image_data, "mime_type": mime_type},
        ],
        system_prompt,
        inference_callback=inference_callback,
        timeout=timeout,
    )


def ask_llm_with_user_content(
    provider: ProviderConfig,
    user_content: List[Dict[str, Any]],
    system_prompt: str,
    inference_callback: Optional[Callable[[bool], None]] = None,
    timeout: int = 600,
) -> str:
    """Send ordered text and image content through the selected provider."""
    if inference_callback:
        inference_callback(True)
    try:
        if _is_gemini(provider):
            content_parts = []
            for item in user_content:
                if item.get("type") == "text":
                    content_parts.append(item["text"])
                elif item.get("type") == "image_data":
                    content_parts.append((item["data"], item["mime_type"]))
                elif item.get("type") == "image_url":
                    data_url = item["image_url"]["url"]
                    mime_type, encoded_image = data_url.split(";base64,", 1)
                    content_parts.append(
                        (base64.b64decode(encoded_image), mime_type.removeprefix("data:"))
                    )
                else:
                    raise LLMProviderError(
                        category=LLMErrorCategory.UNKNOWN_ERROR,
                        message="La demande multimodale est invalide.",
                        technical_message="Unsupported user_content item type.",
                        provider=provider.name,
                        retryable=False,
                    )
            return _ask_gemini_contents(provider, content_parts, system_prompt)

        _required_api_key(provider)
        openai_user_content = []
        for item in user_content:
            if item.get("type") == "image_data":
                image_b64 = base64.b64encode(item["data"]).decode("utf-8")
                openai_user_content.append(
                    {
                        "type": "image_url",
                        "image_url": {
                            "url": f"data:{item['mime_type']};base64,{image_b64}",
                            "detail": "high",
                        },
                    }
                )
            else:
                openai_user_content.append(item)
        payload = {
            "model": provider.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": openai_user_content},
            ],
        }
        response = requests.post(
            provider.url,
            json=payload,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {provider.api_key()}",
            },
            timeout=timeout,
            verify=provider.verify_ssl,
        )
        try:
            status_code = getattr(response, "status_code", 200)
            if isinstance(status_code, int) and status_code >= 400:
                raise _http_error(provider, response)

            try:
                result_json = response.json()
            except (
                json.JSONDecodeError,
                requests.exceptions.JSONDecodeError,
                ValueError,
                TypeError,
            ) as error:
                classified = classify_llm_error(error, provider)
                classified.category = LLMErrorCategory.INVALID_JSON
                classified.message = "Le fournisseur a renvoyé une réponse JSON invalide."
                log_llm_provider_error(classified)
                raise classified

            content = result_json["choices"][0]["message"]["content"]
            if content is None or not str(content).strip():
                error = LLMProviderError(
                    category=LLMErrorCategory.EMPTY_RESPONSE,
                    message="Le fournisseur LLM a renvoyé une réponse vide.",
                    technical_message="The provider returned no choices message content.",
                    provider=provider.name,
                    status_code=status_code if isinstance(status_code, int) else None,
                    retryable=True,
                )
                log_llm_provider_error(error)
                raise error
            return content
        except LLMProviderError as error:
            log_llm_provider_error(error)
            raise
        except (KeyError, IndexError, TypeError) as error:
            classified = classify_llm_error(error, provider)
            classified.category = LLMErrorCategory.INVALID_JSON
            classified.message = "Le fournisseur a renvoyé une réponse JSON invalide."
            log_llm_provider_error(classified)
            raise classified
    except LLMProviderError as error:
        log_llm_provider_error(error)
        raise
    except (requests.exceptions.Timeout, TimeoutError) as error:
        classified = classify_llm_error(error, provider)
        log_llm_provider_error(classified)
        raise classified
    except requests.exceptions.ConnectionError as error:
        classified = classify_llm_error(error, provider)
        log_llm_provider_error(classified)
        raise classified
    except requests.exceptions.RequestException as error:
        classified = classify_llm_error(error, provider)
        log_llm_provider_error(classified)
        raise classified
    except Exception as error:
        classified = classify_llm_error(error, provider)
        log_llm_provider_error(classified)
        raise classified
    finally:
        if inference_callback:
            inference_callback(False)


def _render_pdf_page_jpeg(page: pymupdf.Page, dpi: int = 150, jpg_quality: int = 85) -> bytes:
    """Render one PDF page at the requested DPI as a JPEG limited to 1800 px."""
    pix = page.get_pixmap(matrix=pymupdf.Matrix(dpi / 72, dpi / 72), alpha=False)
    image = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    image.thumbnail((1800, 1800), Image.Resampling.LANCZOS)
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=jpg_quality, optimize=True)
    return buffer.getvalue()


def pdf_to_base64_images(
    pdf_path: str,
    dpi: int = 150,
    jpg_quality: int = 85,
) -> List[str]:
    """Convert all PDF pages to capped, optimized base64 JPEG images in memory."""
    with pymupdf.open(pdf_path) as doc:
        return [
            base64.b64encode(_render_pdf_page_jpeg(page, dpi, jpg_quality)).decode("utf-8")
            for page in doc
        ]


def ask_llm_with_pdf(
    provider: ProviderConfig,
    pdf_path: str,
    prompt_text: str,
    system_prompt: str = "Tu es une IA expert en OCR et transcription manuscrite. Tu dois transcrire fidèlement le texte. Pas de bavardage.",
    inference_callback: Optional[Callable[[bool], None]] = None,
) -> str:
    """Envoie un PDF (converti en images) à l'API LLM Vision."""

    # 1. Convertir le PDF en images
    print(f"Conversion du PDF {pdf_path} en images...")
    images_b64 = pdf_to_base64_images(pdf_path)

    if _is_gemini(provider):
        try:
            if inference_callback:
                inference_callback(True)
            content_parts: List[Any] = [prompt_text]
            for page_number, image in enumerate(images_b64, start=1):
                content_parts.extend(
                    [f"Page {page_number}", (base64.b64decode(image), "image/jpeg")]
                )
            return _ask_gemini_contents(provider, content_parts, system_prompt)
        finally:
            if inference_callback:
                inference_callback(False)

    # 2. Construire le contenu message utilisateur
    # Format standard OpenAI Vision: [{"type": "text", ...}, {"type": "image_url", ...}]
    user_content: List[Dict[str, Any]] = [{"type": "text", "text": prompt_text}]

    for page_number, b64_img in enumerate(images_b64, start=1):
        user_content.append({"type": "text", "text": f"Page {page_number}"})
        user_content.append(
            {
                "type": "image_url",
                "image_url": {
                    "url": f"data:image/jpeg;base64,{b64_img}",
                    "detail": "high",
                },
            }
        )

    payload = {
        "model": provider.model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_content},
        ],
    }

    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {provider.api_key()}",
    }

    print(f"Envoi de la requête à {provider.url} (Modèle: {provider.model})...")

    try:
        if inference_callback:
            inference_callback(True)
        try:
            _required_api_key(provider)
            response = requests.post(
                provider.url,
                json=payload,
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {_required_api_key(provider)}",
                },
                timeout=600,
                verify=provider.verify_ssl,
            )
        finally:
            if inference_callback:
                inference_callback(False)
        status_code = getattr(response, "status_code", 200)
        if isinstance(status_code, int) and status_code >= 400:
            raise _http_error(provider, response)
        try:
            result_json = response.json()
        except (
            json.JSONDecodeError,
            requests.exceptions.JSONDecodeError,
            ValueError,
            TypeError,
        ) as error:
            classified = classify_llm_error(error, provider)
            classified.category = LLMErrorCategory.INVALID_JSON
            classified.message = "Le fournisseur a renvoyé une réponse JSON invalide."
            log_llm_provider_error(classified)
            raise classified
        try:
            content = result_json["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as error:
            classified = classify_llm_error(error, provider, response_payload=result_json)
            classified.category = LLMErrorCategory.INVALID_JSON
            classified.message = "Le fournisseur a renvoyé une réponse JSON invalide."
            log_llm_provider_error(classified)
            raise classified
        if content is None or not str(content).strip():
            error = LLMProviderError(
                category=LLMErrorCategory.EMPTY_RESPONSE,
                message="Le fournisseur LLM a renvoyé une réponse vide.",
                technical_message="The provider returned no choices message content.",
                provider=provider.name,
                status_code=status_code if isinstance(status_code, int) else None,
                retryable=True,
            )
            log_llm_provider_error(error)
            raise error
        return content

    except LLMProviderError as error:
        log_llm_provider_error(error)
        raise
    except (requests.exceptions.Timeout, TimeoutError) as error:
        classified = classify_llm_error(error, provider)
        log_llm_provider_error(classified)
        raise classified
    except requests.exceptions.ConnectionError as error:
        classified = classify_llm_error(error, provider)
        log_llm_provider_error(classified)
        raise classified
    except requests.exceptions.RequestException as error:
        classified = classify_llm_error(error, provider)
        log_llm_provider_error(classified)
        raise classified
    except Exception as error:
        classified = classify_llm_error(error, provider)
        log_llm_provider_error(classified)
        raise classified


def ask_llm_with_image(
    provider: ProviderConfig,
    image_path: str,
    prompt_text: str,
    system_prompt: str,
    inference_callback: Optional[Callable[[bool], None]] = None,
) -> str:
    """Send one PNG crop to an OpenAI-compatible vision endpoint."""
    with open(image_path, "rb") as image_file:
        image_data = image_file.read()
    return ask_llm_with_image_data(
        provider,
        image_data,
        "image/png",
        prompt_text,
        system_prompt,
        inference_callback=inference_callback,
    )


# Enable or disable the "thinking" mode for the LLM calls
# THINKING_ENABLED_DEFAULT = False
THINKING_ENABLED_DEFAULT = True


def ask_llm(
    provider: ProviderConfig,
    prompt_text: str,
    system_prompt: str = "Tu es une IA utile.",
    thinking: bool = THINKING_ENABLED_DEFAULT,
) -> str:
    """Envoie une requête texte simple à l'API LLM."""

    if _is_gemini(provider):
        return _ask_gemini(provider, prompt_text, system_prompt)

    try:
        _required_api_key(provider)
        payload = {
            "model": provider.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": prompt_text},
            ],
        }
        if "QWEN" in provider.model.upper():
            payload["chat_template_kwargs"] = {"enable_thinking": thinking}

        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {_required_api_key(provider)}",
        }
        print(f"Envoi de la requête à {provider.url} (Modèle: {provider.model})...")

        response = requests.post(
            provider.url,
            json=payload,
            headers=headers,
            timeout=600,
            verify=provider.verify_ssl,
        )
        status_code = getattr(response, "status_code", 200)
        if isinstance(status_code, int) and status_code >= 400:
            raise _http_error(provider, response)

        try:
            result_json = response.json()
        except (
            json.JSONDecodeError,
            requests.exceptions.JSONDecodeError,
            ValueError,
            TypeError,
        ) as error:
            classified = classify_llm_error(error, provider)
            classified.category = LLMErrorCategory.INVALID_JSON
            classified.message = "Le fournisseur a renvoyé une réponse JSON invalide."
            log_llm_provider_error(classified)
            raise classified

        if "choices" not in result_json:
            classified = classify_llm_error(
                ValueError("API returned unexpected format"),
                provider,
                response_payload=result_json,
            )
            classified.category = LLMErrorCategory.INVALID_JSON
            classified.message = "Le fournisseur a renvoyé une réponse JSON invalide."
            log_llm_provider_error(classified)
            raise classified

        content = result_json["choices"][0]["message"]["content"]
        if content is None or not str(content).strip():
            error = LLMProviderError(
                category=LLMErrorCategory.EMPTY_RESPONSE,
                message="Le fournisseur LLM a renvoyé une réponse vide.",
                technical_message="The provider returned no choices message content.",
                provider=provider.name,
                status_code=status_code if isinstance(status_code, int) else None,
                retryable=True,
            )
            log_llm_provider_error(error)
            raise error
        return content
    except LLMProviderError as error:
        log_llm_provider_error(error)
        raise
    except (requests.exceptions.Timeout, TimeoutError) as error:
        classified = classify_llm_error(error, provider)
        log_llm_provider_error(classified)
        raise classified
    except requests.exceptions.ConnectionError as error:
        classified = classify_llm_error(error, provider)
        log_llm_provider_error(classified)
        raise classified
    except requests.exceptions.RequestException as error:
        classified = classify_llm_error(error, provider)
        log_llm_provider_error(classified)
        raise classified
    except Exception as error:
        classified = classify_llm_error(error, provider)
        log_llm_provider_error(classified)
        raise classified


def estimate_text_tokens(text: str) -> int:
    """Estime le nombre de tokens dans un texte."""
    try:
        import tiktoken

        enc = tiktoken.get_encoding("cl100k_base")
        return len(enc.encode(text))
    except ImportError:
        # Fallback : 1 token ≈ 4 caractères
        return len(text) // 4


def ask_llm_with_progress(
    provider: ProviderConfig,
    prompt_text: str,
    system_prompt: str = "Tu es une IA utile.",
    thinking: bool = THINKING_ENABLED_DEFAULT,
    progress_callback: Optional[Callable[[str], None]] = None,
    inference_callback: Optional[Callable[[bool], None]] = None,
) -> str:
    """
    Appelle le LLM en mode streaming avec suivi de progression.

    Args:
        provider: Configuration du provider LLM
        prompt_text: Texte du prompt
        system_prompt: Prompt système
        thinking: Activer le mode thinking
        progress_callback: Fonction pour afficher la progression (message: str)

    Returns:
        str: Réponse complète du LLM
    """
    # 1. Compter les tokens du prompt
    prompt_tokens = estimate_text_tokens(prompt_text)
    if progress_callback:
        progress_callback(f"[Tokens envoyés: {prompt_tokens}]")

    if _is_gemini(provider):
        try:
            if inference_callback:
                inference_callback(True)
            result = _ask_gemini(provider, prompt_text, system_prompt)
            if progress_callback:
                progress_callback(f"[Total: {estimate_text_tokens(result)} tokens reçus]")
            return result
        finally:
            if inference_callback:
                inference_callback(False)

    # 2. Préparer le payload avec stream=True
    try:
        api_key = _required_api_key(provider)
        payload = {
            "model": provider.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": prompt_text},
            ],
            "stream": True,
        }
        if "QWEN" in provider.model.upper():
            payload["chat_template_kwargs"] = {"enable_thinking": thinking}

        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        }

        full_response = ""
        received_tokens = 0
        last_log_time = time.time()
        streaming_parse_errors = 0

        if inference_callback:
            inference_callback(True)
        with requests.post(
            provider.url,
            json=payload,
            headers=headers,
            stream=True,
            timeout=600,
            verify=provider.verify_ssl,
        ) as response:
            status_code = getattr(response, "status_code", 200)
            if isinstance(status_code, int) and status_code >= 400:
                raise _http_error(provider, response)

            for chunk in response.iter_lines():
                if not chunk:
                    continue

                # Gérer le format SSE (Server-Sent Events) : "data: {json}"
                chunk_str = chunk.decode("utf-8")

                # Ignorer les chunks [DONE] et les lignes vides
                if chunk_str.strip() == "[DONE]":
                    break

                # Enlever le préfixe "data: " s'il est présent
                if chunk_str.startswith("data: "):
                    chunk_str = chunk_str[6:]  # Enlever "data: " (6 caractères)

                try:
                    chunk_data = json.loads(chunk_str)
                    if isinstance(chunk_data, dict) and "error" in chunk_data:
                        classified = classify_llm_error(
                            requests.RequestException("Provider streaming error"),
                            provider,
                            status_code=(
                                chunk_data["error"].get("code")
                                if isinstance(chunk_data["error"], dict)
                                else None
                            ),
                            response_payload=chunk_data,
                        )
                        log_llm_provider_error(classified)
                        raise classified
                    if "choices" in chunk_data and len(chunk_data["choices"]) > 0:
                        content = chunk_data["choices"][0].get("delta", {}).get("content", "")
                        if content:
                            full_response += content
                            received_tokens += estimate_text_tokens(content)

                            # Log au premier chunk et périodiquement (10s ou 20 tokens)
                            current_time = time.time()
                            if (received_tokens > 0 and received_tokens % 20 == 0) or (
                                current_time - last_log_time >= 10
                            ):
                                if progress_callback:
                                    progress_callback(f"[{received_tokens} tokens reçus]")
                                last_log_time = current_time
                except json.JSONDecodeError:
                    streaming_parse_errors += 1

        if streaming_parse_errors and not full_response.strip():
            error = LLMProviderError(
                category=LLMErrorCategory.STREAMING_ERROR,
                message="La réponse du fournisseur a été interrompue pendant le streaming.",
                technical_message=f"{streaming_parse_errors} SSE chunk(s) contained invalid JSON.",
                provider=provider.name,
                retryable=True,
            )
            log_llm_provider_error(error)
            raise error
        if not full_response.strip():
            error = LLMProviderError(
                category=LLMErrorCategory.EMPTY_RESPONSE,
                message="Le fournisseur LLM a renvoyé une réponse vide.",
                technical_message="Streaming completed without non-empty content.",
                provider=provider.name,
                retryable=True,
            )
            log_llm_provider_error(error)
            raise error

        if progress_callback:
            progress_callback(f"[Total: {received_tokens} tokens reçus]")
        return full_response
    except LLMProviderError as error:
        if progress_callback:
            progress_callback(f"[Erreur: {error.message}]")
        log_llm_provider_error(error)
        raise
    except (requests.exceptions.Timeout, TimeoutError) as error:
        classified = classify_llm_error(error, provider)
        if progress_callback:
            progress_callback(f"[Erreur: {classified.message}]")
        log_llm_provider_error(classified)
        raise classified
    except requests.exceptions.ConnectionError as error:
        classified = classify_llm_error(error, provider)
        if progress_callback:
            progress_callback(f"[Erreur: {classified.message}]")
        log_llm_provider_error(classified)
        raise classified
    except requests.exceptions.RequestException as error:
        classified = classify_llm_error(error, provider)
        if progress_callback:
            progress_callback(f"[Erreur: {classified.message}]")
        log_llm_provider_error(classified)
        raise classified
    except Exception as error:
        classified = classify_llm_error(error, provider)
        if progress_callback:
            progress_callback(f"[Erreur: {classified.message}]")
        log_llm_provider_error(classified)
        raise classified
    finally:
        if inference_callback:
            inference_callback(False)


__all__ = [
    "ProviderConfig",
    "LLMProviderError",
    "LLMErrorCategory",
    "classify_llm_error",
    "redact_llm_secrets",
    "truncate_technical_text",
    "log_llm_provider_error",
    "llm_error_http_status",
    "PROVIDERS",
    "get_provider",
    "set_default_provider",
    "DEFAULT_PROVIDER",
    "ask_llm_with_pdf",
    "ask_llm_with_image",
    "ask_llm_with_image_data",
    "ask_llm_with_user_content",
    "ask_llm",
    "ask_llm_with_progress",
]
