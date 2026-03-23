# Session 5 — Patching the Rough Edges
### A Step-by-Step Solutions Guide

This document walks through every rough edge from `transcode.py`, showing **multiple ways** to fix each one. Each approach is built incrementally — starting from the simplest idea and layering towards the more robust solution. The goal is that any point in the progression is a valid "stopping place" depending on what your group has time for.

`batch.sh` and `index.html` rough edges are included at the end as **optional bonus material** for independent exploration after the session.

---

## How to Read This Guide

Each rough edge follows this structure:

```
Problem statement
  └── Approach A: naive / simplest fix
        └── Step 1 → Step 2 → Step 3 (the progression)
  └── Approach B: a different angle
        └── Step 1 → Step 2 → Step 3
  └── Which would you choose, and why?
```

Code blocks marked `[BEFORE]` show the broken original. Blocks marked `[AFTER ✓]` show a completed fix. Blocks in between are intermediate steps.

---
---

# ROUGH EDGE 1 — `probe_video()` returns nothing

## The Problem

```python
# [BEFORE] — transcode.py, line 45
def probe_video(input_path):
    # ... runs ffprobe, parses JSON ...
    print(f"  Container : {fmt.get('format_long_name', 'Unknown')}")
    print(f"  Duration  : {float(fmt.get('duration', 0)):.2f}s")
    # ⚠ No return statement. The caller gets None.
```

The function knows things (duration, resolution, codec) that the rest of the program might want to use — for example, to auto-pick a codec, or to verify the file is valid before starting a long transcode. But it throws that data away after printing it.

---

## Approach A — Just add a `return` statement

**The insight:** We already have `data` parsed from JSON. The fix is to assemble a dict and return it.

### Step 1 — Return the raw JSON dict

The absolute minimum change: return `data` directly and let the caller dig into it.

```python
def probe_video(input_path):
    # ... (ffprobe call unchanged) ...
    data = json.loads(result.stdout)

    fmt = data.get("format", {})
    print(f"  Container : {fmt.get('format_long_name', 'Unknown')}")
    # ... other prints unchanged ...

    return data          # ← just add this one line
```

**Why this is a start but not enough:**
The caller now has to know that `data["streams"][0]["codec_name"]` is where the video codec lives. That's an implementation detail they shouldn't need to care about. The API is fragile.

---

### Step 2 — Return a clean, flat dict

Extract only the fields we care about and return them under human-readable keys. The function now has a stable "contract".

```python
def probe_video(input_path):
    # ... (ffprobe call unchanged) ...
    data = json.loads(result.stdout)

    fmt = data.get("format", {})

    # Find the first video and audio stream
    video_stream = next(
        (s for s in data.get("streams", []) if s.get("codec_type") == "video"),
        {}
    )
    audio_stream = next(
        (s for s in data.get("streams", []) if s.get("codec_type") == "audio"),
        {}
    )

    # Build and return a clean summary dict
    info = {
        "container":    fmt.get("format_long_name", "Unknown"),
        "duration_s":   float(fmt.get("duration", 0)),
        "size_kb":      int(fmt.get("size", 0)) // 1024,
        "video_codec":  video_stream.get("codec_name"),
        "width":        video_stream.get("width"),
        "height":       video_stream.get("height"),
        "fps":          video_stream.get("r_frame_rate"),
        "audio_codec":  audio_stream.get("codec_name"),
        "sample_rate":  audio_stream.get("sample_rate"),
        "channels":     audio_stream.get("channels"),
    }

    # Printing is now separate from data collection
    print(f"\n── Probing: {input_path} ──")
    print(f"  Container : {info['container']}")
    print(f"  Duration  : {info['duration_s']:.2f}s")
    print(f"  Video     : {info['video_codec']} @ {info['width']}x{info['height']}")
    print(f"  Audio     : {info['audio_codec']} @ {info['sample_rate']}Hz")

    return info
```

**Now the caller can do something useful:**

```python
info = probe_video("input/sample.mp4")
print(f"This is a {info['duration_s']:.0f}s clip at {info['width']}x{info['height']}")
```

---

### Step 3 — Separate concerns: `probe()` vs `print_probe()`

The Step 2 function still prints AND returns. That's two jobs for one function. What if you want the data silently (e.g. during an automated batch run)?

```python
def probe_video(input_path) -> dict:
    """Runs ffprobe and returns structured metadata. Does NOT print."""
    result = subprocess.run(
        ["ffprobe", "-v", "quiet", "-print_format", "json",
         "-show_streams", "-show_format", input_path],
        capture_output=True, text=True
    )
    if result.returncode != 0:
        return {}   # Return empty dict instead of printing & crashing

    data = json.loads(result.stdout)
    fmt  = data.get("format", {})

    video_stream = next(
        (s for s in data.get("streams", []) if s.get("codec_type") == "video"), {}
    )
    audio_stream = next(
        (s for s in data.get("streams", []) if s.get("codec_type") == "audio"), {}
    )

    return {
        "container":   fmt.get("format_long_name", "Unknown"),
        "duration_s":  float(fmt.get("duration", 0)),
        "size_kb":     int(fmt.get("size", 0)) // 1024,
        "video_codec": video_stream.get("codec_name"),
        "width":       video_stream.get("width"),
        "height":      video_stream.get("height"),
        "fps":         video_stream.get("r_frame_rate"),
        "audio_codec": audio_stream.get("codec_name"),
        "sample_rate": audio_stream.get("sample_rate"),
        "channels":    audio_stream.get("channels"),
    }


def print_probe(input_path):
    """Human-readable probe output. Calls probe_video() internally."""
    info = probe_video(input_path)
    if not info:
        print("[ERROR] Could not read file metadata.")
        return

    print(f"\n── Probing: {input_path} ──")
    for key, val in info.items():
        print(f"  {key:<14}: {val}")
```

Now `transcode()` can call `probe_video()` internally to auto-detect things, while the CLI still calls `print_probe()` for human output.

---

## Approach B — Use a dataclass instead of a plain dict

