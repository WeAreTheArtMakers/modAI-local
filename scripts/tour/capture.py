"""Drive the real `modai` terminal in a pseudo-terminal and record the emulated screen after each step.

Used by run_tour.py (a pre-release regression tour) and by the video pipelines, which animate the
recorded screens. Needs `pyte` (a VT100 emulator): python3 -m venv .tour && .tour/bin/pip install pyte

Each step: {"keys": "...", "type": true, "wait": "prompt" | seconds, "until": "text", "max": seconds, "label": "..."}.
`type` sends the keys one character at a time like a person typing. "prompt" waits until the command
prompt is back and the screen has been still for a moment. Full-screen menus use MODAI's alternate
screen; it is emulated, so a closed menu disappears as it does in a real terminal.
"""
from __future__ import annotations

import copy
import fcntl
import json
import os
import pty
import re
import select
import struct
import sys
import termios
import time

SPINNER = set("⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏")
ALT = re.compile(rb"\x1b\[\?(?:1049|1047|47)([hl])")
COMPLETE = re.compile(rb"\x1b\[[0-9;?]*[@-~]")


class Terminal:
    def __init__(self, command, cols=100, rows=30, env=None, cwd=None):
        try:
            import pyte
        except ImportError as exc:
            raise SystemExit("The tour needs pyte: python3 -m venv .tour && .tour/bin/pip install pyte") from exc
        self.cols, self.rows = cols, rows
        self.screen = pyte.Screen(cols, rows)
        self.stream = pyte.ByteStream(self.screen)
        self.saved, self.carry, self.last_byte = None, b"", time.time()
        self.pid, self.fd = pty.fork()
        if self.pid == 0:
            os.environ.update({"TERM": "xterm-256color", "MODAI_UPDATE_CHECK": "0", **(env or {})})
            if cwd:
                os.chdir(cwd)
            os.execvp(command[0], command)
        fcntl.ioctl(self.fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))

    def feed(self, data):
        data, self.carry = self.carry + data, b""
        tail = data.rfind(b"\x1b")
        if tail >= 0 and len(data) - tail < 8 and not COMPLETE.match(data[tail:]):
            data, self.carry = data[:tail], data[tail:]
        position = 0
        for match in ALT.finditer(data):
            self.stream.feed(data[position:match.start()])
            if match.group(1) == b"h":
                self.saved = (copy.deepcopy(self.screen.buffer), self.screen.cursor.x, self.screen.cursor.y)
                self.screen.erase_in_display(2)
                self.screen.cursor_position()
            elif self.saved:
                self.screen.buffer, (self.screen.cursor.x, self.screen.cursor.y) = self.saved[0], self.saved[1:]
                self.screen.dirty.update(range(self.screen.lines))
                self.saved = None
            position = match.end()
        self.stream.feed(data[position:])

    def pump(self, seconds):
        end = time.time() + seconds
        while time.time() < end:
            ready, _, _ = select.select([self.fd], [], [], 0.03)
            if ready:
                try:
                    chunk = os.read(self.fd, 65536)
                except OSError:
                    return False
                if not chunk:
                    return False
                self.feed(chunk)
                self.last_byte = time.time()
        return True

    def rows_(self):
        out = []
        for y in range(self.rows):
            line, runs, current = self.screen.buffer[y], [], None
            for x in range(self.cols):
                char = line[x]
                key = (char.fg, char.bold, char.reverse)
                if current and current[1:] == list(key):
                    current[0] += char.data
                else:
                    current = [char.data, *key]
                    runs.append(current)
            while runs and not runs[-1][0].strip() and not runs[-1][3]:
                runs.pop()
            out.append(runs)
        return out

    def text(self):
        return "\n".join(self.screen.display)

    def at_prompt(self):
        row = self.screen.display[self.screen.cursor.y].rstrip()
        return (row.startswith(("you ›", "sen ›")) or row.endswith("$")) and not (SPINNER & set(self.text()))

    def send(self, keys, typed=False):
        data = keys.encode("utf-8").decode("unicode_escape").encode("latin-1")
        if typed:
            for char in data.decode("utf-8"):
                os.write(self.fd, char.encode("utf-8"))
                self.pump(0.035)
        else:
            os.write(self.fd, data)

    def close(self):
        try:
            os.kill(self.pid, 9)
        except ProcessLookupError:
            pass


def capture(command, steps, *, env=None, cols=100, rows=30, out_path=None, on_step=None, cwd=None):
    """Run the steps and return [{label, keys, seconds, rows, cursor, text}], saving after each step."""
    terminal = Terminal(command, cols, rows, env, cwd)
    shots = [{"label": "start", "keys": "", "seconds": 0, "rows": (terminal.pump(7), terminal.rows_())[1],
              "cursor": [terminal.screen.cursor.x, terminal.screen.cursor.y], "text": terminal.text()}]
    try:
        for step in steps:
            started = time.time()
            terminal.send(step["keys"], step.get("type", False))
            wait, limit = step.get("wait", 2), step.get("max", 240)
            if step.get("until"):  # until this text is on screen and the screen is still
                terminal.pump(0.8)
                while time.time() - started < limit:
                    terminal.pump(0.4)
                    if step["until"] in terminal.text() and time.time() - terminal.last_byte > 0.8:
                        break
            elif wait == "prompt":
                terminal.pump(0.8)
                while time.time() - started < limit:
                    terminal.pump(0.4)
                    if terminal.at_prompt() and time.time() - terminal.last_byte > 1.2:
                        break
            else:
                terminal.pump(float(wait))
            shot = {"label": step["label"], "keys": step["keys"], "seconds": round(time.time() - started, 1),
                    "rows": terminal.rows_(), "cursor": [terminal.screen.cursor.x, terminal.screen.cursor.y],
                    "text": terminal.text()}
            shots.append(shot)
            if on_step:
                on_step(step, shot)
            if out_path:
                json.dump(shots, open(out_path, "w", encoding="utf-8"), ensure_ascii=False)
    finally:
        terminal.close()
    return shots


if __name__ == "__main__":  # capture.py WORKSPACE MODEL SCRIPT.json OUT.json [COMMAND …]
    workspace, model, script, out = sys.argv[1:5]
    command = sys.argv[5:] or ["modai"]
    capture([*command, "--workspace", workspace, "--model", model], json.load(open(script, encoding="utf-8")),
            env={"MOD_AGENT_LANGUAGE": "en"}, out_path=out,
            on_step=lambda step, shot: print(f"{step['label']:<28} {shot['seconds']:6.1f}s", flush=True))
