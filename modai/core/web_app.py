"""Build one offline web page in small saved stages with a local model, then try it in a browser."""
from __future__ import annotations

import hashlib
import json
from html.parser import HTMLParser
import os
from pathlib import Path
import re
import sys
import time

from modai.core.method import closest, verdict
from modai.quality.web_page import VOID, inspect
from tools.page_error import watch

CONTEXT = 8192
REPAIRS = 5
RESTARTS = 6  # in a row without new text; a restart that adds text starts the count again
STEPS = {"fill": 3, "choose": 3, "click": 2, "press": 3, "text": 3, "no_text": 3, "visible": 2, "hidden": 2,
         "drawn": 2, "brighter": 2, "darker": 2, "symmetric": 2, "bright_left": 2, "bright_right": 2,
         "download": 3, "reload": 1}
BASE = """:root{--bg:#f7f5f0;--card:#fff;--ink:#22252b;--soft:#646a73;--line:#e0dcd3;--accent:#a3472a;--on-accent:#fff}
@media(prefers-color-scheme:dark){:root{--bg:#16181c;--card:#20242a;--ink:#eceae5;--soft:#a5abb4;--line:#343941;--accent:#e58a68;--on-accent:#1b1210}}
*{box-sizing:border-box}[hidden]{display:none!important}html{scroll-behavior:smooth}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.6 system-ui,sans-serif;overflow-wrap:anywhere;overflow-x:clip}
body>:not(script){width:min(1080px,100% - 2rem);margin-inline:auto}header,footer{padding:1.25rem 0}main{padding-bottom:3rem}
h1,h2,h3{line-height:1.15;letter-spacing:-.015em}h1{font-size:clamp(1.9rem,5vw,3.2rem)}
a{color:var(--accent)}nav{display:flex;flex-wrap:wrap;gap:1rem}img,canvas,svg{max-width:100%}
button,input,select,textarea{font:inherit;color:inherit;background:var(--card);border:1px solid var(--line);border-radius:.6rem;padding:.55rem .8rem;max-width:100%}
button{cursor:pointer;font-weight:600;min-width:max-content;min-height:max-content}button[type=submit],.primary{background:var(--accent);border-color:var(--accent);color:var(--on-accent)}
:focus-visible{outline:3px solid var(--accent);outline-offset:2px}form{display:flex;flex-wrap:wrap;gap:.75rem;align-items:end}
label{display:grid;gap:.25rem;font-size:.9rem;color:var(--soft)}
.primary{display:inline-block;padding:.55rem .9rem;border-radius:.6rem;text-decoration:none;font-weight:600}
.card{background:var(--card);border:1px solid var(--line);border-radius:1rem;padding:1.1rem}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,240px),1fr));gap:1rem}
table{border-collapse:collapse;width:100%;display:block;overflow-x:auto}th,td{text-align:left;padding:.5rem .6rem;border-bottom:1px solid var(--line)}
.bleed{width:100vw!important;max-width:none!important;margin-inline:calc(50% - 50vw)!important}ul,ol{padding-left:1.2rem}@media(prefers-reduced-motion:reduce){*{animation:none!important;transition:none!important}}"""


def load(workspace, name):
    """Read a task file. Element ids and browser steps are the acceptance, not the model's opinion."""
    if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_-]*\.json", name):
        raise ValueError("Use a simple file name such as web.json")
    path = workspace / name
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"{name} is missing. See docs/experiments/ssd646.md for an example")
    if path.stat().st_size > 32_000:
        raise ValueError(f"{name} is larger than 32 KB")
    spec = json.loads(path.read_text(encoding="utf-8"))
    return validate(spec)


def check_steps(check, elements):
    if not isinstance(check, dict) or set(check) != {"name", "steps"} or not isinstance(check["name"], str):
        raise ValueError("Each check needs a name and steps")
    if not isinstance(check["steps"], list) or not 0 < len(check["steps"]) <= 40:
        raise ValueError(f"{check['name']}: use 1 to 40 steps")
    measured = set()
    for step in check["steps"]:
        if (not isinstance(step, list) or not step or STEPS.get(step[0]) != len(step)
                or not all(isinstance(v, str) for v in step)):
            raise ValueError(f"{check['name']}: invalid step {json.dumps(step)[:100]}")
        if len(step) > 1 and step[1] not in elements:
            raise ValueError(f"{check['name']}: {step[1]!r} is not listed in elements")
        if step[0] in ("brighter", "darker") and step[1] not in measured:
            raise ValueError(f"{check['name']}: {step[0]} compares with an earlier step. Put drawn {step[1]} before it")
        if step[0] in ("drawn", "brighter", "darker"):
            measured.add(step[1])


def validate(spec):
    if not isinstance(spec, dict) or spec.get("kind") != "web":
        raise ValueError('The task file needs "kind": "web"')
    if set(spec) - {"kind", "target", "task", "design", "elements", "checks"}:
        raise ValueError("Use only kind, target, task, design, elements and checks")
    if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_-]*\.html", str(spec.get("target", ""))):
        raise ValueError("target must be an HTML file name such as index.html")
    task, elements, checks = spec.get("task"), spec.get("elements", {}), spec.get("checks", [])
    if not isinstance(task, str) or not 10 <= len(task) <= 2000:
        raise ValueError("Describe the task in 10 to 2000 characters")
    if not isinstance(spec.get("design", ""), str) or len(spec.get("design", "")) > 1200:
        raise ValueError("Describe the design in up to 1200 characters")
    if (not isinstance(elements, dict) or len(elements) > 40 or not all(
            re.fullmatch(r"[A-Za-z][\w-]{0,40}", k) and isinstance(v, str) and len(v) <= 200 for k, v in elements.items())):
        raise ValueError("elements maps up to 40 ids to short descriptions")
    if not isinstance(checks, list) or len(checks) > 20:
        raise ValueError("Use up to 20 checks")
    for check in checks:
        check_steps(check, elements)
    return dict(spec, elements=elements, checks=checks)


LIGHTS = ("brighter", "darker", "symmetric", "bright_left", "bright_right")
PASSIVE = {"text", "no_text", "visible", "hidden"}


def opening(spec):
    """Checks on the untouched page. They describe the HTML, not the script."""
    rows = []
    for check in spec["checks"]:
        for step in check["steps"]:
            if step[0] not in PASSIVE:
                break
            rows.append(" ".join([step[0], "#" + step[1], *(json.dumps(v, ensure_ascii=False) for v in step[2:])]))
    return list(dict.fromkeys(rows))


# Prompts ----------------------------------------------------------------
def brief(spec):
    ids = "\n".join(f"- {k}: {v}" for k, v in spec["elements"].items())
    return spec["task"] + (f"\n\nRequired element ids:\n{ids}" if ids else "")


PLAIN = dict(
    fill='type "{1}" into #{0}', choose='choose "{1}" in #{0}', click="click #{0}",
    press='click the button "{1}" inside #{0}', text='#{0} must now contain exactly this text: "{1}"',
    no_text='#{0} must no longer contain "{1}"', visible="#{0} must be visible", hidden="#{0} must be hidden",
    drawn="the canvas #{0} must show a drawing", brighter="the drawing in #{0} must now have a larger bright area than before",
    darker="the drawing in #{0} must now have a smaller bright area than before",
    symmetric="the left and right half of the drawing in #{0} must mirror each other",
    bright_left="the left half of the drawing in #{0} must be brighter than the right half",
    bright_right="the right half of the drawing in #{0} must be brighter than the left half", download='click #{0}; it must save a file that contains "{1}"',
    reload="reload the page")


def plain(check):
    """A check as sentences. The short form of a step reads like a list of words to a small model."""
    return "; ".join(PLAIN[step[0]].format(*step[1:]) for step in check["steps"])


def markup_prompt(spec, problems=()):
    text = (brief(spec) + "\n\nWrite only the HTML that goes inside <body>: header, main and footer. "
            "Real, specific text. No <style>, no <script>, no style or on... attributes, no external files. "
            "Give every element the script needs an id. Label every input. "
            "Available classes: card, grid, primary, and bleed for a section as wide as the window. Leave lists that the script fills empty.")
    if spec.get("design"):
        text += ("\n\nDesign: " + spec["design"] + "\nStructure the HTML for this design. Use inline SVG for small "
                 "illustrations. Do not describe the design in the visible text.")
    if shown := opening(spec):
        text += "\n\nBefore any click, the page must already satisfy:\n- " + "\n- ".join(shown)
    if problems:
        text += "\n\nYour previous version had these problems:\n- " + "\n- ".join(problems)
    return text


def style_prompt(spec, markup, script=""):
    wish = "\n\nDesign: " + spec["design"] if spec.get("design") else ""
    if len(script) >= 6000:
        script = builders(script)
    made = "\n\nThe script that adds elements:\n" + script if script else ""
    return ("Task: " + spec["task"] + "\n\nHTML:\n" + markup + made + wish + "\n\nWrite only extra CSS for this page, at most 60 short "
            "rules. Base styles for body, buttons, inputs, forms, tables, .card and .grid already exist. Use the variables "
            "--bg, --card, --ink, --soft, --line, --accent, --on-accent for every color. The class bleed already makes a section as wide as the window. Make a distinct, polished "
            "layout. Rules for phones go inside @media (max-width: 640px). Buttons show words, so never give them a fixed width or height. No @import, no url().")


def polish_prompt(spec, markup, style, script=""):
    made = builders(script)
    return ("Design: " + spec["design"] + "\n\nHTML:\n" + markup
            + ("\n\nThe script that adds elements:\n" + made if made else "") + "\n\nCurrent CSS:\n" + style
            + "\n\nThe class bleed already makes a section as wide as the window. Improve this page like an art director. Write only additional CSS, at most 45 rules: hierarchy and "
            "spacing, depth, the signature visual of the design, hover and focus states, one restrained entrance "
            "animation, and rules for phones inside @media (max-width: 640px). Keep strong text contrast. Content must be visible without the "
            "animation. No @import, no url().")