**The insight:** A dict is flexible but unsafe — you can typo a key silently. A `dataclass` gives you dot-access, type hints, and IDE autocomplete.

### Step 1 — Define the dataclass

```python
from dataclasses import dataclass, field
from typing import Optional

@dataclass
class VideoInfo:
    container:   str          = "Unknown"
    duration_s:  float        = 0.0
    size_kb:     int          = 0
    video_codec: Optional[str] = None
    width:       Optional[int] = None
    height:      Optional[int] = None
    fps:         Optional[str] = None
    audio_codec: Optional[str] = None
    sample_rate: Optional[str] = None
    channels:    Optional[int] = None
```

### Step 2 — Return the dataclass from `probe_video()`

```python
def probe_video(input_path) -> VideoInfo:
    result = subprocess.run(
        ["ffprobe", "-v", "quiet", "-print_format", "json",
         "-show_streams", "-show_format", input_path],
        capture_output=True, text=True
    )
    if result.returncode != 0:
        return VideoInfo()   # Safe empty default

    data = json.loads(result.stdout)
    fmt  = data.get("format", {})
    vs   = next((s for s in data["streams"] if s.get("codec_type") == "video"), {})
    as_  = next((s for s in data["streams"] if s.get("codec_type") == "audio"), {})

    return VideoInfo(
        container   = fmt.get("format_long_name", "Unknown"),
        duration_s  = float(fmt.get("duration", 0)),
        size_kb     = int(fmt.get("size", 0)) // 1024,
        video_codec = vs.get("codec_name"),
        width       = vs.get("width"),
        height      = vs.get("height"),
        fps         = vs.get("r_frame_rate"),
        audio_codec = as_.get("codec_name"),
        sample_rate = as_.get("sample_rate"),
        channels    = as_.get("channels"),
    )
```

### Step 3 — Use the dataclass downstream

```python
# [AFTER ✓] Caller code — clean and safe
info = probe_video("input/sample.mp4")
print(f"Resolution : {info.width}x{info.height}")  # dot access, no string typos
print(f"Duration   : {info.duration_s:.1f}s")

# Can even use it to auto-scale: don't upscale if video is already small
if info.height and info.height > 720:
    scale = "1280:720"
```

---

## Which Would You Choose?

| | Approach A (dict) | Approach B (dataclass) |
|---|---|---|
| Lines of code | Fewer | More (needs import + class) |
| Typo safety | ❌ Silent `KeyError` risk | ✓ IDE catches bad field names |
| Readability | `info["width"]` | `info.width` |
| Extensibility | Easy to add keys | Need to update class |
| Best for | Quick scripts | Larger codebases |

---
---

# ROUGH EDGE 2 — No progress bar (FFmpeg output floods or is hidden)

## The Problem

```python
# [BEFORE] — transcode.py, line 140
result = subprocess.run(cmd)
# ⚠ With no stderr redirect, FFmpeg's raw stats flood the terminal.
# If we add stderr=DEVNULL, the user sees nothing at all — no way to know progress.
```

FFmpeg writes progress lines to `stderr` that look like:
```
frame=  480 fps= 95 q=23.0 size=    8192kB time=00:00:16 bitrate=4024.0kbits/s speed=3.17x
```

We want to parse those lines in real-time and show something friendlier.

---

## Approach A — Parse lines as they arrive (streaming subprocess)

**The insight:** Instead of waiting for `subprocess.run()` to finish, open the process with `Popen` and read its output line by line as it's produced.

### Step 1 — Switch from `run()` to `Popen`

```python
# [BEFORE] — blocks until done, gives us no line-by-line access
result = subprocess.run(cmd)

# [STEP 1] — open the process, read stderr line by line
import subprocess

process = subprocess.Popen(
    cmd,
    stderr=subprocess.PIPE,   # capture stderr (where ffmpeg writes progress)
    universal_newlines=True   # decode bytes → str for us
)

for line in process.stderr:
    print(line, end="")       # still floods, but now WE control it

process.wait()
```

We haven't cleaned anything up yet — the output still floods the terminal — but we've established the pattern we'll build on.

---

### Step 2 — Extract the `time=` value from each line

FFmpeg's progress lines always contain `time=HH:MM:SS.ms`. We can parse that and compute a percentage if we know the total duration.

```python
import re

def parse_ffmpeg_time(line):
    """Extract elapsed seconds from an ffmpeg progress line, or None."""
    match = re.search(r"time=(\d+):(\d+):([\d.]+)", line)
    if not match:
        return None
    h, m, s = int(match.group(1)), int(match.group(2)), float(match.group(3))
    return h * 3600 + m * 60 + s
```

```python
# Usage in the loop:
for line in process.stderr:
    elapsed = parse_ffmpeg_time(line)
    if elapsed is not None:
        print(f"\r  {elapsed:.1f}s elapsed", end="", flush=True)
```

`\r` (carriage return) moves the cursor back to the start of the line without a newline, creating a simple "live updating" effect.

---

### Step 3 — Add a percentage bar using total duration

```python
def run_with_progress(cmd, total_seconds):
    """Run an ffmpeg command and show a live progress bar."""
    BAR_WIDTH = 30

    process = subprocess.Popen(
        cmd,
        stderr=subprocess.PIPE,
        universal_newlines=True
    )

    for line in process.stderr:
        elapsed = parse_ffmpeg_time(line)
        if elapsed is None or total_seconds == 0:
            continue

        pct     = min(elapsed / total_seconds, 1.0)
        filled  = int(BAR_WIDTH * pct)
        bar     = "█" * filled + "░" * (BAR_WIDTH - filled)
        elapsed_fmt = f"{int(elapsed//60):02d}:{int(elapsed%60):02d}"
        total_fmt   = f"{int(total_seconds//60):02d}:{int(total_seconds%60):02d}"

        print(f"\r  [{bar}] {pct*100:5.1f}%  {elapsed_fmt} / {total_fmt} ", end="", flush=True)

    process.wait()
    print()  # newline after bar finishes
    return process.returncode
```

**To get `total_seconds`, use the probe function we fixed in Rough Edge 1:**

