"""US6: the same data and filters always give the same sub-themes.

Sub-themes are found once, on the whole survey. A filter only decides which of
their linked comments are in the selection, so names never change and the
counts are a plain intersection: no model call, same answer every time, also
for a group of two comments.
"""
from __future__ import annotations

from importlib import import_module
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

try:
    import isolation  # noqa: F401
except ImportError:  # run as tests.test_fixed_subthemes
    from tests import isolation  # noqa: F401

fixed = import_module("src.pipeline.04_generation.fixed_subthemes")
cache_store = import_module("src.pipeline.04_generation.cache")
generation = import_module("src.pipeline.04_generation.service")
retrieval = import_module("src.pipeline.03_retrieval.service")
llama_cpp_models = import_module("src.pipeline.04_generation.llama_cpp_models")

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

    def test_equal_counts_get_equal_shares(self) -> None:
        # Real data (Teachers, one programme): counts 1, 4, 1, 1 must not read 15% / 14% / 14%.
        names = ["a", "b", "c", "d"]
        members = {"a": ["c1"], "b": ["c2", "c3", "c4", "c5"], "c": ["c6"], "d": ["c7"]}
        rows = fixed.derive_rows(names, members, {f"c{i}" for i in range(1, 8)})
        self.assertEqual([r["percentage"] for r in rows], [14, 57, 14, 14])

    def test_halves_round_up_like_the_dashboard(self) -> None:
        # 1 of 8 = 12.5% -> 13 (JavaScript Math.round), not 12 (Python round-half-even).
        members = {"a": ["c1"]}
        rows = fixed.derive_rows(["a"], members, {f"c{i}" for i in range(1, 9)})
        self.assertEqual(rows[0]["doc_percentage"], 13)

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


# ── Service: every filter shows the fixed sub-themes ─────────────────────────

THEME = "Professional Practice"
# Six comments; programme B is a small group of two (c3, c4).
COMMENTS = [
    ("c1", "A", "Great internship, my supervisor helped me."),
    ("c2", "A", "The internship was far from home."),
    ("c3", "B", "Guest speakers were nice, but school never called me."),
    ("c4", "B", "We need more guest speakers."),
    ("c5", "A", "Networking events were useful."),
    ("c6", "A", "Too few internship places."),
]


def fake_collect(collection, theme_name, *, filters=None, model_id=None):
    """Stands in for the Chroma lookup: the theme's comments matching the filters, in a fixed order."""
    filters = filters or {}
    evidence = [
        {"id": cid, "document": text, "metadata": {"programme": prog}, "evidence_type": "definite",
         "classification_score": 1.0, "distance": 0.1}
        for cid, prog, text in COMMENTS
        if all({"programme": prog}.get(k) == v for k, v in filters.items())
    ]
    return {"evidence": evidence, "frequency": 10, "vector_relevant_count": len(evidence),
            "total_filtered_documents": len(evidence)}


def full_entry(**extra):
    entry = {
        "status": "success", "theme": THEME, "query": THEME, "frequency": 10, "vector_relevant_count": 6,
        "summary": "Whole survey.", "positive_comments": [], "critical_comments": [],
        "student_suggestions": [], "quotes": [text for _, _, text in COMMENTS],
        "filters_applied": {}, "generated_at": "2026-11-27T10:00:00+00:00",
        "subthemes": ["Internships", "Guest speakers"],
        "subtheme_manifest": [
            {"name": "Internships", "description": "", "evidence_ids": ["E0001", "E0002", "E0006"]},
            {"name": "Guest speakers", "description": "", "evidence_ids": ["E0003", "E0004", "E0005"]},
        ],
        # Old keyword count: has nothing to do with the linked comments.
        "subtheme_mentions": [{"subtheme": "Internships", "mentions": 20, "percentage": 95},
                              {"subtheme": "Guest speakers", "mentions": 1, "percentage": 5}],
    }
    entry.update(extra)
    return entry


def sub_entry(name, rows):
    return {
        "status": "success", "theme": THEME, "query": name, "is_subtheme": True, "frequency": 1,
        "vector_relevant_count": len(rows), "summary": f"All students on {name}.",
        "positive_comments": ["p"], "critical_comments": ["c"], "student_suggestions": [],
        "subthemes": [], "subtheme_mentions": [], "quotes": [r["document"] for r in rows],
        "filters_applied": {}, "generated_at": "2026-11-27T11:00:00+00:00",
        "quote_sentiments": rows, "sentiment_counts": fixed.tone_counts(rows),
    }


