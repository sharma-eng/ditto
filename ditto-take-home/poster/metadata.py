from __future__ import annotations

import re
from pathlib import Path


def parse_metadata(md_path: Path) -> dict[str, str]:
    """Parse metadata.md: many fields use a key line followed by the value on the next line."""
    text = md_path.read_text(encoding="utf-8", errors="replace")
    lines = [ln.strip() for ln in text.splitlines()]
    out: dict[str, str] = {}

    i = 0
    while i < len(lines):
        line = lines[i]
        if not line:
            i += 1
            continue
        key_lower = line.lower()
        if key_lower in ("name", "gender", "ethnicity", "birthday", "height") and i + 1 < len(lines):
            out[key_lower] = lines[i + 1].strip()
            i += 2
            continue
        i += 1

    if "name" not in out:
        m = re.search(r"(?im)^name\s*\n\s*(.+)$", text)
        if m:
            out["name"] = m.group(1).strip()

    return out


def normalize_gender(raw: str | None) -> str:
    if not raw:
        return "male"
    r = raw.strip().lower()
    if "female" in r or r in ("f", "woman", "girl"):
        return "female"
    if "male" in r or r in ("m", "man", "boy"):
        return "male"
    return "male"


def user_display_name(meta: dict[str, str]) -> str:
    full = meta.get("name", "Someone").strip() or "Someone"
    return full.split()[0]