```python
# [AFTER ✓] Putting it together in transcode()
info = probe_video(input_path)
total = info.duration_s if info else 0

result_code = run_with_progress(cmd, total)
```

---

## Approach B — Use FFmpeg's `-progress` flag to a named pipe

**The insight:** Instead of parsing the human-readable log, tell FFmpeg to write structured key-value progress data to a separate file (or pipe). This is cleaner and more reliable.

### Step 1 — Understand `-progress`

FFmpeg supports a `-progress <url>` flag that writes lines like:
```
frame=120
fps=95.3
total_size=2097152
out_time=00:00:04.000000
progress=continue        ← or "end" when done
```

We can point it at a named pipe (`mkfifo`) that we read from in our script.

### Step 2 — Create a named pipe and read from it

```python
import os, tempfile, threading

def run_with_pipe_progress(cmd, total_seconds):
    """Use ffmpeg's -progress flag + a named pipe for clean progress data."""

    # Create a temporary named pipe (Unix only)
    pipe_path = tempfile.mktemp(suffix=".pipe")
    os.mkfifo(pipe_path)

    # Insert -progress into the command (before the output path)
    cmd_with_progress = cmd[:-1] + ["-progress", pipe_path, cmd[-1]]

    result_code = [0]

    def run_ffmpeg():
        p = subprocess.run(cmd_with_progress, stderr=subprocess.DEVNULL)
        result_code[0] = p.returncode

    # Run ffmpeg in a background thread (it will block on the pipe)
    thread = threading.Thread(target=run_ffmpeg)
    thread.start()

    BAR_WIDTH = 30
    with open(pipe_path, "r") as pipe:
        current = {}
        for line in pipe:
            line = line.strip()
            if "=" in line:
                key, val = line.split("=", 1)
                current[key] = val

            if current.get("progress") in ("continue", "end"):
                # Parse out_time into seconds
                t = current.get("out_time", "0:0:0")
                parts = t.split(":")
                try:
                    elapsed = int(parts[0])*3600 + int(parts[1])*60 + float(parts[2])
                except (ValueError, IndexError):
                    elapsed = 0

                pct    = min(elapsed / total_seconds, 1.0) if total_seconds else 0
                filled = int(BAR_WIDTH * pct)
                bar    = "█" * filled + "░" * (BAR_WIDTH - filled)
                print(f"\r  [{bar}] {pct*100:5.1f}%", end="", flush=True)

                if current.get("progress") == "end":
                    break
                current = {}

    thread.join()
    os.unlink(pipe_path)   # clean up the pipe
    print()
    return result_code[0]
```

### Step 3 — Why this is better (and when it isn't)

```
Approach A (regex parsing)          Approach B (named pipe)
─────────────────────────────────   ─────────────────────────────────────
✓ Works on any platform             ✓ No regex — structured data
✓ Simple, no extra setup            ✓ More fields available (bitrate, fps)
✗ Fragile if FFmpeg changes format  ✗ Named pipes are Unix-only
✗ Skips non-matching lines silently ✗ Requires threading
```

For a session / learning context, **Approach A** is easier to understand and demonstrate. **Approach B** is closer to what production tools (like Handbrake, ffmpeg-python) actually do.

---

## Approach C — Simplest possible: a spinner (no parsing at all)

Sometimes a progress *bar* isn't worth the complexity. A spinner just shows "something is happening":

```python
import threading, itertools, time, sys

def run_with_spinner(cmd):
    """Show a spinner while ffmpeg runs in the background."""
    done = threading.Event()

    def spin():
        for ch in itertools.cycle("⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"):
            if done.is_set():
                break
            print(f"\r  {ch} Transcoding...", end="", flush=True)
            time.sleep(0.1)
        print("\r  ✓ Done.             ")

    t = threading.Thread(target=spin)
    t.start()

    result = subprocess.run(cmd, stderr=subprocess.DEVNULL)

    done.set()
    t.join()
    return result.returncode
```

This is the fastest implementation. It doesn't tell you *how far* you are, but it's 10 lines and it works on all platforms.

---

## Progression Summary

```
[C — Spinner]  →  [A Step 2 — Time counter]  →  [A Step 3 — % bar]  →  [B — Named pipe]
  10 lines           ~20 lines                       ~30 lines               ~50 lines
  No info           Shows elapsed                   Shows % + ETA           Structured data
  All platforms     All platforms                   Needs probe()           Unix only
```

---
---

# ROUGH EDGE 3 — Hardcoded `--preset` and `--crf` (no CLI arguments)

## The Problem

```python
# [BEFORE] — transcode.py, line 114
cmd = [
    "ffmpeg", "-i", input_path,
    "-c:v", vcodec,
    "-preset", "fast",   # ← always "fast", user can't change it
    "-crf", "23",        # ← always 23, user can't change it
    ...
]
```

The user can't control encoding quality or speed without editing the source code.

---

## Approach A — Extend the existing manual `sys.argv` parsing

The script already reads `sys.argv` manually. The simplest fix is to add more positional arguments.

### Step 1 — Add positional args

```python
# [BEFORE] CLI call
python3 transcode.py convert input/a.mp4 output/b.mp4 1280:720

# [AFTER] with two more optional positionals
python3 transcode.py convert input/a.mp4 output/b.mp4 1280:720 fast 23
```

```python
# In the main block:
elif cmd == "convert" and len(sys.argv) >= 4:
    scale  = sys.argv[4] if len(sys.argv) > 4 else None
    preset = sys.argv[5] if len(sys.argv) > 5 else "fast"
    crf    = sys.argv[6] if len(sys.argv) > 6 else "23"
    transcode(sys.argv[2], sys.argv[3], scale, preset, crf)
```

```python
# Update the function signature:
def transcode(input_path, output_path, scale=None, preset="fast", crf="23"):
    cmd = [
        "ffmpeg", "-i", input_path,
        "-c:v", vcodec,
        "-preset", preset,   # ← now variable
        "-crf", str(crf),
        ...
    ]
```

