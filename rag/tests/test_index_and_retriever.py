"""Unit tests for T03 indexer, hybrid fusion, version filtering, and citation enrichment."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import numpy as np

from legal.service import resolve_case
from rag.corpus import PROJECT_ROOT
from rag.index import build_index, load_index
from rag.retriever import ClauseRetriever


class _FakeDenseEncoder:
    """Deterministic bag-of-character-hash encoder for offline hybrid fusion tests."""

    def __init__(self, dim: int = 32) -> None:
        self.dim = dim

    def _vec(self, text: str) -> np.ndarray:
        v = np.zeros(self.dim, dtype=np.float32)
        for token in text.lower().split():
            v[hash(token) % self.dim] += 1.0
        norm = float(np.linalg.norm(v))
        return v / norm if norm > 0 else v

    def encode_passages(self, passages):
        return np.vstack([self._vec(p) for p in passages]).astype(np.float32)

    def encode_query(self, query: str) -> np.ndarray:
        return self._vec(query)


class IndexAndRetrieverTests(unittest.TestCase):
    def test_build_save_load_lexical_index_and_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            idx = build_index(
                project_root=PROJECT_ROOT,
                output_dir=tmp,
                backend="lexical",
                save=True,
            )
            reloaded = load_index(tmp)
            self.assertEqual(reloaded.manifest["clause_count"], 15)
            self.assertEqual(
                reloaded.manifest["corpus_sha256"],
                "c9c56ac8a00b298dadf5285d13863f016d7bdc8ffa684ef69f46c8192a32045d",
            )
            self.assertEqual(reloaded.manifest["backend"], "lexical")
            self.assertEqual(len(reloaded.records), 15)
            self.assertIn("L24-D256-K2", reloaded.clause_ids)
            self.assertIn("ND123_2024-D16-K2", reloaded.clause_ids)

    def test_hybrid_fusion_with_dense_encoder(self) -> None:
        fake_enc = _FakeDenseEncoder()
        idx = build_index(
            project_root=PROJECT_ROOT,
            backend="hybrid",
            save=False,
            encoder=fake_enc,
        )
        self.assertIsNotNone(idx.embeddings)
        self.assertEqual(idx.embeddings.shape, (15, 32))
        retriever = ClauseRetriever(index=idx, project_root=PROJECT_ROOT, encoder=fake_enc)
        hits = retriever.retrieve("hạn mức giao đất trồng lúa Cà Mau đồng bằng sông Cửu Long", top_k=3)
        self.assertTrue(len(hits) >= 1)
        self.assertIsNotNone(hits[0]["dense_score"])
        self.assertIn("L24-D176-K1-a", [h["clause_id"] for h in hits])

    def test_version_filtering_and_citation_fields(self) -> None:
        idx = build_index(project_root=PROJECT_ROOT, backend="lexical", save=False)
        retriever = ClauseRetriever(index=idx, project_root=PROJECT_ROOT)

        hits_l13 = retriever.retrieve(
            "tặng cho quyền sử dụng đất đã có Giấy chứng nhận đăng ký biến động",
            top_k=5,
            version_ids=["V-L13-2014-07-01"],
        )
        self.assertTrue(len(hits_l13) >= 1)
        for h in hits_l13:
            self.assertEqual(h["version_id"], "V-L13-2014-07-01")
            cit = h["citation"]
            self.assertTrue(cit["verbatim_text"])
            self.assertEqual(cit["document_number"], "45/2013/QH13")
            self.assertTrue(cit["openable_url"])
            self.assertIsNotNone(cit["pdf_page"])

    def test_transition_dual_purpose_preserves_pinned_evidence(self) -> None:
        sample = json.loads(
            (PROJECT_ROOT / "contracts/examples/SIM-CHUYEN-TIEP-01.json").read_text(encoding="utf-8")
        )
        idx = build_index(project_root=PROJECT_ROOT, backend="lexical", save=False)
        retriever = ClauseRetriever(index=idx, project_root=PROJECT_ROOT)

        for variant in sample["variants"]:
            legal_result = resolve_case(variant["input"], project_root=PROJECT_ROOT)
            ret = retriever.retrieve_for_legal_result(variant["input"]["question"], legal_result, top_k=5)
            hit_ids = [h["clause_id"] for h in ret["hits"]]
            self.assertIn("L43_2024-D1-K2", hit_ids)
            self.assertIn("L24-D256-K2", hit_ids)
            if variant["variant_id"] == "A":
                # Procedure is V-L13-2014-07-01, yet transition evidence L24-D256-K2 & L43_2024-D1-K2 must stay pinned
                proc_ids = [h["clause_id"] for h in ret["by_purpose"]["procedure"]]
                self.assertIn("L24-D256-K2", proc_ids)
                self.assertIn("L43_2024-D1-K2", proc_ids)
            if variant["variant_id"] == "C":
                # Procedure is null, authority is V-L24-2024-08-01
                self.assertEqual(ret["by_purpose"]["procedure"], [])
                self.assertTrue(len(ret["by_purpose"]["authority"]) >= 2)


if __name__ == "__main__":
    unittest.main()
