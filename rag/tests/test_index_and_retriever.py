"""Unit tests for T03 indexer, hybrid fusion, version filtering, citation enrichment, and index validation."""

from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
import unittest
from pathlib import Path

import numpy as np

from legal.service import resolve_case
from rag.corpus import PROJECT_ROOT
from rag.index import build_index, load_index
from rag.retriever import ClauseRetriever, IndexValidationError


# Approved by Son's B4B handover (55-clause corpus). Update only when the locked corpus changes.
APPROVED_CORPUS_SHA256 = "dd59a702dbff8548c07a39ff480e33f7a112857d839121a8b668d0d050877a6d"
CORPUS_PATH = PROJECT_ROOT / "data/legal/clauses.jsonl"


def _source_expectations() -> tuple[str, list[str]]:
    raw = CORPUS_PATH.read_bytes()
    ids = [
        json.loads(line)["clause_id"]
        for line in raw.decode("utf-8").splitlines()
        if line.strip()
    ]
    return hashlib.sha256(raw).hexdigest(), ids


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


class _CountingDenseEncoder(_FakeDenseEncoder):
    def __init__(self) -> None:
        super().__init__()
        self.query_calls = 0

    def encode_query(self, query: str) -> np.ndarray:
        self.query_calls += 1
        return super().encode_query(query)


