"""Carry only bounded admission priorities between matching verified Compact workers."""
import re

from modai.core.repair_evidence import verified


def valid(raw):
    if not isinstance(raw, str) or len(raw) > 2048 or not re.fullmatch(r"(?:[0-9]{1,12}:[0-9]{7},){1,64}", raw):
        return False
    keys = raw[:-1].split(",")
    return len(set(keys)) == len(keys) and all(1 << 20 <= int(k.split(":")[1]) <= 4 << 20 for k in keys)


def prepare(search):
    engine = search.engine
    engine.hot_blocks = ""
    engine.residency = search.state["ssd_residency"] = dict(status="idle", learn=search.history["learn"])
    for row in verified(search):
        try:
            hints = row["ssd_residency"]["hot_blocks"]
            if row["compact_experience"]["project_key"] == search.history["project_key"] and valid(hints):
                engine.hot_blocks = hints
                break
        except (TypeError, KeyError):
            continue


def finish(engine):
    if not isinstance(getattr(engine, "log_start", None), int):
        return
    record = engine.residency
    record.update(status="unavailable")
    try:
        path = engine.lab / "native.log"
        if path.is_symlink() or not path.is_file():
            return
        with path.open("rb") as f:
            end = f.seek(0, 2)
            if end - engine.log_start > 2 << 20:
                return
            f.seek(engine.log_start)
            text = f.read(2 << 20).decode("ascii", "replace")
        seeded = re.findall(r"^MODAI residency: seeded=(\d{1,2})$", text, re.M)
        if not seeded and getattr(engine, "record", {}).get("worker_reused"):
            seeded = [0]
        if len(seeded) != 1:
            return
        record.update(status="observed", seeded=int(seeded[0]))
        for layer in ("dense", "compact"):
            rows = re.findall(rf"^MODAI {layer}: .*?\bhits=([0-9]{{1,18}}) saved=([0-9]{{1,18}})", text, re.M)
            record[layer] = dict(samples=len(rows), hits=sum(int(h) for h, _ in rows),
                                 saved_bytes=sum(int(b) for _, b in rows))
        reads = re.findall(r"^MODAI compact: rows=\d+ reads=(\d{1,10}) bytes=(\d{1,15}) hits=", text, re.M)
        if reads:
            record["expert_io"] = dict(reads=sum(int(n) for n, _ in reads),
                                       bytes=sum(int(b) for _, b in reads))
        streams = re.findall(r"^MODAI predictive: issued=(\d{1,9}) used=(\d{1,9}) discarded=(\d{1,9}) "
                             r"failed=(\d{1,9}) bytes=(\d{1,15})$", text, re.M)
        if streams:
            record["predictive"] = dict(zip(("issued", "used", "discarded", "failed", "served_bytes"),
                                            (sum(map(int, column)) for column in zip(*streams))))
        windows = re.findall(r"^MODAI window: staged=(\d{1,15}) partial=(\d{1,9}) wait_us=(\d{1,15}) "
                             r"up=(\d{1,9}) down=(\d{1,9}) skipped=(\d{1,9}) limit=(\d{1,9})$", text, re.M)
        if windows and len(windows) == len(streams):
            names = ("staged_bytes", "partial", "wait_us", "up", "down", "skipped")
            record["window"] = dict(zip(names, (sum(map(int, col)) for col in zip(*windows))))
            record["window"]["last_limit"] = int(windows[-1][-1])
        hot = re.findall(r"^MODAI residency: hot=([0-9:,]+)$", text, re.M)
        if record["learn"] and hot and valid(hot[-1]):
            record.update(hot_blocks=hot[-1])
    except (ValueError, OSError):
        pass
