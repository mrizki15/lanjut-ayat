#!/bin/sh
# Stage a clean Pages upload. The verification artifacts (upstream Amiri face,
# the subset TTF used for the shaping proof) and the build/test tooling must not
# ship: only the WOFF2 the browser loads is part of the site.
set -eu
cd "$(dirname "$0")/.."
# The dataset is build output here, exactly like items/: regenerate before upload.
[ -d ../items ] || { echo "items/ missing — run the M1 pipeline first" >&2; exit 1; }
python3 tools/build_data.py
rm -rf dist
rsync -a --exclude dist --exclude tools --exclude 'fonts/upstream' --exclude 'fonts/*.ttf' ./ dist/
# OFL §1: the font ships with its licence, and it is served from /fonts/OFL.txt.
# upstream/ is excluded above, so the one file that has to travel from it is
# copied explicitly — without this the path falls through to the HTML fallback.
cp fonts/upstream/OFL.txt dist/fonts/OFL.txt
exec pnpm dlx wrangler@latest pages deploy dist --project-name sambung-ayat --branch main --commit-dirty=true "$@"
