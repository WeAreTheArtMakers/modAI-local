"""Container entry point, never run in a developer workspace."""

import json
import os
import shutil
import subprocess as sp
import sys
import tarfile
from pathlib import Path


def trace_tests(tests):
    import runpy
    import linecache

    prefix = os.getcwd() + os.sep
    paths = {}
    hits = {}
    active = set()

    def observe(frame, event, arg):
        code = frame.f_code
        name = code.co_name
        if event == "call":
            file = code.co_filename
            if file not in paths:
                paths[file] = (
                    file[len(prefix) :]
                    if file.startswith(prefix) and file.endswith(".py")
                    else ""
                )
            path = paths[file]
            if not path:
                return
            if any(
                p.startswith("test") or p.endswith("_test.py")
                for p in path.lower().split("/")
            ):
                if name.startswith("test"):
                    active.add(id(frame))
                    return observe
                return
            if active and name != "<module>":
                return observe
        elif event == "return":
            active.discard(id(frame))
        elif event == "line" and active and id(frame) not in active:
            key = (paths[code.co_filename], frame.f_lineno, name)
            if len(hits) < 6000 or key in hits:
                hits[key] = hits.get(key, 0) + 1

    sys.argv = list(tests)
    sys.settrace(observe)
    try:
        runpy.run_module(tests[0], run_name="__main__")
    finally:
        sys.settrace(None)
        rows = []
        for (path, line, name), count in hits.items():
            text = linecache.getline(prefix + path, line).rstrip("\r\n")
            if text and len(text) <= 220:
                rows.append([path, line, name, count, text])
        print("\nMODAI_TRACE=" + json.dumps(rows), flush=True)


def run(stage, tests):
    with tarfile.open("/tree.tgz") as archive:
        if hasattr(tarfile, "data_filter"):
            archive.extractall("tree", filter="data")
        else:
            # Legacy Python 3.7 for TensorFlow 1. Only regular files inside
            # the fresh directory. Never restore links, special nodes or modes.
            for entry in archive:
                path = Path(entry.name)
                if path.is_absolute() or ".." in path.parts:
                    raise ValueError("Invalid archive path")
                if entry.isfile():
                    dest = Path("tree") / path
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    with archive.extractfile(entry) as src, dest.open("xb") as out:
                        shutil.copyfileobj(src, out)
    (root,) = Path("tree").iterdir()
    os.chdir(root)
    if stage in ("broken", "candidate", "discover"):
        sp.run(["git", "apply", "--reverse", "/bug.diff"], check=True)
    if stage == "candidate":
        candidate = json.loads(sys.argv[3])
        path = Path(candidate["path"])
        if (
            path.resolve() != Path.cwd() / path
            or path.suffix != ".py"
            or ".." in path.parts
            or path.is_absolute()
        ):
            raise ValueError("Unsafe candidate")
        lines = path.read_text().splitlines(keepends=True)
        line = candidate["line"] - 1
        if lines[line].rstrip("\r\n") != candidate["before"]:
            raise ValueError("Candidate line mismatch")
        lines[line] = candidate["after"] + "\n"
        path.write_text("".join(lines))
    os.environ.update(OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1")
    if stage == "build":
        if not Path("pandas/_libs").is_dir():
            raise ValueError("Expected a pandas source checkout")
        sp.run(
            [sys.executable, "setup.py", "build_ext", "--inplace", "-j", "1"],
            check=True,
            stdout=sys.stderr,
        )
        files = list(Path("pandas").rglob("*.so"))
        if not files:
            raise ValueError("No native artifacts")
        with tarfile.open(mode="w|", fileobj=sys.stdout.buffer) as out:
            for file in files:
                out.add(file, recursive=False)
        return
    if os.environ.get("MODAI_NATIVE_PANDAS") == "1":
        with tarfile.open("/native.tar") as native:
            for member in native:
                if (
                    not member.isfile()
                    or not member.name.startswith("pandas/")
                    or not member.name.endswith(".so")
                ):
                    raise ValueError("Invalid native artifact")
                native.extract(member, filter="data")
    if (
        os.environ.get("SETUPTOOLS_SCM_PRETEND_VERSION")
        and Path("black.py").is_file()
        and not Path("_black_version.py").exists()
    ):
        sp.run([sys.executable, "setup.py", "--version"], check=True)
    # Source from the upstream commit, native extensions from the lab wheels.
    for name, dest in (
        ("pandas", "pandas"),
        ("matplotlib", "lib/matplotlib"),
        ("spacy", "spacy"),
    ):
        wheel = Path("/usr/local/lib/python3.8/site-packages") / name
        if Path(dest).is_dir() and wheel.is_dir():
            for src in wheel.rglob("*.so"):
                target = Path(dest) / src.relative_to(wheel)
                target.parent.mkdir(exist_ok=True, parents=True)
                shutil.copyfile(src, target)
            if name == "matplotlib":
                shutil.copytree(
                    wheel / "mpl-data", Path(dest) / "mpl-data", dirs_exist_ok=True
                )
    os.environ.update(
        PYTHONPATH=".:lib:src:test",
        OPENBLAS_NUM_THREADS="1",
        OMP_NUM_THREADS="1",
        MPLBACKEND="Agg",
    )
    # Two encoding regressions require a non-UTF-8 default for open().
    if os.environ.get("MODAI_TEST_ASCII") == "1":
        os.environ.update(
            LC_ALL="C",
            PYTHONUTF8="0",
            PYTHONCOERCECLOCALE="0",
            PYTHONIOENCODING="utf-8",
        )
    command = [sys.executable, "-B", "-m", *tests]
    if stage == "discover":
        command = [sys.executable, "-B", "/runner.py", "trace", json.dumps(tests)]
    if os.environ.get("MODAI_LOOPBACK_HTTP") == "1":
        # Provide only the GET endpoint expected by the historical HTTP client.
        # No outbound network, redirects, files, forwarded requests or host port.
        from http.server import BaseHTTPRequestHandler, HTTPServer
        from threading import Thread

        class Fixture(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def do_GET(self):
                if self.path != "/get":
                    self.send_error(404)
                    return
                body = json.dumps({"headers": dict(self.headers)}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(body)

        with HTTPServer(("127.0.0.1", 80), Fixture) as http:
            Thread(target=http.serve_forever, daemon=True).start()
            try:
                sys.exit(sp.call(command))
            finally:
                http.shutdown()
    os.execv(sys.executable, command)


if __name__ == "__main__":
    if sys.argv[1] == "trace":
        trace_tests(json.loads(sys.argv[2]))
    else:
        run(sys.argv[1], json.loads(sys.argv[2]))
