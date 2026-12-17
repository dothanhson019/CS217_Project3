"""T03: Version-aware hybrid clause retriever (shared with V02 Basic RAG & T04/T05)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence

import numpy as np

from .corpus import DEFAULT_CONFIG_PATH, PROJECT_ROOT, LegalCorpus, load_config, load_corpus
from .index import ClauseIndex, DenseEncoder, build_index, load_index


def _min_max_normalize(values: np.ndarray) -> np.ndarray:
    if values.size == 0:
        return values
    max_val = float(np.max(values))
    if max_val <= 0.0:
        return np.zeros_like(values, dtype=np.float32)
    min_val = float(np.min(values))
    if math_close(max_val, min_val):
        return np.ones_like(values, dtype=np.float32)
    return ((values - min_val) / (max_val - min_val)).astype(np.float32)


def math_close(a: float, b: float, eps: float = 1e-9) -> bool:
    return abs(a - b) <= eps


class ClauseRetriever:
    """Hybrid semantic + lexical retriever with legal-version filtering and citation enrichment."""

    def __init__(
        self,
        *,
        index: Optional[ClauseIndex] = None,
        index_dir: Optional[str | Path] = None,
        config_path: Optional[str | Path] = None,
        project_root: Optional[str | Path] = None,
        encoder: Optional[DenseEncoder] = None,
        auto_build_lexical: bool = False,
    ) -> None:
        self.config = load_config(config_path)
        self.project_root = (
            Path(project_root).resolve() if project_root is not None else PROJECT_ROOT
        )
        self.corpus: LegalCorpus = load_corpus(project_root=self.project_root, config=self.config)

        if index is not None:
            self.index = index
        else:
            default_dir = self.project_root / self.config["index"].get(
                "output_dir", "rag/index_store"
            )
            target_dir = Path(index_dir) if index_dir is not None else default_dir
            if (target_dir / "manifest.json").is_file():
                self.index = load_index(target_dir)
            elif auto_build_lexical:
                self.index = build_index(
                    config_path=config_path,
                    project_root=self.project_root,
                    backend="lexical",
                    save=False,
                )
            else:
                self.index = build_index(
                    config_path=config_path,
                    project_root=self.project_root,
                    output_dir=target_dir,
                    save=True,
                )

        self._encoder = encoder
        ret_cfg = self.config.get("retrieval", {})
        self.default_top_k = int(ret_cfg.get("top_k", 5))
        self.dense_weight = float(ret_cfg.get("dense_weight", 0.65))
        self.lexical_weight = float(ret_cfg.get("lexical_weight", 0.35))
        self.default_min_score = float(ret_cfg.get("min_score", 0.15))

    def _get_encoder(self) -> Optional[DenseEncoder]:
        if self.index.embeddings is None:
            return None
        if self._encoder is None:
            model_name = self.index.manifest.get("embedding_model") or self.config["index"]["embedding_model"]
            self._encoder = DenseEncoder(
                model_name,
                query_prefix=self.index.manifest.get("query_prefix", "query: "),
                passage_prefix=self.index.manifest.get("passage_prefix", "passage: "),
                max_length=int(self.config["index"].get("max_length", 512)),
            )
        return self._encoder

    def _lexical_scores(self, query: str) -> np.ndarray:
        exact = self.index.bm25_exact.score_all(query)
        folded = self.index.bm25_folded.score_all(query)
        return (0.7 * exact + 0.3 * folded).astype(np.float32)

    def _dense_scores(self, query: str) -> Optional[np.ndarray]:
        if self.index.embeddings is None or self.index.embeddings.size == 0:
            return None
        encoder = self._get_encoder()
        if encoder is None:
            return None
        q_vec = encoder.encode_query(query)
        sims = np.dot(self.index.embeddings, q_vec).astype(np.float32)
        return np.clip(sims, 0.0, 1.0)

    def _format_hit(
        self,
        rec: Dict[str, Any],
        *,
        score: float,
        dense_score: Optional[float],
        lexical_score: float,
        pinned: bool = False,
        purpose: Optional[str] = None,
    ) -> Dict[str, Any]:
        citation = self.corpus.format_citation(rec["clause_id"])
        hit: Dict[str, Any] = {
            "clause_id": rec["clause_id"],
            "source_id": rec["source_id"],
            "version_id": rec["version_id"],
            "article": rec.get("article"),
            "clause": rec.get("clause"),
            "point": rec.get("point"),
            "title": rec.get("title"),
            "score": round(float(score), 4),
            "dense_score": round(float(dense_score), 4) if dense_score is not None else None,
            "lexical_score": round(float(lexical_score), 4),
            "pinned": pinned,
            "retrieval_text": rec.get("retrieval_text"),
            "verbatim_text": citation.get("verbatim_text"),
            "citation": citation,
        }
        if purpose is not None:
            hit["purpose"] = purpose
        return hit

    def retrieve(
        self,
        query: str,
        *,
        top_k: Optional[int] = None,
        version_ids: Optional[Iterable[str]] = None,
        source_ids: Optional[Iterable[str]] = None,
        required_evidence_ids: Optional[Iterable[str]] = None,
        min_score: Optional[float] = None,
        purpose: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Retrieve ranked clauses with optional version/source filtering and pinned evidence."""
        k = self.default_top_k if top_k is None else int(top_k)
        threshold = self.default_min_score if min_score is None else float(min_score)
        allowed_versions = set(version_ids) if version_ids is not None else None
        allowed_sources = set(source_ids) if source_ids is not None else None
        pinned_ids = list(dict.fromkeys(required_evidence_ids or []))
        pinned_set = set(pinned_ids)

        raw_lex = self._lexical_scores(query)
        norm_lex = _min_max_normalize(raw_lex)
        raw_dense = self._dense_scores(query)

        if raw_dense is not None:
            norm_dense = _min_max_normalize(raw_dense)
            combined = self.dense_weight * norm_dense + self.lexical_weight * norm_lex
        else:
            combined = norm_lex

        # Build lookup for pinned clauses (always retained per contracts/io_schema.md)
        record_idx_by_id = {rec["clause_id"]: i for i, rec in enumerate(self.index.records)}

        hits: List[Dict[str, Any]] = []
        included: set[str] = set()

        for cid in pinned_ids:
            idx = record_idx_by_id.get(cid)
            if idx is None:
                continue
            rec = self.index.records[idx]
            hits.append(
                self._format_hit(
                    rec,
                    score=float(combined[idx]),
                    dense_score=float(raw_dense[idx]) if raw_dense is not None else None,
                    lexical_score=float(raw_lex[idx]),
                    pinned=True,
                    purpose=purpose,
                )
            )
            included.add(cid)

        # Rank remaining filtered candidates
        candidate_indices: List[int] = []
        for idx, rec in enumerate(self.index.records):
            cid = rec["clause_id"]
            if cid in included:
                continue
            if allowed_versions is not None and rec["version_id"] not in allowed_versions:
                continue
            if allowed_sources is not None and rec["source_id"] not in allowed_sources:
                continue
            # Keep candidates above threshold (or if raw lexical > 0 when dense is absent)
            if float(combined[idx]) < threshold:
                continue
            candidate_indices.append(idx)

        candidate_indices.sort(
            key=lambda i: (float(combined[i]), float(raw_lex[i])),
            reverse=True,
        )

        remaining_slots = max(0, k - len(hits))
        for idx in candidate_indices[:remaining_slots]:
            rec = self.index.records[idx]
            hits.append(
                self._format_hit(
                    rec,
                    score=float(combined[idx]),
                    dense_score=float(raw_dense[idx]) if raw_dense is not None else None,
                    lexical_score=float(raw_lex[idx]),
                    pinned=False,
                    purpose=purpose,
                )
            )

        return hits

    def retrieve_for_legal_result(
        self,
        query: str,
        legal_result: Dict[str, Any],
        *,
        top_k: Optional[int] = None,
        extra_version_ids: Optional[Iterable[str]] = None,
    ) -> Dict[str, Any]:
        """Retrieve clauses honoring contracts/io_schema.md version & transition rules.

        - Uses applicable_versions['procedure'] to filter procedure candidates.
        - Uses applicable_versions['authority'] to filter authority candidates.
        - Always preserves legal_result['evidence_ids'] (pinned) even across versions.
        """
        k = self.default_top_k if top_k is None else int(top_k)
        applicable = legal_result.get("applicable_versions") or {}
        proc_v = applicable.get("procedure")
        auth_v = applicable.get("authority")
        pinned = list(dict.fromkeys(legal_result.get("evidence_ids") or []))

        # Collect version_ids from comparison_by_version if present
        comp_versions = [
            side["version_id"]
            for side in (legal_result.get("comparison_by_version") or [])
            if side.get("version_id")
        ]

        by_purpose: Dict[str, List[Dict[str, Any]]] = {}
        merged: List[Dict[str, Any]] = []
        seen: set[str] = set()

        def _add_unique(items: List[Dict[str, Any]]) -> None:
            for item in items:
                cid = item["clause_id"]
                if cid not in seen:
                    merged.append(item)
                    seen.add(cid)

        if proc_v or auth_v:
            # Transition / dual-purpose mode
            if proc_v:
                proc_hits = self.retrieve(
                    query,
                    top_k=k,
                    version_ids=[proc_v],
                    required_evidence_ids=pinned,
                    purpose="procedure",
                )
                by_purpose["procedure"] = proc_hits
                _add_unique(proc_hits)
            else:
                by_purpose["procedure"] = []

            if auth_v:
                auth_hits = self.retrieve(
                    query,
                    top_k=k,
                    version_ids=[auth_v],
                    required_evidence_ids=pinned,
                    purpose="authority",
                )
                by_purpose["authority"] = auth_hits
                _add_unique(auth_hits)
            else:
                by_purpose["authority"] = []
        else:
            version_filter: Optional[List[str]] = None
            if comp_versions:
                version_filter = list(dict.fromkeys(comp_versions))
            elif extra_version_ids:
                version_filter = list(dict.fromkeys(extra_version_ids))

            hits = self.retrieve(
                query,
                top_k=k,
                version_ids=version_filter,
                required_evidence_ids=pinned,
            )
            _add_unique(hits)

        return {
            "index_version": self.index.manifest.get("index_version"),
            "corpus_sha256": self.index.manifest.get("corpus_sha256"),
            "backend": self.index.manifest.get("backend"),
            "hits": merged[: max(k, len(pinned))],
            "by_purpose": by_purpose,
        }


