"""User-invoked Git operations only. No hooks or changes to the developer's identity."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import subprocess
import sys

BOT = "modai-harness[bot]"
EMAIL = f"371922123+{BOT}@users.noreply.github.com"
TRAILER = f"Co-authored-by: MODAI Harness <{EMAIL}>"
HOME = "https://github.com/WeAreTheArtMakers/modAI-local"
LOGO = "https://avatars.githubusercontent.com/in/6329106?v=4"
BADGE = f'[<img src="{LOGO}" width="18" alt="MODAI"> Assisted by MODAI Harness]({HOME})'


def git(root, *args, data=None):
    return subprocess.run(
        ["git", *args], cwd=root, check=True, input=data, text=True,
        stdout=subprocess.PIPE, timeout=60
    ).stdout


def credited(root, message):
    trailers = git(root, "interpret-trailers", "--parse", data=message)
    return any(
        key.strip().casefold() == "co-authored-by" and value.strip().casefold().endswith(f"<{EMAIL}>")
        for key, _, value in (line.partition(":") for line in trailers.splitlines())
    )


def commit(root, message):
    if not message.strip() or "\x00" in message:
        raise ValueError("A commit message is required")
    if not git(root, "diff", "--cached", "--name-only", "-z", "--"):
        raise ValueError("No staged changes. Review and stage the files you want to commit first.")
    message = message.rstrip() + "\n"
    if not credited(root, message):
        message = git(root, "interpret-trailers", "--trailer", TRAILER, data=message)
    if not credited(root, message):
        raise ValueError("Unable to add MODAI co-author")
    output = git(root, "commit", "-F", "-", data=message)
    if not credited(root, git(root, "log", "-1", "--format=%B")):
        raise ValueError("Commit created but its trailer was removed. Review HEAD before pushing.")
    return output.strip()


def pr_body(body):
    return body.rstrip() if BADGE in body else f"{body.rstrip()}\n\n{BADGE}".strip()


def branch(root):
    name = git(root, "symbolic-ref", "--quiet", "--short", "HEAD").strip()
    if not name or name.startswith("-"):
        raise ValueError("Switch to a named branch before publishing")
    if not credited(root, git(root, "log", "-1", "--format=%B")):
        raise ValueError("HEAD has no MODAI co-author. Existing commits are never rewritten.")
    return name


def contributors(repo):
    """Read the same statistics as the graph including credited co-authors."""
    if not re.fullmatch(r"[A-Za-z0-9.-]+/[A-Za-z0-9_.-]+", repo):
        raise ValueError("Use OWNER/REPO")
    result = subprocess.run(["gh", "api", f"repos/{repo}/stats/contributors"],
                            stdout=subprocess.PIPE, check=True, text=True, timeout=20)
    rows = json.loads(result.stdout or "{}")
    print(f"https://github.com/{repo}/graphs/contributors")
    if not isinstance(rows, list):
        print("Statistics pending. Retry after GitHub finishes computing them.")
        return 2
    for row in rows:
        author = (row.get("author") or {}) if isinstance(row, dict) else {}
        if (isinstance(author, dict) and author.get("login") == BOT
                and author.get("id") == 371922123 and author.get("type") == "Bot"):
            print(f"{BOT} · {row['total']} · {author.get('avatar_url')}")
            return 0
    print("MODAI has not appeared in these contributor statistics yet.")
    return 1


def main(argv, workspace):
    parser = argparse.ArgumentParser(prog="modai github", description="Publish explicitly staged work with MODAI attribution.")
    actions = parser.add_subparsers(dest="action", required=True)
    save = actions.add_parser("commit", help="Commit staged files with a MODAI co-author")
    save.add_argument("-m", "--message", required=True)
    send = actions.add_parser("push", help="Push this branch to its same name, without force")
    send.add_argument("--remote", required=True)
    pr = actions.add_parser("pr", help="Open a draft pull request with the MODAI badge")
    pr.add_argument("--repo", required=True, metavar="OWNER/REPO")
    pr.add_argument("--title", required=True)
    pr.add_argument("--body", default="")
    actions.add_parser("identity", help="Show the co-author and pull request footer")
    stats = actions.add_parser("contributors", help="Check MODAI in the public GitHub contributors graph")
    stats.add_argument("--repo", required=True, metavar="OWNER/REPO")
    args = parser.parse_args(argv)
    root = Path(workspace)
    try:
        if args.action == "identity":
            print(TRAILER, BADGE, sep="\n")
        elif args.action == "contributors":
            return contributors(args.repo)
        elif args.action == "commit":
            print(commit(root, args.message))
        elif args.action == "push":
            name = branch(root)
            if args.remote.startswith("-") or args.remote not in git(root, "remote").splitlines():
                raise ValueError("Choose a configured remote listed by git remote")
            subprocess.run(["git", "push", args.remote, f"HEAD:refs/heads/{name}"], cwd=root, check=True)
        else:
            if not re.fullmatch(r"[A-Za-z0-9.-]+/[A-Za-z0-9_.-]+", args.repo) or not args.title.strip():
                raise ValueError("Provide OWNER/REPO and a pull request title")
            name = branch(root)
            subprocess.run(
                ["gh", "pr", "create", "--draft", "--repo", args.repo, "--head", name,
                 "--title", args.title, "--body-file", "-"],
                cwd=root, text=True, input=pr_body(args.body), check=True,
            )
        return 0
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        print(f"MODAI · {exc}", file=sys.stderr)
        return 1
