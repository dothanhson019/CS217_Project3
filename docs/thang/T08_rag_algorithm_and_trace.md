# T08 — Sơ đồ RAG, thuật giải và ví dụ có vết

**Ngày:** 2026-12-19 (cập nhật 2026-12-23 cho B4B, 55 điều khoản; lượt xác nhận cuối tại `533c024`)
**Người phụ trách:** Phan Vũ Quốc Thắng (`rag/`, `docs/thang/`)  
**Mục tiêu T08 (kế hoạch):** Giao sơ đồ RAG và vết minh họa (18/12), đồng thời chuẩn bị biên bản thử bản chạy trên máy thứ hai khi nhận gói V08 của Việt (22/12).  
**Đầu vào đã có:** T05 (pipeline đã khóa), T06 (pilot test), chạy xác nhận 2026-12-23 trên kho 55 điều khoản (`dd59a7…877a6d`, nhánh `thang/b4b-integration` commit `533c02489cca7da275bd4b9384093dacd4c7150d`, gồm `532e9aa` sửa B01–B05 và `533c024` thêm guard ngày tiếp nhận chuyển tiếp): legal 176/176, RAG 47/47, B01–B05 10/10, lexical offline 12/12, hybrid + Gemini live 12/12 (Sơn đã xác nhận chốt); các ví dụ mục 4 vẫn lấy từ lần chạy 15 điều khoản 2026-12-19 (`evaluation/results/pilot12_rag_out.jsonl`) và được ghi rõ phiên bản. Tài liệu cập nhật sau lượt chạy, nên SHA tài liệu là commit riêng sau `533c024`.

## 1. Phạm vi hoàn thành trong tài liệu này

- **Hoàn thành ngay (T08-A, nội dung cho báo cáo):** sơ đồ kiến trúc RAG, mô tả thuật giải end-to-end, ví dụ có vết từ log chạy thật.
- **Chuẩn bị sẵn (T08-B):** mẫu biên bản thử máy thứ hai; phần *thực thi* bị chặn vì chưa có gói V08 (Việt).

## 2. Sơ đồ kiến trúc RAG (T05)

```mermaid
flowchart TD
    A["Input case<br/>case_id, situation, question"] --> B["corpus.py<br/>Nạp config + dữ liệu pháp lý"]
    B --> V["retriever.py validate_index()<br/>đối chiếu SHA/count/order/BM25/embeddings<br/>từ chối chỉ mục cũ trước truy xuất"]
    V --> C["router.py<br/>Gemini structured JSON (không đưa case_id vào prompt)<br/>intent + facts + requested_purposes"]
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

    G1 --> J["verify_citations()<br/>tách nhóm [A, B], kiểm từng ID,<br/>cờ missing_citations + required coverage"]
    G2 --> K["Final output<br/>contract fields + answer_text<br/>+ citations + retrieved_clauses + rag_trace"]
    G3 --> J
    G4 --> J
    J -->|"ID sai hoặc thiếu trích dẫn"| T["template fallback"]
    J --> K
    T --> K
```


## 3. Thuật giải end-to-end

### 3.1. Dữ liệu và chỉ mục (T01/T03)
- `rag/corpus.py` nạp cấu hình (`rag/configs/default.json`), dữ liệu pháp lý (`data/legal/clauses.jsonl`, `sources.json`, `versions.json`, `comparison.jsonl`), tính SHA-256 corpus để kiểm tra tái lập.
- `rag/index.py` dựng chỉ mục hybrid:
  - Dense embedding: `intfloat/multilingual-e5-small` (query/passage prefix, mean pooling + L2 norm).
  - Lexical: BM25 tiếng Việt (có biến thể bỏ dấu để tăng recall).
  - Trọng số mặc định: dense `0.65`, lexical `0.35`.
- `rag/retriever.py` nạp index và **kiểm tra trước truy xuất** (`validate_index`): `manifest.corpus_sha256`, `clause_count`, thứ tự và tính duy nhất của `clause_id` giữa corpus / manifest / records, `doc_count` của hai BM25, số hàng embedding; báo lỗi kèm đường dẫn, giá trị kỳ vọng/thực tế và lệnh dựng lại. Yêu cầu hybrid nhưng chỉ mục là lexical cũng bị từ chối (`--retrieval-backend lexical` để chọn lexical rõ ràng). `rag/index_store/` không còn đưa vào Git.
- B4B: corpus 55 điều khoản, SHA-256 `dd59a702dbff8548c07a39ff480e33f7a112857d839121a8b668d0d050877a6d`; chỉ mục phải dựng mới trong thư mục tạm/riêng.