def retrieve_clauses(
    query: str,
    *,
    top_k: int = 5,
    version_ids: Optional[Iterable[str]] = None,
    source_ids: Optional[Iterable[str]] = None,
    required_evidence_ids: Optional[Iterable[str]] = None,
    min_score: Optional[float] = None,
    index_dir: Optional[str | Path] = None,
    config_path: Optional[str | Path] = None,
    project_root: Optional[str | Path] = None,
) -> List[Dict[str, Any]]:
    """Shared T03 retrieval entry point for V02 Basic RAG and downstream callers."""
    retriever = ClauseRetriever(
        index_dir=index_dir,
        config_path=config_path,
        project_root=project_root,
    )
    return retriever.retrieve(
        query,
        top_k=top_k,
        version_ids=version_ids,
        source_ids=source_ids,
        required_evidence_ids=required_evidence_ids,
        min_score=min_score,
    )


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Query the T03 legal clause index (shared with V02 Basic RAG)."
    )
    parser.add_argument("--query", required=True, help="Vietnamese legal query text.")
    parser.add_argument("--top-k", type=int, default=5, help="Number of clauses to return.")
    parser.add_argument(
        "--version-id",
        action="append",
        dest="version_ids",
        default=None,
        help="Filter by legal version_id (repeatable).",
    )
    parser.add_argument("--index-dir", default=None, help="Path to built index directory.")
    parser.add_argument("--config", default=str(DEFAULT_CONFIG_PATH), help="Path to RAG config JSON.")
    parser.add_argument("--project-root", default=str(PROJECT_ROOT), help="Project root directory.")
    args = parser.parse_args(argv)

    results = retrieve_clauses(
        args.query,
        top_k=args.top_k,
        version_ids=args.version_ids,
        index_dir=args.index_dir,
        config_path=args.config,
        project_root=args.project_root,
    )
    print(json.dumps(results, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
