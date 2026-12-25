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

    def test_judge_cannot_assume_the_file_was_taken_in(self) -> None:
        out = self._run_with_llm(
            "Tôi đã nộp đơn xin cấp Giấy chứng nhận hồi tháng 6/2024. Ngày 01/08/2024 vẫn chưa được cấp.",
            "Hồ sơ của tôi có được làm theo thủ tục cũ không?",
            json_reply={
                "intent": "transition",
                "facts": {"accepted_before_transition": True, "issued_at_transition": False,
                          "application_type": "certificate_issuance", "transition_date": "2024-08-01"},
                "state": "answer",
                "analysis": "",
                "answer_text": "Hồ sơ tiếp tục giải quyết theo Luật Đất đai 2013 [L24-D256-K2].",
            },
            text_reply="Cần biết hồ sơ đã được tiếp nhận chưa [L43_2024-D1-K2] [L24-D256-K2].",
        )
        self.assertEqual(out["state"], "need_clarification")
        self.assertEqual(out["missing_facts"], ["accepted_before_transition"])

    def test_judge_cannot_assume_the_applicant_did_not_ask_for_law_2024(self) -> None:
        case = next(c for c in self.pilots if c["case_id"] == "PILOT-08")
        out = self._run_with_llm(
            case["situation"],
            case["question"],
            json_reply={
                "intent": "transition",
                "facts": {"transition_topic": "pending_application", "application_type": "certificate_issuance",
                          "accepted_before_transition": True, "issued_at_transition": False,
                          "promised_result_on": "2024-07-03", "transition_date": "2024-08-01"},
                "state": "answer",
                "analysis": "",
                "answer_text": "Hồ sơ tiếp tục giải quyết theo Luật Đất đai 2013 [L24-D256-K2].",
            },
            text_reply="Cần biết người sử dụng đất có đề nghị theo Luật 2024 không [L43_2024-D1-K2] [L24-D256-K2].",
        )
        self.assertEqual(out["state"], "need_clarification")
        self.assertEqual(out["missing_facts"], ["requests_law_2024"])

    def test_judge_cannot_pick_a_period_from_a_bound_past_1980(self) -> None:
        case = next(c for c in self.pilots if c["case_id"] == "PILOT-04")
        out = self._run_with_llm(
            case["situation"],
            case["question"],
            json_reply={
                "intent": "certificate",
                "legal_version_id": "V-L24-2024-08-01",
                "facts": {"has_land_rights_documents": False, "stable_use_started_before_year": 1982},
                "state": "answer",
                "analysis": "",
                "answer_text": "Thuộc nhóm trước 18/12/1980 [L24-D138-K1].",
            },
            text_reply="Cần biết mốc bắt đầu sử dụng [L24-D138-K1] [L24-D138-K2].",
        )
        self.assertEqual(out["state"], "need_clarification")
        self.assertEqual(out["missing_facts"], ["stable_use_start_on"])

    def test_pilot_04_llm_fact_normalization_replay_modes_and_trace(self) -> None:
        case = next(c for c in self.pilots if c["case_id"] == "PILOT-04")
        base_facts = {
            "has_certificate": False,
            "land_in_use": True,
            "land_registered": False,
            "has_land_rights_documents": False,
            "stable_use_start_on": "1982-01-01",
            "stable_use_started_before_year": 1982,
        }
        for mode in ("both", "date_only", "bound_only"):
            with self.subTest(mode=mode):
                facts = dict(base_facts)
                if mode == "date_only":
                    facts.pop("stable_use_started_before_year")
                elif mode == "bound_only":
                    facts.pop("stable_use_start_on")
                out = self._run_with_llm(
                    case["situation"],
                    case["question"],
                    json_reply={
                        "intent": "certificate",
                        "legal_version_id": "V-L24-2024-08-01",
                        "facts": facts,
                    },
                    text_reply="Căn cứ [L24-D138-K1] và [L24-D138-K2].",
                    case_id="TECH-P04-LLM",
                )
                router_meta = out["rag_trace"]["router"]
                normalized = router_meta["payload"]["facts"]
                self.assertEqual(out["state"], "need_clarification")
                self.assertEqual(out["missing_facts"], ["stable_use_start_on"])
                self.assertEqual(set(out["evidence_ids"]), {"L24-D138-K1", "L24-D138-K2"})
                self.assertIsNone(normalized.get("stable_use_start_on"))
                self.assertEqual(normalized.get("stable_use_started_before_year"), 1982)
                self.assertIn("18/12/1980", out["clarifying_question"])
                self.assertIn("trước năm 1982", out["clarifying_question"])
                notes = router_meta["fact_normalization"]
                if mode in ("both", "date_only"):
                    self.assertTrue(any(
                        n["field"] == "stable_use_start_on"
                        and n["action"] == "removed_unsourced_date"
                        and n["source"] == "situation/question text"
                        for n in notes
                    ))
                if mode == "date_only":
                    self.assertTrue(any(
                        n["field"] == "stable_use_started_before_year"
                        and n["action"] == "restored_from_source"
                        and "trước năm 1982" in n["source_text"]
                        for n in notes
                    ))
                if mode == "bound_only":
                    self.assertEqual(notes, [])

    def test_pilot_04_rule_route_extracts_bounds_and_exact_start_dates(self) -> None:
        case = next(c for c in self.pilots if c["case_id"] == "PILOT-04")
        question = case["question"]
        suffix = (
            " Gia đình không có giấy tờ về quyền sử dụng đất "
            "và muốn xin cấp Giấy chứng nhận lần đầu."
        )
        cases = [
            (
                "original",
                case["situation"],
                "need_clarification",
                ["stable_use_start_on"],
                {"L24-D138-K1", "L24-D138-K2"},
                1982,
                None,
            ),
            (
                "before_1981",
                "Gia đình tôi đã sinh sống và làm nhà trên thửa đất từ trước năm 1981." + suffix,
                "need_clarification",
                ["stable_use_start_on"],
                {"L24-D138-K1", "L24-D138-K2"},
                1981,
                None,
            ),
            (
                "before_1980",
                "Gia đình tôi đã sinh sống và làm nhà trên thửa đất từ trước năm 1980." + suffix,
                "answer",
                [],
                {"L24-D138-K1"},
                1980,
                None,
            ),
            (
                "exact_17",
                "Gia đình tôi bắt đầu sử dụng ổn định thửa đất từ ngày 17/12/1980." + suffix,
                "answer",
                [],
                {"L24-D138-K1"},
                None,
                "1980-12-17",
            ),
            (
                "exact_18",
                "Gia đình tôi bắt đầu sử dụng ổn định thửa đất từ ngày 18/12/1980." + suffix,
                "answer",
                [],
                {"L24-D138-K2"},
                None,
                "1980-12-18",
            ),
        ]
        for label, situation, state, missing, evidence, before_year, start_on in cases:
            with self.subTest(case=label):
                out = self.pipeline.run(
                    situation=situation, question=question, case_id=f"TECH-P04-{label}"
                )
                facts = out["rag_trace"]["router"]["payload"]["facts"]
                self.assertEqual(out["state"], state)
                self.assertEqual(out["missing_facts"], missing)
                self.assertEqual(set(out["evidence_ids"]), evidence)
                self.assertEqual(facts.get("stable_use_started_before_year"), before_year)
                self.assertEqual(facts.get("stable_use_start_on"), start_on)
                if label == "before_1981":
                    self.assertIn("trước năm 1981", out["clarifying_question"])
                if label == "before_1980":
                    self.assertIn("trước ngày 18/12/1980", out["answer_text"])
                if label in ("exact_17", "exact_18"):
                    self.assertTrue(all(c["clause_id"] in evidence for c in out["citations"]))

    def test_pilot_04_keeps_compatible_date_and_rejects_explicit_conflict(self) -> None:
        case = next(c for c in self.pilots if c["case_id"] == "PILOT-04")
        question = case["question"]
        suffix = (
            " Gia đình không có giấy tờ về quyền sử dụng đất "
            "và muốn xin cấp Giấy chứng nhận lần đầu."
        )
        compatible_sit = (
            "Gia đình tôi bắt đầu sử dụng ổn định thửa đất từ ngày 10/05/1979 "
            "và trước năm 1980." + suffix
        )
        rule_out = self.pipeline.run(situation=compatible_sit, question=question, case_id="TECH-P04-COMPAT")
        rule_facts = rule_out["rag_trace"]["router"]["payload"]["facts"]
        self.assertEqual(rule_out["state"], "answer")
        self.assertEqual(rule_facts.get("stable_use_start_on"), "1979-05-10")
        self.assertEqual(rule_facts.get("stable_use_started_before_year"), 1980)
        self.assertEqual(set(rule_out["evidence_ids"]), {"L24-D138-K1"})

        llm_out = self._run_with_llm(
            compatible_sit,
            question,
            json_reply={
                "intent": "certificate",
                "legal_version_id": "V-L24-2024-08-01",
                "facts": {
                    "has_land_rights_documents": False,
                    "stable_use_start_on": "1979-05-10",
                    "stable_use_started_before_year": 1980,
                },
            },
            text_reply="Căn cứ [L24-D138-K1].",
            case_id="TECH-P04-COMPAT-LLM",
        )
        llm_facts = llm_out["rag_trace"]["router"]["payload"]["facts"]
        self.assertEqual(llm_out["state"], "answer")
        self.assertEqual(llm_facts.get("stable_use_start_on"), "1979-05-10")
        self.assertEqual(llm_facts.get("stable_use_started_before_year"), 1980)
        self.assertEqual(llm_out["rag_trace"]["router"]["fact_normalization"], [])

        conflict_sit = (
            "Gia đình tôi bắt đầu sử dụng ổn định thửa đất từ ngày 05/01/1982, "
            "trước năm 1982." + suffix
        )
        conflict_rule = self.pipeline.run(
            situation=conflict_sit, question=question, case_id="TECH-P04-CONFLICT"
        )
        conflict_facts = conflict_rule["rag_trace"]["router"]["payload"]["facts"]
        self.assertEqual(conflict_facts.get("stable_use_start_on"), "1982-01-05")
        self.assertEqual(conflict_facts.get("stable_use_started_before_year"), 1982)
        self.assertEqual(conflict_rule["state"], "error")
        self.assertEqual(conflict_rule["error_type"], "invalid_input")
        self.assertIn("mâu thuẫn", conflict_rule["reason"])
        self.assertEqual(conflict_rule["evidence_ids"], [])

        conflict_llm = self._run_with_llm(
            conflict_sit,
            question,
            json_reply={
                "intent": "certificate",
                "legal_version_id": "V-L24-2024-08-01",
                "facts": {
                    "has_land_rights_documents": False,
                    "stable_use_start_on": "1982-01-05",
                    "stable_use_started_before_year": 1982,
                },
            },
            text_reply="Căn cứ [L24-D138-K1].",
            case_id="TECH-P04-CONFLICT-LLM",
        )
        self.assertEqual(conflict_llm["state"], "error")
        self.assertEqual(conflict_llm["error_type"], "invalid_input")
        self.assertIn("mâu thuẫn", conflict_llm["reason"])
        self.assertEqual(conflict_llm["rag_trace"]["router"]["payload"]["facts"].get("stable_use_started_before_year"), 1982)

    def test_pilot_04_b01_b05_event_binding_and_boundaries(self) -> None:
        case = next(c for c in self.pilots if c["case_id"] == "PILOT-04")
        suffix = (
            " Gia đình không có giấy tờ về quyền sử dụng đất "
            "và muốn xin cấp Giấy chứng nhận lần đầu."
        )
        extra_q = (
            " Tôi có thuộc nhóm sử dụng đất từ ngày 18/12/1980 "
            "đến trước ngày 15/10/1993 không?"
        )
        variants = (
            ("B01", "Gia đình tôi sử dụng đất ổn định, hồ sơ được lập vào ngày 17/12/1980." + suffix, case["question"], None, None, "need_clarification"),
            ("B02", "Gia đình tôi sử dụng đất ổn định, hồ sơ được lập trước năm 1980." + suffix, case["question"], None, None, "need_clarification"),
            ("B03", case["situation"], case["question"] + extra_q, None, 1982, "need_clarification"),
            ("B04", "Gia đình tôi bắt đầu sử dụng đất ổn định ngày 17/12/1980." + suffix, case["question"], "1980-12-17", None, "answer"),
            ("B05", "Gia đình tôi bắt đầu sử dụng đất ổn định từ ngày 17/12/1980." + suffix, case["question"], "1980-12-17", None, "answer"),
        )
        for label, situation, question, expected_date, expected_bound, expected_state in variants:
            ask = expected_state == "need_clarification"
            expected_missing = ["stable_use_start_on"] if ask else []
            expected_ids = {"L24-D138-K1", "L24-D138-K2"} if ask else {"L24-D138-K1"}
            for mode in ("rule_based", "llm"):
                with self.subTest(case=label, mode=mode):
                    if mode == "rule_based":
                        out = self.pipeline.run(situation, question, case_id=f"TECH-P04-{label}-R")
                    else:
                        out = self._run_with_llm(
                            situation,
                            question,
                            json_reply={
                                "intent": "certificate",
                                "legal_version_id": "V-L24-2024-08-01",
                                "facts": {
                                    "has_land_rights_documents": False,
                                    "stable_use_start_on": expected_date,
                                    "stable_use_started_before_year": expected_bound,
                                },
                            },
                            text_reply="Căn cứ [L24-D138-K1] và [L24-D138-K2]." if ask else "Căn cứ [L24-D138-K1].",
                            case_id=f"TECH-P04-{label}-L",
                        )
                    rt = out["rag_trace"]["router"]
                    facts = rt["payload"]["facts"]
                    self.assertEqual(rt["source"], mode)
                    self.assertIs(facts.get("has_land_rights_documents"), False)
                    self.assertEqual(facts.get("stable_use_start_on"), expected_date)
                    self.assertEqual(facts.get("stable_use_started_before_year"), expected_bound)
                    self.assertEqual(out["state"], expected_state)
                    self.assertEqual(out["missing_facts"], expected_missing)
                    self.assertEqual(set(out["evidence_ids"]), expected_ids)
                    self.assertEqual(rt.get("fact_normalization"), [])
                    if ask:
                        self.assertIsNone(out.get("conclusion"))
                        self.assertIn("18/12/1980", out["clarifying_question"])
                        if label in ("B01", "B02"):
                            self.assertNotIn("1982", out["clarifying_question"])
                        if label == "B03":
                            self.assertIn("1982", out["clarifying_question"])
                    else:
                        self.assertTrue(out.get("conclusion"))
                        self.assertIn("18/12/1980", out["conclusion"])

    def test_pilot_04_b01_b04_llm_mock_negative_and_recovery_controls(self) -> None:
        case = next(c for c in self.pilots if c["case_id"] == "PILOT-04")
        suffix = (
            " Gia đình không có giấy tờ về quyền sử dụng đất "
            "và muốn xin cấp Giấy chứng nhận lần đầu."
        )
        extra_q = (
            " Tôi có thuộc nhóm sử dụng đất từ ngày 18/12/1980 "
            "đến trước ngày 15/10/1993 không?"
        )
        controls = (
            ("B01_wrong_date", "Gia đình tôi sử dụng đất ổn định, hồ sơ được lập vào ngày 17/12/1980." + suffix, case["question"], {"has_land_rights_documents": False, "stable_use_start_on": "1980-12-17"}, None, None, "stable_use_start_on", "removed_unsourced_date"),
            ("B02_wrong_year", "Gia đình tôi sử dụng đất ổn định, hồ sơ được lập trước năm 1980." + suffix, case["question"], {"has_land_rights_documents": False, "stable_use_started_before_year": 1980}, None, None, "stable_use_started_before_year", "removed_unsourced_year_bound"),
            ("B03_wrong_date", case["situation"], case["question"] + extra_q, {"has_land_rights_documents": False, "stable_use_start_on": "1980-12-18", "stable_use_started_before_year": 1982}, None, 1982, "stable_use_start_on", "removed_unsourced_date"),
            ("B04_missing_date", "Gia đình tôi bắt đầu sử dụng đất ổn định ngày 17/12/1980." + suffix, case["question"], {"has_land_rights_documents": False, "stable_use_start_on": None}, "1980-12-17", None, "stable_use_start_on", "restored_from_source"),
        )
        for label, situation, question, raw_facts, want_date, want_bound, field, action in controls:
            with self.subTest(control=label):
                out = self._run_with_llm(
                    situation,
                    question,
                    json_reply={"intent": "certificate", "legal_version_id": "V-L24-2024-08-01", "facts": raw_facts},
                    text_reply="Căn cứ [L24-D138-K1] và [L24-D138-K2]." if want_date is None else "Căn cứ [L24-D138-K1].",
                    case_id=f"TECH-P04-CTRL-{label}",
                )
                rt = out["rag_trace"]["router"]
                facts = rt["payload"]["facts"]
                self.assertEqual(facts.get("stable_use_start_on"), want_date)
                self.assertEqual(facts.get("stable_use_started_before_year"), want_bound)
                self.assertEqual(out["state"], "need_clarification" if want_date is None else "answer")
                self.assertTrue(any(n["field"] == field and n["action"] == action for n in rt["fact_normalization"]))

    def test_pilot_04_unrepresentable_forms_and_other_dates_not_reinterpreted(self) -> None:
        case = next(c for c in self.pilots if c["case_id"] == "PILOT-04")
        question = case["question"]
        suffix = (
            " Gia đình không có giấy tờ về quyền sử dụng đất "
            "và muốn xin cấp Giấy chứng nhận lần đầu."
        )
        application_date_sit = (
            "Ngày lập hồ sơ là 17/12/1980. Gia đình đã sinh sống trên thửa đất "
            "từ trước năm 1982." + suffix
        )
        out_app = self._run_with_llm(
            application_date_sit,
            question,
            json_reply={
                "intent": "certificate",
                "legal_version_id": "V-L24-2024-08-01",
                "facts": {
                    "has_land_rights_documents": False,
                    "stable_use_start_on": "1980-12-17",
                },
            },
            text_reply="Căn cứ [L24-D138-K1] [L24-D138-K2].",
            case_id="TECH-P04-APP-DATE",
        )
        app_facts = out_app["rag_trace"]["router"]["payload"]["facts"]
        self.assertEqual(out_app["state"], "need_clarification")
        self.assertEqual(out_app["missing_facts"], ["stable_use_start_on"])
        self.assertIsNone(app_facts.get("stable_use_start_on"))
        self.assertEqual(app_facts.get("stable_use_started_before_year"), 1982)
        app_notes = out_app["rag_trace"]["router"]["fact_normalization"]
        self.assertTrue(any(
            n["field"] == "stable_use_start_on" and n["action"] == "removed_unsourced_date"
            for n in app_notes
        ))
        self.assertTrue(any(
            n["field"] == "stable_use_started_before_year"
            and n["action"] == "restored_from_source"
            for n in app_notes
        ))

        for label, phrase, bad_facts in (
            (
                "after_year",
                "Gia đình bắt đầu sử dụng đất từ sau năm 1981." + suffix,
                {"stable_use_start_on": "1981-01-01", "stable_use_started_before_year": 1981},
            ),
            (
                "about_year",
                "Gia đình bắt đầu sử dụng ổn định khoảng năm 1985." + suffix,
                {"stable_use_start_on": "1985-01-01"},
            ),
            (
                "before_date",
                "Gia đình sử dụng ổn định từ trước ngày 18/12/1980." + suffix,
                {"stable_use_start_on": "1980-12-18", "stable_use_started_before_year": 1980},
            ),
        ):
            with self.subTest(form=label):
                out = self._run_with_llm(
                    phrase,
                    question,
                    json_reply={
                        "intent": "certificate",
                        "legal_version_id": "V-L24-2024-08-01",
                        "facts": {"has_land_rights_documents": False, **bad_facts},
                    },
                    text_reply="Căn cứ [L24-D138-K1] [L24-D138-K2].",
                    case_id=f"TECH-P04-{label}",
                )
                facts = out["rag_trace"]["router"]["payload"]["facts"]
                self.assertEqual(out["state"], "need_clarification")
                self.assertEqual(out["missing_facts"], ["stable_use_start_on"])
                self.assertIsNone(facts.get("stable_use_start_on"))
                self.assertIsNone(facts.get("stable_use_started_before_year"))
                notes = out["rag_trace"]["router"]["fact_normalization"]
                self.assertTrue(any(n["field"] == "stable_use_start_on" for n in notes))

    def test_pilot_08_llm_does_not_reuse_promised_date_as_accepted(self) -> None:
        case = next(c for c in self.pilots if c["case_id"] == "PILOT-08")
        out = self._run_with_llm(
            case["situation"],
            case["question"],
            json_reply={
                "intent": "transition",
                "requested_purposes": ["procedure", "authority"],
                "facts": {
                    "accepted_by_competent_authority_on": "2024-07-03",
                    "promised_result_on": "2024-07-03",
                    "transition_date": "2024-08-01",
                    "issued_at_transition": False,
                    "requests_law_2024": None,
                    "application_type": "certificate_issuance",
                },
            },
            text_reply="Căn cứ [L43_2024-D1-K2] và [L24-D256-K2].",
            case_id="TECH-P08-GUARD",
        )
        rt = out["rag_trace"]["router"]
        facts = rt["payload"]["facts"]
        self.assertIsNone(facts.get("accepted_by_competent_authority_on"))
        self.assertEqual(facts.get("promised_result_on"), "2024-07-03")
        self.assertIs(facts.get("accepted_before_transition"), True)
        self.assertEqual(out["state"], "need_clarification")
        self.assertEqual(out["applicable_versions"], {"procedure": None, "authority": "V-L24-2024-08-01"})
        self.assertEqual(out["missing_facts"], ["requests_law_2024"])
        self.assertEqual(set(out["evidence_ids"]), {"L43_2024-D1-K2", "L24-D256-K2"})
        self.assertTrue(any(
            n["field"] == "accepted_by_competent_authority_on"
            and n["action"] == "cleared_promised_date_as_accepted"
            for n in rt["fact_normalization"]
        ))

        for label, intake_sit in (
            ("tiep_nhan", "Hồ sơ xin cấp Giấy chứng nhận lần đầu đã được tiếp nhận vào ngày 03/07/2024. Phiếu hẹn ghi ngày trả kết quả là 03/07/2024. Đến đầu tháng 10/2024 vẫn chưa được cấp Giấy chứng nhận."),
            ("nhan_ho_so", "Hồ sơ xin cấp Giấy chứng nhận lần đầu đã được nhận hồ sơ ngày 03/07/2024. Phiếu hẹn ghi ngày trả kết quả là 03/07/2024. Đến đầu tháng 10/2024 vẫn chưa được cấp Giấy chứng nhận."),
        ):
            with self.subTest(intake_phrase=label):
                pos = self._run_with_llm(
                    intake_sit,
                    case["question"],
                    json_reply={
                        "intent": "transition",
                        "requested_purposes": ["procedure", "authority"],
                        "facts": {
                            "accepted_by_competent_authority_on": "2024-07-03",
                            "promised_result_on": "2024-07-03",
                            "transition_date": "2024-08-01",
                            "issued_at_transition": False,
                            "requests_law_2024": None,
                            "application_type": "certificate_issuance",
                        },
                    },
                    text_reply="Căn cứ [L43_2024-D1-K2] và [L24-D256-K2].",
                    case_id=f"TECH-P08-POS-{label}",
                )
                pos_rt = pos["rag_trace"]["router"]
                self.assertEqual(pos_rt["payload"]["facts"].get("accepted_by_competent_authority_on"), "2024-07-03")
                self.assertEqual(pos_rt["fact_normalization"], [])

    def test_verify_citations_required_coverage_is_separate(self) -> None:
        a, b, c = "L24-D138-K1", "L24-D138-K2", "L24-D176-K1-b"
        grouped = verify_citations(f"Căn cứ [{a}, {b}].", [a, b], [a, b])
        self.assertEqual(grouped["valid_cited_ids"], [a, b])
        self.assertEqual(grouped["invalid_cited_ids"], [])
        self.assertTrue(grouped["all_valid"])
        self.assertFalse(grouped["missing_citations"])
        self.assertEqual(grouped["required_cited_ids"], [a, b])
        self.assertEqual(grouped["missing_required_ids"], [])

        partial = verify_citations(f"Căn cứ [{a}] và [{a}] lần nữa.", [a, b], [a, b])
        self.assertEqual(partial["valid_cited_ids"], [a])
        self.assertTrue(partial["all_valid"])
        self.assertFalse(partial["missing_citations"])
        self.assertEqual(partial["required_cited_ids"], [a])
        self.assertEqual(partial["missing_required_ids"], [b])

        absent = verify_citations("Chưa nêu mã nào.", [a, b], [a, b])
        self.assertTrue(absent["all_valid"])
        self.assertTrue(absent["missing_citations"])
        self.assertEqual(absent["missing_required_ids"], [a, b])

        invalid = verify_citations(f"Căn cứ [{a}] và [{c}].", [a, b], [a, b])
        self.assertFalse(invalid["all_valid"])
        self.assertEqual(invalid["invalid_cited_ids"], [c])
        self.assertEqual(invalid["missing_required_ids"], [b])

        extra_only = verify_citations(f"Căn cứ [{c}].", [a], [a])
        self.assertFalse(extra_only["all_valid"])
        self.assertEqual(extra_only["valid_cited_ids"], [])
        self.assertEqual(extra_only["invalid_cited_ids"], [c])
        self.assertEqual(extra_only["missing_required_ids"], [a])

        no_required = verify_citations("", [], [])
        self.assertTrue(no_required["all_valid"])
        self.assertFalse(no_required["missing_citations"])
        self.assertEqual(no_required["missing_required_ids"], [])

    def test_pilot_08_partial_llm_citation_falls_back_to_complete_text(self) -> None:
        from rag.router import rule_based_route

        case = next(c for c in self.pilots if c["case_id"] == "PILOT-08")
        required = {"L43_2024-D1-K2", "L24-D256-K2"}
        rule_out = self.pipeline.run(
            situation=case["situation"], question=case["question"], case_id="TECH-P08-RULE"
        )
        self.assertEqual(rule_out["state"], "need_clarification")
        self.assertEqual(rule_out["missing_facts"], ["requests_law_2024"])
        self.assertEqual(set(rule_out["evidence_ids"]), required)
        self.assertEqual({c["clause_id"] for c in rule_out["citations"]}, required)
        for cid in required:
            self.assertIn(f"[{cid}]", rule_out["answer_text"])
        final_check = rule_out["rag_trace"]["synthesis"]["final_citation_check"]
        self.assertEqual(final_check["missing_required_ids"], [])
        self.assertTrue(final_check["all_valid"])

        raw_payload = rule_based_route(
            case["situation"], case["question"], case_id="TECH-P08-LLM"
        )
        partial_text = (
            "Thẩm quyền cấp Giấy chứng nhận xác định theo Luật Đất đai 2024 "
            "[L24-D256-K2]. Cần biết người sử dụng đất có đề nghị làm theo Luật 2024 không."
        )
        out = self._run_with_llm(
            case["situation"],
            case["question"],
            json_reply=raw_payload,
            text_reply=partial_text,
            case_id="TECH-P08-LLM",
        )
        self.assertEqual(out["state"], "need_clarification")
        self.assertEqual(out["missing_facts"], ["requests_law_2024"])
        self.assertEqual(out["applicable_versions"], {"procedure": None, "authority": "V-L24-2024-08-01"})
        self.assertEqual(set(out["evidence_ids"]), required)
        self.assertEqual({c["clause_id"] for c in out["citations"]}, required)
        synthesis = out["rag_trace"]["synthesis"]
        self.assertEqual(synthesis["source"], "template_fallback_incomplete_citations")
        self.assertTrue(synthesis["citation_check"]["all_valid"])
        self.assertFalse(synthesis["citation_check"]["missing_citations"])
        self.assertEqual(synthesis["citation_check"]["required_cited_ids"], ["L24-D256-K2"])
        self.assertEqual(synthesis["citation_check"]["missing_required_ids"], ["L43_2024-D1-K2"])
        final = synthesis["final_citation_check"]
        self.assertTrue(final["all_valid"])
        self.assertEqual(final["missing_required_ids"], [])
        self.assertEqual(set(final["required_cited_ids"]), required)
        for cid in required:
            self.assertIn(f"[{cid}]", out["answer_text"])
        self.assertIn("Người sử dụng đất có đề nghị giải quyết hồ sơ theo Luật Đất đai 2024 hay không?", out["answer_text"])

    def test_pilot_08_invalid_extra_topk_citation_and_status_guards(self) -> None:
        from rag.router import rule_based_route

        case = next(c for c in self.pilots if c["case_id"] == "PILOT-08")
        raw_payload = rule_based_route(case["situation"], case["question"], case_id="TECH-P08-EXTRA")
        extra_id = "L24-D176-K1-b"
        out = self._run_with_llm(
            case["situation"],
            case["question"],
            json_reply=raw_payload,
            text_reply=(
                "Thẩm quyền theo Luật Đất đai 2024 [L24-D256-K2] và "
                f"căn cứ thêm [{extra_id}]."
            ),
            case_id="TECH-P08-EXTRA",
        )
        synthesis = out["rag_trace"]["synthesis"]
        self.assertEqual(synthesis["source"], "template_fallback_invalid_citation")
        self.assertFalse(synthesis["citation_check"]["all_valid"])
        self.assertIn(extra_id, synthesis["citation_check"]["invalid_cited_ids"])
        self.assertEqual(synthesis["citation_check"]["missing_required_ids"], ["L43_2024-D1-K2"])
        self.assertEqual({c["clause_id"] for c in out["citations"]}, {"L43_2024-D1-K2", "L24-D256-K2"})
        self.assertNotIn(extra_id, out["answer_text"])
        for cid in ("L43_2024-D1-K2", "L24-D256-K2"):
            self.assertIn(f"[{cid}]", out["answer_text"])
        final = synthesis["final_citation_check"]
        self.assertTrue(final["all_valid"])
        self.assertEqual(final["invalid_cited_ids"], [])
        self.assertEqual(final["missing_required_ids"], [])

        corpus = self.pipeline.corpus
        no_ev = synthesize_answer(
            situation="Tình huống ngoài phạm vi.",
            question="Câu hỏi ngoài phạm vi?",
            legal_result={
                "state": "no_evidence",
                "conclusion": NO_EVIDENCE_CONCLUSION,
                "reason": "Ngoài phạm vi kho.",
                "evidence_ids": [],
            },
            retrieved_hits=[{"clause_id": "L13-D95-K4-a"}],
            corpus=corpus,
            llm_client=_MockLLMClient(fail=True),
            use_llm=True,
        )
        self.assertEqual(no_ev["state"], "no_evidence")
        self.assertEqual(no_ev["citations"], [])
        self.assertEqual(no_ev["citation_check"]["missing_required_ids"], [])
        self.assertFalse(no_ev["citation_check"]["missing_citations"])

        err = synthesize_answer(
            situation="Tình huống lỗi.",
            question="Câu hỏi lỗi?",
            legal_result={
                "state": "error",
                "error_type": "invalid_input",
                "conclusion": None,
                "reason": "Dữ kiện mâu thuẫn.",
                "evidence_ids": [],
            },
            retrieved_hits=[{"clause_id": "L13-D95-K4-a"}],
            corpus=corpus,
            llm_client=_MockLLMClient(fail=True),
            use_llm=True,
        )
        self.assertEqual(err["state"], "error")
        self.assertEqual(err["citations"], [])
        self.assertEqual(err["citation_check"]["missing_required_ids"], [])
        self.assertEqual(err["final_citation_check"]["missing_required_ids"], [])


if __name__ == "__main__":
    unittest.main()
