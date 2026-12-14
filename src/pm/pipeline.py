"""Command-line entry point wiring all stages (Member 2 owns the wiring; stages come from both).

    python -m pm.pipeline load --input data/raw
    python -m pm.pipeline train
    python -m pm.pipeline predict --input data/raw/test.csv --output predictions/predictions.csv
    python -m pm.pipeline evaluate
"""
from __future__ import annotations

import argparse
import logging
import os
import sys

log = logging.getLogger("pm.pipeline")


def run_load(input_dir: str) -> None:
    from pm.ingest.run import run_load as load   # Member 1: adapters -> normalize -> load_records

    batch_id, records = load(input_dir)
    log.info("loaded %d records as batch %s", len(records), batch_id)


def run_train() -> None:
    raise NotImplementedError("train: candidates -> features -> train_model -> save model")


def run_predict(input_path: str, output_path: str) -> None:
    raise NotImplementedError("predict: see PROJECT_PLAN.md section 14")


def run_evaluate() -> None:
    raise NotImplementedError("evaluate: metrics + error analysis -> reports/")


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"), format="%(asctime)s %(name)s %(message)s")
    parser = argparse.ArgumentParser(prog="pm.pipeline")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_load = sub.add_parser("load")
    p_load.add_argument("--input", required=True)
    sub.add_parser("train")
    p_pred = sub.add_parser("predict")
    p_pred.add_argument("--input", required=True)
    p_pred.add_argument("--output", required=True)
    sub.add_parser("evaluate")
    args = parser.parse_args(argv)

    try:
        if args.cmd == "load":
            run_load(args.input)
        elif args.cmd == "train":
            run_train()
        elif args.cmd == "predict":
            run_predict(args.input, args.output)
        elif args.cmd == "evaluate":
            run_evaluate()
    except RuntimeError as exc:   # clear message instead of a traceback for known failures
        log.error("%s", exc)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
