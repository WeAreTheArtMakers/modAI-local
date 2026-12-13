"""Independent task-only perspectives before one authorized writer."""

import json
from concurrent.futures import ThreadPoolExecutor
from modai.security import redact
from providers import contains_obvious_secret

ROLES = {
    "architecture": "Propose the smallest maintainable design and its interfaces.",
    "testing": "Identify edge cases and concrete regression tests.",
    "compatibility": "Check backward compatibility and data migration concerns.",
    "reliability": "Identify likely failure modes, recovery and resource constraints.",
}


def consult(runtime, task, count, workers, account):
    if count not in range(1, 5) or not 1 <= workers <= count:
        raise ValueError("Expected 1–4 advisors")
    if runtime.provider == "cloud" and contains_obvious_secret(task):
        raise ValueError("Secret found in advisor task")
    roles = list(ROLES)[:count]

    structured = runtime.provider == "local" and runtime.model.startswith("lmstudio:")
    schema = {
        "type": "object",
        "properties": {"advice": {"type": "string"}},
        "required": ["advice"],
        "additionalProperties": False,
    }

    def ask(role):
        return runtime.generate(
            [
                {
                    "role": "system",
                    "content": ROLES[role]
                    + " Give one actionable sentence of at most 25 words. No tools. You have not inspected files.",
                },
                {"role": "user", "content": redact(task[:1800])},
            ],
            [],
            max_output_tokens=768 if structured else 320,
            response_format=schema if structured else None,
            stream_override=False,
            think_override=False,
        )

    memos = {}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {role: pool.submit(ask, role) for role in roles}
        for role, future in futures.items():
            try:
                response = future.result()
            except (RuntimeError, TimeoutError, OSError, ValueError):
                continue
            account(response, runtime.provider)
            if (
                not response.truncated
                and not response.tool_calls
                and response.content.strip()
            ):
                text = response.content.strip()
                if structured:
                    try:
                        parsed = json.loads(text)
                    except ValueError:
                        continue
                    if not isinstance(parsed, dict) or not isinstance(
                        parsed.get("advice"), str
                    ):
                        continue
                    text = parsed["advice"].strip()
                if text:
                    memos[role] = redact(text)[:300]
    if not memos and runtime.provider == "cloud":
        raise RuntimeError(
            "No complete advisor reports. Inspect provider connectivity and limits."
        )
    return memos
