# PDF Intelligence P0 stability and acceptance report

## Finalization review

On 1 December 2026, reviewed the complete P0 diff and repeated the 31 backend and 3 frontend tests, build, lint and compilation successfully. Fixed a discovered launcher compatibility defect: nested legacy PowerShell `value/Count` process records are normalized before existing PID/start-time/executable checks. The standalone process-state regression passed. The production backend was safely restarted; both existing documents retained their identifiers and passed file/info accessibility checks. Health retained 25 indexed chunks and connected Ollama. Empty-scope chat smoke passed.

The equivalent-condition sequential ABBA benchmark (`backend/benchmarks/p0_compare.py --cold`) uses one synthetic PDF, the same storage, exact prompt hashes, 4096 context, identical model/options and warmed exact prompts. All generation hashes matched. Warm median request latency was 5.066 seconds unchanged versus 5.125 seconds P0 (about 1.2%); median generation was 4.964 versus 5.021 seconds (about 1.1%). The unchanged engine slowed from roughly 4.4–4.7 seconds early to 5.4–5.8 seconds late, alongside P0's overlapping range. Cold factual latency was 36.506 seconds unchanged versus 30.600 seconds P0. Cold model load was 6.695 versus 6.551 seconds; prompt evaluation 20.119 versus 17.465 seconds; native token generation 9.113 versus 5.948 seconds. Warm validation was below 0.3 ms. Prompt size, context length, streaming transport and generation routing were unchanged. Cached retrieval remained 2–5 ms; extraction made zero generation calls. P0's extra document-integrity validation adds milliseconds outside inference. These observations do not reproduce a material code-caused generation regression: the earlier slowdown was dominated by native model prompt/token timing and runtime variation. No model/settings/accuracy reduction was used to improve numbers. Raw evidence: `.test-storage/p0-finalization/comparison.json`.

The historical acceptance results below remain the original P0 record; this finalization authorizes the local stable checkpoint and the separately requested v0.4.0 foundation work.

Validated on 1 December 2026. P0 implementation and local synthetic acceptance are complete and ready for review. Development stops at this review gate; no v0.4.0 learning features, release, deployment or push were performed.

## 1 Repository and application status

- Started from clean commit `025e962`, tag `checkpoint/turbo-performance-20261130`, version 0.3.1. Changes remain uncommitted for review.
- Preserved React/Vite, FastAPI, PyMuPDF, Chroma, SQLite, Nomic embeddings, Qwen 2.5 3B, the bounded caches, performance modes and streaming architecture. No dependencies or visual design were replaced.
- Production `http://127.0.0.1:8000/api/health` reported version 0.3.1, backend running, Ollama connected and 25 indexed chunks both before and after validation. Production PDFs and databases were not used as fixtures or modified by this work.
- All document mutations used temporary test storage or `.test-storage/`. No unrelated personal files were accessed. Two isolated launcher instances on ports 18000 and 18001 were stopped; both ports subsequently refused connections. The production backend and existing Ollama remained running.
- The running production backend predates these source edits. Restart it through the existing Stop/Start launchers when ready to use the fixes. The frontend production build has been rebuilt.
- The Microsoft Store Python executable requires execution outside this environment's restricted sandbox. The existing virtual environment worked there; it was not recreated.

## 2 Issues identified

| Issue | Evidence before correction |
|---|---|
| Section extraction ignored question qualifiers | A phone question returned an email; classification, missing-skill and year-specific questions returned the entire skills section. New regression cases failed. |
| Document-specific generated list omitted a supported skill | Real two-document query asking for resume skills only omitted Docker and attached a course reference. The first acceptance checker was too permissive and was strengthened. |
| File changes could mix new PDF text with old vectors | Replacing a synthetic registered PDF did not reject either selected-document or search-all requests. Cache-key changes alone did not establish index integrity. |
| Concurrent mutations were not atomic | Two simultaneous identical uploads both returned success. Incremental indexing was visible to search-all queries while ingestion was incomplete. |
| Malformed PDF error prevented complete rollback on Windows | Invalid PDF returned HTTP 500. A native exception retained an open file handle, causing rollback unlink to fail with WinError 32. |
| Grouped citation IDs escaped individual validation | References such as `[Source 1, Source 99]` were not parsed as individual IDs. |
| Stream final event could be lost | A frontend regression reproduced failure when a valid final JSON event arrived without a trailing newline. |
| Stop overwrote a new composer draft | Browser validation reproduced a typed next question being replaced by the cancelled question during transcript recovery. |

