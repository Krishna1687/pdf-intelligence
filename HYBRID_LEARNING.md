# PDF Intelligence v0.4.1 hybrid learning

## Final technical validation before v0.5.0 (2026-12-01)

Reviewed the working implementation and diff. Added a regression rejecting reversed negation in generated claims; this supplements the existing role, identity, numeric and quotation guards. Concept evidence now includes at most one neighboring statement on either side within an explicitly matching section, capped at eight statements and the existing 2,200-character groups/eight-call budget. Validation was not relaxed. Algorithm cache version is `hybrid-v4`.

Repeated all 50 backend tests, all 3 frontend tests, lint and production build successfully. Safely restarted the launcher-owned backend; the normal application still reports 25 indexed chunks and unchanged existing document metadata. Local browser discovery still reports unavailable, and native Edge inspection timed out. Visual acceptance remains pending; follow the checklist below.

Real local-model quality probes used two synthetic technical reports: the existing Cedar/queue report and a separate two-page pressure-controller report. First uncached requests: queue 57.49 s (6.46 s load, 24.34 s prompt, 26.44 s token generation); SQLite 37.45 s (0.015 s load, 9.92 s prompt, 27.20 s generation); controller 45.15 s (0.010 s load, 14.40 s prompt, 30.45 s generation). Queue cached repeat: 49.1 ms and zero inference. Fast summary/concepts/notes in that run: 90.1/34.7/26.4 ms (individual observations, not controlled speedup claims).

Human inspection of all three answers: queue retained one supported definition with the correct source/page, but no interpretation. SQLite and controller retained no generated claims and safely displayed original cited evidence. Thus whole-group fallback occurred in 2/3 distinct concept requests; 1/3 retained a generated fact and 0/3 retained a pedagogical interpretation. All displayed source statements/citations matched the selected synthetic document. Bounded neighboring context and structured generation did not establish improved semantic teaching quality. Raw/derived records are ignored under `.test-storage/hybrid-learning/v041-final-*` and `.test-storage/semantic-quality/quality.json`.

The SQLite benchmark originally exited on an incorrect recorder assumption that fallback responses should cache. Its second run also fell back (26.61 s); this is not counted as a successful cached result. The recorder now checks that unvalidated fallbacks remain uncached. Safe fallback is intentional; no critical grounding/data-integrity/stability defect remained in these observed cases. Semantic richness remains a material quality limitation. No assertion of general semantic entailment or visual acceptance is made. The v0.4.1 checkpoint is a technically validated, conservative implementation with these limitations.

This milestone extends the existing Learning workspace with optional local semantic generation. Fast Mode remains the default extractive route and makes no model calls. Deep Learning requires an explicit action. No new application, model, paid service or external knowledge retrieval was introduced.

## v0.4.0 finalization and checkpoint

Reviewed `LEARNING_FOUNDATION.md`, the entire uncommitted foundation diff and its new source/tests. Repeated all 41 backend tests, 3 frontend tests, production build and lint successfully before committing.

- Local v0.4.0 commit: `81e8464`.
- Local tag: `checkpoint/learning-foundation-20261201`.
- P0 remains preserved at `9eacf44`, tag `checkpoint/p0-stable-20261201`.
- Existing branch retained: `feature/conversation-memory`.

Browser access was checked again and the tool reported that local browser access is unavailable for this chat. No new layout, scrolling, responsiveness, citation navigation, loading/cancellation interaction, clipboard or chat/viewer visual acceptance is claimed. The precise manual checklist below remains the visual acceptance gate. The v0.4.0 checkpoint records automated/API validation with that limitation explicitly documented.

## Fast Mode and Deep Learning Mode

Fast Mode uses the unchanged full-document extractive implementation. Opening a document, switching learning mode/level or selecting a concept does not trigger semantic generation. Extract Key Concepts remains deterministic in either mode and supplies a selector of concepts actually found in the authorized PDFs.

Deep Learning reuses the existing Qwen 2.5 3B runner through `rag_engine.call_ollama`, including its streaming HTTP transport, cancellation and timing instrumentation. It does not load an additional model or query embeddings. The UI uses genuine job progress rather than displaying unvalidated model tokens.

Available Deep actions:

- **Explain Concept:** choose a concept from the extracted list and Beginner, Intermediate or Advanced. The selected level controls the prompt, language and output budget. Definitions, principles and examples are limited to evidence actually available.
- **Semantic Summary:** Quick overview, Detailed summary or Section-wise summary.
- **Intelligent Study Notes:** document facts, supported explanatory restatements, topic headings, source examples, relationships and takeaways.
- **Concept Relationships:** a readable list of explicit relationship statements, with citations; co-occurrence alone does not create a dependency edge.

