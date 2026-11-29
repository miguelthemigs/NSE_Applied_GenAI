"""US3: every comment linked to a sub-theme gets a positive / negative / neutral label.

A mixed comment counts as one positive AND one negative (we count opinions, not
students). A comment the model leaves out is unrated, never silently neutral.
"""
from __future__ import annotations

from importlib import import_module
import json
import unittest
from unittest import mock

try:
    import isolation  # noqa: F401
except ImportError:  # run as tests.test_subtheme_sentiment
    from tests import isolation  # noqa: F401

prompts = import_module("src.pipeline.04_generation.prompts")
insight_metrics = import_module("src.pipeline.04_generation.insight_metrics")
generation = import_module("src.pipeline.04_generation.service")
retrieval = import_module("src.pipeline.03_retrieval.service")

EVIDENCE = [
    {"evidence_id": "E0001", "document": "My internship supervisor helped me a lot."},
    {"evidence_id": "E0002", "document": "Nice company, but school never checked in on me."},
    {"evidence_id": "E0003", "document": "The internship lasts 20 weeks."},
    {"evidence_id": "E0004", "document": "Finding an internship was impossible."},
]


class SentimentPromptTests(unittest.TestCase):
    def test_prompt_lists_ids_subtheme_and_json_shape(self) -> None:
        prompt = prompts.build_subtheme_sentiment_prompt(
            "Professional Practice", "Internship support", EVIDENCE
        )
        self.assertIn("[E0001] My internship supervisor helped me a lot.", prompt)
        self.assertIn("Internship support", prompt)
        self.assertIn('"labels"', prompt)
        self.assertIn('"positive"', prompt)
        self.assertIn('"negative"', prompt)


class SentimentCountingTests(unittest.TestCase):
    def test_mixed_comment_counts_as_positive_and_negative(self) -> None:
        labels = [
            {"id": "E0001", "positive": True, "negative": False},
            {"id": "E0002", "positive": True, "negative": True},
            {"id": "E0003", "positive": False, "negative": False},
            {"id": "E0004", "positive": False, "negative": True},
        ]
        rows, counts = insight_metrics.subtheme_sentiment(EVIDENCE, labels)

        self.assertEqual(
            counts,
            {"positive": 2, "negative": 2, "neutral": 1, "unrated": 0, "comments": 4},
        )
        self.assertEqual([r["evidence_id"] for r in rows], ["E0001", "E0002", "E0003", "E0004"])
        mixed = rows[1]
        self.assertTrue(mixed["positive"] and mixed["negative"])
        self.assertFalse(mixed["neutral"])
        self.assertTrue(rows[2]["neutral"])

    def test_missing_id_is_unrated_not_neutral(self) -> None:
        labels = [{"id": "E0001", "positive": True, "negative": False}]
        rows, counts = insight_metrics.subtheme_sentiment(EVIDENCE[:2], labels)

        self.assertEqual(counts["unrated"], 1)
        self.assertEqual(counts["neutral"], 0)
        self.assertFalse(rows[1]["rated"])
        self.assertFalse(rows[1]["neutral"])

    def test_unknown_and_duplicate_ids_are_ignored(self) -> None:
        labels = [
            {"id": "E9999", "positive": True, "negative": True},
            {"id": "E0001", "positive": True, "negative": False},
            {"id": "E0001", "positive": False, "negative": True},
            "not a dict",
        ]
        rows, counts = insight_metrics.subtheme_sentiment(EVIDENCE[:1], labels)

        self.assertEqual(counts["positive"], 1)
        self.assertEqual(counts["negative"], 0)
        self.assertEqual(len(rows), 1)

    def test_string_booleans_from_the_model_are_read(self) -> None:
        labels = [{"id": "E0001", "positive": "true", "negative": "false"}]
        _rows, counts = insight_metrics.subtheme_sentiment(EVIDENCE[:1], labels)
        self.assertEqual(counts["positive"], 1)
        self.assertEqual(counts["negative"], 0)

    def test_no_evidence_gives_zero_counts(self) -> None:
        rows, counts = insight_metrics.subtheme_sentiment([], [])
        self.assertEqual(rows, [])
        self.assertEqual(
            counts,
            {"positive": 0, "negative": 0, "neutral": 0, "unrated": 0, "comments": 0},
        )


class LabellingClient:
    """Fake llama.cpp client: answers every sentiment prompt from `verdicts`."""

    def __init__(self, verdicts: dict, broken_batches: int = 0):
        self.verdicts = verdicts
        self.broken_batches = broken_batches
        self.prompts: list[str] = []

    def ensure_model_available(self, *_args, **_kwargs):
        return None

    def unload(self, _model):
        return None

    def generate_json(self, _model, prompt, timeout=None):
        self.prompts.append(prompt)
        if self.broken_batches:
            self.broken_batches -= 1
            return "the model rambled instead of JSON"
        ids = [line.split("]")[0].split("[")[1] for line in prompt.splitlines() if line.startswith("- [")]
        return json.dumps({
            "labels": [
                {"id": i, "positive": self.verdicts[i][0], "negative": self.verdicts[i][1]}
                for i in ids if i in self.verdicts
            ]
        })


