"""Corpus loading, SHA-256 verification, and citation formatting for data/legal/."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional


DEFAULT_CONFIG_PATH = Path(__file__).resolve().parent / "configs" / "default.json"
PROJECT_ROOT = Path(__file__).resolve().parents[1]


class CorpusError(Exception):
    """Raised when legal corpus files are missing or malformed."""


def load_config(config_path: Optional[str | Path] = None) -> Dict[str, Any]:
    path = Path(config_path) if config_path is not None else DEFAULT_CONFIG_PATH
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise CorpusError(f"Failed to read RAG config {path}: {exc}") from exc


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError) as exc:
        raise CorpusError(f"{path}: {exc}") from exc


def _read_jsonl(path: Path) -> List[Dict[str, Any]]:
    records: List[Dict[str, Any]] = []
    try:
        with path.open(encoding="utf-8") as stream:
            for line_no, raw in enumerate(stream, 1):
                line = raw.strip()
                if not line:
                    continue
                try:
                    record = json.loads(line)
                except ValueError as exc:
                    raise CorpusError(f"{path}, line {line_no}: {exc}") from exc
                if not isinstance(record, dict):
                    raise CorpusError(f"{path}, line {line_no}: expected JSON object.")
                records.append(record)
    except (OSError, UnicodeError) as exc:
        raise CorpusError(f"{path}: {exc}") from exc
    return records


def resolve_pdf_path(
    source_record: Dict[str, Any],
    pdf_lookup_roots: List[str],
    project_root: Path,
    *,
    verify_sha256: bool = False,
) -> Optional[Path]:
    """Resolve a source's PDF file against pdf_lookup_roots per contracts/io_schema.md."""
    rel_pdf = source_record.get("pdf_path")
    if not rel_pdf:
        return None
    for root_str in pdf_lookup_roots:
        candidate = (project_root / root_str / rel_pdf).resolve()
        if candidate.is_file():
            if verify_sha256:
                expected = source_record.get("sha256")
                actual = sha256_file(candidate)
                if expected and actual != expected:
                    raise CorpusError(
                        f"SHA-256 mismatch for {candidate}: expected {expected}, got {actual}"
                    )
            return candidate
    return None


@dataclass(frozen=True)
class LegalCorpus:
    project_root: Path
    clauses_path: Path
    clauses_sha256: str
    clauses: List[Dict[str, Any]]
    clauses_by_id: Dict[str, Dict[str, Any]]
    sources_by_id: Dict[str, Dict[str, Any]]
    versions_by_id: Dict[str, Dict[str, Any]]
    amendments: List[Dict[str, Any]]
    comparisons: List[Dict[str, Any]]
    pdf_lookup_roots: List[str]

    def format_citation(self, clause_id: str, *, verify_pdf_sha256: bool = False) -> Dict[str, Any]:
        """Build a verifiable citation record by joining clause + sources.json."""
        clause = self.clauses_by_id.get(clause_id)
        if clause is None:
            raise CorpusError(f"Unknown clause_id: {clause_id!r}")
        source = self.sources_by_id.get(clause["source_id"], {})
        version = self.versions_by_id.get(clause["version_id"], {})
        location = clause.get("location") or {}
        gazette = location.get("official_gazette") or {}

        resolved_pdf = resolve_pdf_path(
            source,
            self.pdf_lookup_roots,
            self.project_root,
            verify_sha256=verify_pdf_sha256,
        )

        # Pick the most specific openable URL available
        openable_url = (
            gazette.get("url")
            or location.get("official_pdf_url")
            or location.get("official_text_url")
            or source.get("official_pdf_url")
            or source.get("official_url")
        )

        return {
            "clause_id": clause["clause_id"],
            "source_id": clause["source_id"],
            "version_id": clause["version_id"],
            "document_number": source.get("number"),
            "document_title": source.get("title"),
            "issuing_authority": source.get("issuing_authority"),
            "issued_on": source.get("issued_on"),
            "effective_from": version.get("general_effective_from"),
            "article": clause.get("article"),
            "clause": clause.get("clause"),
            "point": clause.get("point"),
            "title": clause.get("title"),
            "verbatim_text": clause.get("verbatim_text"),
            "pdf_path": source.get("pdf_path"),
            "resolved_pdf_path": str(resolved_pdf) if resolved_pdf else None,
            "pdf_page": location.get("pdf_page"),
            "pdf_pages": location.get("pdf_pages"),
            "official_url": source.get("official_url"),
            "official_pdf_url": source.get("official_pdf_url"),
            "openable_url": openable_url,
            "official_gazette": gazette or None,
        }

    def format_short_label(self, clause_id: str) -> str:
        """Human-readable Vietnamese legal citation label."""
        c = self.clauses_by_id[clause_id]
        src = self.sources_by_id.get(c["source_id"], {})
        parts = []
        if c.get("point"):
            parts.append(f"điểm {c['point']}")
        if c.get("clause") is not None:
            parts.append(f"khoản {c['clause']}")
        if c.get("article") is not None:
            parts.append(f"Điều {c['article']}")
        doc_num = src.get("number") or c["source_id"]
        doc_title = src.get("title") or ""
        prefix = " ".join(parts)
        if prefix:
            prefix = prefix[0].upper() + prefix[1:]
        return f"{prefix} {doc_title} số {doc_num} [{clause_id}]".strip()


def load_corpus(
    project_root: Optional[str | Path] = None,
    config: Optional[Dict[str, Any]] = None,
) -> LegalCorpus:
    root = Path(project_root).resolve() if project_root is not None else PROJECT_ROOT
    cfg = config if config is not None else load_config()
    idx_cfg = cfg.get("index", {})

    clauses_path = root / idx_cfg.get("clauses_path", "data/legal/clauses.jsonl")
    sources_path = root / idx_cfg.get("sources_path", "data/legal/sources.json")
    versions_path = root / idx_cfg.get("versions_path", "data/legal/versions.json")
    comparison_path = root / idx_cfg.get("comparison_path", "data/legal/comparison.jsonl")

    clauses = _read_jsonl(clauses_path)
    clauses_sha256 = sha256_file(clauses_path)
    clauses_by_id: Dict[str, Dict[str, Any]] = {}
    for c in clauses:
        cid = c.get("clause_id")
        if not isinstance(cid, str) or not cid:
            raise CorpusError(f"{clauses_path}: clause missing valid clause_id")
        if cid in clauses_by_id:
            raise CorpusError(f"{clauses_path}: duplicate clause_id {cid!r}")
        clauses_by_id[cid] = c

    sources_doc = _read_json(sources_path)
    sources_by_id = {
        s["source_id"]: s
        for s in sources_doc.get("sources", [])
        if isinstance(s, dict) and s.get("source_id")
    }
    pdf_lookup_roots = list(sources_doc.get("pdf_lookup_roots", ["."]))

    versions_doc = _read_json(versions_path)
    versions_by_id = {
        v["version_id"]: v
        for v in versions_doc.get("versions", [])
        if isinstance(v, dict) and v.get("version_id")
    }
    amendments = list(versions_doc.get("amendments", []))

    comparisons: List[Dict[str, Any]] = []
    if comparison_path.is_file():
        comparisons = _read_jsonl(comparison_path)

    return LegalCorpus(
        project_root=root,
        clauses_path=clauses_path,
        clauses_sha256=clauses_sha256,
        clauses=clauses,
        clauses_by_id=clauses_by_id,
        sources_by_id=sources_by_id,
        versions_by_id=versions_by_id,
        amendments=amendments,
        comparisons=comparisons,
        pdf_lookup_roots=pdf_lookup_roots,
    )