## 3 Issues fixed

- Restricted the section fast path to broad enumeration requests; qualified reasoning falls back to the existing RAG path. Specific email/phone extraction filters the requested field. Broad skills, credentials, experience, dates and modules still require zero generation calls.
- Resolve explicit `in/from the resume/course/brochure only` requests only when the role maps to one filename within the authorized selection. The reported case now returns Python, SQL and Docker, cites only the resume, and makes zero AI calls. Ambiguous identities fall back to RAG.
- Validate content-addressed PDF IDs against the file digest, with a bounded cache keyed by file identity/stat information. A modified registered file is rejected rather than paired with old vectors. Search-all signatures validate indexed documents, including missing files.
- Serialize upload/delete mutations in the existing process. Signature checks refuse queries during partial ingestion, and existing revision checks reject library changes during inference. Failed ingestion removes its partial index/file and preserves pre-existing records.
- Parse upload bytes under the existing PDF lock so malformed native parser exceptions cannot retain a Windows file handle. Invalid/damaged and locked PDFs have actionable validation errors. Scanned PDFs explicitly explain that OCR is unsupported.
- Normalize grouped citations before checking every source ID.
- Flush a final unterminated stream frame through the existing parser. Preserve UTF-8 decoding across arbitrary network boundaries and reject streams without a finalized answer.
- Preserve a newer composer draft during cancellation/error recovery; restore an unsaved submitted question only when the composer is empty.

Out-of-band PDF edits are deliberately rejected. The supported update workflow is to upload the new PDF and select its new content-addressed ID. Regression coverage proves that the original PDF and its answers remain available.

## 4 Files modified

| File | Change |
|---|---|
| `backend/conversation_api.py` | Consistent missing-document errors for normal and streaming requests |
| `backend/services/document_manager.py` | Integrity validation, serialized mutations, partial-ingestion query guard and OCR guidance |
| `backend/services/extraction.py` | Conservative intent handling, requested contact fields and selected-document role resolution |
| `backend/services/pdf_parser.py` | Byte-based native parsing and actionable upload validation |
| `backend/services/rag_engine.py` | Grouped citation validation |
| `backend/tests/test_integration.py` | Nine additional isolated regression tests; original 22 retained |
| `backend/tests/p0_acceptance.py` | Reproducible synthetic real-model ingestion/accuracy/performance acceptance runner |
| `frontend/src/App.jsx` | Composer recovery uses the current draft |
| `frontend/src/streaming.js` | Final-frame handling and composer recovery policy |
| `frontend/src/streaming.test.js` | Three Node regression tests |
| `frontend/package.json` | Native Node test command; no new dependency |
| `DEVELOPMENT.md`, `SETUP.md` | P0 status and reproduction instructions |
| `P0_STABILITY_REPORT.md` | This milestone report |

Generated PDFs, screenshots, databases, source snapshot and raw benchmark reports remain ignored under `.test-storage/`; runtime logs and the frontend build remain ignored as before.

## 5 Tests executed and results

### Existing regression suite and new defects