# Small functions that every page needs. The model calls them, so it neither spends tokens on them nor gets them wrong.
# Only the ones a script uses, and does not define itself, are written into the page.
HELPERS = {
    "storedValue": ("storedValue(key, fallback): the saved value, or fallback", """function storedValue(key, fallback) {
  try {
    const text = localStorage.getItem(key);
    return text === null ? fallback : JSON.parse(text);
  } catch (error) {
    return fallback;
  }
}"""),
    "storeValue": ("storeValue(key, value): keeps any value after a reload", """function storeValue(key, value) {
  localStorage.setItem(key, JSON.stringify(value));
}"""),
    "downloadFile": ("downloadFile(name, text): saves a text file", """function downloadFile(name, text) {
  const link = document.createElement('a');
  link.href = URL.createObjectURL(new Blob([text]));
  link.download = name;
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}"""),
    "dayKey": ("dayKey(offset): the local date as 'YYYY-MM-DD', 0 is today, -1 is yesterday", """function dayKey(offset = 0) {
  const day = new Date();
  day.setDate(day.getDate() + offset);
  return [day.getFullYear(), day.getMonth() + 1, day.getDate()].map(n => String(n).padStart(2, '0')).join('-');
}"""),
    "fitCanvas": ("fitCanvas(canvas, draw): sizes the canvas to its box, clears it and calls draw(context, width, height), again "
                  "after every resize. Returns a function that draws again after the data changed", """function fitCanvas(canvas, draw) {
  function again() {
    const width = Math.max(1, Math.round(canvas.clientWidth));
    const height = Math.max(1, Math.round(canvas.clientHeight));
    if (canvas.width !== width) canvas.width = width;
    if (canvas.height !== height) canvas.height = height;
    const context = canvas.getContext('2d');
    context.setTransform(1, 0, 0, 1, 0, 0);
    context.clearRect(0, 0, width, height);
    context.save();
    draw(context, width, height);
    context.restore();
  }
  if (canvas.again) removeEventListener('resize', canvas.again);
  canvas.again = again;
  addEventListener('resize', again);
  again();
  return again;
}"""),
}


def helpers(script):
    """The ready functions this script calls without defining them."""
    code = [body for name, (_, body) in HELPERS.items() if re.search(rf"\b{name}\s*\(", script)
            and not re.search(rf"\bfunction\s+{name}\b|\b(?:const|let|var)\s+{name}\b", script)]
    return "<script>\n" + "\n".join(code) + "\n</script>\n" if code else ""


def tools(spec, script=None):
    """Name the ready functions that fit the task, or the ones a finished script already uses."""
    if script is None:
        steps = {step[0] for check in spec["checks"] for step in check["steps"]}
        words = (spec["task"] + " " + " ".join(spec["elements"].values())).lower()
        wanted = {"storedValue": "reload" in steps or "localstorage" in words or "save" in words, "downloadFile": "download" in steps or "export" in words,
                  "fitCanvas": bool({"drawn", *LIGHTS} & steps) or "canvas" in words,
                  "dayKey": any(w in words for w in ("today", "streak", "daily", "calendar", "days"))}
        wanted["storeValue"] = wanted["storedValue"]
    else:
        ready = helpers(script)
        wanted = {name: f"function {name}(" in ready for name in HELPERS}
    rows = [text for name, (text, _) in HELPERS.items() if wanted[name]]
    return "\n\nThese functions already exist. Call them, do not write them again:\n- " + "\n- ".join(rows) if rows else ""


def script_prompt(spec, markup):
    checks = "\n".join(f"- {c['name']}: {plain(c)}" for c in spec["checks"])
    return (brief(spec) + ("\n\nDesign: " + spec["design"] if spec.get("design") else "") + "\n\nHTML:\n" + markup
            + ("\n\nThe page will be tried with these steps:\n" + checks if checks else "")
            + tools(spec) + "\n\nWrite only the JavaScript for this page. Plain browser JavaScript, no libraries, no network. "
            "Use named top-level function declarations that start at column 0, and addEventListener. The script runs after "
            "the HTML is parsed. Use textContent for user text. Elements are shown and hidden with the hidden "
            "attribute. " + ("" if "fitCanvas(" in tools(spec) else "Set the size of each canvas from its clientWidth and clientHeight, also on resize, and draw it again right after that, because a new size clears it. ") + "Buttons created by the script need visible text. Keep it compact, without comments.")


def mend_note(script, problem):
    """Show the script with its broken line. Unchanged lines are copied quickly, so this is much faster than a new script."""
    lines = script.splitlines()
    at = re.search(r"line (\d+)", problem)
    # The parser counts its own two lines, the line after <script> and the ready functions in front.
    ready = helpers(script).removeprefix("<script>").removesuffix("</script>\n")
    at = int(at[1]) - 3 - (ready.count("\n") + 1 if ready else 0) if at else 0
    shown = f" The parser stopped near this line, the cause can be a few lines above it:\n{lines[at - 1].strip()}" if 0 < at <= len(lines) else ""
    return ("\n\nThis version does not parse:\n" + script + "\n\nError: " + re.sub(r", line \d+", "", problem).rstrip(".") + "." + shown
            + "\n\nReturn the whole script again with this error corrected and everything else unchanged. Return only JavaScript, no HTML.")


def repair_prompt(spec, markup, script, problems, tried=""):
    if tried:
        problems = [*problems, "This earlier change did not solve it, so the cause is elsewhere:\n" + tried[:1500]]
    return (brief(spec) + "\n\nHTML:\n" + markup + tools(spec, script) + "\n\nJavaScript:\n" + script + "\n\nProblems found:\n- "
            + "\n- ".join(problems) + "\n\nFind the cause. Return only the complete corrected top-level functions or addEventListener "
            "statements, and new functions if needed. Do not repeat unchanged code. No explanation.")


PAINT = re.compile(r"\.(fillRect|strokeRect|roundRect|arc|ellipse|lineTo|quadraticCurveTo|bezierCurveTo|putImageData|drawImage|clip|fill|stroke)\(")


def core(problem):
    """The problem without the measured numbers, which change with every attempt."""
    return problem.split("\nMeasured", 1)[0]


def subject(problem):
    """What a problem is about: the check, or the drawing. The failing step may move while the cause stays."""
    found = re.match(r"(?:Check|Content) '([^']+)'", problem) or re.search(r"drawing in (#[\w-]+)", problem)
    return found[1] if found else core(problem)[:60]


def suspects(script, problem):
    """Functions that work on the element of the failed step, and for a drawing the helpers that paint for them."""
    found = re.search(r"step \d+ \(\w+ ([\w-]+)", problem) or re.search(r"#([\w-]+)", problem)
    if not found:
        return []
    all_blocks = blocks(script)
    code = {name: script[a:b] for name, (a, b) in all_blocks.items() if "addEventListener" not in name}
    named = [n for n, text in code.items() if re.search(r"['\"`#]" + re.escape(found[1]) + r"['\"`]", text)]
    if "canvas" in problem or "drawing" in problem or any(f"({k} " in problem for k in LIGHTS):
        # One function may fill the page and only call the one that draws.
        named += [n for n, text in code.items() if n not in named and PAINT.search(text)
                  and any(re.search(r"\b" + re.escape(n) + r"\s*\(", code[m]) for m in named)]
        named = [n for n in named if PAINT.search(code[n])]
    return named


def renewal_prompt(spec, markup, script, problems, names, attempts):
    """Ask for another method. The failed code is not shown, because a small model copies what it sees."""
    methods = []
    for name in names:
        a, b = blocks(script)[name]
        text, places = script[a:b], blocks(script)[name]
        methods += [m for m in PAINT.findall(text)]
        head = text[:text.index("{", closing(text, text.index("(")))]
        script = script[:places[0]] + head + "{\n  // missing, write it\n}" + script[places[1]:]
    drawing = bool(methods)
    return (brief(spec) + "\n\nHTML:\n" + markup + "\n\nJavaScript:\n" + script + "\n\nThe code of " + ", ".join(names)
            + f" is missing. {attempts} earlier versions failed, also with other signs and directions, so their method was wrong"
            + (" (" + ", ".join(dict.fromkeys(methods)) + ")" if drawing else "") + ". The last one had these problems:\n- "
            + "\n- ".join(problems) + "\n\nWrite " + ", ".join(names) + " again from the beginning with a different and simpler method. "
            + ("Do not combine arcs to make a curved shape. Go through the rows y of the shape, compute the left and the right edge of "
               "the filled part of each row with a formula, and draw that row with fillRect. " if {"arc", "ellipse"} & set(methods) else "")
            + "Begin with a comment of at most three lines: the formula, and its result for each tested input. Check that these results "
            "fit the steps. The function must also do everything else that the page needs from it, like texts and events. Return only the "
            "complete functions.")


def content_prompt(spec, element, problem):
    return (spec["task"] + "\n\nThis part of the HTML is wrong:\n" + element + "\n\nProblem: " + problem
            + "\n\nReturn only this element, complete and corrected in the HTML itself. Keep its id, the other ids and "
            "the correct text. No script, no style, no explanation.")


# Text handling ----------------------------------------------------------
def unfence(text):
    """Keep the code of a reply. A small model often adds fences although asked not to."""
    blocks = re.findall(r"^```[\w-]*\s*\n(.*?)(?:^```\s*$|\Z)", text, re.S | re.M)
    return ("\n".join(blocks) if blocks else text).strip()


def clean_markup(text):
    text = unfence(text)
    if found := re.search(r"<body[^>]*>(.*?)(?:</body>|\Z)", text, re.S | re.I):
        text = found[1]
    text = re.sub(r"<(script|style)\b.*?(?:</\1\s*>|\Z)", "", text, flags=re.S | re.I)
    return re.sub(r"</?(?:html|head|body|!doctype)[^>]*>", "", text, flags=re.I).strip()


def clean_style(text):
    text = re.sub(r"</?style[^>]*>", "", unfence(text), flags=re.I)
    text = re.sub(r"@import[^;]*;|url\([^)]*\)", "", text).replace("</", "")
    # Drop an unfinished last rule instead of breaking the page.
    depth = end = 0
    rules = []
    for i, c in enumerate(text):
        depth += (c == "{") - (c == "}")
        if depth < 0:
            break
        if c == "}" and not depth:
            rules.append(text[end:i + 1])
            end = i + 1
    # A model can repeat one rule until its limit. Only the last copy has an effect.
    last = {" ".join(rule.split()): i for i, rule in enumerate(rules)}
    return "".join(rule for i, rule in enumerate(rules) if last[" ".join(rule.split())] == i).strip()


def clean_script(text):
    text = unfence(text)
    # Some replies hold the whole page. Only what is inside the script tags is code.
    if inside := re.findall(r"<script\b[^>]*>(.*?)(?:</script\s*>|\Z)", text, re.S | re.I):
        text = "\n".join(inside)
    elif re.search(r"</script\s*>\s*<", text, re.I):
        text = re.split(r"</script\s*>", text, maxsplit=1, flags=re.I)[0]
    return re.sub(r"</?script[^>]*>", "", text, flags=re.I).strip()


FUNCTION = re.compile(r"^(?:async )?function\s*\*?\s*([\w$]+)\s*\(", re.M)
LISTENER = re.compile(r"^([\w$][^\n;{}]*?\.addEventListener\(\s*['\"]\w+['\"])\s*,", re.M)
TOKEN = re.compile(r"""//[^\n]*|/\*.*?\*/|"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'|`(?:\\.|[^`\\])*`|[\w$]+|[{}()\[\]/]|[^\s]""", re.S)
REGEX = re.compile(r"/(?:\\.|\[(?:\\.|[^\]\\\n])*\]|[^/\\\[\n])+/\w*")
PAIRS = {"{": "}", "(": ")", "[": "]"}


def builders(script):
    """The functions that create elements. The static HTML does not show what they add."""
    return "\n\n".join(script[a:b] for a, b in blocks(script).values()
                       if re.search(r"createElement|innerHTML|insertAdjacentHTML", script[a:b]))[:5000]


