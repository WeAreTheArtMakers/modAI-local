"""Inspect native CLI login status. Never read a credential store or return raw output."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile


def _paths(workspace):
    roots = {Path.cwd().resolve(), Path(workspace).expanduser().resolve()}
    # The caller may have opened a repository containing its own "codex" or
    # "claude". Do not resolve clients or their interpreters from the project.
    roots.difference_update({Path.home().resolve(), Path("/")})
    entries = [
        *os.get_exec_path(),
        str(Path.home() / ".local/bin"),
        "/Applications/ChatGPT.app/Contents/Resources/codex-cli/bin",
    ]
    dirs = []
    for name in entries:
        path = Path(name)
        if path.is_absolute() and not any(path.resolve().is_relative_to(r) for r in roots):
            dirs.append(str(path))
    return roots, os.pathsep.join(dict.fromkeys(dirs))


def _parse(client, proc):
    if client == "codex":
        lines = (proc.stdout + "\n" + proc.stderr).lower().splitlines()
        if any(line.strip() == "not logged in" for line in lines):
            return "signed_out"
        if not proc.returncode:
            if any(line.strip() in {"logged in using chatgpt", "logged in with chatgpt"} for line in lines):
                return "chatgpt"
            if any("api key" in line for line in lines):
                return "api_key"
        return "unknown"
    try:
        data = json.loads(proc.stdout)
    except (ValueError, RecursionError):
        return "unknown"
    if not isinstance(data, dict):
        return "unknown"
    if data.get("loggedIn") is False:
        return "signed_out"
    if proc.returncode or data.get("loggedIn") is not True:
        return "unknown"
    method = data.get("authMethod")
    if method == "claude.ai" and data.get("apiProvider") == "firstParty":
        return "claude.ai"
    if method in ("api_key", "api_key_helper"):
        return "api_key"
    return "other"


def native_session(client, workspace):
    """Return an allowlisted status and the same executable/environment for a local check."""
    args = {"codex": ["login", "status"], "claude": ["auth", "status", "--json"]}[client]
    try:
        roots, path = _paths(workspace)
        binary = os.getenv(f"MODAI_{client.upper()}_CLI") or shutil.which(client, path=path)
        if not binary:
            return "not_installed", None, {}
        if not Path(binary).is_absolute() or any(Path(binary).resolve().is_relative_to(r) for r in roots):
            return "untrusted_path", None, {}
        # Discard inherited provider keys, custom endpoints and runtime injection options.
        env = {k: os.environ[k] for k in ("HOME", "USER", "TMPDIR", "CODEX_HOME",
                                         "CLAUDE_CONFIG_DIR", "XDG_CONFIG_HOME") if k in os.environ}
        env.update(PATH=path, LANG="en_US.UTF-8", NO_COLOR="1", TERM="dumb")
        with tempfile.TemporaryDirectory(prefix="modai-status-") as cwd:
            proc = subprocess.run([binary, *args], cwd=cwd, env=env, timeout=10,
                                  stdin=subprocess.DEVNULL, capture_output=True,
                                  text=True, encoding="utf-8", errors="replace")
        return _parse(client, proc), binary, env
    except subprocess.TimeoutExpired:
        return "timeout", None, {}
    except (OSError, RuntimeError, ValueError):
        return "unavailable", None, {}


def check_logins(workspace):
    return {c: native_session(c, workspace)[0] for c in ("codex", "claude")}


def show_logins(workspace, language):
    statuses = check_logins(workspace)
    for client, command in (("codex", "codex login"), ("claude", "claude auth login")):
        status = statuses[client]
        hint = f" · {command}" if status == "signed_out" else ""
        print(f"{client} · {status}{hint}")
    if language == "tr":
        print("Yalnızca resmî CLI oturumu kontrol edildi. Model erişimi ve kota sınanmadı. "
              "Bu oturumlar --cloud-coder için kullanılmaz.")
    else:
        print("Native CLI status only. Model access and quota were not tested. "
              "These sessions are separate from --cloud-coder.")
    return 0 if statuses["codex"] == "chatgpt" or statuses["claude"] == "claude.ai" else 1
