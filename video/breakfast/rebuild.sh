#!/bin/bash
# Create new copies in a clean rebuild directory. Never change the delivered blend files.
set -eu
cd "$(dirname "$0")"
HERE="$PWD"
export RAW="$HERE/../../真机原片.mp4" MODEL="$HERE/../test1.mp4" OLDREAL="$HERE/../上一版原场景.mp4"
export BL="${BL:-/Applications/Blender.app/Contents/MacOS/Blender}"
export FF="${FF:-ffmpeg}"
export PY="${PY:-python3}"
if [ -z "${FONT:-}" ]; then
 export FONT="$(find /System/Library/AssetsV2/com_apple_MobileAsset_Font8 -name PingFang.ttc -print -quit 2>/dev/null || true)"
fi
test -x "$BL" && test -f "$FONT" && command -v "$FF" >/dev/null || { echo 'Set BL, FONT (PingFang.ttc), FF and PY first.'; exit 1; }
WORK4="$(mktemp -d "$HERE/../复现.XXXXXX")"
echo "$WORK4"
cp -R ./*.py ./robot ./sync ./metals ./preview ./full.sh ./original.json ./targets.json "$WORK4/"
cd "$WORK4"
export OUT4="$WORK4/成片" ROB="$WORK4/robot" EE=5 SAVE=1 FRAMES="" TAG=real
mkdir -p "$OUT4" reverse
unset WORK ONE K_SCALE BODY_Y BODY_Z BAKERY
"$PY" resolve.py
"$PY" verify4.py
"$PY" measure4.py
bash preview
"$BL" -b --factory-startup real.blend --python-exit-code 1 -t 6 -P bakery.py
for f in real.blend bakery.blend; do "$BL" -b --factory-startup "$f" --python-exit-code 1 -t 3 -P scenecheck.py; done
bash full.sh orig real
bash full.sh mapleframes bakery
"$BL" -b --factory-startup real.blend -t 4 --python-exit-code 1 -P contact_view.py > side.log 2>&1
"$PY" export4.py orig
"$PY" export4.py bakery
"$PY" pinview.py