- Unchanged checkpoint suite: **22/22 passed** in 4.659 seconds of unittest execution.
- Initial new regression run: **10 failing subcases** across the four initial stability tests, establishing defects before correction.
- Final backend suite: **31/31 passed**. Includes original migration/legacy preservation, history/scope isolation, atomic exchanges, retrieval, citation validation, cache invalidation, rendering, cancellation and disconnect coverage. New tests include changed files, concurrent duplicate uploads, partial indexing rollback, named-document extraction, grouped IDs, preserved document versions and a 129-page extraction-bound case.
- Frontend: **3/3 passed**. Covers cancellation recovery with a new draft, split UTF-8 with an unterminated final event, and interruption before finalization.
- Production Vite build, oxlint and backend compileall passed. `git diff --check` passed.
- Top-level legacy interactive scripts are not the documented unattended suite; they were not run against production `storage/uploads/sample.pdf`.

### Real-document acceptance

The documents are generated synthetic fixtures, not personal resumes/reports. The final corpus contains a two-page resume, three-page technical report with a simple text table and multiple sections, one-page operations memo, course brochure, 40-page report and two concurrently submitted documents. A raster-only scan and malformed PDF are negative cases. Real PyMuPDF, Chroma, SQLite and local Ollama were used, without model mocks.

**34/34 explicit acceptance checks passed**, including a supplemental final-page retrieval check. The persisted runner report has 12 question cases. The long-document query retrieved pages 4, 40, 5 and 3; the requested page 40 was present in the top four. The 129-page bound test uses mocked embeddings/generation and is separate from the real 40-page corpus.

| Question category | Observed final result |
|---|---|
| Direct fact | Correct target of 240 events/second, supported by report page 1 |
| Table extraction | Correct peak result of 225 events/second, supported by page 2 |
| Skills/technologies | Python, SQL, Docker; spoken languages excluded |
| Multiple sections | Skills, certificate and employment extracted with page 1/page 2 sources |
| Multi-section reasoning | SQLite queue and 72-hour retention, supported by report pages 1 and 3 |
| Contextual follow-up | Correctly resolved the queue reference and answered 72 hours |
| Named document within selected pair | All three resume skills, resume sources only, zero AI calls |
| Same question after switching scopes | Memo returned 14 days; technical report returned 72 hours |
| Absent answer | Salary question returned insufficient evidence without inventing a salary |

Assertions verify expected values, forbidden values and source membership. Answers were also inspected against synthetic fixture text; these checks do not establish arbitrary semantic entailment.

### UI and runtime validation

- In-app browser: PDF raster visibly legible; page-two citation opened page 2; Previous returned to page 1; zoom and expand/split worked.
- Diagnostics displayed direct extraction and zero embedding/generation requests. Chat and selected document restored after reload.
- During real generation, the viewer opened/navigated and the composer accepted input. Provisional answer text appeared; Stop restored the completed transcript. After the fix, a newly typed draft survived Stop.
- Browser console had no errors in these checks. At the observed 718-pixel viewport, document client/scroll widths both measured 718 pixels.
- Real HTTP smoke: 14 decoded text events, all five processing stages, finalized cited answer, persisted exchange, and cancellation without a saved partial exchange.
- Existing launcher successfully started isolated backends, reused the compatible instance and stopped only its recorded test backends. Production and Ollama remained healthy.

## 6 Before and after performance measurements

The unchanged `025e962` source was extracted with `git archive` under `.test-storage/p0-baseline` and executed with the same installed dependencies, models, question text and synthetic benchmark content. Storage roots were isolated. These are individual observations, not a statistical or controlled-load comparison. Cold means Qwen explicitly unloaded once, not an empty OS/embedding cache. Ingestion/import/startup time is excluded from core query timings.

| Comparable benchmark | Unchanged v0.3.1 | P0 observed |
|---|---:|---:|
| First skills answer | 0.031 s | 0.197 s |
| Cached skills answer | 0.010 s | 0.025 s |
| Cold factual request | 36.149 s | 47.621 s |
| Warm factual request | 4.836 s | 6.817 s final; 8.600 s earlier |
| Retrieval-cached factual repeat | 4.306 s | 5.918 s final; 7.045 s earlier |
| Warm vector retrieval excluding embedding | 21.947 ms | 23.839 ms final |
| Cached vector retrieval | 5.410 ms | 2.405 ms final |
| First skills extraction stage | 17.966 ms | 38.976 ms |
| Cached skills extraction stage | 0.160 ms | 0.231 ms |
| Warm LLM generation stage | 4.552 s | 6.463 s final |

