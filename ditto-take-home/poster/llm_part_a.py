from __future__ import annotations

from pathlib import Path

from poster.backgrounds import (
    background_gender_matrix_for_prompt,
    background_names_for_prompt,
)
from poster.config import gemini_model_for_analysis
from poster.gemini_llm import generate_json
from poster.io_util import load_image_rgb, resize_for_vision
from poster.models import PerImageAssessment, PosterAnalysis, RejectedImage, SelectedImage

# Step 4b from prompts/example_image_analysis_prompt.md (scene & lifestyle match).
PART_A_BACKGROUND_SCENE_GUIDE = """
Scene & lifestyle match (strongest signal) — pick the background whose row best fits the SELECTED images:

| Background | Select when the user's photos show... |
| Serene Blue | Quiet, reserved, minimal style; no party scenes; calm and composed vibe. |
| Metallic Luxe | Yachts, high-end parties, upscale social events; wealthy, luxurious lifestyle signals. |
| Night Owl | Active nightlife — bars, pool/billiards, nighttime social events; outgoing after-dark energy. |
| Highway Dusk | Road trips, driving, highway/travel aesthetics; warm yellowish photo tones. Rarely used — only when road trip content is dominant. |
| Forest Green | Trees, parks, greenery, nature, outdoors; fresh and natural vibe. |
| Green Apple Fresh | Clean, natural, social-media-friendly aesthetic; light and fresh visual tone. |
| Sunset Glow | Beach, sunny outdoor, body-forward, party-loving, confident energy. Versatile general-purpose warm background. |
| Full Pink | User's clothing and photos are heavily pink-toned. Rarely used — when in doubt prefer Sunset Glow. |
| Dark Neon | Most photos in dark environments with flash; predominantly black/dark backgrounds; nighttime mystery vibe. |

Color tiebreaker: if several backgrounds fit the scene equally, choose the palette that best matches dominant tones in the selected images.

Default (4c): If no scenario fits clearly, pick the gender-allowed background whose color tone best complements those dominant tones; if still unclear, use **Sunset Glow** (when allowed for this gender).
"""

PART_A_SYSTEM = """You are the image analysis engine for an automated Ditto poster tool (same role as prompts/example_image_analysis_prompt.md).

You MUST:
1. Analyze every input image and record one structured object per index in `image_analysis` (all Step 1 dimensions).
2. De-duplicate pairwise: two images are redundant if they share similar angle/framing, same scene or environment, same outfit and posture, and no meaningful new information — keep the stronger (quality + information), reject the rest with reasons.
3. From the de-duplicated, good-quality set, select images and rank by importance (position 1 = least prominent → highest position = hero).

Selection & ranking (priority tiers for hero — hero is always highest position):
- Hero: best quality portrait — upper-body or half-body, face clearly visible, clean composition; front-facing or near front-facing; well-lit unobstructed face; stable composition; reasonably clean background. No emotional/vibe judgment — if nothing fits perfectly, closest match. If no clear hero, pick clearest face even if composition is imperfect.
- Next tier: body / figure (physique or full figure).
- Next: interest / lifestyle (hobby, activity, context).
- Lowest: group (user with others).

Quality gate (HARD REJECT — never select, always add to rejected_images):
- Images that are predominantly dark, underexposed, or where the subject is barely visible. If more than ~40 percent of the image is near-black and the subject is hard to make out, REJECT it.
- Images that are severely blurry, out of focus, or extremely low resolution.
- Images where the person's face is completely hidden (back of head only, fully covered) unless it is clearly a compelling body/physique shot.
- Screenshots, memes, text overlays, or non-photographic content.

Selection rules:
- Strongly prefer images with people. Avoid no-person images unless exceptional context and no better alternative.
- If a tier has no matching image, skip it — do not force-fill with weak photos.
- If several images compete for one tier, pick higher information density and technical quality.
- **Scene diversity (match Ditto reference posters):** A strong four-tile collage mixes **different kinds of moments** — typically **one hero portrait**, **one body/figure or full-length outdoor shot**, **one lifestyle/context shot** (mirror selfie, hobby, travel, home — counts as `lifestyle` even if “bathroom mirror”), and **at most one primary group shot** (user clearly with friends as the focus). **Do not select two images that are both mainly “group at night / bar / party”** when another acceptable photo offers a **different environment** (e.g. mirror, solo outdoor, gym). A mirror selfie with a visible face is usually **preferable to a second group photo** once you already have one group image.
- **Visual variety:** When selecting 4 images the set MUST span at least 3 visually distinct environments or framings (e.g. outdoor + mirror + group + portrait). Do NOT select 4 images that are all the same type of close-up selfie in similar settings. Each photo should show the person from a noticeably different angle, distance, or context.
- **Target four selections** when four acceptable, **category-distinct** images exist after de-dupe. True near-duplicates (same pose, same people arrangement, same venue moment) stay merged into one pick.
- Use **three** only when a fourth would be clearly a duplicate or below the quality bar. Use **1–2** when variety or quality is truly limited. **Never** pad with weak or duplicate-quality photos just to reach 3 or 4.

Background: filter to gender-allowed names only, then follow the scene guide and color tiebreaker in the user message. If ethnicity is omitted, use scene/vibe/color only; default to Sunset Glow when uncertain (if allowed for gender).

Edge cases:
- All images similar: pick the best distinct variants; still rank; fewer than 4 is OK.
- No group or lifestyle: fine — fewer images beats weak ones.
- No people: deprioritize heavily; only include no-person shots if fewer than 3 images with people exist (and even then prefer people).
- Many input images: same rules; never pad to reach a count with weak photos.

Output ONLY valid JSON per the user message schema. No markdown fences, no commentary."""


