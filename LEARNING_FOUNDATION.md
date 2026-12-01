# Learning Intelligence foundation acceptance handoff

## v0.4.0 finalization review

Reviewed the foundation diff before beginning v0.4.1. All 41 backend tests, 3 frontend tests, build and lint passed again. Browser availability was checked again and local browser access remained unavailable. Layout, scrolling, responsiveness, citation navigation, loading/cancellation interactions and chat/viewer browser acceptance therefore remain pending; section 7 is the precise manual checklist. This checkpoint records automated/API validation, not visual sign-off.

Finalized locally as commit `81e8464`, tag `checkpoint/learning-foundation-20261201`. The remainder of this report preserves the original v0.4.0 handoff; its references to an uncommitted foundation describe that earlier handoff state. v0.4.1 changes are documented separately in `HYBRID_LEARNING.md`.

Local version 0.4.0 foundation, 1 December 2026. The existing application now has a Learning workspace with whole-document extractive summaries, topic/concept extraction and grounded study notes. It is ready for manual acceptance, with browser interaction and visual QA still pending. No quiz, flashcard, adaptive interview, schedule, cloud or external-knowledge feature was added.

## 1 P0 finalization

Read the complete `P0_STABILITY_REPORT.md`, reviewed all source and test changes, and repeated the preserved 31 backend tests, 3 frontend tests, build, lint and compilation successfully. A newly found launcher defect was fixed: nested legacy PowerShell process records are normalized before applying the existing PID/start-time/executable identity checks. The standalone process-state regression passed.

The normal backend was safely restarted. Both existing documents retained their identifiers and passed file/info accessibility checks. Health continued to report 25 indexed chunks and connected Ollama. A no-document chat smoke returned no sources. No production PDFs, vectors or conversations were deleted or used as synthetic fixtures.

## 2 Generation performance investigation

`backend/benchmarks/p0_compare.py --cold` ran an unchanged/P0/P0/unchanged sequence, then one cold run of each. Each process used the same synthetic PDF and storage, exact question, model, temperature, 4096 context and output limit. Warm-up used the exact measured prompt and was excluded. All measured system/user/schema/token-limit hashes matched.

| Measurement | Unchanged 025e962 | Stable P0 |
|---|---:|---:|
| Median warm request, four observations each | 5.066 s | 5.125 s |
| Median warm generation | 4.964 s | 5.021 s |
| Cold request | 36.506 s | 30.600 s |
| Cold model loading, combined telemetry | 6.695 s | 6.551 s |
| Cold prompt evaluation | 20.119 s | 17.465 s |
| Cold native token generation | 9.113 s | 5.948 s |
| Warm validation | 0.112–0.212 ms | 0.136–0.266 ms |
| Cached retrieval | 2.277–5.438 ms | 2.155–2.503 ms |

The final warm difference was about 1.2% end to end, rather than the larger earlier observation. The unchanged engine itself slowed from roughly 4.4–4.7 seconds early to 5.4–5.8 seconds late. Its CPU token speed declined alongside P0's overlapping range. Cold P0 was faster. These observations do not reproduce a material code-caused generation regression.

Prompt size, context length, streaming transport and generation routing did not change between the paired engines. The original reported slowdown was dominated by native prompt evaluation and token inference duration, not local validation. P0 integrity checks add small filesystem/Chroma costs outside inference. Caching still removes repeated query embeddings; direct extraction makes zero generation calls. No model downgrade, shorter evidence, citation relaxation or inference-setting change was made to obtain these results. A fixed CPU latency guarantee is not established by this small sample.

Raw local evidence is in `.test-storage/p0-finalization/comparison.json`. The historical P0 acceptance and earlier timings remain in `P0_STABILITY_REPORT.md` and `PERFORMANCE.md`.

## 3 Git checkpoint

- Stable P0 local commit: `9eacf44` — `Finalize P0 stability with isolated acceptance and equivalent performance validation`.
- Local checkpoint: `checkpoint/p0-stable-20261201`.
- Existing branch: `feature/conversation-memory` was preserved.
- The 0.4.0 foundation changes are a separate uncommitted diff for manual review. No push, deployment, release or remote tag was created.

