"""US5: an answer belongs to one theme. US6: the same data and filters give the same themes."""
from __future__ import annotations

from importlib import import_module
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

import chromadb
import numpy as np
import pandas as pd

try:
    import isolation  # noqa: F401
except ImportError:  # run as tests.test_reliable_themes
    from tests import isolation  # noqa: F401

from src.config import settings
from src.config.themes import THEME_EMBEDDING_DEFINITIONS

cache_store = import_module("src.pipeline.04_generation.cache")
embedding_models = import_module("src.pipeline.02_embedding.embedding_models")
llama_cpp_models = import_module("src.pipeline.04_generation.llama_cpp_models")
retrieval = import_module("src.pipeline.03_retrieval.service")
theme_classifier = import_module("src.pipeline.02_embedding.theme_classifier")
vector_builder = import_module("src.pipeline.02_embedding.vector_builder")

CANDIDATES = ["Teachers", "Support / Mentoring", "Content and Organisation"]


def _metadata(config, *, primary: str, ambiguous: bool, score: float = 0.9, **extra) -> dict:
    candidates = [primary] + [theme for theme in CANDIDATES if theme != primary]
    metadata = {
        "response_quality": "substantive",
        "theme_primary": primary,
        "theme_primary_score": score,
        "theme_ambiguous": ambiguous,
        "theme_candidate_count": len(candidates),
        **extra,
    }
    for position, theme in enumerate(candidates, start=1):
        metadata[f"theme_candidate_{position}"] = theme
        metadata[f"theme_candidate_{position}_score"] = score - 0.1 * (position - 1)
        metadata[f"theme_candidate_{position}_embedding_distance"] = 0.1 * position
    return metadata


class HashEmbeddingModel:
    """Gives every text its own fixed vector, whatever its neighbours are."""

    def encode(self, values, **_kwargs):
        rows = []
        for value in values:
            seed = sum((index + 1) * ord(char) for index, char in enumerate(value))
            vector = np.random.default_rng(seed).normal(size=8)
            rows.append(vector / np.linalg.norm(vector))
        return np.asarray(rows, dtype=np.float32)


