#!/usr/bin/env bash
# The product tour (docs/uat.md, Product tour): the release web build driven
# through the demo portfolio's story and recorded, then encoded to a video.
#
#   tool/uat/tour.sh   # app/uat/build/tour/maalik-e-makaan-tour.mp4 and .jpg
#
# The story needs the seed as it is, so the database is reset first, even
# when the stack has just been started. Needs what tool/uat/run.sh needs, and
# ffmpeg; UAT_SKIP_BUILD=1 and UAT_CHROME work as they do there.
set -euo pipefail

ROOT=$(cd "$(dirname "$0")/../.." && pwd)

for tool in ffmpeg ffprobe; do
  command -v "$tool" >/dev/null || {
    echo "error: $tool is not installed (apt-get install ffmpeg)" >&2
    exit 2
  }
done

UAT_RESET=1 "$ROOT/tool/uat/run.sh" --config tour.config.ts "$@"
python3 "$ROOT/tool/uat/tour_video.py" "$ROOT/app/uat/build/tour"
