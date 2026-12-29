"""Isolated verification phase helpers."""
from __future__ import annotations

from typing import Any
import re
import json
import hashlib
import os
import time
from pathlib import Path
from modai.quality.test_plan import discover_commands

VISUAL_SUFFIXES = (".html", ".htm", ".css", ".js", ".mjs", ".jsx", ".ts", ".tsx", ".vue", ".svelte", ".svg",
                   ".png", ".jpg", ".jpeg", ".gif", ".webp", ".avif")


class VerificationPhase:
    def _verification_key(self) -> str | None:
        # Only reuse local static gates, never arbitrary tests with environment,
        # network, timing or external-state dependencies. Bounded full-content hash.
        if discover_commands(self.workspace) or not self.contract.static_site:
            return None
        digest = hashlib.sha256()
        used = 0
        count = 0
        excluded = {'.git', '.venv', 'node_modules', '__pycache__', '.pytest_cache', '.modai', '.run', '.benchmark_run'}
        try:
            for root, dirs, files in os.walk(self.workspace, followlinks=False):
                from pathlib import Path
                base = Path(root)
                if any((base / d).is_symlink() for d in dirs if d not in excluded):
                    return None
                dirs[:] = sorted(d for d in dirs if d not in excluded
                                 and not (base / d).is_symlink()
                                 and (base / d).resolve() != self.run_dir.resolve())
                for name in sorted(files):
                    path = base / name
                    if path.is_symlink():
                        return None
                    used += path.stat().st_size
                    count += 1
                    if used > 5_000_000 or count > 1000:
                        return None
                    digest.update(str(path.relative_to(self.workspace)).encode())
                    digest.update(b'\0')
                    digest.update(path.read_bytes())
                    digest.update(b'\0')
        except OSError:
            return None
        digest.update(json.dumps(sorted(self.coding_tools.mutated_paths)).encode())
        return digest.hexdigest()

    def _verify(self) -> Any:
        baseline = self.coding_tools.protected
        if baseline is not None or self.review_case:
            from modai.quality.independent import integrity
            from modai.quality.project import VerificationReport
            check = integrity(self.workspace, baseline or {})
            if check.verdict == "PASS" and self.probes and self.probes.get("audit_line"):
                # Reject a still-crashing edit before paying for an entire suite.
                # A green preflight never replaces the independent checks below.
                from modai.quality.probes import run_cases
                check = run_cases(self.workspace, self.probes, self.privacy_profile,
                                  self.allow_project_commands)
            if check.verdict == "PASS" and self.review_case:
                if self.coding_tools.mutated_paths and getattr(self, "release_for_tests", None):
                    self.release_for_tests()
                from modai.quality.review import replay
                from modai.core.solution_selection import observe_replay
                check = replay(self.workspace, baseline or {}, self.review_case,
                               trusted=self.allow_project_commands, deadline=self.deadline)
                observe_replay(self, check)
            if check.verdict == "FAIL":
                report = VerificationReport("FAIL", [check], 0, sorted(self.coding_tools.mutated_paths))
                self.session.append({"type": "verification", "report": report.as_dict()})
                self.events.emit("verification_finished", **report.as_dict())
                return report
        key = None if self.probes or self.review_case or getattr(self, "parent_contracts", []) else self._verification_key()
        cached = getattr(self, '_verification_cache', None)
        if (key and cached and cached[0] == key and cached[2].verdict == 'PASS'
                and time.monotonic() - cached[1] < 30):
            self.events.emit('verification_reused', sequence=cached[2].sequence, reason='unchanged content hash')
            return cached[2]
        options = {"pytest_node": self.review_case["node"]} if self.review_enabled and self.review_case else {}
        changed = sorted(self.coding_tools.mutated_paths)
        learned, remembered = [], []
        experience = None
        if (self.allow_project_commands and baseline and self.review_project and changed
                and not os.getenv("PYTEST_ADDOPTS") and not os.getenv("MODAI_REVIEW_MAX_TESTS")):
            from modai.quality.impact import prioritize
            excluded = set()
            if self.review_case:
                from modai.quality.review import review_group
                for case in review_group(self.review_case):
                    excluded.update(case.get("nodes", [case["node"]]))
            from modai.quality.change_history import ChangeHistory
            from modai.quality.regression_memory import remembered_tests
            from modai.core.evidence_memory import failed_nodes
            experience = ChangeHistory(self.review_project, self.workspace, baseline, changed, self.privacy_profile)
            learned = experience.ranked(excluded)
            first = [entry["node"] for entry in learned]
            recalled = remembered_tests(self.review_project, self.run_dir.parent, baseline, changed,
                                        self.privacy_profile, excluded.union(first))[:3 - len(first)]
            recent = failed_nodes(self.review_project, self.run_dir.parent, baseline, changed,
                                  excluded.union(first, recalled), self.privacy_profile)[:3 - len(first) - len(recalled)]
            remembered = first + recent + recalled
            priority = remembered + prioritize(self.workspace, changed, baseline, self.privacy_profile,
                                               excluded.union(remembered), limit=4 - len(remembered))
            if priority:
                options["priority"] = priority
        memory = getattr(self, "patch_memory", None)
        signature = memory.signature(changed) if memory else None
        if memory and memory.rejected(signature):
            from modai.quality.project import CheckResult, VerificationReport
            rejection = CheckResult("repeated_patch", "FAIL", [
                "This exact candidate already failed a protected pytest test on this revision. "
                "Change the implementation. Tests were not rerun."])
            report = VerificationReport("FAIL", [rejection], 0, changed)
            self.session.append({"type": "verification", "report": report.as_dict()})
            self.events.emit("verification_finished", **report.as_dict())
            return report
        report = self.verifier.verify(changed, **options)
        if getattr(self, "transfer", None) and changed and report.verdict == "PASS":
            from .transfer import validate_candidate
            transfer_check = validate_candidate(self)
            report.checks.append(transfer_check)
            if transfer_check.verdict != "PASS":
                report.verdict = "FAIL"
        if remembered:
            for item in report.checks:
                if item.name == "pytest_impact":
                    item.details["remembered"] = remembered
                    if learned:
                        item.details["change_history"] = learned
        if self.review_case:
            report.checks.append(check)
        if (report.verdict == "PASS" and getattr(self, "wrong_inputs", True) and self.allow_project_commands
                and any(str(path).endswith(".py") for path in changed)
                and any(item.name.startswith("pytest") and item.verdict == "PASS" for item in report.checks)):
            from modai.quality.input_probe import demand, probe
            from modai.quality.project import CheckResult
            # Only a task that asks for it: on correct services without such a sentence the check found crashes too.
            found = probe(self.workspace, self.task) if demand(self.task) else {"cases": 0}
            if found["cases"]:
                report.checks.append(CheckResult("wrong_inputs", "FAIL" if found["failures"] else "PASS", found["failures"][:4],
                                                 {"cases": found["cases"], "notes": found["notes"][:4]}))
                if found["failures"]:
                    report.verdict = "FAIL"
        if (report.verdict == 'PASS' and self.max_write_chars > 4000
                and 'landing-page-design' in self.active_skills):
            from modai.quality.calibration import calibrate
            from modai.quality.project import CheckResult
            try:
                calibration = calibrate(self.workspace, self.run_dir / 'visual-calibration')
                errors = [f"{item['viewport']}: text {failure['text']!r} contrast {failure['contrast']} < {failure['minimum']}. Adjust foreground/background colors."
                          for item in calibration['viewports'] for failure in item['contrast_failures']]
                partial = any(item['unmeasured_texts'] for item in calibration['viewports'])
                report.checks.append(CheckResult('text_contrast', 'FAIL' if errors else 'SKIP' if partial else 'PASS', errors, calibration))
                if errors:
                    report.verdict = 'FAIL'
            except Exception as exc:
                report.checks.append(CheckResult('text_contrast', 'FAIL', [f'Contrast evidence unavailable: {exc}']))
                report.verdict = 'FAIL'
        visual_check = next((check for check in report.checks if check.name == 'visual_design'), None)
        rendered = any(c.name == 'browser_quality' and c.verdict == 'PASS' for c in report.checks)
        # A page is reviewed only when this run changed something that can change how it looks: a hello.txt
        # task in a folder with a website showed "VISUAL UNAVAILABLE" for a page nobody touched.
        looks = not changed or any(path.lower().endswith(VISUAL_SUFFIXES) for path in changed)
        if report.verdict == 'PASS' and self.visual_review_enabled and rendered and looks:
            from modai.quality.visual import review, screenshot_digest
            if visual_check is None:
                from modai.quality.project import CheckResult
                visual_check = CheckResult("visual_design", "UNAVAILABLE")
                report.checks.append(visual_check)
            digest = screenshot_digest(self.workspace)
            polish = getattr(self, "_polish_pending", None)
            if not digest:
                self._visual_result = {"verdict": "UNAVAILABLE", "reason": "Screenshots unavailable"}
                self._visual_digest = None
            elif polish is not None and (getattr(self, "_polish_finished", False)
                                         or digest == getattr(self, "_visual_digest", None) or self._looks_unchanged()):
                # The polish round left the page looking the same: asking the jury again would cost a review and
                # return the same notes. Deliver with them instead.
                self._polish_pending = None
                self._visual_digest = digest
                self._visual_result = {"verdict": "PASS", "score": polish.get("score"), "blocking_changes": [],
                                       "notes": list(polish.get("elevations", [])),
                                       "reason": ("The polish round is over; the jury's notes stay."
                                                  if getattr(self, "_polish_finished", False) else
                                                  "The polish round changed nothing visible; the jury's notes stay.")}
                self.events.emit('visual_review_finished', **self._visual_result)
            elif digest != getattr(self, "_visual_digest", None):
                self._visual_digest = digest
                # Two reviews for a local vision model (each costs this computer); four for a cloud reviewer.
                limit = 4 if getattr(self.runtime, "provider", "") == "cloud" else 2
                if self._visual_attempts < limit:
                    self.events.emit('visual_review_started', attempt=self._visual_attempts + 1)
                    self._visual_result, response = review(self.runtime, self.workspace, self.task,
                                                                attempt=self._visual_attempts)
                    self._visual_attempts += 1
                    self._polish_pending = None
                    self._keep_reviewed_screens()
                    result = self._visual_result
                    polished = getattr(self, "_polish_rounds", 0)
                    if (result.get("verdict") == "PASS" and result.get("elevations")
                            and isinstance(result.get("score"), int) and result["score"] < 8 and polished < 2):
                        # No defects, but the jury sees a better page: one polish round, at most two.
                        self._polish_rounds = polished + 1
                        self._polish_pending = dict(result)
                        self._visual_result = result = {**result, "verdict": "FAIL",
                                                        "blocking_changes": list(result["elevations"])}
                    elif result.get("verdict") == "PASS" and result.get("elevations"):
                        self._visual_result = result = {**result, "notes": list(result["elevations"])}
                    if (result.get("verdict") == "FAIL" and self._visual_attempts >= limit
                            and getattr(self.runtime, "provider", "") == "cloud"):
                        # The last review the run may have. Observed (a dental site): the repair turns ran out
                        # after it, before any later check could apply the past-the-limit rule, and a page whose
                        # deterministic checks all passed ended as NEEDS ATTENTION. Deliver it now, with the notes.
                        self._visual_result = result = {
                            "verdict": "PASS", "score": result.get("score"), "blocking_changes": [],
                            "notes": list(result.get("blocking_changes", [])) + list(result.get("elevations", []))}
                    if (self._visual_attempts >= 2 and result.get("verdict") == "FAIL" and "elevations" not in result
                            and isinstance(result.get("score"), int) and result["score"] >= 7):
                        # After one polish round a good page is delivered; the jury's remaining taste notes stay
                        # visible instead of blocking the work.
                        self._visual_result = {"verdict": "PASS", "score": result["score"], "blocking_changes": [],
                                               "notes": list(result.get("blocking_changes", []))}
                    if response:
                        self._model_calls += 1
                        self._record_usage(response)
                    self.events.emit('visual_review_finished', **self._visual_result)
                elif self._visual_result.get("verdict") != "FAIL":
                    self._visual_result = {"verdict": "UNAVAILABLE", "reason": "Visual review limit reached"}
                elif getattr(self.runtime, "provider", "") == "cloud":
                    # Observed: an elegant, finished site was held for 8 repair turns because the jury kept calling
                    # taste a defect. Past the review limit, with every deterministic check passing (overflow,
                    # contrast, links, console), the page is delivered and the jury's last points stay as notes.
                    last = self._visual_result
                    self._visual_result = {"verdict": "PASS", "score": last.get("score"), "blocking_changes": [],
                                           "notes": list(last.get("blocking_changes", [])) + list(last.get("elevations", []))}
                else:
                    self._visual_result = {"verdict": "FAIL", "blocking_changes": [
                        f"Visual review failed {limit} times. Current screenshots require a new review."]}
        if visual_check is not None and report.verdict == "PASS":
            if self._visual_result.get('verdict') == 'FAIL':
                visual_check.verdict = 'FAIL'
                visual_check.errors = ([str(x) for x in self._visual_result.get('blocking_changes', [])]
                                       or ['Visual review failed; inspect screenshots'])
                visual_check.details = dict(self._visual_result)
                report.verdict = 'FAIL'
            elif self._visual_result.get('verdict') == 'PASS':
                visual_check.verdict = 'PASS'
                visual_check.details = dict(self._visual_result)
            else:
                self._visual_result = {'verdict': 'UNAVAILABLE',
                    'reason': self._visual_result.get('reason', 'No capable independent vision review was run')}
                visual_check.details = dict(self._visual_result)
        if self.probes:
            from modai.quality.probes import run_cases
            check = run_cases(self.workspace, self.probes, self.privacy_profile, self.allow_project_commands)
            if check.details.get("failures") and not getattr(self, "_reduced_once", False):
                from modai.quality.shrink import reduce_failure
                self._reduced_once = True
                reduced = reduce_failure(self.workspace, self.probes, check, self.privacy_profile,
                                         self.allow_project_commands)
                if reduced:
                    check.details["reduced_failure"] = reduced
                    check.errors.insert(0, "Reproduced separately: " + reduced["error"])
            report.checks.append(check)
            if check.verdict == "FAIL":
                report.verdict = "FAIL"
        for contract in getattr(self, "parent_contracts", []):
            from modai.quality.probes import run_cases
            parent = run_cases(self.workspace, contract, self.privacy_profile, self.allow_project_commands)
            parent.name = "parent_acceptance"
            report.checks.append(parent)
            if parent.verdict != "PASS":
                report.verdict = "FAIL"
        if self.work_plan:
            from modai.core.work_plan import missing_targets
            from modai.quality.project import CheckResult
            missing = missing_targets(self.work_plan, self.coding_tools.mutated_paths, self.workspace)
            if missing:
                report.checks.append(CheckResult("work_plan", "FAIL",
                    [f"required file is missing or empty: {name}" for name in missing]))
                report.verdict = "FAIL"
        if baseline is not None:
            check = integrity(self.workspace, baseline)
            report.checks.append(check)
            if check.verdict == "FAIL":
                report.verdict = "FAIL"
            elif experience is not None and report.verdict == "FAIL":
                saved = experience.remember(report.checks)
                if saved:
                    self.events.emit("test_failure_learned", associations=saved)
            if memory and check.verdict == "PASS":
                memory.observe(signature, changed, report)
        if (self.coding_tools.checkpoints and not self.independent and report.verdict == "PASS"
                and any(c.verdict == "PASS" and c.name in {"acceptance", "pytest", "go test", "cargo test", "browser_quality",
                                                             "npm test", "pnpm test", "yarn test", "bun test"}
                        for c in report.checks)):
            self.coding_tools.checkpoints.verified(self.coding_tools.mutated_paths)
        self.session.append({"type": "verification", "report": report.as_dict()})
        self.events.emit("verification_finished", **report.as_dict())
        self._verification_cache = (key, time.monotonic(), report)
        return report


    def _keep_reviewed_screens(self) -> None:
        """Copy the screenshots the jury just saw, to tell later whether a polish round changed anything visible."""
        import shutil
        target = Path(self.run_dir) / "visual-reviewed"
        try:
            target.mkdir(parents=True, exist_ok=True)
            for name in ("mobile.png", "desktop.png"):
                shutil.copyfile(self.workspace / ".modai" / "browser" / name, target / name)
        except OSError:
            pass

    def _looks_unchanged(self, tolerance: float = 0.005) -> bool:
        """True when both screenshots differ from the reviewed ones in under half a percent of their pixels."""
        from tools.browser_gate import image_difference
        reviewed = Path(self.run_dir) / "visual-reviewed"
        for name in ("mobile.png", "desktop.png"):
            if not (reviewed / name).is_file():
                return False
            difference = image_difference(reviewed / name, self.workspace / ".modai" / "browser" / name)
            if difference is None or difference >= tolerance:
                return False
        return True

    def _verification_message(self, report: Any, *, proactive: bool = False) -> dict[str, Any]:
        if report.verdict == "PASS":
            content = (
                "CHECKPOINT: current repository passes deterministic quality gates. "
                "Continue implementing any remaining parts of the objective, or return a final summary if done."
            )
        else:
            exact = (
                "\n".join(f"- {item}" for item in report.errors[:30])
                or "- required evidence is missing"
            )
            label = "CHECKPOINT" if proactive else "VALIDATION"
            content = (
                f"{label} FAILED.\n{exact}\n"
                "Repair only these exact current failures. "
                "Do not reread unchanged files unless a targeted line is required."
            )
        return {"role": "user", "content": content}


    @staticmethod
    def _is_structural_failure(report: Any) -> bool:
        """Return True when repair requires creating missing files (needs write).

        Targeted failures (CSS overflow, lint error on existing file) need only edit.
        Structural failures (missing artifact file) need write as well.
        """
        for check in report.checks:
            if check.verdict != "PASS":
                for err in check.errors:
                    low = err.lower()
                    if (
                        "required file is missing" in low
                        or "missing or empty" in low
                        or "not found" in low
                        or "missing asset" in low
                        or "missing script" in low
                    ):
                        return True
        return False


    def _nowrap_rules(self, selector: str) -> list[dict[str, Any]]:
        """CSS rules for `selector`'s classes that set flex-wrap: nowrap, with file and line, inside @media too."""
        names = re.findall(r"\.([\w-]+)", selector) or re.findall(r"#([\w-]+)", selector)
        found: list[dict[str, Any]] = []
        for source in sorted(self.workspace.glob("**/*.css"))[:20]:
            try:
                text = source.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            for match in re.finditer(r"([^{}]+)\{([^{}]*)\}", text):
                head, body = match.group(1), match.group(2)
                if "nowrap" not in body or not any(re.search(r"[.#]" + re.escape(n) + r"(?![\w-])", head) for n in names):
                    continue
                line = text.count("\n", 0, match.start(1) + len(head) - len(head.lstrip())) + 1
                found.append({"file": source.relative_to(self.workspace).as_posix(), "line": line,
                              "code": (head.strip() + " {" + body.rstrip() + "\n}")[:400]})
        return found[:4]

    def _resolve_css_selector(self, selector: str) -> dict[str, Any] | None:
        """Given a DOM selector like 'table.tools-table', find likely CSS source location.

        Search priority:
          1. Exact full selector in .css files
          2. Class name in .css files
          3. ID in .css files
          4. <style> blocks in .html files

        HTML body class attributes are NOT treated as CSS source.
        Returns a snippet of the declaration block if found.
        """
        # Extract class names and ID from selector
        class_names = re.findall(r"\.([\w-]+)", selector)
        id_match = re.search(r"#([\w-]+)", selector)

        candidates: list[tuple[int, str, int, int, str]] = []
        # priority bucket: 0=exact-full-selector, 1=class-in-css, 2=id-in-css, 3=style-block

        css_files = sorted(self.workspace.glob("**/*.css"))
        html_files = sorted(self.workspace.glob("**/*.html"))

        def _extract_block(file_lines: list[str], rule_line: int) -> str:
            """Extract the CSS declaration block starting at rule_line (1-based)."""
            result: list[str] = []
            in_block = False
            depth = 0
            for i, line in enumerate(file_lines[max(0, rule_line - 1):rule_line + 40], rule_line):
                result.append(f"  {i}: {line}")
                if "{" in line:
                    depth += line.count("{")
                    in_block = True
                if "}" in line:
                    depth -= line.count("}")
                    if in_block and depth <= 0:
                        break
            return "\n".join(result)

        for source_file in css_files:
            try:
                text = source_file.read_text(encoding="utf-8", errors="replace")
                file_lines = text.splitlines()
            except OSError:
                continue
            rel = str(source_file.relative_to(self.workspace))

            # 1. Exact full selector (e.g. "table.tools-table" or ".tools-table")
            for test_sel in ([selector] + [f".{c}" for c in class_names]):
                pattern = re.compile(
                    re.escape(test_sel) + r"\s*[{,]",
                    re.MULTILINE,
                )
                for m in pattern.finditer(text):
                    line_no = text[: m.start()].count("\n") + 1
                    snippet = _extract_block(file_lines, line_no)
                    priority = 0 if test_sel == selector else 1
                    candidates.append((priority, rel, line_no, line_no + 15, snippet))

            # 2. ID search
            if id_match:
                pattern = re.compile(
                    r"#" + re.escape(id_match.group(1)) + r"\s*[{,]",
                    re.MULTILINE,
                )
                for m in pattern.finditer(text):
                    line_no = text[: m.start()].count("\n") + 1
                    snippet = _extract_block(file_lines, line_no)
                    candidates.append((2, rel, line_no, line_no + 15, snippet))

        # 3. <style> blocks in HTML (lowest priority)
        for source_file in html_files:
            try:
                text = source_file.read_text(encoding="utf-8", errors="replace")
                file_lines = text.splitlines()
            except OSError:
                continue
            rel = str(source_file.relative_to(self.workspace))

            # Only search inside <style>...</style>
            for style_m in re.finditer(r"<style[^>]*>(.*?)</style>", text, re.S | re.I):
                style_content = style_m.group(1)
                style_start_line = text[: style_m.start(1)].count("\n")
                for cls in class_names:
                    pattern = re.compile(r"\." + re.escape(cls) + r"\s*[{,]", re.MULTILINE)
                    for m in pattern.finditer(style_content):
                        line_no = style_start_line + style_content[: m.start()].count("\n") + 1
                        snippet = _extract_block(file_lines, line_no)
                        candidates.append((3, rel, line_no, line_no + 15, snippet))

        if not candidates:
            return None

        candidates.sort(key=lambda c: (c[0], c[2]))  # priority first, then line number
        _, best_file, best_start, best_end, best_snippet = candidates[0]
        return {
            "file": best_file,
            "start_line": best_start,
            "end_line": best_end,
            "snippet": best_snippet,
        }


    def _build_repair_context(self, report: Any) -> str:
        """Build a structured JSON repair context for the model.

        Enriches browser_quality failures with CSS source location so the model
        can make a single targeted edit instead of re-reading the whole codebase.
        """
        ctx: dict[str, Any] = {
            "mode": "REPAIR",
            "failures": [],
        }

        for check in report.checks:
            if check.verdict != "FAIL":
                continue

            failure: dict[str, Any] = {"validator": check.name, "errors": []}

            if check.name == "browser_quality":
                for err in check.errors[:5]:
                    entry: dict[str, Any] = {"message": err}

                    # Try to extract overflow diagnostic
                    sel_m = re.search(r"likely offender:\s*([^\s(]+)", err)
                    meas_m = re.search(
                        r"element width\s+(\d+)px.*?overflow\s+(\d+)px", err
                    )
                    vp_m = re.search(r"(\d+)>(\d+)", err)

                    if sel_m:
                        raw_selector = sel_m.group(1)
                        entry["selector"] = raw_selector
                        resolution = self._resolve_css_selector(raw_selector)
                        if resolution:
                            entry["source"] = {
                                "file": resolution["file"],
                                "start_line": resolution["start_line"],
                                "end_line": resolution["end_line"],
                            }
                            entry["current_code"] = resolution["snippet"]
                        if meas_m:
                            entry["measurements"] = {
                                "element_width_px": int(meas_m.group(1)),
                                "overflow_px": int(meas_m.group(2)),
                            }
                            if vp_m:
                                entry["measurements"]["viewport_width_px"] = int(vp_m.group(2))
                        row_m = re.search(r"Cause: its flex row\s+([^\s(]+)", err)
                        if row_m:
                            # The row that will not wrap is the cause; show every rule that sets it to nowrap.
                            row_selector = row_m.group(1)
                            entry["cause"] = {"selector": row_selector, "rules": self._nowrap_rules(row_selector)}
                            entry["recommended_actions"] = [
                                f"set 'flex-wrap: wrap' on '{row_selector}' in every rule listed under cause, "
                                f"or lower 'min-width' on '{raw_selector}'"
                            ]
                        elif "box-sizing: content-box" in err:
                            entry["recommended_actions"] = [
                                f"add 'box-sizing: border-box' to '{raw_selector}' (padding and border are "
                                "added to its width now); do not change max-width or overflow"
                            ]
                        else:
                            entry["recommended_actions"] = [
                                f"add 'max-width: 100%' and 'overflow-x: auto' to "
                                f"'{raw_selector}' or wrap it in an overflow-x:auto container"
                            ]

                    failure["errors"].append(entry)

            else:
                failure["errors"] = [{"message": e} for e in check.errors[:10]]

            ctx["failures"].append(failure)

        repair_json = json.dumps(ctx, indent=2, ensure_ascii=False)
        return (
            repair_json
            + "\n\nMake the smallest targeted edit that fixes the listed failures.\n"
            "Do not redesign unrelated code. Do not inspect unrelated files."
        )
