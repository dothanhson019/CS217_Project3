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

## 3. Re-run 2026-12-22 — B4B 55-clause corpus (branch `thang/b4b-integration`, commit `162838b`)

This section supersedes the 15-clause numbers above for the B4B handover; the 15-clause run is kept for history. Docs were updated after the verification run, so the run SHA is `162838b9c4d3ab29cb7297dd8db03e6b2a64e8ca` and the docs SHA is a later commit.

**Corpus:** `data/legal/clauses.jsonl` (55 clauses, SHA-256 `dd59a702dbff8548c07a39ff480e33f7a112857d839121a8b668d0d050877a6d`)
**Indexes:** built fresh in a temp dir outside Git (old `rag/index_store/` rejected by `validate_index`): `idx-s05-v1.0`, `backend="hybrid"`, `intfloat/multilingual-e5-small` dim=384 + Vietnamese BM25, weights `0.65 / 0.35`
**LLM (LLM A):** `gemini-3.5-flash-lite` via `google-genai` Interactions API, timeout 120s, IPv4-bound `httpx2`
**Config:** `rag/configs/default.json`, SHA-256 `8B148782B5CF5BB6096D0705012A2F2935048EDE33D6D14BAA648D42176F15B9`
**Pilot input:** `data/cases/batches/son/pilot12.jsonl`, SHA-256 `4998BFFA1F6917E74D08140147D03288441FCA8DD70A6C22FB86465DAD3DBA89`
**Tests:** `rag/tests/` 37/37 PASS (32 + 5 new T2-A/T2-B/PILOT-05 compare regressions); `legal/tests/` 176/176 PASS
**Run:** one single-run window on the clean pushed SHA `162838b9c4d3ab29cb7297dd8db03e6b2a64e8ca`, Python 3.12.5, temp dir outside Git (not rerun to force 12/12)

| Mode | State / versions / evidence / missing_facts match | Router | Synthesis | Notes |
| --- | --- | --- | --- | --- |
| lexical offline (`--no-llm`) | **12/12** | rule_based 12 | template 11 + deterministic_guard 1 | 12/12 citation checks valid |
| hybrid + live Gemini | **11/12** | llm 12 (intents exact, zero fallbacks/errors) | llm 10 + error_passthrough 1 + deterministic_guard 1 | Real result kept: `PILOT-04` → `state=error`, `error_type=invalid_input` |

**Files and SHA-256 from the final run:**

| File | SHA-256 |
| --- | --- |
| `lexical/manifest.json` | `BEFFFFF8609A3D0526E2F9D9FB957FA39A1DFFFC964DD567B8159D8399AAD643` |
| `hybrid/manifest.json` | `D52FC55EDB3CA7D45B456592DF462DDC9E77A9D2DACB001E9C4B9E870ADF0645` |
| `pilot-lexical.jsonl` | `8587592B366F51666A827B7E8A43936113CFA11185A0978881A0840C9660CE5C` |
| `pilot-hybrid.jsonl` | `78C7523A235B5A4D87100F7938825E9CE6F1FF025B916DFC6E55D881789A2D1E` |

**Milestones (separate logs, never re-labelled):**

| Commit / tree | Lexical | Hybrid + Gemini | Log note |
| --- | --- | --- | --- |
| `6183794` | 12/12 | 12/12 | Earlier run sent to Sơn; kept as historical |
| after T1–T3 before final T2 | 12/12 | 11/12 | Old log SHA-256 `68414F16C9832F9B6186E4270BD55471C658DA25AC72B3FB8CF92B989EF4F3EF` (kept separately, label "trước tiểu chỉnh cuối T2") |
| `2989006` | 12/12 | Not independently confirmed | Offline checks only |
| `162838b9c4d3ab29cb7297dd8db03e6b2a64e8ca` | 12/12 | 11/12 | Current final run; four files hashed above |