The new integrity checks add filesystem/Chroma validation; cached extraction remains tens of milliseconds overall. Factual requests still use one embedding on a retrieval miss and one generation, with no retry/rewrite generation. Cached retrieval removes the embedding request; generated answers themselves are not cached.

Observed end-to-end generation was slower than the same-day baseline. The final warm repeat generated the same 30 tokens at 5.418 tokens/second versus 7.489 before; the cold runs also showed different prompt-evaluation and token-generation durations. Model settings and prompt/token counts were preserved. Variable native runner/system load prevents attributing the entire difference to these code changes. A universal no-regression or latency SLA is **not** established.

For context, the earlier measurements preserved in `PERFORMANCE.md` were 0.36 s first skills / 0.11 s cached, 63.89 s cold factual and 11.75 s warm factual / 8.92 s repeat. Those were measured on 30 November under different system conditions; they are not paired performance claims for this change.

Final acceptance timings:

| Operation | Observed time |
|---|---:|
| Resume ingestion, 2 pages / 2 chunks | 0.821 s |
| Technical report ingestion, 3 pages / 3 chunks | 1.001 s |
| Memo ingestion, 1 page / 1 chunk | 0.305 s |
| Long report ingestion, 40 pages / 40 chunks | 37.492 s |
| Concurrent uploads, including serialized wait | 0.450 s / 0.819 s |
| Health response during concurrent ingestion | 127.225 ms |
| First / cached skills query | 0.051 s / 0.024 s |
| Multi-section direct extraction | 0.028 s |
| Specific email query | 0.030 s |
| Resume-only skills query with two PDFs selected | 0.106 s, zero AI calls |
| Long-document retrieval including embedding | 268.395 ms |
| Real HTTP streaming factual answer | 5.420 s |
| First visible streaming text | 1.679 s |
| Cancellation after visible text | 0.292 s |

No equivalent pre-change ingestion corpus was measured, so no ingestion speedup is claimed.

Raw local evidence:

- `.test-storage/p0-baseline/.test-storage/turbo-benchmark/p0-baseline.json`
- `.test-storage/p0-baseline/.test-storage/turbo-benchmark/p0-baseline-warm.json`
- `.test-storage/turbo-benchmark/p0-current.json`
- `.test-storage/turbo-benchmark/p0-current-warm.json`
- `.test-storage/turbo-benchmark/p0-final-warm.json`
- `.test-storage/turbo-benchmark/streaming-smoke.json`
- `.test-storage/p0-acceptance-bbea3482/acceptance.json`

The earlier acceptance report under `.test-storage/p0-acceptance-e9948163` preserves the model's Docker omission for comparison. Its permissive document-specific check should not be interpreted as complete accuracy acceptance.

## 7 Remaining limitations

- Citation membership and literal quote checks are not full semantic verification of every generated paraphrase. Model answers can still omit facts or make unsupported positive claims on unseen documents. The reported deterministic extraction defect is fixed; universal hallucination prevention is not claimed.
- OCR is unsupported. Image-only PDFs are rejected; mixed scans may expose only their existing text layers. Complex tables, columns, formulas, rotated text, adversarial PDFs and very large document collections need a broader corpus.
- Direct extraction remains bounded to two PDFs, 128 pages / 250,000 characters per PDF, 12 source entries and 10,000 answer characters. The 40-page real test is not a thousand-page memory/throughput benchmark.
- The UI picker accepts one PDF at a time. Simultaneous independent API uploads are tested and safely serialized; a batch picker/background progress job was not added.
- Content-digest validation applies to IDs carrying the existing hash prefix. Older manually indexed names without that prefix lack an original digest. No destructive migration or automatic reindex was attempted.
- Mutation locking is process-local. Multiple backend processes sharing one writable storage root remain unsupported; use one launcher/backend per storage root. Integrity validation adds work proportional to the indexed library for search-all signatures.
- Tests used the in-app browser. Full current Edge/Chrome/Electron and phone-device coverage, clean-machine installation, initially stopped Ollama auto-launch, browser auto-open and launcher PID-reuse stress remain unverified.
- Cold CPU generation and machine-load variation remain material. No paid API, new model, GPU experiment or full-document summarization was introduced.

