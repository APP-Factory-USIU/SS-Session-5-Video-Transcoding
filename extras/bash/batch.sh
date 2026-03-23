#!/usr/bin/env bash
# ─────────────────────────────────────────────────────────────────────────────
# batch.sh — Batch-transcode every video in ./input to a target format
#
# Usage:
#   ./batch.sh mp4        → convert everything to MP4
#   ./batch.sh webm 720   → convert everything to WebM at 720p
#
# ROUGH EDGES (things to improve during the session):
#   1. No parallel processing — files are done one at a time
#   2. Skips files silently if output already exists (should warn the user)
#   3. Summary at the end shows file count but not total saved space
#   4. Resolution flag is simplistic — only handles common heights (480/720/1080)
# ─────────────────────────────────────────────────────────────────────────────

set -euo pipefail

# ── Defaults ─────────────────────────────────────────────────────────────────
TARGET_FORMAT="${1:-mp4}"
TARGET_HEIGHT="${2:-}"       # Optional, e.g. "720"
INPUT_DIR="./input"
OUTPUT_DIR="./output"

SUPPORTED_EXTS=("mp4" "mkv" "avi" "mov" "webm" "flv")

# ── Helpers ───────────────────────────────────────────────────────────────────
log()  { echo -e "\033[1;34m[batch]\033[0m $*"; }
ok()   { echo -e "\033[1;32m[  OK ]\033[0m $*"; }
warn() { echo -e "\033[1;33m[ WARN]\033[0m $*"; }
fail() { echo -e "\033[1;31m[FAIL ]\033[0m $*" >&2; }

is_supported_ext() {
    local ext="$1"
    for e in "${SUPPORTED_EXTS[@]}"; do
        [[ "$e" == "$ext" ]] && return 0
    done
    return 1
}

# ── Sanity checks ─────────────────────────────────────────────────────────────
if ! command -v ffmpeg &>/dev/null; then
    fail "ffmpeg is not installed. Run: sudo apt install ffmpeg"
    exit 1
fi

if [[ ! -d "$INPUT_DIR" ]]; then
    fail "Input directory '$INPUT_DIR' not found."
    exit 1
fi

mkdir -p "$OUTPUT_DIR"

# ── Scale filter ──────────────────────────────────────────────────────────────
SCALE_FILTER=""
if [[ -n "$TARGET_HEIGHT" ]]; then
    # -2 means FFmpeg picks the width to keep the aspect ratio AND stay even
    SCALE_FILTER="-vf scale=-2:${TARGET_HEIGHT}"
    log "Scaling output to height: ${TARGET_HEIGHT}p"
fi

# ── Find videos ───────────────────────────────────────────────────────────────
mapfile -t VIDEO_FILES < <(find "$INPUT_DIR" -maxdepth 1 -type f | sort)

if [[ ${#VIDEO_FILES[@]} -eq 0 ]]; then
    warn "No files found in $INPUT_DIR"
    exit 0
fi

# ── Process ───────────────────────────────────────────────────────────────────
DONE=0
SKIPPED=0
FAILED=0

for INPUT_FILE in "${VIDEO_FILES[@]}"; do
    FILENAME=$(basename "$INPUT_FILE")
    EXT="${FILENAME##*.}"
    EXT_LOWER="${EXT,,}"
    BASENAME="${FILENAME%.*}"

    # Skip non-video files
    if ! is_supported_ext "$EXT_LOWER"; then
        continue
    fi

    OUTPUT_FILE="${OUTPUT_DIR}/${BASENAME}.${TARGET_FORMAT}"

    # ROUGH EDGE: just skips silently — should probably print a warning
    if [[ -f "$OUTPUT_FILE" ]]; then
        SKIPPED=$((SKIPPED + 1))
        continue
    fi

    log "Processing: $FILENAME → $(basename "$OUTPUT_FILE")"

    # Build the ffmpeg command
    # NOTE: -y overwrites, stderr goes to terminal so you see ffmpeg progress
    if ffmpeg -y \
        -i "$INPUT_FILE" \
        -c:v libx264 -preset fast -crf 23 \
        -c:a aac -b:a 128k \
        $SCALE_FILTER \
        "$OUTPUT_FILE" \
        2>&1; then
        ok "Done: $OUTPUT_FILE"
        DONE=$((DONE + 1))
    else
        fail "Failed: $INPUT_FILE"
        FAILED=$((FAILED + 1))
        # ROUGH EDGE: partial output file is left behind on failure
    fi

    echo ""
done

# ── Summary ───────────────────────────────────────────────────────────────────
echo "────────────────────────────────"
log "Batch complete."
echo "  Converted : $DONE"
echo "  Skipped   : $SKIPPED"
echo "  Failed    : $FAILED"
# ROUGH EDGE: would be nice to show total output size here
echo "────────────────────────────────"
