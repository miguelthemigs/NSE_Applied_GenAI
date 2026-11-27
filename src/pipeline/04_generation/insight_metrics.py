import re


def subtheme_mention_rows(subthemes: list, docs: list) -> list:
    if not subthemes or not docs:
        return []

    stopwords = {
        "and",
        "the",
        "for",
        "with",
        "from",
        "that",
        "this",
        "over",
        "into",
        "aan",
        "een",
        "het",
        "van",
        "voor",
        "met",
        "naar",
    }
    normalized_docs = [str(doc).lower() for doc in docs]
    doc_words = [
        set(re.findall(r"[a-zA-ZÀ-ÿ0-9]+", doc))
        for doc in normalized_docs
    ]
    rows = []

    for subtheme in subthemes:
        label = str(subtheme).strip()
        if not label:
            continue

        label_norm = label.lower()
        tokens = [
            token
            for token in re.findall(r"[a-zA-ZÀ-ÿ0-9]+", label_norm)
            if len(token) > 3 and token not in stopwords
        ]
        token_roots = {token[:6] for token in tokens if len(token) > 6}

        mentions = 0
        for doc, words in zip(normalized_docs, doc_words):
            if (
                label_norm in doc
                or any(token in words for token in tokens)
                or any(any(word.startswith(root) for word in words) for root in token_roots)
            ):
                mentions += 1

        rows.append(
            {
                "subtheme": label,
                "mentions": mentions,
                "doc_percentage": int(round((mentions / len(docs)) * 100)),
                "percentage": 0,
            }
        )

    total_mentions = sum(row["mentions"] for row in rows)
    if total_mentions > 0:
        for row in rows:
            row["percentage"] = int(round((row["mentions"] / total_mentions) * 100))

    return rows


def _as_bool(value) -> bool:
    if isinstance(value, str):
        return value.strip().lower() in {"true", "yes", "1"}
    return bool(value)


def subtheme_sentiment(evidence: list, labels: list) -> tuple[list, dict]:
    """US3: turn the model's per-comment labels into rows and counts.

    A mixed comment (positive AND negative) counts once in each, so the totals
    are opinions, not students; `comments` is the number of comments. An ID the
    model skipped is unrated, never silently neutral. Unknown IDs and repeated
    IDs (after the first) are ignored.
    """
    by_id: dict[str, dict] = {}
    for label in labels or []:
        if not isinstance(label, dict):
            continue
        label_id = str(label.get("id") or label.get("evidence_id") or "").strip()
        if label_id and label_id not in by_id:
            by_id[label_id] = label

    rows = []
    counts = {"positive": 0, "negative": 0, "neutral": 0, "unrated": 0, "comments": 0}
    for item in evidence or []:
        evidence_id = str(item.get("evidence_id") or "").strip()
        label = by_id.get(evidence_id)
        positive = bool(label) and _as_bool(label.get("positive"))
        negative = bool(label) and _as_bool(label.get("negative"))
        neutral = bool(label) and not positive and not negative
        rows.append(
            {
                "evidence_id": evidence_id,
                "document": item.get("document"),
                "positive": positive,
                "negative": negative,
                "neutral": neutral,
                "rated": label is not None,
            }
        )
        counts["comments"] += 1
        counts["positive"] += positive
        counts["negative"] += negative
        counts["neutral"] += neutral
        counts["unrated"] += label is None
    return rows, counts