GUEST_ROWS = [
    {**tone_row("E0003", True, True), "document": COMMENTS[2][2]},
    {**tone_row("E0004", False, True), "document": COMMENTS[3][2]},
    {**tone_row("E0005", True, False), "document": COMMENTS[4][2]},
]


class NoModel:
    def __getattr__(self, name):
        raise AssertionError("US6: a filtered view must never call the model")


class FixedSubthemeServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.cache = {
            generation._cache_key(THEME, {}): full_entry(),
            # An old per-filter summary where the AI invented its own sub-themes for group B.
            generation._cache_key(THEME, {"programme": "B"}): full_entry(
                summary="Group B.", filters_applied={"programme": "B"},
                subthemes=["Guest Speaker Insights", "Support Clarity"],
                subtheme_manifest=[{"name": "Guest Speaker Insights", "evidence_ids": ["E0001"]}],
            ),
        }
        self.sub_cache = {generation._cache_key(THEME, {}, "Guest speakers"): sub_entry("Guest speakers", GUEST_ROWS)}
        for target, name, value in [
            (retrieval, "collect_theme_documents", fake_collect),
            (retrieval, "get_collection", lambda: object()),
            (generation, "load_cache", lambda: self.cache),
            (generation, "load_subtheme_cache", lambda: self.sub_cache),
            (generation, "save_cache", lambda cache: None),
            (generation, "save_subtheme_cache", lambda cache: None),
            (generation, "get_llm_client", lambda provider=None: NoModel()),
        ]:
            self.enterContext(mock.patch.object(target, name, value))

    def summary(self, query=THEME, filters=None):
        return generation.generate_theme_summary(theme_name=THEME, theme_query=query, filters=filters, provider="test")

    def test_filtered_theme_uses_whole_survey_names(self) -> None:
        data = self.summary(filters={"programme": "B"})
        self.assertEqual(data["subthemes"], ["Internships", "Guest speakers"])
        rows = {r["subtheme"]: r for r in data["subtheme_mentions"]}
        self.assertEqual((rows["Internships"]["mentions"], rows["Guest speakers"]["mentions"]), (0, 2))
        self.assertTrue(data["subthemes_fixed"])
        self.assertEqual(data["group_comments"], 2)
        self.assertEqual(data["subtheme_basis"], {"generated_at": "2026-11-27T10:00:00+00:00", "comments": 6})
        # The tone of the group comes from the stored labels: c3 mixed, c4 negative.
        self.assertEqual(rows["Guest speakers"]["sentiment"]["negative"], 2)
        self.assertEqual(rows["Guest speakers"]["sentiment"]["comments"], 2)

    def test_unfiltered_counts_linked_comments_not_keywords(self) -> None:
        rows = {r["subtheme"]: r for r in self.summary()["subtheme_mentions"]}
        self.assertEqual((rows["Internships"]["mentions"], rows["Guest speakers"]["mentions"]), (3, 3))

    def test_small_group_subtheme_never_calls_model(self) -> None:
        data = self.summary("Guest speakers", {"programme": "B"})
        self.assertEqual(data["status"], "success")
        self.assertEqual(data["subtheme_scope"], "filtered")
        self.assertEqual(data["quotes"], [COMMENTS[2][2], COMMENTS[3][2]])
        self.assertIsNone(data["summary"])
        self.assertEqual(data["positive_comments"], [])

    def test_filtered_subtheme_tone_is_restricted(self) -> None:
        data = self.summary("Guest speakers", {"programme": "B"})
        self.assertEqual([r["evidence_id"] for r in data["quote_sentiments"]], ["E0003", "E0004"])
        self.assertEqual(data["sentiment_counts"],
                         {"positive": 1, "negative": 2, "neutral": 0, "unrated": 0, "comments": 2})
        self.assertEqual(data["group_comments"], 2)

    def test_missing_unfiltered_subtheme_is_not_cached(self) -> None:
        data = self.summary("Internships", {"programme": "B"})
        self.assertEqual(data["status"], "not_cached")

    def test_repeat_request_identical(self) -> None:
        for query in (THEME, "Guest speakers"):
            first = json.dumps(self.summary(query, {"programme": "B"}), sort_keys=True)
            second = json.dumps(self.summary(query, {"programme": "B"}), sort_keys=True)
            self.assertEqual(first, second)

    def test_filtered_overview_marks_rows_fixed(self) -> None:
        with (
            mock.patch.object(retrieval, "count_filtered_documents", return_value=2),
            mock.patch.object(retrieval, "filtered_themes_overview", side_effect=lambda cache, f: cache),
        ):
            payload = generation.themes_overview_payload({"programme": "B"})
        theme = payload["themes"][THEME]
        self.assertTrue(theme["subthemes_fixed"])
        self.assertEqual([r["mentions"] for r in theme["subtheme_mentions"]], [0, 2])
        self.assertEqual(theme["subthemes"], ["Internships", "Guest speakers"])

    def test_unready_vector_store_still_serves_the_cached_summary(self) -> None:
        def broken(*args, **kwargs):
            raise RuntimeError("vector store not ready")

        with mock.patch.object(retrieval, "collect_theme_documents", broken):
            data = self.summary()
        self.assertEqual(data["status"], "success")
        self.assertEqual(data["summary"], "Whole survey.")
        self.assertNotIn("subthemes_fixed", data)

    def test_theme_without_whole_survey_summary_is_left_alone(self) -> None:
        self.cache.clear()
        payload = generation._with_fixed_subthemes({"theme": THEME, "subthemes": []}, {"programme": "B"})
        self.assertEqual(payload, {"theme": THEME, "subthemes": []})


