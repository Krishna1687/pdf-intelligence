# Autonomous upgrade development record

**Current local work: v0.4.1 Hybrid Learning.** Fast Mode remains extractive; Deep Learning adds explicit semantic actions through the existing local model. v0.4.0 is checkpointed at `81e8464`, tag `checkpoint/learning-foundation-20261201`. See [HYBRID_LEARNING.md](HYBRID_LEARNING.md) for grounding, bounded generation, tests, timings and pending visual acceptance. Earlier records below are historical.

**Current local foundation: v0.4.0 Learning Intelligence.** P0 is finalized in commit `9eacf44`, tag `checkpoint/p0-stable-20261201`. See [LEARNING_FOUNDATION.md](LEARNING_FOUNDATION.md) for the page-aware extractive learning architecture, tests, measured performance, limitations and manual UI acceptance gate. Learning changes remain separate from that stable checkpoint. The older milestone records below are historical.

**P0 stability acceptance, 1 December 2026:** see [P0_STABILITY_REPORT.md](P0_STABILITY_REPORT.md) for confirmed fixes, 31 backend regressions, 3 frontend tests, 34 real synthetic acceptance checks, performance comparisons and the review gate before v0.4.0. The application version remains 0.3.1; no release or Learning Intelligence implementation was started.

**Current optimization milestone: v0.3.1.** See [PERFORMANCE.md](PERFORMANCE.md) for the Turbo routing, caching, streaming/cancellation, current measurements, 22-test regression suite and modified-file inventory. The record below describes checkpoint `57dea06`; its future streaming/validation items have since been implemented by the Turbo optimization. Learning modes and full-document summaries remain outside this task.

## Scope of this milestone

Preserve the v0.1 application and the existing uncommitted conversation-memory implementation; stabilize conversation/document isolation first. This milestone provides the v0.2 conversation foundation, an integrated locally rendered PDF viewer, production frontend serving and a Windows launcher. It does not claim that all requested phases have been completed.

## Changes by file

- `.gitignore`: exclude private PDFs, database sidecars, model weights, credentials, runtime and test data.
- `backend/services/paths.py`: shared storage root; explicit environment override for isolated tests.
- `backend/services/chat_history.py`: additive SQLite migrations, persisted selection, scope versions, bounded memory queries, direct conversation lookup and atomic message-pair/title saving.
- `backend/conversation_api.py`: create/update/restore selection; validate IDs; use persisted scope by default; reject unavailable documents; isolate scoped history; serialize inference; return actionable timeout/disconnection/conflict errors.
- `backend/services/document_manager.py`: validate registered PDFs; reject traversal/symlinks; expose original filenames; preserve duplicate detection and transactional upload cleanup.
- `backend/services/vector_store.py`: distinguish all from no documents, strict per-document filters, refuse unavailable selected indexes.
- `backend/services/rag_engine.py`: skip unnecessary rewriting for standalone questions, fair evidence allocation between selected documents, enforce evidence membership, bound passages, strengthen attribution/classification rules, schema-constrained source references with literal quote validation, remove private question logging.
- `backend/services/evidence.py`: exact comparison of explicitly labelled resume skill and course topic sections; keep spoken languages and certifications outside skill matching.
- `backend/services/pdf_parser.py`: page counts and bounded single-page PNG rendering; serialize PyMuPDF access.
- `backend/main.py`: loopback health identity, safe registered-PDF/page serving, external-origin write protection and local-host validation, consistent errors and production static frontend serving.
- `frontend/src/App.jsx`, `frontend/src/App.css`: persist/restore scope, reset scope for new chats, retain unavailable selections, suppress duplicate submissions, timeouts, split PDF workspace, clickable source references, page/zoom controls, expand/collapse and responsive overlay.
- `frontend/index.html`, `frontend/public/favicon.svg`: application branding.
- `backend/requirements.txt`: direct dependency versions from the installed environment.
- `backend/tests/test_integration.py`: synthetic isolated regression suite.
- `backend/tests/live_smoke.py`: optional real Ollama synthetic accuracy checks and UI fixtures.
- `scripts/Start-PDF-Intelligence.ps1`, `Start-PDF-Intelligence.cmd`, `Stop-PDF-Intelligence.cmd`: dynamic startup, prerequisites, model/health/port checks, build freshness, ownership records and guarded shutdown.
- `SETUP.md`: exact startup, second-computer setup, development/test commands and practical limitations.

## Checkpoints

