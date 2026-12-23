import base64
import csv
import hashlib
import io
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from evaluation.case_data import read_objects, write_row
from evaluation.make_scorecard import PRIVATE_FIELDS, REVIEW_FIELDS, score_rows, select_attempts, write_csv
from evaluation.protocol import SYSTEMS, case_criteria
from evaluation import run_pilots
from evaluation.run_pilots import ChatCompletionsClient, TrackedModel, baseline_answer, run_cases
from evaluation.summarize_rq import build_tables, decode
from rag.llm import LLMServiceError


class FakeGemini:
    model = "gemini-test"
    default_temperature = 0
    max_output_tokens = 256
    timeout_seconds = 5

    def __init__(self, *statuses):
        self.statuses = iter(statuses)
        self.prompts = []

    def generate_text(self, *, system_instruction, user_prompt):
        self.prompts.append(user_prompt)
        status = next(self.statuses)
        if status is not None:
            error = LLMServiceError("Test service failure")
            error.status_code = status
            raise error
        return "Nội dung hiển thị"


def sample_case(case_id, state):
    return {
        "case_id": case_id, "situation": "Tình huống kiểm thử", "question": "Câu hỏi kiểm thử",
        "expected": {"state": state, "conclusion": "đối chứng nội bộ"},
        "facts": {"private": "dữ kiện nội bộ"}, "legal_context": {"private": "ngữ cảnh nội bộ"},
    }


class RetryTests(unittest.TestCase):
    def test_retry_keeps_both_attempts_and_scores_the_first_usable_output(self):
        a = TrackedModel(FakeGemini(429, None))
        b = TrackedModel(FakeGemini(403))
        r = TrackedModel(FakeGemini(503, 503))
        case = sample_case("TEST-01", "answer")
        target = io.StringIO()

        def fallback(input_fields):
            self.assertEqual(set(input_fields), {"situation", "question"})
            return {
                "state": "answer", "answer_text": "Nội dung fallback",
                "rag_trace": {"synthesis": {"source": "template_fallback"}},
            }

        totals = run_cases(
            [case], {
                "llm_a": (lambda data: baseline_answer(a, data), a, {}),
                "llm_b": (lambda data: baseline_answer(b, data), b, {}),
                "basic_rag": (lambda data: baseline_answer(r, data), r, {}),
                "full": (fallback, None, {}),
            }, target, "test", run_id="r-1", metadata={}, retry_delay_seconds=0,
        )
        runs = [json.loads(line) for line in target.getvalue().splitlines()]
        self.assertEqual(totals, (4, 2, 1, 6, 5))
        self.assertEqual([row["selected_for_scoring"] for row in runs], [False, True, True, False, True, True])
        self.assertEqual(a.client.prompts, ["Tình huống: Tình huống kiểm thử\nCâu hỏi: Câu hỏi kiểm thử"] * 2)
        with self.assertRaises(ValueError):
            list(select_attempts(runs[:1]))
        selected = {row[0]["system_id"]: row for row in select_attempts(runs)}
        self.assertEqual(selected["llm_a"][1:], (2, 2, 2))
        self.assertEqual(selected["basic_rag"][0]["run_status"], "error")
        self.assertEqual(selected["full"][0]["run_status"], "fallback")


