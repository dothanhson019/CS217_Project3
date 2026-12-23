```mermaid
flowchart TD
    A["Input case<br/>case_id, situation, question"] --> B["corpus.py<br/>Nạp config + dữ liệu pháp lý<br/>clauses/sources/versions/comparison"]
    B --> V["retriever.py validate_index()<br/>đối chiếu SHA/count/order/BM25/embeddings<br/>từ chối chỉ mục cũ trước truy xuất"]
    V --> C["router.py<br/>Gemini structured JSON (không đưa case_id vào prompt)<br/>trích intent + facts + requested_purposes"]
    C -->|"fallback nếu LLM lỗi"| C2["rule_based_route()<br/>heuristic tiếng Việt"]
    C --> D["Chuẩn hóa payload (giữ null khi chưa biết)<br/>contracts/io_schema.md"]
    C2 --> D

    D --> P{"intent=transition và<br/>issued_at_transition chưa biết?"}
    P -->|"có"| Q["Pipeline trả need_clarification<br/>missing_facts=[issued_at_transition]"]
    P -->|"không"| E["legal/service.py resolve_case() (S04)<br/>version/transition rules + trace"]
    E --> F["retriever.py retrieve_for_legal_result()<br/>hybrid E5 + BM25, lọc theo applicable_versions,<br/>pin evidence_ids của S04"]
    Q --> F
    F --> I["synthesize_answer()"]

    I --> G{"state"}
    G -->|"no_evidence"| G1["guard cố định:<br/>'Không biết / Không có dữ liệu', citations=[]"]
    G -->|"error"| G2["error passthrough<br/>error_type"]
    G -->|"need_clarification"| G3["giữ phần đã xác định +<br/>missing_facts / clarifying_question"]
    G -->|"answer"| G4["LLM grounded hoặc template"]

    G1 --> J["verify_citations()<br/>tách nhóm [A, B], kiểm từng ID,<br/>cờ missing_citations"]
    G2 --> K["Final output<br/>contract fields + answer_text<br/>+ citations + retrieved_clauses + rag_trace"]
    G3 --> J
    G4 --> J
    J -->|"ID sai hoặc thiếu trích dẫn"| T["template fallback"]
    J --> K
    T --> K
```
