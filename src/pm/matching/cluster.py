"""Group scored pairs into consistent entities (Member 2). Produces Assignments (3.4) and ReviewItems (3.5)."""

from __future__ import annotations

import datetime as dt
from collections import defaultdict
from dataclasses import dataclass
from typing import Any

import networkx as nx
import numpy as np
import pandas as pd
from rapidfuzz.distance import JaroWinkler
from sklearn.cluster import AgglomerativeClustering

from pm.contracts import ASSIGNMENT_COLUMNS, REVIEW_COLUMNS, check_columns
from pm.matching.review import build_review_reason
from pm.matching.train import Model


@dataclass(frozen=True)
class ClusterConfig:
    """Thresholds and constraints for entity clustering and review routing."""

    t_link: float = 0.65
    t_strong: float = 0.85
    t_low: float = 0.35
    max_size: int = 8

    @classmethod
    def from_mapping(cls, cfg: dict[str, Any] | ClusterConfig | None) -> ClusterConfig:
        if cfg is None:
            return cls()
        if isinstance(cfg, ClusterConfig):
            return cfg
        return cls(
            t_link=float(cfg.get("t_link", 0.65)),
            t_strong=float(cfg.get("t_strong", 0.85)),
            t_low=float(cfg.get("t_low", 0.35)),
            max_size=int(cfg.get("max_cluster_size", cfg.get("max_size", 8))),
        )


def _to_str(val: Any) -> str | None:
    if val is None or (isinstance(val, float) and np.isnan(val)) or pd.isna(val):
        return None
    s = str(val).strip()
    return s if s else None


def _to_date(val: Any) -> dt.date | None:
    if val is None or (isinstance(val, float) and np.isnan(val)) or pd.isna(val):
        return None
    if isinstance(val, dt.datetime):
        return val.date()
    if isinstance(val, dt.date):
        return val
    ts = pd.to_datetime(val, errors="coerce")
    return None if pd.isna(ts) else ts.date()


def _same_or_similar_first_name(rec_l: dict[str, Any], rec_r: dict[str, Any]) -> bool:
    fn_l = _to_str(rec_l.get("first_name"))
    fn_r = _to_str(rec_r.get("first_name"))
    fc_l = _to_str(rec_l.get("first_canonical"))
    fc_r = _to_str(rec_r.get("first_canonical"))
    if fc_l and fc_r and fc_l == fc_r:
        return True
    if not fn_l or not fn_r:
        return True
    if fn_l == fn_r:
        return True
    if (len(fn_l) == 1 and fn_r.startswith(fn_l)) or (len(fn_r) == 1 and fn_l.startswith(fn_r)):
        return True
    return float(JaroWinkler.similarity(fn_l, fn_r)) >= 0.85


def violates_cannot_link(rec_l: dict[str, Any], rec_r: dict[str, Any]) -> str | None:
    """Hard cannot-link rules (Section 11.4)."""
    if not rec_l or not rec_r:
        return None

    g_l = (_to_str(rec_l.get("gender")) or "U").upper()
    g_r = (_to_str(rec_r.get("gender")) or "U").upper()
    different_first = not _same_or_similar_first_name(rec_l, rec_r)
    if g_l in {"M", "F"} and g_r in {"M", "F"} and g_l != g_r and different_first:
        return "cannot-link: conflicting gender and different first name"

    dob_l = _to_date(rec_l.get("dob"))
    dob_r = _to_date(rec_r.get("dob"))
    if dob_l and dob_r and dob_l != dob_r and different_first:
        is_dm_swap = (
            dob_l.year == dob_r.year
            and dob_l.day == dob_r.month
            and dob_l.month == dob_r.day
        )
        if not is_dm_swap:
            digit_diffs = sum(
                c1 != c2 for c1, c2 in zip(dob_l.strftime("%Y%m%d"), dob_r.strftime("%Y%m%d"))
            )
            if digit_diffs > 1:
                return "cannot-link: DOB differs by >1 digit and different first name"

    return None


