# T06 Retrieval & Live End-to-End Pilot Report — 12 Pilot Cases

**Date:** 2026-12-17  
**Owner:** Phan Vũ Quốc Thắng  
**Corpus:** `data/legal/clauses.jsonl` (15 clauses, SHA-256 `c9c56ac8a00b298dadf5285d13863f016d7bdc8ffa684ef69f46c8192a32045d`)  
**Index:** `idx-s05-v1.0` (`backend="hybrid"`, `intfloat/multilingual-e5-small` dim=384 + Vietnamese BM25, weights `0.65 / 0.35`)  
**LLM (LLM A):** `gemini-3.5-flash-lite` via `google-genai` Interactions API  
**Output Log:** `evaluation/results/pilot12_rag_out.jsonl`  
**Unit Test Suites:** `rag/tests/` (11/11 PASS), `legal/tests/` (44/44 PASS)

---

## 1. Live End-to-End + Hybrid Retrieval Results (`pilot12.jsonl`)

All 12 cases were run strictly from raw `situation` + `question` + `case_id` (no grading metadata passed to the pipeline).

- **Router accuracy (LLM):** 12/12 intents & legal contexts exact (`router=llm`, zero rule fallbacks).
- **Citation verification:** 12/12 `citation_check.all_valid = True` (zero hallucinated clause IDs).
- **State & evidence match:** 11/12 exact match; the only delta is `PILOT-11` where `sanction_decision_on` is omitted from raw `situation`/`question` text (correctly returns `need_clarification` instead of fabricating the date).

| `case_id` | Expected `state` | Live `state` | Router (`llm`) | Synth | Expected `evidence_ids` | Top Hybrid Retrieved `clause_id`s (score) | Notes |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `PILOT-01` | `answer` | `answer` | `registration` | `llm` ✅ | `L24-D133-K1-a` | `L24-D133-K1-a` (0.98), `L24-D256-K2` (0.96), `L24-D132-K1-a` (0.67) | Hybrid promoted `L24-D133-K1-a` to rank #1 (was #2 in lexical-only). |
| `PILOT-02` | `answer` | `answer` | `registration` | `llm` ✅ | `L24-D132-K1-a` | `L24-D132-K1-a` (0.93), `L24-D256-K2` (0.83), `L24-D133-K1-a` (0.53) | Hybrid promoted `L24-D132-K1-a` to rank #1 (was #2 in lexical-only). |
| `PILOT-03` | `answer` | `answer` | `certificate` | `llm` ✅ | `L24-D137-K1-d` | `L24-D137-K1-d` (1.00), `L24-D138-K1` (0.83), `L24-D138-K2` (0.83) | Rank #1 exact match. |
| `PILOT-04` | `need_clarification` | `need_clarification` | `certificate` | `llm` ✅ | `L24-D138-K1`, `L24-D138-K2` | `L24-D138-K1` (1.00), `L24-D138-K2` (1.00), `L24-D137-K1-d` (0.80) | Ranks #1–2; asks `18/12/1980` cutoff. |
| `PILOT-05` | `answer` | `answer` | `compare` | `llm` ✅ | `L13-D95-K4-a`, `L24-D133-K1-a` | `L13-D95-K4-a` (1.00), `L24-D133-K1-a` (0.69), `L24-D256-K2` (0.67) | Ranks #1–2; both 2013 & 2024 sides matched. |
| `PILOT-06` | `answer` | `answer` | `compare` | `llm` ✅ | `L13-D95-K6`, `L24-D133-K3` | `L13-D95-K6` (1.00), `L24-D133-K3` (0.91), `L24-D133-K1-a` (0.59) | Ranks #1–2; both 2013 & 2024 sides matched. |
| `PILOT-07` | `answer` | `answer` | `transition` | `llm` ✅ | `L43_2024-D1-K2`, `L24-D256-K2` | `L24-D256-K2` (1.00), `L43_2024-D1-K2` (0.72), `L24-D138-K1` (0.64) | `requested_purposes=['authority']`; ranks #1–2. |
| `PILOT-08` | `need_clarification` | `need_clarification` | `transition` | `llm` ✅ | `L43_2024-D1-K2`, `L24-D256-K2` | `L24-D256-K2` (1.00), `L43_2024-D1-K2` (0.61), `L24-D138-K1` (0.61) | Keeps `authority=V-L24-2024-08-01`, asks `requests_law_2024`. |
| `PILOT-09` | `answer` | `answer` | `limit` | `llm` ✅ | `L24-D176-K1-a`, `L24-D9-K2-a` | `L24-D176-K1-b` (1.00), `L24-D176-K1-a` (0.96, pinned), `L24-D9-K2-a` (0.51, pinned) | S04 province→region mapping selects `K1-a` cleanly. |
| `PILOT-10` | `answer` | `answer` | `limit` | `llm` ✅ | `L24-D176-K1-b`, `L24-D9-K2-a` | `L24-D176-K1-b` (1.00), `L24-D176-K1-a` (0.97), `L24-D9-K2-a` (0.63) | Rank #1 exact match. |
| `PILOT-11` | `answer` | `need_clarification`* | `sanction` | `llm` ✅ | `L24-D133-K1-a`, `L24-D133-K3`, `ND123_2024-D16-K2`, `ND123_2024-D34-K1` | `L24-D133-K1-a` (1.00), `ND123_2024-D16-K2` (0.93), `L13-D95-K4-a` (0.92), `L24-D133-K3` (0.82) | See Note 1 below. |
| `PILOT-12` | `no_evidence` | `no_evidence` | `sanction` | `guard` ✅ | `[]` | `ND123_2024-D16-K2` (0.88), `L24-D176-K1-b` (0.74), `L24-D256-K2` (0.65) | See Note 2 below. |

