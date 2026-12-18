# Terminal tour

A pre-release check of the real `modai` terminal, run against a local model.

```bash
python3 -m venv .tour && .tour/bin/pip install pyte
.tour/bin/python scripts/tour/run_tour.py --model lmstudio:google/gemma-4-e2b
.tour/bin/python scripts/tour/run_tour.py --model lmstudio:google/gemma-4-e2b --online --keep /tmp/tour
```

`run_tour.py` creates a small coffee-shop website in a throwaway folder. It runs the working copy's `run.sh` in a pseudo-terminal with the English interface, and walks through the steps a user takes:

- the menu and a question about MODAI;
- a project question and a documentation answer;
- `/ask`, the `/` command list, `/keep`, `/network` and `/model`;
- a file task with its receipt and `/undo`;
- `/unload` and `/selftest`;
- a second session in the same folder: the restored conversation, `/forget` and `/keep off`.

`--online` adds weather, a follow-up question and an exchange rate.

Each step passes only when MODAI's own markers are on screen, such as "Goal met", "undone" or "Answered from local documentation". Any Python traceback, or any Turkish letter on an English screen apart from place names, fails the step. The model's wording is never judged.

`--keep DIR` saves every screen with its colours (`first.shots.json`, `reopen.shots.json`) and `report.json`. The video pipelines animate these recordings, so a release video always shows the release as it ran.