**Problem:** Positional args get confusing fast. To set `crf` you have to also write out `scale` and `preset`, even if you don't want them. Order matters and there's nothing self-documenting.

---

### Step 2 — Switch to `argparse`

Python's standard library has `argparse`, which gives us `--flag value` style arguments for free.

```python
import argparse

def build_parser():
    parser = argparse.ArgumentParser(
        prog="transcode.py",
        description="Simple FFmpeg video converter"
    )

    sub = parser.add_subparsers(dest="command", required=True)

    # ── probe ──────────────────────────────────────────────────
    p_probe = sub.add_parser("probe", help="Show video metadata")
    p_probe.add_argument("input", help="Input video file")

    # ── convert ────────────────────────────────────────────────
    p_conv = sub.add_parser("convert", help="Transcode a video")
    p_conv.add_argument("input",  help="Input file")
    p_conv.add_argument("output", help="Output file")
    p_conv.add_argument("--scale",  default=None,   help="Resolution e.g. 1280:720")
    p_conv.add_argument("--preset", default="fast",
                        choices=["ultrafast","fast","medium","slow"],
                        help="Encoding speed preset (default: fast)")
    p_conv.add_argument("--crf", type=int, default=23,
                        help="Quality 0-51 (lower=better, default: 23)")
    p_conv.add_argument("--dry-run", action="store_true",
                        help="Print the ffmpeg command without running it")

    # ── audio ──────────────────────────────────────────────────
    p_audio = sub.add_parser("audio", help="Extract audio track")
    p_audio.add_argument("input",  help="Input video file")
    p_audio.add_argument("output", help="Output audio file (.mp3)")

    # ── gif ────────────────────────────────────────────────────
    p_gif = sub.add_parser("gif", help="Convert clip to GIF")
    p_gif.add_argument("input",  help="Input video file")
    p_gif.add_argument("output", help="Output GIF file")
    p_gif.add_argument("--start",    default="00:00:00", help="Start timecode")
    p_gif.add_argument("--duration", type=int, default=3, help="Clip length (s)")
    p_gif.add_argument("--width",    type=int, default=480, help="GIF width (px)")

    return parser
```

### Step 3 — Replace the `if __name__` block

```python
# [AFTER ✓]
if __name__ == "__main__":
    check_ffmpeg()
    args = build_parser().parse_args()

    if args.command == "probe":
        print_probe(args.input)

    elif args.command == "convert":
        if args.dry_run:
            # Just print what we'd run — never executes ffmpeg
            vcodec, acodec = FORMAT_CODEC_MAP[args.output.rsplit(".",1)[-1]]
            cmd = ["ffmpeg", "-i", args.input,
                   "-c:v", vcodec, "-preset", args.preset, "-crf", str(args.crf),
                   "-c:a", acodec, args.output]
            print("Would run:\n  " + " ".join(cmd))
        else:
            transcode(args.input, args.output, args.scale, args.preset, args.crf)

    elif args.command == "audio":
        extract_audio(args.input, args.output)

    elif args.command == "gif":
        make_gif(args.input, args.output, args.start, args.duration, args.width)
```

**Usage now looks like:**
```bash
# Set quality to 18 (high) with slow preset
python3 transcode.py convert input/a.mp4 output/b.mp4 --crf 18 --preset slow

# 720p, default quality
python3 transcode.py convert input/a.mp4 output/b.mp4 --scale 1280:720

# Preview the command without running it
python3 transcode.py convert input/a.mp4 output/b.mp4 --dry-run

# Built-in help — argparse generates this for free
python3 transcode.py convert --help
```

---

## Approach B — Use environment variables as defaults

A different philosophy: let the user set their preferred defaults once in their shell, and only override with flags when needed.

```python
import os

# Read from environment, fall back to hardcoded defaults
DEFAULT_PRESET = os.environ.get("TRANSCODE_PRESET", "fast")
DEFAULT_CRF    = int(os.environ.get("TRANSCODE_CRF", "23"))
```

```bash
# User sets their preferences once in ~/.bashrc or ~/.zshrc:
export TRANSCODE_PRESET=medium
export TRANSCODE_CRF=20

# Now every run uses those defaults without any flags
python3 transcode.py convert input/a.mp4 output/b.mp4
```

This is great for personal tooling but confusing when sharing scripts — the "same command" produces different results on different machines.

---

## Comparison

| | Positional args | `argparse` | Env vars |
|---|---|---|---|
| Learning curve | None | Low | None |
| Self-documenting | ❌ | ✓ (`--help` works) | ❌ |
| Order dependent | ✓ (fragile) | ✗ (flags are named) | N/A |
| Persistent defaults | ❌ | ❌ | ✓ |
| Best for | Tiny scripts | Any real CLI tool | Power-user config |

---
---

# ROUGH EDGE 4 — No cleanup on failure (partial files left behind)

## The Problem

```python
# [BEFORE] — transcode.py, line 142
result = subprocess.run(cmd)

if result.returncode == 0:
    print(f"\n[DONE] Output saved: {output_path}")
else:
    print("\n[ERROR] Transcoding failed.")
    sys.exit(1)
    # ⚠ The partial output file still exists on disk.
    # If you re-run, FFmpeg sees it and may behave strangely.
    # Disk space is quietly consumed.
```

---

## Approach A — Delete on failure (manual)

### Step 1 — Check and delete after the fact

```python
result = subprocess.run(cmd)

if result.returncode != 0:
    print("\n[ERROR] Transcoding failed.")
    if os.path.exists(output_path):
        os.remove(output_path)
        print(f"[CLEAN] Removed partial file: {output_path}")
    sys.exit(1)
```

Simple and obvious, but the deletion only runs if the code reaches that `if` block. A crash (e.g. `KeyboardInterrupt` from Ctrl+C) skips it entirely.

---

### Step 2 — Use `try/finally` to guarantee cleanup

`finally` runs no matter what — whether the process succeeded, failed, or was interrupted.

