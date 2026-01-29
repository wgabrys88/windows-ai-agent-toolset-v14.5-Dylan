# Future Session Context Prompt

```
WINDOWS AI AGENT SYSTEM - COMPLETE CONTEXT FOR STATELESS SESSION
================================================================

SYSTEM OVERVIEW:
---------------
A production-grade Windows automation agent using Vision-Language Models (VLM) 
for visual reasoning and input injection. The system captures screens, sends 
to VLM, receives JSON action commands, executes Windows input, and maintains 
spatial memory via annotations.

ARCHITECTURE (4 Files):
-----------------------
agent.py   - Main control loop, action execution, annotation manager, retry logic
model.py   - VLM API client (localhost:1234), prompt engineering for 2B models
tools.py   - Windows SendInput wrapper (mouse/keyboard injection, DPI-aware)
vision.py  - Screen capture (GDI BitBlt), live overlay (layered window), PNG encoding

COORDINATE SYSTEM (CRITICAL):
-----------------------------
TWO systems coexist:
1. NORMALIZED (0-1000): Used by model, stored as x_norm/y_norm in annotations
2. PIXEL (screen resolution): Used by Windows APIs, stored as x/y in annotations

CONVERSION: coord_pixel = coord_norm * screen_size / 1000

GUARANTEE: Model NEVER sees pixel coordinates (only normalized 0-1000 in prompts)

CURRENT TOOL SET:
----------------
click(x,y)         - Move cursor + left button press
move(x,y)          - Move cursor only (no click)
type(text)         - Unicode keyboard input
scroll(dx,dy)      - Mouse wheel (positive=up/right, negative=down/left)
annotate(label,x,y,desc) - Save screen region with label for spatial memory
recall(label)      - Retrieve previously annotated region coordinates
done()             - Signal task completion

VISUAL FEEDBACK SYSTEM:
-----------------------
LIVE OVERLAY (layered transparent window):
- Red crosshair (30px, 3px thick) for clicks
- Green arrow (from cursor to target) for moves
- Red border + directional arrows for scrolls
- Blue rectangles for annotations
- Magenta rectangles for recalls
- Yellow word-wrapped text (24pt bold Arial) for justifications

SCREENSHOTS (saved to dump/run_TIMESTAMP/):
- Same annotations embedded in PNG files
- Cursor visible in all captures
- Configurable quality (512x288 / 1024x576 / 1536x864)
- Bilinear downsampling for model input

KNOWN ISSUES:
------------
ISSUE 1: Live overlay text sometimes not visible on screen
- Symptoms: Screenshots show text correctly, but live overlay only shows shapes (no text)
- Root cause: GDI TextOutW on layered windows may not set alpha channel properly
- Current fix: _ensure_alpha_for_region() scans text area and sets alpha=0xFF
- Status: Partially working, text visibility inconsistent

ISSUE 2: Model confusion between click and move tools
- Symptoms: Uses click when goal says "move cursor"
- Root cause: 2B model has limited instruction following
- Current fix: Emphasized in prompt "move (not click)" but still occurs
- Status: Improved but not perfect

ISSUE 3: Multiple faces cause vague targeting
- Symptoms: Model says "center of heads" (plural) and targets space between faces
- Root cause: 2B model struggles with multi-object prioritization
- Current fix: Prompt instructs "pick ONE largest face, ignore others"
- Status: Still produces ambiguous targeting occasionally

ISSUE 4: Annotation coordinate format confusion
- Symptoms: Model outputs pixel coords (1196) instead of normalized (623)
- Root cause: Annotations stored with pixel coords, model tries to use them directly
- Current fix: format_annotations() now converts pixel->normalized before showing model
- Status: Fixed in latest version

SELF-CORRECTION MECHANISM:
-------------------------
- Action validation before execution (coordinate range, parameter types)
- Automatic retry up to 3 times on failure
- Screen change detection (compares file sizes + byte comparison)
- Consecutive failure limit (stops after 5 failures)
- Exponential backoff on API failures

ANNOTATION DATABASE:
-------------------
Stored as JSON with structure:
{
  "label": {
    "x": <pixel_x>,
    "y": <pixel_y>,
    "x_norm": <normalized_x>,
    "y_norm": <normalized_y>,
    "width": <region_width>,
    "height": <region_height>,
    "description": <string>,
    "timestamp": <iso_timestamp>,
    "confidence": <float 0-1>
  }
}

Pruning: Keeps last 1000 annotations (FIFO)
Persistence: Saved after every annotation operation
Recall: O(1) lookup by label

MODEL OPTIMIZATION (2B Parameters):
----------------------------------
- Short system prompt (<300 tokens)
- Compact tool syntax (arrow notation)
- Last 3 actions only (context preservation)
- Top 5 annotations only (relevance focus)
- max_tokens=150 (force concise responses)
- temperature=0.0 (deterministic)
- Single JSON object per response (no multi-action)

PROMPT ENGINEERING STRATEGY:
----------------------------
- Show format through examples (not explanations)
- One-sentence tool descriptions
- Visual focus over text reasoning
- Explicit coordinate system explanation
- Emphasis on move vs click distinction
- Face tracking strategy provided

CURRENT LIMITATIONS:
-------------------
1. 2B model limited spatial reasoning (cannot count objects accurately)
2. No object detection preprocessing (relies on VLM vision only)
3. Annotation labels must be unique (no duplicate checking)
4. No temporal reasoning (cannot predict movement)
5. No scene understanding (treats each frame independently)
6. Live overlay text rendering unreliable on some Windows configurations
7. No GPU acceleration for screen capture (CPU-bound)
8. Cannot handle popup dialogs or modal windows automatically

CODE QUALITY STANDARDS:
-----------------------
- Python 3.11+ (type hints, match/case, Final constants)
- No comments in code (docstrings only)
- No emojis or non-ASCII in output
- Military-grade error handling
- Comprehensive docstrings as documentation (no separate README)
- Zero external dependencies except VLM API
- All Windows APIs via ctypes (no pywin32)

FILE STRUCTURE:
--------------
agent.py    - 350 lines (main loop, annotation manager, action execution)
model.py    - 120 lines (API client, prompt building, retry logic)
tools.py    - 100 lines (SendInput wrappers, DPI awareness)
vision.py   - 400 lines (screen capture, overlay rendering, PNG encoding)

Total: ~970 lines of core logic

TESTING APPROACH:
----------------
test_overlay() function in vision.py validates live rendering:
- Draws RED, GREEN, BLUE squares at top-left
- User confirms visibility
- If not visible: Critical overlay system failure
- If visible: Overlay works, text rendering may need fixes

WHAT NEEDS IMPROVEMENT:
-----------------------
[List your specific issues, goals, or features you want to add]

Example improvements to request:
1. Fix live overlay text rendering (currently inconsistent)
2. Add object detection preprocessing (YOLO/MediaPipe before VLM)
3. Implement temporal smoothing (track face across multiple frames)
4. Add confidence thresholds for actions (skip if model unsure)
5. Implement annotation clustering (merge nearby duplicate annotations)
6. Add performance profiling (measure time per action)
7. Implement action macro recording (save common sequences)
8. Add voice feedback system (TTS for justifications)
9. Implement multi-monitor support
10. Add screenshot diff visualization (highlight changes)

CURRENT FILES ATTACHED:
-----------------------
[Paste the 4 complete Python files here: agent.py, model.py, tools.py, vision.py]

YOUR TASK:
----------
[Describe what you want to achieve: bug fixes, new features, optimizations, etc.]

CONSTRAINTS:
-----------
- Maintain Python 3.11+ compatibility
- No external dependencies except VLM API
- Keep military-grade code quality (no comments, no emojis)
- Preserve coordinate system architecture (dual normalized/pixel)
- Keep all documentation in file docstrings
- Maintain <1000 total lines of code
```

---

## Usage Instructions

When starting a new stateless chat:

1. Copy the prompt above
2. Fill in "WHAT NEEDS IMPROVEMENT" section with your specific goals
3. Fill in "YOUR TASK" section with detailed requirements
4. Paste all 4 current Python files after "CURRENT FILES ATTACHED"
5. Send the complete prompt

This gives the AI complete context to:
- Understand the system architecture
- Know coordinate system rules
- Identify existing issues
- Maintain code quality standards
- Make targeted improvements without breaking existing functionality

The prompt is designed to be self-contained and comprehensive enough for any AI to immediately understand and work with the codebase effectively.