## 4 Architecture and behavior

The existing React/Vite, FastAPI, PyMuPDF, SQLite, Chroma and Ollama architecture remains intact. Learning reads the selected registered PDFs directly rather than querying the top retrieved chunks. Chat and the PDF viewer continue to use their existing routes and components.

`services/learning.py` performs a bounded sequential scan and maps page/heading blocks to ranked original source sentences. It retains provenance as document ID, page, section and source text. Quick overview reduces the mapped entries into contiguous groups, keeping every source section represented by its most salient sentence. Detailed summary retains up to five selected statements per section; section-wise summary retains up to two. This is hierarchical extractive summarization, not an LLM-generated full-document paraphrase. All readable pages are scanned; condensation does not preserve every fact.

Concept extraction builds a topic/subtopic index from source headings, highlights explicit definitions, technologies/tools statements, technical abbreviations and mixed-case identifiers, and retains important source statements. Notes organize source explanations, points, explicit definitions, source examples and takeaways. Missing definitions or examples are omitted rather than invented. Source wording is preserved; no external knowledge is added. The foundation uses zero LLM or embedding calls for all learning actions, so it does not load another model or compete for generation tokens.

`learning_api.py` exposes:

- `POST /api/learning/jobs` with `documents`, `kind` (`summary`, `concepts`, `notes`) and `mode` (`quick`, `detailed`, `sections`).
- `GET /api/learning/jobs/{id}` for stage/count progress, terminal status and completed artifact.
- `POST /api/learning/jobs/{id}/cancel` for cancellation.

Jobs run in a daemon worker thread. They share the existing local processing lock, rejecting duplicate/overlapping learning or chat requests with HTTP 429. Progress records actual page/section processing. Cancellation is checked between pages, mapping and assembly; result publication shares the cancellation lock. Errors and cancellation expose no partial artifact. Completed results are revalidated against current document signatures before serving.

The central `BoundedCache` now includes a learning cache: 24 entries, 8 MiB serialized budget and 15-minute TTL. Keys include algorithm version, explicit ordered selection, storage/content/stat/revision signature, kind and mode. Existing upload/index/delete invalidation clears this cache. Jobs retain at most 12 records and expire after 15 minutes. These are process-local, memory-only caches, not new user databases.

The Learning tab follows the existing dark/green design language. Its explicit document picker shares saved chat scope, supports one or two PDFs, exposes the three summary modes and all three actions, and includes progress, cancellation, Copy content and clickable source references opening the existing viewer. Mode and result metadata are shown beside the output. Changing document scope clears the displayed artifact; unavailable sources hide the result. Chat messages remain in the parent workspace state when switching tabs. Learning artifacts are regenerated or served from memory cache after returning/reloading; they are not persisted to chat history.

Hard bounds: 256 selected pages, 1,000,000 text characters, 512 source blocks, 300,000 output characters and a cooperative 180-second task budget. Requests exceeding a bound fail with an explanation and save no partial artifact. Existing upload size and selected-document validation remain in force.

## 5 Files modified after the P0 checkpoint

| File | Purpose |
|---|---|
| `backend/services/learning.py` | Page scan, hierarchical extractive summaries, concepts, notes, provenance and bounds |
| `backend/learning_api.py` | Background jobs, progress, cancellation, duplicate protection and result validation |
| `backend/services/cache.py` | Bounded learning cache and shared mutation invalidation |
| `backend/main.py` | Register learning routes and identify local version 0.4.0 |
| `backend/tests/test_learning.py` | Ten learning regression tests |
| `backend/benchmarks/learning_acceptance.py` | Reproducible synthetic HTTP acceptance and timing checks |
| `frontend/src/LearningWorkspace.jsx` | Learning controls, polling, cancellation, copy and citation navigation |
| `frontend/src/App.jsx` | Chat/Learning switch and reuse of selection/viewer |
| `frontend/src/App.css` | Learning styles and topbar wrapping |
| `scripts/Start-PDF-Intelligence.ps1` | Require matching 0.4.0 backend when starting/reusing |
| `DEVELOPMENT.md`, `SETUP.md`, `LEARNING_FOUNDATION.md` | Current status and acceptance instructions |

