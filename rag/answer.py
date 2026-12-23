"""T04: Grounded answer synthesis with strict citation verification and state handling."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Sequence

from .corpus import LegalCorpus
from .llm import BaseLLMClient, LLMServiceError


NO_EVIDENCE_CONCLUSION = "Không biết / Không có dữ liệu"
_BRACKET_GROUP_RE = re.compile(r"\[([^\[\]]+)\]")

SYNTHESIS_SYSTEM_INSTRUCTION = """Bạn là trợ lý pháp lý về Luật Đất đai 2013 và 2024 (CS217).

Nhiệm vụ: Tổng hợp câu trả lời rõ ràng, ngắn gọn, chính xác bằng tiếng Việt DỰA HOÀN TOÀN vào kết luận từ mô-đun pháp lý và các điều khoản căn cứ được cung cấp.

QUY TẮC BẮT BUỘC:
1. Chỉ trích dẫn các mã điều khoản có trong danh sách `ALLOWED_EVIDENCE_IDS` bằng cú pháp `[clause_id]`. TUYỆT ĐỐI không tự bịa mã điều khoản hoặc số điều luật không có trong ngữ cảnh.
2. Phải trích dẫn đủ mọi mã trong `REQUIRED_EVIDENCE_IDS` (nếu có) để giải thích kết luận; không bỏ sót căn cứ và không tự thêm mã ngoài allowlist.
3. Không mâu thuẫn với `conclusion`, `state`, `applicable_versions`, và `trace` của mô-đun pháp lý.
4. Nếu `state == "need_clarification"`:
   - Nêu rõ phần đã xác định (nếu có) kèm căn cứ.
   - Nêu rõ dữ kiện còn thiếu và đặt đúng câu hỏi làm rõ (`clarifying_question`).