class IndexAndRetrieverTests(unittest.TestCase):
    def test_approved_corpus_sha256(self) -> None:
        sha, ids = _source_expectations()
        self.assertEqual(sha, APPROVED_CORPUS_SHA256)
        self.assertEqual(len(ids), len(set(ids)))

    def test_build_save_load_lexical_index_and_manifest(self) -> None:
        source_sha, source_ids = _source_expectations()
        with tempfile.TemporaryDirectory() as tmp:
            build_index(
                project_root=PROJECT_ROOT,
                output_dir=tmp,
                backend="lexical",
                save=True,
            )
            reloaded = load_index(tmp)
            self.assertEqual(reloaded.manifest["corpus_sha256"], source_sha)
            self.assertEqual(reloaded.manifest["clause_count"], len(source_ids))
            self.assertEqual(reloaded.manifest["clause_ids"], source_ids)
            self.assertEqual([r["clause_id"] for r in reloaded.records], source_ids)
            self.assertEqual(reloaded.manifest["backend"], "lexical")
            self.assertEqual(reloaded.bm25_exact.doc_count, len(source_ids))
            self.assertEqual(reloaded.bm25_folded.doc_count, len(source_ids))

    def test_hybrid_fusion_with_dense_encoder(self) -> None:
        _, source_ids = _source_expectations()
        fake_enc = _FakeDenseEncoder()
        idx = build_index(
            project_root=PROJECT_ROOT,
            backend="hybrid",
            save=False,
            encoder=fake_enc,
        )
        self.assertIsNotNone(idx.embeddings)
        self.assertEqual(idx.embeddings.shape, (len(source_ids), 32))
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

    def test_missing_pinned_evidence_id_raises(self) -> None:
        idx = build_index(project_root=PROJECT_ROOT, backend="lexical", save=False)
        retriever = ClauseRetriever(index=idx, project_root=PROJECT_ROOT)
        with self.assertRaises(IndexValidationError):
            retriever.retrieve("hạn mức đất", required_evidence_ids=["L24-DOES-NOT-EXIST"])

    def test_retrieval_backend_matrix(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            lex_dir = Path(tmp) / "lexical"
            hyb_dir = Path(tmp) / "hybrid"
            build_index(project_root=PROJECT_ROOT, output_dir=lex_dir, backend="lexical", save=True)
            build_index(
                project_root=PROJECT_ROOT,
                output_dir=hyb_dir,
                backend="hybrid",
                save=True,
                encoder=_FakeDenseEncoder(),
            )

            # lexical requested on lexical index: BM25 only, no encoder call
            enc = _CountingDenseEncoder()
            lex_retriever = ClauseRetriever(
                index_dir=lex_dir,
                project_root=PROJECT_ROOT,
                retrieval_backend="lexical",
                encoder=enc,
            )
            hits = lex_retriever.retrieve("hạn mức giao đất trồng lúa Cà Mau", top_k=5)
            self.assertTrue(hits)
            self.assertEqual(enc.query_calls, 0)
            self.assertTrue(all(h["dense_score"] is None for h in hits))

            # hybrid requested on hybrid index: both branches run
            enc = _CountingDenseEncoder()
            hyb_retriever = ClauseRetriever(
                index_dir=hyb_dir,
                project_root=PROJECT_ROOT,
                retrieval_backend="hybrid",
                encoder=enc,
            )
            hits = hyb_retriever.retrieve("hạn mức giao đất trồng lúa Cà Mau", top_k=5)
            self.assertTrue(hits)
            self.assertEqual(enc.query_calls, 1)
            self.assertTrue(any(h["dense_score"] is not None for h in hits))

            # lexical requested on hybrid index: reject via index_dir and direct index, no encoder call
            enc = _CountingDenseEncoder()
            with self.assertRaises(IndexValidationError) as ctx:
                ClauseRetriever(
                    index_dir=hyb_dir,
                    project_root=PROJECT_ROOT,
                    retrieval_backend="lexical",
                    encoder=enc,
                )
            self.assertIn("'lexical'", str(ctx.exception))
            self.assertIn("'hybrid'", str(ctx.exception))
            self.assertEqual(enc.query_calls, 0)

            enc = _CountingDenseEncoder()
            with self.assertRaises(IndexValidationError):
                ClauseRetriever(
                    index=load_index(hyb_dir),
                    project_root=PROJECT_ROOT,
                    retrieval_backend="lexical",
                    encoder=enc,
                )
            self.assertEqual(enc.query_calls, 0)

            # hybrid requested on lexical index: reject, no encoder call
            enc = _CountingDenseEncoder()
            with self.assertRaises(IndexValidationError) as ctx:
                ClauseRetriever(
                    index_dir=lex_dir,
                    project_root=PROJECT_ROOT,
                    retrieval_backend="hybrid",
                    encoder=enc,
                )
            self.assertIn("Hybrid retrieval requested", str(ctx.exception))
            self.assertEqual(enc.query_calls, 0)


class IndexValidationTests(unittest.TestCase):
    """Regression tests for stale or inconsistent indexes (Son item A), in temp dirs only."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.index_dir = self.tmp / "index"
        build_index(project_root=PROJECT_ROOT, output_dir=self.index_dir, backend="lexical", save=True)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _copy_index(self, name: str) -> Path:
        target = self.tmp / name
        shutil.copytree(self.index_dir, target)
        return target

    def test_matching_index_loads_and_retrieves_new_clause(self) -> None:
        retriever = ClauseRetriever(
            index_dir=self.index_dir, project_root=PROJECT_ROOT, retrieval_backend="lexical"
        )
        hits = retriever.retrieve("hạn mức giao đất trồng lúa Cà Mau", top_k=5)
        self.assertTrue(len(hits) >= 1)

    def test_stale_manifest_sha_is_rejected(self) -> None:
        bad = self._copy_index("stale_sha")
        manifest = json.loads((bad / "manifest.json").read_text(encoding="utf-8"))
        manifest["corpus_sha256"] = "c9c56ac8a00b298dadf5285d13863f016d7bdc8ffa684ef69f46c8192a32045d"
        (bad / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
        with self.assertRaises(IndexValidationError):
            ClauseRetriever(index_dir=bad, project_root=PROJECT_ROOT, retrieval_backend="lexical")

    def test_different_record_count_is_rejected(self) -> None:
        bad = self._copy_index("short_records")
        records = json.loads((bad / "records.json").read_text(encoding="utf-8"))
        records = records[:-1]
        (bad / "records.json").write_text(json.dumps(records, ensure_ascii=False), encoding="utf-8")
        with self.assertRaises(IndexValidationError):
            ClauseRetriever(index_dir=bad, project_root=PROJECT_ROOT, retrieval_backend="lexical")

    def test_reordered_record_ids_are_rejected(self) -> None:
        bad = self._copy_index("reordered")
        records = json.loads((bad / "records.json").read_text(encoding="utf-8"))
        records[0], records[1] = records[1], records[0]
        (bad / "records.json").write_text(json.dumps(records, ensure_ascii=False), encoding="utf-8")
        with self.assertRaises(IndexValidationError):
            ClauseRetriever(index_dir=bad, project_root=PROJECT_ROOT, retrieval_backend="lexical")

    def test_same_count_but_changed_corpus_content_is_rejected(self) -> None:
        alt_root = self.tmp / "alt_root"
        legal = alt_root / "data/legal"
        legal.mkdir(parents=True)
        for name in ("clauses.jsonl", "sources.json", "versions.json", "comparison.jsonl"):
            src = PROJECT_ROOT / "data/legal" / name
            if src.is_file():
                shutil.copy2(src, legal / name)
        lines = (legal / "clauses.jsonl").read_text(encoding="utf-8").splitlines()
        first = json.loads(lines[0])
        first["verbatim_text"] = first.get("verbatim_text", "") + " (edited)"
        lines[0] = json.dumps(first, ensure_ascii=False)
        (legal / "clauses.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
        with self.assertRaises(IndexValidationError):
            ClauseRetriever(index_dir=self.index_dir, project_root=alt_root, retrieval_backend="lexical")

    def test_hybrid_index_missing_embedding_rows_is_rejected(self) -> None:
        hyb = self.tmp / "hybrid"
        build_index(
            project_root=PROJECT_ROOT,
            output_dir=hyb,
            backend="hybrid",
            save=True,
            encoder=_FakeDenseEncoder(),
        )
        ClauseRetriever(index_dir=hyb, project_root=PROJECT_ROOT)
        arr = np.load(hyb / "embeddings.npy")
        np.save(hyb / "embeddings.npy", arr[:-1])
        with self.assertRaises(IndexValidationError):
            ClauseRetriever(index_dir=hyb, project_root=PROJECT_ROOT)

    def test_hybrid_requested_but_lexical_index_is_rejected(self) -> None:
        with self.assertRaises(IndexValidationError):
            ClauseRetriever(index_dir=self.index_dir, project_root=PROJECT_ROOT)


if __name__ == "__main__":
    unittest.main()