```python
def transcode(input_path, output_path, scale=None, preset="fast", crf="23"):
    # ... build cmd ...

    try:
        result = subprocess.run(cmd)
        if result.returncode != 0:
            raise RuntimeError("FFmpeg returned non-zero exit code")

        size = os.path.getsize(output_path) // 1024
        print(f"\n[DONE] {output_path} ({size} KB)")

    except (Exception, KeyboardInterrupt):
        # Runs even on Ctrl+C
        if os.path.exists(output_path):
            os.remove(output_path)
            print(f"\n[CLEAN] Removed partial output: {output_path}")
        raise   # re-raise so the caller still sees the error
```

---

### Step 3 — Use a `tempfile` and only move it on success

The cleanest approach: write to a temp file, and only rename it to the real destination if everything worked. The OS guarantees the rename is atomic.

```python
import tempfile, shutil

def transcode(input_path, output_path, scale=None, preset="fast", crf="23"):
    ext = output_path.rsplit(".", 1)[-1].lower()
    # Write to a temp file in the same directory as the final output
    output_dir  = os.path.dirname(output_path) or "."
    tmp_fd, tmp_path = tempfile.mkstemp(suffix=f".{ext}", dir=output_dir)
    os.close(tmp_fd)

    # Build cmd pointing at tmp_path
    cmd[-1] = tmp_path  # replace the output path in the command

    try:
        result = subprocess.run(cmd)
        if result.returncode != 0:
            raise RuntimeError("FFmpeg failed")

        # Atomic rename: only happens if we reach this line
        shutil.move(tmp_path, output_path)
        size = os.path.getsize(output_path) // 1024
        print(f"\n[DONE] {output_path} ({size} KB)")

    except (Exception, KeyboardInterrupt):
        if os.path.exists(tmp_path):
            os.remove(tmp_path)
            print(f"\n[CLEAN] Removed temp file: {tmp_path}")
        raise
```

**Why atomic rename matters:**
If another process (or another run of this script) checks whether `output_path` exists, it will either see the complete file or nothing — never a partial file. This is the same technique used by package managers, browsers, and build tools.

---

## Approach B — Python `contextlib` and a context manager

A reusable pattern: write a context manager called `safe_output` that handles cleanup for any file-producing operation.

```python
from contextlib import contextmanager

@contextmanager
def safe_output(path):
    """
    Context manager that deletes `path` if the body raises any exception.
    Use it to wrap any operation that writes to a file.
    """
    try:
        yield path
    except (Exception, KeyboardInterrupt):
        if os.path.exists(path):
            os.remove(path)
            print(f"[CLEAN] Removed: {path}")
        raise
```

```python
# [AFTER ✓] Usage is clean at the call site:
def transcode(input_path, output_path, ...):
    # ... build cmd ...
    with safe_output(output_path):
        result = subprocess.run(cmd)
        if result.returncode != 0:
            raise RuntimeError("FFmpeg failed")

def make_gif(input_path, output_path, ...):
    palette = "/tmp/_session_palette.png"
    with safe_output(palette):           # also cleans the palette
        with safe_output(output_path):
            subprocess.run(pass1, check=True)
            subprocess.run(pass2, check=True)
```

This is reusable across all four commands. Adding cleanup to `make_gif` (which also had the palette leak) is now just wrapping it in `safe_output`.

---

## Progression Summary

```
[Step 1: delete after if]  →  [Step 2: try/finally]  →  [Step 3: tempfile + rename]
    Misses Ctrl+C              Catches everything           Atomic, production-grade
```

---
---

# ⚙ BONUS — `batch.sh` and `index.html`: Out-of-scope rough edges

> **Out of scope for the session.** This section covers the rough edges in `batch.sh` and `index.html` for anyone who wants to explore them independently after the main session.

---

## batch.sh

These three rough edges are all in Bash.

---

## 5a — Silent skip (no warning when output already exists)

### Step 1 — Just add a `warn` call

```bash
# [BEFORE]
if [[ -f "$OUTPUT_FILE" ]]; then
    SKIPPED=$((SKIPPED + 1))
    continue
fi

# [AFTER — Step 1: one line]
if [[ -f "$OUTPUT_FILE" ]]; then
    warn "Already exists, skipping: $(basename "$OUTPUT_FILE")"
    SKIPPED=$((SKIPPED + 1))
    continue
fi
```

---

### Step 2 — Add a `--force` flag to let the user override

```bash
# Add near the top of the script:
FORCE=0
for arg in "$@"; do
    [[ "$arg" == "--force" ]] && FORCE=1
done

# Then in the loop:
if [[ -f "$OUTPUT_FILE" ]]; then
    if [[ "$FORCE" -eq 1 ]]; then
        warn "Overwriting existing file: $(basename "$OUTPUT_FILE")"
    else
        warn "Skipping (use --force to overwrite): $(basename "$OUTPUT_FILE")"
        SKIPPED=$((SKIPPED + 1))
        continue
    fi
fi
```

```bash
# Usage:
./batch.sh mp4          # skips existing files with warning
./batch.sh mp4 --force  # overwrites everything
```

---

## 5b — Summary doesn't show total size saved

### Step 1 — Accumulate sizes during the loop

```bash
# Add at the top:
INPUT_BYTES=0
OUTPUT_BYTES=0

# In the loop, after a successful transcode:
INPUT_SIZE=$(stat -c%s "$INPUT_FILE" 2>/dev/null || echo 0)
OUTPUT_SIZE=$(stat -c%s "$OUTPUT_FILE" 2>/dev/null || echo 0)
INPUT_BYTES=$((INPUT_BYTES + INPUT_SIZE))
OUTPUT_BYTES=$((OUTPUT_BYTES + OUTPUT_SIZE))
```

### Step 2 — Format and print in the summary

