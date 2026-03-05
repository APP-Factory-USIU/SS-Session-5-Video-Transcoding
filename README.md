# Video Transcoding: Building a Simple Video Converter with FFmpeg

**APP Factory · Session 5**

---

## What We're Building

A command-line video transcoder that can:
- Convert between common video formats (MP4, MKV, WebM, AVI, MOV)
- Resize video to a target resolution
- Extract audio tracks
- Generate optimised GIFs from video clips
- Batch-process a whole folder of videos

We'll build it in **Python** (with a helper **Bash** script and a companion **HTML** UI), wrapping calls to `ffmpeg` — one of the most powerful open-source multimedia tools in existence.

---

## 1. The Architecture: Under the Hood

Before we write a single line of code, let's understand what FFmpeg actually does.

### The Transcoding Pipeline

```
[Input File]
     │
     ▼
 [Demuxer]  ← splits the container into raw streams
     │
     ├─── [Video Stream] → [Decoder] → raw frames → [Encoder] → compressed video
     │
     └─── [Audio Stream] → [Decoder] → raw PCM   → [Encoder] → compressed audio
                                                                        │
                                                                        ▼
                                                                   [Muxer]  ← reassembles everything
                                                                        │
                                                                        ▼
                                                                 [Output File]
```

### Key Concepts

**Container vs Codec — the most common source of confusion:**

| Term | What it is | Examples |
|------|-----------|---------|
| **Container** | The "box" that holds streams + metadata | `.mp4`, `.mkv`, `.avi` |
| **Codec** | The algorithm that compresses a stream | `H.264`, `VP8`, `AAC` |

A single container can hold streams compressed with different codecs. An `.mkv` file might contain H.264 video and Opus audio, for example.

**Why does this matter?** When you "convert" a video, you might be:
1. **Re-encoding** — decompressing and recompressing with a different codec (slow, quality loss possible)
2. **Remuxing** — just changing the container without touching the streams (fast, lossless)

FFmpeg does both. The `-c copy` flag tells it to remux instead of re-encode.

---

### The Codecs We'll Use

| Format | Video codec | Audio codec | Notes |
|--------|-------------|-------------|-------|
| MP4    | `libx264`   | `aac`       | Most compatible, good for sharing |
| MKV    | `libx264`   | `aac`       | Great container, less browser support |
| WebM   | `libvpx`    | `libvorbis` | Open standard, used on the web |
| AVI    | `mpeg4`     | `libmp3lame`| Old format, still widely readable |

---

## 2. Prerequisites

### Linux / macOS

```bash
# Debian/Ubuntu
sudo apt update && sudo apt install ffmpeg python3 -y

# macOS (Homebrew)
brew install ffmpeg
```

### Windows (WSL recommended)

Open PowerShell as Administrator and run:

```powershell
wsl --install
```

Then reboot and open **Ubuntu** from the Start menu. From there, use the Linux commands above.

> **Why WSL?** FFmpeg builds for Windows exist, but WSL gives you a proper environment consistent with what you'll find on servers and in CI pipelines.

### Verify your install

```bash
ffmpeg -version
ffprobe -version
python3 --version
```

---

## 3. Project Structure

```
.
├── transcode.py     ← Main Python script (4 commands: probe, convert, audio, gif)
├── batch.sh         ← Bash script to bulk-convert a whole folder
├── index.html       ← Browser UI that previews the ffmpeg command
├── input/           ← Put your source videos here
└── output/          ← Converted files land here
```

---

## 4. Getting a Test Video

We need something to transcode. Run this in your terminal:

```bash
# Download a 30-second public-domain clip
wget -O input/sample.mp4 \
  "https://download.samplelib.com/mp4/sample-30s.mp4"
```

Or grab any `.mp4` from your phone/laptop and drop it in the `input/` folder.

---

## 5. Code Walkthrough

### transcode.py

The script has four sub-commands. Let's look at the core of each one.

---

#### `probe` — reading video metadata with `ffprobe`

