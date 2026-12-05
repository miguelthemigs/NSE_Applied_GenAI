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


def _percent(part: int, whole: int) -> int:
    """Whole percentage, halves rounded up like the dashboard (JavaScript Math.round).

    Plain rounding, not a forced total of 100: equal counts must show equal
    percentages, or a report reads "1 comment 15%" next to "1 comment 14%".
    """
    return int(part * 100 / whole + 0.5) if whole > 0 else 0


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
    total = sum(len(ids) for ids in in_group)
    rows = []
    for name, ids in zip(subthemes, in_group):
        count = len(ids)
        row = {
            "subtheme": name,
            "mentions": count,
            "quote_count": count,
            "percentage": _percent(count, total),
            "doc_percentage": _percent(count, len(group)),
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
