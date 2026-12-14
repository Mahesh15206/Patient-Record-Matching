"""Train the pair classifier with an entity-grouped split (Member 2)."""

from __future__ import annotations

import datetime as dt
import json
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.impute import SimpleImputer
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import GroupKFold, GroupShuffleSplit
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from pm.matching.features import FEATURE_COLUMNS, NameStats


def _git_sha() -> str:
    try:
        out = subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"],
            stderr=subprocess.DEVNULL,
            text=True,
        ).strip()
        return out or "local"
    except (OSError, subprocess.SubprocessError):
        return "local"


def default_model_version() -> str:
    return f"{dt.datetime.now(dt.UTC).strftime('%Y%m%d')}-{_git_sha()}"


def _sigmoid(x: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-np.clip(x, -30.0, 30.0)))


def _rule_scores(df: pd.DataFrame) -> np.ndarray:
    """Hand-weighted baseline rule score mapped to [0, 1]."""
    score = np.full(len(df), -2.5, dtype=float)

    first_jw = df.get("first_jw", pd.Series(0.0, index=df.index)).fillna(0.0).to_numpy()
    first_canon = df.get("first_canonical_eq", pd.Series(0.0, index=df.index)).fillna(0.0).to_numpy()
    first_init = df.get("first_initial_match", pd.Series(0.0, index=df.index)).fillna(0.0).to_numpy()
    last_jw = df.get("last_jw", pd.Series(0.0, index=df.index)).fillna(0.0).to_numpy()
    swapped = df.get("name_swapped", pd.Series(0.0, index=df.index)).fillna(0.0).to_numpy()
    dob_exact = df.get("dob_exact", pd.Series(0.0, index=df.index)).fillna(0.0).to_numpy()
    dob_swap = df.get("dob_dm_swap_eq", pd.Series(0.0, index=df.index)).fillna(0.0).to_numpy()
    dob_1dig = df.get("dob_one_digit_diff", pd.Series(0.0, index=df.index)).fillna(0.0).to_numpy()
    phone_exact = df.get("phone_exact", pd.Series(0.0, index=df.index)).fillna(0.0).to_numpy()
    member_eq = df.get("member_exact_or_suffix", pd.Series(0.0, index=df.index)).fillna(0.0).to_numpy()
    addr_ratio = df.get("address_token_set_ratio", pd.Series(0.0, index=df.index)).fillna(0.0).to_numpy()
    gender_conflict = df.get("gender_conflict", pd.Series(0.0, index=df.index)).fillna(0.0).to_numpy()

    first_strong = np.maximum(first_jw, np.maximum(first_canon * 0.95, first_init * 0.85))
    score += 2.2 * (dob_exact > 0.5)
    score += 1.6 * (dob_swap > 0.5)
    score += 1.0 * (dob_1dig > 0.5)
    score += 2.0 * (last_jw >= 0.90) + 0.8 * ((last_jw >= 0.78) & (last_jw < 0.90))
    score += 1.8 * (first_strong >= 0.85) + 0.6 * ((first_strong >= 0.70) & (first_strong < 0.85))
    score += 2.2 * (swapped > 0.5)
    score += 1.8 * (phone_exact > 0.5)
    score += 1.5 * (member_eq > 0.5)
    score += 0.8 * (addr_ratio >= 0.85)
    score -= 3.5 * (gender_conflict > 0.5)

    return _sigmoid(score)


