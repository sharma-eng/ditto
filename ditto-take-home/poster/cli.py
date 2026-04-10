from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

from poster.backgrounds import resolve_background_file
from poster.config import USERS_DIR, get_output_dir
from poster.edit import run_natural_language_edit, save_analysis
from poster.models import PerImageAssessment, PosterAnalysis
from poster.pipeline import (
    generate_all_users,
    generate_poster_for_user,
    rerender_all_from_saved_analysis,
)
from poster.render import render_poster


def _load_analysis(path: Path) -> PosterAnalysis:
    data = json.loads(path.read_text(encoding="utf-8"))
    from poster.models import RejectedImage, SelectedImage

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


def main() -> None:
    load_dotenv()
    p = argparse.ArgumentParser(description="Ditto poster automation")
    sub = p.add_subparsers(dest="cmd", required=True)

    g = sub.add_parser("generate", help="Generate poster for one user")
    g.add_argument("user_id", help="e.g. user_01")
    g.add_argument("--output", type=Path, default=None, help="Output root (default: outputs/)")

    ga = sub.add_parser("generate-all", help="Generate posters for all user_* folders with photos")
    ga.add_argument("--output", type=Path, default=None)

    e = sub.add_parser("edit", help="Natural language edit (requires existing analysis.json)")
    e.add_argument("user_id")
    e.add_argument("message")
    e.add_argument("--analysis", type=Path, default=None, help="Path to analysis.json")
    e.add_argument("--output", type=Path, default=None)

    el = sub.add_parser("edit-loop", help="Interactive multi-turn edit session")
    el.add_argument("user_id")
    el.add_argument("--analysis", type=Path, default=None, help="Path to analysis.json")
    el.add_argument("--output", type=Path, default=None)

    v = sub.add_parser(
        "verify-local",
        help="No API: run unit tests + re-render posters from saved analysis.json",
    )
    v.add_argument("--output", type=Path, default=None)

    args = p.parse_args()

    if args.cmd == "generate":
        if not (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")):
            print("Set GEMINI_API_KEY or GOOGLE_API_KEY in environment or .env", file=sys.stderr)
            sys.exit(1)
        _, path = generate_poster_for_user(args.user_id, output_root=args.output)
        print(path)

    elif args.cmd == "generate-all":
        if not (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")):
            print("Set GEMINI_API_KEY or GOOGLE_API_KEY", file=sys.stderr)
            sys.exit(1)
        rows = generate_all_users(output_root=args.output)
        for uid, path in rows:
            print(f"{uid}\t{path}")

    elif args.cmd == "edit":
        if not (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")):
            print("Set GEMINI_API_KEY or GOOGLE_API_KEY", file=sys.stderr)
            sys.exit(1)
        user_dir = USERS_DIR / args.user_id
        out = get_output_dir() if args.output is None else args.output
        analysis_path = args.analysis or (out / args.user_id / "analysis.json")
        if not analysis_path.exists():
            print(f"Missing {analysis_path}; run generate first", file=sys.stderr)
            sys.exit(1)
        a = _load_analysis(analysis_path)
        new_a, cmd = run_natural_language_edit(user_dir, a, args.message)
        print(json.dumps(cmd.model_dump(), indent=2))
        bg = resolve_background_file(new_a.background)
        poster_path = out / args.user_id / "poster.png"
        render_poster(user_dir, new_a, bg, poster_path)
        save_analysis(out / args.user_id / "analysis.json", new_a)
        print(poster_path)

    elif args.cmd == "edit-loop":
        if not (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")):
            print("Set GEMINI_API_KEY or GOOGLE_API_KEY", file=sys.stderr)
            sys.exit(1)
        user_dir = USERS_DIR / args.user_id
        out = get_output_dir() if args.output is None else args.output
        analysis_path = args.analysis or (out / args.user_id / "analysis.json")
        if not analysis_path.exists():
            print(f"Missing {analysis_path}; run generate first", file=sys.stderr)
            sys.exit(1)
        a = _load_analysis(analysis_path)
        history: list[str] = []
        poster_path = out / args.user_id / "poster.png"
        print(f"Editing poster for {args.user_id} ({a.layout}, bg={a.background})")
        print(f"Images: {[s.index for s in a.selected_images]}")
        print('Type an edit instruction, or "quit" to exit.\n')
        while True:
            try:
                msg = input("edit> ").strip()
            except (EOFError, KeyboardInterrupt):
                print("\nSession ended.")
                break
            if not msg or msg.lower() in ("quit", "exit", "q"):
                print("Session ended.")
                break
            try:
                new_a, cmd = run_natural_language_edit(user_dir, a, msg, history=history)
            except ValueError as exc:
                print(f"  [clarify] {exc}")
                continue
            except Exception as exc:
                print(f"  [error] {exc}", file=sys.stderr)
                continue
            print(f"  action={cmd.action}  reason={cmd.reason}")
            if cmd.action == "clarify":
                print(f"  [clarify] {cmd.clarification_question}")
                continue
            bg_file = resolve_background_file(new_a.background)
            render_poster(user_dir, new_a, bg_file, poster_path)
            save_analysis(out / args.user_id / "analysis.json", new_a)
            a = new_a
            history.append(msg)
            print(f"  -> {new_a.layout}, bg={new_a.background}, images={[s.index for s in new_a.selected_images]}")
            print(f"  Saved: {poster_path}\n")

    elif args.cmd == "verify-local":
        import subprocess

        from poster.io_util import list_user_photos

        r = subprocess.run(
            [sys.executable, "-m", "unittest", "tests.test_metadata", "-q"],
            cwd=Path(__file__).resolve().parents[1],
        )
        if r.returncode != 0:
            sys.exit(r.returncode)
        out = get_output_dir() if args.output is None else args.output
        n_users = sum(
            1
            for p in (Path(__file__).resolve().parents[1] / "assets" / "users").iterdir()
            if p.is_dir()
            and p.name.startswith("user_")
            and list_user_photos(p)
        )
        n_json = len(list(out.glob("user_*/analysis.json")))
        if n_json < n_users:
            print(
                f"Note: {n_users} user folders have photos but only {n_json} analysis.json "
                f"under {out}; run generate-all with API key for full coverage.",
                file=sys.stderr,
            )
        rows = rerender_all_from_saved_analysis(output_root=args.output)
        for uid, path in rows:
            print(f"{uid}\t{path}")
        print(f"verify-local: {len(rows)} poster(s) re-rendered", file=sys.stderr)


if __name__ == "__main__":
    main()