### 3.2. Phân loại và trích xuất (T02)
- `rag/router.py` gọi Gemini (`rag/llm.py`) với JSON schema có cấu trúc để trích: `intent`, `facts`, `requested_purposes`, `legal_version_id/legal_as_of` (khi có), và lý do ngắn. `case_id` **không** được đưa vào prompt; mã ca chỉ ghép ở tầng điều phối.
- Intent hỗ trợ (B4B): `transition`, `registration`, `certificate`, `compare`, `limit`, `sanction`, `parcel_split_area`, `annual_land_use_plan`, `out_of_scope`.
- `sanction`: router tách `sanction_scope` (`classification` cho mốc quan sát vs `historical_enforcement` cho quyết định đã ban hành) từ đối tượng câu hỏi; ngày quyết định trong tình huống không tự đổi mục đích của câu hỏi xét tại mốc quan sát. “Với các mốc trên” chỉ là lời dẫn; “tại ngày”, “tính đến ngày”, “chỉ xét tại ngày” được nhận diện là mốc xét hành vi, còn câu hỏi về quyết định đã ban hành dùng `sanction_decision_on`; mệnh đề loại trừ quyết định được tôn trọng. Chỉ điền `sanction_decision_on` khi đề nêu ngày quyết định, không lấy từ metadata/hồ sơ đối chứng.
- `compare`: chỉ nhận diện khi câu hỏi thực sự yêu cầu đối chiếu hai luật (dấu hiệu so sánh rõ hoặc hỏi cả hai luật); kiểm tra chuyển tiếp trước compare để câu hỏi chuyển tiếp nhắc cả hai năm không bị ghim thành `compare`. Sau khi nhận JSON của LLM, nếu câu hỏi yêu cầu so sánh rõ mà LLM chọn nhánh một luật thì chuẩn hóa về `compare` với facts tương thích (bỏ `legal_version_id`/`legal_as_of`); có bước chặn ngược đưa câu một luật/chuyển tiếp bị gắn nhầm `compare` về mục đích thực tế. Trace `rag_trace.router` ghi `intent_original`, `intent_final`, `intent_normalization_reason`.
- Nếu LLM lỗi/không hợp lệ: fallback `rule_based_route()` (heuristic tiếng Việt) để không chặn pipeline; nguồn router được ghi trong `rag_trace.router.source` (`llm`, `rule_based`, `rule_fallback`).
- `certificate`: chỉ giữ `stable_use_start_on` khi đề nêu ngày bắt đầu sử dụng ổn định cụ thể; nếu chỉ có “trước năm N” thì giữ `stable_use_started_before_year=N` và để `stable_use_start_on=null`, không tự suy ra `YYYY-01-01`; không lấy ngày lập hồ sơ/xác nhận/hiệu lực/so sánh làm ngày bắt đầu. Bản `532e9aa` tách ranh giới câu/vế (`[.;!?\n]+` và `,`), hỗ trợ thể bị động cho sự kiện không phải bắt đầu sử dụng (`hồ sơ được lập`, `đơn được nộp`, ...), bỏ qua mệnh đề giả định/so sánh nhóm (`có thuộc nhóm`, `nếu`, ...), và hỗ trợ dạng `sử dụng đất ổn định ngày...` (B01–B05 đạt `10/10` trên cả đường luật và LLM). Giữ cả ngày cụ thể và giới hạn năm khi đề nêu cả hai (kể cả mâu thuẫn để S04 tự bắt `invalid_input`, kể cả mệnh đề giới hạn ngắn sau dấu phẩy); “khoảng năm”, “sau năm”, “trước ngày” không bị quy thành “trước năm N”. Các sửa facts sau router LLM được ghi vào `rag_trace.router.fact_normalization` (field/action/source/reason).
- `transition`: bản `533c024` dùng chung kiểm tra ngày tiếp nhận tường minh (`(?:tiếp\s+)?nhận\s*(?:hồ\s*sơ\s*)?(?:vào\s*)?ngày\s*\d`) cho cả đường luật và chuẩn hóa LLM; nếu LLM chép `promised_result_on` vào `accepted_by_competent_authority_on` khi đề không nêu ngày tiếp nhận thực tế thì đặt `accepted_by_competent_authority_on=null`, ghi vết `cleared_promised_date_as_accepted` trong `fact_normalization` và giữ `accepted_before_transition=true` khi đủ điều kiện.
- Dữ liệu đầu vào pipeline chỉ dùng `case_id`, `situation`, `question` (không dùng `expected/review`).