```python
result = subprocess.run(
    ["ffprobe", "-v", "quiet", "-print_format", "json",
     "-show_streams", "-show_format", input_path],
    capture_output=True,
    text=True
)
data = json.loads(result.stdout)
```

`subprocess.run` launches an external program and captures its output. We tell `ffprobe` to be quiet (no banner) and output JSON, then parse it with `json.loads`.

**Try it:**
```bash
python3 transcode.py probe input/sample.mp4
```

---

#### `convert` — the main transcoding command

```python
cmd = [
    "ffmpeg",
    "-i",      input_path,   # -i = input
    "-c:v",    vcodec,        # video codec
    "-preset", "fast",        # encoding speed preset
    "-crf",    "23",          # quality (0=best, 51=worst; 18-28 is sane)
    "-c:a",    acodec,        # audio codec
    "-b:a",    "128k",        # audio bitrate
    output_path
]
```

The `-crf` flag (Constant Rate Factor) is worth understanding. It tells H.264 to vary the bitrate frame-by-frame to maintain consistent visual quality. A lower number = better quality = bigger file.

**Try it:**
```bash
# Convert to MKV
python3 transcode.py convert input/sample.mp4 output/sample.mkv

# Convert and scale down to 720p
python3 transcode.py convert input/sample.mp4 output/sample_720.mp4 1280:720
```

**Resize with aspect ratio preserved:**

The scale filter `-vf scale=1280:720` would stretch the video if the aspect ratio doesn't match. To avoid that, use `-1` for one dimension:

```bash
# Correct — preserves aspect ratio, forces width=1280
-vf scale=1280:-2
```

The `-2` means "calculate automatically, but keep the value even" (some codecs require even dimensions).

---

#### `audio` — stripping the audio track

```python
cmd = [
    "ffmpeg",
    "-i", input_path,
    "-vn",              # -vn = "no video"
    "-c:a", "libmp3lame",
    "-b:a", "192k",
    output_path
]
```

`-vn` drops the video stream. The result is a plain MP3.

**Try it:**
```bash
python3 transcode.py audio input/sample.mp4 output/audio.mp3
```

---

#### `gif` — the two-pass GIF trick

Generating a good GIF is surprisingly tricky. A naïve conversion produces huge files with ugly colours because GIF only supports 256 colours per frame.

FFmpeg's solution: **generate an optimal colour palette first**, then use it to dither the GIF.

```python
# Pass 1: analyse the clip and build a palette
pass1 = [
    "ffmpeg", "-ss", start, "-t", str(duration),
    "-i", input_path,
    "-vf", f"fps=12,scale={width}:-1:flags=lanczos,palettegen",
    palette
]

# Pass 2: use the palette when encoding
pass2 = [
    "ffmpeg", "-ss", start, "-t", str(duration),
    "-i", input_path, "-i", palette,
    "-filter_complex",
    f"fps=12,scale={width}:-1:flags=lanczos[x];[x][1:v]paletteuse",
    output_path
]
```

`-filter_complex` lets you combine multiple inputs in a filter graph. `[x][1:v]paletteuse` reads stream `x` (the scaled video) and stream `1:v` (the palette) together.

**Try it:**
```bash
python3 transcode.py gif input/sample.mp4 output/clip.gif 00:00:02 4
```

---

### batch.sh

The Bash script adds one useful pattern — iterating over files and building FFmpeg commands dynamically:

```bash
for INPUT_FILE in "${VIDEO_FILES[@]}"; do
    BASENAME="${FILENAME%.*}"          # strip extension
    OUTPUT_FILE="${OUTPUT_DIR}/${BASENAME}.${TARGET_FORMAT}"

    ffmpeg -y -i "$INPUT_FILE" \
        -c:v libx264 -preset fast -crf 23 \
        -c:a aac -b:a 128k \
        $SCALE_FILTER \
        "$OUTPUT_FILE"
done
```

`${FILENAME%.*}` is a Bash parameter expansion that strips everything from the last `.` onwards — a clean way to get the base name without an extension.

**Try it:**
```bash
chmod +x batch.sh

# Convert everything in ./input to WebM
./batch.sh webm

# Convert to MP4 at 720p
./batch.sh mp4 720
```

