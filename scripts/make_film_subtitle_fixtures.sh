#!/usr/bin/env bash
# Makes the files the film subtitle harness measures a switch with (UTB-1247): an MKV with two subtitle tracks of its own, and two
# WebVTT files as the subtitles from the internet are kept on the TV.
# Usage: make_film_subtitle_fixtures.sh OUTDIR [SECONDS]
set -euo pipefail

out="${1:?output directory}"
secs="${2:-180}"
mkdir -p "$out"

video=(-f lavfi -i "testsrc=size=640x360:rate=25:d=$secs")
audio=(-f lavfi -i "sine=frequency=440:d=$secs")

# A cue every 6 s, so a switch shows on the screen and in the log
stamp() { # seconds, the time separator of the format
    printf '%02d:%02d:%02d%s000' "$(( $1 / 3600 ))" "$(( $1 / 60 % 60 ))" "$(( $1 % 60 ))" "$2"
}

cues() { # path, the word of the cue, seconds, the time separator
    local file="$1" word="$2" total="$3" sep="$4" index=1 start
    [ "$sep" = "." ] && printf 'WEBVTT\n\n' > "$file" || : > "$file"

    for ((start = 0; start < total; start += 6)); do
        printf '%d\n%s --> %s\n%s line %d\n\n' "$index" "$(stamp "$start" "$sep")" "$(stamp "$((start + 4))" "$sep")" "$word" "$index" >> "$file"
        index=$((index + 1))
    done
}

cues "$out/en.srt" English "$secs" ","
cues "$out/fr.srt" French "$secs" ","
cues "$out/en.vtt" "Internet English" "$secs" "."
cues "$out/fr.vtt" "Internet French" "$secs" "."

# The tracks of the file: both are listed by the player, so a switch between them is a track selection and nothing else
ffmpeg -v error -y "${video[@]}" "${audio[@]}" -i "$out/en.srt" -i "$out/fr.srt" \
    -map 0:v -map 1:a -map 2:s -map 3:s \
    -c:v libx264 -preset ultrafast -crf 34 -c:a aac -b:a 96k -c:s subrip \
    -metadata:s:s:0 language=eng -metadata:s:s:1 language=fre \
    -metadata:s:s:0 title=English -metadata:s:s:1 title=French \
    "$out/film_two_subtitles.mkv"

echo "made $out/film_two_subtitles.mkv, en.srt, fr.srt, en.vtt, fr.vtt ($secs s)"