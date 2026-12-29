set -eu
export FOLDER="$1"
mkdir -p "$1"
"$BL" -b --factory-startup "$2.blend" -t 6 --python-exit-code 1 -P playall.py > "$1.log" 2>&1
tail -5 "$1.log"
