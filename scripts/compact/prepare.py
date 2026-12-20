"""Stage a built, single-slot Strata test engine outside the installation."""
import argparse
import json
from pathlib import Path
import shutil


def prepare(run, model, binary, resources, port=8080, dense_cache_mib=512):
    if type(dense_cache_mib) is not int or not 0 <= dense_cache_mib <= 2048 or dense_cache_mib % 4:
        raise ValueError("Dense cache must be 0..2048 MiB in multiples of 4")
    if type(port) is not int or not 1 <= port <= 65535:
        raise ValueError('Expected a loopback port from 1 to 65535')
    if not binary.is_file() or not (resources / "kernels").is_dir():
        raise ValueError("Provide the compiled window_probe and the q4_lite metal directory")
    template = Path(__file__).with_name("compact.json.in")
    data = json.loads(template.read_text())
    data['port'] = port
    data['env']['MODAI_DENSE_CACHE_MIB'] = str(dense_cache_mib)
    for key in ("exe", "cwd", "log"):
        data[key] = data[key].replace("@RUN@", str(run))
    data["args"] = [arg.replace("@MODEL@", str(model)) for arg in data["args"]]
    data["tokenizer"] = data["tokenizer"].replace("@MODEL@", str(model))
    for name in (data["args"][0], data["args"][3], Path(data["tokenizer"]) / "tokenizer.json",
                 model / "Qwen4-35B-A3B-Compact.strata"):
        if not Path(name).is_file():
            raise FileNotFoundError(str(name))
    run.mkdir(mode=0o700)
    stage = run / "staged"
    stage.mkdir()
    shutil.copytree(resources, stage / "metal")
    shutil.copy2(binary, stage / "strata")
    (run / "compact.json").write_text(json.dumps(data, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("run", "model", "binary", "resources"):
        parser.add_argument(name, type=lambda value: Path(value).resolve())
    parser.add_argument('--port', type=int, default=8080)
    parser.add_argument('--dense-cache-mib', type=int, default=512,
                        help='Maximum reclaimable dense cache in MiB (multiple of 4, 0 disables)')
    args = parser.parse_args()
    prepare(**vars(args))
