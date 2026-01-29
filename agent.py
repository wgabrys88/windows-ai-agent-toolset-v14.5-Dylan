"""
Windows AI Agent - Main Control System
======================================

A vision-based AI agent that controls Windows desktop applications using a
Vision-Language Model (VLM) with advanced self-correction and visual annotation
capabilities. The agent can see, reason, act, and learn from its observations.

COORDINATE SYSTEM ARCHITECTURE:
------------------------------
TWO coordinate systems are used throughout:

1. NORMALIZED COORDS (0-1000):
   - Used by model for decisions
   - Stored in annotations as "x_norm", "y_norm"
   - Range: 0-1000 (independent of screen resolution)
   
2. PIXEL COORDS (actual screen):
   - Used by Windows input injection (tools.py)
   - Stored in annotations as "x", "y"
   - Range: 0-screen_width, 0-screen_height

CONVERSION RULES:
- Model outputs: ALWAYS normalized (0-1000)
- Annotation storage: BOTH formats stored
- Tool execution: Converts normalized -> pixel
- Display to model: ALWAYS show normalized

Core Features:
-------------
- High-DPI aware screen capture with configurable quality
- Real-time visual overlay showing agent's actions and annotations
- Self-correction mechanism with action validation
- Persistent annotation database for spatial knowledge retention
- Support for: click, move, type, scroll, annotate, recall, done
- Robust error handling with automatic retry logic

Version: 3.2 (Production)
"""

from __future__ import annotations
import json, os, sys, time
from datetime import datetime
from pathlib import Path
from typing import Any, Literal
from model import call_vlm
from tools import mouse_click, mouse_move, scroll, set_dpi_awareness, type_text
from vision import capture_screen, close_overlay, init_overlay, update_overlay, test_overlay

ActionTool = Literal["click", "move", "type", "scroll", "annotate", "recall", "done"]
MAX_RETRIES = 3
RETRY_DELAY = 0.5

class AnnotationManager:
    def __init__(self, db_path: Path, screen_width: int, screen_height: int):
        self.db_path = db_path
        self.screen_width = screen_width
        self.screen_height = screen_height
        self.annotations: dict[str, dict[str, Any]] = {}
        self.load()
    
    def load(self) -> None:
        if self.db_path.exists():
            try:
                with self.db_path.open("r", encoding="utf-8") as f:
                    self.annotations = json.load(f)
            except (json.JSONDecodeError, IOError):
                self.annotations = {}
    
    def save(self) -> None:
        try:
            with self.db_path.open("w", encoding="utf-8") as f:
                json.dump(self.annotations, f, indent=2)
        except IOError as e:
            print(f"WARNING: Failed to save annotations: {e}")
    
    def add(self, label: str, x_norm: int, y_norm: int, width: int, height: int, description: str, confidence: float = 1.0) -> None:
        px = int(x_norm * self.screen_width / 1000)
        py = int(y_norm * self.screen_height / 1000)
        self.annotations[label] = {
            "x": px, "y": py, "x_norm": x_norm, "y_norm": y_norm,
            "width": width, "height": height, "description": description,
            "timestamp": datetime.now().isoformat(), "confidence": confidence
        }
        self.save()
    
    def recall(self, label: str) -> dict[str, Any] | None:
        return self.annotations.get(label)
    
    def get_all(self) -> dict[str, dict[str, Any]]:
        return self.annotations
    
    def get_normalized_coords(self, label: str) -> tuple[int, int] | None:
        annotation = self.annotations.get(label)
        if not annotation:
            return None
        if "x_norm" in annotation and "y_norm" in annotation:
            return annotation["x_norm"], annotation["y_norm"]
        px = annotation.get("x", 0)
        py = annotation.get("y", 0)
        return int(px * 1000 / self.screen_width), int(py * 1000 / self.screen_height)
    
    def remove(self, label: str) -> bool:
        if label in self.annotations:
            del self.annotations[label]
            self.save()
            return True
        return False
    
    def clear_old(self, max_count: int = 1000) -> None:
        if len(self.annotations) > max_count:
            sorted_items = sorted(self.annotations.items(), key=lambda x: x[1].get("timestamp", ""), reverse=True)
            self.annotations = dict(sorted_items[:max_count])
            self.save()

