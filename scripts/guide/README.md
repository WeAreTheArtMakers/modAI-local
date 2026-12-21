# Rebuild the macOS walkthrough

Edit the cue pairs in `guide.tsv` and the matching terminal scenes in `scene.html`. Each chapter title uses a vertical bar between languages. A tab separates each English sentence from its Turkish translation. There is one audio stream.

1. In a separate environment install Kokoro ONNX, ONNX Runtime, NumPy and SoundFile. Place the Kokoro `kokoro-v1.0.onnx` and `voices-v1.0.bin` files outside the repository. From that folder run `python /path/to/scripts/guide/speak.py /tmp/modai-guide`. It synthesizes US English with the af_heart voice and writes two matching WebVTT tracks.
2. In the repository environment install Playwright Chromium and FFmpeg. Run `python scripts/guide/render.py /tmp/modai-guide --preview` and inspect the numbered JPEGs.
3. Remove the preview flag to encode the MP4, copy the poster and subtitles into `site/`, and print the chapter array for `site/app.js`. Update the timing assertions in `tests/test_public_site.py` if the narration changes. Test both pages over HTTP in a browser with H.264 and AAC support.

The terminal scenes illustrate the commands. The cart example is fictional. The recovery result comes from the [5.5 experiments](../../docs/experiments/README.md).

## Mobile control

Use the same commands with `--mobile` on both scripts. The narrator also accepts the smaller `kokoro-v1.0.int8.onnx` file. Use a separate build directory. The mobile render needs Segno. It uses the packaged Studio panel with a fixed example, a text-only QR and no live connection. Check the English and Turkish tracks and the light-on-dark title contrast before deploying.

## MODAI 6.11 terminal repair

Use a verified Inflection folder from the [independent lab](../../docs/experiments/independent-lab.md). Run with the control enabled. Keep the logs, checkout, patch and both learning receipts together. Use a separate temporary build directory for the movie.

1. From the speech model directory, run `python /path/to/scripts/guide/speak.py /tmp/modai-repair --repair`. The English and Turkish cues are in `repair.tsv`.
2. At the repository root run `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python scripts/guide/render.py /tmp/modai-repair --repair /path/to/trial` with Playwright Chromium, Git, pytest and FFmpeg installed. Add `--preview` to check the twelve terminal frames before encoding.
3. The renderer requires the same verified patch across revisions and a zero-call recall. It reapplies that patch and runs pytest in another copy. It condenses events for playback and uses a portable Downloads path for the model. Check the video, poster and both VTT files in `site/` before publishing. No run directory belongs on the public site.

## SSD field guide

The 6.29 video uses English narration and paired English and Turkish cues in `ssd.tsv`. Run the narration and render commands above with `--ssd`. The diagram of resource pressure is illustrative. The timing cards represent the measured model, standalone CPU repeat and automatic reuse runs in [the experiment](../../docs/experiments/adaptive-solver.md). The website uses two WebVTT tracks and one English audio stream. Build the downloadable edition with both selectable subtitle tracks from the site folder.

```bash
ffmpeg -i ssd-en.mp4 -i ssd-en.vtt -i ssd-tr.vtt \
  -map 0:v -map 0:a -map 1 -map 2 -c:v copy -c:a copy -c:s mov_text \
  -metadata:s:a:0 language=eng -metadata:s:s:0 language=eng -metadata:s:s:1 language=tur \
  -disposition:s:0 0 -disposition:s:1 0 -movflags +faststart modai-ssd-en.mp4
```