Generated facts, explanatory interpretations and takeaways have separate response fields and rendered headings. Original source examples and explicit relationship statements are added directly from source text. A page-reference index preserves filename/page mappings when content is copied as Markdown.

## Evidence, coverage and validation

The semantic service reuses the existing full-document artifact, its cache and original page/section provenance. It maps ranked original statements from every source section into bounded groups. It never summarizes a document exclusively from top-k vector retrieval. Concept explanations use literal matches within the selected full-document evidence, not unrelated documents or external knowledge.

Groups contain at most approximately 2,200 evidence characters including attribution overhead. Long statements are split with original provenance. Source IDs and document identities remain stable across groups. All summary modes batch compatible sections by context size; section-wise rendering preserves section labels without requiring a separate model call for every heading.

For summaries/notes, any source section omitted by the validated semantic claims receives an original factual statement under Additional document facts. This was added after a long-document regression showed that passing a final page to the model alone did not guarantee the final-page fact appeared in the answer. The 40-page regression now checks the final marker in rendered output for both quick and section-wise summaries.

Each generated claim requires a source ID allowed in its evidence group and an exact contiguous supporting quotation found both in that group's input and in the original source. Further conservative checks reject new numerical values, units, capitalized identities/tools, unsupported number words, new relationship predicates, arrival-order/FIFO/LIFO inferences and stronger guarantee claims. Facts require substantial lexical support. These checks can reject a valid paraphrase; the application favors retained source evidence over an unverified explanation.

A second real-model concept test produced the incorrect self-relationship “SQLite uses SQLite” from “the queue uses SQLite.” Added subject/object alignment and repeated-identity checks, with regressions for self-relations and reversed transfer direction. Offline revalidation of the captured real output confirmed that the false relationship is removed and original evidence is returned, with no additional inference. This negative case is not counted as a successful semantic explanation; see `sqlite-revalidated.json`.

During real-model review, Qwen inferred arrival order from an ordered buffer and added unsupported guarantees. Those claims prompted new guards/regression cases. An early detailed-summary attempt fell back to excerpts rather than publishing unsupported prose. The later action run completed with at least one validated claim in every group. No support checks were relaxed merely to make benchmarks pass, and no automatic generation retry was added.

These are provenance and conservative claim checks, not a general semantic entailment proof. A supported quote does not prove every possible paraphrase. Review interpretations against the PDF. Deep output can remain mostly factual when the model's proposed interpretations are rejected; it does not invent missing mechanisms to make an explanation appear richer.

## Performance, cache and cancellation protections

- Same local chat model, temperature 0 and 4096-token context.
- Up to 384 generated tokens for beginner concept explanations; otherwise up to 512.
- At most 3 claims per group and 8 generation calls per job. Over-budget requests fail before inference and suggest Fast Mode or a smaller selection.
- A cooperative 600-second Deep job budget; Fast retains its existing 180-second budget. Native/network operations retain their own timeouts.
- Existing single processing lock prevents concurrent chat/learning inference and duplicate jobs. HTTP 429 is returned while busy.
- Existing cancellation interrupts the streaming local-model request. No partial artifact is published on cancellation, error or source mutation.
- New semantic LRU cache: 16 entries, 8 MiB serialized budget, 15-minute TTL. Keys include algorithm version, explicit document selection, content/stat/library revision signature, learning mode, action, summary mode, explanation level, concept, model tag and relevant context/output/thread/batch/temperature settings.
- Upload/index/delete invalidation clears the semantic cache. Files and scope are revalidated before cache reuse and publication. Whole-group validation fallbacks are not cached as semantic results.
- The existing Fast cache is separate. Semantic cache hits report zero generation calls for the current request.

The existing PDF scan and output bounds remain in force. No GPU settings, model weights, context size or dependencies were changed. Semantic artifacts and jobs remain memory-only and process-local.

## Implementation inventory

