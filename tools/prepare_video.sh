#!/usr/bin/env bash
# Prepare the two versions of the movie and their manifests:
#   <out>/movie_720p.mp4     -> streaming: 720p, capped bitrate, faststart
#   <out>/movie_original.mp4 -> download: original quality, faststart, no re-encode
#
# Usage: tools/prepare_video.sh <input_video> [output_dir]
set -euo pipefail

if [[ $# -lt 1 ]]; then
  echo "usage: $0 <input_video> [output_dir]" >&2
  exit 1
fi

INPUT="$1"
OUT_DIR="${2:-media}"
PYTHON="${PYTHON:-python3}"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"

VIDEO_MAXRATE="1200k"
VIDEO_BUFSIZE="2400k"
AUDIO_BITRATE="96k"
STREAM_CAP_BPS=1300000   # nominal video + audio budget; pacing adds margin

for tool in ffmpeg ffprobe; do
  command -v "$tool" >/dev/null || { echo "error: $tool not found" >&2; exit 1; }
done
[[ -f "$INPUT" ]] || { echo "error: $INPUT does not exist" >&2; exit 1; }
mkdir -p "$OUT_DIR"

echo ">> [1/2] 720p streaming version (this can take a while)..."
ffmpeg -hide_banner -y -i "$INPUT" \
  -map 0:v:0 -map '0:a:0?' \
  -vf "scale=-2:720" \
  -c:v libx264 -preset slow -crf 23 -maxrate "$VIDEO_MAXRATE" -bufsize "$VIDEO_BUFSIZE" \
  -c:a aac -b:a "$AUDIO_BITRATE" \
  -movflags +faststart \
  "$OUT_DIR/movie_720p.mp4"

echo ">> [2/2] original version (stream copy + faststart)..."
ffmpeg -hide_banner -y -i "$INPUT" \
  -map 0:v:0 -map '0:a:0?' \
  -c copy -movflags +faststart \
  "$OUT_DIR/movie_original.mp4"

echo ">> result:"
for f in "$OUT_DIR/movie_720p.mp4" "$OUT_DIR/movie_original.mp4"; do
  echo "--- $f"
  ffprobe -v error -show_entries format=duration,bit_rate,size -of default=nw=1 "$f"
done

echo ">> generating manifests..."
"$PYTHON" "$SCRIPT_DIR/generate_manifest.py" "$OUT_DIR/movie_720p.mp4" \
  --file-id movie-720p --bitrate "$STREAM_CAP_BPS" --description "720p, streaming"
"$PYTHON" "$SCRIPT_DIR/generate_manifest.py" "$OUT_DIR/movie_original.mp4" \
  --file-id movie-original --bitrate 0 --description "Original quality, download"