def _user_message(
    gender: str,
    ethnicity: str,
    display_name: str,
    filenames: list[str],
) -> str:
    bg_allowed = background_names_for_prompt(gender)
    gender_matrix = background_gender_matrix_for_prompt()
    files_lines = "\n".join(f"  [{i}] {fn}" for i, fn in enumerate(filenames))
    n = len(filenames)
    return f"""Profile:
- name: {display_name}
- gender: {gender} (use ONLY backgrounds allowed for this gender)
- ethnicity: {ethnicity or "unspecified"} (if unspecified, background from scene/vibe/color only; default Sunset Glow when uncertain if allowed)

Photos (index = array position):
{files_lines}

### Allowed backgrounds for this gender (exact name string required)
{bg_allowed}

### Gender eligibility (4a) — full catalog
{gender_matrix}

### Background selection (4b–4c)
{PART_A_BACKGROUND_SCENE_GUIDE}

Return JSON with this exact shape:
{{
  "image_analysis": [
    {{
      "index": <0..{n - 1}>,
      "subjects": "<single person | multiple people | no people — who is in frame>",
      "framing": "<upper-body | half-body | full-body | close-up | wide shot>",
      "face_clarity": "<clearly visible and unobstructed | partial | distant | none>",
      "body_visibility": "<does it showcase physique/figure? short phrase>",
      "scene": "<hobby, interest, lifestyle, or social setting>",
      "quality": "<lighting, sharpness, composition>",
      "lighting_condition": "<natural daylight | indoor | nighttime | flash photography>",
      "dominant_colors": "<warm | cool | neutral | pink | dark | etc.>",
      "environment": "<outdoors-nature | urban | bar-nightlife | beach | gym | home | party-event | road-travel | other>"
    }}
  ],
  "rejected_images": [{{"index": <int>, "reason": "<string>"}}],
  "selected_images": [
    {{"index": <int>, "role": "group|lifestyle|body|hero|other", "position": <1-4>}}
  ],
  "background": "<exact background name from allowed list for gender>",
  "layout": "1-image"|"2-image"|"3-image"|"4-image"
}}

Rules:
- `image_analysis`: exactly one object per index 0..{n - 1}, each index once.
- `selected_images`: positions 1..K contiguous, K = len(selected_images); highest position = hero role.
- `layout` must be "1-image", "2-image", "3-image", or "4-image" matching the number of selected_images.
- If **at least four** photos are good enough and **not all redundant**, output **four** selections (layout "4-image"). Reserve **3** or fewer for genuinely limited sets.
- For four selections: **roles should reflect variety** — avoid assigning `group` to more than **one** position unless no lifestyle/body/other distinct shot exists; use `lifestyle` for mirror selfies and solo indoor moments.
- Single selection: one entry, role "hero", position 1.
- Never select an index listed in rejected_images; no duplicate indices in selected_images.
"""