### 3.3. Suy diễn pháp lý có căn cứ (S04, T05)
- `LegalRAGPipeline` gửi payload đã chuẩn hóa vào `legal.service.resolve_case(...)`.
- S04 quyết định `state` (`answer` / `need_clarification` / `no_evidence` / `error`), `applicable_versions`, `evidence_ids`, `missing_facts`, `clarifying_question`, và `trace`.
- Với ca chuyển tiếp, quy tắc chọn luật theo mục đích (`procedure`/`authority`) và giữ căn cứ chuyển tiếp được pin trong `evidence_ids`.
- Nếu router không xác định được `issued_at_transition` (giữ `null`, không ép `False`), pipeline trả `need_clarification` với `missing_facts=["issued_at_transition"]` trước khi gọi S04.

### 3.4. Truy xuất điều khoản (T03/T05)
- Truy xuất theo mục đích (`procedure`, `authority`, hoặc hợp nhất) dựa trên `applicable_versions` và câu hỏi/situation; pipeline vẫn truy xuất trước bước tổng hợp cho cả ca `need_clarification`/`no_evidence` để ghi log chẩn đoán T07.
- Lọc ứng viên theo phiên bản áp dụng; luôn giữ các điều khoản evidence đã pin; ID pin thiếu trong chỉ mục gây lỗi rõ ràng thay vì bỏ qua.
- Kết quả trả về top-k hit gồm `clause_id`, điểm dense/lexical/fused, `version_id`, trích văn, và metadata trích dẫn (`source_id`, số hiệu văn bản, URL/PDF path/page).

### 3.5. Tổng hợp câu trả lời và kiểm soát an toàn (T04/T05)
- `rag/answer.py` sinh `answer_text`:
  - Nếu S04 `no_evidence`: trả lời xác định “Không biết / Không có dữ liệu” + lý do, `citations=[]` (guard chống bịa).
  - Nếu S04 `need_clarification`: giữ trạng thái hỏi làm rõ, nêu dữ kiện thiếu/câu hỏi làm rõ, chỉ dẫn chứng cho phần đã xác định.
  - Nếu S04 `error`: passthrough `error_type`/lý do, không gọi LLM tổng hợp.
  - Nếu có căn cứ: tổng hợp tiếng Việt có trích dẫn `[clause_id]` (LLM hoặc template fallback).
- `verify_citations()` tách cả cụm nhóm `[A, B]` thành từng ID, kiểm từng ID thuộc đúng danh sách `citations` đã đưa vào prompt (không dùng ID truy xuất ngoài danh sách hiển thị), đánh cờ `missing_citations`, và kiểm riêng độ phủ `required_cited_ids`/`missing_required_ids` so với `evidence_ids` của S04. Allowlist không bao giờ được mở rộng từ top-k hay ID truy xuất thêm. LLM trả lời thiếu trích dẫn, có ID sai, hoặc thiếu căn cứ bắt buộc đều rơi về template đã kiểm chứng (`template_fallback_invalid_citation` hoặc `template_fallback_incomplete_citations`). `citation_check` là kiểm tra trên bản nháp LLM, `final_citation_check` là kiểm tra lại trên `answer_text` cuối sau fallback; cả hai ghi trong `rag_trace.synthesis`.
- Output cuối giữ đủ trường contract và bổ sung `answer_text`, `citations`, `retrieved_clauses`, `rag_trace` (config/index/corpus SHA-256, router, retrieval_by_purpose, synthesis, latency).

## 4. Ví dụ có vết (từ log chạy thật)

Nguồn: `evaluation/results/pilot12_rag_out.jsonl` (lần chạy 2026-12-19 trên kho 15 điều khoản, live `gemini-3.5-flash-lite`, index hybrid `idx-s05-v1.0`). Kết quả xác nhận B4B trên kho 55 điều khoản (commit `533c02489cca7da275bd4b9384093dacd4c7150d`) được ghi riêng ở `T06_pilot_retrieval_report.md` mục 5: legal 176/176, RAG 47/47, B01–B05 10/10, lexical 12/12, hybrid + Gemini live 12/12 (PILOT-04 giữ giới hạn `trước năm 1982` và `stable_use_start_on=null`; PILOT-08 xóa ngày hẹn bị chép nhầm vào ngày tiếp nhận qua guard `cleared_promised_date_as_accepted` và trích đủ `L43_2024-D1-K2` cùng `L24-D256-K2`), `PILOT-11` trả `answer` theo `sanction_scope="classification"`. Các ví dụ dưới đây giữ nguyên để đối chiếu lịch sử, không thay bằng số liệu 55 điều khoản.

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
# 1) Kiểm thử RAG (47/47: 44 cũ + B01–B05 5×2 + 4 đối chứng mock + guard PILOT-08)
python -B -m unittest discover -s rag/tests -p "test_*.py" -v