@dataclass
class Model:
    """Unified wrapper for rule, logistic regression, and LightGBM pair models."""

    model_type: str
    feature_columns: list[str]
    model_version: str
    trained_at: str
    booster: lgb.Booster | None = None
    sklearn_pipe: Pipeline | None = None
    calibrator: IsotonicRegression | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def _feature_frame(self, features: pd.DataFrame) -> pd.DataFrame:
        out = pd.DataFrame(index=features.index)
        for col in self.feature_columns:
            if col in features.columns:
                out[col] = pd.to_numeric(features[col], errors="coerce")
            else:
                out[col] = np.nan
        return out

    def predict_proba(self, features: pd.DataFrame) -> np.ndarray:
        if features.empty:
            return np.array([], dtype=float)
        x = self._feature_frame(features)
        if self.model_type == "rules":
            probs = _rule_scores(x)
        elif self.model_type == "logistic":
            if self.sklearn_pipe is None:
                raise RuntimeError("Logistic model is not fitted.")
            probs = self.sklearn_pipe.predict_proba(x)[:, 1]
        elif self.model_type == "lightgbm":
            if self.booster is None:
                raise RuntimeError("LightGBM booster is not fitted.")
            probs = np.asarray(self.booster.predict(x), dtype=float)
        else:
            raise ValueError(f"Unsupported model_type: {self.model_type}")

        if self.calibrator is not None:
            probs = np.asarray(self.calibrator.transform(probs), dtype=float)
        return np.clip(probs, 0.0, 1.0)

    def predict_contrib(self, features: pd.DataFrame) -> np.ndarray | None:
        if self.model_type != "lightgbm" or self.booster is None or features.empty:
            return None
        x = self._feature_frame(features)
        contribs = np.asarray(self.booster.predict(x, pred_contrib=True), dtype=float)
        return contribs[:, : len(self.feature_columns)]

    def feature_importance(self, importance_type: str = "gain") -> pd.DataFrame:
        if self.model_type != "lightgbm" or self.booster is None:
            return pd.DataFrame(columns=["feature", "importance"])
        vals = self.booster.feature_importance(importance_type=importance_type)
        df = pd.DataFrame({"feature": self.feature_columns, "importance": vals})
        return df.sort_values("importance", ascending=False).reset_index(drop=True)

    def save(
        self,
        model_path: str | Path = "models/model.txt",
        meta_path: str | Path = "models/model_meta.json",
        extra_meta: dict[str, Any] | None = None,
    ) -> None:
        m_path = Path(model_path)
        meta_p = Path(meta_path)
        m_path.parent.mkdir(parents=True, exist_ok=True)
        meta_p.parent.mkdir(parents=True, exist_ok=True)

        if self.booster is not None:
            self.booster.save_model(str(m_path))
        elif not m_path.exists():
            m_path.write_text(f"# non-lgbm model: {self.model_type}\n", encoding="utf-8")

        payload = {
            "model_type": self.model_type,
            "model_version": self.model_version,
            "trained_at": self.trained_at,
            "commit": _git_sha(),
            "feature_columns": self.feature_columns,
            **self.metadata,
            **(extra_meta or {}),
        }
        meta_p.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    @classmethod
    def load(
        cls,
        model_path: str | Path = "models/model.txt",
        meta_path: str | Path = "models/model_meta.json",
    ) -> Model:
        m_path = Path(model_path)
        meta_p = Path(meta_path)
        if not meta_p.exists():
            raise FileNotFoundError(f"Model metadata not found: {meta_p}")
        meta = json.loads(meta_p.read_text(encoding="utf-8"))
        model_type = meta.get("model_type", "lightgbm")
        feature_cols = list(meta.get("feature_columns", FEATURE_COLUMNS))
        booster = lgb.Booster(model_file=str(m_path)) if (model_type == "lightgbm" and m_path.exists()) else None
        return cls(
            model_type=model_type,
            feature_columns=feature_cols,
            model_version=str(meta.get("model_version", "unknown")),
            trained_at=str(meta.get("trained_at", "")),
            booster=booster,
            metadata=meta,
        )


def save_name_stats(stats: NameStats, path: str | Path = "models/name_stats.json") -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(stats.to_dict(), indent=2), encoding="utf-8")


def load_name_stats(path: str | Path = "models/name_stats.json") -> NameStats:
    p = Path(path)
    if not p.exists():
        return NameStats()
    return NameStats.from_dict(json.loads(p.read_text(encoding="utf-8")))


def split_records_by_entity(
    records: pd.DataFrame,
    entity_col: str = "entity_id",
    n_splits: int = 5,
) -> list[tuple[pd.DataFrame, pd.DataFrame]]:
    """Split records by entity_id (never by pair) to prevent identity leakage."""
    if records.empty:
        return []
    unique_entities = records[entity_col].nunique()
    k = min(n_splits, max(2, int(unique_entities)))
    splitter = GroupKFold(n_splits=k)
    folds: list[tuple[pd.DataFrame, pd.DataFrame]] = []
    for train_idx, val_idx in splitter.split(records, groups=records[entity_col]):
        folds.append((records.iloc[train_idx].copy(), records.iloc[val_idx].copy()))
    return folds