def _split_component(
    nodes: list[str],
    pair_probs: dict[tuple[str, str], float],
    cannot_link_pairs: set[tuple[str, str]],
    t_link: float,
) -> list[list[str]]:
    """Re-cluster a risky component using average-linkage agglomerative clustering."""
    n = len(nodes)
    if n <= 1:
        return [nodes]

    dist = np.ones((n, n), dtype=float)
    np.fill_diagonal(dist, 0.0)
    for i in range(n):
        for j in range(i + 1, n):
            key = (min(nodes[i], nodes[j]), max(nodes[i], nodes[j]))
            if key in cannot_link_pairs:
                d = 10.0
            elif key in pair_probs:
                d = max(0.0, 1.0 - pair_probs[key])
            else:
                d = 1.0
            dist[i, j] = dist[j, i] = d

    clustering = AgglomerativeClustering(
        n_clusters=None,
        metric="precomputed",
        linkage="average",
        distance_threshold=max(1e-6, 1.0 - t_link),
    )
    labels = clustering.fit_predict(dist)
    groups: dict[int, list[str]] = defaultdict(list)
    for node, lbl in zip(nodes, labels):
        groups[int(lbl)].append(node)
    return list(groups.values())


def cluster(
    record_ids: list[str],
    scored: pd.DataFrame,
    cfg: dict[str, Any] | ClusterConfig | None = None,
    *,
    records: pd.DataFrame | None = None,
    features: pd.DataFrame | None = None,
    model: Model | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Cluster scored pairs into consistent entities (3.4) and review items (3.5)."""
    conf_cfg = ClusterConfig.from_mapping(cfg)
    unique_ids = list(dict.fromkeys(str(r) for r in record_ids))
    if not unique_ids:
        return (
            pd.DataFrame(columns=ASSIGNMENT_COLUMNS),
            pd.DataFrame(columns=REVIEW_COLUMNS),
        )

    rec_lookup: dict[str, dict[str, Any]] = {}
    if records is not None and not records.empty:
        for row in records.to_dict(orient="records"):
            rec_lookup[str(row["record_id"])] = {
                **row,
                "dob": _to_date(row.get("dob")),
            }

    feat_lookup: dict[tuple[str, str], dict[str, Any]] = {}
    contrib_lookup: dict[tuple[str, str], np.ndarray] = {}
    if features is not None and not features.empty:
        contribs = model.predict_contrib(features) if model is not None else None
        for idx, row in enumerate(features.to_dict(orient="records")):
            pair = (
                min(str(row["record_id_l"]), str(row["record_id_r"])),
                max(str(row["record_id_l"]), str(row["record_id_r"])),
            )
            feat_lookup[pair] = row
            if contribs is not None:
                contrib_lookup[pair] = contribs[idx]

    pair_probs: dict[tuple[str, str], float] = {}
    if not scored.empty:
        keep_floor = min(conf_cfg.t_low, conf_cfg.t_link)
        relevant = scored[scored["prob"] >= keep_floor]
        for id_l, id_r, prob_val in zip(
            relevant["record_id_l"].astype(str),
            relevant["record_id_r"].astype(str),
            relevant["prob"].astype(float),
        ):
            if id_l == id_r:
                continue
            key = (id_l, id_r) if id_l < id_r else (id_r, id_l)
            if key not in pair_probs or prob_val > pair_probs[key]:
                pair_probs[key] = prob_val

    cannot_link_pairs: set[tuple[str, str]] = set()
    cannot_link_reasons: dict[tuple[str, str], str] = {}
    if rec_lookup:
        for key, prob in pair_probs.items():
            if prob < conf_cfg.t_link:
                continue
            reason = violates_cannot_link(rec_lookup.get(key[0], {}), rec_lookup.get(key[1], {}))
            if reason:
                cannot_link_pairs.add(key)
                cannot_link_reasons[key] = reason

    graph = nx.Graph()
    graph.add_nodes_from(unique_ids)
    for (id_l, id_r), prob in pair_probs.items():
        if prob >= conf_cfg.t_link and (id_l, id_r) not in cannot_link_pairs and id_l in graph and id_r in graph:
            graph.add_edge(id_l, id_r, prob=prob)

    # Pull any low-scoring contradiction edges inside connected components (>=3 nodes) so
    # chains like Father <-> Sparse <-> Son (where Father <-> Son scored ~0.0) get split.
    comp_id_by_node: dict[str, int] = {}
    comps_list = [sorted(c) for c in nx.connected_components(graph)]
    for cid, nodes in enumerate(comps_list):
        if len(nodes) >= 3:
            for n in nodes:
                comp_id_by_node[n] = cid
    if comp_id_by_node and not scored.empty:
        low_mask = (
            (scored["prob"] < conf_cfg.t_low)
            & scored["record_id_l"].astype(str).isin(comp_id_by_node)
            & scored["record_id_r"].astype(str).isin(comp_id_by_node)
        )
        for id_l, id_r, prob_val in zip(
            scored.loc[low_mask, "record_id_l"].astype(str),
            scored.loc[low_mask, "record_id_r"].astype(str),
            scored.loc[low_mask, "prob"].astype(float),
        ):
            if comp_id_by_node[id_l] == comp_id_by_node[id_r] and id_l != id_r:
                key = (id_l, id_r) if id_l < id_r else (id_r, id_l)
                if key not in pair_probs:
                    pair_probs[key] = prob_val

    final_clusters: list[list[str]] = []
    cut_pairs: dict[tuple[str, str], str] = {}

    for nodes in comps_list:
        if len(nodes) == 1:
            final_clusters.append(nodes)
            continue

        internal_probs = [data["prob"] for _, _, data in graph.subgraph(nodes).edges(data=True)]
        min_edge = min(internal_probs) if internal_probs else 1.0
        has_contradiction = len(nodes) >= 3 and any(
            pair_probs.get((nodes[i], nodes[j]), 1.0) < conf_cfg.t_low
            for i in range(len(nodes))
            for j in range(i + 1, len(nodes))
        )
        if len(nodes) > conf_cfg.max_size or min_edge < conf_cfg.t_strong or has_contradiction:
            subclusters = _split_component(nodes, pair_probs, cannot_link_pairs, conf_cfg.t_link)
            node_to_sub: dict[str, int] = {}
            for sub_idx, sub in enumerate(subclusters):
                final_clusters.append(sorted(sub))
                for n in sub:
                    node_to_sub[n] = sub_idx
            for i in range(len(nodes)):
                for j in range(i + 1, len(nodes)):
                    pair = (nodes[i], nodes[j])
                    if (
                        pair in pair_probs
                        and pair_probs[pair] >= conf_cfg.t_link
                        and node_to_sub[nodes[i]] != node_to_sub[nodes[j]]
                    ):
                        cut_pairs[pair] = "cluster split (weak internal link or oversized component)"
        else:
            final_clusters.append(nodes)

    final_clusters.sort(key=lambda grp: grp[0])

    assignment_rows: list[dict[str, Any]] = []
    for entity_idx, grp in enumerate(final_clusters, start=1):
        if len(grp) == 1:
            conf = 1.0
        else:
            edge_probs = [
                pair_probs[(grp[i], grp[j])]
                for i in range(len(grp))
                for j in range(i + 1, len(grp))
                if (grp[i], grp[j]) in pair_probs
            ]
            conf = float(min(edge_probs)) if edge_probs else float(conf_cfg.t_link)
        for rec_id in grp:
            assignment_rows.append(
                {
                    "record_id": rec_id,
                    "entity_id": entity_idx,
                    "confidence": max(0.0, min(1.0, conf)),
                }
            )

    assignments_df = check_columns(
        pd.DataFrame(assignment_rows, columns=ASSIGNMENT_COLUMNS),
        ASSIGNMENT_COLUMNS,
        "Assignments",
    )

    review_rows: list[dict[str, Any]] = []
    feat_cols = model.feature_columns if model is not None else None
    for pair, prob in sorted(pair_probs.items()):
        cut_reason = None
        if pair in cannot_link_pairs and prob >= conf_cfg.t_link:
            cut_reason = cannot_link_reasons[pair]
        elif pair in cut_pairs:
            cut_reason = cut_pairs[pair]
        elif conf_cfg.t_low <= prob < conf_cfg.t_link:
            cut_reason = None
        else:
            continue

        reason = build_review_reason(
            feat_row=feat_lookup.get(pair),
            feature_columns=feat_cols,
            contribs=contrib_lookup.get(pair),
            rec_l=rec_lookup.get(pair[0]),
            rec_r=rec_lookup.get(pair[1]),
            prob=prob,
            cut_reason=cut_reason,
        )
        review_rows.append(
            {
                "record_id_l": pair[0],
                "record_id_r": pair[1],
                "prob": prob,
                "reason": reason,
            }
        )

    review_df = check_columns(
        pd.DataFrame(review_rows, columns=REVIEW_COLUMNS),
        REVIEW_COLUMNS,
        "ReviewItems",
    )
    return assignments_df, review_df
