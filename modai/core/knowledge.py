"""Local historical links, grouped by attempt. No prompt text or trace values."""

import re
import sqlite3
from contextlib import closing
from pathlib import Path

from modai.core.decisions import test_file
from modai.security import sensitive_path


class Knowledge:
    def __init__(self, archive):
        self.path = archive.path
        with closing(sqlite3.connect(self.path)) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS links(
                    attempt TEXT, source TEXT, relation TEXT, target TEXT,
                    UNIQUE(attempt, source, relation, target));
                CREATE INDEX IF NOT EXISTS links_target ON links(target);
            """)

    def record(self, run, state, root, profile):
        edges = set()

        def safe(name):
            path = root / name
            return (
                0 < len(name) <= 180
                and not Path(name).is_absolute()
                and ".." not in path.parts
                and path.resolve() == path
                and not sensitive_path(path, root, profile)
                and name.isprintable()
            )

        def function(name, symbol):
            return f"function:{name}:{symbol}"

        source = "run:" + run
        for name in state.get("changed_paths", [])[:25]:
            if safe(name):
                edges.add((source, "edited", "file:" + name))
        for row in state.get("fault_sites", [])[:8]:
            name = row["path"]
            if safe(name):
                target = "file:" + name
                if row.get("function"):
                    fn = function(name, row["function"])
                    edges.add((target, "defines", fn))
                    target = fn
                edges.add((target, "suspected_in", source))
        for link in state.get("data_flow", [])[:6]:
            a, b = link["from"], link["to"]
            if safe(a[0]) and safe(b[0]):
                edges.add((function(a[0], a[2]), "observed_flow", function(b[0], b[2])))
        for rule in state.get("decision_rules", [])[:6]:
            key = rule.split(" ", 1)[0]
            if re.fullmatch(r"[\w.-]+@\d+", key):
                edges.add((source, "recalled", "decision:" + key))
        for name in list(state.get("test_baseline", {}))[:32]:
            if test_file(name) and safe(name):
                edges.add((source, "protected", "test:" + name))
        for check in state.get("verification", {}).get("checks", [])[:20]:
            if check["verdict"] in ("FAIL", "PASS"):
                edges.add(
                    (source, check["verdict"].lower(), "check:" + check["name"][:80])
                )
                for msg in check.get("errors", [])[:4]:
                    for kind in re.findall(
                        r"\b[A-Z]\w{1,48}(?:Error|Exception)\b", str(msg)[:500]
                    ):
                        edges.add((source, "raised", "error:" + kind))
        if not edges:
            return
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            attempt = (
                run
                + "."
                + str(
                    db.execute("SELECT COALESCE(MAX(rowid),0)+1 FROM links").fetchone()[
                        0
                    ]
                )
            )
            db.executemany(
                "INSERT OR IGNORE INTO links VALUES(?,?,?,?)",
                [(attempt, *edge) for edge in sorted(edges)],
            )
            db.execute("""DELETE FROM links WHERE attempt IN
                (SELECT attempt FROM links GROUP BY attempt ORDER BY max(rowid) DESC LIMIT -1 OFFSET 500)""")

    def query(self, text, limit=32):
        terms = list(
            dict.fromkeys(
                t.lower()
                for t in re.findall(r"[\w./-]{3,}", text)
                if "." in t or len(t) > 3
            )
        )[:12]
        if text and not terms:
            return []
        where = (
            " OR ".join("instr(lower(source || ' ' || target),?)" for _ in terms) or "1"
        )
        with closing(sqlite3.connect(self.path)) as db:
            rows = db.execute(
                f"""WITH hits AS (
                 SELECT attempt, max(rowid) AS last FROM links WHERE {where}
                 GROUP BY attempt ORDER BY last DESC LIMIT 5
                 )
                 SELECT attempt,source,relation,target FROM links JOIN hits USING(attempt)
                 ORDER BY last DESC, ({where}) DESC, relation='protected', rowid DESC LIMIT ?""",
                (*terms, *terms, limit),
            ).fetchall()
        return [dict(attempt=a, source=s, relation=r, target=t) for a, s, r, t in rows]
