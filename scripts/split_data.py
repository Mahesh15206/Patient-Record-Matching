"""Split the generated data into dev / sealed test / history BEFORE any modelling (fixed seed).

    python scripts/split_data.py            # reads data/raw/generated, writes data/splits + data/truth
    python scripts/split_data.py --verify   # regenerate-and-compare: files must match data/splits/manifest.json

Rules
* The split is by HOUSEHOLD, not by record or person: every record of a person, and every twin or family
  member at the same address, lands in the same split. No entity can leak between dev and test, and the
  hard lookalike cases stay together inside the split that evaluates them.
* sealed test ~40,000 records, dev ~20,000 records, history = the rest (data-layer evidence and blocking
  analysis only, never used to fit or tune the model).
* Late-batch records follow their household's split; households first seen in the late batch go to test.
* Source files keep their original formats and carry NO labels. True entity ids live only in data/truth/.
* dev_pairs.csv lists known matching and non-matching dev pairs (all matches; every same-household
  non-match, i.e. twins and family members; namesakes; and random non-matches).
* manifest.json (committed to git) records the seed, the counts and a SHA-256 of every file, so anyone can
  regenerate the data and prove the sealed test set is byte-identical to the one we evaluated on.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import itertools
import json
import random
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from make_synthetic import EXTENSION, ID_COLUMN, SOURCES  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
TARGETS = {"test": 40_000, "dev": 20_000}       # record counts; history takes the rest


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def assign_households(truth: pd.DataFrame, seed: int) -> dict[str, str]:
    """Shuffle households with the seed; fill test, then dev, then history, by record count."""
    main = truth[truth["is_late"] == "0"]
    sizes = main.groupby("household_id").size()
    households = sorted(sizes.index)
    random.Random(seed).shuffle(households)
    split_of, filled = {}, {"test": 0, "dev": 0}
    for hh in households:
        target = next((s for s in ("test", "dev") if filled[s] < TARGETS[s]), "history")
        split_of[hh] = target
        if target != "history":
            filled[target] += int(sizes[hh])
    for hh in sorted(set(truth["household_id"]) - set(split_of)):   # seen only in the late batch
        split_of[hh] = "test"
    return split_of


def _write_source_subset(src: Path, dst: Path, keep_ids: set[str]) -> int:
    dst.parent.mkdir(parents=True, exist_ok=True)
    source = src.name.split(".")[0]
    kept = 0
    if src.suffix == ".jsonl":
        with open(src, encoding="utf-8") as f, open(dst, "w", encoding="utf-8") as out:
            for line in f:
                if f"{source}:{json.loads(line)[ID_COLUMN[source]]}" in keep_ids:
                    out.write(line)
                    kept += 1
        return kept
    with open(src, newline="", encoding="utf-8") as f, open(dst, "w", newline="", encoding="utf-8") as out:
        reader = csv.DictReader(f)
        writer = csv.DictWriter(out, fieldnames=reader.fieldnames)
        writer.writeheader()
        for row in reader:
            if f"{source}:{row[ID_COLUMN[source]]}" in keep_ids:
                writer.writerow(row)
                kept += 1
    return kept


def dev_pairs(dev_truth: pd.DataFrame, seed: int) -> pd.DataFrame:
    """Known matching and non-matching pairs for the dev set."""
    rng = random.Random(seed)
    rows = []
    for _, ids in dev_truth.groupby("true_entity_id")["record_id"]:
        rows += [(a, b, 1, "same_person") for a, b in itertools.combinations(sorted(ids), 2)]
    entity_of = dict(zip(dev_truth["record_id"], dev_truth["true_entity_id"]))
    for _, ids in dev_truth.groupby("household_id")["record_id"]:      # twins and family members
        rows += [(a, b, 0, "same_household") for a, b in itertools.combinations(sorted(ids), 2)
                 if entity_of[a] != entity_of[b]]
    ids = sorted(dev_truth["record_id"])
    n_random = sum(r[2] for r in rows)
    while n_random > 0:
        a, b = sorted(rng.sample(ids, 2))
        if entity_of[a] != entity_of[b]:
            rows.append((a, b, 0, "random"))
            n_random -= 1
    out = pd.DataFrame(rows, columns=["record_id_l", "record_id_r", "is_match", "pair_type"])
    return out.drop_duplicates(["record_id_l", "record_id_r"]).sort_values(["record_id_l", "record_id_r"])


def split(gen_dir: Path, out_dir: Path, truth_dir: Path, seed: int) -> dict:
    truth = pd.read_csv(gen_dir / "truth.csv", dtype=str)
    split_of = assign_households(truth, seed)
    truth["split"] = truth["household_id"].map(split_of)
    files: dict[str, str] = {}
    counts: dict[str, dict] = {}
    truth_dir.mkdir(parents=True, exist_ok=True)
    for name in ("dev", "test", "history"):
        for part, is_late in (("", "0"), ("late_", "1")):
            if part and name == "history":
                continue                     # late history records are not needed for any evaluation
            label = f"{part}{name}"
            sel = truth[(truth["split"] == name) & (truth["is_late"] == is_late)]
            keep = set(sel["record_id"])
            src_folder = gen_dir / ("late_batch" if is_late == "1" else "sources")
            counts[label] = {}
            for source in SOURCES:
                src = src_folder / f"{source}{EXTENSION[source]}"
                dst = out_dir / label / src.name
                counts[label][source] = _write_source_subset(src, dst, keep)
                files[str(dst.relative_to(ROOT))] = _sha(dst)
            tpath = truth_dir / f"{label}_truth.csv"
            sel[["record_id", "true_entity_id", "household_id", "source"]].sort_values("record_id").to_csv(
                tpath, index=False)
            files[str(tpath.relative_to(ROOT))] = _sha(tpath)
    pairs = dev_pairs(truth[(truth["split"] == "dev") & (truth["is_late"] == "0")], seed)
    ppath = truth_dir / "dev_pairs.csv"
    pairs.to_csv(ppath, index=False)
    files[str(ppath.relative_to(ROOT))] = _sha(ppath)

    leaked = set(truth.loc[truth["split"] == "dev", "true_entity_id"]) & set(
        truth.loc[truth["split"] == "test", "true_entity_id"])
    if leaked:
        raise SystemExit(f"split error: {len(leaked)} entities in both dev and test")
    return {
        "seed": seed,
        "unit": "household",
        "records": {k: sum(v.values()) for k, v in counts.items()},
        "records_by_source": counts,
        "entities": {s: int(truth.loc[(truth["split"] == s) & (truth["is_late"] == "0"), "true_entity_id"].nunique())
                     for s in ("dev", "test", "history")},
        "dev_pairs": pairs["pair_type"].value_counts().to_dict(),
        "entities_in_both_dev_and_test": 0,
        "sha256": dict(sorted(files.items())),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--generated", default="data/raw/generated")
    ap.add_argument("--seed", type=int, default=20261215)
    ap.add_argument("--verify", action="store_true", help="re-split and compare against the committed manifest")
    args = ap.parse_args()
    manifest_path = ROOT / "data" / "splits" / "manifest.json"
    manifest = split(ROOT / args.generated, ROOT / "data" / "splits", ROOT / "data" / "truth", args.seed)
    if args.verify:
        committed = json.loads(manifest_path.read_text())
        diff = {k for k in committed["sha256"] if committed["sha256"][k] != manifest["sha256"].get(k)}
        if diff:
            raise SystemExit(f"MISMATCH with committed manifest: {sorted(diff)}")
        print(f"verified: all {len(committed['sha256'])} files match the committed manifest")
        return
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
    print(json.dumps({k: manifest[k] for k in ("records", "entities", "dev_pairs")}, indent=2))


if __name__ == "__main__":
    main()