No dependency was added. P0 files and checkpoint details are inventoried in `P0_STABILITY_REPORT.md`. PDFs, raw timing records and runtime data remain ignored by Git.

## 6 Tests and benchmark results

- Combined backend suite: **41 tests passed** — all 31 P0 tests retained plus ten learning tests. Backend compilation passed.
- Frontend: **3 existing stream/recovery tests passed**. Production build and oxlint passed without warnings after fixing a render-time ref access.
- Process-state regression passed for nested, flat, invalid and empty records.
- Real HTTP Learning acceptance: **10 artifact cases, 2 invalid-scope checks, real cancellation and selected-pair recovery passed**. The runner uses only the synthetic library on port 18001.

Learning regressions cover short, long and multi-section sources; tables; all modes; definitions, examples and tools; final-page coverage; explicit scope and selected pairs; citation IDs; empty/missing/duplicate selections; blank pages; every hard budget; cache scope/kind/mode/content invalidation; deletion; progress; duplicate rejection; cancellation; source changes during processing; failure recovery; and inaccessible completed jobs after a document changes.

The long unit fixture has 40 unique page markers and checks every marker in the quick artifact. The real long fixture has 40 pages and 120 source sections; final-page marker `CEDAR-040` is asserted. No mocked embeddings/generation are used by the HTTP Learning runner; it reads previously ingested synthetic PDFs, and its artifacts require no model calls. Unit fixture ingestion uses synthetic embeddings to avoid model/network dependence.

Final fresh-run observations, including HTTP polling overhead:

| Artifact | HTTP time | Processing time | Cache |
|---|---:|---:|---|
| Technical report quick overview, 3 pages | 208.9 ms | 98.8 ms | Miss |
| Same overview repeat | 82.2 ms | 13.1 ms | Hit |
| Technical report detailed summary | 128.5 ms | 51.3 ms | Miss |
| Technical report section-wise summary | 112.6 ms | 55.1 ms | Miss |
| Technical report concepts | 121.8 ms | 57.9 ms | Miss |
| Technical report notes | 111.9 ms | 36.6 ms | Miss |
| One-page memo overview | 111.9 ms | 38.1 ms | Miss |
| Two-page resume notes | 87.2 ms | 31.3 ms | Miss |
| Forty-page quick overview | 413.3 ms | 352.7 ms | Miss |
| Forty-page study notes | 474.8 ms | 388.3 ms | Miss |
| Real long-job cancellation to terminal state | 71.3 ms | — | No result |
| Two-document notes after cancellation | — | 82.9 ms | Miss |

All artifact cases reported zero generation requests. Timings are individual observations on this computer, not SLAs. The browser UI polls at 250 ms, so its perceived completion can include that additional delay. Raw evidence: `.test-storage/learning-foundation/acceptance.json`.

The normal backend reports 0.4.0, connected Ollama and 25 indexed chunks. Existing PDF accessibility, Learning route registration and empty-scope chat smoke passed after loading the foundation. The isolated test server is stopped after acceptance.

## 7 Manual UI acceptance instructions

Open `http://127.0.0.1:8000` and reload to load the rebuilt frontend. Choose **Learning** in the topbar. The normal backend is already running the foundation.