- Original stable checkpoint: `052091b` (`v0.1.0`).
- Pre-upgrade source checkpoint: `81d461d`, tag `checkpoint/pre-upgrade-20261130`. This preserves the user's original conversation-memory changes and adds privacy exclusions. No private documents or data were committed.
- Tested implementation checkpoint: see `git log -1` and tag `checkpoint/conversation-viewer-20261130` after final verification.

## Remaining roadmap, in priority order

1. Strengthen evidence validation with per-claim semantic checks and evaluate a larger synthetic accuracy corpus. Literal quote checks establish traceability but cannot prove factual entailment. Expand section-aware comparison beyond clearly labelled resume/course layouts and improve systematic coverage for broad questions without unbounded context.
2. Validate the rendered viewer across Edge/Chrome and Electron. Current PyMuPDF page rendering works in the embedded browser, including citation page navigation, page counts and zoom. Add selectable text, search and accessible text overlays; evaluate a bundled PDF.js renderer only if those features justify a new dependency.
3. Implement **Phase 4** as real intelligence modes: systematic full-document map/reduce summaries with cached per-section work, bounded background processing and progress/cancellation; study plans; concept explanation; interview preparation; persisted quizzes with answer evaluation; flashcards; structured comparisons; resume/skill-gap analysis. Current quick-action buttons remain prompt shortcuts, not these complete modes.
4. Add streaming only after defining atomic completion, cancellation and interrupted-response persistence. Add indexing progress/background jobs and memory/time benchmarks on the Ryzen laptop.
5. Validate the launcher on a clean second Windows machine: missing Python/dependencies/models, starting an initially stopped Ollama, concurrent starts, cold startup, browser opening and PID-reuse behavior. Existing-port conflict detection, isolated startup/reuse and owned shutdown have been exercised on this computer. Do not replace or stop user-owned processes.
6. Finish version acceptance checks, then consider Electron packaging. No model upgrades, cloud dependencies, publishing or installer work is authorized or performed by this milestone.

## Test record

The isolated integration suite contains 14 tests covering upload/duplicate validation, additive/idempotent migration, selection restoration through fresh clients and a fresh Python process, strict single-document retrieval, both-document comparison evidence, invalid/missing IDs, retained deleted selections, CRUD/cascade deletion, bounded scoped memory, conversation isolation, atomic failure behavior including rollback after the first insert, grounded prompt boundaries, citation-ID and literal-quote validation, contextual rewriting, registered PDF/page serving, render limits, exact skill comparison, external-origin/host protection and busy inference rejection.

The suite runs against real temporary Chroma/SQLite/PyMuPDF components, with synthetic embeddings and generation mocks. Build and mocked tests alone do not establish model accuracy or PDF renderer compatibility.

Observed checks on this computer:

- Frontend production build and oxlint completed successfully. Backend compilation completed successfully.
- Real Ollama embeddings and Qwen generation on synthetic two-page resume/course fixtures: correctly separated Python/SQL, English/Hindi, AWS certification and unstated work experience; answered a contextual follow-up with citations; abstained on an absent phone number. An initial generated comparison overstated the lack of overlap; the exact section-matching path was then added and verified with real embeddings to return Python shared, Kubernetes course-only, SQL resume-only, with per-document references. This small corpus does not establish general accuracy.
- Structured source output uses Ollama's existing [JSON schema format support](https://ollama.com/blog/structured-outputs); exact supporting quotations are checked locally. No extra inference call or model is needed for validation.
- Embedded-browser testing: old chat and selection restored after reload; a new chat cleared the prior selection; choosing a PDF before the first message created and persisted the chat/scope; a source-2 citation visibly rendered page 2; Previous navigated to page 1; zoom and expand/split controls updated the viewer; desktop 1440x900 split view and mobile 390x844 layout were inspected. The mobile page had matching client/scroll widths, with no outer horizontal overflow.
- Native embedded-PDF rendering was blank in the test browser, so it was replaced by bounded PyMuPDF page images. The final viewer visibly displayed the expected certification/work-experience text on page 2 and skill/language text on page 1.
- Launcher detected an older backend on production port 8000 and refused to stop/replace it. The updated server started successfully on port 18000 using `.test-storage/live/`. Repeated startup reused the same backend PID. Guarded stop terminated only the recorded test backend; a socket check confirmed test port 18000 closed, and health checks confirmed the original backend and Ollama remained running. The isolated test server was stopped after verification.

Untested: clean-computer dependency installation, automatic Ollama launch from a stopped state, browser auto-open through the launcher (`-NoBrowser` was used during checks), concurrent-launch stress/PID-reuse simulation, cross-browser coverage, and long-document/model memory benchmarks. No streaming or Phase 4 learning-mode acceptance is claimed.