**Per-case notes on the final B4B run:**
- **T2-A/T2-B fixes:** sanction purpose is resolved from the question object rather than the decision date in the situation or the lead-in `"với các mốc trên"`; observation dates are extracted from consideration-date cues (`tại ngày`, `tính đến ngày`, `chỉ xét tại ngày`), and exclusion clauses are respected. Both rule fallback and mocked-LLM payload paths are covered by regression tests.
- **PILOT-05/06 compare routing:** compare detection is question-semantics based (transition before compare; genuine compare cues or both-law ask), with LLM normalization to `compare` when explicit comparison is requested and an inverse guard for single-law/transition questions wrongly marked `compare`. Trace records `intent_original`, `intent_final`, and `intent_normalization_reason`. `PILOT-05` and `PILOT-06` both return `answer`, `missing_facts=[]`, both law sides, with ordered citation IDs (`L13-D95-K4-a` / `L24-D133-K1-a`; `L13-D95-K6` / `L24-D133-K3`) in the final lexical and hybrid logs.
- `PILOT-11`: raw text returns `answer`, `missing_facts=[]`, with the 4 expected IDs (`L24-D133-K1-a`, `L24-D133-K3`, `ND123_2024-D16-K2`, `ND123_2024-D34-K1`); S04 trace ends with `select_sanction_at_observation` at `2026-04-10`.
- `PILOT-12`: `no_evidence`, `conclusion="Không biết / Không có dữ liệu"`, `citations=[]`, `synthesis=deterministic_guard`. Re-checked the 55-clause corpus: neither `L24-D121-K1-b` nor `ND123_2024-D8-K2-a` is present; `pending_actual_index` still applies until Việt verifies the grading index.
- **`PILOT-04` live delta (real result kept, not rerun):** In the hybrid + Gemini run, the LLM router extracted both `stable_use_start_on="1982-01-01"` and `stable_use_started_before_year=1982`; S04 rejected the payload as `state="error"`, `error_type="invalid_input"` (`facts.stable_use_start_on mâu thuẫn với facts.stable_use_started_before_year.`), with `synthesis.source="error_passthrough"` and `citation_check.all_valid=true`. Router still returned `llm` with zero fallback/error and all 12 intents matched. The lexical offline run returned the expected `need_clarification` (`missing_facts=["stable_use_start_on"]`).
- `PILOT-09`: pinned `L24-D176-K1-a`; natural hybrid retrieval still ranks `L24-D176-K1-b` first (semantic similarity), pin resolves the correct clause.
- Lexical offline: 12/12 on all four compared fields; router `rule_based` 12, synthesis `template` 11 + `deterministic_guard` 1, zero errors, all citation checks valid.
- Index manifests: `index_version=idx-s05-v1.0`, `config_version=rag-config-v1.0`, `backend` lexical/hybrid, `clause_count=55`, `corpus_sha256=dd59a7…877a6d`, hybrid `embedding_dim=384`, `embedding_model=intfloat/multilingual-e5-small`.

---

## 4. Re-run 2026-12-23 — PILOT-04 normalization + PILOT-08 required-ground coverage (commit `44e5a9e`)

This section supersedes section 3 for the latest handover; prior logs stay preserved and separately labelled. Run SHA is `44e5a9ee2026bf963cd20e61a01cba11aae047c0`; docs are a later commit.

**Corpus:** `data/legal/clauses.jsonl` (55 clauses, SHA-256 `dd59a702dbff8548c07a39ff480e33f7a112857d839121a8b668d0d050877a6d`)
**Config:** `rag/configs/default.json`, SHA-256 `8B148782B5CF5BB6096D0705012A2F2935048EDE33D6D14BAA648D42176F15B9`
**Pilot input:** `data/cases/batches/son/pilot12.jsonl`, SHA-256 `4998BFFA1F6917E74D08140147D03288441FCA8DD70A6C22FB86465DAD3DBA89`
**Tests:** `rag/tests/` 44/44 PASS (37 + 7 new PILOT-04/PILOT-08 regressions); `legal/tests/` 176/176 PASS
**Run:** clean pushed SHA, Python 3.12.5, fresh temp dir outside Git. Lexical window `2026-12-22T23:55:01+07:00`–`23:55:11`; hybrid index `23:57:37`–`2026-12-23T00:00:12`, hybrid pilot finished `00:06:16` (+07:00). An earlier hybrid attempt was terminated at 120s before writing any output and discarded; the completed single run below was not a rerun to force a score.

| Mode | State / versions / evidence / missing_facts match | Router | Synthesis | Notes |
| --- | --- | --- | --- | --- |
| lexical offline (`--no-llm`) | **12/12** | rule_based 12 | template 11 + deterministic_guard 1 | 0 errors/fallbacks/retries; final citation check all_valid 12/12 |
| hybrid + live Gemini | **12/12** | llm 12 (0 errors/fallbacks/retries) | llm 11 + deterministic_guard 1 | 0 synthesis errors; final citation check all_valid 12/12 |

