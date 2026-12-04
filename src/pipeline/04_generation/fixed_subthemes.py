"""US6: one fixed set of sub-themes per theme, counted inside any filter.

The sub-themes and the comments linked to them come from the whole-survey
summary. A filter only decides which of those comments are in the selection,
so the names never change and every number is a plain count: no model call,
the same answer every time, for any group size.

Pure functions: no I/O, no model.
"""
from __future__ import annotations

TONE_KEYS = ("positive", "negative", "neutral", "unrated", "comments")


def ids_by_evidence(baseline_evidence: list[dict]) -> dict[str, str]:
    """Position label (E0001) of the whole-survey list -> stable comment id."""
    return {
        str(item.get("evidence_id")): str(item.get("id"))
        for item in baseline_evidence or []
        if item.get("evidence_id") and item.get("id") is not None
    }


def resolve_members(manifest: list[dict], baseline_evidence: list[dict]) -> dict[str, list[str]]:
    """Sub-theme name -> its comments as stable ids, in manifest order.

    The summary stores positions in the whole-survey list; a filtered list has
    other positions, so positions are turned into ids once, here. A position
    that no longer exists is dropped.
    """
    id_of = ids_by_evidence(baseline_evidence)
    members: dict[str, list[str]] = {}
    for item in manifest or []:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip()
        if not name:
            continue
        ids = members.setdefault(name, [])
        for evidence_id in item.get("evidence_ids") or []:
            comment_id = id_of.get(str(evidence_id).strip())
            if comment_id and comment_id not in ids:
                ids.append(comment_id)
    return members


def tone_counts(rows: list[dict]) -> dict[str, int]:
    """US3 counting: a mixed comment counts once as positive and once as negative."""
    counts = dict.fromkeys(TONE_KEYS, 0)
    for row in rows:
        counts["comments"] += 1
        counts["positive"] += bool(row.get("positive"))
        counts["negative"] += bool(row.get("negative"))
        counts["neutral"] += bool(row.get("neutral"))
        counts["unrated"] += not row.get("rated", True)
    return counts


def _shares(counts: list[int]) -> list[int]:
    """Whole percentages that add up to 100 (largest remainder; ties keep list order)."""
    total = sum(counts)
    if total <= 0:
        return [0 for _ in counts]
    raw = [count * 100 / total for count in counts]
    shares = [int(value) for value in raw]
    order = sorted(range(len(counts)), key=lambda i: raw[i] - shares[i], reverse=True)
    for i in order[: 100 - sum(shares)]:
        shares[i] += 1
    return shares


def derive_rows(
    subthemes: list[str],
    members: dict[str, list[str]],
    group_ids: set[str],
    tone: dict[str, dict[str, dict]] | None = None,
) -> list[dict]:
    """One row per fixed sub-theme, in the fixed order, counted inside the group.

    `tone[name]` maps comment id -> that comment's stored US3 label row. A
    sub-theme without stored labels gets no `sentiment`, never a made-up split.
    """
    group = set(group_ids or ())
    in_group = [[cid for cid in members.get(name, []) if cid in group] for name in subthemes]
    counts = [len(ids) for ids in in_group]
    rows = []
    for name, ids, count, share in zip(subthemes, in_group, counts, _shares(counts)):
        row = {
            "subtheme": name,
            "mentions": count,
            "quote_count": count,
            "percentage": share,
            "doc_percentage": int(round(count * 100 / len(group))) if group else 0,
        }
        labels = (tone or {}).get(name)
        if labels:
            row["sentiment"] = tone_counts([labels[cid] for cid in ids if cid in labels])
        rows.append(row)
    return rows


def restrict_quote_sentiments(
    rows: list[dict], id_of: dict[str, str], group_ids: set[str]
) -> tuple[list[dict], dict[str, int]]:
    """Keep the labelled comments that are in the group, and count them again."""
    kept = [row for row in rows or [] if id_of.get(str(row.get("evidence_id"))) in group_ids]
    return kept, tone_counts(kept)
