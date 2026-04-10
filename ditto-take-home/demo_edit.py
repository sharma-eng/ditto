"""
Demo: multi-turn Part B natural-language editing pipeline.

Runs a scripted sequence of edits on user_01 to demonstrate:
  1. Swap an image
  2. Change the background
  3. Remove an image (layout shrinks)
  4. Adjust layout back to 4-image

Usage:
    python demo_edit.py            # runs against live Gemini API
    python demo_edit.py --dry-run  # skips API, just verifies apply_edit logic
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

from poster.backgrounds import resolve_background_file
from poster.config import USERS_DIR, get_output_dir
from poster.edit import apply_edit, run_natural_language_edit, save_analysis
from poster.metadata import parse_metadata
from poster.models import EditCommand, PosterAnalysis, SelectedImage
from poster.render import render_poster

USER_ID = "user_01"
DEMO_EDITS = [
    "Replace the top-right photo with a different one",
    "Change to a warmer background",
    "Too many photos — remove the weakest",
    "Switch to a 4-photo layout",
]


def _load_analysis(path: Path) -> PosterAnalysis:
    from poster.models import PerImageAssessment, RejectedImage

    data = json.loads(path.read_text(encoding="utf-8"))
    ia = []
    for x in data.get("image_analysis", []):
        if isinstance(x, dict):
            try:
                ia.append(PerImageAssessment(**x))
            except Exception:
                pass
    return PosterAnalysis(
        user=data["user"],
        selected_images=[SelectedImage(**x) for x in data["selected_images"]],
        rejected_images=[RejectedImage(**x) for x in data.get("rejected_images", [])],
        background=data["background"],
        layout=data["layout"],
        photo_filenames=data.get("photo_filenames", []),
        image_analysis=ia,
    )


def _print_state(a: PosterAnalysis) -> None:
    imgs = ", ".join(f"pos{s.position}=#{s.index}({s.role})" for s in sorted(a.selected_images, key=lambda s: s.position))
    print(f"  State: {a.layout} | bg={a.background} | {imgs}")


def run_demo(dry_run: bool = False) -> None:
    out = get_output_dir()
    user_dir = USERS_DIR / USER_ID
    analysis_path = out / USER_ID / "analysis.json"

    if not analysis_path.exists():
        print(f"Missing {analysis_path}; run 'python -m poster generate {USER_ID}' first.")
        sys.exit(1)

    demo_dir = out / USER_ID / "demo"
    demo_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(analysis_path, demo_dir / "analysis_original.json")

    a = _load_analysis(analysis_path)
    meta = parse_metadata(user_dir / "metadata.md")

    print(f"=== Part B Demo: multi-turn editing for {USER_ID} ===\n")
    print("Initial poster:")
    _print_state(a)

    bg_file = resolve_background_file(a.background)
    render_poster(user_dir, a, bg_file, demo_dir / "step_0_original.png")
    print(f"  Rendered: {demo_dir / 'step_0_original.png'}\n")

    history: list[str] = []
    for i, msg in enumerate(DEMO_EDITS, start=1):
        print(f"--- Turn {i}: \"{msg}\" ---")

        if dry_run:
            if i == 1:
                avail = set(range(len(a.photo_filenames))) - {s.index for s in a.selected_images}
                new_idx = min(avail) if avail else 0
                cmd = EditCommand(action="swap_image", target_position=1, new_image_index=new_idx, reason="demo dry-run swap")
            elif i == 2:
                cmd = EditCommand(action="change_background", new_background="Sunset Glow", reason="demo dry-run bg")
            elif i == 3:
                cmd = EditCommand(action="remove_image", remove_weakest=True, reason="demo dry-run remove")
            elif i == 4:
                cmd = EditCommand(action="adjust_layout", new_layout="4-image", reason="demo dry-run layout")
            else:
                continue
            print(f"  [dry-run] command: {cmd.action} | {cmd.reason}")
        else:
            try:
                a_new, cmd = run_natural_language_edit(user_dir, a, msg, history=history)
            except ValueError as exc:
                print(f"  [clarify] {exc}")
                continue
            print(f"  LLM returned: {json.dumps(cmd.model_dump(), indent=2)}")
            a = a_new
            history.append(msg)
            _print_state(a)
            bg_file = resolve_background_file(a.background)
            poster_path = demo_dir / f"step_{i}_{cmd.action}.png"
            render_poster(user_dir, a, bg_file, poster_path)
            save_analysis(demo_dir / "analysis_current.json", a)
            print(f"  Rendered: {poster_path}\n")
            continue

        new_a = apply_edit(user_dir, a, cmd, meta)
        a = new_a
        history.append(msg)
        _print_state(a)
        bg_file = resolve_background_file(a.background)
        poster_path = demo_dir / f"step_{i}_{cmd.action}.png"
        render_poster(user_dir, a, bg_file, poster_path)
        save_analysis(demo_dir / "analysis_current.json", a)
        print(f"  Rendered: {poster_path}\n")

    print("=== Demo complete ===")
    print(f"All outputs in: {demo_dir}")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description="Part B multi-turn editing demo")
    p.add_argument("--dry-run", action="store_true", help="Skip LLM, use hardcoded commands")
    args = p.parse_args()
    run_demo(dry_run=args.dry_run)
