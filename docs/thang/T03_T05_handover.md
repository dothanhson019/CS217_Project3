# T03 & T05 Handover Guide — Grounded Legal RAG (`rag/`)

**Owner:** Phan Vũ Quốc Thắng  
**Config Version:** `rag-config-v1.0` ([rag/configs/default.json](../../rag/configs/default.json))  
**Index Version:** `idx-s05-v1.0`  
**Corpus:** `data/legal/clauses.jsonl` (55 verified clauses, SHA-256: `dd59a702dbff8548c07a39ff480e33f7a112857d839121a8b668d0d050877a6d`)
**Default LLM (LLM A):** `gemini-3.5-flash-lite` via `google-genai` Interactions API (configurable via `GEMINI_MODEL` / `GEMINI_API_KEY` in `.env`, 120s timeout, IPv4-bound `httpx2` transport)  
**Default Embedding Model:** `intfloat/multilingual-e5-small` (hybrid fusion: `0.65` dense cosine + `0.35` Vietnamese BM25 lexical)

---

## 1. Environment Setup

Required Python packages (Python 3.12+):

```powershell
pip install -U google-genai transformers torch numpy python-dotenv
```

Create a `.env` file at the repository root (do not commit `.env`):

```env
GEMINI_API_KEY=your_api_key_here
# Optional override (defaults to gemini-3.5-flash-lite in rag/configs/default.json)
GEMINI_MODEL=gemini-3.5-flash-lite
```

---

## 2. T03 Handover for Việt (V02 Basic RAG)

### 2.1 Build the Reproducible Index

Build the default **hybrid** index in a fresh directory outside Git (downloads `intfloat/multilingual-e5-small` once and caches locally):

```powershell
python -m rag.index --config rag/configs/default.json --output-dir "$env:TEMP\cs217-index\hybrid"
```

For fast offline / second-machine verification without downloading transformer weights:

```powershell
python -m rag.index --config rag/configs/default.json --output-dir "$env:TEMP\cs217-index\lexical" --lexical-only
```

`rag/index_store/` is ignored and may hold the old 15-clause index; `validate_index` rejects it against the 55-clause corpus. Build a fresh directory and pass `--index-dir` to commands below.

Building writes `manifest.json`, `records.json`, `bm25.json`, and (in hybrid mode) `embeddings.npy`. `manifest.json` records `index_version`, `corpus_sha256`, `clause_count`, `clause_ids`, and `versions_present` for benchmark reproducibility and `PILOT-12` index verification.

### 2.2 Call the Shared Retrieval Function in Python (`V02 Basic RAG`)

```python
from rag.retriever import retrieve_clauses

# Unfiltered retrieval (for Basic RAG baseline)
hits = retrieve_clauses(
    "Theo Luật Đất đai 2024, chuyển nhượng toàn bộ thửa đất đã có Giấy chứng nhận thuộc loại đăng ký nào?",
    top_k=5,
)

# Version-filtered retrieval
hits_2024 = retrieve_clauses(
    "Hạn mức giao đất trồng lúa tại Cà Mau",
    top_k=5,
    version_ids=["V-L24-2024-08-01"],
)
```

Each returned hit contains:
- `clause_id`, `source_id`, `version_id`, `article`, `clause`, `point`, `title`
- `score`, `dense_score`, `lexical_score`, `pinned`
- `retrieval_text`, `verbatim_text`
- `citation` (joined with `data/legal/sources.json`: `document_number`, `document_title`, `pdf_path`, `resolved_pdf_path`, `pdf_page`, `official_url`, `official_pdf_url`, `openable_url`, `official_gazette`)

### 2.3 CLI Sample Command (T03)

```powershell
python -m rag.retriever --query "Thửa đất đang sử dụng chưa đăng ký theo Luật Đất đai 2024" --top-k 5 --version-id V-L24-2024-08-01
```

---

## 3. T05 Handover for Việt (V04 Demo & V05 Benchmark)

### 3.1 Python API

```python
from rag.pipeline import LegalRAGPipeline, answer_question

# End-to-end single query (takes only situation, question, case_id)
result = answer_question(
    situation="Tôi nhận chuyển nhượng toàn bộ quyền sử dụng một thửa đất đã có Giấy chứng nhận.",
    question="Theo Luật Đất đai 2024, trường hợp này thực hiện loại đăng ký đất đai nào?",
    case_id="PILOT-01",
)

# Reusable pipeline instance for batch benchmarking (V05)
pipeline = LegalRAGPipeline(config_path="rag/configs/default.json")
outputs = pipeline.run_batch(cases)  # each case dict uses only case_id, situation, question
```

### 3.2 CLI Sample Commands (T05)

Single question:

```powershell
python -m rag.pipeline --case-id PILOT-01 --situation "Tôi nhận chuyển nhượng toàn bộ quyền sử dụng một thửa đất đã có Giấy chứng nhận." --question "Theo Luật Đất đai 2024, trường hợp này thực hiện loại đăng ký đất đai nào?"
```

Batch run on `pilot12.jsonl` (offline deterministic lexical mode, or full hybrid + Gemini mode by omitting `--no-llm`):

```powershell
python -m rag.pipeline --config rag/configs/default.json --index-dir "$env:TEMP\cs217-index\lexical" --jsonl data/cases/batches/son/pilot12.jsonl --output "$env:TEMP\cs217-index\pilot12_lexical.jsonl" --no-llm --retrieval-backend lexical
```

The tracked `evaluation/results/pilot12_rag_out.jsonl` remains the historical 15-clause run; B4B 55-clause commands are in `T06_pilot_retrieval_report.md` section 3 and `T08_rag_algorithm_and_trace.md` section 5.

### 3.3 Output Contract

Every output preserves all `contracts/io_schema.md` fields (`case_id`, `state`, `conclusion`, `reason`, `applicable_versions`, `evidence_ids`, `missing_facts`, `clarifying_question`, `trace`, optional `comparison_by_version` / `error_type`) and adds:
- `answer_text`: grounded Vietnamese response with `[clause_id]` citations
- `citations`: verifiable citation records joined with `data/legal/sources.json`
- `retrieved_clauses`: top-k T03 candidates
- `rag_trace`: diagnostic log (`config_version`, `index_version`, `corpus_sha256`, `router` including `fact_normalization`, `retrieval_by_purpose`, `synthesis.citation_check` and `synthesis.final_citation_check`, `latency_ms`) for T07 error analysis

---

## 4. Verification Commands

Run all RAG tests (44/44) and S04 legal regression tests (176/176):

```powershell
python -B -m unittest discover -s rag/tests -p "test_*.py" -v
python -B -m unittest discover -s legal/tests -p "test_*.py" -v
```