class StableBuildTests(unittest.TestCase):
    def test_row_and_column_order_do_not_change_the_canonical_order(self) -> None:
        frame = pd.DataFrame(
            {
                "ID": [1, 2, 3, 4],
                "location": ["B", "A", "A", None],
                "question": ["Q2", "Q1", "Q1", "Q1"],
                "answer": ["same", "same", "same", "other"],
            }
        )
        expected = vector_builder.canonical_row_order(frame)
        for seed in range(5):
            shuffled = frame.sample(frac=1, random_state=seed)[
                ["answer", "location", "ID", "question"]
            ]
            result = vector_builder.canonical_row_order(shuffled)
            pd.testing.assert_frame_equal(result[list(expected.columns)], expected)

    def _build(self, root: Path, frame: pd.DataFrame, question: str) -> dict:
        root.mkdir()
        frame.to_csv(root / "survey.csv", index=False)
        with (
            mock.patch.object(vector_builder, "VECTOR_CHECKPOINT", root / "checkpoint.json"),
            mock.patch.object(cache_store, "CACHE_FILE", root / "cache.json"),
            mock.patch.object(cache_store, "SUBTHEME_CACHE_FILE", root / "subthemes.json"),
            mock.patch.object(
                vector_builder, "load_embedding_model", return_value=HashEmbeddingModel()
            ),
            mock.patch.object(vector_builder, "unload_embedding_models"),
            mock.patch.object(vector_builder.reranker_models, "unload_reranker_models"),
        ):
            events = [
                json.loads(line)
                for line in vector_builder.build_vector_db_stream(
                    csv_path=str(root / "survey.csv"),
                    db_path=str(root / "vectors"),
                    selected_columns=[question],
                    allow_model_download=False,
                )
            ]
        self.assertEqual(events[-1]["status"], "success", events)
        stored = (
            chromadb.PersistentClient(path=str(root / "vectors"))
            .get_collection("survey_responses")
            .get(include=["documents", "metadatas"])
        )
        return {
            doc_id: (document, metadata)
            for doc_id, document, metadata in zip(
                stored["ids"], stored["documents"], stored["metadatas"]
            )
        }

    def test_two_builds_of_shuffled_data_are_identical(self) -> None:
        question = "What should improve?"
        frame = pd.DataFrame(
            {
                question: [f"Feedback about topic {index}" for index in range(120)],
                "location": ["A", "B", "C"] * 40,
            }
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            first = self._build(Path(temp_dir) / "first", frame, question)
            second = self._build(
                Path(temp_dir) / "second",
                frame.sample(frac=1, random_state=7)[["location", question]],
                question,
            )
        self.assertEqual(len(first), 120)
        self.assertEqual(first, second)

    def test_default_embedding_model_is_loaded_in_full_precision(self) -> None:
        loaded = {}

        def fake_model(model_id, **kwargs):
            loaded[model_id] = kwargs["model_kwargs"]
            return object()

        embedding_models._load_embedding_model_cached.cache_clear()
        self.addCleanup(embedding_models._load_embedding_model_cached.cache_clear)
        with mock.patch("sentence_transformers.SentenceTransformer", side_effect=fake_model):
            for model_id in embedding_models.AVAILABLE_EMBEDDING_MODELS:
                embedding_models.load_embedding_model(model_id, allow_download=False)

        self.assertEqual(
            loaded.pop(embedding_models.DEFAULT_EMBEDDING_MODEL), {"dtype": "float32"}
        )
        # The larger models would not fit in memory in full precision.
        self.assertEqual(set(map(str, loaded.values())), {"{}"})

    def test_reranker_scores_one_pair_at_a_time(self) -> None:
        self.assertEqual(settings.RERANKER_BATCH_SIZE, 1)


class CollectionTestCase(unittest.TestCase):
    """A small classified database, behind the real retrieval and generation code."""

    def setUp(self) -> None:
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        self.client = chromadb.PersistentClient(path=temp_dir.name)
        self.config = retrieval.expected_classification_config("fake-model")
        retrieval.clear_runtime_caches()
        self.addCleanup(retrieval.clear_runtime_caches)

    def make_collection(self, rows: list[tuple[str, str, dict]], name="survey_responses"):
        collection = self.client.create_collection(
            name,
            metadata={
                "embedding_model": "fake-model",
                **self.config.collection_metadata(
                    status=theme_classifier.CLASSIFICATION_STATUS_READY
                ),
            },
        )
        collection.add(
            ids=[row[0] for row in rows],
            documents=[row[1] for row in rows],
            metadatas=[row[2] for row in rows],
            embeddings=[[1.0, float(index)] for index in range(len(rows))],
        )
        return collection

    def meta(self, primary="Teachers", ambiguous=False, **extra) -> dict:
        return _metadata(self.config, primary=primary, ambiguous=ambiguous, **extra)


class OneThemePerAnswerTests(CollectionTestCase):
    def test_every_answer_is_listed_under_exactly_one_theme(self) -> None:
        collection = self.make_collection(
            [
                (f"doc_{index}", f"Answer {index}", self.meta(primary, index % 2 == 0))
                for index, primary in enumerate(CANDIDATES * 3)
            ]
        )
        listed = []
        for theme in THEME_EMBEDDING_DEFINITIONS:
            result = retrieval.collect_theme_documents(collection, theme)
            # The comments under a theme are exactly the ones its count is based on.
            self.assertEqual(len(result["documents"]), result["vector_relevant_count"])
            listed.extend(result["documents"])

        self.assertEqual(sorted(listed), sorted(f"Answer {index}" for index in range(9)))


class RepeatableRetrievalTests(CollectionTestCase):
    def test_equal_scores_are_ordered_by_text_not_by_storage(self) -> None:
        texts = ["Clear explanations", "Always available", "Boring lectures"]
        orders = []
        for number, order in enumerate(([0, 1, 2], [2, 0, 1])):
            collection = self.make_collection(
                [(f"doc_{index}", texts[index], self.meta()) for index in order],
                name=f"order_{number}",
            )
            orders.append(
                retrieval.collect_theme_documents(collection, "Teachers")["documents"]
            )
        self.assertEqual(orders, [sorted(texts)] * 2)

    def test_filtered_overview_shows_a_summary_written_after_the_first_request(self) -> None:
        collection = self.make_collection(
            [("doc_0", "Clear explanations", self.meta(location="A"))]
        )
        summary = {"Teachers": {"frequency": 1, "vector_relevant_count": 1, "document_count": 1}}
        with mock.patch.object(retrieval, "get_collection", return_value=collection):
            before = retrieval.filtered_themes_overview({}, {"location": "A"})
            after = retrieval.filtered_themes_overview(summary, {"location": "A"})

        self.assertEqual(before, {})
        self.assertEqual(after["Teachers"]["frequency"], 100)
        self.assertEqual(summary["Teachers"]["frequency"], 1)  # the input is not changed


class RepeatableGenerationTests(unittest.TestCase):
    def test_every_model_uses_a_fixed_seed_and_no_prompt_cache(self) -> None:
        for model in llama_cpp_models.GEMMA_LLAMA_CPP_MODELS:
            payload = model.generation.chat_completion_payload(model.id, "prompt")
            self.assertEqual(payload["seed"], 42, model.id)
            self.assertIs(payload["cache_prompt"], False, model.id)
            # Stored with each summary, so a report can be repeated later.
            self.assertEqual(model.generation.to_dict()["seed"], 42, model.id)


if __name__ == "__main__":
    unittest.main()
