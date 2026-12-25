"""T01 & T05: Integrated RAG pipeline combining T02 router, S04 legal engine, T03 retriever, and T04 synthesizer."""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence

from legal.land_rules import USE_CUTOFF
from legal.service import resolve_case

from .answer import NO_EVIDENCE_CONCLUSION, synthesize_answer
from .corpus import DEFAULT_CONFIG_PATH, PROJECT_ROOT, load_config
from .judge import gather_hits, judge
from .llm import BaseLLMClient, LLMServiceError, build_llm_client
from .retriever import ClauseRetriever
from .router import classify_and_extract


class LegalRAGPipeline:
    """End-to-end grounded legal Q&A pipeline (T01–T05)."""

    def __init__(
        self,
        *,
        config_path: Optional[str | Path] = None,
        project_root: Optional[str | Path] = None,
        index_dir: Optional[str | Path] = None,
        retriever: Optional[ClauseRetriever] = None,
        llm_client: Optional[BaseLLMClient] = None,
        use_llm: Optional[bool] = None,
        auto_build_lexical: bool = False,
        retrieval_backend: Optional[str] = None,
    ) -> None:
        self.config = load_config(config_path)
        self.project_root = (
            Path(project_root).resolve() if project_root is not None else PROJECT_ROOT
        )
        self.retriever = retriever or ClauseRetriever(
            index_dir=index_dir,
            config_path=config_path,
            project_root=self.project_root,
            auto_build_lexical=auto_build_lexical,
            retrieval_backend=retrieval_backend,
        )
        self.corpus = self.retriever.corpus
        self.llm_client = llm_client if llm_client is not None else build_llm_client(self.config)

        pipe_cfg = self.config.get("pipeline", {})
        if use_llm is not None:
            self.use_llm_router = bool(use_llm)
            self.use_llm_synthesizer = bool(use_llm)
        else:
            self.use_llm_router = bool(pipe_cfg.get("use_llm_router", True))
            self.use_llm_synthesizer = bool(pipe_cfg.get("use_llm_synthesizer", True))

        self.use_llm_judge = bool(pipe_cfg.get("use_llm_judge", False)) and self.use_llm_synthesizer
        self.fallback_to_rule_router = bool(pipe_cfg.get("fallback_to_rule_router", True))
        self.fallback_to_template_synthesizer = bool(
            pipe_cfg.get("fallback_to_template_synthesizer", True)
        )

    def _assemble_output(
        self,
        *,
        case_id: str,
        legal_result: Dict[str, Any],
        retrieval_info: Dict[str, Any],
        synthesis: Dict[str, Any],
        router_meta: Dict[str, Any],
        elapsed_ms: float,
    ) -> Dict[str, Any]:
        # Preserve exact S01/S04 contract fields at the top level
        state = synthesis.get("state", legal_result["state"])
        output: Dict[str, Any] = {
            "case_id": case_id,
            "state": state,
            "conclusion": (
                NO_EVIDENCE_CONCLUSION
                if state == "no_evidence"
                else synthesis.get("conclusion", legal_result.get("conclusion"))
            ),
            "reason": legal_result.get("reason"),
            "applicable_versions": legal_result.get(
                "applicable_versions", {"procedure": None, "authority": None}
            ),
            "evidence_ids": legal_result.get("evidence_ids", []),
            "missing_facts": legal_result.get("missing_facts", []),
            "clarifying_question": legal_result.get("clarifying_question"),
            "trace": legal_result.get("trace", []),
            "answer_text": synthesis.get("answer_text"),
            "citations": synthesis.get("citations", []),
            "retrieved_clauses": retrieval_info.get("hits", []),
            "rag_trace": {
                "config_version": self.config.get("config_version"),
                "index_version": retrieval_info.get("index_version"),
                "corpus_sha256": retrieval_info.get("corpus_sha256"),
                "retrieval_backend": retrieval_info.get("backend"),
                "router": router_meta,
                "retrieval_by_purpose": {
                    k: [h["clause_id"] for h in v]
                    for k, v in (retrieval_info.get("by_purpose") or {}).items()
                },
                "synthesis": {
                    "source": synthesis.get("synthesis_source"),
                    "model": synthesis.get("model"),
                    "citation_check": synthesis.get("citation_check"),
                    "final_citation_check": synthesis.get("final_citation_check"),
                    "error": synthesis.get("error"),
                },
                "latency_ms": round(elapsed_ms, 2),
            },
        }
        if "comparison_by_version" in legal_result:
            output["comparison_by_version"] = legal_result["comparison_by_version"]
        if state == "error":
            output["error_type"] = (
                synthesis.get("error_type")
                or legal_result.get("error_type")
                or "runtime"
            )
        return output

    def _run_judge(self, situation, question, legal_result, retrieval_info):
        """Return (synthesis, error, legal_result, retrieval_info); synthesis None means use the S04 path."""
        ids = gather_hits(self.retriever, situation, question, legal_result)
        try:
            synthesis = judge(
                situation=situation, question=question, legal_result=legal_result,
                ids=ids, corpus=self.corpus, llm_client=self.llm_client,
            )
        except LLMServiceError as exc:
            if not self.fallback_to_template_synthesizer:
                raise
            return None, str(exc), legal_result, retrieval_info
        state = synthesis["state"]
        agrees = state == legal_result.get("state")
        evidence = synthesis["cited_ids"]
        if agrees and state != "no_evidence":
            # keep the S04 sources (e.g. the amending law) even when the wording does not cite them
            evidence = [c for c in dict.fromkeys([*legal_result.get("evidence_ids", []), *evidence]) if c in ids]
            synthesis = {**synthesis, "citations": [self.corpus.format_citation(c) for c in evidence]}
        legal_result = {
            **legal_result,
            "state": state,
            "conclusion": synthesis["conclusion"],
            "reason": legal_result.get("reason") if agrees else None,
            "evidence_ids": evidence,
            "missing_facts": legal_result.get("missing_facts", []) if agrees else [],
            "clarifying_question": synthesis["clarifying_question"],
            "trace": legal_result.get("trace", []) if agrees else [],
        }
        if not agrees:
            legal_result.pop("comparison_by_version", None)
        hits = [
            {"clause_id": cid, "citation": self.corpus.format_citation(cid),
             "verbatim_text": self.corpus.format_citation(cid).get("verbatim_text")}
            for cid in ids
        ]
        return synthesis, None, legal_result, {**retrieval_info, "hits": hits}

    def run_structured(
        self,
        payload: Dict[str, Any],
        *,
        situation: str = "",
        top_k: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Run S04 -> T03 -> T04 on an already-classified S01/S04 payload."""
        t0 = time.perf_counter()
        case_id = str(payload.get("case_id", "AD-HOC"))
        question = str(payload.get("question", ""))

        legal_result = resolve_case(payload, project_root=self.project_root)

        extra_versions: Optional[List[str]] = None
        if payload.get("legal_version_id"):
            extra_versions = [payload["legal_version_id"]]

        query_text = f"{situation.strip()} {question.strip()}".strip()
        if legal_result["state"] == "no_evidence":
            # Do not attach spurious citations for out-of-scope / no_evidence cases,
            # but still record retrieval diagnostics for T07 error analysis.
            retrieval_info = self.retriever.retrieve_for_legal_result(
                query_text, legal_result, top_k=top_k, extra_version_ids=extra_versions
            )
        else:
            retrieval_info = self.retriever.retrieve_for_legal_result(
                query_text, legal_result, top_k=top_k, extra_version_ids=extra_versions
            )

        synthesis = synthesize_answer(
            situation=situation,
            question=question,
            legal_result=legal_result,
            retrieved_hits=retrieval_info.get("hits", []),
            corpus=self.corpus,
            llm_client=self.llm_client,
            use_llm=self.use_llm_synthesizer,
            fallback_to_template=self.fallback_to_template_synthesizer,
        )

        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        router_meta = {
            "source": "preclassified_payload",
            "intent": payload.get("intent"),
            "intent_original": payload.get("intent"),
            "intent_final": payload.get("intent"),
            "intent_normalization_reason": None,
            "fact_normalization": [],
            "payload": payload,
            "error": None,
        }
        return self._assemble_output(
            case_id=case_id,
            legal_result=legal_result,
            retrieval_info=retrieval_info,
            synthesis=synthesis,
            router_meta=router_meta,
            elapsed_ms=elapsed_ms,
        )

    def run(
        self,
        situation: str,
        question: str,
        *,
        case_id: str = "AD-HOC",
        top_k: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Run full end-to-end pipeline (T02 -> S04 -> T03 -> T04) from raw situation + question."""
        t0 = time.perf_counter()
        routed = classify_and_extract(
            situation,
            question,
            case_id=case_id,
            llm_client=self.llm_client,
            use_llm=self.use_llm_router,
            fallback_to_rules=self.fallback_to_rule_router,
        )

        if routed["payload"] is None:
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            err_result = {
                "state": "error",
                "error_type": "service_call",
                "conclusion": None,
                "reason": routed.get("error") or "LLM router failed.",
                "applicable_versions": {"procedure": None, "authority": None},
                "evidence_ids": [],
                "missing_facts": [],
                "clarifying_question": None,
                "trace": [],
            }
            return self._assemble_output(
                case_id=case_id,
                legal_result=err_result,
                retrieval_info={
                    "index_version": self.retriever.index.manifest.get("index_version"),
                    "corpus_sha256": self.retriever.index.manifest.get("corpus_sha256"),
                    "backend": self.retriever.index.manifest.get("backend"),
                    "hits": [],
                    "by_purpose": {},
                },
                synthesis={
                    "state": "error",
                    "error_type": "service_call",
                    "conclusion": None,
                    "answer_text": f"Lỗi gọi mô hình phân loại: {routed.get('error')}",
                    "citations": [],
                    "citation_check": {"valid_cited_ids": [], "invalid_cited_ids": [], "all_valid": True, "missing_citations": False},
                    "synthesis_source": "router_error",
                    "model": routed.get("model"),
                    "error": routed.get("error"),
                },
                router_meta=routed,
                elapsed_ms=elapsed_ms,
            )

        payload = routed["payload"]
        facts = payload.get("facts") or {}
        if payload.get("intent") == "transition" and not isinstance(facts.get("issued_at_transition"), bool):
            # S04 requires a Boolean here; keep the unknown state and ask instead of inferring False.
            legal_result = {
                "state": "need_clarification",
                "conclusion": None,
                "reason": "Cần xác định Giấy chứng nhận đã được cấp tại mốc chuyển tiếp hay chưa.",
                "applicable_versions": {"procedure": None, "authority": None},
                "evidence_ids": [],
                "missing_facts": ["issued_at_transition"],
                "clarifying_question": "Tại ngày 01/08/2024, hồ sơ này đã được cấp Giấy chứng nhận chưa?",
                "trace": [],
            }
        else:
            legal_result = resolve_case(payload, project_root=self.project_root)

        extra_versions: Optional[List[str]] = None
        if payload.get("legal_version_id"):
            extra_versions = [payload["legal_version_id"]]

        query_text = f"{situation.strip()} {question.strip()}".strip()
        retrieval_info = self.retriever.retrieve_for_legal_result(
            query_text, legal_result, top_k=top_k, extra_version_ids=extra_versions
        )

        synthesis = judge_error = None
        # facts only the user has, which the judge sometimes assumes: whether the file was taken in,
        # whether they asked for Law 2024, which side of 18/12/1980 "trước năm 1982" falls on
        missing = legal_result.get("missing_facts")
        undecided = missing in (["accepted_before_transition"], ["requests_law_2024"]) or (
            missing == ["stable_use_start_on"]
            and (facts.get("stable_use_started_before_year") or 0) > USE_CUTOFF.year
        )
        if self.use_llm_judge and self.llm_client is not None and not undecided:
            synthesis, judge_error, legal_result, retrieval_info = self._run_judge(
                situation, question, legal_result, retrieval_info
            )
        if synthesis is None:
            synthesis = synthesize_answer(
                situation=situation,
                question=question,
                legal_result=legal_result,
                retrieved_hits=retrieval_info.get("hits", []),
                corpus=self.corpus,
                llm_client=self.llm_client,
                use_llm=self.use_llm_synthesizer,
                fallback_to_template=self.fallback_to_template_synthesizer,
            )
            # keep a judge failure visible to the runner; an existing fallback label already is
            if judge_error and not synthesis["synthesis_source"].startswith("template_fallback"):
                synthesis.update(synthesis_source="template_fallback_judge_error", error=judge_error)

        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        router_meta = {
            "source": routed.get("router_source"),
            "model": routed.get("model"),
            "intent": payload.get("intent"),
            "intent_original": routed.get("intent_original"),
            "intent_final": routed.get("intent_final", payload.get("intent")),
            "intent_normalization_reason": routed.get("intent_normalization_reason"),
            "fact_normalization": routed.get("fact_normalization") or [],
            "payload": payload,
            "reasoning": routed.get("reasoning"),
            "error": routed.get("error"),
        }
        return self._assemble_output(
            case_id=case_id,
            legal_result=legal_result,
            retrieval_info=retrieval_info,
            synthesis=synthesis,
            router_meta=router_meta,
            elapsed_ms=elapsed_ms,
        )

    def run_batch(
        self,
        cases: Iterable[Dict[str, Any]],
        *,
        top_k: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        """Run end-to-end evaluation over a sequence of case dicts using only case_id, situation, question."""
        outputs: List[Dict[str, Any]] = []
        for item in cases:
            outputs.append(
                self.run(
                    situation=item.get("situation", ""),
                    question=item.get("question", ""),
                    case_id=str(item.get("case_id", "AD-HOC")),
                    top_k=top_k,
                )
            )
        return outputs


def answer_question(
    situation: str,
    question: str,
    *,
    case_id: str = "AD-HOC",
    config_path: Optional[str | Path] = None,
    project_root: Optional[str | Path] = None,
    index_dir: Optional[str | Path] = None,
    use_llm: Optional[bool] = None,
    top_k: Optional[int] = None,
) -> Dict[str, Any]:
    """Convenience single-call entry point for demo/app.py and evaluation/run_bench.py."""
    pipeline = LegalRAGPipeline(
        config_path=config_path,
        project_root=project_root,
        index_dir=index_dir,
        use_llm=use_llm,
    )
    return pipeline.run(situation, question, case_id=case_id, top_k=top_k)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run the T05 integrated Legal RAG pipeline on a single question or JSONL file."
    )
    parser.add_argument("--situation", default="", help="User situation text.")
    parser.add_argument("--question", default="", help="User legal question.")
    parser.add_argument("--case-id", default="AD-HOC", help="Case ID.")
    parser.add_argument("--jsonl", default=None, help="Run batch over a JSONL file of cases.")
    parser.add_argument("--output", default=None, help="Write JSON/JSONL output to this path.")
    parser.add_argument("--top-k", type=int, default=5, help="Top-k retrieved clauses.")
    parser.add_argument("--index-dir", default=None, help="Path to built index directory.")
    parser.add_argument("--config", default=str(DEFAULT_CONFIG_PATH), help="Path to RAG config JSON.")
    parser.add_argument("--project-root", default=str(PROJECT_ROOT), help="Project root directory.")
    parser.add_argument(
        "--no-llm",
        action="store_true",
        help="Run deterministic rule router + template synthesizer (no API key required).",
    )
    parser.add_argument(
        "--lexical-only",
        action="store_true",
        help="Auto-build in-memory lexical index if index_dir does not exist and select lexical retrieval.",
    )
    parser.add_argument(
        "--retrieval-backend",
        choices=["lexical", "hybrid"],
        default=None,
        help="Explicit retrieval backend for an existing index (default: config backend).",
    )
    args = parser.parse_args(argv)

    pipeline = LegalRAGPipeline(
        config_path=args.config,
        project_root=args.project_root,
        index_dir=args.index_dir,
        use_llm=False if args.no_llm else None,
        auto_build_lexical=args.lexical_only,
        retrieval_backend=args.retrieval_backend or ("lexical" if args.lexical_only else None),
    )

    if args.jsonl:
        cases = []
        with Path(args.jsonl).open(encoding="utf-8") as stream:
            for line in stream:
                if line.strip():
                    cases.append(json.loads(line))
        results = pipeline.run_batch(cases, top_k=args.top_k)
        if args.output:
            out_path = Path(args.output)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            with out_path.open("w", encoding="utf-8") as out:
                for row in results:
                    out.write(json.dumps(row, ensure_ascii=False) + "\n")
        else:
            print(json.dumps(results, ensure_ascii=False, indent=2))
        return 0

    if not args.question:
        parser.error("Provide either --question or --jsonl.")

    result = pipeline.run(
        args.situation,
        args.question,
        case_id=args.case_id,
        top_k=args.top_k,
    )
    rendered = json.dumps(result, ensure_ascii=False, indent=2)
    if args.output:
        out_path = Path(args.output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(rendered, encoding="utf-8")
    else:
        print(rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
