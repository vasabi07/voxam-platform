#!/usr/bin/env bash
# Turn a screen recording of a real exam into the landing-page hero video (5 Dec 2026).
#
#   marketing/scripts/hero_from_recording.sh <recording.mov> <workspace|clat> <start> <duration> [crop]
#
#   start, duration  where the loop is cut from, in seconds or hh:mm:ss (e.g. 00:01:12 14)
#   crop             optional ffmpeg crop w:h:x:y in the recording's pixels, to keep only the exam screen
#                    (e.g. 2400:1640:240:80). Without it the whole frame is used.
#
# Writes nextjs/public/hero/<product>-recording.mp4 and -poster.jpg, the files the hero reads with ?hero=recording
# (nextjs/components/site/HeroMedia.tsx): 1200 px wide like the Remotion replay, H.264, no audio (hero videos
# autoplay muted), index at the front so playback starts before the download ends.
#
# Recording tips: macOS Cmd+Shift+5, "Record Selected Portion" around the browser window, browser at about
# 1400x960. Take a short exam, answer one question out loud, let the examiner follow up. Turn on captions in
# your head: the hero is silent, so pick a stretch where the screen itself shows what is happening (question,
# selected option, "Examiner asked" strip, Speaking/Listening chip).
set -euo pipefail

in="${1:?recording file}"; product="${2:?workspace or clat}"; start="${3:?start}"; dur="${4:?duration}"; crop="${5:-}"
[[ "$product" == "workspace" || "$product" == "clat" ]] || { echo "product must be workspace or clat"; exit 1; }
root="$(cd "$(dirname "$0")/../.." && pwd)"
out="$root/nextjs/public/hero/$product-recording"
mkdir -p "$(dirname "$out")"

vf="scale=1200:-2:flags=lanczos,fps=30"
[[ -n "$crop" ]] && vf="crop=$crop,$vf"

ffmpeg -y -loglevel error -ss "$start" -t "$dur" -i "$in" -vf "$vf" -an \
  -c:v libx264 -preset slow -crf 26 -pix_fmt yuv420p -movflags +faststart "$out.mp4"
ffmpeg -y -loglevel error -ss 1 -i "$out.mp4" -frames:v 1 -q:v 4 "$out-poster.jpg"

ls -la "$out.mp4" "$out-poster.jpg"
echo "Preview: open the landing page with ?hero=recording"
