"""Grounded judge: decides answer / clarify / no_evidence from retrieved clauses; S04 is a hint only."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Sequence

from .answer import NO_EVIDENCE_CONCLUSION, verify_citations
from .llm import LLMServiceError

SEARCH_TOP_K = 10  # per query
SIBLING_SEEDS = 5  # best hits whose whole article is pulled in

_ARTICLE_RE = re.compile(r"(?<!\w)[Đđ]iều\s+(\d+)")

JUDGE_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "analysis": {"type": "string"},
        "state": {"type": "string", "enum": ["answer", "need_clarification", "no_evidence"]},
        "answer_text": {"type": "string"},
        "clarifying_question": {"type": ["string", "null"]},
    },
    "required": ["analysis", "state", "answer_text"],
}

JUDGE_INSTRUCTION = """Bạn là trợ lý pháp lý đất đai Việt Nam. Chỉ dùng các trích đoạn được cung cấp làm căn cứ.

Viết `analysis` ngắn (tối đa 120 từ) theo thứ tự: (a) câu hỏi hỏi đúng điều gì, mấy vế; (b) dữ kiện đề ĐÃ cho hoặc đã giả định; (c) trích đoạn nào chứa quy tắc quyết định; (d) còn thiếu gì.

Chọn `state`:
- "answer": các trích đoạn đủ quy tắc và đề đủ dữ kiện để trả lời. Đây là lựa chọn mặc định khi có quy tắc trực tiếp. Không hỏi lại điều đề đã nêu, đã giả định ("giả sử...", "chỉ xét...") hoặc đã loại trừ. Câu hỏi chỉ hỏi quy tắc chung, khung chung, trần chung hoặc cách phân loại thì trả lời quy tắc, không đòi thêm ngày hay địa phương. Nếu quy tắc chia theo nhiều mốc và đề đã cho một mốc nằm trọn trong một nhánh thì áp dụng luôn nhánh đó.
- "need_clarification": một dữ kiện CHƯA có trong đề làm đổi chính kết luận được hỏi (ví dụ hồ sơ được tiếp nhận trước hay sau ngày luật có hiệu lực, đã cấp Giấy chứng nhận hay chưa, địa bàn khi mức hạn khác nhau theo địa bàn, thời điểm bắt đầu sử dụng đất khi đề không cho). Vẫn nêu phần đã xác định được kèm căn cứ, rồi hỏi đúng và đủ các dữ kiện quyết định.
- "no_evidence": các trích đoạn không chứa quy tắc quyết định câu hỏi (ví dụ đề hỏi về thủ tục, mức tiền, điều kiện, ngoại lệ, văn bản địa phương hoặc quy định chuyển tiếp không có trong trích đoạn). Một đoạn chỉ cùng chủ đề hoặc cùng từ khóa KHÔNG phải căn cứ. Khi đó `answer_text` bắt đầu bằng "Chưa đủ căn cứ trong kho dữ liệu để kết luận", nói rõ thiếu quy định nào, KHÔNG trích mã điều khoản nào và không đoán.

Hai phép thử bắt buộc trước khi chốt `state`:
1. Trước khi chọn "need_clarification": giả sử người hỏi đã trả lời câu bạn định hỏi, trích đoạn có đủ để kết luận không? Nếu vẫn không đủ thì chọn "no_evidence". Nếu câu hỏi chỉ hỏi "cần kiểm tra điều kiện gì", "căn cứ nào", "quy tắc nào" thì việc nêu các điều kiện hoặc quy tắc đó chính là câu trả lời ("answer"), dù chưa biết hồ sơ có đáp ứng hay không.
2. Trước khi chọn "answer": mọi điều, khoản, danh mục mà câu hỏi đòi đối chiếu đều phải có trong trích đoạn. Nếu câu hỏi đòi phân biệt với một điều không có trong trích đoạn, đòi xét trọn một danh mục mà trích đoạn chỉ có vài điểm, hoặc hỏi một tình huống đặc thù mà trích đoạn chỉ có quy định chung không nhắc tới, thì chọn "no_evidence".

Cách viết `answer_text` (tiếng Việt, ngắn gọn, tối đa 220 từ):
- Câu đầu trả lời thẳng câu hỏi (có/không, loại nào, mức bao nhiêu, mốc nào). Trả lời đủ mọi vế.
- Mỗi kết luận nêu đúng văn bản kèm số hiệu, điểm, khoản, điều, nội dung quy định, rồi mã trong ngoặc vuông, ví dụ: theo điểm a khoản 1 Điều 133 Luật Đất đai 2024 (31/2024/QH15) [L24-D133-K1-a].
- So sánh hai luật hoặc hai phiên bản: viết riêng từng vế, mỗi vế có quy tắc và mã riêng.
- Tách riêng thủ tục và thẩm quyền khi đề hỏi cả hai.
- Chỉ dùng mã có trong danh sách được phép. Không nêu số điều, số hiệu, ngày hay con số không có trong trích đoạn hoặc trong đề.

