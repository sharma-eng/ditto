# Technical Hints

> These are optional suggestions, not requirements. You're free to take a completely different approach.

## Smart Cropping

The hardest part of rendering a good Poster is handling real-world photos that don't fit neatly into your layout slots. Here are some common failure modes and possible solutions.

### Common Failure Modes

**Head cut off:** A tall photo center-cropped to a landscape slot loses the top of the frame. If the person's head is in the top 20% of the image, center-cropping removes it entirely.

**Torso-only:** An extreme portrait photo (e.g., 9:16 phone screenshot) fitted into a square slot with center-cropping shows only the midsection — no face, no context.

**Tiny subject:** A wide-angle vacation photo where the person is small in the frame. After cropping to fit, the person becomes a barely visible speck.

### Possible Approaches

**Face detection → crop anchor:** Detect the face position first, then anchor the crop region so the face is always included. Libraries like OpenCV, dlib, or cloud APIs (AWS Rekognition, Google Vision) can detect face bounding boxes.

**Saliency detection:** Use saliency maps to identify the most visually important region of the image. Crop around that region. Some models (e.g., DeepGaze, BASNet) can produce saliency maps.

**Subject segmentation:** Segment the main person from the background. Use the segmentation mask to determine how much of the person is captured in any given crop region.

**Heuristic fallback:** If no face/subject is detected, fall back to rule-of-thirds positioning (top-center bias) rather than pure center-crop. Most user photos have the subject in the upper-center area.

## Layout

### Adapting to Image Count

Your layout needs to work with 1, 2, 3, or 4 images. Consider:

- **4 images:** Collage layout with one hero (larger) and 3 supporting images
- **3 images:** Hero + 2 supporting, or triptych
- **2 images:** Side-by-side or hero + one supporting
- **1 image:** Single large image (when quality filtering removes most photos)

### Photo Styling

Looking at the reference Posters, note the visual treatment:
- Photos have slight rotation (±3-8°) for a casual, scrapbook feel
- Photos have drop shadows
- Photos may have white borders (like physical prints)
- The hero image is noticeably larger than supporting images

### Text Placement

- "Your date with" appears above the name
- The user's name is large and prominent
- The Ditto logo appears at the bottom
- Text should not overlap with key photo content

## LLM Integration

### Vision API

For Part A, you'll need a vision-capable model. Some options:
- OpenAI GPT-4o / GPT-4 Vision
- Anthropic Claude (with vision)
- Google Gemini

You can send all photos in a single request or analyze them individually. Consider the trade-offs:
- **Single request:** Model can compare photos directly, better de-duplication
- **Individual requests:** More detailed per-image analysis, easier error handling, higher cost

### Natural Language Editing (Tool Call Integration)

In production, the editing capability from Part B will be called as a tool by our existing conversational agent — it won't be a standalone chat app. Design your solution accordingly: it should accept a natural language string and the current Poster state, then return a structured edit command.

For Part B, the LLM needs to:
1. Receive the current Poster state as context
2. Interpret a natural language edit request
3. Output a structured command (JSON)

Keep the system prompt focused. The model doesn't need to be a general assistant — it only needs to understand Poster editing operations. No frontend work is needed; a CLI or test script is sufficient to demonstrate it works.

## Performance Considerations

This is a work trial, not production code, but it's worth noting:
- LLM API calls are the main bottleneck (typically 2-10 seconds per call)
- Image rendering should be fast (sub-second)
- Consider how many API calls your pipeline makes per Poster generation
- Temperature settings affect output consistency
