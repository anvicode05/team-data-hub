"""Run the data pipeline from the command line (and later from a cloud scheduler).

    python scripts/run_pipeline.py collect  finnhub frankfurter   # only fetch, into raw
    python scripts/run_pipeline.py process  finnhub               # only raw -> clean
    python scripts/run_pipeline.py all                            # both, all providers

Stages are separate commands so each can be run, tested and scheduled on its own:
e.g. prices hourly, news every 4 hours (GNews free tier allows about 100 calls/day).
"""
import argparse
import logging
import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.collectors import finnhub, frankfurter, gnews  # noqa: E402
from app.db import get_conn  # noqa: E402
from app.logging_config import setup_logging  # noqa: E402
from app.processors import process_pending  # noqa: E402

COLLECTORS = {"finnhub": finnhub, "frankfurter": frankfurter, "gnews": gnews}
log = logging.getLogger("pipeline")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("stage", choices=["collect", "process", "all"])
    parser.add_argument("providers", nargs="*", default=list(COLLECTORS))
    args = parser.parse_args(argv)
    setup_logging()

    failures = 0
    with get_conn() as conn, httpx.Client() as client:
        for name in args.providers:
            try:
                if args.stage in ("collect", "all"):
                    COLLECTORS[name].collect(conn, client)
                    conn.commit()  # raw data is saved even if processing later fails
                if args.stage in ("process", "all"):
                    process_pending(conn, name)
                    conn.commit()
            except Exception:
                conn.rollback()
                failures += 1
                log.exception("provider run failed", extra={"fields": {"provider": name}})
    return 1 if failures else 0  # non-zero exit code -> the scheduler marks the run as failed


if __name__ == "__main__":
    sys.exit(main())