```bash
# Helper function to format bytes as KB/MB
format_bytes() {
    local bytes=$1
    if   (( bytes >= 1048576 )); then echo "$(( bytes / 1048576 )) MB"
    elif (( bytes >= 1024    )); then echo "$(( bytes / 1024 )) KB"
    else echo "${bytes} B"
    fi
}

# [AFTER ✓] In the summary block:
echo "────────────────────────────────"
log "Batch complete."
echo "  Converted   : $DONE"
echo "  Skipped     : $SKIPPED"
echo "  Failed      : $FAILED"
echo "  Input total : $(format_bytes $INPUT_BYTES)"
echo "  Output total: $(format_bytes $OUTPUT_BYTES)"
if (( INPUT_BYTES > 0 && OUTPUT_BYTES < INPUT_BYTES )); then
    SAVED=$(( INPUT_BYTES - OUTPUT_BYTES ))
    echo "  Saved       : $(format_bytes $SAVED)  🎉"
fi
echo "────────────────────────────────"
```

---

## 5c — No parallel processing

**The insight:** Bash lets you background a process with `&` and wait for all of them with `wait`. The challenge is that we can't easily accumulate counters across subshells. Two approaches:

### Approach A — Simple backgrounding with `wait`

```bash
# [STEP 1] — Fire everything in parallel, wait at the end
for INPUT_FILE in "${VIDEO_FILES[@]}"; do
    # ... build OUTPUT_FILE ...
    ffmpeg -y -i "$INPUT_FILE" ... "$OUTPUT_FILE" 2>/dev/null &
done

wait   # block until all background jobs finish
log "All done."
```

**Problem:** No error handling, counters don't work, output from all jobs interleaves.

---

### Step 2 — Limit parallelism with a job pool

Running 20 files at once would crush CPU/RAM. Use `MAX_JOBS` to cap it:

```bash
MAX_JOBS="${3:-4}"   # 3rd argument, default 4
RUNNING=0

for INPUT_FILE in "${VIDEO_FILES[@]}"; do
    # ... build OUTPUT_FILE ...

    ffmpeg -y -i "$INPUT_FILE" ... "$OUTPUT_FILE" 2>/dev/null &
    RUNNING=$(( RUNNING + 1 ))

    # If we've hit the cap, wait for one job to finish before starting another
    if (( RUNNING >= MAX_JOBS )); then
        wait -n 2>/dev/null || wait   # wait -n = wait for any one job (bash 4.3+)
        RUNNING=$(( RUNNING - 1 ))
    fi
done

wait   # wait for whatever's still running
```

```bash
# Usage:
./batch.sh mp4 720 2    # 2 files at a time
./batch.sh webm "" 8    # 8 files at a time, no resize
```

---

### Approach B — Use `xargs` with `-P` (parallel processes)

A classic Unix tool for this exact job:

```bash
# Build a list of input files
find "$INPUT_DIR" -maxdepth 1 -type f -name "*.mp4" |
xargs -P 4 -I{} bash -c '
    INPUT="{}"
    BASE=$(basename "$INPUT" .mp4)
    OUTPUT="./output/${BASE}.mkv"
    ffmpeg -y -i "$INPUT" -c:v libx264 -preset fast -crf 23 "$OUTPUT" 2>/dev/null
    echo "Done: $OUTPUT"
'
```

`-P 4` means "run up to 4 processes at once". This is two lines of logic but it outsources the parallelism bookkeeping entirely to `xargs`.

---

## Progression Summary (Bash)

```
Silent skip         →   warn() call   →   warn() + --force flag
Size summary        →   stat sizes    →   format_bytes() + savings line
No parallelism      →   bare & + wait →   job pool + MAX_JOBS   →   xargs -P
```

---

## index.html

The HTML file has three rough edges, all of which require bridging the gap between the browser sandbox and the real filesystem.

---

### RE-HTML-1 — Can't read codec/resolution from the File API

The browser's `File` object only gives us filename, size, MIME type, and last-modified date. To get codec, resolution, and duration without a server, we can load the file into a hidden `<video>` element and read what the browser's media decoder exposes.

```javascript
// [BEFORE] — index.html, handleFile()
// ⚠ Only shows filename, size, MIME type — no codec or resolution

// [AFTER ✓] — load file into a hidden <video> to extract media metadata
function handleFile(file) {
    const url = URL.createObjectURL(file);
    const video = document.createElement("video");
    video.preload = "metadata";
    video.src = url;

    video.addEventListener("loadedmetadata", () => {
        console.log("Duration :", video.duration);
        console.log("Width    :", video.videoWidth);
        console.log("Height   :", video.videoHeight);
        // Note: codec is not exposed by the HTML5 video API — still needs ffprobe for that
        URL.revokeObjectURL(url); // free memory
    });
}
```

**What you get vs what you don't:**

| Info | `File` API | `<video>` trick | `ffprobe` |
|------|-----------|-----------------|-----------|
| Filename, size | ✓ | ✓ | ✓ |
| Duration | ✗ | ✓ | ✓ |
| Resolution | ✗ | ✓ | ✓ |
| Codec name | ✗ | ✗ | ✓ |
| Audio channels | ✗ | ✗ | ✓ |

---

### RE-HTML-2 — "Run" button only simulates output

The current `Run` button replays a hardcoded list of fake log lines. To make it real, the browser needs a server-side process it can talk to. The simplest approach is a small Flask server that receives a JSON job and shells out to `ffmpeg`.

**Step 1 — Add a Flask endpoint (new file: `server.py`)**

```python
# server.py — run with: python3 server.py
from flask import Flask, request, jsonify
import subprocess, os

app = Flask(__name__, static_folder=".", static_url_path="")

@app.route("/")
def index():
    return app.send_static_file("index.html")

@app.route("/transcode", methods=["POST"])
def transcode():
    data      = request.json
    input_f   = data["input"]    # e.g. "input/sample.mp4"
    output_f  = data["output"]   # e.g. "output/sample.mkv"
    preset    = data.get("preset", "fast")
    crf       = str(data.get("crf", 23))

    cmd = ["ffmpeg", "-y", "-i", input_f,
           "-c:v", "libx264", "-preset", preset, "-crf", crf,
           "-c:a", "aac", output_f]

    result = subprocess.run(cmd, capture_output=True, text=True)
    return jsonify({
        "success": result.returncode == 0,
        "log":     result.stderr
    })

if __name__ == "__main__":
    app.run(port=5000)
```