5. Không suy diễn vượt quá các điều khoản đã cung cấp.
"""


def extract_cited_ids(text: str) -> List[str]:
    ids: List[str] = []
    for group in _BRACKET_GROUP_RE.findall(text or ""):
        for token in re.split(r"[,;\s]+", group.strip()):
            if token:
                ids.append(token)
    return list(dict.fromkeys(ids))


def verify_citations(
    text: str,
    allowed_ids: Sequence[str],
    required_ids: Optional[Sequence[str]] = None,
) -> Dict[str, Any]:
    allowed_set = set(allowed_ids)
    mentioned = extract_cited_ids(text)
    mentioned_set = set(mentioned)
    valid = [cid for cid in mentioned if cid in allowed_set]
    invalid = [cid for cid in mentioned if cid not in allowed_set]
    required = list(dict.fromkeys(required_ids or []))
    return {
        "valid_cited_ids": valid,
        "invalid_cited_ids": invalid,
        "all_valid": len(invalid) == 0,
        "missing_citations": bool(allowed_set) and len(mentioned) == 0,
        "required_cited_ids": [cid for cid in required if cid in mentioned_set],
        "missing_required_ids": [cid for cid in required if cid not in mentioned_set],
    }


def _build_citation_objects(
    evidence_ids: Sequence[str],
    corpus: LegalCorpus,
) -> List[Dict[str, Any]]:
    citations: List[Dict[str, Any]] = []
    for cid in dict.fromkeys(evidence_ids):
        if cid in corpus.clauses_by_id:
            citations.append(corpus.format_citation(cid))
    return citations


def _template_explanation(
    legal_result: Dict[str, Any],
    citations: List[Dict[str, Any]],
    corpus: LegalCorpus,
) -> str:
    state = legal_result["state"]
    conclusion = legal_result.get("conclusion")
    reason = legal_result.get("reason")
    clarifying = legal_result.get("clarifying_question")
    missing = legal_result.get("missing_facts") or []
    comparison = legal_result.get("comparison_by_version") or []

    if state == "no_evidence":
        parts = [NO_EVIDENCE_CONCLUSION + "."]
        if reason:
            parts.append(f"Lý do: {reason}")
        return " ".join(parts)

    if state == "error":
        return f"Lỗi xử lý ({legal_result.get('error_type', 'runtime')}): {reason or 'Không xác định.'}"

    lines: List[str] = []
    if conclusion:
        lines.append(f"Kết luận: {conclusion}")
    if state == "need_clarification":
        if missing:
            lines.append(f"Dữ kiện cần bổ sung: {', '.join(missing)}.")
        if clarifying:
            lines.append(f"Câu hỏi làm rõ: {clarifying}")
    if reason and reason != conclusion:
        lines.append(f"Giải thích: {reason}")

    if comparison:
        lines.append("Đối chiếu theo từng phiên bản:")
        for side in comparison:
            refs = ", ".join(f"[{cid}]" for cid in side.get("evidence_ids", []))
            lines.append(f"- {side['version_id']}: {side['conclusion']} ({refs})")

    if citations:
        lines.append("Căn cứ pháp lý:")
        for cit in citations:
            label = corpus.format_short_label(cit["clause_id"])
            url = cit.get("openable_url") or ""
            suffix = f" ({url})" if url else ""
            lines.append(f"- {label}{suffix}")

    return "\n".join(lines)


def _format_llm_synthesis_prompt(
    situation: str,
    question: str,
    legal_result: Dict[str, Any],
    citations: List[Dict[str, Any]],
    required_ids: Sequence[str] = (),
) -> str:
    allowed_ids = [c["clause_id"] for c in citations]
    evidence_blocks = []
    for c in citations:
        evidence_blocks.append(
            f"- [{c['clause_id']}] ({c.get('document_number')}, phiên bản {c['version_id']}, "
            f"Điều {c.get('article')}, khoản {c.get('clause')}, điểm {c.get('point')}):\n"
            f"  Trích nguyên văn: {c.get('verbatim_text')}"
        )

    trace_lines = [
        f"- {step['step_id']}: {step['result']} (căn cứ: {step.get('evidence_ids', [])})"
        for step in (legal_result.get("trace") or [])
    ]

    return (
        f"Tình huống: {situation.strip()}\n"
        f"Câu hỏi: {question.strip()}\n\n"
        f"Kết quả mô-đun pháp lý:\n"
        f"- state: {legal_result.get('state')}\n"
        f"- conclusion: {legal_result.get('conclusion')}\n"
        f"- reason: {legal_result.get('reason')}\n"
        f"- applicable_versions: {legal_result.get('applicable_versions')}\n"
        f"- missing_facts: {legal_result.get('missing_facts')}\n"
        f"- clarifying_question: {legal_result.get('clarifying_question')}\n"
        f"- comparison_by_version: {legal_result.get('comparison_by_version')}\n\n"
        f"Vết suy diễn:\n" + ("\n".join(trace_lines) if trace_lines else "(trống)") + "\n\n"
        f"ALLOWED_EVIDENCE_IDS: {allowed_ids}\n"
        f"REQUIRED_EVIDENCE_IDS: {list(required_ids)}\n"
        f"Các điều khoản căn cứ:\n" + ("\n".join(evidence_blocks) if evidence_blocks else "(không có)") + "\n\n"
        "Hãy viết câu trả lời grounded ngắn gọn, rõ ràng bằng tiếng Việt và trích dẫn đúng mã [clause_id]."
    )


def synthesize_answer(
    *,
    situation: str,
    question: str,
    legal_result: Dict[str, Any],
    retrieved_hits: Sequence[Dict[str, Any]],
    corpus: LegalCorpus,
    llm_client: Optional[BaseLLMClient] = None,
    use_llm: bool = True,
    fallback_to_template: bool = True,
) -> Dict[str, Any]:
    """T04 entry point: produce grounded answer, verified citations, and preserved S04 contract."""
    state = legal_result["state"]
    empty_check = verify_citations("", [], [])

    # Hard guard: no_evidence and error never invoke LLM synthesis to avoid hallucination
    if state == "no_evidence":
        explanation = _template_explanation(legal_result, [], corpus)
        return {
            "state": "no_evidence",
            "conclusion": NO_EVIDENCE_CONCLUSION,
            "answer_text": explanation,
            "citations": [],
            "citation_check": empty_check,
            "final_citation_check": empty_check,
            "synthesis_source": "deterministic_guard",
            "model": None,
            "error": None,
        }

    if state == "error":
        explanation = _template_explanation(legal_result, [], corpus)
        return {
            "state": "error",
            "conclusion": None,
            "answer_text": explanation,
            "citations": [],
            "citation_check": empty_check,
            "final_citation_check": empty_check,
            "synthesis_source": "error_passthrough",
            "model": None,
            "error": legal_result.get("reason"),
        }

    # Build verified evidence pool: S04 evidence_ids first, then retrieved hits
    legal_evidence_ids = list(dict.fromkeys(legal_result.get("evidence_ids") or []))
    retrieved_ids = [h["clause_id"] for h in retrieved_hits if h.get("clause_id")]
    # For citation display, prioritize S04 verified evidence_ids (or top retrieved if S04 had none)
    primary_evidence_ids = legal_evidence_ids if legal_evidence_ids else retrieved_ids
    citations = _build_citation_objects(primary_evidence_ids, corpus)
    # Prompt and verification must share the exact citation allowlist shown to the model.
    allowed_ids = [c["clause_id"] for c in citations]
    # Coverage is required for S04 conclusions, never for arbitrary top-k retrieval extras.
    required_ids = [cid for cid in legal_evidence_ids if cid in allowed_ids]

    if use_llm and llm_client is not None:
        prompt = _format_llm_synthesis_prompt(
            situation, question, legal_result, citations, required_ids=required_ids
        )
        try:
            answer_text = llm_client.generate_text(
                system_instruction=SYNTHESIS_SYSTEM_INSTRUCTION,
                user_prompt=prompt,
                temperature=0.0,
            )
            check = verify_citations(answer_text, allowed_ids, required_ids)
            needs_fallback = (
                not check["all_valid"]
                or check["missing_citations"]
                or bool(check["missing_required_ids"])
            )
            if needs_fallback and fallback_to_template:
                # Reject hallucinated, absent, or incomplete citations and use the verified template.
                template_text = _template_explanation(legal_result, citations, corpus)
                final_check = verify_citations(template_text, allowed_ids, required_ids)
                invalid_or_absent = not check["all_valid"] or check["missing_citations"]
                if invalid_or_absent:
                    source = "template_fallback_invalid_citation"
                    error = (
                        f"LLM cited unknown clause IDs: {check['invalid_cited_ids']}"
                        if not check["all_valid"]
                        else "LLM answer had no clause citations"
                    )
                else:
                    source = "template_fallback_incomplete_citations"
                    error = f"LLM answer omitted required clause IDs: {check['missing_required_ids']}"
                return {
                    "state": state,
                    "conclusion": legal_result.get("conclusion"),
                    "answer_text": template_text,
                    "citations": citations,
                    "citation_check": check,
                    "final_citation_check": final_check,
                    "synthesis_source": source,
                    "model": getattr(llm_client, "model", None),
                    "error": error,
                }
            return {
                "state": state,
                "conclusion": legal_result.get("conclusion"),
                "answer_text": answer_text,
                "citations": citations,
                "citation_check": check,
                "final_citation_check": check,
                "synthesis_source": "llm",
                "model": getattr(llm_client, "model", None),
                "error": None,
            }
        except LLMServiceError as exc:
            if not fallback_to_template:
                return {
                    "state": "error",
                    "error_type": "service_call",
                    "conclusion": None,
                    "answer_text": f"Lỗi gọi mô hình tổng hợp: {exc}",
                    "citations": [],
                    "citation_check": empty_check,
                    "final_citation_check": empty_check,
                    "synthesis_source": "llm_error",
                    "model": getattr(llm_client, "model", None),
                    "error": str(exc),
                }
            template_text = _template_explanation(legal_result, citations, corpus)
            final_check = verify_citations(template_text, allowed_ids, required_ids)
            return {
                "state": state,
                "conclusion": legal_result.get("conclusion"),
                "answer_text": template_text,
                "citations": citations,
                "citation_check": final_check,
                "final_citation_check": final_check,
                "synthesis_source": "template_fallback",
                "model": getattr(llm_client, "model", None),
                "error": str(exc),
            }

    template_text = _template_explanation(legal_result, citations, corpus)
    final_check = verify_citations(template_text, allowed_ids, required_ids)
    return {
        "state": state,
        "conclusion": legal_result.get("conclusion"),
        "answer_text": template_text,
        "citations": citations,
        "citation_check": final_check,
        "final_citation_check": final_check,
        "synthesis_source": "template",
        "model": None,
        "error": None,
    }
