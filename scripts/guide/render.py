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
ssd = "--ssd" in sys.argv
mobile = "--mobile" in sys.argv
repair = "--repair" in sys.argv
data = json.loads((build / "timeline.json").read_text())
rows = data["rows"]
frames = build / "frames"
frames.mkdir(exist_ok=True)
files = []
with sync_playwright() as library:
    browser = library.chromium.launch()
    page = browser.new_page(viewport={"width": 1600, "height": 900})
    page.goto((folder / ("ssd.html" if ssd else "repair.html" if repair else "mobile.html" if mobile else "scene.html")).as_uri())
    if repair:
        from repair import scenes
        page.evaluate("data => {window.session = data}", scenes(Path(sys.argv[sys.argv.index("--repair")+1]).resolve()))
    if mobile:
        import segno
        # Render the actual panel with fixture data. No network, URL or device credentials.
        html = (folder.parents[1] / "modai/orchestration/panel.html").read_text()
        html = html.replace("history.replaceState(null,'',location.pathname);", "")
        html = html.replace("\nconnect();", r"""
window.previewCart=()=>{
  patch='@@ -1,2 +1,2 @@\n def total(items):\n-    return sum(items[:1])\n+    return sum(items)';
  el('patch').hidden=el('modes').hidden=false;
  el('compare').textContent='Close';renderPatch('diff');
};""")
        qr = segno.make_qr("MODAI demonstration only. No invitation.")
        matrix = [list(r) for r in qr.matrix_iter(border=4)]
        page.evaluate("args => window.init(...args)", [html, matrix])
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
if ssd:
    shutil.copyfile(frames / "0-10.jpg", site / "ssd-cover.jpg")
    for src, dest in (("modai-en.mp4", "ssd-en.mp4"), ("en.vtt", "ssd-en.vtt"), ("tr.vtt", "ssd-tr.vtt")):
        shutil.copyfile(build / src, site / dest)
elif repair:
    shutil.copyfile(frames / "0-10.jpg", site / "repair-cover.jpg")
    for src, dest in (("modai-en.mp4", "repair-en.mp4"), ("en.vtt", "repair-en.vtt"), ("tr.vtt", "repair-tr.vtt")):
        shutil.copyfile(build / src, site / dest)
elif mobile:
    shutil.copyfile(frames / "0-10.jpg", site / "mobile-cover.jpg")
    for source, target in [("modai-en.mp4", "mobile-en.mp4"), ("en.vtt", "mobile-en.vtt"), ("tr.vtt", "mobile-tr.vtt")]:
        shutil.copyfile(build / source, site / target)
else:
    shutil.copyfile(frames / "0-10.jpg", site / "cover-en.jpg")
    for name in ("modai-en.mp4", "en.vtt", "tr.vtt"):
        shutil.copyfile(build / name, site / name)
    print("Update site/app.js with the synchronized chapter starts:")
    print(json.dumps(data["groups"], ensure_ascii=False))
