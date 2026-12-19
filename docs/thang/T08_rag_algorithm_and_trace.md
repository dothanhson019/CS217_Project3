# T08 — Sơ đồ RAG, thuật giải và ví dụ có vết

**Ngày:** 2026-12-19  
**Người phụ trách:** Phan Vũ Quốc Thắng (`rag/`, `docs/thang/`)  
**Mục tiêu T08 (kế hoạch):** Giao sơ đồ RAG và vết minh họa (18/12), đồng thời chuẩn bị biên bản thử bản chạy trên máy thứ hai khi nhận gói V08 của Việt (22/12).  
**Đầu vào đã có:** T05 (pipeline đã khóa), T06 (pilot test), `evaluation/results/pilot12_rag_out.jsonl` (12 pilot, chạy live Gemini + hybrid index).

## 1. Phạm vi hoàn thành trong tài liệu này

- **Hoàn thành ngay (T08-A, nội dung cho báo cáo):** sơ đồ kiến trúc RAG, mô tả thuật giải end-to-end, ví dụ có vết từ log chạy thật.
- **Chuẩn bị sẵn (T08-B):** mẫu biên bản thử máy thứ hai; phần *thực thi* bị chặn vì chưa có gói V08 (Việt).

## 2. Sơ đồ kiến trúc RAG (T05)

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


## 3. Thuật giải end-to-end

### 3.1. Dữ liệu và chỉ mục (T01/T03)
- `rag/corpus.py` nạp cấu hình (`rag/configs/default.json`), dữ liệu pháp lý (`data/legal/clauses.jsonl`, `sources.json`, `versions.json`, `comparison.jsonl`), tính SHA-256 corpus để kiểm tra tái lập.
- `rag/index.py` dựng chỉ mục hybrid:
  - Dense embedding: `intfloat/multilingual-e5-small` (query/passage prefix, mean pooling + L2 norm).
  - Lexical: BM25 tiếng Việt (có biến thể bỏ dấu để tăng recall).
  - Trọng số mặc định: dense `0.65`, lexical `0.35`.
- `rag/retriever.py` nạp index, tính điểm hợp nhất, lọc theo `version_id`, và hỗ trợ pin `evidence_ids` (dùng cho ca chuyển tiếp).

### 3.2. Phân loại và trích xuất (T02)
- `rag/router.py` gọi Gemini (`rag/llm.py`) với JSON schema có cấu trúc để trích: `intent`, `facts`, `requested_purposes`, `legal_version_id/legal_as_of` (khi có), và lý do ngắn.
- Intent hỗ trợ: `transition`, `registration`, `certificate`, `compare`, `limit`, `sanction`.
- Nếu LLM lỗi/không hợp lệ: fallback `rule_based_route()` (heuristic tiếng Việt) để không chặn pipeline.
- Dữ liệu đầu vào pipeline chỉ dùng `case_id`, `situation`, `question` (không dùng `expected/review`).

### 3.3. Suy diễn pháp lý có căn cứ (S04, T05)
- `LegalRAGPipeline` gửi payload đã chuẩn hóa vào `legal.service.resolve_case(...)`.
- S04 quyết định `state` (`answer` / `need_clarification` / `no_evidence` / `error`), `applicable_versions`, `evidence_ids`, `missing_facts`, `clarifying_question`, và `trace`.
- Với ca chuyển tiếp, quy tắc chọn luật theo mục đích (`procedure`/`authority`) và giữ căn cứ chuyển tiếp được pin trong `evidence_ids`.

### 3.4. Truy xuất điều khoản (T03/T05)
- Truy xuất theo mục đích (`procedure`, `authority`, hoặc hợp nhất) dựa trên `applicable_versions` và câu hỏi/situation.
- Lọc ứng viên theo phiên bản áp dụng; luôn giữ các điều khoản evidence đã pin.
- Kết quả trả về top-k hit gồm `clause_id`, điểm dense/lexical/fused, `version_id`, trích văn, và metadata trích dẫn (`source_id`, số hiệu văn bản, URL/PDF path/page).

### 3.5. Tổng hợp câu trả lời và kiểm soát an toàn (T04/T05)
- `rag/answer.py` sinh `answer_text`:
  - Nếu S04 `no_evidence`: trả lời xác định “Không biết / Không có dữ liệu” + lý do, `citations=[]` (guard chống bịa).
  - Nếu S04 `need_clarification`: giữ trạng thái hỏi làm rõ, nêu dữ kiện thiếu/câu hỏi làm rõ, chỉ dẫn chứng cho phần đã xác định.
  - Nếu có căn cứ: tổng hợp tiếng Việt có trích dẫn `[clause_id]` (LLM hoặc template fallback).
