"""T03: Reproducible hybrid (dense + BM25 lexical) indexer for data/legal/clauses.jsonl."""

from __future__ import annotations

import argparse
import json
import math
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

import numpy as np

from .corpus import DEFAULT_CONFIG_PATH, PROJECT_ROOT, LegalCorpus, load_config, load_corpus


_TOKEN_RE = re.compile(r"[0-9a-zA-ZÀ-ỹ]+(?:[/\-.][0-9a-zA-ZÀ-ỹ]+)*", re.UNICODE)


def strip_accents(text: str) -> str:
    text = text.replace("đ", "d").replace("Đ", "D")
    decomposed = unicodedata.normalize("NFD", text)
    return "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")


def tokenize(text: str, *, fold_accents: bool = False) -> List[str]:
    cleaned = strip_accents(text) if fold_accents else text
    raw_tokens = _TOKEN_RE.findall(cleaned.lower())
    tokens: List[str] = []
    for tok in raw_tokens:
        tokens.append(tok)
        # Also split compound identifiers (e.g. 31/2024/qh15 -> 31, 2024, qh15)
        if "/" in tok or "-" in tok:
            for part in re.split(r"[/\-]", tok):
                if part and part != tok:
                    tokens.append(part)
    return tokens


def compose_index_text(clause: Dict[str, Any], source: Optional[Dict[str, Any]] = None) -> str:
    """Compose the searchable text for a clause from retrieval_text and structured metadata."""
    parts: List[str] = []
    header_bits: List[str] = []
    if clause.get("point"):
        header_bits.append(f"Điểm {clause['point']}")
    if clause.get("clause") is not None:
        header_bits.append(f"Khoản {clause['clause']}")
    if clause.get("article") is not None:
        header_bits.append(f"Điều {clause['article']}")
    if source and source.get("number"):
        header_bits.append(f"{source.get('title', '')} {source['number']}".strip())
    if header_bits:
        parts.append(" ".join(header_bits) + ".")
    if clause.get("title"):
        parts.append(str(clause["title"]).strip() + ".")
    retrieval_text = (clause.get("retrieval_text") or "").strip()
    if retrieval_text:
        parts.append(retrieval_text)
    return " ".join(parts)


