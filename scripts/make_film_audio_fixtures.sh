#!/usr/bin/env bash
# Makes small MKV files with a main 5.1 audio track and a commentary track, for the film audio track tests and the emulator check.
# Usage: make_film_audio_fixtures.sh OUTDIR [SECONDS]
set -euo pipefail

out="${1:?output directory}"
secs="${2:-30}"
mkdir -p "$out"

video=(-f lavfi -i "color=c=black:s=160x90:r=5:d=$secs")
main=(-f lavfi -i "sine=frequency=440:sample_rate=48000:d=$secs")
comm=(-f lavfi -i "sine=frequency=1320:sample_rate=48000:d=$secs")
enc=(-c:v libx264 -preset ultrafast -crf 40 -c:a aac -b:a 96k -shortest)

# 1. main first (not default), commentary second: flagged default and commentary
ffmpeg -v error -y "${video[@]}" "${main[@]}" "${comm[@]}" -map 0:v -map 1:a -map 2:a "${enc[@]}" \
  -filter:a:0 "pan=5.1|c0=c0|c1=c0|c2=c0|c3=c0|c4=c0|c5=c0" -ac:a:1 2 \
  -metadata:s:a:0 title="Main audio 5.1" -metadata:s:a:0 language=eng -disposition:a:0 0 \
  -metadata:s:a:1 title="Commentary" -metadata:s:a:1 language=eng -disposition:a:1 default+comment \
  "$out/main_then_commentary.mkv"

# 2. the commentary first
ffmpeg -v error -y "${video[@]}" "${comm[@]}" "${main[@]}" -map 0:v -map 1:a -map 2:a "${enc[@]}" \
  -filter:a:1 "pan=5.1|c0=c0|c1=c0|c2=c0|c3=c0|c4=c0|c5=c0" -ac:a:0 2 \
  -metadata:s:a:0 title="Commentary" -metadata:s:a:0 language=eng -disposition:a:0 default+comment \
  -metadata:s:a:1 title="Main audio 5.1" -metadata:s:a:1 language=eng -disposition:a:1 0 \
  "$out/commentary_first.mkv"

# 3. only the title says it is a commentary (no role flag)
ffmpeg -v error -y "${video[@]}" "${comm[@]}" "${main[@]}" -map 0:v -map 1:a -map 2:a "${enc[@]}" \
  -filter:a:1 "pan=5.1|c0=c0|c1=c0|c2=c0|c3=c0|c4=c0|c5=c0" -ac:a:0 2 \
  -metadata:s:a:0 title="Director's Commentary" -metadata:s:a:0 language=eng -disposition:a:0 default \
  -metadata:s:a:1 title="English 5.1" -metadata:s:a:1 language=eng -disposition:a:1 0 \
  "$out/title_only_commentary.mkv"
