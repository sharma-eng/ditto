"""
Run all example user messages from requirements/PART_B_chat_editing.md.

Writes one folder per standalone case under outputs/part_b_examples/, plus
multiturn_sequence/ for the three chained edits. Each folder contains:
  prompt.txt, command.json, analysis_after.json, poster.png

Requires GEMINI_API_KEY or GOOGLE_API_KEY and existing outputs/<user>/analysis.json.

Usage:
    python run_part_b_examples.py
    python run_part_b_examples.py --user user_02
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
from poster.edit import apply_edit, interpret_edit, save_analysis
from poster.metadata import normalize_gender, parse_metadata
from poster.models import (
    PerImageAssessment,
    PosterAnalysis,
    RejectedImage,
    SelectedImage,
    analysis_to_state_dict,
)
from poster.render import render_poster

# Supported operations — table examples
STANDALONE_CASES: list[tuple[str, str]] = [
    ("swap_use_photo3_bottom", "Use photo 3 instead of the bottom one"),
    ("swap_replace_hero", "Replace the hero image"),
    ("remove_group_photo", "Remove the group photo"),
    ("remove_bottom_left", "Take out the bottom left one"),
    ("background_sunset_glow", "Change to Sunset Glow"),
    ("background_warmer", "Use a warmer background"),
    ("layout_bigger_main", "Make the main photo bigger"),
    ("layout_3_photo", "Switch to a 3-photo layout"),
]

# Fuzzy intent — table
FUZZY_CASES: list[tuple[str, str]] = [
    ("fuzzy_brighter_background", "Use a brighter background"),
    ("fuzzy_main_photo_not_great", "The main photo isn't great"),
    ("fuzzy_too_many_photos", "Too many photos"),
    ("fuzzy_something_more_chill", "Something more chill"),
]

MULTITURN_PROMPTS = [
    "Remove the group photo",
    "Actually, swap the hero with photo 2",
    "Change to a darker background",
]


def _load_analysis(path: Path) -> PosterAnalysis:
    data = json.loads(path.read_text(encoding="utf-8"))
    ia: list[PerImageAssessment] = []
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


def _dump_command(path: Path, cmd: object | None, error: str | None = None) -> None:
    payload: dict = {}
    if cmd is not None:
        payload["command"] = cmd.model_dump() if hasattr(cmd, "model_dump") else cmd
    if error:
        payload["apply_error"] = error
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def _run_one(
    user_dir: Path,
    out_sub: Path,
    prompt: str,
    analysis: PosterAnalysis,
    history: list[str] | None,
    meta: dict[str, str],
    gender: str,
    baseline_analysis_path: Path,
    baseline_poster_path: Path,
) -> tuple[PosterAnalysis, object | None, str | None]:
    out_sub.mkdir(parents=True, exist_ok=True)
    (out_sub / "prompt.txt").write_text(prompt.strip() + "\n", encoding="utf-8")
    state = analysis_to_state_dict(analysis)
    try:
        cmd = interpret_edit(prompt, state, gender, history=history)
    except Exception as exc:
        _dump_command(out_sub / "command.json", None, str(exc))
        return analysis, None, str(exc)

    _dump_command(out_sub / "command.json", cmd)
    try:
        new_a = apply_edit(user_dir, analysis, cmd, meta)
    except ValueError as exc:
        # clarify (or invalid command): keep LLM JSON, no state change
        err = str(exc)
        p_cmd = out_sub / "command.json"
        data = json.loads(p_cmd.read_text(encoding="utf-8"))
        data["apply_error"] = err
        p_cmd.write_text(json.dumps(data, indent=2), encoding="utf-8")
        shutil.copy2(baseline_analysis_path, out_sub / "analysis_after.json")
        shutil.copy2(baseline_poster_path, out_sub / "poster.png")
        return analysis, cmd, err

    save_analysis(out_sub / "analysis_after.json", new_a)
    bg = resolve_background_file(new_a.background)
    render_poster(user_dir, new_a, bg, out_sub / "poster.png")
    return new_a, cmd, None


def main() -> None:
    p = argparse.ArgumentParser(description="Run Part B requirement examples to outputs/part_b_examples/")
    p.add_argument("--user", default="user_01", help="User id under assets/users (default user_01)")
    args = p.parse_args()

    user_id = args.user
    out_base = get_output_dir() / "part_b_examples"
    if out_base.exists():
        shutil.rmtree(out_base)
    out_base.mkdir(parents=True, exist_ok=True)

    user_dir = USERS_DIR / user_id
    analysis_path = get_output_dir() / user_id / "analysis.json"
    if not analysis_path.exists():
        print(f"Missing {analysis_path}; run: python -m poster generate {user_id}", file=sys.stderr)
        sys.exit(1)

    baseline = _load_analysis(analysis_path)
    meta = parse_metadata(user_dir / "metadata.md")
    gender = normalize_gender(meta.get("gender"))
    manifest: list[dict] = []

    # Save shared baseline copy
    baseline_json = out_base / "baseline_analysis.json"
    baseline_png = out_base / "baseline_poster.png"
    shutil.copy2(analysis_path, baseline_json)
    bg0 = resolve_background_file(baseline.background)
    render_poster(user_dir, baseline, bg0, baseline_png)

    spec_dir = out_base / "spec_structured_output_examples"
    spec_dir.mkdir(parents=True, exist_ok=True)
    (spec_dir / "README.txt").write_text(
        "Illustrative JSON from PART_B_chat_editing.md (Structured Output); not produced by a live run.\n",
        encoding="utf-8",
    )
    (spec_dir / "swap_image.example.json").write_text(
        json.dumps(
            {
                "action": "swap_image",
                "target_position": 2,
                "new_image_index": 4,
                "reason": "User requested replacing the bottom-left photo with photo 5",
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    (spec_dir / "change_background.example.json").write_text(
        json.dumps(
            {
                "action": "change_background",
                "new_background": "Forest Green",
                "reason": "User asked for a nature-themed background",
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    (spec_dir / "remove_image.example.json").write_text(
        json.dumps(
            {
                "action": "remove_image",
                "target_position": 1,
                "reason": "User wants to remove the group photo",
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    def record(slug: str, ok: bool, action: str | None, err: str | None) -> None:
        manifest.append(
            {"slug": slug, "ok": ok, "action": action, "error": err}
        )

    # Standalone + fuzzy: each from fresh baseline
    for slug, prompt in STANDALONE_CASES + FUZZY_CASES:
        print(f"Running: {slug}")
        a = baseline.model_copy(deep=True)
        new_a, cmd, err = _run_one(
            user_dir,
            out_base / slug,
            prompt,
            a,
            history=None,
            meta=meta,
            gender=gender,
            baseline_analysis_path=baseline_json,
            baseline_poster_path=baseline_png,
        )
        action = cmd.action if cmd is not None and hasattr(cmd, "action") else None
        clarify = action == "clarify"
        record(slug, err is None and not clarify, action, err if (err or clarify) else None)
        if err or clarify:
            print(f"  -> {err or action}")
        else:
            print(f"  -> {action}")

    # Multi-turn: chained state + history
    mt_root = out_base / "multiturn_sequence"
    mt_root.mkdir(parents=True, exist_ok=True)
    a = baseline.model_copy(deep=True)
    history: list[str] = []
    shutil.copy2(analysis_path, mt_root / "step0_analysis.json")
    render_poster(user_dir, a, resolve_background_file(a.background), mt_root / "step0_original.png")

    for i, prompt in enumerate(MULTITURN_PROMPTS, start=1):
        sub = mt_root / f"step{i}"
        print(f"Running multiturn: {prompt!r}")
        new_a, cmd, err = _run_one(
            user_dir,
            sub,
            prompt,
            a,
            history=history,
            meta=meta,
            gender=gender,
            baseline_analysis_path=baseline_json,
            baseline_poster_path=baseline_png,
        )
        action = cmd.action if cmd is not None and hasattr(cmd, "action") else None
        clarify = action == "clarify"
        record(f"multiturn/step{i}", err is None and not clarify, action, err if (err or clarify) else None)
        if err or clarify:
            print(f"  -> {err or action}")
            break
        a = new_a
        history.append(prompt)
        print(f"  -> {action}")

    (out_base / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    (out_base / "README.txt").write_text(
        "Generated by run_part_b_examples.py from requirements/PART_B_chat_editing.md.\n\n"
        "Contents:\n"
        "  baseline_analysis.json / baseline_poster.png — starting state (user_01 by default).\n"
        "  spec_structured_output_examples/ — static JSON samples copied from the spec.\n"
        "  <case_slug>/ — prompt.txt, command.json (LLM output), analysis_after.json, poster.png.\n"
        "    clarify: poster/analysis unchanged from baseline; command.json includes apply_error.\n"
        "  multiturn_sequence/ — step0_* plus step1..step3 (chained edits).\n"
        "  manifest.json — per-case ok / action / error.\n",
        encoding="utf-8",
    )
    print(f"\nDone. Outputs: {out_base}")


if __name__ == "__main__":
    main()
