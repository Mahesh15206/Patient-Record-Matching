import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import split_data  # noqa: E402
from make_synthetic import generate  # noqa: E402


@pytest.fixture(scope="module")
def split_result(tmp_path_factory):
    root = tmp_path_factory.mktemp("proj")
    generate(3000, root / "gen", seed=5)
    old_root, old_targets = split_data.ROOT, split_data.TARGETS
    split_data.ROOT, split_data.TARGETS = root, {"test": 2000, "dev": 1000}
    try:
        manifest = split_data.split(root / "gen", root / "splits", root / "truth", seed=11)
        again = split_data.split(root / "gen", root / "splits2", root / "truth2", seed=11)
    finally:
        split_data.ROOT, split_data.TARGETS = old_root, old_targets
    return root, manifest, again


def test_no_entity_or_household_in_two_splits(split_result):
    root, manifest, _ = split_result
    truth = {s: pd.read_csv(root / "truth" / f"{s}_truth.csv", dtype=str) for s in ("dev", "test", "history")}
    for col in ("true_entity_id", "household_id"):
        assert not set(truth["dev"][col]) & set(truth["test"][col])
        assert not set(truth["history"][col]) & set(truth["test"][col])
    assert manifest["entities_in_both_dev_and_test"] == 0


def test_split_sizes_and_reproducibility(split_result):
    _, manifest, again = split_result
    assert 2000 <= manifest["records"]["test"] < 2100
    assert 1000 <= manifest["records"]["dev"] < 1100
    # same seed -> identical file hashes (paths differ only by folder name)
    assert list(manifest["sha256"].values()) == list(again["sha256"].values())


def test_source_files_carry_no_labels_and_pairs_are_correct(split_result):
    root, _, _ = split_result
    for f in (root / "splits" / "test").iterdir():
        text = f.read_text()
        assert "true_entity_id" not in text and "P00" not in text   # no entity ids leak into sources
    pairs = pd.read_csv(root / "truth" / "dev_pairs.csv", dtype=str)
    dev = pd.read_csv(root / "truth" / "dev_truth.csv", dtype=str).set_index("record_id")["true_entity_id"]
    same = pairs["record_id_l"].map(dev) == pairs["record_id_r"].map(dev)
    assert (same == (pairs["is_match"] == "1")).all()
    assert {"same_person", "same_household", "random"} <= set(pairs["pair_type"])