---

### index.html

The HTML file is a **browser-only UI** — it can't actually run FFmpeg (browsers have no access to the filesystem or system programs for security reasons). What it *does* do:

- Preview the exact FFmpeg command based on your chosen settings
- Demonstrate what real FFmpeg log output looks like
- Show file metadata using the browser's `File` API

Open it by double-clicking the file, or serve it locally:

```bash
python3 -m http.server 8000
# Then visit http://localhost:8000
```

> **Session discussion:** What would we need to add to make this UI actually run FFmpeg? Think about Electron, Tauri, or a local Python web server (Flask/FastAPI).

---

## 6. Rough Edges to Improve (Session Challenges)

The code was left intentionally incomplete. Here are things to fix or add:

**In `transcode.py`:**
- [ ] `probe_video()` prints data but doesn't return it — make it return a dict so callers can use the data
- [ ] Add a progress bar by parsing FFmpeg's `time=HH:MM:SS` output lines
- [ ] Add `--dry-run` flag that prints the command without running it
- [ ] Clean up partial output files if FFmpeg fails
- [ ] Let the user pass `--preset` and `--crf` as CLI arguments

**In `batch.sh`:**
- [ ] Print total saved space in the summary (compare input vs output sizes)
- [ ] Warn (don't silently skip) when an output file already exists
- [ ] Add a `--parallel N` flag to run N conversions at once using `&` and `wait`

**In `index.html`:**
- [ ] Show resolution and codec info by loading the file into a hidden `<video>` element
- [ ] Add a drag-and-drop reorder for a batch queue
- [ ] Connect it to a local Python server (Flask) so it can actually trigger real transcodes

---

## 7. Useful FFmpeg One-Liners (Reference)

```bash
# Fast remux MP4 → MKV (no re-encoding, near-instant)
ffmpeg -i input.mp4 -c copy output.mkv

# Speed up video 2×
ffmpeg -i input.mp4 -vf "setpts=0.5*PTS" -af "atempo=2.0" output.mp4

# Trim a clip (from 0:30 to 1:00)
ffmpeg -ss 00:00:30 -to 00:01:00 -i input.mp4 -c copy clip.mp4

# Stack two videos side by side
ffmpeg -i left.mp4 -i right.mp4 \
  -filter_complex "[0:v][1:v]hstack=inputs=2[v]" \
  -map "[v]" -map 0:a side_by_side.mp4

# Add a watermark
ffmpeg -i input.mp4 -i logo.png \
  -filter_complex "overlay=W-w-10:H-h-10" \
  output.mp4

# Extract a single frame as JPEG
ffmpeg -i input.mp4 -ss 00:00:05 -frames:v 1 frame.jpg
```

---

## 8. Troubleshooting

**`ffmpeg: command not found`**
→ Run `sudo apt install ffmpeg` (Linux/WSL) or `brew install ffmpeg` (macOS).

**`Encoder libx264 not found`**
→ Your FFmpeg was compiled without H.264 support. On Ubuntu, use `sudo apt install ffmpeg` (the apt version includes it). Avoid `snap` builds.

**`Invalid data found when processing input`**
→ The file may be corrupted or have a wrong extension. Try `ffprobe input/file.mp4` to check.

**`height/width not divisible by 2`**
→ Use `-2` instead of a hardcoded height in your scale filter: `-vf scale=1280:-2`.

**Permission denied on batch.sh**
→ Run `chmod +x batch.sh` first.

---

## About

Built for **APP Factory USIU** interactive coding sessions.
Previous sessions: [Video Creation (C)](https://github.com/APP-Factory-USIU/SS-Session-1-Video-Creation) · [Live Streaming (Nginx)](https://github.com/APP-Factory-USIU/SS-Session-2-Live-Streaming) · [Etch-A-Sketch](https://github.com/APP-Factory-USIU/SS-Session-3-Etch-A-Sketch) · [Progress Bars (Bash)](https://github.com/APP-Factory-USIU/SS-Session-4-Progress-Bar)