class UnicodeTests(unittest.TestCase):
    @unittest.skipUnless(os.name == "nt", "Requires Windows PowerShell")
    def test_powershell_reads_raw_response_and_preserves_unicode_in_jsonl(self):
        answer = ('Đăng ký biến động — Điều 133, khoản 3\n| "Café"\u202f| Bảng |\n' * 110) + "KẾT THÚC  \n"
        self.assertGreater(len(answer), 5575)
        case = sample_case("TEST-01", "answer")
        prompt = f"Tình huống: {case['situation']}\nCâu hỏi: {case['question']}"
        payload = json.dumps({
            "choices": [{"finish_reason": "length", "message": {"content": answer}}],
            "usage": {"prompt_tokens": 100, "completion_tokens": 2048, "total_tokens": 2148,
                      "completion_tokens_details": {"reasoning_tokens": 50}},
        }, ensure_ascii=False)
        encoded = base64.b64encode(payload.encode("utf-8")).decode("ascii")
        # Supply deliberately incorrect Content to check that only the raw stream is used.
        mock_http = """
function Invoke-WebRequest {
    param([switch]$UseBasicParsing, $Method, $Uri, $Headers, $ContentType, $Body, $TimeoutSec, $ErrorAction)
    $requestBody = [System.Text.Encoding]::UTF8.GetString($Body) | ConvertFrom-Json
    if ($requestBody.messages[1].content -cne [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('%s'))) {
        throw 'Request bytes were changed'
    }
    [pscustomobject]@{
        Content = 'Wrong characters'
        StatusCode = 200
        RawContentStream = [IO.MemoryStream]::new([Convert]::FromBase64String('%s'))
    }
}
""" % (base64.b64encode(prompt.encode("utf-8")).decode("ascii"), encoded)
        client = ChatCompletionsClient(
            model="test-b", api_key="test-key", base_url="https://example.invalid/v1",
            timeout=5, max_tokens=2048, transport="powershell",
        )
        tracked = TrackedModel(client)
        log = io.StringIO()
        with patch.object(run_pilots, "POWERSHELL_CHAT_REQUEST", mock_http + run_pilots.POWERSHELL_CHAT_REQUEST):
            counts = run_cases(
                [case], {"llm_b": (lambda row: baseline_answer(tracked, row), tracked, {})},
                log, "test", run_id="r-1", metadata={}, retry_delay_seconds=0,
            )
        self.assertIsNotNone(client.powershell_version)
        self.assertEqual(counts, (1, 0, 0, 1, 1))
        run = json.loads(log.getvalue())
        self.assertEqual(run["output"]["finish_reason"], "length")
        self.assertEqual(run["output"]["http_status"], 200)
        self.assertEqual(run["output"]["usage"], {
            "prompt_tokens": 100, "completion_tokens": 2048, "total_tokens": 2148, "reasoning_tokens": 50,
        })
        sha = hashlib.sha256(answer.encode("utf-8")).hexdigest()
        self.assertEqual(hashlib.sha256(run["output"]["answer_text"].encode("utf-8")).hexdigest(), sha)
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".jsonl", encoding="utf-8", newline="\n", delete_on_close=False,
        ) as target:
            target.write(log.getvalue())
            write_row(target, {"answer_text": "Dấu phân dòng cũ \u0085 nằm trong chuỗi"})
            target.flush()
            parsed, nel = read_objects(target.name)
            self.assertEqual(nel["answer_text"], "Dấu phân dòng cũ \u0085 nằm trong chuỗi")
            self.assertEqual(parsed["output"]["answer_text"], answer)
            self.assertEqual(hashlib.sha256(parsed["output"]["answer_text"].encode("utf-8")).hexdigest(), sha)
            csv_path = Path(target.name).with_suffix(".csv")
            try:
                write_csv(csv_path, REVIEW_FIELDS, score_rows([case], [parsed], case_criteria([case])))
                with csv_path.open(encoding="utf-8-sig", newline="") as source:
                    card = next(csv.DictReader(source))
                self.assertEqual(card["gradeable"], "1")
                self.assertEqual(card["answer_text"], answer)
                self.assertEqual(hashlib.sha256(card["answer_text"].encode("utf-8")).hexdigest(), sha)
            finally:
                csv_path.unlink(missing_ok=True)

    def test_invalid_utf8_is_rejected(self):
        client = ChatCompletionsClient(
            model="test-b", api_key="test-key", base_url="https://example.invalid/v1",
            timeout=5, max_tokens=256, transport="powershell",
        )
        envelope = {"response_base64": "/w==", "powershell_version": "5.1"}
        process = subprocess.CompletedProcess([], 0, stdout=json.dumps(envelope))
        with patch.object(run_pilots.subprocess, "run", return_value=process):
            with self.assertRaises(LLMServiceError) as failure:
                client.generate_text(system_instruction="Vietnamese", user_prompt="Test")
            self.assertIsInstance(failure.exception.__cause__, UnicodeDecodeError)

    def test_changing_case_metadata_does_not_change_the_direct_prompt(self):
        original = sample_case("TEST-01", "answer")
        changed = {
            **original, "case_id": "OTHER-02", "expected": {"state": "no_evidence"},
            "facts": {"private": "other facts"}, "legal_context": {"private": "other context"},
            "situation_source": ["other source"], "review": {"notes": "other notes"},
        }
        model = TrackedModel(FakeGemini(None, None))
        run_cases(
            [original, changed], {"llm_a": (lambda data: baseline_answer(model, data), model, {})},
            io.StringIO(), "test", run_id="r-1", metadata={},
        )
        self.assertEqual(model.client.prompts, ["Tình huống: Tình huống kiểm thử\nCâu hỏi: Câu hỏi kiểm thử"] * 2)