`GỢI Ý TỪ BỘ QUY TẮC` (nếu có) do một chương trình suy diễn hẹp tạo ra, có thể sai hoặc đòi dữ kiện thừa. Chỉ theo khi trích đoạn xác nhận."""


def gather_hits(retriever: Any, situation: str, question: str, legal_result: Dict[str, Any]) -> List[str]:
    """Clause ids for the judge: S04 evidence, explicit article references, search hits, same-article siblings."""
    clauses = retriever.corpus.clauses_by_id
    ids: List[str] = [c for c in legal_result.get("evidence_ids") or [] if c in clauses]
    named = set(_ARTICLE_RE.findall(f"{situation} {question}"))
    ids += [cid for cid, c in clauses.items() if str(c.get("article")) in named]
    found: List[str] = []
    for query in (f"{situation} {question}".strip(), question):
        found += [h["clause_id"] for h in retriever.retrieve(query, top_k=SEARCH_TOP_K)]
    ids += found
    for seed in found[:SIBLING_SEEDS]:
        source, article = clauses[seed]["source_id"], clauses[seed].get("article")
        ids += [cid for cid, c in clauses.items() if c["source_id"] == source and c.get("article") == article]
    return list(dict.fromkeys(ids))


def unsupported_articles(text: str, ids: Sequence[str], corpus: Any, context: str) -> List[str]:
    """Article numbers named in the answer that neither the provided clauses nor the case mention."""
    known = set(_ARTICLE_RE.findall(context))
    for cid in ids:
        clause = corpus.clauses_by_id[cid]
        known.add(str(clause.get("article")))
        known.update(_ARTICLE_RE.findall(clause.get("verbatim_text") or ""))
    return sorted(set(_ARTICLE_RE.findall(text)) - known)


def _prompt(situation: str, question: str, ids: Sequence[str], corpus: Any, legal_result: Dict[str, Any]) -> str:
    blocks = []
    for cid in ids:
        c = corpus.format_citation(cid)
        blocks.append(
            f"[{cid}] {c.get('document_title')} {c.get('document_number')} (phiên bản {c['version_id']}, "
            f"hiệu lực {c.get('effective_from')}), Điều {c.get('article')}, khoản {c.get('clause')}, "
            f"điểm {c.get('point')}. {c.get('title')}:\n{c.get('verbatim_text')}"
        )
    hint = ""
    if legal_result.get("state") in ("answer", "need_clarification"):
        hint = (
            f"\n\nGỢI Ý TỪ BỘ QUY TẮC: state={legal_result.get('state')}; "
            f"conclusion={legal_result.get('conclusion')}; reason={legal_result.get('reason')}; "
            f"clarifying_question={legal_result.get('clarifying_question')}; "
            f"so_sánh={legal_result.get('comparison_by_version')}"
        )
    return (
        f"Tình huống: {situation}\nCâu hỏi: {question}\n\n"
        f"MÃ ĐƯỢC PHÉP: {list(ids)}\n\nTRÍCH ĐOẠN:\n" + "\n\n".join(blocks) + hint
    )


def judge(*, situation: str, question: str, legal_result: Dict[str, Any], ids: List[str],
          corpus: Any, llm_client: Any) -> Dict[str, Any]:
    """One model call plus at most one repair call when a citation or article number is unsupported."""
    prompt = _prompt(situation, question, ids, corpus, legal_result)
    problem = None
    for attempt in (1, 2):
        out = llm_client.generate_json(
            system_instruction=JUDGE_INSTRUCTION,
            user_prompt=prompt if problem is None else f"{prompt}\n\nBản trước bị loại vì: {problem}. Viết lại.",
            schema=JUDGE_SCHEMA,
            temperature=0.0,
        )
        text = str(out.get("answer_text") or "").strip()
        state = out.get("state")
        check = verify_citations(text, ids)
        bad_articles = [] if state == "no_evidence" else unsupported_articles(
            text, ids, corpus, f"{situation} {question}")
        problems = []
        if not text or state not in ("answer", "need_clarification", "no_evidence"):
            problems.append("thiếu state hoặc answer_text")
        if check["invalid_cited_ids"]:
            problems.append(f"mã không được phép {check['invalid_cited_ids']}")
        if state == "answer" and not check["valid_cited_ids"]:
            problems.append("câu trả lời không trích mã nào")
        if bad_articles:
            problems.append(f"nêu Điều {bad_articles} không có trong trích đoạn")
        # asked once only: an unaccented answer is still better than dropping to the rule template
        if attempt == 1 and len(text) > 40 and text.isascii():
            problems.append("answer_text phải viết tiếng Việt có dấu")
        if not problems:
            break
        problem = "; ".join(problems)
    else:
        raise LLMServiceError(f"Judge output rejected twice: {problem}")

    cited = [] if state == "no_evidence" else check["valid_cited_ids"]
    return {
        "state": state,
        "conclusion": NO_EVIDENCE_CONCLUSION if state == "no_evidence" else text.split("\n")[0],
        "answer_text": text,
        "clarifying_question": out.get("clarifying_question") if state == "need_clarification" else None,
        "citations": [corpus.format_citation(cid) for cid in cited],
        "cited_ids": cited,
        "citation_check": check,
        "final_citation_check": check,
        "synthesis_source": "llm_judge" if problem is None else "llm_judge_repaired",
        "model": getattr(llm_client, "model", None),
        "error": problem,
    }