- `verify_citations()` kiểm tra mọi `[clause_id]` trong câu trả lời nằm trong tập evidence/hit được phép; kết quả ghi vào `rag_trace.synthesis.citation_check`.
- Output cuối giữ đủ trường contract và bổ sung `answer_text`, `citations`, `retrieved_clauses`, `rag_trace` (config/index/corpus SHA-256, router, retrieval_by_purpose, synthesis, latency).

## 4. Ví dụ có vết (từ log chạy thật)

Nguồn: `evaluation/results/pilot12_rag_out.jsonl` (chạy live với `gemini-3.5-flash-lite`, index hybrid `idx-s05-v1.0`).

### 4.1. PILOT-08 — Chuyển tiếp, cần làm rõ (`need_clarification`)

**Đầu vào (chỉ dùng 3 trường):**
- `case_id`: `PILOT-08`
- `situation`: “Hồ sơ xin cấp Giấy chứng nhận lần đầu cho nhà đất của tôi đã được Bộ phận Tiếp nhận và Trả kết quả quận tiếp nhận. Phiếu hẹn ghi ngày trả kết quả là 03/07/2024. Đến đầu tháng 10/2024, nhà đất của tôi vẫn chưa được cấp Giấy chứng nhận.”
- `question`: “Hồ sơ của tôi được giải quyết thủ tục theo luật nào và thẩm quyền cấp Giấy chứng nhận được xác định theo luật nào?”

**Bước 1 — Router (LLM):**
- `intent=transition`, `requested_purposes=[procedure, authority]`
- Facts trích được: `accepted_before_transition=true`, `promised_result_on=2024-07-03`, `transition_date=2024-08-01`, `issued_at_transition=false`, `application_type=certificate_issuance`, `accepted_by_competent_authority_on=null`, `requests_law_2024=null`

**Bước 2 — S04 (`resolve_case`) trả về:**
- `state=need_clarification`
- `applicable_versions={procedure: null, authority: "V-L24-2024-08-01"}`
- `evidence_ids=["L43_2024-D1-K2", "L24-D256-K2"]`
- `missing_facts=["requests_law_2024"]`
- `clarifying_question="Người sử dụng đất có đề nghị giải quyết hồ sơ theo Luật Đất đai 2024 hay không?"`

**Vết S04 (`trace`):**

| step_id | fact_fields | evidence_ids | applicable_versions | Kết quả tóm tắt |
|---|---|---|---|---|
| `check_effective_date` | `transition_date` | `L43_2024-D1-K2` | proc=null, auth=null | Mốc 2024-08-01 khớp hiệu lực chung Luật 31/2024/QH15 (theo khoản hiệu lực đã sửa đổi). |
| `check_transition_conditions` | ngày tiếp nhận/mốc/trạng thái cấp GCN/loại hồ sơ/quan hệ trước mốc/ngày hẹn | `L24-D256-K2` | proc=null, auth=null | Hồ sơ tiếp nhận trước 01/08/2024 và chưa cấp GCN tại mốc; ngày tiếp nhận cụ thể chưa xác định; 03/07/2024 là ngày hẹn trả kết quả. |
| `select_authority` | `[]` | `L24-D256-K2` | proc=null, **auth=V-L24-2024-08-01** | Cả hai nhánh đều cho cùng luật điều chỉnh thẩm quyền cấp GCN (Luật 2024). |
| `select_procedure` | `requests_law_2024` | `L24-D256-K2` | proc=null, auth=null | Cần biết người sử dụng đất có đề nghị áp dụng Luật 2024 hay không để chốt luật điều chỉnh thủ tục. |

**Bước 3 — Truy xuất (hybrid, có pin evidence):**
- `retrieval_by_purpose.authority = ["L43_2024-D1-K2", "L24-D256-K2", "L24-D138-K1", "L24-D138-K2", "L24-D137-K1-d"]`
- Top hits (rút gọn):

| clause_id | score | dense | lexical | pinned | version |
|---|---:|---:|---:|:---:|---|
| `L43_2024-D1-K2` | 0.6079 | 0.8873 | 28.8583 | true | `V-L43-2024-08-01` |
| `L24-D256-K2` | 1.0000 | 0.9124 | 52.6054 | true | `V-L24-2024-08-01` |
| `L24-D138-K1` | 0.6050 | 0.8869 | 28.9565 | false | `V-L24-2024-08-01` |
| `L24-D138-K2` | 0.5865 | 0.8830 | 31.4647 | false | `V-L24-2024-08-01` |
| `L24-D137-K1-d` | 0.5848 | 0.8859 | 27.3923 | false | `V-L24-2024-08-01` |

**Bước 4 — Tổng hợp + kiểm trích dẫn:**
- `synthesis.source=llm`, `citation_check.all_valid=true`, `valid_cited_ids=["L24-D256-K2"]`
- Kết luận cuối: xác định được **thẩm quyền** theo Luật 2024, nhưng **chưa chốt thủ tục** vì thiếu `requests_law_2024` (đúng hành vi “hỏi thêm khi thiếu dữ kiện quyết định”).