1. Choose one or two PDFs. With no explicit selection, confirm actions are disabled and the picker asks for documents. Confirm a third selection is rejected.
2. Choose **Quick overview** and **Generate Summary**. Check that coverage lists all readable pages and references span early, middle and final sections. Compare representative statements to the PDF.
3. Repeat to check the Cached label, then try **Detailed summary** and **Section-wise summary**. Check mode labels and differing detail levels.
4. Use **Extract Key Concepts**. Check the heading index, important facts, technologies and any explicit definitions against the original source. Use **Generate Study Notes** and check explanations, examples, points and takeaways. PDFs without explicit examples should not gain invented ones.
5. Open citations from multiple pages; check the existing viewer, Previous/Next, zoom and expand/split controls. Use **Copy content**, paste into a local editor, and verify readable Markdown and references.
6. Switch document selection. Confirm the previous artifact disappears. Generate from the second selection and verify no unrelated content. For a selected pair, confirm headings/citations preserve document identity.
7. On a larger PDF, start a task and choose **Cancel learning task** while running. Expect no partial displayed result and a working Generate action afterwards. Very small tasks may finish before cancellation reaches them; a completed artifact at that boundary is expected.
8. During processing, confirm the viewer can be opened/navigated. Duplicate generation controls should be disabled. Another client attempting concurrent chat/learning should receive a busy response.
9. Switch back to **Chat** and confirm the prior transcript is intact. Ask a grounded question, use its citations, then return to Learning. Existing chat streaming/cancellation behavior should still work.
10. On disposable synthetic files, upload an updated version, choose its new ID and regenerate. Confirm old and new content remain isolated. Delete only a disposable selected PDF and verify old jobs/citations cannot serve it.
11. Check narrow and wide viewport layouts, keyboard navigation, focus, copy permissions and errors after stopping/restarting the backend.

For reproducible synthetic-only testing, use the retained corpus rather than personal files:

```powershell
$env:PDF_INTELLIGENCE_STORAGE = Join-Path (Get-Location) '.test-storage/p0-acceptance-bbea3482'
& .\scripts\Start-PDF-Intelligence.ps1 -Port 18001 -NoBrowser
.\.venv\Scripts\python.exe backend\benchmarks\learning_acceptance.py
```

Open `http://127.0.0.1:18001`. The Technical Report fixture states target rate 240, peak result 225, retention 72 hours and recovery 45 seconds across pages 1–3. The Operations Memo states 14 days. The Long Report has 40 pages and numbered audit markers. These make missing final-page information and scope leakage easy to spot.

After testing:

```powershell
& .\scripts\Start-PDF-Intelligence.ps1 -Port 18001 -Stop
Remove-Item Env:PDF_INTELLIGENCE_STORAGE
```

Automated reproduction:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s backend\tests -v
.\.venv\Scripts\python.exe -m compileall -q backend
npm.cmd --prefix frontend test
npm.cmd --prefix frontend run lint
npm.cmd --prefix frontend run build
& .\scripts\Test-Process-State.ps1
```

## 8 Known limitations

- This foundation is extractive. It does not synthesize new semantic explanations, infer unstated definitions, deduplicate equivalent concepts across sections, or semantically classify every technical term. This avoids unsupported content and unnecessary CPU generation; more polished semantic synthesis would require separate measured accuracy validation.
- Heading and technical-term detection are heuristics. Unusual layouts can fall back to page-level headings; multi-column tables/formulas and ambiguous extraction order need a broader corpus. Tables retain source rows/values, not reconstructed spreadsheet relationships.
- All readable pages are scanned within the explicit bounds, but a condensed artifact can omit secondary facts within a section. The coverage list is scan coverage, not a guarantee that every fact appears in the summary.
- OCR remains unsupported. Blank/image-only pages are counted, not inferred. Exceeding a bound returns an actionable error rather than silently truncating the document.
- Artifacts/jobs are memory-only and process-local. Restart clears them; revisiting Learning can require regeneration. Central invalidation currently clears all learning cache entries on library mutation, including unrelated documents. Multiple backend processes must not share writable storage.
- Cancellation is cooperative between native page operations; it cannot interrupt a currently blocked native extraction call. The existing global PyMuPDF lock can briefly serialize viewer rendering with a scan.
- No new browser screenshot or visual interaction result is claimed: local browser access was unavailable in this chat. Build/lint, API and regression results do not establish layout, clipboard permissions, focus behavior or full browser compatibility. The checklist above is the acceptance gate.

## 9 Remaining pending tasks

Complete manual UI acceptance, record any layout/copy/navigation defects, and review extractive output quality on authorized representative documents. The foundation diff is intentionally available for review separately from the stable P0 checkpoint. Broader complex-layout, multilingual and near-limit memory testing remain pending. A semantic polishing layer is not part of the implemented extractive path and must not be presented as tested.

Quiz generation, flashcards, adaptive interview, personalized schedules, cloud deployment and external knowledge retrieval remain unimplemented as requested. Stop here for acceptance; no subsequent milestone work has started.
