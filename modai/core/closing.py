"""Tell the user what MODAI checked itself and what only the model claims.

Observed (Qwen4 35B 4-bit, an appointment board): the result began with "All checks pass. The board is complete", while
half of the hidden checks failed. MODAI had only checked that the page opens, fits and can be read.
"""
from __future__ import annotations

import re

PROOF = {
    "pytest": ("projenin testleri geçti", "the project's tests pass"),
    "go test": ("projenin testleri geçti", "the project's tests pass"),
    "cargo test": ("projenin testleri geçti", "the project's tests pass"),
    "acceptance": ("kabul testleri geçti", "the acceptance tests pass"),
    "wrong_inputs": ("{cases} yanlış girdi denendi, program çökmedi", "{cases} wrong inputs were tried without a crash"),
    "browser_quality": ("sayfa dört ekran boyutunda hatasız açılıyor", "the page opens without errors in four screen sizes"),
    "text_contrast": ("yazılar okunabiliyor", "the text is readable"),
}
# Limits and exceptions are what the models missed most, so these sentences come first.
_LIMIT = re.compile(r"\b(?:only|never|not|no|must|unless|except|until|refused?|empty|same|again|every|each|at most|at least|"
                    r"yalnızca|sadece|asla|değil|olmaz|olmamalı|gerekir|hariç|boş|aynı|tekrar|her|en az|en çok|en fazla)\b", re.I)


def sentences(task: str) -> list[str]:
    return [" ".join(s.split()) for s in re.split(r"(?<=[.!?])\s+(?=[^\W\d_a-zçğıöşü])|\n+", task) if len(s.split()) >= 5]


def closing(task: str, verification: dict, *, turkish: bool = False) -> str:
    """Two or three lines under the answer of the model, or an empty text when nothing was checked at all."""
    passed = [c for c in (verification or {}).get("checks", []) if isinstance(c, dict) and c.get("verdict") == "PASS"]
    proof = []
    for check in passed:
        if check.get("name") in PROOF:
            text = PROOF[check["name"]][0 if turkish else 1].format(cases=(check.get("details") or {}).get("cases", 0))
            if text not in proof:
                proof.append(text)
    if not proof:
        return ""
    wishes = sentences(task)
    lines = [("MODAI'nin kendi denetimi: " if turkish else "Checked by MODAI: ") + "; ".join(proof) + "."]
    if len(wishes) >= 3 and "acceptance" not in {c.get("name") for c in passed}:
        first = sorted(range(len(wishes)), key=lambda i: (-len(_LIMIT.findall(wishes[i])) / (len(wishes[i].split()) + 12), i))[:3]
        lines.append(("Yukarıdaki metin modelin kendi iddiasıdır. İsteğin her maddesi ayrıca denetlenmedi. Önce bunları dene:" if turkish else
                      "The text above is the model's own claim. MODAI did not check every point of your task. Try these first:"))
        lines += [f"  {n}. {wishes[i][:220]}{'…' if len(wishes[i]) > 220 else ''}" for n, i in enumerate(sorted(first), 1)]
    return "\n".join(lines)