**Files and SHA-256 from the final run:**

| File | SHA-256 |
| --- | --- |
| `lexical/manifest.json` | `6FA29D6ED95A1FA4E84C7410CABD8A5178B1B61477C481ECC7F997C86FED7D2D` |
| `hybrid/manifest.json` | `D1AE368A9B41EC4AF5D2762CE3ECE463949030584C5A53420A99DBA4A7B3F795` |
| `pilot-lexical.jsonl` | `C4D34F6B6A3C657D06804A7182BBE0E38B251572E24845EEDA952B38191BC524` |
| `pilot-hybrid.jsonl` | `D46E7F27F5BD30541C1A78FC59B2FAFB05B17AF50BD41A4B05FBEC88571510B0` |

**Milestones (separate logs, never re-labelled):**

| Commit / tree | Lexical | Hybrid + Gemini | Log note |
| --- | ---: | ---: | --- |
| `6183794` | 12/12 | 12/12 | Earlier run sent to Sơn; kept as historical |
| after T1–T3 before final T2 | 12/12 | 11/12 | Old log SHA-256 `68414F16C9832F9B6186E4270BD55471C658DA25AC72B3FB8CF92B989EF4F3EF` (kept separately, label "trước tiểu chỉnh cuối T2") |
| `2989006` | 12/12 | Not independently confirmed | Offline checks only |
| `162838b9c4d3ab29cb7297dd8db03e6b2a64e8ca` | 12/12 | 11/12 | Prior run; `PILOT-04` live `invalid_input` kept; four files hashed in section 3 |
| `44e5a9ee2026bf963cd20e61a01cba11aae047c0` | 12/12 | 12/12 | Current final run; four files hashed above |

**Per-case notes on the `44e5a9e` run:**
- `PILOT-04`: lexical rule path extracts only `stable_use_started_before_year=1982`, `stable_use_start_on=null`, `state=need_clarification`, `missing_facts=["stable_use_start_on"]`, evidence `L24-D138-K1`/`L24-D138-K2`, and asks the two-range clarifying question. Hybrid live LLM returned the same correct bound/null fields; zero normalization notes were needed. Mocked-LLM replay modes (both fields with synthetic `1982-01-01`, date-only, bound-only) are normalized with `rag_trace.router.fact_normalization` audit notes and all yield the same expected clarification.
- `PILOT-08`: lexical and hybrid both return `need_clarification`, `missing_facts=["requests_law_2024"]`, `applicable_versions={procedure: null, authority: "V-L24-2024-08-01"}`, evidence/citations `L43_2024-D1-K2` and `L24-D256-K2`. In the live hybrid answer_text both IDs are cited; `citation_check` and `final_citation_check` report `all_valid=true`, `missing_required_ids=[]`. Mocked partial answer citing only `L24-D256-K2` falls back to the complete verified template (`template_fallback_incomplete_citations`); zero/outside-allowlist IDs keep invalid-citation fallback behavior; no top-k ID is added to the allowlist.
- `PILOT-05/06/11/12`: unchanged expected outcomes; `PILOT-12` remains `no_evidence`, `citations=[]`, `deterministic_guard`, with `pending_actual_index` until Việt confirms grading index.


---

## 5. Re-run 2026-12-23 — PILOT-04 B01–B05 event binding + PILOT-08 intake-date guard (commit `533c024`)

This section supersedes section 4 for the final B4B handover; earlier logs remain preserved and separately labelled. Run SHA is `533c02489cca7da275bd4b9384093dacd4c7150d` (includes `532e9aa20bd494bcdee0df754322880868fbf653` for PILOT-04 B01–B05); this docs update is a separate commit on top of `533c024`.

**Corpus:** `data/legal/clauses.jsonl` (55 clauses, SHA-256 `dd59a702dbff8548c07a39ff480e33f7a112857d839121a8b668d0d050877a6d`)
**Config:** `rag/configs/default.json`, SHA-256 `8B148782B5CF5BB6096D0705012A2F2935048EDE33D6D14BAA648D42176F15B9`
**Pilot input:** `data/cases/batches/son/pilot12.jsonl`, SHA-256 `4998BFFA1F6917E74D08140147D03288441FCA8DD70A6C22FB86465DAD3DBA89`
**Tests:** `legal/tests/` 176/176 PASS; `rag/tests/` 47/47 PASS (44 + 3 new methods covering B01–B05 `5×2`, 4 mocked-LLM negative/recovery controls, and PILOT-08 intake-date guard + 2 positive intake-phrase controls); B01–B05 repro script `2/10` → `10/10` (exit `0`).
**Run:** clean pushed SHA `533c02489cca7da275bd4b9384093dacd4c7150d`, Python 3.12.5, fresh temp dir outside Git (`CS217-P04-8df0453fa7d047e2a246824eaebd1c28`). Lexical built `2026-12-23T02:14:07Z`; hybrid built `2026-12-23T02:15:08Z`.