**Step 2 — Replace the simulated run in `index.html`**

```javascript
// [BEFORE] — fake log replay
const lines = ["ffmpeg version ...", "frame= 120 ..."];
let i = 0;
const interval = setInterval(() => { logLine(lines[i++]); }, 200);

// [AFTER ✓] — real fetch() call to the Flask server
runBtn.addEventListener("click", async () => {
    const body = {
        input:  `input/${selectedFile.name}`,
        output: `output/${selectedFile.name.replace(/\.[^.]+$/, "")}.${fmtSel.value}`,
        preset: presetSel.value,
        crf:    parseInt(crfInput.value),
    };

    logLine("Sending job to server...", "info");
    const res  = await fetch("http://localhost:5000/transcode", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
    });
    const data = await res.json();

    data.log.split("\n").forEach(line => logLine(line));
    logLine(data.success ? "[DONE]" : "[FAILED]", data.success ? "ok" : "err");
});
```

**Run the whole thing:**
```bash
pip install flask
python3 server.py
# Open http://localhost:5000 in your browser
```

---

### RE-HTML-3 — No drag-and-drop batch queue

Currently only one file can be loaded at a time. Adding a queue means storing files in an array and processing them in sequence.

```javascript
// [BEFORE] — single file state
let selectedFile = null;

// [AFTER ✓] — queue-based state
let queue = [];   // array of File objects

// On drop, push to queue instead of replacing:
dropZone.addEventListener("drop", e => {
    e.preventDefault();
    [...e.dataTransfer.files].forEach(f => {
        if (!queue.find(q => q.name === f.name)) {  // no duplicates
            queue.push(f);
            renderQueue();
        }
    });
});

function renderQueue() {
    queueList.innerHTML = "";
    queue.forEach((file, i) => {
        const li = document.createElement("li");
        li.textContent = `${file.name}  (${formatBytes(file.size)})`;
        // Add a remove button
        const btn = document.createElement("button");
        btn.textContent = "✕";
        btn.onclick = () => { queue.splice(i, 1); renderQueue(); };
        li.appendChild(btn);
        queueList.appendChild(li);
    });
}

// Run button iterates through the queue:
runBtn.addEventListener("click", async () => {
    for (const file of queue) {
        logLine(`Processing: ${file.name}`, "info");
        // ... fetch() call per file ...
    }
});
```

---

## Progression Summary (Bonus)

```
index.html
  File metadata  →  File API only  →  <video> loadedmetadata  →  ffprobe via server
  Real execution →  fake log       →  Flask endpoint          →  streaming log via SSE
  Batch queue    →  single file    →  array + renderQueue()

batch.sh
  Silent skip    →  warn() call    →  warn() + --force flag
  Size summary   →  stat sizes     →  format_bytes() + savings line
  Parallelism    →  bare & + wait  →  job pool + MAX_JOBS      →  xargs -P
```

---
---

# Final: The Fully Patched `transcode.py`

Below is the complete file with **all four rough edges patched** (the session scope), using the most practical approach from each section (argparse for CLI, regex progress bar, dataclass probe, tempfile cleanup).

