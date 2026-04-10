from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

ImageRole = Literal["hero", "body", "lifestyle", "group", "other"]
LayoutId = Literal["1-image", "2-image", "3-image", "4-image"]


class SelectedImage(BaseModel):
    index: int = Field(ge=0, description="Zero-based index in the sorted photo list")
    role: str
    position: int = Field(ge=1, le=4, description="1 = least prominent, 4 = hero")


class RejectedImage(BaseModel):
    index: int = Field(ge=0)
    reason: str


class PerImageAssessment(BaseModel):
    """Vision assessment for one upload (matches prompts/example_image_analysis_prompt.md Step 1)."""

    index: int = Field(ge=0, description="Index in sorted photo list")
    subjects: str = Field(
        default="",
        description="Who is in frame: single person, multiple people, or none",
    )
    framing: str = Field(
        default="",
        description="upper-body / half-body / full-body / close-up / wide shot",
    )
    face_clarity: str = Field(
        default="",
        description="Face clearly visible and unobstructed vs partial / distant / none",
    )
    body_visibility: str = Field(
        default="",
        description="Does the image showcase physique or full figure?",
    )
    scene: str = Field(default="", description="Hobby, interest, lifestyle, or social setting")
    quality: str = Field(default="", description="Lighting, sharpness, composition (technical quality)")
    lighting_condition: str = Field(
        default="",
        description="natural daylight / indoor / nighttime / flash photography",
    )
    dominant_colors: str = Field(
        default="",
        description="Overall tone: warm, cool, neutral, pink, dark, etc.",
    )
    environment: str = Field(
        default="",
        description="e.g. outdoors-nature, urban, bar-nightlife, beach, gym, home, party-event, road-travel",
    )


class PosterAnalysis(BaseModel):
    """Persisted analysis + state for Part A output and Part B."""

    model_config = ConfigDict(extra="ignore")

    user: str
    selected_images: list[SelectedImage]
    rejected_images: list[RejectedImage] = Field(default_factory=list)
    background: str
    layout: LayoutId
    # Original filenames in sorted order (for reproducibility / debugging)
    photo_filenames: list[str] = Field(default_factory=list)
    # One entry per input photo from Part A vision pass (may be empty for legacy JSON)
    image_analysis: list[PerImageAssessment] = Field(default_factory=list)


class EditCommand(BaseModel):
    """Structured output from Part B LLM."""

    model_config = ConfigDict(extra="ignore")

    action: Literal[
        "swap_image",
        "remove_image",
        "change_background",
        "adjust_layout",
        "clarify",
    ]
    target_position: int | None = Field(default=None, ge=1, le=4)
    new_image_index: int | None = Field(default=None, ge=0)
    new_background: str | None = None
    new_layout: LayoutId | None = None
    remove_weakest: bool | None = None
    reason: str = ""
    clarification_question: str | None = None


def analysis_to_state_dict(analysis: PosterAnalysis) -> dict[str, Any]:
    placed = {s.index for s in analysis.selected_images}
    all_indices = set(range(len(analysis.photo_filenames)))
    available = sorted(all_indices - placed)
    return {
        "user": analysis.user,
        "selected_images": [s.model_dump() for s in analysis.selected_images],
        "rejected_images": [r.model_dump() for r in analysis.rejected_images],
        "background": analysis.background,
        "layout": analysis.layout,
        "photo_filenames": analysis.photo_filenames,
        "image_analysis": [x.model_dump() for x in analysis.image_analysis],
        "available_indices": available,
    }