| File | Change |
|---|---|
| `backend/services/semantic_learning.py` | Concepts, bounded semantic evidence grouping, levels, generation, support checks, original-fact coverage, relationships and semantic cache |
| `backend/learning_api.py` | Optional `learning_mode`, `level`, `concept`; explain/relationship actions; Deep job budget; actionable model failures |
| `backend/services/cache.py` | Separate semantic cache and central invalidation |
| `backend/main.py` | Local version 0.4.1 |
| `frontend/src/LearningWorkspace.jsx` | Fast/Deep selector, explanation level, extracted-concept selector and explicit semantic actions |
| `frontend/src/App.css` | Wrapping and width bounds for added controls |
| `scripts/Start-PDF-Intelligence.ps1` | Matching backend version check |
| `backend/tests/test_semantic_learning.py` | Nine hybrid regression tests, with multiple grounding/boundary assertions |
| `backend/benchmarks/hybrid_learning.py` | Synthetic-only Fast/Deep timing and raw-output inspection |
| `backend/benchmarks/hybrid_http.py` | Real HTTP model cancellation, busy rejection, grounding and cache verification |
| `LEARNING_FOUNDATION.md`, `DEVELOPMENT.md`, `SETUP.md`, `HYBRID_LEARNING.md` | Checkpoint status and manual acceptance instructions |

The public API remains the same job endpoint family. New request fields are optional; existing clients default to Fast Mode. Explain and relationship actions require explicit Deep mode. An explanation concept is validated against the selected document's extracted candidates before generation.

## Automated and real-model validation

- **50 distinct backend tests passed:** all 41 existing tests retained, plus 9 hybrid tests. An imported helper initially caused duplicate test discovery; this was corrected before recording the distinct count.
- **3 existing frontend regression tests passed**, along with production build and lint. No browser interaction test is implied by those results.
- Backend compilation and guarded process-state regression passed.
- Unit coverage includes default zero-call Fast behavior, all explanation levels, level/config/document cache isolation, all summary modes, selected pairs, invalid concepts and modes, malformed model output, unsupported citations/quotes/numbers/units/identities/examples/ordering/dependency claims, cancellation, mutation/deletion, failure recovery, bounded long-document batching and final-page preservation.
- Real local-model runs exercised explanations at all three levels, summary modes, study notes and relationships on synthetic technical evidence. The initial failure and subsequent fallback/guard changes are retained in local raw records; they are not hidden as passing semantic output.
- Real HTTP checks exercised deterministic concept extraction, an in-flight Deep cancellation, duplicate learning/chat rejection, subsequent successful explanation, quote/source membership and semantic cache reuse.

Observed timings during validation, measured on this CPU with synthetic evidence:

| Operation | Observation |
|---|---:|
| Fast summary/concepts/notes, initial isolated run | 38.8 / 40.8 / 52.6 ms; zero model calls |
| Initial first Deep beginner explanation, including model loading | 82.30 s; one generation |
| Same initial explanation cached | 74.1 ms; zero generation |
| Intermediate explanation during level sweep | 63.82 s; one generation |
| Advanced explanation during level sweep | 67.25 s; one generation |
| Detailed semantic summary after support-coverage fixes | 41.70 s; one generation |
| Intelligent notes during action sweep | 57.03 s; one generation |
| Relationship action during action sweep | 38.21 s; one generation |
| Section-wise summary before batching | 83.26 s; three generations |
| Section-wise summary after batching | 48.27 s; one generation |
| Fixed-field HTTP queue explanation | 44.14 s; one generation |
| Same fixed-field HTTP request cached | 154.9 ms; zero generation |
| Fixed-field HTTP cancellation | 19.2 ms to cancelled terminal state |

These are individual observations across iterative validation, not a controlled speedup claim. Prompts/schema/guards were tightened during that work. The fixed-field HTTP smoke uses the fact/interpretation/takeaway schema and is recorded separately in `.test-storage/hybrid-learning/http-smoke.json`. The subsequent relationship-role guard was verified by regressions and offline revalidation of the captured SQLite error, rather than claiming another real-model HTTP rerun. Cold model loading, prompt evaluation and CPU token generation remain material. Large semantic documents can take minutes; Fast Mode remains the appropriate low-latency route.

The final queue example retained supported facts and source relationships but did not retain an explanatory interpretation. This is an observed quality limitation, not a claim that every Deep response provides a richer explanation. Level/config separation is verified; readability and pedagogical usefulness still require manual acceptance.

Raw synthetic-only records are ignored by Git under `.test-storage/hybrid-learning/`: `benchmark-initial.json`, `benchmark.json`, `final-actions.json`, `final-actions-raw.json`, `final-batched-sections.json` and `http-smoke.json`. The failed benchmark recorder attempt produced no claimed measurements; its recorder was corrected before the successful action run.

The later negative SQLite case and its captured raw output are in `sqlite-explanation.json` / `sqlite-explanation-raw.json`; corrected offline behavior is in `sqlite-revalidated.json`. A benchmark's structural success is not treated as a substitute for reviewing the actual answer.

## Manual acceptance checklist

Browser access is unavailable; perform these checks in the normal browser. They are pending until observed manually.

