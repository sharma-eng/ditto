from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from poster.backgrounds import load_backgrounds_index, resolve_background_name_or_fallback
from poster.llm_part_b import interpret_edit
from poster.metadata import normalize_gender, parse_metadata
from poster.models import EditCommand, PosterAnalysis, SelectedImage, analysis_to_state_dict


def apply_edit(
    user_dir: Path,
    analysis: PosterAnalysis,
    command: EditCommand,
    meta: dict[str, str],
) -> PosterAnalysis:
    gender = normalize_gender(meta.get("gender"))
    allowed_bg = {b["name"] for b in load_backgrounds_index() if gender in b.get("gender", [])}

    sel = sorted(analysis.selected_images, key=lambda s: s.position)
    by_pos = {s.position: s for s in sel}

    if command.action == "clarify":
        raise ValueError(command.clarification_question or "Need clarification")

    if command.action == "swap_image":
        if command.target_position is None or command.new_image_index is None:
            raise ValueError("swap_image requires target_position and new_image_index")
        if command.new_image_index >= len(analysis.photo_filenames):
            raise ValueError("Invalid new_image_index")
        if by_pos.get(command.target_position) is None:
            raise ValueError("Invalid target_position")
        new_sel: list[SelectedImage] = []
        for s in sel:
            if s.position == command.target_position:
                new_sel.append(
                    SelectedImage(index=command.new_image_index, role=s.role, position=s.position)
                )
            else:
                new_sel.append(s)
        mx = max(s.position for s in new_sel)
        new_sel = [
            SelectedImage(index=s.index, role="hero" if s.position == mx else s.role, position=s.position)
            for s in new_sel
        ]
        return _copy_analysis(analysis, selected_images=new_sel)

    if command.action == "remove_image":
        if command.remove_weakest:
            # remove lowest position that is group/lifestyle first, else lowest position
            candidates = sorted(sel, key=lambda s: s.position)
            drop = next((s for s in candidates if s.role in ("group", "lifestyle")), candidates[0])
            sel = [s for s in sel if s.position != drop.position]
        elif command.target_position is not None:
            sel = [s for s in sel if s.position != command.target_position]
        else:
            raise ValueError("remove_image needs target_position or remove_weakest")
        return _copy_analysis(analysis, selected_images=_renumber(sel))

    if command.action == "change_background":
        if not command.new_background:
            raise ValueError("Missing new_background")
        bg = resolve_background_name_or_fallback(command.new_background, gender)
        if bg not in allowed_bg:
            raise ValueError(f"Background not allowed for gender: {command.new_background}")
        return _copy_analysis(analysis, background=bg)

    if command.action == "adjust_layout":
        target = command.new_layout
        if not target:
            raise ValueError("Missing new_layout")
        k = int(target.split("-")[0])
        cur = len(sel)
        if k == cur:
            return analysis
        if k < cur:
            sel_sorted = sorted(sel, key=lambda s: s.position)
            while len(sel_sorted) > k:
                sel_sorted.pop(0)
            return _copy_analysis(analysis, selected_images=_renumber(sel_sorted))
        state = analysis_to_state_dict(analysis)
        avail = list(state["available_indices"])
        sel_list = sorted(sel, key=lambda s: s.position)
        while len(sel_list) < k and avail:
            nxt = avail.pop(0)
            sel_list.append(
                SelectedImage(index=nxt, role="other", position=len(sel_list) + 1),
            )
        return _copy_analysis(analysis, selected_images=_renumber(sel_list))

    raise ValueError(f"Unknown action {command.action}")


def _renumber(sel: list[SelectedImage]) -> list[SelectedImage]:
    sel = sorted(sel, key=lambda s: s.position)
    out: list[SelectedImage] = []
    for i, s in enumerate(sel, start=1):
        role = "hero" if i == len(sel) else s.role
        out.append(SelectedImage(index=s.index, role=role, position=i))
    return out


def _copy_analysis(
    a: PosterAnalysis,
    *,
    selected_images: list[SelectedImage] | None = None,
    background: str | None = None,
) -> PosterAnalysis:
    k = len(selected_images) if selected_images is not None else len(a.selected_images)
    layout = f"{k}-image"  # type: ignore[arg-type]
    return PosterAnalysis(
        user=a.user,
        selected_images=selected_images if selected_images is not None else list(a.selected_images),
        rejected_images=list(a.rejected_images),
        background=background if background is not None else a.background,
        layout=layout,
        photo_filenames=list(a.photo_filenames),
        image_analysis=list(a.image_analysis),
    )


def run_natural_language_edit(
    user_dir: Path,
    analysis: PosterAnalysis,
    message: str,
    history: list[str] | None = None,
) -> tuple[PosterAnalysis, EditCommand]:
    meta = parse_metadata(user_dir / "metadata.md")
    gender = normalize_gender(meta.get("gender"))
    state = analysis_to_state_dict(analysis)
    cmd = interpret_edit(message, state, gender, history=history)
    new_a = apply_edit(user_dir, analysis, cmd, meta)
    return new_a, cmd


def save_analysis(path: Path, a: PosterAnalysis) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {
        "user": a.user,
        "selected_images": [s.model_dump() for s in a.selected_images],
        "rejected_images": [r.model_dump() for r in a.rejected_images],
        "background": a.background,
        "layout": a.layout,
        "photo_filenames": a.photo_filenames,
        "image_analysis": [x.model_dump() for x in a.image_analysis],
    }
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")
