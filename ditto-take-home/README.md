# Poster Automation — Work Trial

## Background

Ditto is an AI-powered matchmaking service for college students. When a match is made, Ditto generates a **Poster** — a personalized visual card featuring the matched user's best photos, their name, and a themed background. Think of it as a "date card" that introduces one person to another.

Currently, Posters are created semi-manually using an internal tool. Your task is to **automate this process end-to-end** and add a **natural language editing capability**.

## What You're Building

### Part A — Automatic Poster Generation

Given a set of user-uploaded photos and basic metadata (name, gender, ethnicity), your system should:

1. Analyze all photos using a vision-capable LLM
2. Select the best 3–4 images (or fewer, if quality is poor)
3. Rank them by importance and assign layout positions
4. Choose an appropriate background
5. Render a complete Poster image

See: [`requirements/PART_A_auto_generation.md`](requirements/PART_A_auto_generation.md)

### Part B — Natural Language Editing

After a Poster is generated, it should be possible to modify it through natural language instructions. In production, this will be integrated into our conversational agent as a tool call — so the focus is on the interpretation and rendering pipeline, not on building a UI. Supported operations include swapping images, removing images, changing the background, and adjusting the layout.

See: [`requirements/PART_B_chat_editing.md`](requirements/PART_B_chat_editing.md)

## What's in This Package

```
poster-work-trial/
├── README.md                  ← You are here
├── requirements/
│   ├── PART_A_auto_generation.md   ← Auto-generation requirements
│   ├── PART_B_chat_editing.md      ← Natural language editing requirements
│   └── HINTS.md                    ← Optional technical hints
├── prompts/
│   └── example_image_analysis_prompt.md  ← Example AI prompt (for reference only)
├── assets/
│   ├── users/                      ← 10 test users with photos + metadata
│   │   ├── user_01/ ... user_10/
│   ├── backgrounds/                ← 9 background images + index
│   └── references/                 ← Example Poster screenshots
└── evaluation/                     ← [INTERNAL — not included in candidate package]
```

## Test Data

The `assets/users/` folder contains **10 test users**, each with a `metadata.md` (profile data) and a set of photos. These cover a range of scenarios: standard cases, duplicate photos, poor quality images, extreme aspect ratios, off-center subjects, and more. See each user's metadata for details.

The `assets/backgrounds/` folder contains **9 background images** and an `index.json` describing their properties and gender compatibility.

The `assets/references/` folder contains **example Poster screenshots** showing what the final output should look like.

## Deliverables

1. **A working system** that can:
   - Take any user folder from `assets/users/` as input
   - Automatically generate a Poster image
   - Process natural language edit requests and re-render the Poster accordingly

2. **A brief technical write-up** (in the repo README or a separate doc) covering:
   - Your tech stack choices and why
   - How you integrated the LLM for image analysis and natural language editing
   - How you designed your prompts and the reasoning behind your approach
   - Known limitations or trade-offs

3. **Run all 10 test users** through your auto-generation pipeline and include the output Posters.

## Tech Stack

**No restrictions.** Choose whatever languages, frameworks, and libraries you think are best for this task. Your technology choices are part of the evaluation.

## AI Prompt

We've included a reference prompt at [`prompts/example_image_analysis_prompt.md`](prompts/example_image_analysis_prompt.md) to give you a sense of the kind of analysis we perform. **This is provided as a reference only — you should design and write your own prompts** as part of the exercise.

You may draw inspiration from it, take a completely different approach, or ignore it entirely. There is no "correct" answer — we're interested in your judgment and prompt design skills.

## AI Tools

You may use any AI-assisted coding tools (Copilot, Cursor, Claude, ChatGPT, etc.) during this trial. We care about the quality of the output and your ability to make good decisions, not whether you typed every line yourself.

## Time Expectation

We expect this to take approximately **2–3 days** of focused work. Please don't spend more than that — we'd rather see a well-scoped, working subset than an overengineered incomplete system.

## Submission

Please submit your work as a GitHub repository (private is fine — add us as collaborators) or a zip file. Include:

- All source code
- The 10 generated Poster outputs
- Your technical write-up
- Instructions to run the project locally

## Questions

If anything is unclear, feel free to reach out. We'd rather you ask than guess.

---

## Implementation (this repository)

### Setup

```bash
cd ditto-take-home
python -m venv .venv
.venv\Scripts\activate
pip install -e .
copy .env.example .env   # set GEMINI_API_KEY (or GOOGLE_API_KEY)
```

Place user photos under `assets/users/<user_id>/` (JPEG/PNG/WebP) alongside `metadata.md`. Background JPGs must exist under `assets/backgrounds/` per `index.json`.

### Commands

| Command | Purpose |
|--------|---------|
| `python -m poster generate user_01` | Part A: analyze, render poster, write `outputs/user_01/poster.png` and `analysis.json` |
| `python -m poster generate-all` | Run Part A for every `user_*` folder that contains at least one photo |
| `python -m poster edit user_01 "Change to Sunset Glow"` | Part B: interpret NL, update state, re-render (needs prior `outputs/user_01/analysis.json`) |
| `python -m poster edit-loop user_01` | Part B **interactive session**: multi-turn editing loop with history |
| `python demo_edit.py` | Scripted Part B demo: 4-turn edit sequence on user_01 (`--dry-run` skips API) |
| `python -m poster verify-local` | **No API key:** runs unit tests and re-renders every `outputs/user_*/poster.png` from saved `analysis.json` |