1. Open `http://127.0.0.1:8000`, reload, and choose Learning. At desktop and narrow/mobile widths, verify controls wrap, both the page and result scroll, and no control is clipped. Test keyboard focus as well.
2. Confirm Fast Mode is the default. Open/select a PDF, switch modes/levels and select concepts without choosing an action. No semantic request should start merely from those changes.
3. In Fast Mode, generate a summary, concepts and notes. Confirm zero generation calls and the existing source-grounded output. Check all three summary modes.
4. Choose Extract Key Concepts, select a concept from the resulting list, then choose Deep Learning Mode. Select Beginner and Explain Concept. Verify the definition, mechanisms and examples against the cited pages; document facts and interpretations should have separate headings when supported.
5. Repeat at Intermediate and Advanced levels. Verify level labels and distinct artifacts/caches. Unsupported details should be omitted or replaced with source evidence rather than invented.
6. Generate Semantic Summary in Quick, Detailed and Section-wise modes. On a multi-page PDF, check early/middle/final sections and Additional document facts. Section-wise output should retain section labels. Check the coverage and page-reference lists.
7. Generate Intelligent Study Notes and Concept Relationships. Confirm examples actually appear in the PDF and relationship statements preserve their direction/negation. Mere co-occurrence must not create a dependency.
8. Repeat an identical Deep request. Confirm Cached and zero generation calls. Change level, selection or action and confirm the cache does not cross those boundaries.
9. Start a Deep request and cancel while its generation progress is visible. Expect no partial artifact, restored Generate controls and a successful subsequent request. Small completed tasks may win the completion/cancel race; a completed result at that boundary is expected.
10. Open citations from each output type. Confirm correct PDF/page, Previous/Next, zoom and expand/split behavior. Copy content to a local editor and verify the page-reference index remains readable outside the app.
11. Switch back to Chat. Confirm the previous transcript, selected scope, PDF viewer, chat generation and cancellation still work. Concurrent processing should show a busy response rather than launch another generation.
12. Use only disposable synthetic files for update/deletion checks. New content should get a new document ID, invalidated semantic artifacts should not be reused, and deleted sources should not open/search through old jobs.

For isolated synthetic acceptance:

```powershell
# Creates/uses only .test-storage/hybrid-learning and the existing local models.
.\.venv\Scripts\python.exe backend\benchmarks\hybrid_learning.py --quick
$env:PDF_INTELLIGENCE_STORAGE = Join-Path (Get-Location) '.test-storage/hybrid-learning'
& .\scripts\Start-PDF-Intelligence.ps1 -Port 18001 -NoBrowser
.\.venv\Scripts\python.exe backend\benchmarks\hybrid_http.py
```

Open `http://127.0.0.1:18001` for the synthetic PDF. It defines a queue as an ordered event buffer, states collector-to-queue transfer, SQLite durable storage and 72-hour retention, and includes a sensor example. It does not establish FIFO/LIFO or arrival-order semantics.

After testing, stop only the isolated server and clear the override:

```powershell
& .\scripts\Start-PDF-Intelligence.ps1 -Port 18001 -Stop
Remove-Item Env:PDF_INTELLIGENCE_STORAGE
```

Full automated reproduction:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s backend\tests -v
.\.venv\Scripts\python.exe -m compileall -q backend
npm.cmd --prefix frontend test
npm.cmd --prefix frontend run lint
npm.cmd --prefix frontend run build
& .\scripts\Test-Process-State.ps1
```

## Remaining limitations and review boundary

Visual browser acceptance remains pending. Deep paraphrases still require source review; the local model may omit information or offer interpretations that conservative validation discards. Named-entity and lexical guards are primarily English-oriented and are not an NLI model. Exact source quotations and deterministic relationship lists improve traceability, not universal semantic correctness.

The 40-page semantic coverage test uses generation mocks; it does not establish real-model long-document quality or latency. Real semantic timing/accuracy checks used a deliberately small synthetic technical PDF. Existing OCR, complex-layout, memory-only cache and single-backend limitations remain. Replacing model weights under the same tag requires restarting the backend to clear process-local caches.

No quiz, flashcards, adaptive interview, personalized scheduling, external knowledge or cloud deployment was added. v0.4.1 remains a separate reviewable working diff after the local v0.4.0 checkpoint. No push, release or deployment was performed. Complete manual acceptance before treating the new visual flow as verified.

The normal local backend was safely restarted with the final guards and reports version 0.4.1, connected Ollama and the original 25 indexed chunks. Both existing PDF identifiers were preserved; their info endpoints were verified during runtime validation. The isolated port-18001 test server was stopped. No semantic generation was run against production documents during acceptance testing.
