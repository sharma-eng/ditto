from __future__ import annotations

import os
from pathlib import Path

PACKAGE_ROOT = Path(__file__).resolve().parent
PROJECT_ROOT = PACKAGE_ROOT.parent
ASSETS = PROJECT_ROOT / "assets"
BACKGROUNDS_DIR = ASSETS / "backgrounds"
BACKGROUNDS_INDEX = BACKGROUNDS_DIR / "index.json"
USERS_DIR = ASSETS / "users"
DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "outputs"

# Poster canvas (portrait)
CANVAS_WIDTH = 1080
CANVAS_HEIGHT = 1920

# Vision API: resize long edge before sending (tokens + latency)
VISION_MAX_LONG_EDGE = 1024

# Default: "Nano Banana" (Gemini 2.5 Flash Image) — Google's image-native model id.
# Override with e.g. gemini-3.1-flash-image-preview ("Nano Banana 2") if you send many photos per request.
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash-image")

# When GEMINI_MODEL is an *image* model, Google recommends few inputs per call; our users often have 4–7 photos.
# Part A then uses a vision-capable text model unless GEMINI_ANALYSIS_MODEL is set.
_FALLBACK_VISION = os.environ.get("GEMINI_FALLBACK_ANALYSIS_MODEL", "gemini-2.5-flash")
_FALLBACK_EDIT = os.environ.get("GEMINI_FALLBACK_EDIT_MODEL", "gemini-2.5-flash")
_MAX_IMAGES_IMAGE_MODEL = int(os.environ.get("GEMINI_IMAGE_MODEL_MAX_INPUTS", "3"))


def gemini_model_for_analysis(num_input_images: int) -> str:
    """Model for Part A (multimodal JSON)."""
    if os.environ.get("GEMINI_ANALYSIS_MODEL"):
        return os.environ["GEMINI_ANALYSIS_MODEL"]
    primary = GEMINI_MODEL
    if (
        num_input_images > _MAX_IMAGES_IMAGE_MODEL
        and "image" in primary.lower()
    ):
        return _FALLBACK_VISION
    return primary


def gemini_model_for_edit() -> str:
    """Model for Part B (text-only JSON). Image-gen models are unnecessary; use a small flash model."""
    if os.environ.get("GEMINI_EDIT_MODEL"):
        return os.environ["GEMINI_EDIT_MODEL"]
    if "image" in GEMINI_MODEL.lower():
        return _FALLBACK_EDIT
    return GEMINI_MODEL


def get_output_dir() -> Path:
    return Path(os.environ.get("POSTER_OUTPUT_DIR", str(DEFAULT_OUTPUT_DIR)))
