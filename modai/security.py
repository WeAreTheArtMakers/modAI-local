"""Model-facing privacy checks and bounded diagnostic redaction; not an OS sandbox."""
from __future__ import annotations

import re
import os
import tempfile
from typing import Any
from pathlib import Path


PRIVACY_PROFILES = frozenset({'guarded', 'strict', 'legacy'})
_SENSITIVE_NAMES = frozenset({'.npmrc', '.pypirc', '.netrc', '.envrc', 'id_rsa', 'id_ed25519',
                              'credentials.json', 'service-account.json', 'known_hosts'})
_SENSITIVE_DIRS = frozenset({'.ssh', '.aws', '.gnupg', '.codex', '.modai', '.run'})
_KEY_ASSIGNMENT = re.compile(r'(?i)\b([a-z0-9_]*(?:password|passwd|secret|api[_-]?key|access[_-]?token|auth[_-]?token|authorization))\b(\s*[:=]\s*)([^\s,;]+)')
_TOKEN = re.compile(r'\b(?:(?:sk|rk|pk)-|gsk_|gh[pousr]_|github_pat_)[A-Za-z0-9_-]{16,}\b|\bAIza[0-9A-Za-z_-]{20,}\b')
_BEARER = re.compile(r'(?i)\bBearer\s+[A-Za-z0-9._~+/=-]{12,}')
_PRIVATE_KEY = re.compile(r'-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----')


def sensitive_path(path: Path, workspace: Path, profile: str = 'guarded') -> bool:
    if profile == 'legacy':
        return False
    try:
        parts = path.resolve().relative_to(workspace.resolve()).parts
    except ValueError:
        return True
    for part in parts:
        name = part.lower()
        if name in _SENSITIVE_NAMES or name in _SENSITIVE_DIRS:
            return True
        if name == '.env' or name.endswith('.env') or (name.startswith('.env.') and name not in {'.env.example', '.env.sample', '.env.template'}):
            return True
        if name.endswith(('.pem', '.key', '.p12', '.pfx', '.p8', '.kdbx')):
            return True
        if profile == 'strict' and (name.startswith('.') and name not in {'.gitignore', '.editorconfig', '.github'}
                                    or any(term in name for term in ('secret', 'credential', 'password', 'token'))):
            return True
    return False


def redact(text: str) -> str:
    text = _PRIVATE_KEY.sub('[REDACTED PRIVATE KEY]', text)
    text = _TOKEN.sub('[REDACTED TOKEN]', text)
    text = _BEARER.sub('Bearer [REDACTED]', text)
    return _KEY_ASSIGNMENT.sub(lambda match: match.group(1) + match.group(2) + '[REDACTED]', text)


# Values that are code and hold no secret: ?, %s, :name, a type, a comparison, a call or attribute without a literal.
_CODE_VALUE = re.compile(
    r"""(?x) (?: \? | %s | %\(\w+\)s | :[a-z_]+ | \{[a-z_]*\} | (["'])\1
      | (?:str|string|String|bytes|bool|boolean|int|number|Optional|None|null|undefined|True|False|true|false)(?:\[\w*\]?)?
      | (?:await\ )?(?:self|this|req|request|body|data|form|params|args|config|settings|user|row|os|process|env|payload|options)
        (?:\.[A-Za-z_]+)+
      | (?:[A-Za-z_]+\.)*[A-Za-z_]+\[(["'])[A-Za-z_]{1,40}\2\]
      | (?:[A-Za-z_]+\.)*(?:get|getenv)\((["'])[A-Za-z_]{1,40}\3\)?
      | (?:[A-Za-z_]+\.)*[A-Za-z_]+\((?:[A-Za-z_]+[.(])*[A-Za-z_]*(?:\((["'])[A-Za-z_]{1,40}\4)?
    ) [)\]}"'`:]* """)


def redact_code(text: str) -> str:
    """Mask secrets, but keep code such as "password = ?" readable, for the model that has to edit it on this computer.

    Observed: a security task showed SET password = [REDACTED] to the writer. It copied that line and all six edits failed.
    Cloud requests still pass through redact().
    """
    text = _PRIVATE_KEY.sub('[REDACTED PRIVATE KEY]', text)
    text = _TOKEN.sub('[REDACTED TOKEN]', text)
    text = _BEARER.sub('Bearer [REDACTED]', text)
    def mask(match):
        value = match.group(3)
        if re.fullmatch(r'=+|=?>', value) or _CODE_VALUE.fullmatch(value):
            return match.group(0)
        return match.group(1) + match.group(2) + '[REDACTED]'
    return _KEY_ASSIGNMENT.sub(mask, text)


def writes_mask(current: str, new: str) -> bool:
    """True when new text would replace a hidden value of this file with the word [REDACTED]."""
    return "[REDACTED" in new and "[REDACTED" not in current and "[REDACTED" in redact_code(current)


def restore_masked(text: str, old: str, new: str) -> tuple[str, str]:
    """Put the hidden values of the file back into an edit that was copied from a masked view. Nothing is shown."""
    if '[REDACTED]' not in old or old in text:
        return old, new
    found = list(re.finditer(r'([^\s,;]+)'.join(map(re.escape, old.split('[REDACTED]'))), text))
    if len(found) != 1 or redact_code(found[0].group(0)) != old:
        return old, new
    values = list(found[0].groups())
    if new.count('[REDACTED]') > len(values):
        return old, new
    return found[0].group(0), re.sub(r'\[REDACTED\]', lambda _: values.pop(0), new)


def redact_data(value: Any, clean=redact) -> Any:
    if isinstance(value, str):
        return clean(value)
    if isinstance(value, dict):
        return {key: redact_data(item, clean) for key, item in value.items()}
    if isinstance(value, list):
        return [redact_data(item, clean) for item in value]
    return value


def secure_atomic_text(path: Path, content: str) -> None:
    """Replace one run artifact with a mode-0600 file, without following links."""
    descriptor, temporary = tempfile.mkstemp(prefix=f'.{path.name}.', dir=path.parent)
    try:
        with os.fdopen(descriptor, 'w', encoding='utf-8') as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
