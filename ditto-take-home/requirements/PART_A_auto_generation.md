# Part A — Automatic Poster Generation

## Overview

Given a set of user-uploaded photos and metadata, automatically generate a complete Poster image. The pipeline should handle image analysis, selection, ranking, background matching, intelligent cropping, and final rendering.

## Input

Each user has a folder containing:

- `metadata.md` — User profile information (name, gender, ethnicity, preferences, etc.)
- `{Name}-1.jpeg`, `{Name}-2.jpeg`, ... — User-uploaded photos (typically 5–7, sometimes more)

The metadata file contains structured profile data in plain text, including basic info (name, gender, ethnicity, height) and in-depth preferences (green flags, red flags, date activity, etc.). For Poster generation, the most relevant fields are **name**, **gender**, and **ethnicity**.

## Pipeline

```
Photos + Metadata
      ↓
┌─────────────────┐
│  Image Analysis  │  ← LLM with vision capability
│  (per photo)     │
└────────┬────────┘
         ↓
┌─────────────────┐
│  De-duplication  │  ← Remove near-identical photos
│  & Quality Filter│
└────────┬────────┘
         ↓
┌─────────────────┐
│  Selection &     │  ← Pick best 1–4 images
│  Ranking         │
└────────┬────────┘
         ↓
┌─────────────────┐
│  Background      │  ← Choose from 9 available backgrounds
│  Selection       │
└────────┬────────┘
         ↓
┌─────────────────┐
│  Smart Cropping  │  ← Detect subject, crop appropriately
│  & Layout        │
└────────┬────────┘
         ↓
┌─────────────────┐
│  Render Poster   │  ← Compose final image
└─────────────────┘
```

## Requirements

### 1. Image Analysis

Use a vision-capable LLM to analyze each photo. An example prompt is provided at `prompts/example_image_analysis_prompt.md` for reference — you should design and write your own prompts as part of this exercise.

For each image, the system should assess:
- Who is in the frame (single person, group, no people)
- Framing (upper-body, full-body, close-up, etc.)
- Face clarity and visibility
- Scene/context (hobby, lifestyle, social setting)
- Technical quality (lighting, sharpness, composition)
- Dominant color tones

### 2. De-duplication & Quality Filter

**De-duplication:** If two or more photos are near-identical (same angle, same scene, same outfit, no new visual information), keep only the strongest one.

**Quality filter:** The system should be able to identify and exclude genuinely poor photos — blurry, badly lit, poorly composed. This is not just about picking "the best 4"; it's about knowing when a photo isn't good enough to use at all.

**Flexible count:** The standard output is 3–4 images. However:
- If a user has many redundant photos, de-duplicate down before selecting
- If a user's photos are all poor quality, it's acceptable to select only 1–2 images
- Never pad with bad photos just to reach 3

### 3. Selection & Ranking

From the filtered set, select images and rank by importance (lowest → highest). The last image in the ranked list is the **hero image** (the most prominent position on the Poster).

Priority tiers:
1. **Hero** (highest) — Best quality portrait, face clearly visible
2. **Body/figure shot** — Shows physique or full figure
3. **Interest/lifestyle** — Conveys a hobby, activity, or context
4. **Group photo** — User with friends/others

### 4. Background Selection

Choose one background from the 9 available options. The selection should consider:
- Gender compatibility (some backgrounds are male-only or female-only)
- Scene/vibe match with the user's photos
- Color tone harmony

See `assets/backgrounds/index.json` for the full list and gender rules.

### 5. Smart Cropping (Important — and Hard)

This is one of the most challenging parts of the project. Getting face-aware cropping right across extreme aspect ratios, off-center subjects, and varied photo quality is a substantial problem. We don't expect a perfect solution, but we want to see thoughtful handling of common failure modes. **Prioritize getting a working end-to-end system first (including Part B), then invest in cropping quality.**

User-uploaded photos come in all shapes and sizes. The system must handle:

**Off-center subjects:** The main person might be in a corner, not centered. Cropping should detect the subject position and crop around them, not blindly center-crop.

**Small subjects:** In some photos (e.g., wide-angle group shots), the user might be very small in the frame. The system should detect this and either zoom in appropriately or deprioritize the photo.

**Extreme aspect ratios:** Photos might be very tall (phone screenshots), very wide (panoramas), or other unusual shapes. When fitting these into the Poster's display areas, the system must:
- Preserve the most important content (face, upper body)
- **Never** produce a result where the head is cut off and only the torso is visible
- **Never** produce a result where the face is partially cropped at the edge

Suggested approaches (not required):
- Face detection to anchor the crop region
- Saliency detection to find the most important area
- Subject segmentation to understand the person's full extent

### 6. Layout & Rendering

Compose the selected images, background, user's name, and the text "Your date with" into a final Poster image.

Refer to the example Posters in `assets/references/` for the visual style. You don't need to replicate the exact design — use them as a reference for the general feel:
- Photo collage style with slight rotation/tilt on each image
- Name displayed prominently
- "Your date with" header text
- Background fills the canvas behind photos
- Ditto logo/branding at the bottom

The layout should adapt based on how many images are selected (1, 2, 3, or 4).

## Output

For each user, produce:

1. A Poster image file (PNG or JPG)
2. A JSON file with the analysis results:

```json
{
  "user": "user_01",
  "selected_images": [
    { "index": 2, "role": "group", "position": 1 },
    { "index": 0, "role": "lifestyle", "position": 2 },
    { "index": 4, "role": "body", "position": 3 },
    { "index": 1, "role": "hero", "position": 4 }
  ],
  "rejected_images": [
    { "index": 3, "reason": "duplicate of index 4, lower quality" }
  ],
  "background": "Sunset Glow",
  "layout": "4-image"
}
```

## Stability

When run multiple times on the same input, the output should be reasonably consistent. Some variation is acceptable (LLMs are non-deterministic), but the system shouldn't wildly change its selections between runs.
