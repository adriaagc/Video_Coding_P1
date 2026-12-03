#!/bin/sh
JOBS=/media/jobs
mkdir -p "$JOBS"
echo "ffmpeg worker watching $JOBS"

while true; do
  for job in "$JOBS"/*/; do
    [ -f "${job}ready" ] || continue

    # args file: width, height, sws flag (may be empty), one per line
    { IFS= read -r width; IFS= read -r height; IFS= read -r flag; } < "${job}args"
    rm -f "${job}ready"          # claim the job so it is not processed twice

    if [ -n "$flag" ]; then
      ffmpeg -hide_banner -loglevel error -nostdin -y -i "${job}input" \
        -vf "scale=${width}:${height}" -sws_flags "$flag" "${job}output.png" 2> "${job}err"
    else
      ffmpeg -hide_banner -loglevel error -nostdin -y -i "${job}input" \
        -vf "scale=${width}:${height}" "${job}output.png" 2> "${job}err"
    fi
    rc=$?

    if [ "$rc" -eq 0 ]; then touch "${job}done"; else touch "${job}error"; fi
  done
  sleep 0.1
done