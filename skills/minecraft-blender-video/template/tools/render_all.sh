#!/bin/bash
# Final frames: each shot in its own Blender process. Skips finished shots and resumes after a crash (GPU driver
# resets happen on long renders). Usage: tools/render_all.sh [pct] [samples] [shot ...]     default: 100 24, all shots
cd "$(dirname "$0")/../blender" || exit 1
PCT=${1:-100}; SAM=${2:-24}; shift 2 2>/dev/null
python3 edl.py > /dev/null || exit 1
frames_of() { python3 -c "import edl,sys; p=edl.plates(); print(p[sys.argv[1]]) if sys.argv[1] in p else sys.exit('not in edl.py: '+sys.argv[1])" "$1"; }
SHOTS=${*:-$(python3 -c "import edl; print(*edl.plates())")}
export MC_SHADOW_DIST=${MC_SHADOW_DIST:-6}
mkdir -p frames/_logs; failed=""
for id in $SHOTS; do
  n=$(frames_of "$id") || { failed="$failed $id"; continue; }
  t=$(date +%s); tries=0
  while :; do
    a=0; while [ $a -lt "$n" ] && [ -s "$(printf 'frames/%s/f%04d.jpg' "$id" $a)" ]; do a=$((a+1)); done     # first missing
    [ $a -ge "$n" ] && break
    [ $tries -ge 6 ] && { failed="$failed $id"; break; }
    b=$a; while [ $((b+1)) -lt "$n" ] && [ ! -s "$(printf 'frames/%s/f%04d.jpg' "$id" $((b+1)))" ]; do b=$((b+1)); done
    [ $a -gt 0 ] && a=$((a-1))                   # redo the frame before the gap: a crash can leave it half written
    ../tools/blender.sh -b --factory-startup --python run.py -- "$id" --pct "$PCT" --samples "$SAM" --range "$a-$b" \
      > "frames/_logs/$id.$tries.log" 2>&1
    tries=$((tries+1))
  done
  echo "$id: $(ls "frames/$id" 2>/dev/null | wc -l)/$n frames, $(( $(date +%s)-t )) s, $tries run(s)"
done
[ -n "$failed" ] && { echo "FAILED:$failed (see blender/frames/_logs)"; exit 1; }
echo "all shots done"
