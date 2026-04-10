from __future__ import annotations

import os
import sys
import time
from pathlib import Path

from poster.backgrounds import resolve_background_file, resolve_background_name_or_fallback
from poster.config import USERS_DIR, get_output_dir
from poster.edit import save_analysis
from poster.io_util import list_user_photos
from poster.llm_part_a import run_part_a, validate_analysis
from poster.metadata import normalize_gender, parse_metadata, user_display_name
from poster.models import PosterAnalysis
from poster.render import render_poster


def _verbose_enabled() -> bool:
    return os.environ.get("POSTER_VERBOSE", "1").strip().lower() not in {"0", "false", "no", "off"}


def _vlog(msg: str) -> None:
    if _verbose_enabled():
        print(msg, file=sys.stderr, flush=True)


def generate_poster_for_user(
    user_id: str,
    *,
    output_root: Path | None = None,
) -> tuple[PosterAnalysis, Path]:
    """
    Run Part A + render. Writes outputs/<user_id>/poster.png and analysis.json.
    """
    user_dir = USERS_DIR / user_id
    if not user_dir.is_dir():
        raise FileNotFoundError(user_dir)

    t0 = time.perf_counter()
    _vlog(f"[{user_id}] start")
    photos = list_user_photos(user_dir)
    if not photos:
        raise FileNotFoundError(f"No images in {user_dir}")
    _vlog(f"[{user_id}] found {len(photos)} photo(s)")

    meta = parse_metadata(user_dir / "metadata.md")
    gender = normalize_gender(meta.get("gender"))
    ethnicity = (meta.get("ethnicity") or "").strip()
    name = user_display_name(meta)
    _vlog(f"[{user_id}] metadata loaded (name={name}, gender={gender})")

    analysis = run_part_a(
        photos,
        gender=gender,
        ethnicity=ethnicity,
        display_name=name,
        user_id=user_id,
    )
    _vlog(f"[{user_id}] analysis complete (selected={len(analysis.selected_images)}, layout={analysis.layout})")
    validate_analysis(analysis, len(photos))
    bg_name = resolve_background_name_or_fallback(analysis.background, gender)
    analysis = analysis.model_copy(update={"background": bg_name})
    _vlog(f"[{user_id}] background resolved: {analysis.background}")

    out = (output_root or get_output_dir()) / user_id
    out.mkdir(parents=True, exist_ok=True)
    bg_path = resolve_background_file(analysis.background)
    poster_path = out / "poster.png"
    render_poster(user_dir, analysis, bg_path, poster_path)
    save_analysis(out / "analysis.json", analysis)
    dt = time.perf_counter() - t0
    _vlog(f"[{user_id}] done in {dt:.2f}s -> {poster_path}")
    return analysis, poster_path


def generate_all_users(
    output_root: Path | None = None,
) -> list[tuple[str, Path]]:
    from poster.io_util import list_user_photos

    root = USERS_DIR
    results: list[tuple[str, Path]] = []
    failures: list[tuple[str, Exception]] = []
    t0 = time.perf_counter()
    _vlog("[generate-all] start")
    for child in sorted(root.iterdir(), key=lambda p: p.name):
        if not child.is_dir() or not child.name.startswith("user_"):
            continue
        if not list_user_photos(child):
            continue
        _vlog(f"[generate-all] processing {child.name}")
        try:
            _, path = generate_poster_for_user(child.name, output_root=output_root)
            results.append((child.name, path))
            _vlog(f"[generate-all] success {child.name}")
        except KeyboardInterrupt:
            _vlog("[generate-all] interrupted by user (KeyboardInterrupt)")
            raise
        except Exception as err:
            failures.append((child.name, err))
            print(f"{child.name}: FAILED — {err}", file=sys.stderr)
    if failures:
        names = ", ".join(n for n, _ in failures)
        _vlog(
            f"[generate-all] finished with failures ({len(results)} succeeded, {len(failures)} failed)"
        )
        raise RuntimeError(f"generate-all failed for {len(failures)} user(s): {names}") from failures[0][1]
    dt = time.perf_counter() - t0
    _vlog(f"[generate-all] done in {dt:.2f}s ({len(results)} user(s))")
    return results


def rerender_all_from_saved_analysis(output_root: Path | None = None) -> list[tuple[str, Path]]:
    """Re-compose posters from existing analysis.json only (no LLM). For smoke tests."""
    import json

    from poster.backgrounds import resolve_background_file
    from poster.models import (
        PerImageAssessment,
        PosterAnalysis,
        RejectedImage,
        SelectedImage,
    )
    from poster.render import render_poster

    out_base = output_root or get_output_dir()
    results: list[tuple[str, Path]] = []
    failures: list[tuple[str, Exception]] = []
    for aj in sorted(out_base.glob("user_*/analysis.json")):
        uid = aj.parent.name
        try:
            data = json.loads(aj.read_text(encoding="utf-8"))
            ia: list[PerImageAssessment] = []
            for x in data.get("image_analysis", []):
                if isinstance(x, dict):
                    try:
                        ia.append(PerImageAssessment(**x))
                    except Exception:
                        pass
            a = PosterAnalysis(
                user=data["user"],
                selected_images=[SelectedImage(**x) for x in data["selected_images"]],
                rejected_images=[RejectedImage(**x) for x in data.get("rejected_images", [])],
                background=data["background"],
                layout=data["layout"],
                photo_filenames=data.get("photo_filenames", []),
                image_analysis=ia,
            )
            p = resolve_background_file(a.background)
            poster_path = aj.parent / "poster.png"
            render_poster(USERS_DIR / uid, a, p, poster_path)
            results.append((uid, poster_path))
        except KeyboardInterrupt:
            raise
        except Exception as err:
            failures.append((uid, err))
            print(f"{uid}: rerender FAILED — {err}", file=sys.stderr)
    if failures:
        raise RuntimeError(f"rerender failed for {len(failures)} user(s)") from failures[0][1]
    return results