class SummaryTests(unittest.TestCase):
    def test_pairs_and_locked_denominators(self):
        cases = [sample_case(case_id, state) for case_id, state in (
            ("answer-1", "answer"), ("answer-2", "answer"),
            ("clarify", "need_clarification"), ("outside", "no_evidence"),
        )]
        criteria = case_criteria(cases)
        criteria["answer-1"]["applicable"]["version"] = True
        error_pairs = {("answer-2", "basic_rag"), ("answer-2", "llm_b"), ("clarify", "llm_b")}
        runs = []
        for case in cases:
            case_id = case["case_id"]
            for system in SYSTEMS:
                error = (case_id, system) in error_pairs
                runs.append({
                    "case_id": case_id, "system_id": system, "run_id": "r-1",
                    "run_status": "error" if error else "ok",
                    "output": {"state": "error" if error else "answer", "answer_text": "test"},
                })
        mapping, scores = {}, {}
        for row in score_rows(cases, runs, criteria):
            case_id, system = row["case_id"], row["system_id"]
            if row["gradeable"]:
                observed = "answer" if (case_id, system) == ("outside", "llm_a") else row["expected_state_final"]
                row.update(observed_state=observed, evidence_scope="none", outside_corpus_legal_score="NA")
                for field in ("state", "conclusion", "clarification", "version", "evidence"):
                    if row[f"{field}_applies"]:
                        row[f"{field}_score"] = "1"
                row["state_score"] = str(int(observed == row["expected_state_final"]))
                if (case_id, system) == ("answer-1", "llm_a"):
                    row["conclusion_score"] = "0"
                if (case_id, system) == ("answer-1", "full"):
                    row["version_score"] = ""
                if (case_id, system) == ("outside", "llm_a"):
                    row.update(evidence_scope="outside_corpus", outside_corpus_legal_score="1")
            blind_id = row["blind_id"]
            scores[blind_id] = {f: str(row[f]) if row.get(f) is not None else "" for f in REVIEW_FIELDS}
            mapping[blind_id] = {f: str(row[f]) if row.get(f) is not None else "" for f in PRIVATE_FIELDS}

        indexed, labels = decode(scores, mapping)
        tables = build_tables(indexed, labels)
        rq1 = next(row for row in tables["rq1_a_r"] if row["dimension"] == "conclusion")
        self.assertEqual((rq1["paired_cases"], rq1["right_minus_left_pp"]), (1, 100.0))
        rq2 = next(row for row in tables["rq2_full_correct"] if row["system"] == "H")
        self.assertEqual((rq2["numerator"], rq2["denominator"]), (1, 2))
        rq3 = next(row for row in tables["rq3_confusion"] if row["system"] == "B" and row["expected"] == "need_clarification")
        self.assertEqual((rq3["error"], rq3["total"]), (1, 1))
        outside = next(row for row in tables["rq3_outside_corpus"] if row["system"] == "A" and row["expected"] == "no_evidence")
        self.assertEqual(outside["legal_1_label_match_0"], 1)
        self.assertEqual(indexed["outside", "full"]["state_mismatch"], 1)