VERDICTS = {"E0001": (True, False), "E0002": (True, True), "E0003": (False, False), "E0004": (False, True)}


class ClassifySubthemeSentimentTests(unittest.TestCase):
    def test_labels_every_comment_in_small_batches(self) -> None:
        client = LabellingClient(VERDICTS)
        with mock.patch.object(generation, "SUBTHEME_SENTIMENT_BATCH_DOCUMENTS", 3):
            result = generation._classify_subtheme_sentiment(
                client, "fake-llm", "Professional Practice", "Internship support", EVIDENCE
            )
        self.assertEqual(len(client.prompts), 2)
        self.assertEqual(
            result["sentiment_counts"],
            {"positive": 2, "negative": 2, "neutral": 1, "unrated": 0, "comments": 4},
        )
        self.assertEqual(len(result["quote_sentiments"]), 4)

    def test_broken_batch_leaves_its_comments_unrated_and_keeps_going(self) -> None:
        client = LabellingClient(VERDICTS, broken_batches=1)
        with mock.patch.object(generation, "SUBTHEME_SENTIMENT_BATCH_DOCUMENTS", 2):
            result = generation._classify_subtheme_sentiment(
                client, "fake-llm", "Professional Practice", "Internship support", EVIDENCE
            )
        counts = result["sentiment_counts"]
        self.assertEqual(counts["unrated"], 2)
        self.assertEqual(counts["neutral"] + counts["negative"], 2)

    def test_lost_llm_server_is_not_swallowed(self) -> None:
        client = mock.Mock()
        client.generate_json.side_effect = generation.LocalModelConnectionError("gone")
        with self.assertRaises(generation.LocalModelConnectionError):
            generation._classify_subtheme_sentiment(
                client, "fake-llm", "Professional Practice", "Internship support", EVIDENCE
            )


def _selected(evidence):
    return {
        "frequency": 10, "vector_relevant_count": len(evidence), "total_filtered_documents": 40,
        "relevant_docs": [e["document"] for e in evidence], "relevant_evidence": evidence,
        "all_evidence": evidence, "all_docs": [e["document"] for e in evidence],
        "source_document_count": len(evidence), "analyzed_document_count": len(evidence),
        "definite_evidence_count": len(evidence), "ambiguous_evidence_count": 0,
        "classification_metadata": {"theme_reranker_model": "fake"},
    }


SUMMARY = {"summary": "ok", "positive_comments": [], "critical_comments": [], "student_suggestions": [], "subthemes": []}


class SubthemePayloadTests(unittest.TestCase):
    def _payload(self, theme_query):
        with (
            mock.patch.object(generation, "_select_theme_documents", return_value=_selected(EVIDENCE)),
            mock.patch.object(generation, "_generate_hierarchical_json", return_value=dict(SUMMARY)),
        ):
            return generation._generate_theme_payload(
                client=LabellingClient(VERDICTS), collection=object(), theme_name="Professional Practice",
                filters={}, provider="test", llm_model="fake-llm", llm_generation_settings=None,
                theme_query=theme_query,
            )

    def test_new_subtheme_payload_carries_counts_and_rows(self) -> None:
        payload = self._payload("Internship support")
        self.assertEqual(payload["sentiment_counts"]["positive"], 2)
        self.assertEqual(payload["quote_sentiments"][1]["evidence_id"], "E0002")

    def test_main_theme_payload_has_no_sentiment(self) -> None:
        payload = self._payload(None)
        self.assertNotIn("sentiment_counts", payload)