---

## 2. Key Findings & Error Notes for Team Review

1. **Hybrid Dense + BM25 vs Lexical-Only:**
   - Adding `intfloat/multilingual-e5-small` dense embeddings (`0.65` weight) immediately promoted the exact ground-truth clause to **Rank #1** on `PILOT-01` (`L24-D133-K1-a`), `PILOT-02` (`L24-D132-K1-a`), and `PILOT-08` (`L43_2024-D1-K2` moved from #4 to #2), and moved `ND123_2024-D16-K2` from #3 to #2 on `PILOT-11`.
2. **`PILOT-11` raw-text missing date (`sanction_decision_on`):**
   - From raw `situation` + `question`, Gemini accurately extracted `has_certificate=True`, `transaction="gift"`, `gift_on="2025-09-16"`, and `unregistered_through_on="2026-04-10"`, and did **not** fabricate `sanction_decision_on="2026-04-17"` (which only exists in `situation_source[0].issued_on`).
   - Consequently, S04 returns `need_clarification` asking for `sanction_decision_on`. When `17/04/2026` is present in the input text, the pipeline returns `answer` with all 4 expected clauses (verified in `rag/tests/test_pipeline_and_pilots.py`).
3. **`PILOT-12` out-of-scope verification (`index_check`):**
   - Confirmed on the built hybrid index (`idx-s05-v1.0`, SHA-256 `c9c56ac8a00b298dadf5285d13863f016d7bdc8ffa684ef69f46c8192a32045d`) that neither `L24-D121-K1-b` nor `ND123_2024-D8-K2-a` is present in `data/legal/clauses.jsonl`.
   - Unfiltered retrieval still surfaces `ND123_2024-D16-K2` (0.88), demonstrating why Basic RAG risks false-positive citations on out-of-scope cases, whereas the integrated T05 pipeline triggers the deterministic guard (`state="no_evidence"`, `conclusion="Không biết / Không có dữ liệu"`, `citations=[]`).
4. **Structured Output Schema Fix (Lesson Learned):**
   - Gemini's constrained JSON decoder (`response_format.schema`) requires explicit `properties` inside nested `"facts": {"type": "object"}`; leaving `properties` omitted caused empty `facts: {}` in the first dry run. Declaring all 25 S04 fact properties explicitly fixed extraction to 12/12 accuracy.

---

## 3. Re-run 2026-12-22 — B4B 55-clause corpus (branch `thang/b4b-integration`, commit `db578d9`)

This section supersedes the 15-clause numbers above for the B4B handover; the 15-clause run is kept for history.

**Corpus:** `data/legal/clauses.jsonl` (55 clauses, SHA-256 `dd59a702dbff8548c07a39ff480e33f7a112857d839121a8b668d0d050877a6d`)
**Index:** built fresh in a temp dir (old `rag/index_store/` is rejected by `validate_index`): `idx-s05-v1.0`, `backend="hybrid"`, `intfloat/multilingual-e5-small` dim=384 + Vietnamese BM25, weights `0.65 / 0.35`
**LLM (LLM A):** `gemini-3.5-flash-lite` via `google-genai` Interactions API, timeout 120s, IPv4-bound `httpx2`
**Tests:** `rag/tests/` 32/32 PASS (28 original + T1–T3 regressions); `legal/tests/` 176/176 PASS (after Windows `strftime` fix in `legal/transition_rules.py:27`)
**Runs:** `%TEMP%\cs217-t05-run\pilot-lexical.jsonl` and `pilot-hybrid.jsonl` (local run dir, outside Git)

| Mode | State / versions / evidence / missing_facts match | Router | Synthesis | Notes |
| --- | --- | --- | --- | --- |
| lexical offline (`--no-llm`) | **12/12** | rule_based | template | `--retrieval-backend lexical` explicit |
| hybrid + live Gemini | **12/12** | llm 12/12 | llm 11/12 + deterministic_guard 1/12 | zero fallbacks, zero service errors |

**Per-case notes on the B4B run:**
- **Review fixes T1–T3:** LLM synthesis prompt and citation check share the same citation allowlist; sanction purpose is read from the question (a decision date in the situation no longer switches an observation question to `historical_enforcement`); explicit retrieval-backend mismatch (including lexical requested on a hybrid index) is rejected before calling the dense encoder. Regression tests cover T1–T3.
- `PILOT-11`: raw text now returns `answer`, `missing_facts=[]`, with the 4 expected IDs (`L24-D133-K1-a`, `L24-D133-K3`, `ND123_2024-D16-K2`, `ND123_2024-D34-K1`); router sets `sanction_scope="classification"` and S04 trace ends with `select_sanction_at_observation`. Decision-date variant (separate test) returns `answer` with `select_sanction_at_decision`.
- `PILOT-12`: `no_evidence`, `conclusion="Không biết / Không có dữ liệu"`, `citations=[]`, `synthesis=deterministic_guard`. Re-checked the 55-clause corpus: neither `L24-D121-K1-b` nor `ND123_2024-D8-K2-a` is present in `data/legal/clauses.jsonl`; `pending_actual_index` still applies until Việt verifies the grading index.
- `PILOT-09`: pinned `L24-D176-K1-a`; natural hybrid retrieval still ranks `L24-D176-K1-b` first (semantic similarity), pin resolves the correct clause.
- `PILOT-01..08, 10`: exact match on all four compared fields; no rule-router or template fallbacks.
- Index manifest: `index_version=idx-s05-v1.0`, `config_version=rag-config-v1.0`, `backend=hybrid`, `clause_count=55`, `corpus_sha256=dd59a7…877a6d`.