Optional: `--output <dir>` to override the output root (default `outputs/`, or `POSTER_OUTPUT_DIR`).

`generate-all` continues through users and reports per-user failures; it exits with an error if any user fails after writing successful outputs.

Transient Gemini errors (`429` / `5xx`, timeouts) are retried in `poster/gemini_llm.py` with backoff; tune with `GEMINI_RETRY_MAX_ATTEMPTS`, `GEMINI_RETRY_BASE_DELAY_S`, `GEMINI_RETRY_MAX_DELAY_S`. Set `POSTER_VERBOSE=0` to quiet logs.

---

## Technical write-up

### How the code is organized

| Area | Main files |
|------|------------|
| CLI | `poster/cli.py` |
| Generate (Part A) | `poster/pipeline.py`, `poster/llm_part_a.py` |
| Edit (Part B) | `poster/edit.py`, `poster/llm_part_b.py` |
| Shared | `poster/gemini_llm.py`, `poster/models.py`, `poster/render.py`, `poster/crop.py`, `poster/backgrounds.py`, `poster/metadata.py` |

Flow: **generate** → read photos + `metadata.md` → Gemini returns a `PosterAnalysis` → validate/normalize → `render_poster` → save `poster.png` + `analysis.json`. **edit** → load JSON → Gemini returns an `EditCommand` → `apply_edit` updates state → render again.

### Stack

- **Python 3.11+**, **Pillow** (canvas), **OpenCV** (Haar-based face crop hints), **Pydantic** (typed LLM output), **google-genai** (Gemini).
- **Canvas** 1080×1920; images sent to vision are resized (long edge ≤ `VISION_MAX_LONG_EDGE` in `poster/config.py`).

### Part A (auto poster)

1. **`run_part_a`** sends every photo (sorted filenames → indices 0…N−1) plus text: profile, allowed backgrounds for gender (`assets/backgrounds/index.json`), and scene/lifestyle guidance for picking a background.
2. The model returns **`image_analysis`** per index, **`rejected_images`**, **`selected_images`** (index, role, position; highest position = hero), **`background`**, **`layout`**.
3. Code then **`_normalize_analysis`** (sort, renumber, cap at 4 images, last slot = `hero`), **`validate_analysis`**, and **`resolve_background_name_or_fallback`** if the name isn’t in the catalog.
4. **`render_poster`** places photos in fixed slots for the chosen layout, runs **`smart_crop_to_aspect`**, draws polaroids, header, and brand text.

Prompt emphasis: quality gates (dark/blurry/faceless), deduping, hero vs supporting roles, variety across picks, and matching background to lifestyle. Temperature **0.2**.

### Part B (natural language edits)

1. **`interpret_edit`** gets the user message plus a compact state blob (`analysis_to_state_dict`): what’s on the poster, what’s available, short descriptions from Part A, and recent history in **`edit-loop`**.
2. The model outputs one **`EditCommand`** JSON: `swap_image`, `remove_image`, `change_background`, `adjust_layout`, or `clarify`. The system prompt ties **spoken directions** (“top right”, “hero”) to **position numbers** for each layout size.
3. **`apply_edit`** performs the change in Python (gender-checked backgrounds, renumbering after remove, etc.). **`clarify`** raises so the CLI can ask again.
4. Poster and **`analysis.json`** are rewritten after each successful edit. **`demo_edit.py`** can run a fixed script; **`--dry-run`** skips the API.

Temperature **0.1**.

### Gemini models

Default `GEMINI_MODEL` is `gemini-2.5-flash-image`. Image-native ids don’t always support JSON response mode, so **`generate_json`** uses JSON mode when supported, otherwise strict “JSON only” instructions and parsing (raw JSON, fenced block, or first `{…}` span).

| Override | Effect |
|----------|--------|
| `GEMINI_ANALYSIS_MODEL` | Part A model (if set) |
| `GEMINI_EDIT_MODEL` | Part B model (if set) |
| `GEMINI_IMAGE_MODEL_MAX_INPUTS` (default 3) | If default model id contains `"image"` and the user has more photos, Part A falls back to `GEMINI_FALLBACK_ANALYSIS_MODEL` |
| `GEMINI_FALLBACK_EDIT_MODEL` | Part B fallback when the default is an image model |

### Cropping

**`crop.py`**: prefer a detected face for centering the crop; otherwise a simple center bias by orientation. **`render.py`** passes small per-slot biases so faces stay visible under overlapping cards.

### Limitations

- No perceptual-hash dedupe — deduping is whatever the LLM decides.
- Haar cascades miss many faces; fallback center crop is imperfect.
- Layouts are fixed templates, not free-form coordinates.
- Edits only swap/remove/reslot/background — no inpainting or relighting.
- Backgrounds are the nine files in `index.json`; bad names are mapped to a valid one, not generated.
