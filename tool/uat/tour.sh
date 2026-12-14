#!/usr/bin/env bash
# The product tour (docs/uat.md, Product tour): the release web build driven
# through the demo portfolio's story and recorded, then encoded to three videos
# of one picture: with its music alone, and narrated in English and in Urdu
# from the committed voice clips (make tour-voice makes them; this needs no key).
# Then the same recording is cut to its App Store preview (docs/uat.md, App
# Store preview), 15 to 30 seconds, in the same three forms.
#
#   tool/uat/tour.sh   # in app/uat/build/tour/: maalik-e-makaan-tour.mp4,
#                      # maalik-e-makaan-tour-en.mp4, maalik-e-makaan-tour-ur.mp4
#                      # and the poster, maalik-e-makaan-tour.jpg; in its
#                      # preview/: maalik-e-makaan-preview.mp4,
#                      # maalik-e-makaan-preview-en.mp4 and -ur.mp4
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

OUT=$ROOT/app/uat/build/tour
UAT_RESET=1 "$ROOT/tool/uat/run.sh" --config tour.config.ts "$@"
python3 "$ROOT/tool/uat/tour_video.py" "$OUT"
# What CI uploads as the product-tour artifact: every file, not only some.
for file in maalik-e-makaan-tour.mp4 maalik-e-makaan-tour-en.mp4 maalik-e-makaan-tour-ur.mp4 \
  maalik-e-makaan-tour.jpg preview/maalik-e-makaan-preview.mp4 \
  preview/maalik-e-makaan-preview-en.mp4 preview/maalik-e-makaan-preview-ur.mp4; do
  [[ -s $OUT/$file ]] || {
    echo "error: the tour wrote no $OUT/$file" >&2
    exit 1
  }
done
