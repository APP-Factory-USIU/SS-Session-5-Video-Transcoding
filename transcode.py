import subprocess
import sys
import os
import json

# ─────────────────────────────────────────────────────────────────────────────
# transcode.py — A simple video transcoder using FFmpeg
#
# ROUGH EDGES (things to improve during the session):
#   1. No progress bar — FFmpeg output is swallowed entirely
#   2. probe_video() only prints info, doesn't return structured data for use
#   3. No validation that the output format actually supports the chosen codec
#   4. Hardcoded preset — expose it as a CLI argument
#   5. No cleanup on failure (partial output files are left behind)
# ─────────────────────────────────────────────────────────────────────────────

SUPPORTED_FORMATS = ["mp4", "mkv", "avi", "webm", "mov"]

# Maps output format → (video_codec, audio_codec)
FORMAT_CODEC_MAP = {
    "mp4":  ("libx264", "aac"),
    "mkv":  ("libx264", "aac"),
    "avi":  ("mpeg4",   "mp3"),
    "webm": ("libvpx",  "libvorbis"),
    "mov":  ("libx264", "aac"),
}


def check_ffmpeg():
    """Make sure ffmpeg is installed and accessible."""
    try:
        subprocess.run(
            ["ffmpeg", "-version"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=True
        )
        print("[OK] ffmpeg found.")
    except FileNotFoundError:
        print("[ERROR] ffmpeg is not installed or not in your PATH.")
        print("        Install it with: sudo apt install ffmpeg")
        sys.exit(1)


def probe_video(input_path):
    """
    Use ffprobe to read metadata from a video file.

    BUG / ROUGH EDGE:
        This function prints everything to stdout but returns nothing.
        The caller can't use the data programmatically.
        TODO: return a dict with duration, resolution, codec, etc.
    """
    print(f"\n── Probing: {input_path} ──")

    result = subprocess.run(
        [
            "ffprobe",
            "-v", "quiet",
            "-print_format", "json",
            "-show_streams",
            "-show_format",
            input_path
        ],
        capture_output=True,
        text=True
    )

    if result.returncode != 0:
        print("[ERROR] ffprobe failed. Is the file valid?")
        print(result.stderr)
        return

    data = json.loads(result.stdout)

    # Print a human-readable summary
    fmt = data.get("format", {})
    print(f"  Container : {fmt.get('format_long_name', 'Unknown')}")
    print(f"  Duration  : {float(fmt.get('duration', 0)):.2f}s")
    print(f"  File size : {int(fmt.get('size', 0)) // 1024} KB")

    for stream in data.get("streams", []):
        kind = stream.get("codec_type", "?").upper()
        codec = stream.get("codec_name", "?")
        if kind == "VIDEO":
            w = stream.get("width", "?")
            h = stream.get("height", "?")
            fps = stream.get("r_frame_rate", "?/1")
            print(f"  Video     : {codec} @ {w}x{h}, {fps} fps")
        elif kind == "AUDIO":
            sr = stream.get("sample_rate", "?")
            ch = stream.get("channels", "?")
            print(f"  Audio     : {codec} @ {sr}Hz, {ch}ch")


def transcode(input_path, output_path, scale=None):
    """
    Transcode a video file using ffmpeg.

    Args:
        input_path  (str): Path to the source video.
        output_path (str): Path for the transcoded output.
        scale       (str): Optional resolution, e.g. "1280:720"
    """
    ext = output_path.rsplit(".", 1)[-1].lower()

    if ext not in SUPPORTED_FORMATS:
        print(f"[ERROR] Unsupported output format: .{ext}")
        print(f"        Supported: {', '.join(SUPPORTED_FORMATS)}")
        sys.exit(1)

    vcodec, acodec = FORMAT_CODEC_MAP[ext]

    cmd = [
        "ffmpeg",
        "-i", input_path,       # Input file
        "-c:v", vcodec,         # Video codec
        "-preset", "fast",      # Encoding speed vs compression tradeoff
        "-crf", "23",           # Quality (lower = better, 18–28 is sane)
        "-c:a", acodec,         # Audio codec
        "-b:a", "128k",         # Audio bitrate
    ]

    # Optionally resize
    if scale:
        cmd += ["-vf", f"scale={scale}"]

    cmd.append(output_path)

    print(f"\n── Transcoding ──")
    print(f"  Input  : {input_path}")
    print(f"  Output : {output_path}")
    print(f"  Codec  : {vcodec} / {acodec}")
    if scale:
        print(f"  Scale  : {scale}")
    print()

    # ROUGH EDGE: stderr is inherited so FFmpeg's raw log floods the terminal.
    # A better approach would parse the "time=HH:MM:SS" lines to show a progress bar.
    result = subprocess.run(cmd)

    if result.returncode == 0:
        size = os.path.getsize(output_path) // 1024
        print(f"\n[DONE] Output saved: {output_path} ({size} KB)")
    else:
        print("\n[ERROR] Transcoding failed. See FFmpeg output above.")
        sys.exit(1)


def extract_audio(input_path, output_path):
    """
    Strip the audio track from a video and save it as an MP3.

    ROUGH EDGE:
        Format is hardcoded to MP3. Could be a parameter.
    """
    print(f"\n── Extracting audio ──")
    print(f"  Input  : {input_path}")
    print(f"  Output : {output_path}")

    cmd = [
        "ffmpeg",
        "-i", input_path,
        "-vn",              # Drop video
        "-c:a", "libmp3lame",
        "-b:a", "192k",
        output_path
    ]

    result = subprocess.run(cmd)
    if result.returncode != 0:
        print("[ERROR] Audio extraction failed.")
        sys.exit(1)

    print(f"[DONE] Audio saved: {output_path}")


def make_gif(input_path, output_path, start="00:00:00", duration=3, width=480):
    """
    Convert a short clip to an optimised GIF using FFmpeg's palette trick.

    The two-pass approach produces far smaller, better-looking GIFs than a
    direct conversion. See README for an explanation of why.

    ROUGH EDGE:
        The palette file is written to /tmp and never deleted on failure.
    """
    palette = "/tmp/_session_palette.png"

    print(f"\n── Making GIF ──")

    # Pass 1: generate an optimal colour palette from the clip
    pass1 = [
        "ffmpeg", "-y",
        "-ss", start, "-t", str(duration),
        "-i", input_path,
        "-vf", f"fps=12,scale={width}:-1:flags=lanczos,palettegen",
        palette
    ]

    # Pass 2: use that palette to dither and encode the GIF
    pass2 = [
        "ffmpeg", "-y",
        "-ss", start, "-t", str(duration),
        "-i", input_path,
        "-i", palette,
        "-filter_complex", f"fps=12,scale={width}:-1:flags=lanczos[x];[x][1:v]paletteuse",
        output_path
    ]

    print("  Pass 1/2: generating palette...")
    subprocess.run(pass1, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)

    print("  Pass 2/2: encoding GIF...")
    subprocess.run(pass2, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)

    size = os.path.getsize(output_path) // 1024
    print(f"[DONE] GIF saved: {output_path} ({size} KB)")


# ─────────────────────────────────────────────────────────────────────────────
# CLI entrypoint
# ─────────────────────────────────────────────────────────────────────────────

def print_usage():
    print("""
Usage:
  python transcode.py probe   <input>
  python transcode.py convert <input> <output> [scale e.g. 1280:720]
  python transcode.py audio   <input> <output.mp3>
  python transcode.py gif     <input> <output.gif> [start HH:MM:SS] [duration s]

Examples:
  python transcode.py probe   input/sample.mp4
  python transcode.py convert input/sample.mp4 output/sample.mkv 1280:720
  python transcode.py audio   input/sample.mp4 output/audio.mp3
  python transcode.py gif     input/sample.mp4 output/clip.gif 00:00:05 4
""")


if __name__ == "__main__":
    check_ffmpeg()

    if len(sys.argv) < 2:
        print_usage()
        sys.exit(0)

    cmd = sys.argv[1]

    if cmd == "probe" and len(sys.argv) == 3:
        probe_video(sys.argv[2])

    elif cmd == "convert" and len(sys.argv) >= 4:
        scale = sys.argv[4] if len(sys.argv) > 4 else None
        transcode(sys.argv[2], sys.argv[3], scale)

    elif cmd == "audio" and len(sys.argv) == 4:
        extract_audio(sys.argv[2], sys.argv[3])

    elif cmd == "gif" and len(sys.argv) >= 4:
        start    = sys.argv[4] if len(sys.argv) > 4 else "00:00:00"
        duration = int(sys.argv[5]) if len(sys.argv) > 5 else 3
        make_gif(sys.argv[2], sys.argv[3], start, duration)

    else:
        print_usage()
        sys.exit(1)
