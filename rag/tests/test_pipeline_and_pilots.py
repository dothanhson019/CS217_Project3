"""Unit and integration tests for T01–T06 on SIM-CHUYEN-TIEP-01 and all 12 pilot cases."""

from __future__ import annotations

import json
import unittest
from typing import Any, Dict

from rag.answer import NO_EVIDENCE_CONCLUSION, verify_citations
from rag.corpus import PROJECT_ROOT
from rag.index import build_index
from rag.llm import BaseLLMClient, LLMServiceError
from rag.pipeline import LegalRAGPipeline
from rag.retriever import ClauseRetriever


class _MockLLMClient(BaseLLMClient):
    def __init__(self, *, text_reply: str = "", json_reply: Dict[str, Any] | None = None, fail: bool = False):
        self.model = "mock-gemini"
        self._text_reply = text_reply
        self._json_reply = json_reply or {}
        self._fail = fail

    def generate_text(self, *, system_instruction: str, user_prompt: str, temperature: float = 0.0) -> str:
        if self._fail:
            raise LLMServiceError("Simulated API outage")
        return self._text_reply

    def generate_json(
        self, *, system_instruction: str, user_prompt: str, schema: Dict[str, Any], temperature: float = 0.0
    ) -> Dict[str, Any]:
        if self._fail:
            raise LLMServiceError("Simulated API outage")
        return self._json_reply


def _load_pilots():
    path = PROJECT_ROOT / "data/cases/batches/son/pilot12.jsonl"
    with path.open(encoding="utf-8") as stream:
        return [json.loads(line) for line in stream if line.strip()]


class PipelineAndPilotTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.index = build_index(project_root=PROJECT_ROOT, backend="lexical", save=False)
        cls.retriever = ClauseRetriever(index=cls.index, project_root=PROJECT_ROOT)
        cls.pipeline = LegalRAGPipeline(
            project_root=PROJECT_ROOT,
            retriever=cls.retriever,
            use_llm=False,
        )
        cls.pilots = _load_pilots()

    def test_sim_transition_variants_a_b_c(self) -> None:
        sample = json.loads(
            (PROJECT_ROOT / "contracts/examples/SIM-CHUYEN-TIEP-01.json").read_text(encoding="utf-8")
        )
        for variant in sample["variants"]:
            exp = variant["expected"]
            out = self.pipeline.run_structured(variant["input"])
            self.assertEqual(out["state"], exp["state"], variant["variant_id"])
            self.assertEqual(out["applicable_versions"], exp["applicable_versions"], variant["variant_id"])
            self.assertEqual(out["evidence_ids"], exp["evidence_ids"], variant["variant_id"])
            self.assertEqual(out["missing_facts"], exp["missing_facts"], variant["variant_id"])
            self.assertEqual(out["clarifying_question"], exp["clarifying_question"], variant["variant_id"])
            self.assertEqual(len(out["citations"]), len(exp["evidence_ids"]))
            self.assertTrue(out["rag_trace"]["synthesis"]["citation_check"]["all_valid"])

    def test_all_12_pilots_end_to_end_from_raw_text(self) -> None:
        """End-to-end check using ONLY case_id, situation, and question (per README.md)."""
        for case in self.pilots:
            cid = case["case_id"]
            exp = case["expected"]
            out = self.pipeline.run(
                situation=case["situation"],
                question=case["question"],
                case_id=cid,
            )

            # PILOT-11's raw text omits sanction_decision_on (2026-04-17 is in situation_source metadata, not text),
            # so end-to-end without hidden metadata legitimately asks for sanction_decision_on.
            if cid == "PILOT-11":
                self.assertEqual(out["state"], "need_clarification", cid)
                self.assertIn("sanction_decision_on", out["missing_facts"])
                continue

            self.assertEqual(out["state"], exp["state"], f"{cid}: {out}")
            self.assertEqual(out["applicable_versions"], exp["applicable_versions"], cid)
            self.assertEqual(set(out["evidence_ids"]), set(exp["evidence_ids"]), cid)
            self.assertEqual(out["missing_facts"], exp["missing_facts"], cid)

            if exp["state"] == "no_evidence":
                self.assertEqual(out["conclusion"], NO_EVIDENCE_CONCLUSION, cid)
                self.assertEqual(out["citations"], [], cid)
            else:
                self.assertEqual(len(out["citations"]), len(exp["evidence_ids"]), cid)
                for cit in out["citations"]:
                    self.assertTrue(cit["verbatim_text"], cid)
                    self.assertTrue(cit["openable_url"], cid)

    def test_pilot_11_with_decision_date_stated_in_situation(self) -> None:
        case = next(c for c in self.pilots if c["case_id"] == "PILOT-11")
        situation_with_date = (
            case["situation"] + " Ngày 17/04/2026, cơ quan ban hành quyết định xử phạt."
        )
        out = self.pipeline.run(
            situation=situation_with_date,
            question=case["question"],
            case_id="PILOT-11",
        )
        self.assertEqual(out["state"], "answer")
        self.assertEqual(set(out["evidence_ids"]), set(case["expected"]["evidence_ids"]))

    def test_t06_retrieval_recall_on_pilots(self) -> None:
        """Verify T03 retriever surfaces expected clauses in top-5 for pilots with evidence."""
        for case in self.pilots:
            exp_ids = case["expected"]["evidence_ids"]
            if not exp_ids:
                continue
            query = f"{case['situation']} {case['question']}"
            hits = self.retriever.retrieve(query, top_k=5, min_score=0.0)
            hit_ids = {h["clause_id"] for h in hits}
            # At least one primary expected clause must appear in top-5 unfiltered retrieval
            self.assertTrue(
                bool(hit_ids.intersection(exp_ids)),
                f"{case['case_id']}: expected any of {exp_ids}, got {hit_ids}",
            )

    def test_hallucinated_citation_rejected_and_falls_back(self) -> None:
        bad_llm = _MockLLMClient(
            text_reply="Theo [L24-D999-K9], bạn được miễn toàn bộ nghĩa vụ.",
        )
        pipe = LegalRAGPipeline(
            project_root=PROJECT_ROOT,
            retriever=self.retriever,
            llm_client=bad_llm,
            use_llm=True,
        )
        # Only use LLM for synthesizer here (bypass router with run_structured)
        sample = json.loads(
            (PROJECT_ROOT / "contracts/examples/SIM-CHUYEN-TIEP-01.json").read_text(encoding="utf-8")
        )
        out = pipe.run_structured(sample["variants"][0]["input"])
        self.assertEqual(out["rag_trace"]["synthesis"]["source"], "template_fallback_invalid_citation")
        self.assertFalse(out["rag_trace"]["synthesis"]["citation_check"]["all_valid"])
        self.assertIn("L24-D999-K9", out["rag_trace"]["synthesis"]["citation_check"]["invalid_cited_ids"])

    def test_llm_service_error_separation_when_fallback_disabled(self) -> None:
        failing_llm = _MockLLMClient(fail=True)
        pipe = LegalRAGPipeline(
            project_root=PROJECT_ROOT,
            retriever=self.retriever,
            llm_client=failing_llm,
            use_llm=True,
        )
        pipe.fallback_to_rule_router = False
        out = pipe.run("Tình huống thử nghiệm.", "Câu hỏi thử nghiệm?", case_id="ERR-01")
        self.assertEqual(out["state"], "error")
        self.assertEqual(out["error_type"], "service_call")
        self.assertIsNone(out["conclusion"])

    def test_verify_citations_helper(self) -> None:
        res = verify_citations("Căn cứ [L24-D133-K1-a] và [FAKE-99].", ["L24-D133-K1-a"])
        self.assertEqual(res["valid_cited_ids"], ["L24-D133-K1-a"])
        self.assertEqual(res["invalid_cited_ids"], ["FAKE-99"])
        self.assertFalse(res["all_valid"])


if __name__ == "__main__":
    unittest.main()