**Trích câu trả lời cuối (rút gọn):**
> Dựa trên các quy định pháp luật hiện hành, thẩm quyền cấp Giấy chứng nhận... theo Luật Đất đai số 31/2024/QH15 [L24-D256-K2]. ... cần làm rõ: Người sử dụng đất có đề nghị giải quyết hồ sơ theo Luật Đất đai 2024 hay không [L24-D256-K2]?

### 4.2. PILOT-12 — Ngoài phạm vi kho căn cứ (`no_evidence`)

**Đầu vào:** hỏi điểm/khoản/điều xử phạt cho hành vi chuyển mục đích 104,5 m² đất trồng lúa trái phép (biên bản 21/08/2025).

**Kết quả:**
- `state=no_evidence`
- `conclusion="Không biết / Không có dữ liệu"`
- `reason`: nhánh xử phạt S04 hiện bao phủ trường hợp không đăng ký biến động sau tặng cho/chuyển nhượng đối với đất đã có GCN; vụ việc hỏi không nằm trong phạm vi căn cứ đã nạp.
- `evidence_ids=[]`, `citations=[]`
- Retrieval vẫn trả về các điều khoản gần ngữ nghĩa (`ND123_2024-D16-K2`, `L24-D176-K1-b`, ...), nhưng pipeline **không dùng chúng để bịa kết luận**; `synthesis.source=deterministic_guard`.

**Ý nghĩa:** minh họa guard “thiếu căn cứ -> từ chối trả lời bừa”, đúng yêu cầu phân biệt trả lời / hỏi thêm / thiếu căn cứ.

## 5. Lệnh tái hiện (local)

```powershell
# 1) Kiểm thử RAG
python -B -m unittest discover -s rag/tests -p "test_*.py" -v

# 2) Kiểm thử pháp lý S04 (phụ thuộc)
python -B -m unittest discover -s legal/tests -p "test_*.py" -v

# 3) Dựng lại chỉ mục hybrid (mặc định)
python -m rag.index --config rag/configs/default.json --output-dir rag/index_store

# 3b) Dựng chỉ mục lexical-only (offline/nhanh)
python -m rag.index --config rag/configs/default.json --output-dir rag/index_store --lexical-only

# 4) Chạy một ca (CLI)
python -m rag.pipeline --case-id PILOT-08 --situation "..." --question "..."

# 5) Chạy batch pilot12
python -m rag.pipeline --jsonl data/cases/batches/son/pilot12.jsonl --output evaluation/results/pilot12_rag_out.jsonl

# 5b) Batch pilot12 không gọi LLM (deterministic)
python -m rag.pipeline --jsonl data/cases/batches/son/pilot12.jsonl --output evaluation/results/pilot12_rag_out.jsonl --no-llm --lexical-only
```

Ghi chú môi trường: cần Python 3.12+ và các gói trong code (`google-genai`, `httpx2`, `transformers`, `torch`, `numpy`, `python-dotenv`). Mặc định Gemini lấy từ `.env` (`GEMINI_API_KEY`, `GEMINI_MODEL`).

## 6. Hạn chế đã biết (để ghi vào báo cáo/Q&A)

- Corpus hiện có 15 điều khoản đã rà (`data/legal/clauses.jsonl`), đủ cho pilot đã khóa nhưng chưa phải độ phủ đầy đủ cho toàn bộ 100 ca.
- `PILOT-11`: nếu thiếu `sanction_decision_on` trong raw situation/question, hệ thống đúng ra `need_clarification` (không tự bịa ngày xử phạt).
- `PILOT-12`: truy xuất semantic vẫn có thể trả về điều khoản gần nghĩa, nhưng lớp guard + S04 chặn kết luận sai căn cứ.
- Kết quả live LLM phụ thuộc model/API key/network; cần ghi `config_version`, `index_version`, `corpus_sha256`, model trong log khi benchmark.

## 7. T08-B — Mẫu biên bản thử máy thứ hai (chờ gói V08 của Việt)

*Trạng thái:* chưa thực thi (blocked bởi V08 package). Điền mẫu này khi nhận gói.

| Mục | Giá trị |
|---|---|
| Ngày thử |  |
| Người thử | Phan Vũ Quốc Thắng |
| Máy/OS |  |
| Python version |  |
| Commit SHA / bản gói |  |
| Nguồn gói (đường dẫn/PR/tag) |  |
| Bước cài đặt (theo README) |  |
| Lệnh build/load index |  |
| Lệnh chạy ca mẫu |  |
| Ca mẫu (case_id) |  |
| Kết quả chạy | PASS / FAIL |
| Nguồn/citation có mở được không |  |
| Log/ảnh chụp |  |
| Lỗi gặp phải |  |
| Cách xử lý / owner |  |

**Tiêu chí đạt (theo plan T08):** chạy được ca mẫu từ gói và mở được nguồn.