class PrecomputeTests(unittest.TestCase):
    """Filtered sub-themes are counted, so the slow run only writes the whole-survey ones."""

    def test_subtheme_run_skips_filter_combos(self) -> None:
        cache = {
            generation._cache_key(THEME, {}): full_entry(),
            generation._cache_key(THEME, {"programme": "B"}): full_entry(filters_applied={"programme": "B"}),
        }
        sub_cache = {
            generation._cache_key(THEME, {}, name): sub_entry(name, GUEST_ROWS)
            for name in ("Internships", "Guest speakers")
        }
        with (
            mock.patch.object(generation, "load_cache", return_value=cache),
            mock.patch.object(generation, "load_subtheme_cache", return_value=sub_cache),
            mock.patch.object(generation, "get_llm_client", side_effect=AssertionError("no model needed")),
        ):
            events = [json.loads(e) for e in generation.precompute_subthemes_stream(
                themes=[{"name": THEME}], provider="test", llm_model="fake-llm",
                filter_grid=[{"programme": "B"}],
            )]
        self.assertEqual(events[-1]["status"], "success")

    def test_insights_run_writes_no_filtered_subthemes(self) -> None:
        cache = {generation._cache_key(THEME, {}): full_entry()}
        sub_cache = {
            generation._cache_key(THEME, {}, name): sub_entry(name, GUEST_ROWS)
            for name in ("Internships", "Guest speakers")
        }
        calls = []

        def fake_payload(**kwargs):
            calls.append(kwargs.get("theme_query"))
            return full_entry(filters_applied=kwargs["filters"])

        client = mock.Mock()
        with (
            mock.patch.object(generation, "load_cache", return_value=cache),
            mock.patch.object(generation, "save_cache"),
            mock.patch.object(generation, "load_subtheme_cache", return_value=sub_cache),
            mock.patch.object(generation, "save_subtheme_cache"),
            mock.patch.object(generation, "get_llm_client", return_value=client),
            mock.patch.object(retrieval, "get_collection", return_value=object()),
            mock.patch.object(retrieval, "filter_valid_combos", side_effect=lambda grid: grid),
            mock.patch.object(generation, "_generate_theme_payload", side_effect=fake_payload),
        ):
            events = [json.loads(e) for e in generation.precompute_insights_stream(
                themes=[{"name": THEME}], provider="test", llm_model="fake-llm",
                filter_grid=[{"programme": "B"}], precache_subthemes=True,
            )]
        self.assertEqual(events[-1]["status"], "success")
        self.assertEqual(calls, [None])  # the group-B theme summary only, no sub-theme summaries


class OverviewResponseCacheTests(unittest.TestCase):
    """Overview rows now read the sub-theme cache, so writing it must drop stored overview answers."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.enterContext(mock.patch.object(cache_store, "SUBTHEME_CACHE_FILE", Path(tmp.name) / "sub.json"))

    def test_saving_subthemes_drops_stored_overview(self) -> None:
        cache_store.set_overview_response("{}", b"old")
        cache_store.save_subtheme_cache({})
        self.assertIsNone(cache_store.get_overview_response("{}"))

    def test_clearing_subthemes_drops_stored_overview(self) -> None:
        cache_store.set_overview_response("{}", b"old")
        cache_store.clear_subtheme_cache()
        self.assertIsNone(cache_store.get_overview_response("{}"))


class SeedTests(unittest.TestCase):
    def test_every_request_carries_a_fixed_seed(self) -> None:
        settings = llama_cpp_models.resolve_llama_cpp_model(generation.DEFAULT_LLM_MODEL).generation
        self.assertEqual(settings.chat_completion_payload("m", "p")["seed"], 42)
        self.assertEqual(settings.to_dict()["seed"], 42)


if __name__ == "__main__":
    unittest.main()