def build_pair_labels_and_groups(
    pairs: pd.DataFrame,
    truth: pd.DataFrame,
) -> tuple[pd.Series, pd.Series]:
    """Label candidate pairs (1 if same true entity) and assign entity group IDs for CV."""
    ent_map = dict(zip(truth["record_id"].astype(str), truth["entity_id"]))
    labels: list[int] = []
    groups: list[str] = []
    for row in pairs.itertuples(index=False):
        e_l = ent_map.get(str(row.record_id_l))
        e_r = ent_map.get(str(row.record_id_r))
        is_pos = int(e_l is not None and e_r is not None and e_l == e_r)
        labels.append(is_pos)
        groups.append(str(e_l if e_l is not None else row.record_id_l))
    return pd.Series(labels, index=pairs.index), pd.Series(groups, index=pairs.index)


def train_model(
    features: pd.DataFrame,
    labels: pd.Series,
    groups: pd.Series,
    *,
    model_type: str = "lightgbm",
    params: dict[str, Any] | None = None,
    calibrate: bool = False,
    model_version: str | None = None,
) -> Model:
    """Train a pair scoring model using entity-grouped validation (Section 3.6 & 10)."""
    version = model_version or default_model_version()
    trained_at = dt.datetime.now(dt.UTC).isoformat()
    feature_cols = [c for c in FEATURE_COLUMNS if c in features.columns] or list(FEATURE_COLUMNS)

    if model_type == "rules":
        return Model(
            model_type="rules",
            feature_columns=feature_cols,
            model_version=version,
            trained_at=trained_at,
        )

    x_all = pd.DataFrame(
        {c: pd.to_numeric(features[c], errors="coerce") for c in feature_cols},
        index=features.index,
    )
    y_all = labels.astype(int)

    if model_type == "logistic":
        # Avoid median imputer warnings when a feature column is completely NaN in tiny fixtures
        x_non_empty = x_all.fillna(x_all.median(numeric_only=True)).fillna(0.0)
        pipe = Pipeline(
            [
                ("imputer", SimpleImputer(strategy="median")),
                ("scaler", StandardScaler()),
                ("clf", LogisticRegression(max_iter=1000, class_weight="balanced", random_state=42)),
            ]
        )
        pipe.fit(x_non_empty, y_all)
        return Model(
            model_type="logistic",
            feature_columns=feature_cols,
            model_version=version,
            trained_at=trained_at,
            sklearn_pipe=pipe,
        )

    if model_type != "lightgbm":
        raise ValueError(f"Unsupported model_type: {model_type}")

    lgb_params: dict[str, Any] = {
        "objective": "binary",
        "metric": "average_precision",
        "learning_rate": 0.05,
        "num_leaves": 31,
        "min_child_samples": 10,
        "subsample": 0.8,
        "colsample_bytree": 0.8,
        "verbose": -1,
        "seed": 42,
    }
    if params:
        lgb_params.update(params)
    num_boost_round = int(lgb_params.pop("n_estimators", 400))

    unique_groups = pd.Series(groups).nunique()
    if unique_groups >= 2 and y_all.nunique() >= 2:
        gss = GroupShuffleSplit(n_splits=1, test_size=0.2, random_state=42)
        tr_idx, va_idx = next(gss.split(x_all, y_all, groups=groups))
        if y_all.iloc[tr_idx].nunique() < 2 or y_all.iloc[va_idx].nunique() < 2:
            tr_idx = np.arange(len(x_all))
            va_idx = None
    else:
        tr_idx = np.arange(len(x_all))
        va_idx = None

    lgb_params["min_child_samples"] = min(
        int(lgb_params.get("min_child_samples", 10)),
        max(2, len(tr_idx) // 6),
    )

    dtrain = lgb.Dataset(x_all.iloc[tr_idx], label=y_all.iloc[tr_idx])
    valid_sets = [dtrain]
    callbacks: list[Any] = []
    if va_idx is not None:
        dval = lgb.Dataset(x_all.iloc[va_idx], label=y_all.iloc[va_idx], reference=dtrain)
        valid_sets.append(dval)
        callbacks.append(lgb.early_stopping(stopping_rounds=40, verbose=False))

    booster = lgb.train(
        lgb_params,
        dtrain,
        num_boost_round=num_boost_round,
        valid_sets=valid_sets,
        callbacks=callbacks,
    )

    calibrator = None
    if calibrate and va_idx is not None and y_all.iloc[va_idx].nunique() >= 2:
        val_raw = np.asarray(booster.predict(x_all.iloc[va_idx]), dtype=float)
        calibrator = IsotonicRegression(out_of_bounds="clip").fit(val_raw, y_all.iloc[va_idx])

    return Model(
        model_type="lightgbm",
        feature_columns=feature_cols,
        model_version=version,
        trained_at=trained_at,
        booster=booster,
        calibrator=calibrator,
    )
