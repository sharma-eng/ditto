from __future__ import annotations

import json
from pathlib import Path

from poster.config import BACKGROUNDS_INDEX


def load_backgrounds_index(path: Path | None = None) -> list[dict]:
    p = path or BACKGROUNDS_INDEX
    data = json.loads(p.read_text(encoding="utf-8"))
    return data["backgrounds"]


def backgrounds_for_gender(gender: str) -> list[dict]:
    g = "female" if gender.lower() == "female" else "male"
    return [b for b in load_backgrounds_index() if g in b.get("gender", [])]


def background_names_for_prompt(gender: str) -> str:
    rows = []
    for b in backgrounds_for_gender(gender):
        rows.append(
            f'- "{b["name"]}": vibe={b.get("vibe", "")}; color_tone={b.get("color_tone", "")}'
        )
    return "\n".join(rows)


def background_gender_matrix_for_prompt() -> str:
    """4a-style eligibility table built from index.json (matches reference prompt)."""
    lines = ["Background | Male | Female", "--- | --- | ---"]
    for b in load_backgrounds_index():
        g = b.get("gender", [])
        male = "yes" if "male" in g else "no"
        female = "yes" if "female" in g else "no"
        lines.append(f'{b["name"]} | {male} | {female}')
    return "\n".join(lines)


def resolve_background_file(name: str) -> Path:
    from poster.config import BACKGROUNDS_DIR

    for b in load_backgrounds_index():
        if b["name"] == name:
            return BACKGROUNDS_DIR / b["file"]
    raise KeyError(f"Unknown background: {name}")


def resolve_background_name_or_fallback(name: str, gender: str) -> str:
    """Return a valid background name; if unknown, prefer Sunset Glow then first compatible."""
    try:
        resolve_background_file(name)
        return name
    except KeyError:
        pass
    opts = backgrounds_for_gender(gender)
    names = [b["name"] for b in opts]
    if "Sunset Glow" in names:
        return "Sunset Glow"
    return opts[0]["name"] if opts else name
