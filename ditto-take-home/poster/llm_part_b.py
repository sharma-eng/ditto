from __future__ import annotations

import json
from typing import Any

from poster.backgrounds import background_names_for_prompt
from poster.config import gemini_model_for_edit
from poster.gemini_llm import generate_json
from poster.models import EditCommand


PART_B_SYSTEM = """\
You are a tool that maps natural language to poster edit commands for Ditto.

## Context you receive
- The user's edit request (plain text).
- Current poster state JSON with: selected images (index, role, position, and a
  brief description), background, layout, photo_filenames, and available_images
  (unplaced photos with descriptions).
- Optional short history of prior edit requests in this session.

## Visual slot layout (how users SEE the poster)
For a 4-image poster the visual slots are:
  slot 1 = Top-Right        ("top right", "upper right", "the small one on top")
  slot 2 = Center-Left      ("left", "center left", "middle left")
  slot 3 = Bottom-Right     ("bottom right", "lower right")
  slot 4 = Bottom-Left HERO ("bottom left", "hero", "main", "biggest", "the large one")
For 3-image: slots 1 (TR), 2 (CL), 3 (hero spanning bottom).
For 2-image: slot 1 (TR), 2 (hero bottom).
For 1-image: slot 1 (single hero).
The hero is ALWAYS the slot with the highest position number.

## Supported actions (ONLY these)
1. swap_image   — replace photo at target_position with new_image_index
2. remove_image — remove photo at target_position; or set remove_weakest=true
3. change_background — set new_background to an EXACT name from the allowed list
4. adjust_layout — set new_layout to "1-image"/"2-image"/"3-image"/"4-image"
5. clarify — ONLY when the request truly cannot be resolved; ask ONE short question

## Rules
- NEVER invent image indices; only use indices in photo_filenames (0 .. len-1).
- NEVER pick a background that is not in the allowed list for this gender.
- Map spatial references ("top right", "bottom left", etc.) to the visual slot
  numbers above, then use the *position* value of that slot from selected_images.
- "Hero" / "main" / "biggest" / "large one" = the highest position number.
- For vague requests: "warmer"/"brighter" → pick background with warm/golden
  color_tone; "darker"/"cooler" → dark/cool/blue; "more chill" → calm vibe.
- "The main photo isn't great" → swap_image on the hero with the best available
  photo (prefer high face_clarity and good quality from available_images).
- "Too many photos" → remove_weakest=true.
- ONE action per response. If the user asks for multiple changes, do the most
  important one; the agent will call you again for the rest.

## Output format
ONLY valid JSON. Keys: action, the relevant fields below, and "reason" (short).
  swap_image:        target_position, new_image_index
  remove_image:      target_position  OR  remove_weakest=true
  change_background: new_background
  adjust_layout:     new_layout
  clarify:           clarification_question

## Examples
{"action":"swap_image","target_position":4,"new_image_index":5,"reason":"User wants to replace the hero (bottom-left) with photo 6"}
{"action":"remove_image","remove_weakest":true,"reason":"User said too many photos — dropping the least impactful image"}
{"action":"change_background","new_background":"Sunset Glow","reason":"User asked for a warmer vibe"}
{"action":"adjust_layout","new_layout":"3-image","reason":"User wants only 3 photos on the poster"}
{"action":"clarify","clarification_question":"Which photo do you want to replace — the top-right or center-left one?"}
"""


def _format_image_summary(idx: int, filename: str, assessment: dict | None) -> str:
    """One-line description of a photo for LLM context."""
    if not assessment:
        return f"  #{idx} ({filename}): no description available"
    parts = [f"#{idx} ({filename}):"]
    for key in ("framing", "scene", "face_clarity", "quality"):
        val = assessment.get(key, "")
        if val:
            parts.append(val)
    return "  " + " | ".join(parts)


def interpret_edit(
    message: str,
    state: dict[str, Any],
    gender: str,
    history: list[str] | None = None,
) -> EditCommand:
    bg = background_names_for_prompt(gender)
    hist = "\n".join(f"- {h}" for h in (history or [])[-5:])

    assessments = {a["index"]: a for a in state.get("image_analysis", [])}
    filenames = state.get("photo_filenames", [])

    placed_lines: list[str] = []
    for s in state.get("selected_images", []):
        a = assessments.get(s["index"])
        desc = _format_image_summary(s["index"], filenames[s["index"]] if s["index"] < len(filenames) else "?", a)
        placed_lines.append(f"  position={s['position']} role={s['role']} {desc}")

    avail_lines: list[str] = []
    for idx in state.get("available_indices", []):
        a = assessments.get(idx)
        avail_lines.append(_format_image_summary(idx, filenames[idx] if idx < len(filenames) else "?", a))

    compact_state = {
        "user": state["user"],
        "background": state["background"],
        "layout": state["layout"],
    }

    user = f"""Allowed backgrounds for gender "{gender}":
{bg}

Current poster state:
{json.dumps(compact_state)}

Placed images:
{chr(10).join(placed_lines) if placed_lines else "(none)"}

Available (unplaced) images:
{chr(10).join(avail_lines) if avail_lines else "(none — all photos are placed or rejected)"}

Recent edit history:
{hist or "(none)"}

User request:
{message}

Respond with JSON only."""

    data = generate_json(
        system_instruction=PART_B_SYSTEM,
        contents=[user],
        temperature=0.1,
        model=gemini_model_for_edit(),
    )
    return EditCommand.model_validate(data)
