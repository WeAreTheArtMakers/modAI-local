"""Run in a trusted MODAI checkout. Observe reads around unmodified worker requests."""

import argparse
import json
from pathlib import Path
import sys
import time


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("args", nargs=argparse.REMAINDER)
    params = parser.parse_args()
    if (
        not params.args
        or params.args[0] != "--auto-mode"
        or "--cli-contract" not in params.args
    ):
        parser.error(
            "Provide an output file followed by --auto-mode --cli-contract ..."
        )
    sys.path.insert(0, str(Path.cwd()))
    import orchestrator
    from modai.models.metal import ResidentGGUF
    from modai.orchestration.telemetry import owned_usage

    original = ResidentGGUF.ask
    with params.output.open("x", encoding="utf-8") as output:

        def measure(session, stage, prompt, cap):
            start_io = owned_usage(session.client._process)
            start = time.monotonic()
            try:
                return original(session, stage, prompt, cap)
            finally:
                end_io = owned_usage(session.client._process)
                read = end_io[1] - start_io[1] if start_io and end_io else None
                print(
                    json.dumps(
                        dict(
                            stage=stage,
                            read_bytes=read,
                            elapsed_s=round(time.monotonic() - start, 3),
                            rss=end_io[0] if end_io else None,
                        )
                    ),
                    file=output,
                    flush=True,
                )

        ResidentGGUF.ask = measure
        try:
            return orchestrator.main(params.args)
        finally:
            ResidentGGUF.ask = original


if __name__ == "__main__":
    sys.exit(main())