class BM25Index:
    """Lightweight, serializable Okapi BM25 index (exact + accent-folded)."""

    def __init__(
        self,
        doc_tokens: List[List[str]],
        *,
        k1: float = 1.5,
        b: float = 0.75,
        fold_accents: bool = False,
    ) -> None:
        self.k1 = float(k1)
        self.b = float(b)
        self.fold_accents = bool(fold_accents)
        self.doc_count = len(doc_tokens)
        self.doc_freqs: List[Dict[str, int]] = []
        self.doc_lengths: List[int] = []
        df: Counter[str] = Counter()

        for tokens in doc_tokens:
            counts = Counter(tokens)
            self.doc_freqs.append(dict(counts))
            self.doc_lengths.append(len(tokens))
            for term in counts:
                df[term] += 1

        self.avg_doc_len = (
            sum(self.doc_lengths) / self.doc_count if self.doc_count > 0 else 0.0
        )
        self.idf: Dict[str, float] = {
            term: math.log(1.0 + (self.doc_count - freq + 0.5) / (freq + 0.5))
            for term, freq in df.items()
        }

    def score_all(self, query: str) -> np.ndarray:
        scores = np.zeros(self.doc_count, dtype=np.float32)
        if self.doc_count == 0 or self.avg_doc_len == 0.0:
            return scores
        q_tokens = tokenize(query, fold_accents=self.fold_accents)
        if not q_tokens:
            return scores
        for idx in range(self.doc_count):
            tf_map = self.doc_freqs[idx]
            dl = self.doc_lengths[idx]
            denom_norm = self.k1 * (1.0 - self.b + self.b * (dl / self.avg_doc_len))
            total = 0.0
            for term in q_tokens:
                tf = tf_map.get(term, 0)
                if tf == 0:
                    continue
                idf = self.idf.get(term, 0.0)
                total += idf * ((tf * (self.k1 + 1.0)) / (tf + denom_norm))
            scores[idx] = total
        return scores

    def to_dict(self) -> Dict[str, Any]:
        return {
            "k1": self.k1,
            "b": self.b,
            "fold_accents": self.fold_accents,
            "doc_count": self.doc_count,
            "avg_doc_len": self.avg_doc_len,
            "doc_lengths": self.doc_lengths,
            "doc_freqs": self.doc_freqs,
            "idf": self.idf,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "BM25Index":
        obj = cls([], k1=data["k1"], b=data["b"], fold_accents=data.get("fold_accents", False))
        obj.doc_count = int(data["doc_count"])
        obj.avg_doc_len = float(data["avg_doc_len"])
        obj.doc_lengths = [int(x) for x in data["doc_lengths"]]
        obj.doc_freqs = list(data["doc_freqs"])
        obj.idf = {k: float(v) for k, v in data["idf"].items()}
        return obj


class DenseEncoder:
    """Local multilingual HuggingFace transformer encoder with mean pooling + L2 norm."""

    def __init__(
        self,
        model_name: str,
        *,
        query_prefix: str = "query: ",
        passage_prefix: str = "passage: ",
        max_length: int = 512,
        batch_size: int = 16,
        device: Optional[str] = None,
    ) -> None:
        self.model_name = model_name
        self.query_prefix = query_prefix
        self.passage_prefix = passage_prefix
        self.max_length = max_length
        self.batch_size = batch_size
        self._device = device
        self._tokenizer = None
        self._model = None

    def _ensure_loaded(self) -> None:
        if self._model is not None:
            return
        import torch
        from transformers import AutoModel, AutoTokenizer

        if self._device is None:
            self._device = "cuda" if torch.cuda.is_available() else "cpu"
        self._tokenizer = AutoTokenizer.from_pretrained(self.model_name)
        self._model = AutoModel.from_pretrained(self.model_name)
        self._model.to(self._device)
        self._model.eval()

    def _encode(self, texts: Sequence[str]) -> np.ndarray:
        import torch

        self._ensure_loaded()
        assert self._tokenizer is not None and self._model is not None
        all_vecs: List[np.ndarray] = []
        with torch.no_grad():
            for start in range(0, len(texts), self.batch_size):
                batch = list(texts[start : start + self.batch_size])
                encoded = self._tokenizer(
                    batch,
                    padding=True,
                    truncation=True,
                    max_length=self.max_length,
                    return_tensors="pt",
                )
                encoded = {k: v.to(self._device) for k, v in encoded.items()}
                outputs = self._model(**encoded)
                mask = encoded["attention_mask"].unsqueeze(-1).expand(outputs.last_hidden_state.size()).float()
                summed = torch.sum(outputs.last_hidden_state * mask, dim=1)
                counts = torch.clamp(mask.sum(dim=1), min=1e-9)
                pooled = summed / counts
                normalized = torch.nn.functional.normalize(pooled, p=2, dim=1)
                all_vecs.append(normalized.cpu().numpy().astype(np.float32))
        if not all_vecs:
            return np.zeros((0, 0), dtype=np.float32)
        return np.vstack(all_vecs)

    def encode_passages(self, passages: Sequence[str]) -> np.ndarray:
        prefixed = [f"{self.passage_prefix}{p}" for p in passages]
        return self._encode(prefixed)

    def encode_query(self, query: str) -> np.ndarray:
        vecs = self._encode([f"{self.query_prefix}{query}"])
        return vecs[0]


@dataclass
class ClauseIndex:
    manifest: Dict[str, Any]
    records: List[Dict[str, Any]]
    bm25_exact: BM25Index
    bm25_folded: BM25Index
    embeddings: Optional[np.ndarray] = None

    @property
    def clause_ids(self) -> List[str]:
        return [r["clause_id"] for r in self.records]


def build_index(
    *,
    config_path: Optional[str | Path] = None,
    project_root: Optional[str | Path] = None,
    output_dir: Optional[str | Path] = None,
    backend: Optional[str] = None,
    save: bool = True,
    encoder: Optional[DenseEncoder] = None,
) -> ClauseIndex:
    """Build a reproducible clause index from data/legal/clauses.jsonl."""
    cfg = load_config(config_path)
    idx_cfg = cfg["index"]
    corpus: LegalCorpus = load_corpus(project_root=project_root, config=cfg)

    selected_backend = backend or idx_cfg.get("backend", "hybrid")
    records: List[Dict[str, Any]] = []
    exact_tokens: List[List[str]] = []
    folded_tokens: List[List[str]] = []
    passages: List[str] = []

    for clause in corpus.clauses:
        source = corpus.sources_by_id.get(clause["source_id"])
        index_text = compose_index_text(clause, source)
        passages.append(index_text)
        exact_tokens.append(tokenize(index_text, fold_accents=False))
        folded_tokens.append(tokenize(index_text, fold_accents=True))
        records.append(
            {
                "clause_id": clause["clause_id"],
                "source_id": clause["source_id"],
                "version_id": clause["version_id"],
                "article": clause.get("article"),
                "clause": clause.get("clause"),
                "point": clause.get("point"),
                "title": clause.get("title"),
                "retrieval_text": clause.get("retrieval_text"),
                "index_text": index_text,
            }
        )

    bm25_cfg = idx_cfg.get("bm25", {})
    bm25_exact = BM25Index(
        exact_tokens,
        k1=bm25_cfg.get("k1", 1.5),
        b=bm25_cfg.get("b", 0.75),
        fold_accents=False,
    )
    bm25_folded = BM25Index(
        folded_tokens,
        k1=bm25_cfg.get("k1", 1.5),
        b=bm25_cfg.get("b", 0.75),
        fold_accents=True,
    )

    embeddings: Optional[np.ndarray] = None
    actual_backend = selected_backend
    embedding_dim: Optional[int] = None
    if selected_backend in ("hybrid", "dense"):
        enc = encoder or DenseEncoder(
            idx_cfg["embedding_model"],
            query_prefix=idx_cfg.get("query_prefix", "query: "),
            passage_prefix=idx_cfg.get("passage_prefix", "passage: "),
            max_length=int(idx_cfg.get("max_length", 512)),
            batch_size=int(idx_cfg.get("batch_size", 16)),
        )
        embeddings = enc.encode_passages(passages)
        embedding_dim = int(embeddings.shape[1]) if embeddings.ndim == 2 and embeddings.size else 0
    else:
        actual_backend = "lexical"

    versions_present = sorted({r["version_id"] for r in records})
    manifest = {
        "index_version": idx_cfg.get("index_version", "idx-s05-v1.0"),
        "config_version": cfg.get("config_version", "rag-config-v1.0"),
        "built_at": datetime.now(timezone.utc).isoformat(),
        "corpus_path": idx_cfg.get("clauses_path", "data/legal/clauses.jsonl"),
        "corpus_sha256": corpus.clauses_sha256,
        "clause_count": len(records),
        "clause_ids": [r["clause_id"] for r in records],
        "versions_present": versions_present,
        "backend": actual_backend,
        "embedding_model": idx_cfg.get("embedding_model") if embeddings is not None else None,
        "embedding_dim": embedding_dim,
        "query_prefix": idx_cfg.get("query_prefix", "query: "),
        "passage_prefix": idx_cfg.get("passage_prefix", "passage: "),
    }

    clause_index = ClauseIndex(
        manifest=manifest,
        records=records,
        bm25_exact=bm25_exact,
        bm25_folded=bm25_folded,
        embeddings=embeddings,
    )

    if save:
        root = Path(project_root).resolve() if project_root is not None else PROJECT_ROOT
        target_dir = Path(output_dir) if output_dir is not None else (root / idx_cfg.get("output_dir", "rag/index_store"))
        save_index(clause_index, target_dir)

    return clause_index


def save_index(clause_index: ClauseIndex, target_dir: Path) -> None:
    target_dir.mkdir(parents=True, exist_ok=True)
    (target_dir / "manifest.json").write_text(
        json.dumps(clause_index.manifest, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (target_dir / "records.json").write_text(
        json.dumps(clause_index.records, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (target_dir / "bm25.json").write_text(
        json.dumps(
            {
                "exact": clause_index.bm25_exact.to_dict(),
                "folded": clause_index.bm25_folded.to_dict(),
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    emb_path = target_dir / "embeddings.npy"
    if clause_index.embeddings is not None:
        np.save(emb_path, clause_index.embeddings)
    elif emb_path.exists():
        emb_path.unlink()


def load_index(index_dir: str | Path) -> ClauseIndex:
    target_dir = Path(index_dir)
    manifest = json.loads((target_dir / "manifest.json").read_text(encoding="utf-8"))
    records = json.loads((target_dir / "records.json").read_text(encoding="utf-8"))
    bm25_data = json.loads((target_dir / "bm25.json").read_text(encoding="utf-8"))
    emb_path = target_dir / "embeddings.npy"
    embeddings = np.load(emb_path) if emb_path.is_file() else None
    return ClauseIndex(
        manifest=manifest,
        records=records,
        bm25_exact=BM25Index.from_dict(bm25_data["exact"]),
        bm25_folded=BM25Index.from_dict(bm25_data["folded"]),
        embeddings=embeddings,
    )


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Build the T03 legal clause index from data/legal/clauses.jsonl."
    )
    parser.add_argument("--config", default=str(DEFAULT_CONFIG_PATH), help="Path to RAG config JSON.")
    parser.add_argument("--project-root", default=str(PROJECT_ROOT), help="Project root directory.")
    parser.add_argument("--output-dir", default=None, help="Directory to write index artifacts.")
    parser.add_argument(
        "--lexical-only",
        action="store_true",
        help="Build BM25 lexical index only (no transformer download).",
    )
    args = parser.parse_args(argv)

    idx = build_index(
        config_path=args.config,
        project_root=args.project_root,
        output_dir=args.output_dir,
        backend="lexical" if args.lexical_only else None,
        save=True,
    )
    print(json.dumps(idx.manifest, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
