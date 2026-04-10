"""Gemini API helpers (google-genai SDK) for Part A vision + Part B JSON."""

from __future__ import annotations

import json
import os
import random
import re
import time
from typing import Any

from google import genai
from google.genai import errors as genai_errors
from google.genai import types

from poster.config import GEMINI_MODEL


def _verbose_enabled() -> bool:
    return os.environ.get("POSTER_VERBOSE", "1").strip().lower() not in {"0", "false", "no", "off"}


def _vlog(msg: str) -> None:
    if _verbose_enabled():
        print(msg, flush=True)


# Image-generation / "Nano Banana" model ids typically reject response_mime_type=application/json.
def _model_supports_response_json(model: str) -> bool:
    if os.environ.get("GEMINI_FORCE_RESPONSE_JSON", "").lower() in ("1", "true", "yes"):
        return True
    # Nano Banana and other image-native ids do not enable response JSON mode on the API.
    if "image" in model.lower():
        return False
    return True


_JSON_ONLY_SUFFIX = (
    "\n\nRespond with a single JSON object only. No markdown fences, no commentary before or after."
)


def _api_key() -> str:
    key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not key:
        raise ValueError(
            "Set GEMINI_API_KEY or GOOGLE_API_KEY (Google AI Studio / Gemini API key)."
        )
    return key


def _parse_json_text(text: str) -> dict[str, Any]:
    text = text.strip()
    if not text:
        raise RuntimeError("Empty response from Gemini")
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    m = re.search(r"```(?:json)?\s*(\{[\s\S]*?\})\s*```", text)
    if m:
        return json.loads(m.group(1))
    m = re.search(r"\{[\s\S]*\}", text)
    if m:
        return json.loads(m.group(0))
    raise json.JSONDecodeError("No JSON object found in model response", text, 0)


def _is_json_mode_rejected(exc: genai_errors.ClientError) -> bool:
    msg = ((exc.message or "") + " " + str(exc.details or "")).lower()
    return exc.code == 400 and ("json mode" in msg or "json" in msg and "not enabled" in msg)


def _is_transient_api_error(exc: Exception) -> bool:
    code = getattr(exc, "code", None)
    if code in {408, 409, 429, 500, 502, 503, 504}:
        return True
    msg = (str(exc) or "").lower()
    transient_markers = (
        "unavailable",
        "timeout",
        "timed out",
        "temporar",
        "rate limit",
        "resource exhausted",
        "deadline exceeded",
        "internal error",
    )
    return any(m in msg for m in transient_markers)


def _retry_limits() -> tuple[int, float, float]:
    attempts = int(os.environ.get("GEMINI_RETRY_MAX_ATTEMPTS", "7"))
    base_delay_s = float(os.environ.get("GEMINI_RETRY_BASE_DELAY_S", "1.2"))
    max_delay_s = float(os.environ.get("GEMINI_RETRY_MAX_DELAY_S", "20"))
    return max(1, attempts), max(0.1, base_delay_s), max(0.5, max_delay_s)


def _with_retry(fn: Any) -> Any:
    attempts, base_delay_s, max_delay_s = _retry_limits()
    last_exc: Exception | None = None
    for i in range(1, attempts + 1):
        try:
            if i > 1:
                _vlog(f"[gemini] retry attempt {i}/{attempts}")
            return fn()
        except Exception as exc:  # noqa: BLE001 - tolerate SDK/API exception types.
            last_exc = exc
            if i >= attempts or not _is_transient_api_error(exc):
                raise
            # Exponential backoff with jitter for Gemini demand spikes (503/429).
            sleep_s = min(max_delay_s, base_delay_s * (2 ** (i - 1)))
            sleep_s *= random.uniform(0.8, 1.25)
            code = getattr(exc, "code", "?")
            _vlog(f"[gemini] transient error code={code}; sleeping {sleep_s:.2f}s then retrying")
            time.sleep(sleep_s)
    if last_exc is not None:
        raise last_exc
    raise RuntimeError("Gemini retry wrapper failed without exception")


def generate_json(
    *,
    system_instruction: str,
    contents: list[Any],
    temperature: float,
    model: str | None = None,
) -> dict[str, Any]:
    """
    Call Gemini and parse a JSON object from the reply.

    Uses API JSON mode when the model supports it; **Nano Banana / image models often do not**,
    so we fall back to plain text + prompt discipline + parsing.

    ``contents`` may mix strings and PIL.Image objects (vision).

    ``model``: API model id; defaults to ``poster.config.GEMINI_MODEL``.
    """
    use_model = model if model is not None else GEMINI_MODEL
    client = genai.Client(api_key=_api_key())
    sys_full = system_instruction + _JSON_ONLY_SUFFIX
    config_json = types.GenerateContentConfig(
        system_instruction=sys_full,
        temperature=temperature,
        response_mime_type="application/json",
    )
    config_plain = types.GenerateContentConfig(
        system_instruction=sys_full,
        temperature=temperature,
    )
    _vlog(
        f"[gemini] generate_json model={use_model} temp={temperature} "
        f"json_mode={'on' if _model_supports_response_json(use_model) else 'off'}"
    )

    if _model_supports_response_json(use_model):
        try:
            resp = _with_retry(
                lambda: client.models.generate_content(
                    model=use_model,
                    contents=contents,
                    config=config_json,
                )
            )
        except genai_errors.ClientError as e:
            if _is_json_mode_rejected(e):
                resp = _with_retry(
                    lambda: client.models.generate_content(
                        model=use_model,
                        contents=contents,
                        config=config_plain,
                    )
                )
            else:
                raise
    else:
        resp = _with_retry(
            lambda: client.models.generate_content(
                model=use_model,
                contents=contents,
                config=config_plain,
            )
        )

    text = (resp.text or "").strip()
    return _parse_json_text(text)
