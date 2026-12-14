"""Render the narrated guide in a temporary directory using a Chromium browser."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

folder = Path(__file__).resolve().parent
build = Path(sys.argv[1]).resolve()
site = folder.parents[1] / "site"
data = json.loads((build / "timeline.json").read_text())
rows = data["rows"]
frames = build / "frames"
frames.mkdir(exist_ok=True)
files = []
with sync_playwright() as library:
    browser = library.chromium.launch()
    page = browser.new_page(viewport={"width": 1600, "height": 900})
    page.goto((folder / "scene.html").as_uri())
    for i, row in enumerate(rows):
        args = [i, 1, row["group"], row["step"]]
        result = page.evaluate("args => window.paint(...args)", args)
        if result["size"] != len(rows) or result["overflow"]:
            raise RuntimeError(f"Check scene {i}: {result}")
        page.screenshot(path=frames / f"{i}-10.jpg", quality=96)
    if "--preview" in sys.argv:
        sys.exit(0)
    for i, row in enumerate(rows):
        start, end = (round(25 * row[k]) for k in ("start", "end"))
        for j in range(11):
            path = frames / f"{i}-{j}.jpg"
            if j < 10:
                page.evaluate("args => window.paint(...args)", [i, j / 10, row["group"], row["step"]])
                page.screenshot(path=path, quality=96)
            ticks = 2 if j < 10 else end - start - 20
            assert ticks > 0
            files.extend([f"file 'frames/{path.name}'", f"duration {ticks/25:.2f}"])
    browser.close()
files.append(files[-2])
(build / "frames.txt").write_text("\n".join(files) + "\n")
subprocess.run(
    [
        "ffmpeg",
        "-nostdin",
        "-loglevel",
        "error",
        "-y",
        "-f",
        "concat",
        "-safe",
        "0",
        "-i",
        "frames.txt",
        "-i",
        "audio.wav",
        "-map",
        "0:v",
        "-map",
        "1:a",
        "-vf",
        "fps=25,format=yuv420p",
        "-c:v",
        "libx264",
        "-threads",
        "2",
        "-preset",
        "veryfast",
        "-crf",
        "17",
        "-g",
        "50",
        "-movflags",
        "+faststart",
        "-af",
        "loudnorm=I=-16:LRA=7:TP=-1.6",
        "-ar",
        "48000",
        "-c:a",
        "aac",
        "-b:a",
        "144k",
        "-shortest",
        "modai-en.mp4",
    ],
    cwd=build,
    check=True,
)
shutil.copyfile(frames / "0-10.jpg", site / "cover-en.jpg")
for name in ("modai-en.mp4", "en.vtt", "tr.vtt"):
    shutil.copyfile(build / name, site / name)
print("Update site/app.js with the synchronized chapter starts:")
print(json.dumps(data["groups"], ensure_ascii=False))
