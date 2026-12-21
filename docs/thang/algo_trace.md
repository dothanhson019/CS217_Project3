```mermaid
flowchart TD
    A["Input case<br/>case_id, situation, question"] --> B["corpus.py<br/>Nạp config + dữ liệu pháp lý<br/>clauses/sources/versions/comparison"]
    B --> C["router.py<br/>Gemini structured JSON<br/>trích intent + facts + requested_purposes"]
    C -->|"fallback nếu LLM lỗi"| C2["rule_based_route()<br/>heuristic tiếng Việt"]
    C --> D["Chuẩn hóa payload<br/>contracts/io_schema.md"]
    C2 --> D

    D --> E["legal/service.py<br/>resolve_case() (S04)<br/>version/transition rules + trace"]
    E --> F{"S04 state"}

    F -->|"need_clarification / no_evidence"| G["answer.py guard<br/>không bịa căn cứ<br/>không bịa dữ kiện thiếu"]
    F -->|"answer / có evidence"| H["retriever.py + index.py<br/>Hybrid retrieval<br/>E5 dense + Vietnamese BM25"]

    H --> H1["Lọc ứng viên còn lại<br/>theo applicable_versions"]
    H --> H2["Pin evidence_ids của S04<br/>(luôn giữ, kể cả khác version)"]
    H1 --> H3["Xếp hạng + gộp<br/>pinned + top-k hits + citation metadata"]
    H2 --> H3

    G --> I["synthesize_answer()<br/>LLM grounded hoặc template"]
    H3 --> I
    E --> I

    I --> J["verify_citations()<br/>chỉ chấp nhận clause_id trong tập evidence cho phép"]
    J --> K["Final output<br/>contract fields + answer_text<br/>+ citations + retrieved_clauses + rag_trace"]
```
