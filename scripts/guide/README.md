# Rebuild the macOS walkthrough

Edit the cue pairs in `guide.tsv` and the matching terminal scenes in `scene.html`. Each chapter title uses a vertical bar between languages. A tab separates each English sentence from its Turkish translation. There is one audio stream.

1. In a separate environment install Kokoro ONNX, ONNX Runtime, NumPy and SoundFile. Place the Kokoro `kokoro-v1.0.onnx` and `voices-v1.0.bin` files outside the repository. From that folder run `python /path/to/scripts/guide/speak.py /tmp/modai-guide`. It synthesizes US English with the af_heart voice and writes two matching WebVTT tracks.
2. In the repository environment install Playwright Chromium and FFmpeg. Run `python scripts/guide/render.py /tmp/modai-guide --preview` and inspect the numbered JPEGs.
3. Remove the preview flag to encode the MP4, copy the poster and subtitles into `site/`, and print the chapter array for `site/app.js`. Update the timing assertions in `tests/test_public_site.py` if the narration changes. Test both pages over HTTP in a browser with H.264 and AAC support.

The terminal scenes illustrate the commands. The cart example is fictional. The recovery result comes from the [5.5 experiments](../../docs/experiments/README.md).

## Mobile control

Use the same commands with `--mobile` on both scripts. The narrator also accepts the smaller `kokoro-v1.0.int8.onnx` file. Use a separate build directory. The mobile render needs Segno. It uses the packaged Studio panel with a fixed example, a text-only QR and no live connection. Check the English and Turkish tracks and the light-on-dark title contrast before deploying.