# 2) Kiểm thử pháp lý S04 (176/176; cần bản sửa strftime trên Windows trong legal/transition_rules.py:27)
python -B -m unittest discover -s legal/tests -p "test_*.py" -v

# 3) Dựng chỉ mục mới trong thư mục tạm ngoài repo (B4B 55 điều khoản)
$run = Join-Path $env:TEMP ('CS217-T05-' + [guid]::NewGuid().ToString('N'))
python -B -m rag.index --config rag/configs/default.json --output-dir (Join-Path $run 'hybrid')

# 3b) Chỉ mục lexical-only (offline/nhanh)
python -B -m rag.index --config rag/configs/default.json --output-dir (Join-Path $run 'lexical') --lexical-only

# 4) Chạy một ca (CLI)
python -B -m rag.pipeline --config rag/configs/default.json --index-dir (Join-Path $run 'hybrid') --case-id PILOT-08 --situation "..." --question "..."

# 5) Chạy batch pilot12 (hybrid + LLM)
python -B -m rag.pipeline --config rag/configs/default.json --index-dir (Join-Path $run 'hybrid') --jsonl data/cases/batches/son/pilot12.jsonl --output (Join-Path $run 'pilot-hybrid.jsonl')

# 5b) Batch pilot12 không gọi LLM (deterministic, lexical)
python -B -m rag.pipeline --config rag/configs/default.json --index-dir (Join-Path $run 'lexical') --lexical-only --no-llm --jsonl data/cases/batches/son/pilot12.jsonl --output (Join-Path $run 'pilot-lexical.jsonl')
```

Ghi chú: `--lexical-only` (hoặc `--retrieval-backend lexical`) phải được truyền rõ khi dùng chỉ mục lexical; mặc định config yêu cầu hybrid và `validate_index` sẽ từ chối chỉ mục cũ (15 điều khoản), yêu cầu hybrid với chỉ mục lexical, hoặc yêu cầu lexical tường minh với chỉ mục hybrid.

Ghi chú môi trường: cần Python 3.12+ và các gói trong code (`google-genai`, `httpx2`, `transformers`, `torch`, `numpy`, `python-dotenv`). Mặc định Gemini lấy từ `.env` (`GEMINI_API_KEY`, `GEMINI_MODEL`).

## 6. Hạn chế đã biết (để ghi vào báo cáo/Q&A)

- Corpus B4B hiện có 55 điều khoản đã rà (`data/legal/clauses.jsonl`), SHA-256 `dd59a7…877a6d`; chưa phải độ phủ đầy đủ cho toàn bộ 100 ca (PILOT-12 vẫn ngoài phạm vi kho).
- `PILOT-11`: theo hợp đồng B4B, router tách `sanction_scope`; đề gốc (mốc quan sát) trả `answer` với `select_sanction_at_observation`. Khi hỏi về quyết định đã ban hành mà thiếu ngày, S04 hỏi `sanction_decision_on`; khi chưa rõ mục đích, hỏi `sanction_scope`.
- `PILOT-12`: truy xuất semantic vẫn có thể trả về điều khoản gần nghĩa, nhưng lớp guard + S04 chặn kết luận sai căn cứ; `L24-D121-K1-b` và `ND123_2024-D8-K2-a` không có trong kho 55 điều khoản.
- Chuỗi chuyển tiếp có thể yêu cầu `issued_at_transition` là Boolean; router giữ `null` khi đề không nói và pipeline trả `need_clarification` thay vì suy diễn.
- Kết quả live LLM phụ thuộc model/API key/network; cần ghi `config_version`, `index_version`, `corpus_sha256`, model, commit và lượt fallback trong log khi benchmark. Lượt `162838b` từng có `PILOT-04` bị LLM trích đồng thời `stable_use_start_on="1982-01-01"` và `stable_use_started_before_year=1982` dẫn tới S04 `invalid_input`; log cũ giữ nguyên 11/12. Lượt `44e5a9e` đã thêm chuẩn hóa facts và kiểm độ phủ căn cứ (RAG 44/44). Lượt `533c024` (gồm `532e9aa`) bổ sung gắn mốc theo mệnh đề sự kiện cho B01–B05 (`10/10`) và guard chặn chép ngày hẹn sang ngày tiếp nhận cho `PILOT-08`; kết quả legal 176/176, RAG 47/47, lexical 12/12 và hybrid + Gemini live 12/12 (đã được Sơn xác nhận).
- **Giới hạn một hồ sơ mỗi tình huống:** phạm vi hiện tại xử lý **một hồ sơ trong mỗi tình huống**. Trường hợp một câu chứa nhiều hồ sơ hoặc nhiều ngày khác nhau thì router vẫn có thể gắn nhầm mốc; chưa mở rộng thêm nhánh nghiệp vụ này ở bản hiện tại.

## 7. T08-B — Biên bản thử máy thứ hai (`viet/b4b-dev30`)

*Trạng thái:* **ĐÃ THỰC THI — PASS** (chạy độc lập trên bản clone `viet/b4b-dev30` @ `9d4037d`, ngày 2026-12-24).

| Mục | Giá trị |
|---|---|
| Ngày thử | 2026-12-24 |
| Người thử | Phan Vũ Quốc Thắng |
| Máy/OS | Windows (PowerShell 5.1) |
| Python version | Python 3.12.5 (`python` CLI) |
| Commit SHA / bản gói | `9d4037dfc48c81520480deaea50654c6af33a0f4` (2 commit sau `8d56762`; đã gồm `main` `bf1f0fd`) |
| Nguồn gói (đường dẫn/PR/tag) | Nhánh `viet/b4b-dev30` (`evaluation/README_DEV30.md`, clone riêng ngoài repo gốc) |
| Bước cài đặt (theo README) | Dùng môi trường Python 3.12 sẵn có; nạp `GEMINI_API_KEY` từ `.env` (không copy vào clone/Git); `GEMINI_MODEL=gemini-3.5-flash-lite` |
| Lệnh build/load index | `python -B -X utf8 -m rag.index --config rag/configs/default.json --output-dir $hyb` (kho 55 đoạn `dd59a702…`, `idx-s05-v1.0`, `intfloat/multilingual-e5-small` dim=384; `embeddings.npy` khớp chính xác `0570CE1762C9C46B1FAA9FA98BB894EC82B11D51E50E42F614D01D462DCD160C`) |
| Lệnh chạy ca mẫu | `python -B -X utf8 -m demo.app --index-dir $hyb --live --check --output $run/demo-hybrid.json` và `python -B -X utf8 -m evaluation.run_pilots --cases evaluation/dev30-input.jsonl --systems basic_rag full --index-dir $hyb --code-revision $sha --output $run/dev-r-h.jsonl` |
| Ca mẫu (case_id) | Demo: `DEMO-CHUYEN-TIEP`, `PILOT-04`, `PILOT-12`; Dev30: `PILOT-01..12` + `VIET-DEV-01..18` (R và H, 60 lượt) |
| Kết quả chạy | **PASS** — test: legal `176/176`, rag `47/47`, evaluation `5/5`; demo offline & live `3/3 PASS`; dev30 R/H: `60 lượt, 0 lỗi, 1 fallback` (`exit 0`, 85 lượt gọi mô hình); `full`: `answer=16`, `need_clarification=9`, `no_evidence=5`, `bad_cites=[]` |
| Nguồn/citation có mở được không | Có — toàn bộ 30/30 ca `full` đạt `final_citation_check.all_valid=true`, `missing_required_ids=[]`; `PILOT-12` trả `citations=[]` |
| Log/ảnh chụp | Thư mục tạm `CS217-V30-4ace090232224cbe8c1fdfc3d17ad432`: `hybrid/manifest.json` (`809B8C83…`), `demo-hybrid.json` (`9AEBE894…`), `dev-r-h.jsonl` (`27D210CA…`) |
| Lỗi gặp phải | Không có lỗi thực thi. Ghi nhận T07: (1) router normalization tự chặn 2 lỗi Gemini live (`PILOT-08`: `cleared_promised_date_as_accepted`; `VIET-DEV-10`: `removed_unsourced_year_bound`); (2) `VIET-DEV-18` rơi `template_fallback_invalid_citation` do Gemini bọc tên trường thiếu trong ngoặc vuông (`[has_certificate]`, `[transfer_on]`, `[unregistered_through_on]`, `[sanction_decision_on]`) |
| Cách xử lý / owner | Guard hiện tại đã chặn an toàn (`final_citation_check` hợp lệ 30/30); Thắng ghi nhận cho báo cáo T07, Việt đối chiếu log hai máy và khóa đánh giá V05 |

**Tiêu chí đạt (theo plan T08):** Đạt — chạy được demo và 30 ca dev từ nhánh đóng gói, index khớp `embeddings.npy`, citation hợp lệ 30/30.
