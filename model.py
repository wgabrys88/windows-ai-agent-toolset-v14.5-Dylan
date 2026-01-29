"""
VLM API Client - Optimized for 2B Models (Coordinate-Safe)
==========================================================

CRITICAL GUARANTEE: Model only sees normalized coordinates (0-1000)
------------------------------------------------------------------
The model NEVER receives pixel coordinates in any form:
1. Text prompts: Only normalized coords (0-1000)
2. Annotation displays: Only x_norm, y_norm fields used
3. History: No pixel values exposed
4. Examples: All use normalized coords

This eliminates coordinate confusion completely.

Version: 3.2
"""

from __future__ import annotations
import base64, json, time, urllib.request
from typing import Any

MODEL_NAME = "qwen3-vl-2b-instruct"
API_URL = "http://localhost:1234/v1/chat/completions"
REQUEST_TIMEOUT = 60
MAX_API_RETRIES = 3
BACKOFF_FACTOR = 2.0

SYSTEM_PROMPT = """You control a PC. Output ONE action as JSON.

Tools:
click   -> {"tool":"click","x":500,"y":300,"justification":"..."} (MOVES + CLICKS)
move    -> {"tool":"move","x":500,"y":300,"justification":"..."} (ONLY MOVES, NO CLICK)
type    -> {"tool":"type","text":"hello","justification":"..."} (TYPE TEXT)
scroll  -> {"tool":"scroll","dy":200,"justification":"..."} (SCROLL SCREEN)
annotate-> {"tool":"annotate","label":"face1","x":500,"y":300,"description":"person face","justification":"..."} (SAVE LOCATION)
recall  -> {"tool":"recall","label":"face1","justification":"..."} (GET SAVED LOCATION)
done    -> {"tool":"done","justification":"..."} (TASK COMPLETE)

FACE TRACKING:
1. No saved face: Find ONE largest face, annotate as "primary_face", move to it
2. Saved face exists: Move to saved face coords (from tracking status)
3. Face lost: Move to (500,950) bottom and wait
4. Multiple faces: Pick ONE largest, ignore others

IMPORTANT:
- x,y are 0-1000 normalized (0,0=top-left, 1000,1000=bottom-right)
- Use saved annotation coords directly for move
- Use move (not click) for tracking
- Output ONLY ONE JSON object

Examples:
{"tool":"annotate","label":"primary_face","x":620,"y":350","description":"main person face","justification":"save face to track"}
{"tool":"move","x":620,"y":350,"justification":"move to tracked face"}
{"tool":"move","x":500,"y":950,"justification":"no face, move to bottom"}
"""

def encode_image_to_data_uri(image_bytes: bytes) -> str:
    return f"data:image/png;base64,{base64.b64encode(image_bytes).decode('ascii')}"

def format_history(history: list[tuple[str, str, str, bool]]) -> str:
    if not history:
        return ""
    recent = history[-3:]
    lines = []
    for i, (tool, justification, result, success) in enumerate(recent, start=len(history)-len(recent)+1):
        lines.append(f"{i}.[{'OK' if success else 'FAIL'}] {tool}: {result}")
    return "\n".join(lines)

def format_annotations(annotations: dict[str, Any]) -> str:
    if not annotations:
        return ""
    if "primary_face" in annotations:
        data = annotations["primary_face"]
        x_norm = data.get("x_norm")
        y_norm = data.get("y_norm")
        if x_norm is None or y_norm is None:
            return ""
        desc = data.get("description", "")
        return f"Tracking: primary_face at ({x_norm},{y_norm}) - {desc}\nTo move there use: x:{x_norm}, y:{y_norm}"
    lines = []
    for label, data in list(annotations.items())[:3]:
        x_norm = data.get("x_norm")
        y_norm = data.get("y_norm")
        if x_norm is None or y_norm is None:
            continue
        desc = data.get("description", "")
        lines.append(f"{label}: {desc} at ({x_norm},{y_norm})")
    return "\n".join(lines)

def build_user_message(goal: str, history: list[tuple[str, str, str, bool]], annotations: dict[str, Any], image_data_uri: str) -> dict[str, Any]:
    parts = [f"Goal: {goal}"]
    history_str = format_history(history)
    if history_str:
        parts.append(f"\nLast:\n{history_str}")
    annotations_str = format_annotations(annotations)
    if annotations_str:
        parts.append(f"\nTracking:\n{annotations_str}")
    else:
        parts.append("\nNo face tracked. Annotate primary face first.")
    parts.append("\nSee screen. Next:")
    return {
        "role": "user",
        "content": [
            {"type": "text", "text": "".join(parts)},
            {"type": "image", "image_url": {"url": image_data_uri, "detail": "auto"}}
        ]
    }

def call_vlm(goal: str, history: list[tuple[str, str, str, bool]], image_bytes: bytes, annotations: dict[str, Any]) -> str:
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        build_user_message(goal, history, annotations, encode_image_to_data_uri(image_bytes))
    ]
    payload = {"model": MODEL_NAME, "messages": messages, "temperature": 0.0, "max_tokens": 150}
    for attempt in range(MAX_API_RETRIES):
        try:
            req = urllib.request.Request(API_URL, data=json.dumps(payload).encode('utf-8'), headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT * (1 + attempt)) as resp:
                resp_data = json.load(resp)
            choices = resp_data.get("choices")
            if not choices:
                raise RuntimeError("No choices in response")
            content = choices[0].get("message", {}).get("content", "")
            if isinstance(content, list):
                content = "".join(part.get("text", "") if isinstance(part, dict) else str(part) for part in content)
            return str(content) if content else ""
        except Exception as e:
            if attempt < MAX_API_RETRIES - 1:
                delay = BACKOFF_FACTOR ** attempt
                print(f"Request failed, retry in {delay:.1f}s... ({attempt + 1}/{MAX_API_RETRIES})")
                time.sleep(delay)
            else:
                raise RuntimeError(f"VLM failed after {MAX_API_RETRIES} attempts: {e}") from e
    raise RuntimeError("Unexpected retry exit")