def parse_model_response(response: str) -> dict[str, Any] | None:
    response_str = response.strip()
    if response_str.startswith("```"):
        response_str = "\n".join(line for line in response_str.split("\n") if not line.strip().startswith("```"))
    start_idx = response_str.find('{')
    if start_idx == -1:
        return None
    brace_count = 0
    end_idx = start_idx
    for i in range(start_idx, len(response_str)):
        if response_str[i] == '{':
            brace_count += 1
        elif response_str[i] == '}':
            brace_count -= 1
            if brace_count == 0:
                end_idx = i
                break
    if brace_count != 0:
        return None
    try:
        return json.loads(response_str[start_idx:end_idx + 1])
    except json.JSONDecodeError:
        return None

def extract_coordinate(value: Any) -> float:
    return float(value[0]) if isinstance(value, list) and value else float(value)

def normalize_to_pixels(coord_norm: float, screen_size: int, max_norm: int = 1000) -> int:
    return int(coord_norm * screen_size / max_norm)

def validate_action(cmd: dict[str, Any], screen_width: int, screen_height: int) -> tuple[bool, str]:
    tool = cmd.get("tool", "")
    if tool in ["click", "move", "annotate"]:
        try:
            x_norm = extract_coordinate(cmd.get("x", 0))
            y_norm = extract_coordinate(cmd.get("y", 0))
            if not (0 <= x_norm <= 1000) or not (0 <= y_norm <= 1000):
                return False, f"Coordinates out of range: x={x_norm}, y={y_norm}"
        except (ValueError, TypeError) as e:
            return False, f"Invalid coordinates: {e}"
    elif tool == "scroll":
        try:
            dx = extract_coordinate(cmd.get("dx", 0))
            dy = extract_coordinate(cmd.get("dy", 0))
            if abs(dx) > 10000 or abs(dy) > 10000:
                return False, f"Scroll values too large: dx={dx}, dy={dy}"
        except (ValueError, TypeError) as e:
            return False, f"Invalid scroll values: {e}"
    elif tool == "type":
        text = cmd.get("text", "")
        if not isinstance(text, str) or len(text) > 1000:
            return False, f"Invalid text: {type(text)} len={len(text)}"
    elif tool == "annotate":
        if not all(k in cmd for k in ["label", "x", "y", "description"]):
            return False, "Missing required annotate fields"
    elif tool == "recall":
        if "label" not in cmd:
            return False, "Recall requires label"
    return True, "Valid"

