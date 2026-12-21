import json
import sys
import textwrap
from pathlib import Path
import numpy as np
import soundfile as sf
import onnxruntime as ort
from kokoro_onnx import Kokoro

folder = Path(sys.argv[1]).resolve()
folder.mkdir(parents=True, exist_ok=True)
# Keep the speech model on two CPU threads for predictable memory consumption.
opts = ort.SessionOptions()
opts.intra_op_num_threads = 2
opts.inter_op_num_threads = 1
model = "kokoro-v1.0.onnx" if Path("kokoro-v1.0.onnx").exists() else "kokoro-v1.0.int8.onnx"
session = ort.InferenceSession(model, sess_options=opts, providers=["CPUExecutionProvider"])
m = Kokoro.from_session(session, "voices-v1.0.bin")
rows = []
groups = []
audio = []


def time():
    return sum(map(len, audio)) / 24000.0


def silence(sec):
    audio.append(np.zeros(round(sec * 24000)))


def tc(t):
    ms = round(t * 1000)
    return f"{ms//3600000:02}:{ms//60000%60:02}:{ms//1000%60:02}.{ms%1000:03}"


cues = "ssd.tsv" if "--ssd" in sys.argv else "repair.tsv" if "--repair" in sys.argv else ("mobile.tsv" if "--mobile" in sys.argv else "guide.tsv")
for line in Path(__file__).with_name(cues).read_text().splitlines():
    if "\t" not in line:
        en, tr = line.split("|")
        groups.append([round(time(), 3), en, tr])
        step = 0
        continue
    en, tr = line.split("\t")
    begin = time()
    silence(0.36 if step == 0 else 0.15)
    words = (
        en.replace("MODAI", "Mod A I")
        .replace("Type modai,", "Type Mod A I,")
        .replace("Qwen", "Kwen").replace("M1 Pro", "M one Pro")
        .replace("SSD", "S S D").replace("CPU", "C P U").replace("GPU", "G P U")
        .replace("modai remote", "Mod A I remote")
        .replace("GGUF", "G G U F")
        .replace("macOS", "Mac O S")
        .replace("LM Studio", "L M Studio")
    )
    samples, sr = m.create(words, voice="af_heart", speed=1.01, lang="en-us")
    assert sr == 24000
    mask = np.where(abs(samples) > 0.002)[0]
    samples = samples[max(0, mask[0] - 1680) : mask[-1] + 2400]
    audio.append(samples)
    silence(0.36)
    rows.append(
        dict(
            group=len(groups) - 1,
            step=step,
            en=en.replace("I D", "ID"),
            tr=tr,
            start=round(begin, 3),
            end=round(time(), 3),
        )
    )
    step += 1
    print(len(rows), round(time(), 2), flush=True)
silence(0.65)
rows[-1]["end"] = round(time(), 3)
sf.write(folder / "audio.wav", np.concatenate(audio), 24000)
(folder / "timeline.json").write_text(
    json.dumps(dict(rows=rows, groups=groups), ensure_ascii=False, indent=1)
)
for lang in ["en", "tr"]:
    vtt = "WEBVTT\n\n"
    for row in rows:
        txt = row[lang]
        width = max(42, len(txt) // 2 + 7)
        lines = textwrap.wrap(txt, width, break_long_words=False, break_on_hyphens=False)
        vtt += tc(row["start"]) + " --> " + tc(row["end"] - 0.04) + "\n" + "\n".join(lines) + "\n\n"
    (folder / (lang + ".vtt")).write_text(vtt.rstrip() + "\n")
