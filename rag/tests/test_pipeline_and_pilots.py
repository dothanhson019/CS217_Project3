"""Unit and integration tests for T01–T06 on SIM-CHUYEN-TIEP-01 and all 12 pilot cases."""

from __future__ import annotations

import json
import unittest
from typing import Any, Dict

from rag.answer import NO_EVIDENCE_CONCLUSION, synthesize_answer, verify_citations
from rag.corpus import PROJECT_ROOT, load_corpus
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

    def test_pilot_11_uses_observation_classification(self) -> None:
        case = next(c for c in self.pilots if c["case_id"] == "PILOT-11")
        out = self.pipeline.run(
            situation=case["situation"],
            question=case["question"],
            case_id="RENAMED-CASE",
        )
        self.assertEqual(out["state"], "answer")
        self.assertEqual(out["missing_facts"], [])
        self.assertEqual(
            set(out["evidence_ids"]),
            {"L24-D133-K1-a", "L24-D133-K3", "ND123_2024-D16-K2", "ND123_2024-D34-K1"},
        )
        step_ids = [step["step_id"] for step in out["trace"]]
        self.assertIn("select_sanction_at_observation", step_ids)
        self.assertNotIn("select_sanction_at_decision", step_ids)

    def test_pilot_11_with_decision_question_uses_enforcement_date(self) -> None:
        case = next(c for c in self.pilots if c["case_id"] == "PILOT-11")
        situation_with_date = (
            case["situation"] + " Ngày 17/04/2026, cơ quan ban hành quyết định xử phạt."
        )
        question = "Quyết định xử phạt đã ban hành áp dụng điều khoản nào?"
        out = self.pipeline.run(
            situation=situation_with_date,
            question=question,
            case_id="PILOT-11-DECISION",
        )
        self.assertEqual(out["state"], "answer")
        self.assertEqual(
            set(out["evidence_ids"]),
            {"L24-D133-K1-a", "L24-D133-K3", "ND123_2024-D16-K2", "ND123_2024-D34-K1"},
        )
        step_ids = [step["step_id"] for step in out["trace"]]
        self.assertIn("select_sanction_at_decision", step_ids)

    def test_transition_unknown_issued_at_transition_asks_instead_of_false(self) -> None:
        out = self.pipeline.run(
            situation="Cơ quan có thẩm quyền đã tiếp nhận hồ sơ ngày 05/06/2024.",
            question="Theo quy định chuyển tiếp, thẩm quyền cấp Giấy chứng nhận thuộc luật nào?",
            case_id="TECH-UNKNOWN-ISSUED",
        )
        self.assertEqual(out["state"], "need_clarification")
        self.assertEqual(out["missing_facts"], ["issued_at_transition"])
        self.assertIsNone(out["rag_trace"]["router"]["payload"]["facts"]["issued_at_transition"])

    def test_transition_known_issued_at_transition_reaches_s04(self) -> None:
        for phrase, expected in (
            ("đến 01/08/2024 vẫn chưa được cấp giấy", False),
            ("đã được cấp Giấy chứng nhận ngày 01/07/2024", True),
        ):
            out = self.pipeline.run(
                situation=f"Cơ quan có thẩm quyền đã tiếp nhận hồ sơ ngày 05/06/2024; {phrase}.",
                question="Theo quy định chuyển tiếp, thẩm quyền cấp Giấy chứng nhận thuộc luật nào?",
                case_id="TECH-KNOWN-ISSUED",
            )
            self.assertEqual(
                out["rag_trace"]["router"]["payload"]["facts"]["issued_at_transition"], expected
            )
            self.assertNotEqual(out["state"], "error")

    def test_new_dated_intents_routed_and_ask_missing_facts(self) -> None:
        cases = [
            (
                "Muốn tách đất trồng cây lâu năm để cho con. Ngày 15/10/2026, phần còn lại có đạt diện tích tối thiểu không?",
                "parcel_split_area",
            ),
            (
                "Dự kiến xây nhà trên đất có quy hoạch. Kế hoạch sử dụng đất hằng năm có hạn chế xây dựng nhà mới không?",
                "annual_land_use_plan",
            ),
        ]
        for question, expected_intent in cases:
            out = self.pipeline.run(situation="", question=question, case_id="TECH-DATED")
            self.assertEqual(out["rag_trace"]["router"]["intent"], expected_intent)
            self.assertEqual(out["state"], "need_clarification", out)
            self.assertTrue(out["missing_facts"], out)

    def test_router_keeps_unknown_issued_at_transition(self) -> None:
        from rag.router import _normalize_routed_payload, rule_based_route

        q = "Theo quy định chuyển tiếp, thẩm quyền cấp Giấy chứng nhận thuộc luật nào?"
        missing = rule_based_route("Cơ quan có thẩm quyền đã tiếp nhận hồ sơ ngày 05/06/2024.", q)
        self.assertIsNone(missing["facts"]["issued_at_transition"])
        false_case = rule_based_route(
            "Hồ sơ được tiếp nhận ngày 05/06/2024, đến 01/08/2024 vẫn chưa được cấp giấy.", q
        )
        self.assertIs(false_case["facts"]["issued_at_transition"], False)
        true_case = rule_based_route(
            "Hồ sơ được tiếp nhận ngày 05/06/2024, đã được cấp Giấy chứng nhận ngày 01/07/2024.", q
        )
        self.assertIs(true_case["facts"]["issued_at_transition"], True)
        normalized = _normalize_routed_payload(
            {"intent": "transition", "facts": {}}, case_id="X", question=q
        )
        self.assertIsNone(normalized["facts"]["issued_at_transition"])

    def test_router_prompt_does_not_include_case_id(self) -> None:
        prompts: list[str] = []

        class _CaptureLLM(BaseLLMClient):
            model = "mock-gemini"

            def generate_text(self, **kwargs) -> str:
                return ""

            def generate_json(self, *, user_prompt: str, **kwargs) -> Dict[str, Any]:
                prompts.append(user_prompt)
                return {"intent": "out_of_scope", "facts": {}}

        llm = _CaptureLLM()
        from rag.router import classify_and_extract

        for cid in ("PILOT-01", "PILOT-12"):
            classify_and_extract(
                "Cùng một tình huống.",
                "Cùng một câu hỏi?",
                case_id=cid,
                llm_client=llm,
                use_llm=True,
            )
        self.assertEqual(prompts[0], prompts[1])
        self.assertNotIn("PILOT-01", prompts[0])
        self.assertNotIn("PILOT-12", prompts[1])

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

    def test_verify_citations_splits_groups_and_flags_missing(self) -> None:
        mixed = verify_citations(
            "Theo [L24-D176-K1-a, BAD-ID].", ["L24-D176-K1-a"]
        )
        self.assertEqual(mixed["valid_cited_ids"], ["L24-D176-K1-a"])
        self.assertEqual(mixed["invalid_cited_ids"], ["BAD-ID"])
        self.assertFalse(mixed["all_valid"])

        both_valid = verify_citations("[L24-D176-K1-a, L24-D176-K1-b]", ["L24-D176-K1-a", "L24-D176-K1-b"])
        self.assertEqual(both_valid["invalid_cited_ids"], [])
        self.assertTrue(both_valid["all_valid"])

        missing = verify_citations("Câu trả lời không có trích dẫn.", ["L24-D176-K1-a"])
        self.assertTrue(missing["missing_citations"])
        self.assertTrue(missing["all_valid"])

    def test_llm_answer_without_citations_falls_back_to_template(self) -> None:
        no_cite_llm = _MockLLMClient(text_reply="Bạn được miễn toàn bộ nghĩa vụ.")
        pipe = LegalRAGPipeline(
            project_root=PROJECT_ROOT,
            retriever=self.retriever,
            llm_client=no_cite_llm,
            use_llm=True,
        )
        sample = json.loads(
            (PROJECT_ROOT / "contracts/examples/SIM-CHUYEN-TIEP-01.json").read_text(encoding="utf-8")
        )
        out = pipe.run_structured(sample["variants"][0]["input"])
        self.assertEqual(out["rag_trace"]["synthesis"]["source"], "template_fallback_invalid_citation")
        self.assertTrue(out["rag_trace"]["synthesis"]["citation_check"]["missing_citations"])

    def test_llm_citation_must_be_in_prompt_allowlist(self) -> None:
        a, b = "L24-D176-K1-a", "L24-D176-K1-b"

        class _CaptureCitedLLM(_MockLLMClient):
            def __init__(self, reply: str) -> None:
                super().__init__(text_reply=reply)
                self.prompts: list[str] = []

            def generate_text(self, *, system_instruction: str, user_prompt: str, temperature: float = 0.0) -> str:
                self.prompts.append(user_prompt)
                return super().generate_text(
                    system_instruction=system_instruction,
                    user_prompt=user_prompt,
                    temperature=temperature,
                )

        corpus = load_corpus(project_root=PROJECT_ROOT)
        legal = {
            "state": "answer",
            "conclusion": "Ca thử",
            "evidence_ids": [a],
        }
        llm = _CaptureCitedLLM(f"Kết luận [{b}].")
        kwargs = dict(
            situation="Hỏi về hạn mức.",
            question="Căn cứ nào áp dụng?",
            legal_result=legal,
            retrieved_hits=[{"clause_id": b}],
            corpus=corpus,
            llm_client=llm,
            use_llm=True,
        )

        out_fallback = synthesize_answer(**kwargs, fallback_to_template=True)
        self.assertEqual(out_fallback["synthesis_source"], "template_fallback_invalid_citation")
        self.assertFalse(out_fallback["citation_check"]["all_valid"])
        self.assertEqual(out_fallback["citation_check"]["invalid_cited_ids"], [b])
        self.assertEqual([c["clause_id"] for c in out_fallback["citations"]], [a])

        out_no_fallback = synthesize_answer(**kwargs, fallback_to_template=False)
        self.assertEqual(out_no_fallback["synthesis_source"], "llm")
        self.assertFalse(out_no_fallback["citation_check"]["all_valid"])
        self.assertEqual(out_no_fallback["citation_check"]["invalid_cited_ids"], [b])

        for prompt in llm.prompts:
            allowed_line = next(s for s in prompt.splitlines() if "ALLOWED_EVIDENCE_IDS" in s)
            self.assertIn(a, allowed_line)
            self.assertNotIn(b, allowed_line)
            self.assertNotIn(b, prompt)

        valid_llm = _MockLLMClient(text_reply=f"Kết luận [{a}].")
        out_valid = synthesize_answer(**{**kwargs, "llm_client": valid_llm})
        self.assertEqual(out_valid["synthesis_source"], "llm")
        self.assertTrue(out_valid["citation_check"]["all_valid"])
        self.assertEqual(out_valid["citation_check"]["valid_cited_ids"], [a])
        self.assertEqual([c["clause_id"] for c in out_valid["citations"]], [a])

        retrieved_only = synthesize_answer(
            **{
                **kwargs,
                "legal_result": {**legal, "evidence_ids": []},
                "retrieved_hits": [{"clause_id": a}],
                "llm_client": valid_llm,
            }
        )
        self.assertEqual(retrieved_only["synthesis_source"], "llm")
        self.assertEqual([c["clause_id"] for c in retrieved_only["citations"]], [a])
        self.assertTrue(retrieved_only["citation_check"]["all_valid"])

    def test_pilot_11_decision_sentence_does_not_change_observation_scope(self) -> None:
        case = next(c for c in self.pilots if c["case_id"] == "PILOT-11")
        question = "Chỉ xét tại ngày 10/04/2026, việc chưa đăng ký biến động thuộc điều khoản xử phạt nào?"
        extra = " Ngày 17/04/2026, cơ quan ban hành quyết định xử phạt."
        for suffix in ("", extra):
            with self.subTest(with_decision_sentence=bool(suffix)):
                out = self.pipeline.run(
                    situation=case["situation"] + suffix,
                    question=question,
                    case_id="TECH-T2-OBSERVATION",
                )
                facts = out["rag_trace"]["router"]["payload"]["facts"]
                self.assertEqual(facts.get("sanction_scope"), "classification")
                self.assertEqual(out["state"], "answer")
                self.assertEqual(out["missing_facts"], [])
                self.assertEqual(
                    set(out["evidence_ids"]),
                    {"L24-D133-K1-a", "L24-D133-K3", "ND123_2024-D16-K2", "ND123_2024-D34-K1"},
                )
                step_ids = [step["step_id"] for step in out["trace"]]
                self.assertIn("select_sanction_at_observation", step_ids)
                self.assertNotIn("select_sanction_at_decision", step_ids)
                self.assertIn("2026-04-10", out["trace"][-1]["result"])

    def test_sanction_scope_resolution_and_clarifications(self) -> None:
        case = next(c for c in self.pilots if c["case_id"] == "PILOT-11")
        decision_q = "Quyết định xử phạt đã ban hành áp dụng điều khoản nào?"
        situation_with_decision = (
            case["situation"] + " Ngày 17/04/2026, cơ quan ban hành quyết định xử phạt."
        )

        historical = self.pipeline.run(
            situation=situation_with_decision, question=decision_q, case_id="TECH-T2-DECISION"
        )
        self.assertEqual(
            historical["rag_trace"]["router"]["payload"]["facts"].get("sanction_scope"),
            "historical_enforcement",
        )
        self.assertEqual(historical["state"], "answer")
        self.assertIn("select_sanction_at_decision", [s["step_id"] for s in historical["trace"]])
        self.assertIn("2026-04-17", historical["trace"][-1]["result"])

        missing_date = self.pipeline.run(
            situation=case["situation"], question=decision_q, case_id="TECH-T2-NO-DATE"
        )
        self.assertEqual(missing_date["state"], "need_clarification")
        self.assertEqual(missing_date["missing_facts"], ["sanction_decision_on"])

        ambiguous_q = "Việc chưa đăng ký biến động sau khi nhận tặng cho thuộc điều khoản xử phạt nào?"
        ambiguous = self.pipeline.run(
            situation=case["situation"], question=ambiguous_q, case_id="TECH-T2-AMBIGUOUS"
        )
        self.assertIsNone(
            ambiguous["rag_trace"]["router"]["payload"]["facts"].get("sanction_scope")
        )
        self.assertEqual(ambiguous["state"], "need_clarification")
        self.assertEqual(ambiguous["missing_facts"], ["sanction_scope"])

        other_observation = self.pipeline.run(
            situation=case["situation"],
            question="Chỉ xét tại ngày 20/04/2026, việc chưa đăng ký biến động thuộc điều khoản xử phạt nào?",
            case_id="TECH-T2-OTHER-DATE",
        )
        self.assertEqual(other_observation["rag_trace"]["router"]["payload"].get("legal_as_of"), "2026-04-20")
        self.assertEqual(other_observation["state"], "need_clarification")
        self.assertEqual(other_observation["missing_facts"], ["unregistered_through_on"])

        from rag.router import _normalize_routed_payload

        normalized = _normalize_routed_payload(
            {"intent": "sanction", "facts": {"sanction_scope": None}},
            case_id="TECH-T2-NORMALIZE",
            question=ambiguous_q,
        )
        self.assertNotIn("sanction_scope", normalized["facts"])

    def _run_with_llm(
        self,
        situation: str,
        question: str,
        *,
        json_reply: Dict[str, Any],
        text_reply: str,
        case_id: str = "TECH-LLM",
    ) -> Dict[str, Any]:
        mock = _MockLLMClient(text_reply=text_reply, json_reply=json_reply)
        pipe = LegalRAGPipeline(
            project_root=PROJECT_ROOT,
            retriever=self.retriever,
            llm_client=mock,
            use_llm=True,
        )
        return pipe.run(situation=situation, question=question, case_id=case_id)

    def test_t2_observation_date_and_decision_leadin_variants_rule_and_llm(self) -> None:
        case = next(c for c in self.pilots if c["case_id"] == "PILOT-11")
        situation = case["situation"] + " Ngày 17/04/2026, cơ quan ban hành quyết định xử phạt."
        expected_ids = {
            "L24-D133-K1-a",
            "L24-D133-K3",
            "ND123_2024-D16-K2",
            "ND123_2024-D34-K1",
        }
        valid_citation_text = (
            "Kết luận [L24-D133-K1-a] [L24-D133-K3] "
            "[ND123_2024-D16-K2] [ND123_2024-D34-K1]."
        )
        base_facts = {
            "transaction": "gift",
            "has_certificate": True,
            "gift_on": "2025-09-16",
            "unregistered_through_on": "2026-04-10",
            "sanction_decision_on": "2026-04-17",
        }
        variants = [
            (
                "Tại ngày 10/04/2026, việc chưa đăng ký biến động thuộc điều khoản xử phạt nào?",
                "classification",
                "select_sanction_at_observation",
                "2026-04-10",
                {
                    "intent": "sanction",
                    "facts": {**base_facts, "sanction_scope": "historical_enforcement"},
                },
            ),
            (
                "Với các mốc trên, quyết định xử phạt đã ban hành áp dụng điều khoản nào?",
                "historical_enforcement",
                "select_sanction_at_decision",
                "2026-04-17",
                {
                    "intent": "sanction",
                    "facts": {**base_facts, "sanction_scope": "classification"},
                },
            ),
        ]
        for question, scope, final_step, expected_date, llm_reply in variants:
            with self.subTest(question=question, path="rule"):
                out = self.pipeline.run(situation=situation, question=question, case_id="TECH-T2")
                router_meta = out["rag_trace"]["router"]
                self.assertEqual(router_meta["payload"]["facts"].get("sanction_scope"), scope)
                self.assertEqual(out["state"], "answer")
                self.assertEqual(out["missing_facts"], [])
                self.assertEqual(set(out["evidence_ids"]), expected_ids)
                self.assertEqual(out["trace"][-1]["step_id"], final_step)
                self.assertIn(expected_date, out["trace"][-1]["result"])
            with self.subTest(question=question, path="llm"):
                out = self._run_with_llm(
                    situation,
                    question,
                    json_reply=llm_reply,
                    text_reply=valid_citation_text,
                    case_id="TECH-T2-LLM",
                )
                router_meta = out["rag_trace"]["router"]
                self.assertEqual(router_meta["intent_original"], "sanction")
                self.assertEqual(router_meta["intent_final"], "sanction")
                self.assertEqual(router_meta["payload"]["facts"].get("sanction_scope"), scope)
                self.assertEqual(out["state"], "answer")
                self.assertEqual(out["missing_facts"], [])
                self.assertEqual(set(out["evidence_ids"]), expected_ids)
                self.assertEqual(out["trace"][-1]["step_id"], final_step)
                self.assertIn(expected_date, out["trace"][-1]["result"])

    def test_t2_as_of_ignores_other_dates_and_legacy_payload_stays_compatible(self) -> None:
        case = next(c for c in self.pilots if c["case_id"] == "PILOT-11")
        situation = case["situation"] + " Ngày 17/04/2026, cơ quan ban hành quyết định xử phạt."
        question = (
            "Hợp đồng ký ngày 16/09/2025. Tại ngày 10/04/2026, "
            "việc chưa đăng ký biến động thuộc điều khoản xử phạt nào?"
        )
        out = self.pipeline.run(situation=situation, question=question, case_id="TECH-T2-DATES")
        self.assertEqual(out["rag_trace"]["router"]["payload"].get("legal_as_of"), "2026-04-10")
        self.assertEqual(out["trace"][-1]["step_id"], "select_sanction_at_observation")
        self.assertIn("2026-04-10", out["trace"][-1]["result"])

        excluded_decision_q = (
            "Chỉ xét tại ngày 10/04/2026, không xét quyết định xử phạt đã ban hành, "
            "việc chưa đăng ký biến động thuộc điều khoản xử phạt nào?"
        )
        excluded_out = self.pipeline.run(
            situation=situation, question=excluded_decision_q, case_id="TECH-T2-EXCLUDE"
        )
        self.assertEqual(excluded_out["state"], "answer")
        self.assertEqual(excluded_out["trace"][-1]["step_id"], "select_sanction_at_observation")
        self.assertIn("2026-04-10", excluded_out["trace"][-1]["result"])

        legacy = {
            "case_id": "TECH-T2-LEGACY",
            "intent": "sanction",
            "question": "Quyết định xử phạt đã ban hành áp dụng điều khoản nào?",
            "facts": {
                "transaction": "gift",
                "has_certificate": True,
                "gift_on": "2025-09-16",
                "unregistered_through_on": "2026-04-10",
                "sanction_decision_on": "2026-04-17",
            },
        }
        legacy_out = self.pipeline.run_structured(legacy, situation=case["situation"])
        self.assertEqual(legacy_out["state"], "answer")
        self.assertEqual(legacy_out["missing_facts"], [])
        self.assertEqual(legacy_out["trace"][-1]["step_id"], "select_sanction_at_decision")
        self.assertIn("2026-04-17", legacy_out["trace"][-1]["result"])

    def test_compare_recovery_from_wrong_llm_payload(self) -> None:
        from rag.router import _normalize_routed_payload

        pilot05 = next(c for c in self.pilots if c["case_id"] == "PILOT-05")
        text05 = (
            "Theo Luật Đất đai 2013: Đăng ký biến động [L13-D95-K4-a]. "
            "Theo Luật Đất đai 2024: Đăng ký biến động [L24-D133-K1-a]."
        )
        wrong_reply = {
            "intent": "registration",
            "legal_version_id": "V-L24-2024-08-01",
            "facts": {"transaction": "gift", "has_certificate": True, "land_in_use": True},
        }
        out = self._run_with_llm(
            pilot05["situation"],
            pilot05["question"],
            json_reply=wrong_reply,
            text_reply=text05,
            case_id="TECH-CMP-05",
        )
        router_meta = out["rag_trace"]["router"]
        self.assertEqual(router_meta["intent"], "compare")
        self.assertEqual(router_meta["intent_original"], "registration")
        self.assertEqual(router_meta["intent_final"], "compare")
        self.assertTrue(router_meta["intent_normalization_reason"])
        self.assertNotIn("legal_version_id", router_meta["payload"])
        self.assertEqual(out["state"], "answer")
        self.assertEqual(out["missing_facts"], [])
        self.assertEqual(set(out["evidence_ids"]), {"L13-D95-K4-a", "L24-D133-K1-a"})
        self.assertEqual(
            [side["version_id"] for side in out["comparison_by_version"]],
            ["V-L13-2014-07-01", "V-L24-2024-08-01"],
        )
        self.assertEqual(
            [side["evidence_ids"] for side in out["comparison_by_version"]],
            [["L13-D95-K4-a"], ["L24-D133-K1-a"]],
        )
        self.assertEqual(
            [c["clause_id"] for c in out["citations"]],
            ["L13-D95-K4-a", "L24-D133-K1-a"],
        )
        self.assertIn("Luật Đất đai 2013", out["answer_text"])
        self.assertIn("Luật Đất đai 2024", out["answer_text"])

        direct = _normalize_routed_payload(
            {"intent": "registration", "facts": {"transaction": "gift", "has_certificate": True}},
            case_id="TECH-CMP-DIRECT",
            question=pilot05["question"],
        )
        self.assertEqual(direct["intent"], "compare")

        pilot06 = next(c for c in self.pilots if c["case_id"] == "PILOT-06")
        text06 = (
            "Theo Luật Đất đai 2013: [L13-D95-K6]. "
            "Theo Luật Đất đai 2024: [L24-D133-K3]."
        )
        out06 = self._run_with_llm(
            pilot06["situation"],
            pilot06["question"],
            json_reply={"intent": "registration", "facts": {"transaction": "inheritance"}},
            text_reply=text06,
            case_id="TECH-CMP-06",
        )
        self.assertEqual(out06["rag_trace"]["router"]["intent"], "compare")
        self.assertEqual(out06["state"], "answer")
        self.assertEqual(set(out06["evidence_ids"]), {"L13-D95-K6", "L24-D133-K3"})
        self.assertEqual(
            [side["evidence_ids"] for side in out06["comparison_by_version"]],
            [["L13-D95-K6"], ["L24-D133-K3"]],
        )

        rephrased = (
            "So sánh quy định của Luật Đất đai 2013 và Luật Đất đai 2024 về việc tặng cho "
            "quyền sử dụng đất đã có Giấy chứng nhận."
        )
        out_rephrased = self._run_with_llm(
            pilot05["situation"],
            rephrased,
            json_reply=wrong_reply,
            text_reply=text05,
            case_id="TECH-CMP-REPHRASE",
        )
        self.assertEqual(out_rephrased["rag_trace"]["router"]["intent"], "compare")
        self.assertEqual(out_rephrased["state"], "answer")
        self.assertEqual(
            set(out_rephrased["evidence_ids"]), {"L13-D95-K4-a", "L24-D133-K1-a"}
        )

    def test_compare_normalization_does_not_override_single_law_or_transition(self) -> None:
        pilot05 = next(c for c in self.pilots if c["case_id"] == "PILOT-05")
        compare_reply = {
            "intent": "compare",
            "facts": {"transaction": "gift", "has_certificate": True},
        }
        single_law_q = "Theo Luật Đất đai 2024, việc tặng cho này thuộc loại đăng ký đất đai nào?"
        for question in (
            single_law_q,
            "Theo Luật Đất đai 2024, thay thế Luật Đất đai 2013, "
            "việc tặng cho này thuộc loại đăng ký đất đai nào?",
        ):
            with self.subTest(single_law=question):
                out = self._run_with_llm(
                    pilot05["situation"],
                    question,
                    json_reply=compare_reply,
                    text_reply="Đăng ký biến động [L24-D133-K1-a].",
                    case_id="TECH-CMP-SINGLE",
                )
                router_meta = out["rag_trace"]["router"]
                self.assertEqual(router_meta["intent"], "registration")
                self.assertEqual(router_meta["intent_original"], "compare")
                self.assertEqual(router_meta["intent_final"], "registration")
                self.assertTrue(router_meta["intent_normalization_reason"])
                self.assertEqual(out["state"], "answer")
                self.assertEqual(out["evidence_ids"], ["L24-D133-K1-a"])

        pilot07 = next(c for c in self.pilots if c["case_id"] == "PILOT-07")
        transition_q = (
            "Theo quy định chuyển tiếp, hồ sơ đã tiếp nhận trước 01/08/2024 thì thẩm quyền "
            "cấp Giấy chứng nhận theo Luật Đất đai 2013 hay Luật Đất đai 2024?"
        )
        out_transition = self._run_with_llm(
            pilot07["situation"],
            transition_q,
            json_reply=compare_reply,
            text_reply="Căn cứ [L43_2024-D1-K2] [L24-D256-K2].",
            case_id="TECH-CMP-TRANSITION",
        )
        router_meta = out_transition["rag_trace"]["router"]
        self.assertEqual(router_meta["intent"], "transition")
        self.assertEqual(router_meta["intent_original"], "compare")
        self.assertEqual(router_meta["intent_final"], "transition")
        self.assertTrue(router_meta["intent_normalization_reason"])
        self.assertEqual(out_transition["state"], "answer")
        self.assertEqual(set(out_transition["evidence_ids"]), {"L43_2024-D1-K2", "L24-D256-K2"})

    def test_correct_llm_compare_payload_is_preserved(self) -> None:
        pilot05 = next(c for c in self.pilots if c["case_id"] == "PILOT-05")
        out = self._run_with_llm(
            pilot05["situation"],
            pilot05["question"],
            json_reply={
                "intent": "compare",
                "facts": {"transaction": "gift", "has_certificate": True},
            },
            text_reply="Theo cả hai luật [L13-D95-K4-a] [L24-D133-K1-a].",
            case_id="TECH-CMP-CORRECT",
        )
        router_meta = out["rag_trace"]["router"]
        self.assertEqual(router_meta["intent"], "compare")
        self.assertEqual(router_meta["intent_original"], "compare")
        self.assertEqual(router_meta["intent_final"], "compare")
        self.assertIsNone(router_meta["intent_normalization_reason"])
        self.assertEqual(out["state"], "answer")
        self.assertEqual(set(out["evidence_ids"]), {"L13-D95-K4-a", "L24-D133-K1-a"})


if __name__ == "__main__":
    unittest.main()