def execute_action(cmd: dict[str, Any], screen_width: int, screen_height: int, justification: str, annotations: AnnotationManager) -> tuple[str, dict[str, Any] | None, bool]:
    tool: ActionTool = cmd.get("tool", "")
    match tool:
        case "click":
            x_norm = extract_coordinate(cmd.get("x", 0))
            y_norm = extract_coordinate(cmd.get("y", 0))
            px = normalize_to_pixels(x_norm, screen_width)
            py = normalize_to_pixels(y_norm, screen_height)
            update_overlay("click", x=px, y=py, justification=justification)
            mouse_click(px, py)
            return "Click executed", {"tool": "click", "px": px, "py": py, "justification": justification}, True
        case "move":
            x_norm = extract_coordinate(cmd.get("x", 0))
            y_norm = extract_coordinate(cmd.get("y", 0))
            px = normalize_to_pixels(x_norm, screen_width)
            py = normalize_to_pixels(y_norm, screen_height)
            update_overlay("move", x=px, y=py, justification=justification)
            mouse_move(px, py)
            return f"Moved to norm({int(x_norm)},{int(y_norm)}) px({px},{py})", {"tool": "move", "px": px, "py": py, "justification": justification}, True
        case "type":
            text = str(cmd.get("text", ""))
            update_overlay("type", text=text, justification=justification)
            type_text(text)
            return f'Typed "{text}"', {"tool": "type", "text": text, "justification": justification}, True
        case "scroll":
            dx = extract_coordinate(cmd.get("dx", 0))
            dy = extract_coordinate(cmd.get("dy", 0))
            update_overlay("scroll", dx=dx, dy=dy, justification=justification)
            scroll(dx, dy)
            return f"Scrolled dx={dx} dy={dy}", {"tool": "scroll", "dx": dx, "dy": dy, "justification": justification}, True
        case "annotate":
            label = str(cmd.get("label", ""))
            x_norm = int(extract_coordinate(cmd.get("x", 0)))
            y_norm = int(extract_coordinate(cmd.get("y", 0)))
            px = normalize_to_pixels(x_norm, screen_width)
            py = normalize_to_pixels(y_norm, screen_height)
            width = int(cmd.get("width", 100))
            height = int(cmd.get("height", 100))
            description = str(cmd.get("description", ""))
            confidence = float(cmd.get("confidence", 1.0))
            annotations.add(label, x_norm, y_norm, width, height, description, confidence)
            update_overlay("annotate", x=px, y=py, justification=f"{label}: {description}")
            return f'Annotated "{label}" at norm({x_norm},{y_norm})', {"tool": "annotate", "label": label, "x_norm": x_norm, "y_norm": y_norm, "px": px, "py": py, "justification": justification}, True
        case "recall":
            label = str(cmd.get("label", ""))
            coords = annotations.get_normalized_coords(label)
            if coords:
                x_norm, y_norm = coords
                annotation = annotations.recall(label)
                desc = annotation.get("description", "") if annotation else ""
                px = normalize_to_pixels(x_norm, screen_width)
                py = normalize_to_pixels(y_norm, screen_height)
                update_overlay("recall", x=px, y=py, justification=f"Recalled: {label}")
                return f'Recalled "{label}" at norm({x_norm},{y_norm}): {desc}', {"tool": "recall", "label": label, "x_norm": x_norm, "y_norm": y_norm, "justification": justification}, True
            else:
                return f'Annotation "{label}" not found', None, False
        case "done":
            return "Task completed", None, True
        case _:
            raise ValueError(f"Unknown tool: {tool}")

def screen_unchanged(prev_path: Path, curr_path: Path) -> bool:
    try:
        prev_size = prev_path.stat().st_size
        curr_size = curr_path.stat().st_size
        if abs(prev_size - curr_size) < 100:
            return prev_path.read_bytes() == curr_path.read_bytes()
        return False
    except (OSError, IOError):
        return False

