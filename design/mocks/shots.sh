#!/bin/sh
# Builds the mocks and exports one set: sh shots.sh <set number> <output folder>
cd "$(dirname "$0")/../../app/client" && npx vite build --config ../../design/mocks/vite.config.mjs 2>&1 | grep -E "built|rror|ould not" ; cd ../../design/mocks && node build-page.mjs || exit 1
for i in 1 2 3 4; do SET="$1" timeout 90 node export-images.mjs dist/fireshare-designs.html "$2" $i/4 & done; wait