def closing(script, at):
    """Position after the bracket that closes the one at this position, or None.

    Strings, comments and regular expressions may hold brackets of their own."""
    waiting, before = [], ""
    while found := TOKEN.search(script, at):
        token, at = found[0], found.end()
        if token == "/" and not re.fullmatch(r"[\w$]+|[)\]}]", before) or token == "/" and before in ("return", "typeof", "case"):
            if literal := REGEX.match(script, found.start()):
                at = literal.end()
        elif token in PAIRS:
            waiting.append(PAIRS[token])
        elif token in ")]}":
            if not waiting or waiting.pop() != token:
                return None
            if not waiting:
                return at
        before = token
    return None


def blocks(script):
    """Start and end of top-level functions and event listeners, by function name or by element and event."""
    found = {}
    for m in FUNCTION.finditer(script):
        if any(a < m.start() < b for a, b in found.values()):
            continue
        # Parameters first, then the body. The body may share one line with them.
        after = closing(script, m.end() - 1)
        body = script.find("{", after) if after else -1
        if body >= 0 and not script[after:body].strip() and (end := closing(script, body)):
            found[m[1]] = (m.start(), end)
    for m in LISTENER.finditer(script):
        end = closing(script, m.start() + m[1].rindex("("))
        if end and not any(a < m.start() < b for a, b in found.values()):
            end += script[end:end + 1] == ";"
            found.setdefault(re.sub(r"\s+", "", m[1]).replace('"', "'"), (m.start(), end))
    return found


def splice(script, reply):
    """Replace whole blocks. Return None if the reply holds none."""
    reply = clean_script(reply)
    changes = {name: reply[a:b] for name, (a, b) in blocks(reply).items()}
    if not changes:
        return None
    for name, code in changes.items():
        old = blocks(script).get(name)
        if old:
            script = script[:old[0]] + code + script[old[1]:]
        else:
            script = script + "\n\n" + code if "addEventListener" in name else code + "\n\n" + script
    return script


def scoped_rules(style):
    """CSS rules in order, each with the @media block around it, and where they start."""
    found, around, start = [], [], 0
    for m in re.finditer(r"[{}]", style):
        if m[0] == "{":
            around.append((" ".join(style[start:m.start()].split()), start))
        elif around:
            name, at = around.pop()
            if not name.startswith("@"):
                found.append(((*[n for n, _ in around], name, " ".join(style[start:m.start()].split())), at))
        start = m.end()
    return found


def twice(script):
    """Top-level functions that are written again. The later one replaces the first, so a page never needs both."""
    depth, at, seen, again = 0, 0, {}, []
    for m in FUNCTION.finditer(script):
        depth += sum((t in "{([") - (t in "})]") for t in TOKEN.findall(script, at, m.start()) if len(t) == 1)
        at = m.start()
        if not depth:
            again += [m] * (m[1] in seen)
            seen.setdefault(m[1], m.start())
    return seen, again