def main() -> None:
    goal = input("Enter the goal for the AI agent: ").strip()
    if not goal:
        print("No goal provided.")
        return
    timestamp = time.strftime("%Y%m%d_%H%M%S")
    run_dir = Path("dump") / f"run_{timestamp}"
    run_dir.mkdir(parents=True, exist_ok=True)
    log_path = run_dir / "log.txt"
    set_dpi_awareness()
    import ctypes
    screen_width = ctypes.windll.user32.GetSystemMetrics(0)
    screen_height = ctypes.windll.user32.GetSystemMetrics(1)
    annotations = AnnotationManager(run_dir / "annotations.json", screen_width, screen_height)
    init_overlay()
    
    test_mode = input("Run overlay test? (y/n): ").strip().lower()
    if test_mode == 'y':
        test_overlay()
    
    history: list[tuple[str, str, str, bool]] = []
    with log_path.open("w", encoding="utf-8") as log_file:
        log_file.write(f"Goal: {goal}\nScreen: {screen_width}x{screen_height}\nCoords: Model uses 0-1000 normalized\nStart: {datetime.now().isoformat()}\n{'-'*80}\n\n")
        log_file.flush()
        step = 0
        img_path = run_dir / f"step{step:03d}_screen.png"
        image_bytes = capture_screen(str(img_path), annotations=annotations.get_all())
        log_file.write(f"Step {step:03d}: Initial screenshot\n\n")
        log_file.flush()
        max_steps = 100
        consecutive_failures = 0
        for step in range(1, max_steps + 1):
            print(f"\n{'='*80}\nStep {step}/{max_steps}\n{'='*80}")
            retry_count = 0
            action_success = False
            while retry_count < MAX_RETRIES and not action_success:
                try:
                    response = call_vlm(goal, history, image_bytes, annotations.get_all())
                except Exception as e:
                    print(f"ERROR: Model call failed: {e}")
                    log_file.write(f"ERROR step {step:03d}: {e}\n")
                    retry_count += 1
                    if retry_count < MAX_RETRIES:
                        time.sleep(RETRY_DELAY * retry_count)
                        continue
                    else:
                        break
                cmd = parse_model_response(response)
                if cmd is None:
                    print(f"ERROR: Failed to parse JSON")
                    log_file.write(f"ERROR step {step:03d}: Parse failed\nRaw: {response}\n\n")
                    retry_count += 1
                    if retry_count < MAX_RETRIES:
                        time.sleep(RETRY_DELAY)
                        continue
                    else:
                        break
                if "tool" not in cmd:
                    print(f"ERROR: No tool specified")
                    log_file.write(f"ERROR step {step:03d}: No tool\n")
                    break
                tool: ActionTool = cmd["tool"]
                justification = cmd.get("justification", "")
                is_valid, validation_msg = validate_action(cmd, screen_width, screen_height)
                if not is_valid:
                    print(f"ERROR: Validation failed: {validation_msg}")
                    log_file.write(f"ERROR step {step:03d}: {validation_msg}\n")
                    retry_count += 1
                    if retry_count < MAX_RETRIES:
                        time.sleep(RETRY_DELAY)
                        continue
                    else:
                        break
                if tool == "done":
                    print(f"SUCCESS: {justification}")
                    log_file.write(f"Step {step:03d}: DONE\nJustification: {justification}\n")
                    return
                try:
                    result_text, annotation_data, success = execute_action(cmd, screen_width, screen_height, justification, annotations)
                    action_success = success
                    if not success:
                        retry_count += 1
                        if retry_count < MAX_RETRIES:
                            time.sleep(RETRY_DELAY)
                            continue
                except Exception as e:
                    result_text = f"Execution failed: {e}"
                    annotation_data = None
                    action_success = False
                    print(f"ERROR: {result_text}")
                    retry_count += 1
                    if retry_count < MAX_RETRIES:
                        time.sleep(RETRY_DELAY)
                        continue
                img_path = run_dir / f"step{step:03d}_screen.png"
                image_bytes = capture_screen(str(img_path), annotation=annotation_data, annotations=annotations.get_all())
                prev_path = run_dir / f"step{step-1:03d}_screen.png"
                screen_changed = not screen_unchanged(prev_path, img_path)
                if not screen_changed and tool not in ["annotate", "recall"]:
                    result_text += " (No screen change)"
                    action_success = False
                    retry_count += 1
                    if retry_count < MAX_RETRIES:
                        time.sleep(RETRY_DELAY)
                        continue
                consecutive_failures = 0 if action_success else consecutive_failures + 1
                log_file.write(f"Step {step:03d}:\n  Tool: {tool}\n  Justification: {justification}\n  Result: {result_text}\n  Success: {action_success}\n  Retries: {retry_count}\n  Changed: {screen_changed}\n  Time: {datetime.now().isoformat()}\n\n")
                log_file.flush()
                print(f"Tool: {tool}\nJustification: {justification}\nResult: {result_text}\nSuccess: {action_success}")
                history.append((tool, justification, result_text, action_success))
                break
            if not action_success:
                print(f"WARNING: Failed after {MAX_RETRIES} retries")
            if consecutive_failures >= 5:
                print(f"CRITICAL: 5 consecutive failures")
                log_file.write(f"\nStopped: 5 consecutive failures\n")
                break
            annotations.clear_old(1000)
        else:
            print(f"\nWARNING: Max steps ({max_steps}) reached")
            log_file.write(f"\nStopped: Max steps\n")
        log_file.write(f"\nEnd: {datetime.now().isoformat()}\nAnnotations: {len(annotations.get_all())}\n")
    close_overlay()
    print(f"\nCompleted. Logs: {run_dir}")

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\nInterrupted")
        close_overlay()
        sys.exit(0)
    except Exception as e:
        print(f"\n\nFATAL: {e}")
        import traceback
        traceback.print_exc()
        close_overlay()
        sys.exit(1)