| Mode | State / versions / evidence / missing_facts match | Router | Synthesis | Notes |
| --- | --- | --- | --- | --- |
| lexical offline (`--no-llm`) | **12/12** | rule_based 12 (`norm=0`) | template 11 + deterministic_guard 1 | final citation check `all_valid=True`, `missing_required_ids=[]` (12/12) |
| hybrid + live Gemini | **12/12** | llm 12 (`norm=1` on `PILOT-08`) | llm 11 + deterministic_guard 1 | `draft_ok=True`, `final_ok=True`, `missing_required_ids=[]` (12/12) |

**Files and SHA-256 from the final run (`533c024`):**

| File | SHA-256 |
| --- | --- |
| `lexical/manifest.json` | `7F89617A2ECDDFDB521DE7D4653C2642640A980FA430AEE62CC51AE7206250BC` |
| `hybrid/manifest.json` | `8406A50A9D4147DAC5A9FCB19682214C79B1A1673027D85AA3D13912E0F02FE9` |
| `pilot-lexical.jsonl` | `4722112862A8DFD41D2DFCF26BB9FB8172DBF9FF09E7353E73DD11C1C8663277` |
| `pilot-hybrid.jsonl` | `66B0FCF8069B4F0B203787BB31C450DEB4D442169CFCB78E8EECE0D8B817E419` |

**Milestones (separate logs, never re-labelled):**

| Commit / tree | Lexical | Hybrid + Gemini | Log note |
| --- | ---: | ---: | --- |
| `6183794` | 12/12 | 12/12 | Earlier run sent to Sơn; kept as historical |
| after T1–T3 before final T2 | 12/12 | 11/12 | Old log SHA-256 `68414F16C9832F9B6186E4270BD55471C658DA25AC72B3FB8CF92B989EF4F3EF` (kept separately, label "trước tiểu chỉnh cuối T2") |
| `2989006` | 12/12 | Not independently confirmed | Offline checks only |
| `162838b9c4d3ab29cb7297dd8db03e6b2a64e8ca` | 12/12 | 11/12 | Prior run; `PILOT-04` live `invalid_input` kept; hashed in section 3 |
| `44e5a9ee2026bf963cd20e61a01cba11aae047c0` | 12/12 | 12/12 | Prior run; hashed in section 4 |
| `533c02489cca7da275bd4b9384093dacd4c7150d` | 12/12 | 12/12 | Final accepted run (B01–B05 + PILOT-08 intake guard); hashed above |

**Per-case notes on the `533c024` run:**
- `PILOT-04`: `stable_use_start_on=null`, `stable_use_started_before_year=1982`, `norm=[]`, `need_clarification`, evidence `L24-D138-K1`/`L24-D138-K2`. B01–B05 clause/event-binding variants pass `10/10` on both `rule_based` and mocked `llm` paths, with 4 separate mocked-LLM negative/recovery controls passing.
- `PILOT-08`: both modes return `promised_result_on="2024-07-03"`, `accepted_by_competent_authority_on=null`, `accepted_before_transition=true`, `applicable_versions={procedure: null, authority: "V-L24-2024-08-01"}`, `missing_facts=["requests_law_2024"]`, and `answer_text`/`citations` contain both `L43_2024-D1-K2` and `L24-D256-K2`. On the live hybrid run, the transition intake-date guard triggered and logged `cleared_promised_date_as_accepted` for `2024-07-03` in `rag_trace.router.fact_normalization`.
- `PILOT-11`: `unregistered_through_on="2026-04-10"`, `sanction_scope="classification"`, `answer`, all 4 expected IDs.
- `PILOT-12`: `no_evidence`, `citations=[]`, `deterministic_guard`, `"Không biết / Không có dữ liệu"`, `pending_actual_index` until V05 check.
- Known scope limit (agreed with Sơn): current router scope handles **one application per situation**; sentences combining multiple applications or multiple distinct dates may still misbind a date and are deferred from this handover.