def finished(stage, text):
    """Stop a reply that has nothing more to give. Returns the useful text and the reason, or None.

    A model that repeats itself fills the whole limit. At 5 tokens per second that costs over ten minutes.
    Real pages repeat short pieces too, so only about 300 repeated tokens count."""
    if stage in ("script", "repair", "change"):
        end = re.search(r"</script\s*>", text, re.I)
        if end and len(clean_script(text[:end.end()])) >= 40:
            return text[:end.end()], "stop"
    if fence := re.match(r"\s*```[\w-]*\n.*?^```\s*$", text, re.S | re.M):
        return fence[0], "stop"
    for size in range(24, min(600, len(text) // 3) + 1):
        times = max(3, -(-1200 // size))
        unit = text[-size:]
        if text[-2 * size:-size] == unit and text.endswith(unit * times):
            while text.endswith(unit * 2):
                text = text[:-size]
            return text, "loop"
    if len(tail := "".join(text[-1600:].split())) >= 300 and len(set(tail[-300:])) <= 5:
        return text[:-1200].rstrip(), "loop"  # only brackets and signs
    if stage in ("style", "polish"):
        rules = scoped_rules(text)
        keys = [k for k, _ in rules]
        if len(rules) >= 20 and set(keys[-10:]) <= set(keys[:-10]):
            return text[:rules[-10][1]], "loop"
        if len(rules) >= 60 and len({re.sub(r"[\d.]+", "#", " ".join(k)) for k in keys[-40:]}) <= 2:
            return text, "loop"  # .star:nth-child(137) and so on
    if stage == "script":
        seen, again = twice(text)
        if len(again) >= 2:  # the model starts its script over
            before, copy = text[:seen[again[0][1]]].splitlines(), text[:again[0].start()].splitlines()
            while before and copy and before[-1] == copy[-1]:  # the lines above the function were repeated too
                before.pop(), copy.pop()
            return "\n".join(copy).rstrip(), "loop"
    return None


class Finder(HTMLParser):
    """Source range of the element with one id."""

    def __init__(self, source, wanted):
        super().__init__()
        self.lines = [0]
        for line in source.splitlines(keepends=True):
            self.lines.append(self.lines[-1] + len(line))
        self.source, self.wanted, self.tag, self.depth, self.range = source, wanted, None, 0, None
        self.feed(source)

    def at(self):
        line, column = self.getpos()
        return self.lines[line - 1] + column

    def handle_starttag(self, tag, attrs):
        if self.range is None and self.tag is None and dict(attrs).get("id") == self.wanted:
            self.tag, self.start = tag, self.at()
            if tag in VOID:
                self.range = (self.start, self.start + len(self.get_starttag_text()))
        if tag == self.tag and self.range is None:
            self.depth += 1

    def handle_endtag(self, tag):
        if tag == self.tag and self.range is None:
            self.depth -= 1
            if not self.depth:
                self.range = (self.start, self.source.index(">", self.at()) + 1)


def element(markup, name):
    found = Finder(markup, name).range
    return markup[slice(*found)] if found else None


def replace_element(markup, name, reply):
    """Swap one element. Refuse a reply that loses it or any id inside it."""
    old, new = element(markup, name), element(clean_markup(reply), name)
    if not old or not new or not set(inspect(old)[0].ids) <= set(inspect(new)[0].ids):
        return None
    return markup.replace(old, new, 1)


def assemble(spec, parts):
    heading = re.search(r"<h1[^>]*>(.*?)</h1>", parts["markup"], re.S | re.I)
    title = re.sub(r"<[^>]+>|\s+", " ", heading[1]).strip() if heading else Path(spec["target"]).stem
    script = re.sub(r"</(?=script)", r"<\\/", parts.get("script", ""), flags=re.I)
    return ('<!DOCTYPE html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
            '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
            f"<title>{title[:80]}</title>\n<style>\n{BASE}\n{parts.get('style', '')}\n</style>\n</head>\n<body>\n"
            f"{parts['markup']}\n{helpers(script)}<script>\n{script}\n</script>\n</body>\n</html>\n")


# Browser ----------------------------------------------------------------
# Mean light of a canvas on black, the share of light that differs from its mirror image, and how much more light is on the right.
LIGHT = """e=>{const n=96,c=document.createElement('canvas');c.width=c.height=n;const x=c.getContext('2d');x.fillStyle='#000';
x.fillRect(0,0,n,n);if(e.width&&e.height)x.drawImage(e,0,0,n,n);const d=x.getImageData(0,0,n,n).data,l=[];let sum=0,off=0,right=0;
for(let i=0;i<n*n;i++)sum+=l[i]=(.2126*d[4*i]+.7152*d[4*i+1]+.0722*d[4*i+2])/255;
for(let y=0;y<n;y++)for(let i=0;i<n;i++){off+=Math.abs(l[y*n+i]-l[y*n+n-1-i]);right+=i<n/2?-l[y*n+i]:l[y*n+i]}return [sum/n/n,sum?off/2/sum:0,sum?right/sum:0]}"""


def act(page, step):
    """Run one contract step. Raise AssertionError with a plain description."""
    from playwright.sync_api import Error
    kind, *rest = step
    if kind == "reload":
        page.reload()
        return
    item = page.locator(f"[id='{rest[0]}']")
    try:
        if kind == "fill":
            item.fill(rest[1])
        elif kind == "choose":
            item.select_option(rest[1])
        elif kind == "click":
            item.click()
        elif kind == "press":
            item.get_by_role("button", name=rest[1]).first.click()
        elif kind == "download":
            with page.expect_download() as saved:
                item.click()
            body = Path(saved.value.path()).read_text(errors="replace")
            assert rest[1] in body, f"the file from #{rest[0]} does not contain {rest[1]!r}. It contains {body[:200]!r}"
        else:
            deadline = time.monotonic() + 1.5
            while True:
                if kind == "drawn":
                    good = item.evaluate("e=>{const b=document.createElement('canvas');b.width=e.width;b.height=e.height;"
                                         "return e.width>0&&e.toDataURL()!==b.toDataURL()}")
                elif kind in ("brighter", "darker"):
                    now, was = item.evaluate(LIGHT)[0], page.light.get(rest[0], 0)
                    good = now > was * 1.03 + 0.002 if kind == "brighter" else now < was * 0.97 - 0.002
                elif kind == "symmetric":
                    good = item.evaluate(LIGHT)[1] < 0.12
                elif kind in ("bright_left", "bright_right"):
                    good = item.evaluate(LIGHT)[2] * (1 if kind == "bright_right" else -1) > 0.05
                elif kind in ("visible", "hidden"):
                    good = item.is_visible() == (kind == "visible")
                else:
                    seen = item.evaluate("e=>'value' in e&&e.tagName!=='LI'&&e.tagName!=='BUTTON'?e.value:e.innerText")
                    good = (rest[1].casefold() in seen.casefold()) == (kind == "text")
                if good or time.monotonic() > deadline:
                    break
                page.wait_for_timeout(100)
            if good and kind in ("drawn", "brighter", "darker"):
                page.light = {**getattr(page, "light", {}), rest[0]: item.evaluate(LIGHT)[0]}
            if not good:
                shown = f". It shows {seen[:160]!r}" if kind in ("text", "no_text") else ""
                wanted = {"text": "should contain", "no_text": "should not contain", "visible": "should be visible",
                          "hidden": "should be hidden", "drawn": "canvas is still empty",
                          "brighter": "should have a larger bright area than at the step before",
                          "darker": "should have a smaller bright area than at the step before",
                          "symmetric": "should look the same when it is mirrored left to right",
                          "bright_left": "should be brighter in its left half than in its right half",
                          "bright_right": "should be brighter in its right half than in its left half"}[kind]
                raise AssertionError(f"#{rest[0]} {wanted} {rest[1] if len(rest) > 1 else ''}".strip() + shown)
    except Error as exc:
        raise AssertionError(f"could not {kind} #{' '.join(rest)}: {str(exc).splitlines()[0][:160]}") from None


def measured(page, steps):
    """The brightness after every input of a check, also after the first failure. One number shows no direction."""
    from playwright.sync_api import Error
    seen, before, last = [], None, "at the start"
    try:
        page.reload()
        for step in steps:
            if step[0] in ("fill", "choose", "click", "press", "reload"):
                act(page, step)
                last = " ".join(step)
            elif step[0] in ("drawn", *LIGHTS):
                page.wait_for_timeout(150)
                light, uneven, side = page.locator(f"[id='{step[1]}']").evaluate(LIGHT)
                note = ""
                if step[0] in ("brighter", "darker") and before is not None:
                    note = f", must be {'more' if step[0] == 'brighter' else 'less'} than {before:.1%}"
                elif step[0] == "symmetric":
                    note = f", left and right differ by {uneven:.0%}, must be below 12%"
                elif step[0] in ("bright_left", "bright_right"):
                    note = f", {(1 + side) / 2:.0%} of the light is in the right half, must be {'more' if step[0] == 'bright_right' else 'less'} than half"
                seen.append(f"{last}: {light:.1%}{note}")
                before = light
    except (AssertionError, Error):
        pass
    return "\nMeasured mean brightness of the whole canvas (0% is black): " + "; ".join(seen) if seen else ""


CLIPPED = """()=>[...document.querySelectorAll('button')].filter(e=>e.offsetParent&&
(e.scrollWidth>e.clientWidth+2||e.scrollHeight>e.clientHeight+2)).map(e=>e.innerText.trim().slice(0,30))[0]"""

SQUEEZED = """()=>[...document.querySelectorAll('body *')].filter(e=>e.offsetParent&&!e.closest('svg')&&
[...e.childNodes].some(n=>n.nodeType===3&&n.textContent.trim().length>=6)).filter(e=>{const r=e.getBoundingClientRect(),
s=getComputedStyle(e),line=parseFloat(s.lineHeight)||parseFloat(s.fontSize)*1.4;return r.width<90&&r.height>line*2.6&&
e.innerText.trim().length/(r.height/line)<7}).map(e=>e.innerText.trim().replace(/\\s+/g,' ').slice(0,30))[0]"""
BROKEN = """()=>{const w=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT);let n,seen=0;while((n=w.nextNode())&&seen<900){
const p=n.parentElement;if(!p.offsetParent||p.closest('svg,script,style'))continue;for(const m of n.textContent.matchAll(/\\S+/g)){
if(m[0].length<2||m[0].length>16||/[-\\/\u2013\u2014]/.test(m[0]))continue;seen++;const r=document.createRange();r.setStart(n,m.index);r.setEnd(n,m.index+m[0].length);
const y=[...r.getClientRects()].filter(q=>q.width>1).map(q=>q.top);if(y.length>1&&Math.max(...y)-Math.min(...y)>8)return m[0]}}}"""
STRETCHED = """()=>[...document.querySelectorAll('canvas')].filter(e=>e.offsetParent&&e.clientWidth&&e.clientHeight&&e.height)
.map(e=>({id:e.id,a:e.width/e.height,b:e.clientWidth/e.clientHeight,w:e.clientWidth,h:e.clientHeight,cw:e.width,ch:e.height}))
.filter(c=>Math.max(c.a/c.b,c.b/c.a)>1.12)[0]"""
# Two texts side by side without a gap, like a name and a number.
TOUCHING = """()=>{const q=e=>{const w=document.createTreeWalker(e,NodeFilter.SHOW_TEXT),a=[];let n;while(n=w.nextNode())
if(n.textContent.trim())a.push(n);return a},box=(n,i)=>{const r=document.createRange();r.setStart(n,i);r.setEnd(n,i+1);return r.getBoundingClientRect()};
for(const e of document.querySelectorAll('body *')){const o=e.nextElementSibling;if(!o||!e.offsetParent||!o.offsetParent||e.closest('svg'))continue;
const between=e.nextSibling;if(between!==o)continue;const x=q(e).pop(),y=q(o)[0];if(!x||!y)continue;const s=x.textContent,t=y.textContent;
if(!/[\\p{L}\\d]$/u.test(s)||!/^[\\p{L}\\d]/u.test(t)||!(/\\s/.test(s.trim()+t.trim())||/\\d$/.test(s)!==/^\\d/.test(t)))continue;
const a=box(x,s.length-1),b=box(y,0);if(a.width&&b.width&&Math.abs(a.top-b.top)<a.height/2&&b.left-a.right<2&&b.left-a.right>-4)
return s.trim().slice(-20)+t.trim().slice(0,20)}}"""

# The outermost large element that reaches past the right edge, also if the page hides that part.
WIDE = """()=>{const inside=e=>{for(let p=e.parentElement;p&&p!==document.body;p=p.parentElement)
if(p.getBoundingClientRect().right<=innerWidth+1&&getComputedStyle(p).overflowX!='visible')return true};for(const e of document.querySelectorAll('body *')){const r=e.getBoundingClientRect();if(e.offsetParent&&r.width>innerWidth*.5&&r.right>innerWidth+4&&r.left<innerWidth&&!e.getAnimations().length&&!inside(e)){
const n=e.id?'#'+e.id:e.tagName.toLowerCase()+(typeof e.className=='string'&&e.className?'.'+e.className.trim().split(/\\s+/)[0]:'');
return n+' ends at '+Math.round(r.right)+'px'}}if(document.documentElement.scrollWidth>innerWidth+1)return 'an element wider than the window'}"""

# Text of which a reader sees less than 60%, with or without dots at the end.
CUT = """()=>{for(const e of document.querySelectorAll('body *')){const t=e.innerText?.trim();if(!e.offsetParent||!t||t.length<3||e.closest('svg')
||e.childElementCount||e.clientWidth<1)continue;const s=getComputedStyle(e);if(!/hidden|clip/.test(s.overflowX))continue;
const r=document.createRange();r.selectNodeContents(e);const w=r.getBoundingClientRect().width||e.scrollWidth;
if(Math.max(w,e.scrollWidth)>e.clientWidth*1.67)return t.slice(0,30)}}"""

# Remember the small boxes and texts that a page draws, to see if they fit on the canvas and can be read.
DRAWN = """(()=>{const P=CanvasRenderingContext2D.prototype;let turn=0;const wipe=c=>{c.__boxes=[];c.__texts=[]};
const add=(c,key,b)=>{const l=c[key]||=[];b.n=++turn;b.t=performance.now();l.push(b);if(l.length>3000)l.splice(0,1500)};
for(const n of ['fillRect','roundRect','clearRect']){const old=P[n];if(!old)continue;P[n]=function(x,y,w,h,...more){
const c=this.canvas,m=this.getTransform(),b={x:m.a*x+m.e,y:m.d*y+m.f,w:m.a*w,h:m.d*h};if(!m.b&&!m.c){
if(n!='roundRect'&&b.w>=c.width*.9&&b.h>=c.height*.9)wipe(c);
else if(n!='clearRect'&&b.w>0&&b.h>0&&b.w<c.width/2&&b.h<c.height/2)add(c,'__boxes',b)}return old.call(this,x,y,w,h,...more)}}
const text=P.fillText;P.fillText=function(s,x,y,...more){const c=this.canvas,m=this.getTransform(),q=this.measureText(s);
if(!m.b&&!m.c&&String(s).trim())add(c,'__texts',{s:String(s).trim(),x:m.a*(x-q.actualBoundingBoxLeft)+m.e,
y:m.d*(y-q.actualBoundingBoxAscent)+m.f,w:m.a*(q.actualBoundingBoxLeft+q.actualBoundingBoxRight),
h:m.d*(q.actualBoundingBoxAscent+q.actualBoundingBoxDescent)});return text.call(this,s,x,y,...more)};
for(const n of ['width','height']){const d=Object.getOwnPropertyDescriptor(HTMLCanvasElement.prototype,n);
Object.defineProperty(HTMLCanvasElement.prototype,n,{...d,set(v){wipe(this);d.set.call(this,v)}})}})()"""
DRAWING = """()=>{for(const c of document.querySelectorAll('canvas')){const all=c.__boxes;if(!all?.length||!c.offsetParent||!c.width||!c.height)continue;
const end=all[all.length-1].t;if(performance.now()-end<60)continue;const near=all.filter(b=>end-b.t<40);
const n=c.id?'#'+c.id:'canvas',share=(b,o)=>Math.max(0,Math.min(b.x+b.w,o.x+o.w)-Math.max(b.x,o.x))*Math.max(0,Math.min(b.y+b.h,o.y+o.h)-Math.max(b.y,o.y))/(b.w*b.h);
const xs=new Set(near.map(b=>Math.round(b.x))).size,ys=new Set(near.map(b=>Math.round(b.y))).size;
// Rows and columns of boxes, not stars that lie anywhere.
if(near.length>=12&&xs>2&&ys>2&&near.length>=xs*ys*.6){const mid=k=>near.map(b=>b[k]).sort((a,b)=>a-b)[near.length>>1],w=mid('w'),h=mid('h');
const wide=Math.max(...near.map(b=>b.x+b.w))-Math.min(...near.map(b=>b.x)),high=Math.max(...near.map(b=>b.y+b.h))-Math.min(...near.map(b=>b.y));
if(Math.min(w,h)<4||w<h*.6&&wide<c.width*.5||h<w*.6&&high<c.height*.5)return `The boxes in the drawing in ${n} are squeezed: each is only `+
`${Math.round(w)}x${Math.round(h)}px, and all ${xs} columns together use ${Math.round(wide)} of the ${c.width}px of the canvas. Divide the width of the canvas by the `+
`number of columns that are really drawn, ${xs}, and its height by ${ys} rows`;
for(const q of (c.__texts||[]).filter(q=>end-q.t<40&&q.w>0&&q.h>0)){if(share(q,{x:0,y:0,w:c.width,h:c.height})<.6)
return `The text "${q.s.slice(0,20)}" in the drawing in ${n} lies outside the canvas. Reserve room for the labels and draw them there`;
if(near.filter(b=>b.n>q.n).reduce((t,b)=>t+share(q,b),0)>.2)return `The text "${q.s.slice(0,20)}" in the drawing in ${n} is covered by boxes. `+
`Reserve a column or row of its own for the labels and start the boxes after it`}}
const l=near.filter(b=>b.w>=4&&b.h>=4);if(l.length<12)continue;
const down=Math.max(...l.map(b=>b.y+b.h))-c.height,side=Math.max(...l.map(b=>b.x+b.w))-c.width;
if(down>2||side>2){const tall=down>=side,k=tall?'y':'x',size=tall?c.height:c.width,at=[...new Set(l.map(b=>Math.round(b[k])))].sort((a,b)=>a-b),
count=at.length,first=at[0],step=(at[count-1]-first)/(count-1),fit=Math.floor((size-Math.max(first,0))/count),grid=count>1&&fit>3&&l.length>=xs*ys*.6&&
at.every((v,i)=>Math.abs(v-first-i*step)<2);
return `The drawing in ${n} is cut off: it is ${Math.ceil(Math.max(down,side))}px too ${tall?'high':'wide'} for the `+
`canvas of ${c.width}x${c.height}. `+(grid?`It has ${count} ${tall?'rows':'columns'}, the first starts at ${k}=${first}, and each next one starts ${Math.round(step)}px further. `+
`Only ${fit}px per ${tall?'row':'column'} fit, and that includes the gap between them. Subtract the gap when you compute the size of a box`:
`Compute the size of its parts from both the width and the height of the canvas, or make the canvas larger`)}
let bg=[0,0,0],chain=[];for(let e=c;e;e=e.parentElement)chain.unshift(getComputedStyle(e).backgroundColor);
for(const s of chain){const v=s.match(/[\\d.]+/g)?.map(Number);if(!v||!s.startsWith('rgb'))continue;const a=v[3]??1;bg=bg.map((q,i)=>q*(1-a)+v[i]*a)}
const lum=v=>v.map(q=>(q/=255)<=.04045?q/12.92:((q+.055)/1.055)**2.4).reduce((t,q,i)=>t+q*[.2126,.7152,.0722][i],0),x=c.getContext('2d');
let weak=0;for(const b of l){const d=x.getImageData(b.x+b.w/2,b.y+b.h/2,1,1).data,a=d[3]/255,p=[0,1,2].map(i=>d[i]*a+bg[i]*(1-a)),
u=lum(p),v=lum(bg);if((Math.max(u,v)+.05)/(Math.min(u,v)+.05)<1.06)weak++}
if(weak>l.length*.7)return `Most boxes in the drawing in ${n} have almost the same color as the background, so nobody sees them. Use a clearly different color`}}"""

# Labels that end outside their canvas, also without boxes around them.
LABELS = """()=>{for(const c of document.querySelectorAll('canvas')){if(!c.offsetParent||!c.width||!c.height)continue;
for(const q of (c.__texts||[]).slice(-60)){if(!(q.w>0&&q.h>0))continue;const w=Math.min(q.x+q.w,c.width)-Math.max(q.x,0),
h=Math.min(q.y+q.h,c.height)-Math.max(q.y,0);if(w<q.w*.85||h<q.h*.85)return `The text "${q.s.slice(0,20)}" in the drawing in `+
`${c.id?'#'+c.id:'canvas'} is cut off at the edge of the canvas of ${c.width}x${c.height}. Make the drawing smaller so that the text fits, or leave the text out`}}}"""
# Canvases that hold a drawing. A new size clears them, so a page must draw again.
FILLED = """()=>[...document.querySelectorAll('canvas')].filter(c=>{if(!c.offsetParent||!c.width||!c.height)return false;
const b=document.createElement('canvas');b.width=c.width;b.height=c.height;return c.toDataURL()!==b.toDataURL()}).map(c=>c.id?'#'+c.id:'canvas')"""

# A control that something else covers completely, in the middle and near all corners.
COVERED = """()=>{for(const e of document.querySelectorAll('button,a[href],input,select,textarea')){if(!e.offsetParent||e.disabled)continue;
e.scrollIntoView({block:'center',behavior:'instant'});const r=e.getBoundingClientRect(),s=getComputedStyle(e);
if(r.width<12||r.height<12||s.pointerEvents=='none'||s.opacity<.1)continue;let hit,open=0,seen=0;
for(const [a,b] of [[.5,.5],[.15,.2],[.85,.2],[.15,.8],[.85,.8]]){const x=r.left+r.width*a,y=r.top+r.height*b;
if(x<0||y<0||x>=innerWidth||y>=innerHeight)continue;seen++;const t=document.elementFromPoint(x,y);
if(t&&(e.contains(t)||t.contains(e)||t.closest('label')?.contains(e)))open++;else hit=t}
if(seen&&!open&&hit){const n=t=>(t.id?'#'+t.id:t.innerText?.trim().slice(0,24)||t.placeholder||t.tagName.toLowerCase());
scrollTo(0,0);return n(e)+' is covered by '+n(hit)}}scrollTo(0,0)}"""

# What a visitor sees of every element: its place, size and paint. Moving elements are left out.
LOOKS = """()=>[...document.querySelectorAll('body,body *')].filter(e=>e.offsetParent||e===document.body).map(e=>{
const s=getComputedStyle(e),still=e.getAnimations().length?[]:[s.opacity,s.transform,s.filter];return [e.tagName,e.offsetLeft,
e.offsetTop,e.offsetWidth,e.offsetHeight,s.color,s.backgroundColor,s.backgroundImage,s.fontSize,s.fontWeight,s.fontFamily,
s.fontStyle,s.letterSpacing,s.lineHeight,s.textAlign,s.textTransform,s.textDecoration,s.paddingLeft,s.paddingTop,s.borderWidth,
s.borderColor,s.borderStyle,s.borderRadius,s.boxShadow,s.textShadow,s.visibility,s.zIndex,s.position,...still].join()}).join('|')"""
UNSEEN = re.compile(r":(hover|focus|active|disabled|checked|before|after|placeholder)|@keyframes|animation|transition|cursor|"
                    r"prefers-|print|scroll")  # rules whose effect LOOKS cannot show


def browser_ready():
    """Can the checks run? Ask before the model works for half an hour, not after."""
    try:
        from playwright.sync_api import Error, sync_playwright
        with sync_playwright() as play:
            try:
                play.chromium.launch(headless=True).close()
                return True
            except Error:
                return False
    except ImportError:
        return False


def install_browser():
    """Download the Chromium build that fits this MODAI. The user's own browsers are not touched."""
    import subprocess
    return subprocess.run([sys.executable, "-m", "playwright", "install", "--only-shell", "chromium"]).returncode == 0 and browser_ready()


MARK = "<i data-modai></i>"


def markup_leak(browser, path, spec):
    """Repeat the steps with a tag in every typed text. Name the field whose text becomes a real element."""
    from playwright.sync_api import Error
    for check in spec["checks"]:
        if not any(step[0] == "fill" for step in check["steps"]):
            continue
        context = browser.new_context(viewport=dict(width=1100, height=800), accept_downloads=True, offline=True)
        try:
            page = context.new_page()
            page.set_default_timeout(1000)
            page.route(re.compile(r"^(?!file:|data:|blob:)"), lambda route: route.abort())
            page.on("dialog", lambda dialog: dialog.accept())
            page.goto(path.resolve().as_uri())
            typed = []
            for step in check["steps"]:
                if step[0] in PASSIVE:
                    continue
                if step[0] == "fill" and page.locator(f"[id='{step[1]}']").evaluate(
                        "e=>e.matches('textarea,input:not([type]),input[type=text],input[type=search]')"):
                    typed.append(step[1])
                    step = ["fill", step[1], step[2] + MARK]
                act(page, step)
                page.wait_for_timeout(50)
                if typed and page.locator("[data-modai]").count():
                    return (f"Security: text that is typed into #{typed[-1]} becomes HTML on the page, so a user can insert "
                            "any markup. Create the elements with createElement and show the text with textContent, not innerHTML")
        except (AssertionError, Error):
            pass  # the page may refuse such a text
        finally:
            context.close()
    return None


def try_page(path, spec, shots=None):
    """Load the page offline in a fresh browser profile per check. None means no browser is installed."""
    try:
        from playwright.sync_api import Error, sync_playwright
    except ImportError:
        return None
    problems, passed, looks, done = [], 0, hashlib.sha256(), {}
    with sync_playwright() as play:
        try:
            browser = play.chromium.launch(headless=True)
        except Error:
            return None
        try:
            for check in [dict(name="page load", steps=[]), *spec["checks"]]:
                done[check["name"]] = 0
                context = browser.new_context(viewport=dict(width=1100, height=800), accept_downloads=True, offline=True)
                page = context.new_page()
                errors = watch(page, path.resolve().parent)
                page.set_default_timeout(2500)
                page.add_init_script(DRAWN)
                page.route(re.compile(r"^(?!file:|data:|blob:)"), lambda route: route.abort())
                page.on("dialog", lambda dialog: dialog.accept())
                failure, also = None, []
                try:
                    page.goto(path.resolve().as_uri())
                    for number, step in enumerate(check["steps"], 1):
                        try:
                            act(page, step)
                            done[check["name"]] = number
                        except AssertionError as exc:
                            still = all(s[0] in PASSIVE for s in check["steps"][:number])
                            failure = (f"{'Content' if still else 'Check'} {check['name']!r}, step {number} "
                                       f"({' '.join(step)}): {exc}")
                            if step[0] in LIGHTS:
                                failure += measured(page, check["steps"])
                            break
                    if label := page.evaluate(CLIPPED):
                        # Overflowing text can cover the button of another row.
                        failure = f"Layout: the text of the button {label!r} does not fit inside it"
                    elif not failure and (label := page.evaluate(CUT)):
                        failure = f"Layout: most of the text {label!r} is cut off. Give it more room"
                    elif not failure and (label := page.evaluate(TOUCHING)):
                        failure = f"Layout: two texts touch each other and read as {label!r}. Put a gap between these elements"
                    if not check["steps"]:
                        if shots:
                            page.screenshot(path=str(shots / "desktop.png"), full_page=True)
                        page.wait_for_timeout(300)
                        if not failure and (c := page.evaluate(STRETCHED)):
                            also.append(f"The canvas #{c['id']} is stretched. It is drawn at {c['cw']}x{c['ch']} but shown at "
                                       f"{c['w']}x{c['h']}. Set its width and height from clientWidth and clientHeight, also on resize")
                        if not failure and (word := page.evaluate(BROKEN)):
                            failure = (f"Layout: at 1100px width the word {word!r} is broken across two lines. Give its column "
                                       "more room, or use white-space:nowrap or a smaller font")
                        for width in (1100, 1440):
                            page.set_viewport_size(dict(width=width, height=800))
                            if not failure and (wide := page.evaluate(WIDE)):
                                failure = (f"Layout: at {width}px width the page is wider than the window, so it looks shifted: {wide}. "
                                           "Give this element margin-inline and a width that keep it inside")
                        page.set_viewport_size(dict(width=380, height=780))
                        if page.evaluate("document.documentElement.scrollWidth>innerWidth+1"):
                            failure = "Layout: the page scrolls sideways at 380px width"
                        elif label := page.evaluate(SQUEEZED):
                            failure = (f"Layout: at 380px width the text {label!r} is squeezed into a narrow column. "
                                       "Put its columns below each other inside @media(max-width:640px)")
                        elif not failure and (label := page.evaluate(COVERED)):
                            failure = f"Layout: at 380px width {label}, so nobody can use it"
                        elif not failure and (word := page.evaluate(BROKEN)):
                            failure = (f"Layout: at 380px width the word {word!r} is broken across two lines. Use a smaller "
                                       "font or one column inside @media(max-width:640px)")
                        if shots:
                            page.screenshot(path=str(shots / "mobile.png"), full_page=True)
                    elif not failure and not errors:
                        # The steps filled the page. Look at it on phones too, not only when it is empty.
                        page.wait_for_timeout(80)
                        fault = page.evaluate(DRAWING) or page.evaluate(LABELS)
                        filled = page.evaluate(FILLED)
                        for width in (380, 430):
                            page.set_viewport_size(dict(width=width, height=780))
                            page.wait_for_timeout(100)
                            if wide := page.evaluate(WIDE):
                                failure = f"Layout: the page is wider than the window at {width}px: {wide}"
                            elif label := page.evaluate(CUT):
                                failure = (f"Layout: at {width}px width most of the text {label!r} is cut off. Give it a full line of "
                                           "its own above the other parts inside @media(max-width:640px)")
                            elif label := page.evaluate(CLIPPED):
                                failure = f"Layout: at {width}px width the text of the button {label!r} does not fit inside it"
                            elif label := page.evaluate(TOUCHING):
                                failure = (f"Layout: at {width}px width two texts touch each other and read as {label!r}. "
                                           "Put a gap between them")
                            if failure:
                                break
                        if not failure and filled:
                            page.wait_for_timeout(200)
                            if gone := [name for name in filled if name not in page.evaluate(FILLED)]:
                                also.append(f"The drawing in {gone[0]} disappears when the window changes its size, because setting width or "
                                            "height clears a canvas. Draw it again in the resize listener, after the new size is set")
                        if not failure and (fault := fault or page.evaluate(DRAWING) or page.evaluate(LABELS)):
                            also.append(fault)
                        del errors[:]
                except Error as exc:
                    failure = f"Check {check['name']!r}: {str(exc).splitlines()[0][:200]}"
                if errors:
                    failure = f"{failure or 'Check ' + repr(check['name'])}. JavaScript error: {errors[0]}"
                try:  # after the verdict, so that this can never fail a check
                    for width in (1100, 380):
                        page.set_viewport_size(dict(width=width, height=800))
                        looks.update(page.evaluate(LOOKS).encode())
                except Error:
                    looks.update(os.urandom(8))  # unknown counts as different
                if failure or also:
                    problems.extend([failure] * bool(failure) + also)
                else:
                    passed += 1
                context.close()
            if not problems and (leak := markup_leak(browser, path, spec)):
                problems.append(leak)
        finally:
            browser.close()
    return dict(passed=passed, total=1 + len(spec["checks"]), problems=problems, looks=looks.hexdigest(), steps=done)


def evaluate(folder, spec, parts):
    """Static problems first. A page that cannot parse is not worth a browser."""
    source = assemble(spec, parts)
    path = folder / "draft.html"
    path.write_text(source, encoding="utf-8")
    page, problems = inspect(source)
    missing = [f"Required element #{i} is missing from the HTML" for i in spec["elements"]
               if i not in page.ids and i not in parts.get("script", "")]
    report = dict(passed=0, total=1 + len(spec["checks"]), problems=missing + problems, browser=False)
    if not report["problems"]:
        tried = try_page(path, spec, folder)
        if tried is not None:
            report = dict(tried, browser=True)
    return report


# Building ---------------------------------------------------------------
def room(prompt, wanted):
    """Tokens left for the reply. Code has about three characters per token."""
    return max(1200, min(wanted, CONTEXT - len(prompt) // 3 - 300))


def score(report):
    """A check that now fails at a later step is progress too."""
    return report["browser"], report["passed"], -len(report["problems"]), sum(report.get("steps", {}).values())


def lost(before, after):
    """Checks that got less far than before."""
    now = after.get("steps", {})
    return [name for name, count in before.get("steps", {}).items() if now and now.get(name, 0) < count]


class Builder:
    """Each finished stage is saved. The same command continues after a pause."""

    def __init__(self, spec, folder, ask, say=print):
        self.spec, self.folder, self.ask, self.say = spec, folder, ask, say
        self.file = folder / "state.json"
        try:
            self.state = json.loads(self.file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.state = dict(parts={}, calls=[], repairs=0)

    def save(self):
        from modai.security import secure_atomic_text
        secure_atomic_text(self.file, json.dumps(self.state, ensure_ascii=False, indent=1))

    def call(self, stage, prompt, limit, retry=0):
        """Text written before a pause is kept, and the model continues after its last word."""
        key = hashlib.sha256(f"{stage}\0{retry}\0{prompt}".encode()).hexdigest()
        kept = self.state.get("partial") or {}
        start = kept["text"] if kept.get("key") == key else ""

        def keep(text):
            self.state["partial"] = dict(key=key, text=text)
            self.save()
        if start:
            self.say(f"Web · {stage} · continues after {len(start)} saved characters")
        reply = self.ask(stage, prompt, limit, min(0.2 + 0.1 * retry, 0.4), start, keep)
        # The raw replies show later why a stage went wrong.
        with open(os.open(self.folder / "replies.jsonl", os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600), "a", encoding="utf-8") as log:
            log.write(json.dumps(dict(stage=stage, retry=retry, limit=limit, **reply), ensure_ascii=False) + "\n")
        self.state.pop("partial", None)
        self.state["calls"].append(dict(stage=stage, **{k: reply[k] for k in ("tokens", "seconds", "stop")}))
        return reply["text"]

    def log(self, kind, reason, about, alike, before, after):
        """One line for each script repair, so that modai ssd stats can say how often another method helped."""
        row = dict(kind=kind, reason=reason if kind == "renewal" else "", check=about, likeness=alike, method=verdict(alike),
                   before=before.get("steps", {}).get(about, 0), after=after.get("steps", {}).get(about, 0),
                   solved=not any(subject(p) == about for p in after["problems"]), lost=lost(before, after))
        with open(os.open(self.folder / "repairs.jsonl", os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600), "a", encoding="utf-8") as log:
            log.write(json.dumps(row, ensure_ascii=False) + "\n")

    def stage(self, name, prompt, limit, clean, retry=0):
        parts = self.state["parts"]
        if name not in parts:
            value = clean(self.call(name, prompt, limit, retry))
            if not value:
                raise ValueError(f"The model returned no {name}")
            parts[name] = value
            self.save()
        else:
            self.say(f"Web · {name} · saved")

    def content(self, problem):
        """The element named by a failure on the untouched page, if the HTML holds it."""
        found = re.match(r"Content .*?, step \d+ \(\w+ ([\w-]+)", problem)
        return found[1] if found and element(self.state["parts"]["markup"], found[1]) else None

    def change(self, request):
        """One requested correction. The model names the part, then returns only what changes."""
        spec, parts = self.spec, self.state["parts"]
        base = evaluate(self.folder, spec, parts)
        names = ", ".join(blocks(parts["script"]))
        # CSS cannot move what a script paints inside a canvas. Name these pictures, or a small model tries it.
        drawn = "; ".join(f"#{i} ({spec['elements'].get(i, 'canvas')})" for i in re.findall(r"<canvas\b[^>]*?\bid=[\"']([\w-]+)", parts["markup"]))
        drawn = f" The script draws these pictures, and CSS cannot change what is inside them: {drawn}." if drawn else ""
        answer = self.call("choose", f"A web page has HTML, CSS and JavaScript. Its functions: {names}.{drawn}\n\nRequest: {request}"
                           "\n\nWhich part must change? Answer with one word: css for look and layout, javascript for "
                           "behavior and canvas drawings, html for text and structure.", 12).lower()
        part = "script" if "java" in answer or "js" in answer else "markup" if "html" in answer else "style"
        shown, note = {"style": "css", "script": "javascript", "markup": "html"}[part], ""
        for retry in range(3):
            if part == "style":
                made = builders(parts["script"])
                prompt = ("HTML:\n" + parts["markup"] + ("\n\nJavaScript that adds elements:\n" + made if made else "")
                          + "\n\nCurrent CSS:\n" + parts["style"] + "\n\nRequest: " + request + note
                          + "\n\nWrite only the CSS rules that must be added at the end to do this, each rule once. Repeat the "
                          "exact selectors you override, also inside @media if they are there. Select only elements that "
                          "exist above. Rules for phones go inside @media (max-width: 640px).")
                value = parts["style"] + "\n" + clean_style(self.call("change", prompt, min(room(prompt, 900), 900), retry))
            elif part == "script":
                prompt = ("HTML:\n" + parts["markup"] + tools(spec, parts["script"]) + "\n\nJavaScript:\n" + parts["script"] + "\n\nRequest: " + request + note
                          + "\n\nReturn only the complete corrected top-level functions or addEventListener statements, and "
                          "new functions if needed. Do not repeat unchanged code. No explanation.")
                value = splice(parts["script"], self.call("change", prompt, room(prompt, 1800), retry))
            else:
                prompt = ("HTML:\n" + parts["markup"] + "\n\nRequest: " + request + note
                          + "\n\nReturn the complete corrected HTML. Keep every id. No style, no script.")
                value = clean_markup(self.call("change", prompt, room(prompt, 2600), retry))
            if not value or value.strip() == parts[part].strip():
                note = "\n\nYour last answer changed nothing."
                continue
            trial = dict(parts, **{part: value})
            result = evaluate(self.folder, spec, trial)
            known = [*map(core, base["problems"])]
            worse = [p for p in result["problems"] if core(p) not in known]
            # A fault from before the request does not block an improvement.
            if not worse and len(result["problems"]) <= len(base["problems"]):
                same = (part == "style" and result.get("looks") and result["looks"] == base.get("looks")
                        and not UNSEEN.search(value[len(parts["style"]):]))
                if same and retry < 2:
                    self.say("Web · the new rules changed nothing on the screen, asking again")
                    note = ("\n\nYou already tried these rules and nothing changed on the screen:\n" + value[len(parts["style"]):].strip()
                            + "\n\nAn older rule still decides. Find the older rules for the same elements in the current CSS "
                            "and override the property that causes the wrong look.")
                    continue
                result = dict(result, unseen=bool(same))
                self.state.setdefault("history", []).append(dict(parts))
                del self.state["history"][:-5]
                self.state["parts"] = trial
                self.state["report"] = result
                self.save()
                return shown, result, ""
            self.say(f"Web · {result['passed']}/{result['total']} · " + core((worse or result["problems"])[0]))
            note = "\n\nYour last answer caused this problem: " + (worse or result["problems"])[0]
        return shown, base, note.strip()

    def run(self):
        spec, parts = self.spec, self.state["parts"]
        for retry in range(3):
            self.stage("markup", markup_prompt(spec, self.state.get("markup_problems", ())),
                       2600 if spec.get("design") else 1800, clean_markup, retry)
            page, _ = inspect(assemble(spec, dict(markup=parts["markup"])))
            missing = [f"#{i} is missing" for i in spec["elements"] if i not in page.ids]
            wrong = missing + [f"#{i} is used twice" for i in sorted({i for i in page.ids if page.ids.count(i) > 1})]
            if not wrong or retry == 2:
                break
            self.say("Web · markup rejected · " + ", ".join(wrong[:4]))
            self.state["markup_problems"] = wrong[:8]
            del parts["markup"]
        self.script()
        prompt = style_prompt(spec, parts["markup"], parts["script"])
        self.stage("style", prompt, room(prompt, 2600) if spec.get("design") else 1600, clean_style)
        report = self.polish(evaluate(self.folder, spec, parts))
        tried = ""
        while report["problems"] and self.state["repairs"] < REPAIRS:
            self.say(f"Web · {report['passed']}/{report['total']} · " + core(report["problems"][0]))
            self.state["repairs"] += 1
            retry = self.state["repairs"]
            trial = dict(parts)
            rewritten, kind = False, ""
            layout = [p for p in report["problems"] if p.startswith("Layout")]
            if layout:
                reply = self.call("repair", style_prompt(spec, parts["markup"], parts["script"]) + "\n\nExisting CSS:\n" + parts["style"]
                                  + "\n\nProblem: " + layout[0] + ". Return only additional rules that fix it.",
                                  500, retry)
                trial["style"] = parts["style"] + "\n" + clean_style(reply)
            elif (part := self.content(report["problems"][0])) and "content:" + part not in self.state.get("stuck", ()):
                reply = self.call("repair", content_prompt(spec, element(parts["markup"], part), report["problems"][0]),
                                  1400, retry)
                changed = replace_element(parts["markup"], part, reply)
                trial["markup"] = changed or parts["markup"]
                if changed is None or any(p == report["problems"][0] for p in evaluate(self.folder, spec, trial)["problems"]):
                    # The script may fill this element. Try the script next.
                    self.state.setdefault("stuck", []).append("content:" + part)
            else:
                about = subject(report["problems"][0])
                count = self.state.setdefault("attempts", {}).get(about, 0)
                self.state["attempts"][about] = count + 1
                names = suspects(parts["script"], report["problems"][0]) if self.state.get("again") or count % 3 == 2 else []
                reason = {None: "count", False: "count", True: "repeated"}.get(self.state.get("again"), "same method")
                self.state["again"] = False
                kind = "renewal" if names else "repair"
                if names:
                    self.say("Web · the same method failed again, asking for another one · " + ", ".join(names))
                    prompt = renewal_prompt(spec, parts["markup"], parts["script"], [p for p in dict.fromkeys(report["problems"])
                                            if subject(p) == about][:3], names, max(count, 2))
                    tried = ""
                else:
                    prompt = repair_prompt(spec, parts["markup"], parts["script"], [*dict.fromkeys(report["problems"])][:4], tried)
                reply = self.call("repair", prompt, 1600, retry)
                trial["script"] = splice(parts["script"], reply)
                # The same script with another style is another page.
                rejected = {n: parts["script"][a:b] for n, (a, b) in blocks(parts["script"]).items()}
                code = clean_script(reply)
                changed = {n: code[a:b] for n, (a, b) in blocks(code).items()}
                failed = self.state.setdefault("failed", {}).setdefault(about, [])
                failed.append({n: rejected[n] for n in changed if n in rejected})
                alike = closest(changed, failed)
                mark = hashlib.sha256(re.sub(r"\s+", "", (trial["script"] or "") + parts["markup"] + parts.get("style", "")).encode()).hexdigest()[:16]
                seen = self.state.setdefault("seen", [])
                if trial["script"] and mark in seen:
                    self.say("Web · the model repeated an earlier answer")
                    self.state["again"], tried = True, ""
                    self.log(kind, reason, about, alike, report, report)
                    self.save()
                    continue
                seen.append(mark)
                if trial["script"] is None or any("syntax" in p for p in report["problems"]) and retry % 2 == 0:
                    trial["script"] = clean_script(self.call("script", script_prompt(spec, parts["markup"])
                        + "\n\nA previous version failed: " + "; ".join(report["problems"][:3]), 3600, retry))
                    rewritten = True
            result = evaluate(self.folder, spec, trial)
            if kind:
                self.log("rewrite" if rewritten else kind, reason, about, alike, report, result)
                failed.append(changed)
                del failed[:-8]
                same = kind == "renewal" and not rewritten and verdict(alike) == "same" and any(subject(p) == about for p in result["problems"])
                if same and reason != "same method":
                    # Hiding the code was not enough. Ask once more at once, not after two more repairs.
                    self.say("Web · the answer still uses the failed method")
                    self.state["again"] = "same method"
            better = score(result) >= score(report) and (result["passed"] > report["passed"] or not lost(report, result))
            code = clean_script(reply)
            tried = "" if layout or [*map(core, result["problems"])] != [*map(core, report["problems"])] else "\n".join(
                code[a:b] for a, b in blocks(code).values())
            if better:
                parts.update(trial)
                report = result
                if rewritten:
                    self.state["restyle"] = True
            self.save()
        if self.state.get("restyle") and not report["problems"]:
            report = self.restyle(report)
        report = evaluate(self.folder, spec, parts)
        self.state["report"] = report
        self.save()
        return report

    def script(self):
        """A script that does not parse is written again before any style is made for it."""
        spec, parts = self.spec, self.state["parts"]
        # The count and the reason are saved, so a pause continues the same attempt.
        for retry in range(self.state.get("script_tries", 0), 3):
            prompt = script_prompt(spec, parts["markup"]) + self.state.get("script_note", "")
            fresh = "script" not in parts
            self.stage("script", prompt, 3600, clean_script, retry)
            _, problems = inspect(assemble(spec, dict(markup=parts["markup"], script=parts["script"])))
            broken = [p for p in problems if "syntax" in p]
            if not fresh or not broken or retry == 2:
                return
            cut = self.state["calls"][-1]["stop"] in ("length", "loop")
            self.say("Web · script rejected · " + broken[0])
            self.state["rejected"] = parts.pop("script")
            self.state["script_tries"] = retry + 1
            self.state["script_note"] = mend_note(self.state["rejected"], broken[0]) if not cut and retry == 0 else (
                "\n\nA previous version failed: " + broken[0]
                + (". It was too long and ended in the middle. Write less than half as much code, without comments "
                   "and without repetition." if cut else "") + " Return only JavaScript, no HTML.")
            self.save()

    def restyle(self, report):
        """A new script can create other elements. Rules for the old ones would leave them bare."""
        spec, parts = self.spec, self.state["parts"]
        prompt = style_prompt(spec, parts["markup"], parts["script"])
        self.say("Web · the script is new, so the style is written again")
        style = clean_style(self.call("style", prompt, room(prompt, 2600) if spec.get("design") else 1600, 1))
        self.state["restyle"] = False
        trial = dict(parts, style=style)
        result = evaluate(self.folder, spec, trial)
        if style and not result["problems"]:
            parts.update(trial)
            parts.pop("polish", None)
            self.state["polished"] = False
            report = self.polish(result)
        self.save()
        return report

    def polish(self, report):
        """One stage only for the look. A nicer page that breaks a check is not better."""
        spec, parts = self.spec, self.state["parts"]
        if spec.get("design") and not self.state.get("polished"):
            prompt = polish_prompt(spec, parts["markup"], parts["style"], parts["script"])
            self.stage("polish", prompt, room(prompt, 2200), clean_style)
            trial = dict(parts, style=parts["style"] + "\n" + parts["polish"])
            result = evaluate(self.folder, spec, trial)
            if len(result["problems"]) <= len(report["problems"]) and result["passed"] >= report["passed"]:
                parts["style"], report = trial["style"], result
            else:
                self.say("Web · polish rejected · " + core(result["problems"][0]))
            self.state["polished"] = True
            self.save()
        return report


def asker(session):
    """Stream one reply from the resident worker and show a single progress line."""
    from modai.orchestration.scheduler import InferencePaused

    def ask(stage, prompt, limit, temperature, start="", keep=lambda text: None):
        started, count, text, last = time.monotonic(), 0, [start] if start else [], None
        live = sys.stdout.isatty()
        session.stage = "candidate"
        session.saved()
        session.notice = (lambda: print(f"\r\033[KWeb · {stage} · {count} tokens · frozen while the Mac is busy",
                                        end="", flush=True)) if live else None
        session.resized = lambda mib: print(("\r\033[K" if live else "") + f"SSD · expert cache now {mib} MiB", flush=True)
        messages = [dict(role="system", content="You are a senior front-end developer. Output code only, "
                         "no explanation and no code fences."), dict(role="user", content=prompt)]
        if start:
            messages.append(dict(role="assistant", content=start))
        reply, early = None, None
        try:
            reply = session.client.chat(model=session.model, messages=messages, stream=True, think=False,
                                             options=dict(num_ctx=session.context, temperature=temperature,
                                                          num_predict=limit))
            for chunk in reply:
                if piece := chunk["message"]["content"]:
                    text.append(piece)
                    count += 1
                    if live and count % 8 == 0:
                        rate = count / max(time.monotonic() - started, 0.1)
                        print(f"\r\033[KWeb · {stage} · {count} tokens · {rate:.1f} tokens/s", end="", flush=True)
                    if count % 32 == 0:
                        keep("".join(text))
                        session.saved()
                        if early := finished(stage, "".join(text)):
                            last = dict(eval_count=count, done_reason=early[1])
                            text[:] = [early[0]]
                            break
                if chunk.get("done_reason"):
                    last = chunk
        except InferencePaused:
            raise
        except Exception as exc:
            if text:
                keep("".join(text))
            raise InferencePaused(session.reason or f"Worker stopped: {exc}") from None
        finally:
            session.notice = None  # a late freeze must not write into the next line
            if early:
                reply.close()  # the worker stops writing when the connection ends
            if live:
                print("\r\033[K", end="", flush=True)
        if last is None or session.reason:
            raise InferencePaused(session.reason or "The stream ended early")
        seconds = round(time.monotonic() - started, 1)
        tokens = last.get("eval_count") or count
        note = " · stopped, it repeated itself" if early and early[1] == "loop" else ""
        print(f"Web · {stage} · {tokens} tokens · {seconds:.0f} s{note}", flush=True)
        return dict(text="".join(text), tokens=tokens, seconds=seconds, stop=last["done_reason"])
    return ask


def interview(workspace, name, tx, read=input):
    """Write web.json from a few answers. The steps become the browser checks."""
    from modai.security import secure_atomic_text
    print(tx("Web sayfasını tarif et. Vazgeçmek için Ctrl-C.\n", "Describe the web page. Press Ctrl-C to cancel.\n"))
    target = read(tx("Dosya adı [index.html] · ", "File name [index.html] · ")).strip() or "index.html"
    task = read(tx("Sayfa ne yapsın? · ", "What should the page do? · ")).strip()
    design = read(tx("Görünüm nasıl olsun? (boş bırakılabilir) · ", "How should it look? (optional) · ")).strip()
    print(tx("\nTestin kullanacağı öğeler. Örnek: add: button that saves. Bitirmek için Enter.",
             "\nElements the test will use. Example: add: button that saves. Press Enter to finish."))
    elements, checks = {}, []
    while line := read(tx("  öğe · ", "  element · ")).strip():
        key, _, text = line.partition(":")
        elements[key.strip()] = text.strip() or key.strip()
    if elements:
        print(tx("\nTarayıcı denemeleri. Örnek: save: fill name Ada; click add; text list Ada. Bitirmek için Enter.",
                 "\nBrowser checks. Example: save: fill name Ada; click add; text list Ada. Press Enter to finish."))
    while elements and (line := read(tx("  deneme · ", "  check · ")).strip()):
        label, _, rest = line.partition(":")
        steps = []
        for part in filter(None, (p.strip() for p in rest.split(";"))):
            verb = part.split(None, 1)[0]
            steps.append(part.split(None, STEPS.get(verb, 3) - 1))
        try:
            check_steps(dict(name=label.strip(), steps=steps), elements)
        except ValueError as exc:
            print(f"  {exc}")
            continue
        checks.append(dict(name=label.strip(), steps=steps))
    spec = dict(kind="web", target=target, task=task, elements=elements, checks=checks)
    if design:
        spec["design"] = design
    validate(spec)
    secure_atomic_text(workspace / name, json.dumps(spec, ensure_ascii=False, indent=1) + "\n")
    (workspace / name).chmod(0o644)
    print(tx(f"\nKaydedildi · {name}", f"\nSaved · {name}"))


def written(state):
    """How much accepted or saved work the state holds. It only has to grow when the model adds text."""
    return len(state.get("calls") or ()), len((state.get("partial") or {}).get("text") or "")


def place(workspace, name, model, root):
    """The task, its target file and the private folder that holds its saved state."""
    spec = load(workspace, name)
    digest = hashlib.sha256(json.dumps([1, spec, str(workspace), Path(model).name], sort_keys=True).encode()).hexdigest()
    return spec, workspace / spec["target"], root / digest[:16]


def with_model(model, spec, folder, deadline, minutes, job, tx, prepare=lambda state: None):
    """Run job(builder) with the resident model. Continue after pauses. None means it stayed paused."""
    from modai.models import memory_room
    from modai.models.metal import ResidentGGUF
    from modai.orchestration.scheduler import InferencePaused
    state_file = folder / "state.json"
    prior = json.loads(state_file.read_text()) if state_file.is_file() else {}
    restarts, before = 0, written(prior)
    while True:
        # Half the cache after memory pressure. The gate and the live limits stay the same.
        cap = max(128, prior["cache_mib"] // 2) if prior.get("paused") and prior.get("cache_mib") else None
        session = ResidentGGUF(model, CONTEXT, deadline, timeout=minutes * 60, ssd=True,
                               cache_mib="auto", cache_cap=cap)
        session.wait_until_deadline = session.between_waves = True
        if session.receipt["ssd"]["architecture"] == "deepseek2":
            session.enable_learning()
        plan = session.receipt["ssd"]["adaptive_cache"]
        print(f"SSD · {plan['selected_mib']} MiB expert cache · {plan['free_percent']}% memory free", flush=True)
        room = memory_room.compare(memory_room.measure(), session.receipt["ssd"].get("estimate", {}).get("metal_mib"))
        if warning := memory_room.note(room):
            print("SSD · " + warning, flush=True)
        builder = Builder(spec, folder, asker(session))
        builder.state.update(cache_mib=plan["selected_mib"], paused=False)
        prepare(builder.state)
        prepare = lambda state: None  # noqa: E731  only before the first session
        begun = time.monotonic()
        paused = result = None
        try:
            with session:
                result = job(builder)
        except InferencePaused as exc:
            paused = exc
            builder.state["paused"] = any(word in str(exc) for word in ("pressure", "capacity unavailable"))
            if live := getattr(session, "live", None):
                builder.state["cache_mib"] = live.size  # the next worker starts from the size that was left
        finally:
            builder.state.setdefault("sessions", []).append(dict(
                cache_mib=plan["selected_mib"], free_percent=plan["free_percent"], paused=str(paused or ""),
                seconds=round(time.monotonic() - begun, 1), io=session.receipt.get("io"),
                cooldowns=len(session.receipt.get("cooldowns", ())),
                frozen=round(sum(p.get("seconds", 0) for k in ("cooldowns", "pacing") for p in session.receipt.get(k, ()))), resizes=session.receipt.get("live_cache"), pressure=session.receipt["pressure"][-6:]))
            builder.save()
        if paused is None:
            return result
        prior = builder.state
        now = written(prior)
        if now > before:
            restarts = 0
        before = now
        if not prior["paused"] or restarts >= RESTARTS or deadline - time.monotonic() < 120:
            print(tx(f"Duraklatıldı · {paused}\nYazılanlar kaydedildi. Aynı komutla sürdür.",
                     f"Paused · {paused}\nThe text so far is saved. Run the same command to continue."), flush=True)
            return None
        restarts += 1
        print(tx("Bellek baskısı · yazılanlar kaydedildi, Mac sakinleşince daha küçük önbellekle sürecek",
                 "Memory pressure · the text is saved, continuing with a smaller cache when the Mac is quiet"), flush=True)


def deliver(folder, spec, target):
    """Write the accepted page and remember its hash, so a later change never overwrites your own edits."""
    from modai.security import secure_atomic_text
    state = json.loads((folder / "state.json").read_text(encoding="utf-8"))
    source = assemble(spec, state["parts"])
    secure_atomic_text(target, source)
    target.chmod(0o644)
    state["delivered"] = hashlib.sha256(source.encode()).hexdigest()
    secure_atomic_text(folder / "state.json", json.dumps(state, ensure_ascii=False, indent=1))


def saved_page(workspace, name, model, root):
    spec, target, folder = place(workspace, name, model, root)
    if not target.is_file() or target.is_symlink() or not (folder / "state.json").is_file():
        raise ValueError("Build the page first: modai ssd web, with the same task and model")
    state = json.loads((folder / "state.json").read_text(encoding="utf-8"))
    source = target.read_bytes()
    draft = folder / "draft.html"
    known = state.get("delivered") or (hashlib.sha256(draft.read_bytes()).hexdigest() if draft.is_file() else "")
    if hashlib.sha256(source).hexdigest() != known:
        raise ValueError(f"{spec['target']} has other edits. MODAI does not overwrite them")
    return spec, target, folder, state


def change(workspace, name, model, root, request, *, minutes=45, tx=lambda tr, en: en):
    """Correct a finished page. Several requests share one loaded model. Each one is checked and written on its own."""
    waiting = [r.strip() for r in ([request] if isinstance(request, str) else request)]
    if not waiting or any(not 8 <= len(r) <= 1000 for r in waiting):
        raise ValueError("Describe the change in 8 to 1000 characters")
    if not browser_ready():
        raise ValueError("A change needs the browser checks. Install the browser: modai ssd setup")
    spec, target, folder, _ = saved_page(workspace, name, model, root)
    print(f"MODAI SSD · {Path(model).name} · {spec['target']} · " + tx("düzeltme", "change"), flush=True)
    started = time.monotonic()
    refusals = []

    def corrections(builder):
        # A pause runs this again with a new worker. Finished requests are no longer in the list.
        while waiting:
            begun = time.monotonic()
            part, report, refused = builder.change(waiting[0])
            waiting.pop(0)
            if refused:
                refusals.append(refused)
                print(tx("Sayfa değiştirilmedi · ", "The page was not changed · ") + refused, flush=True)
                continue
            deliver(folder, spec, target)
            builder.state["delivered"] = hashlib.sha256(target.read_bytes()).hexdigest()
            word = "PASS" if not report["problems"] else tx("Değişti", "Changed")
            if report.get("unseen"):
                word = tx("Yazıldı, ama ekranda bir değişiklik görülmedi", "Written, but nothing changed on the screen")
            print(f"Web · {word} · {report['passed']}/{report['total']} " + tx("tarayıcı denetimi", "browser checks")
                  + f" · {part} · {time.monotonic() - begun:.0f} s", flush=True)
        return True

    if with_model(model, spec, folder, started + minutes * 60, minutes, corrections, tx) is None:
        return 1
    print(tx("Geri al · modai ssd web --undo", "Undo · modai ssd web --undo") + f" · {time.monotonic() - started:.0f} s")
    return 1 if refusals else 0


def undo(workspace, name, model, root, tx=lambda tr, en: en):
    from modai.security import secure_atomic_text
    spec, target, folder, state = saved_page(workspace, name, model, root)
    if not state.get("history"):
        raise ValueError("There is no change to undo")
    state["parts"] = state["history"].pop()
    secure_atomic_text(folder / "state.json", json.dumps(state, ensure_ascii=False, indent=1))
    deliver(folder, spec, target)
    print(tx("Önceki sürüm geri geldi · ", "The previous version is back · ") + str(target))
    return 0


def build(workspace, name, model, root, *, minutes=45, fresh=False, tx=lambda tr, en: en):
    from modai.security import secure_atomic_text
    if not (workspace / name).exists() and sys.stdin.isatty() and sys.stdout.isatty():
        interview(workspace, name, tx)
    spec, target, folder = place(workspace, name, model, root)
    if target.exists() or target.is_symlink():
        raise ValueError(f"{spec['target']} already exists. Correct it with --change \"what to change\", "
                         "move it or choose another target")
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    if fresh:
        (folder / "state.json").unlink(missing_ok=True)
    print(f"MODAI SSD · {Path(model).name} · {name} → {spec['target']}", flush=True)
    started = time.monotonic()
    deadline = started + minutes * 60
    state_file = folder / "state.json"
    prior = json.loads(state_file.read_text()) if state_file.is_file() else {}
    report = prior.get("report")
    ready = browser_ready()
    if not ready:
        print(tx("Uyarı · Tarayıcı kurulu değil, sayfan denenmeden yazılır. Önce kur: modai ssd setup",
                 "Warning · No browser is installed, so your checks cannot run. Install it first: "
                 "modai ssd setup"), flush=True)
    elif report and not report["browser"]:
        report = None  # the saved page was never tried
    renewed = bool(report)

    def renew(state):
        if renewed and state["repairs"] >= REPAIRS:
            state["repairs"] = 0  # an explicit new run gets a new repair budget
    if not report or report["problems"]:
        report = with_model(model, spec, folder, deadline, minutes, lambda builder: builder.run(), tx, renew)
        if report is None:
            return 1
    if report["problems"]:
        print(f"Web · FAIL · {report['passed']}/{report['total']}\n- " + "\n- ".join(report["problems"]))
        print(tx("Taslak projeye yazılmadı · ", "The draft was not written to the project · ") + str(folder / "draft.html"))
        return 1
    deliver(folder, spec, target)
    if report["browser"]:
        print(f"Web · PASS · {report['passed']}/{report['total']} " + tx("tarayıcı denetimi", "browser checks"))
    else:
        print(tx("Web · Yalnızca sözdizimi denetlendi. Tarayıcı denemesi için: modai ssd setup",
                 "Web · Only the syntax was checked. For browser checks: modai ssd setup"))
    print(f"{target} · {time.monotonic() - started:.0f} s")
    return 0