```python
import subprocess, sys, os, json, re, tempfile, shutil, threading
from dataclasses import dataclass
from typing import Optional
import argparse
from contextlib import contextmanager

# ─────────────────────────────────────────────────────────────────────────────
SUPPORTED_FORMATS = ["mp4", "mkv", "avi", "webm", "mov"]
FORMAT_CODEC_MAP  = {
    "mp4":  ("libx264", "aac"),
    "mkv":  ("libx264", "aac"),
    "avi":  ("mpeg4",   "libmp3lame"),
    "webm": ("libvpx",  "libvorbis"),
    "mov":  ("libx264", "aac"),
}

# ── FIX 1: VideoInfo dataclass ────────────────────────────────────────────────
@dataclass
class VideoInfo:
    container:   str           = "Unknown"
    duration_s:  float         = 0.0
    size_kb:     int           = 0
    video_codec: Optional[str] = None
    width:       Optional[int] = None
    height:      Optional[int] = None
    fps:         Optional[str] = None
    audio_codec: Optional[str] = None
    sample_rate: Optional[str] = None
    channels:    Optional[int] = None

def probe_video(input_path) -> VideoInfo:
    """Returns structured metadata. Does NOT print."""
    result = subprocess.run(
        ["ffprobe", "-v", "quiet", "-print_format", "json",
         "-show_streams", "-show_format", input_path],
        capture_output=True, text=True
    )
    if result.returncode != 0:
        return VideoInfo()
    data = json.loads(result.stdout)
    fmt  = data.get("format", {})
    vs   = next((s for s in data.get("streams",[]) if s.get("codec_type")=="video"), {})
    as_  = next((s for s in data.get("streams",[]) if s.get("codec_type")=="audio"), {})
    return VideoInfo(
        container   = fmt.get("format_long_name", "Unknown"),
        duration_s  = float(fmt.get("duration", 0)),
        size_kb     = int(fmt.get("size", 0)) // 1024,
        video_codec = vs.get("codec_name"),
        width       = vs.get("width"),
        height      = vs.get("height"),
        fps         = vs.get("r_frame_rate"),
        audio_codec = as_.get("codec_name"),
        sample_rate = as_.get("sample_rate"),
        channels    = as_.get("channels"),
    )

def print_probe(input_path):
    info = probe_video(input_path)
    if not info.video_codec:
        print("[ERROR] Could not read file metadata."); return
    print(f"\n── Probing: {input_path} ──")
    print(f"  Container : {info.container}")
    print(f"  Duration  : {info.duration_s:.2f}s  ({info.size_kb} KB)")
    print(f"  Video     : {info.video_codec} @ {info.width}x{info.height}, {info.fps} fps")
    print(f"  Audio     : {info.audio_codec} @ {info.sample_rate}Hz, {info.channels}ch")

# ── FIX 2: Progress bar ───────────────────────────────────────────────────────
def _parse_time(line):
    m = re.search(r"time=(\d+):(\d+):([\d.]+)", line)
    if not m: return None
    return int(m.group(1))*3600 + int(m.group(2))*60 + float(m.group(3))

def run_with_progress(cmd, total_seconds, label="Transcoding"):
    W = 32
    proc = subprocess.Popen(cmd, stderr=subprocess.PIPE, universal_newlines=True)
    for line in proc.stderr:
        t = _parse_time(line)
        if t is None: continue
        pct = min(t / total_seconds, 1.0) if total_seconds else 0
        bar = "█" * int(W*pct) + "░" * (W - int(W*pct))
        tf  = f"{int(t//60):02d}:{int(t%60):02d}"
        tot = f"{int(total_seconds//60):02d}:{int(total_seconds%60):02d}"
        print(f"\r  [{bar}] {pct*100:5.1f}%  {tf}/{tot} ", end="", flush=True)
    proc.wait()
    print()
    return proc.returncode

# ── FIX 4: Safe output context manager ───────────────────────────────────────
@contextmanager
def safe_output(path):
    try:
        yield path
    except (Exception, KeyboardInterrupt):
        if os.path.exists(path):
            os.remove(path)
            print(f"\n[CLEAN] Removed partial file: {path}")
        raise

# ── FIX 1+2+3+4: transcode() ─────────────────────────────────────────────────
def transcode(input_path, output_path, scale=None, preset="fast", crf=23, dry_run=False):
    ext = output_path.rsplit(".", 1)[-1].lower()
    if ext not in SUPPORTED_FORMATS:
        print(f"[ERROR] Unsupported format: .{ext}  (supported: {', '.join(SUPPORTED_FORMATS)})")
        sys.exit(1)

    vcodec, acodec = FORMAT_CODEC_MAP[ext]
    cmd = ["ffmpeg", "-y", "-i", input_path,
           "-c:v", vcodec, "-preset", preset, "-crf", str(crf),
           "-c:a", acodec, "-b:a", "128k"]
    if scale:
        cmd += ["-vf", f"scale={scale}"]
    cmd.append(output_path)

    print(f"\n── Transcoding ──")
    print(f"  {input_path}  →  {output_path}")
    print(f"  codec={vcodec}/{acodec}  preset={preset}  crf={crf}" + (f"  scale={scale}" if scale else ""))

    if dry_run:
        print("\n[DRY RUN] Would run:\n  " + " ".join(cmd))
        return

    info  = probe_video(input_path)
    total = info.duration_s

    with safe_output(output_path):
        rc = run_with_progress(cmd, total)
        if rc != 0:
            raise RuntimeError(f"FFmpeg exited with code {rc}")

    size = os.path.getsize(output_path) // 1024
    print(f"[DONE] Saved: {output_path} ({size} KB)")

def extract_audio(input_path, output_path):
    print(f"\n── Extracting audio: {input_path} → {output_path} ──")
    cmd = ["ffmpeg", "-y", "-i", input_path, "-vn",
           "-c:a", "libmp3lame", "-b:a", "192k", output_path]
    with safe_output(output_path):
        result = subprocess.run(cmd, stderr=subprocess.DEVNULL)
        if result.returncode != 0:
            raise RuntimeError("Audio extraction failed")
    print(f"[DONE] {output_path}")

def make_gif(input_path, output_path, start="00:00:00", duration=3, width=480):
    palette = "/tmp/_session_palette.png"
    print(f"\n── Making GIF ──")
    pass1 = ["ffmpeg","-y","-ss",start,"-t",str(duration),"-i",input_path,
             "-vf",f"fps=12,scale={width}:-1:flags=lanczos,palettegen", palette]
    pass2 = ["ffmpeg","-y","-ss",start,"-t",str(duration),"-i",input_path,"-i",palette,
             "-filter_complex",f"fps=12,scale={width}:-1:flags=lanczos[x];[x][1:v]paletteuse",
             output_path]
    with safe_output(palette):
        with safe_output(output_path):
            print("  Pass 1/2: palette...")
            subprocess.run(pass1, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
            print("  Pass 2/2: encoding...")
            subprocess.run(pass2, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
    if os.path.exists(palette): os.remove(palette)
    print(f"[DONE] {output_path} ({os.path.getsize(output_path)//1024} KB)")

# ── FIX 3: argparse CLI ───────────────────────────────────────────────────────
def build_parser():
    p = argparse.ArgumentParser(prog="transcode.py", description="FFmpeg video converter")
    sub = p.add_subparsers(dest="command", required=True)

    pp = sub.add_parser("probe",   help="Show video metadata")
    pp.add_argument("input")

    pc = sub.add_parser("convert", help="Transcode a video")
    pc.add_argument("input");  pc.add_argument("output")
    pc.add_argument("--scale",   default=None)
    pc.add_argument("--preset",  default="fast", choices=["ultrafast","fast","medium","slow"])
    pc.add_argument("--crf",     type=int, default=23)
    pc.add_argument("--dry-run", action="store_true")

    pa = sub.add_parser("audio",   help="Extract audio")
    pa.add_argument("input");  pa.add_argument("output")

    pg = sub.add_parser("gif",     help="Clip → GIF")
    pg.add_argument("input");  pg.add_argument("output")
    pg.add_argument("--start",    default="00:00:00")
    pg.add_argument("--duration", type=int, default=3)
    pg.add_argument("--width",    type=int, default=480)

    return p

def check_ffmpeg():
    try:
        subprocess.run(["ffmpeg","-version"],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=True)
    except FileNotFoundError:
        print("[ERROR] ffmpeg not found. Install with: sudo apt install ffmpeg"); sys.exit(1)

if __name__ == "__main__":
    check_ffmpeg()
    args = build_parser().parse_args()

    if   args.command == "probe":
        print_probe(args.input)
    elif args.command == "convert":
        transcode(args.input, args.output, args.scale, args.preset, args.crf, args.dry_run)
    elif args.command == "audio":
        extract_audio(args.input, args.output)
    elif args.command == "gif":
        make_gif(args.input, args.output, args.start, args.duration, args.width)
```

---

*End of Session 5 Solutions Guide*