## 8 Manual acceptance testing instructions

From the repository root in normal PowerShell:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s backend\tests -v
npm.cmd --prefix frontend test
npm.cmd --prefix frontend run build
npm.cmd --prefix frontend run lint
.\.venv\Scripts\python.exe backend\tests\p0_acceptance.py
```

The real runner creates a fresh `.test-storage/p0-acceptance-<id>` library and prints its report path. It never uses production storage. Failures return a nonzero exit code. No model download is performed.

To inspect that synthetic corpus, replace the example directory below with the printed one:

```powershell
$env:PDF_INTELLIGENCE_STORAGE = Join-Path (Get-Location) '.test-storage/p0-acceptance-bbea3482'
& .\scripts\Start-PDF-Intelligence.ps1 -Port 18001 -NoBrowser
```

Open `http://127.0.0.1:18001` and perform these checks:

1. Select Acceptance Resume; ask `List skills, certifications and professional experience separately`. Expect Python/SQL/Docker, the certificate and inventory API, with page-specific sources and zero AI requests.
2. Open the certificate citation; expect page 2. Use Previous, Next, zoom, Expand and Split view.
3. Select Technical Report; ask for the target ingestion rate and peak-load rate. Expect 240 and 225 respectively. Open the table citation on page 2.
4. Ask `What is the retention period?` against Operations Memo, then Technical Report. Expect 14 days and 72 hours, with matching documents only.
5. Select Resume and Course; ask `What technical skills are listed in the resume only?`. Expect all three resume skills, no Kubernetes and resume references only.
6. Ask for Mira's salary; expect insufficient evidence. Ask a follow-up referring to the queue after discussing the technical report; expect scoped context.
7. Ask for a detailed inventory explanation. While it generates, open/navigate the PDF and type a new draft. Stop after provisional text appears. Expect the new draft preserved, the last completed transcript restored, and no cancelled exchange after reload.
8. Upload a scan or damaged synthetic PDF; expect the actionable validation message. Upload an updated synthetic PDF with the same original filename; expect a new ID and both versions preserved. Delete only a disposable synthetic version, then verify it cannot be queried or opened from its old citation.

Stop the isolated instance and clear the override before normal use:

```powershell
& .\scripts\Start-PDF-Intelligence.ps1 -Port 18001 -Stop
Remove-Item Env:PDF_INTELLIGENCE_STORAGE
```

For the existing HTTP streaming smoke, first run the benchmark once to create its synthetic manifest, launch port 18000 with `PDF_INTELLIGENCE_STORAGE` set to `.test-storage/turbo-benchmark`, and run `backend/benchmarks/streaming_smoke.py`. Stop that test port afterward. `benchmark.py --cold` deliberately unloads Qwen; run it only when no other client is generating.

## 9 Readiness for v0.4.0

**Ready for user review of the P0 milestone within the tested local scope.** Confirmed defects have fixes and regressions; all 31 backend tests, 3 frontend tests and 34 real acceptance checks passed. Direct extraction still avoids unnecessary model calls. The slower same-day model timings and remaining accuracy/layout/runtime limits are disclosed rather than treated as passing a universal performance or accuracy guarantee.

Proceeding to v0.4.0 remains a user decision after reviewing this report. No quiz generation, interview coaching, flashcards or other Learning Intelligence implementation has begun.
