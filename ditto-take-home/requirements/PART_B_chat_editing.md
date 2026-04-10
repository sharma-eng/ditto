# Part B — Natural Language Poster Editing

## Overview

After a Poster is automatically generated, it should be possible to modify it through natural language instructions. The system interprets a plain-text edit request, produces a structured command, and re-renders the Poster accordingly.

**Important context:** In production, this will not be a standalone chat UI. It will be integrated into our existing conversational agent as a **tool call** — the agent receives a natural language request from the user, calls your editing function, and gets back an updated Poster. Design your solution with this in mind: the core deliverable is the **interpretation and rendering pipeline**, not a frontend.

## Scope

The editing system handles **Poster composition changes only**. It does NOT modify the images themselves (no filters, no retouching, no AI image editing).

### Supported Operations

| Operation | Description | Example User Messages |
|-----------|-------------|----------------------|
| **Swap image** | Replace one photo with another from the user's uploads | "Use photo 3 instead of the bottom one" / "Replace the hero image" |
| **Remove image** | Remove a photo from the Poster (reducing the layout) | "Remove the group photo" / "Take out the bottom left one" |
| **Change background** | Switch to a different background | "Change to Sunset Glow" / "Use a warmer background" |
| **Adjust layout** | Change the overall arrangement of images | "Make the main photo bigger" / "Switch to a 3-photo layout" |

### NOT in Scope

- Editing individual photos (cropping, filtering, color adjustment)
- Adding new photos that weren't in the original set
- Modifying text content (name, "Your date with" header)
- Generating new images with AI

## Architecture

Think of this as a tool that a conversational agent can call:

```
Natural language instruction (string)
  + Current Poster state (JSON)
         ↓
┌────────────────────┐
│  LLM Interpreter   │  ← Understands intent, maps to structured command
│                    │
│  Context: current  │  ← Knows which images are placed, which background
│  Poster state      │     is active, what's available to swap in
└────────┬───────────┘
         ↓
   Structured command (JSON)
         ↓
┌────────────────────┐
│  Poster Renderer   │  ← Re-renders Poster with updated configuration
└────────────────────┘
         ↓
   Updated Poster image + updated state
```

### State Awareness

The LLM must know the current state of the Poster at all times:
- Which images are currently placed and in what positions
- Which images from the user's set are NOT currently used (available for swapping in)
- Which background is active
- The current layout configuration

This state should be passed as context with each edit request.

### Structured Output

The LLM should output a structured command, not free-form text. Example:

```json
{
  "action": "swap_image",
  "target_position": 2,
  "new_image_index": 4,
  "reason": "User requested replacing the bottom-left photo with photo 5"
}
```

```json
{
  "action": "change_background",
  "new_background": "Forest Green",
  "reason": "User asked for a nature-themed background"
}
```

```json
{
  "action": "remove_image",
  "target_position": 1,
  "reason": "User wants to remove the group photo"
}
```

### Fuzzy Intent Handling

The system should handle moderately ambiguous requests:

| User says | Expected interpretation |
|-----------|----------------------|
| "Use a brighter background" | Select a background with warmer/lighter tones |
| "The main photo isn't great" | Suggest available alternatives for the hero position |
| "Too many photos" | Remove the weakest image |
| "Something more chill" | Could refer to background tone — ask for clarification or make a reasonable choice |

You don't need to build a general-purpose AI assistant. The LLM only needs to understand Poster-related modifications.

## Demonstrating It Works

You do **not** need to build a chat UI or any frontend. A simple CLI, test script, or any other method that demonstrates the pipeline working is sufficient. For example:

- A script that takes a natural language string and a Poster state, then outputs the updated Poster
- A CLI loop that accepts edit commands and re-renders after each one
- A test suite showing various edit requests and their results

The focus is on the **quality of the natural language understanding and the rendering pipeline**, not on presentation.

## Multi-Turn Editing

The system should support sequential edits:

```
Request: "Remove the group photo"
→ Poster updates to 3 images

Request: "Actually, swap the hero with photo 2"
→ Hero image changes

Request: "Change to a darker background"
→ Background updates
```

Each edit builds on the previous state. The system should maintain awareness of the conversation history and current Poster state across multiple requests.