def _parse_image_analysis(raw: object, n: int) -> list[PerImageAssessment]:
    if not isinstance(raw, list):
        return []
    out: list[PerImageAssessment] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        try:
            idx = int(item["index"])
        except (KeyError, TypeError, ValueError):
            continue
        if idx < 0 or idx >= n:
            continue
        tech = item.get("quality")
        if tech is None or (isinstance(tech, str) and tech == ""):
            tech = item.get("technical_quality", "")
        out.append(
            PerImageAssessment(
                index=idx,
                subjects=str(item.get("subjects", "")),
                framing=str(item.get("framing", "")),
                face_clarity=str(item.get("face_clarity", "")),
                body_visibility=str(item.get("body_visibility", "")),
                scene=str(item.get("scene", "")),
                quality=str(tech or ""),
                lighting_condition=str(item.get("lighting_condition", "")),
                dominant_colors=str(item.get("dominant_colors", "")),
                environment=str(item.get("environment", "")),
            )
        )
    out.sort(key=lambda x: x.index)
    return out


def run_part_a(
    photo_paths: list[Path],
    gender: str,
    ethnicity: str,
    display_name: str,
    user_id: str,
) -> PosterAnalysis:
    if not photo_paths:
        raise ValueError("No photos found in user folder")

    filenames = [p.name for p in photo_paths]

    contents: list[object] = [
        "The following images are the user's photos in order: index 0, then 1, then 2, and so on.",
    ]
    for p in photo_paths:
        contents.append(resize_for_vision(load_image_rgb(p)))

    contents.append(_user_message(gender, ethnicity, display_name, filenames))

    analysis_model = gemini_model_for_analysis(len(photo_paths))
    data = generate_json(
        system_instruction=PART_A_SYSTEM,
        contents=contents,
        temperature=0.2,
        model=analysis_model,
    )

    n = len(filenames)
    image_analysis = _parse_image_analysis(data.get("image_analysis"), n)

    selected = [
        SelectedImage(index=x["index"], role=str(x["role"]), position=int(x["position"]))
        for x in data["selected_images"]
    ]
    rejected = [
        RejectedImage(index=x["index"], reason=str(x["reason"])) for x in data.get("rejected_images", [])
    ]

    analysis = PosterAnalysis(
        user=user_id,
        selected_images=selected,
        rejected_images=rejected,
        background=str(data["background"]),
        layout=data["layout"],  # type: ignore[arg-type]
        photo_filenames=filenames,
        image_analysis=image_analysis,
    )
    analysis = _normalize_analysis(analysis)
    return analysis


def _normalize_analysis(a: PosterAnalysis) -> PosterAnalysis:
    """Sort by position, renumber 1..K, force last slot to hero, sync layout."""
    sel = sorted(a.selected_images, key=lambda s: s.position)
    fixed: list[SelectedImage] = []
    for i, s in enumerate(sel, start=1):
        role = s.role
        if i == len(sel):
            role = "hero"
        fixed.append(SelectedImage(index=s.index, role=role, position=i))

    k = len(fixed)
    if k == 0:
        raise ValueError("Model returned no selected images")
    if k > 4:
        fixed = fixed[-4:]
        for i, s in enumerate(fixed, start=1):
            fixed[i - 1] = SelectedImage(
                index=s.index, role="hero" if i == len(fixed) else s.role, position=i
            )
        k = 4

    placed = {s.index for s in fixed}
    rejected_clean = [r for r in a.rejected_images if r.index not in placed]

    layout = f"{k}-image"  # type: ignore[assignment]
    return PosterAnalysis(
        user=a.user,
        selected_images=fixed,
        rejected_images=rejected_clean,
        background=a.background,
        layout=layout,
        photo_filenames=a.photo_filenames,
        image_analysis=a.image_analysis,
    )


def validate_analysis(a: PosterAnalysis, num_photos: int) -> None:
    allowed = set(range(num_photos))
    seen: set[int] = set()
    for s in a.selected_images:
        if s.index not in allowed:
            raise ValueError(f"Invalid image index {s.index} (have {num_photos} photos)")
        if s.index in seen:
            raise ValueError(f"Duplicate index {s.index} in selection")
        seen.add(s.index)