class BackfillTests(unittest.TestCase):
    """Sub-themes cached before US3 get only the labelling step, not a new summary."""

    def test_cached_subtheme_without_sentiment_is_backfilled_only(self) -> None:
        main_key = generation._cache_key("Professional Practice", {})
        sub_key = generation._cache_key("Professional Practice", {}, "Internship support")
        main_entry = {"theme": "Professional Practice", "subtheme_mentions": [{"subtheme": "Internship support", "mentions": 4}]}
        old_sub = {"theme": "Professional Practice", "query": "Internship support", "is_subtheme": True, "summary": "old summary"}
        saved_sub: dict = {}
        client = LabellingClient(VERDICTS)
        with (
            mock.patch.object(generation, "get_llm_client", return_value=client),
            mock.patch.object(retrieval, "get_collection", return_value=object()),
            mock.patch.object(generation, "load_cache", return_value={main_key: main_entry}),
            mock.patch.object(generation, "save_cache"),
            mock.patch.object(generation, "load_subtheme_cache", return_value={sub_key: old_sub}),
            mock.patch.object(generation, "save_subtheme_cache", side_effect=saved_sub.update),
            mock.patch.object(generation, "cache_has_full_dashboard_payload", return_value=True),
            mock.patch.object(generation, "cache_has_full_subtheme_payload", return_value=True),
            mock.patch.object(generation, "_subthemes_for_precompute", return_value=["Internship support"]),
            mock.patch.object(generation, "_manifest_for_subtheme", return_value={"evidence_ids": ["E0001"]}),
            mock.patch.object(generation, "_select_theme_documents", return_value=_selected(EVIDENCE)),
            mock.patch.object(generation, "_generate_hierarchical_json") as summarise,
        ):
            events = [json.loads(e) for e in generation.precompute_subthemes_stream(
                themes=[{"name": "Professional Practice"}], provider="test", llm_model="fake-llm"
            )]
        self.assertEqual(events[-1]["status"], "success")
        summarise.assert_not_called()
        self.assertEqual(saved_sub[sub_key]["summary"], "old summary")
        self.assertEqual(saved_sub[sub_key]["sentiment_counts"]["negative"], 2)

    def test_insights_run_with_subthemes_also_backfills(self) -> None:
        main_key = generation._cache_key("Professional Practice", {})
        sub_key = generation._cache_key("Professional Practice", {}, "Internship support")
        main_entry = {"theme": "Professional Practice"}
        old_sub = {"theme": "Professional Practice", "query": "Internship support", "is_subtheme": True, "summary": "old"}
        saved_sub: dict = {}
        with (
            mock.patch.object(generation, "get_llm_client", return_value=LabellingClient(VERDICTS)),
            mock.patch.object(retrieval, "get_collection", return_value=object()),
            mock.patch.object(generation, "load_cache", return_value={main_key: main_entry}),
            mock.patch.object(generation, "save_cache"),
            mock.patch.object(generation, "_cached_dashboard_response", return_value={"theme": "Professional Practice"}),
            mock.patch.object(generation, "load_subtheme_cache", return_value={sub_key: old_sub}),
            mock.patch.object(generation, "save_subtheme_cache", side_effect=saved_sub.update),
            mock.patch.object(generation, "cache_has_full_dashboard_payload", return_value=True),
            mock.patch.object(generation, "cache_has_full_subtheme_payload", return_value=True),
            mock.patch.object(generation, "_subthemes_for_precompute", return_value=["Internship support"]),
            mock.patch.object(generation, "_manifest_for_subtheme", return_value={"evidence_ids": ["E0001"]}),
            mock.patch.object(generation, "_select_theme_documents", return_value=_selected(EVIDENCE)),
            mock.patch.object(generation, "_generate_hierarchical_json") as summarise,
        ):
            events = [json.loads(e) for e in generation.precompute_insights_stream(
                themes=[{"name": "Professional Practice"}], provider="test", llm_model="fake-llm",
                precache_subthemes=True,
            )]
        self.assertEqual(events[-1]["status"], "success")
        summarise.assert_not_called()
        self.assertEqual(saved_sub[sub_key]["sentiment_counts"]["positive"], 2)

    def test_subtheme_with_sentiment_is_skipped(self) -> None:
        main_key = generation._cache_key("Professional Practice", {})
        sub_key = generation._cache_key("Professional Practice", {}, "Internship support")
        done_sub = {"theme": "Professional Practice", "query": "Internship support", "is_subtheme": True,
                    "sentiment_counts": {"positive": 1, "negative": 0, "neutral": 0, "unrated": 0, "comments": 1}}
        with (
            mock.patch.object(generation, "load_cache", return_value={main_key: {"theme": "Professional Practice"}}),
            mock.patch.object(generation, "load_subtheme_cache", return_value={sub_key: done_sub}),
            mock.patch.object(generation, "cache_has_full_dashboard_payload", return_value=True),
            mock.patch.object(generation, "cache_has_full_subtheme_payload", return_value=True),
            mock.patch.object(generation, "_subthemes_for_precompute", return_value=["Internship support"]),
            mock.patch.object(generation, "get_llm_client") as get_client,
        ):
            events = [json.loads(e) for e in generation.precompute_subthemes_stream(
                themes=[{"name": "Professional Practice"}], provider="test", llm_model="fake-llm"
            )]
        self.assertEqual(events[-1]["message"], "All subtheme insights already cached!")
        get_client.assert_not_called()


class OverviewJoinTests(unittest.TestCase):
    def test_main_theme_rows_get_counts_from_the_subtheme_cache(self) -> None:
        counts = {"positive": 10, "negative": 9, "neutral": 5, "unrated": 0, "comments": 22}
        sub_key = generation._cache_key("Professional Practice", {}, "Internship support")
        entry = {
            "theme": "Professional Practice", "filters_applied": {},
            "subthemes": ["Internship support", "Workload"],
            "subtheme_manifest": [
                {"name": "Internship support", "evidence_ids": ["E0001"]},
                {"name": "Workload", "evidence_ids": ["E0002"]},
            ],
            "subtheme_mentions": [
                {"subtheme": "Internship support", "mentions": 22},
                {"subtheme": "Workload", "mentions": 10},
            ],
        }
        with mock.patch.object(generation, "load_subtheme_cache", return_value={sub_key: {"sentiment_counts": counts}}):
            rows = generation._sanitize_cached_subthemes(entry)["subtheme_mentions"]
        self.assertEqual(rows[0]["sentiment"], counts)
        self.assertNotIn("sentiment", rows[1])
        self.assertNotIn("sentiment", entry["subtheme_mentions"][0])


if __name__ == "__main__":
    unittest.main()
