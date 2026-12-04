"""US6: the same data and filters always give the same sub-themes.

Sub-themes are found once, on the whole survey. A filter only decides which of
their linked comments are in the selection, so names never change and the
counts are a plain intersection: no model call, same answer every time, also
for a group of two comments.
"""
from __future__ import annotations

from importlib import import_module
import unittest

try:
    import isolation  # noqa: F401
except ImportError:  # run as tests.test_fixed_subthemes
    from tests import isolation  # noqa: F401

fixed = import_module("src.pipeline.04_generation.fixed_subthemes")

# Whole-survey evidence: position (E-ID) -> stable comment id (Chroma id).
BASELINE = [
    {"evidence_id": "E0001", "id": "c1", "document": "Great internship."},
    {"evidence_id": "E0002", "id": "c2", "document": "Internship far away."},
    {"evidence_id": "E0003", "id": "c3", "document": "Guest speakers were nice, school never called."},
    {"evidence_id": "E0004", "id": "c4", "document": "More guest speakers please."},
]
MANIFEST = [
    {"name": "Internships", "evidence_ids": ["E0001", "E0002", "E0003"]},
    {"name": "Guest speakers", "evidence_ids": ["E0003", "E0004"]},
]
NAMES = ["Internships", "Guest speakers"]


def tone_row(evidence_id, positive, negative, rated=True):
    return {
        "evidence_id": evidence_id,
        "document": f"doc {evidence_id}",
        "positive": positive,
        "negative": negative,
        "neutral": rated and not positive and not negative,
        "rated": rated,
    }


class ResolveMembersTests(unittest.TestCase):
    def test_resolve_members_maps_positions_to_ids(self) -> None:
        members = fixed.resolve_members(MANIFEST, BASELINE)
        self.assertEqual(members, {"Internships": ["c1", "c2", "c3"], "Guest speakers": ["c3", "c4"]})

    def test_unknown_evidence_id_dropped(self) -> None:
        manifest = [{"name": "Internships", "evidence_ids": ["E0001", "E9999", "E0001"]}]
        self.assertEqual(fixed.resolve_members(manifest, BASELINE), {"Internships": ["c1"]})


class DeriveRowsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.members = fixed.resolve_members(MANIFEST, BASELINE)

    def test_counts_are_intersection(self) -> None:
        rows = fixed.derive_rows(NAMES, self.members, {"c1", "c3"})
        self.assertEqual([r["subtheme"] for r in rows], NAMES)
        self.assertEqual([r["mentions"] for r in rows], [2, 1])
        self.assertEqual([r["quote_count"] for r in rows], [2, 1])
        self.assertEqual([r["percentage"] for r in rows], [67, 33])
        self.assertEqual([r["doc_percentage"] for r in rows], [100, 50])

    def test_rows_keep_every_name_even_at_zero(self) -> None:
        rows = fixed.derive_rows(NAMES, self.members, {"c99"})
        self.assertEqual([r["subtheme"] for r in rows], NAMES)
        self.assertEqual([(r["mentions"], r["percentage"], r["doc_percentage"]) for r in rows], [(0, 0, 0), (0, 0, 0)])

    def test_empty_group_has_no_division_by_zero(self) -> None:
        rows = fixed.derive_rows(NAMES, self.members, set())
        self.assertEqual([r["doc_percentage"] for r in rows], [0, 0])

    def test_same_input_same_output(self) -> None:
        tone = {"Internships": {"c1": tone_row("E0001", True, False)}}
        first = fixed.derive_rows(NAMES, self.members, {"c1", "c3", "c4"}, tone)
        second = fixed.derive_rows(NAMES, self.members, {"c4", "c3", "c1"}, tone)
        self.assertEqual(first, second)

    def test_tone_restricted_to_group(self) -> None:
        tone = {
            "Internships": {
                "c1": tone_row("E0001", True, False),
                "c2": tone_row("E0002", False, True),
                "c3": tone_row("E0003", True, True),  # mixed: one of each
            }
        }
        rows = fixed.derive_rows(NAMES, self.members, {"c1", "c3"}, tone)
        self.assertEqual(
            rows[0]["sentiment"],
            {"positive": 2, "negative": 1, "neutral": 0, "unrated": 0, "comments": 2},
        )
        # No stored labels for this sub-theme: no bar, never a made-up split.
        self.assertNotIn("sentiment", rows[1])


class RestrictQuoteSentimentsTests(unittest.TestCase):
    def test_keeps_only_group_comments_and_recounts(self) -> None:
        rows = [tone_row("E0001", True, False), tone_row("E0002", False, True), tone_row("E0003", False, False, rated=False)]
        id_of = fixed.ids_by_evidence(BASELINE)
        kept, counts = fixed.restrict_quote_sentiments(rows, id_of, {"c2", "c3"})
        self.assertEqual([r["evidence_id"] for r in kept], ["E0002", "E0003"])
        self.assertEqual(counts, {"positive": 0, "negative": 1, "neutral": 0, "unrated": 1, "comments": 2})


if __name__ == "__main__":
    unittest.main()
