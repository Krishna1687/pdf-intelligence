# PDF Intelligence v0.5.0 — Quiz and Assessment Intelligence

## 1. v0.4.1 finalization

Read `HYBRID_LEARNING.md`, reviewed the implementation and working diff, repeated all 50 backend tests, 3 frontend tests, lint and production build. Added reversed-negation rejection to the existing conservative semantic validator and a regression case. Concept explanations now include bounded neighboring statements inside explicitly matching source sections; existing quotation, identity, role, numerical and inference guards remain intact. No major model or architecture replacement was made.

Safely restarted v0.4.1 and verified both original PDFs, their info endpoints, unchanged library metadata and 25 indexed chunks. No critical grounding, data-integrity or stability defect remained in the observed probes. Browser discovery reported local browser access unavailable; native Edge inspection timed out. Visual acceptance is explicitly pending.

## 2. Git checkpoint

- P0: `9eacf44`, `checkpoint/p0-stable-20261201`.
- v0.4.0: `81e8464`, `checkpoint/learning-foundation-20261201`.
- Finalized v0.4.1: `dfb424a46788ea271afd2d107160500121c26308`.
- New local checkpoint: `checkpoint/hybrid-learning-20261201`.
- Existing branch retained: `feature/conversation-memory`.
- v0.5.0 changes remain uncommitted for review. Nothing was pushed, deployed or released.

## 3. Semantic quality findings

Real local-model probes used the synthetic Cedar telemetry report and a separate two-page pressure-control report. These are quality observations, not a general accuracy estimate:

| Concept | Uncached elapsed | Retained generated claims | Whole-group fallback |
|---|---:|---|---|
| Queue | 57.49 s | One supported definition; no pedagogical interpretation | No |
| SQLite | 37.45 s | None | Yes |
| Controller | 45.15 s | None | Yes |

Thus 2/3 distinct concept requests fell back entirely; 0/3 retained an explanatory interpretation. Human review found the displayed source statements and page references matched the selected synthetic evidence. Bounded neighboring context and structured fields did not establish richer teaching quality. Unsupported arrival-order, SQL-specific and mechanism claims were rejected rather than published. The final queue cached repeat took 49.1 ms with zero generation calls.

Queue timing components were 6.46 s model load, 24.34 s prompt evaluation and 26.44 s token generation. SQLite/controller model load was approximately 15/10 ms, with prompt evaluation 9.92/14.40 s and token generation 27.20/30.45 s. CPU inference and prompt processing remain material. The SQLite recorder originally failed an incorrect cache expectation; fallback responses correctly remain uncached. This failed run is recorded, not counted as successful semantic output. See the final-validation section of `HYBRID_LEARNING.md` and ignored raw records under `.test-storage/hybrid-learning/` and `.test-storage/semantic-quality/`.

## 4. Quiz architecture

The new service extends the existing FastAPI/React application. It reuses registered document selection/version checks, full-document learning artifacts and cache, local Ollama transport/model instance, cancellation, the shared chat/Learning inference lock, page citations and the existing SQLite connection infrastructure. No new dependency, paid API or external knowledge source was added.

Fast Quiz makes zero embedding/generation requests. It scans the selected full-document artifact for explicit definitions, labelled facts, relationships and `If`/`When` conditions. It filters instruction-like lines, deduplicates subject slots and discards conflicting completions within a document. Topic selection uses actual extracted concept labels, with an empty topic list meaning the entire selected document scope.

Difficulty controls evidence eligibility:

- Beginner: definitions and labelled factual recall.
- Intermediate: explicitly stated relationships.
- Advanced: explicit source conditions and their outcomes, presented as application scenarios.

MCQs ask for an exact source completion, with 2–4 distinct options. Distractors come from different source slots; equivalent/containing alternatives are excluded. Conflicting completions are rejected. True/false assesses whether the source supplies a particular completion; it does not infer that a statement absent from the PDF must be false in the world. Blanks preserve the original source slot. Short answers use the same evidence with a rubric.

Deep Quiz uses the existing Qwen 2.5 3B model to select useful evidence IDs for conceptual/application frames. It does **not** trust free-form model-written questions, answers, explanations or distractors. Validated IDs are rendered through source-preserving question frames; answers and explanations are copied from their original source slots. Unsupported IDs, wrong types, duplicates and malformed JSON are rejected. This intentionally constrained semantic planner avoids the hallucination/latency problems observed in open prose generation. It is not an unrestricted reasoning-question generator.

Bounds: at most 240 extracted candidate slots; up to eight candidates and approximately 3,600 serialized evidence characters per batch; at most four model calls; 128 output tokens/call, temperature 0, 4096-token context, existing bounded thread/batch options. Planning stops once enough validated selections exist. Jobs have cooperative 180-second Fast / 600-second Deep budgets; existing transport timeouts also apply. Only explicit Generate invokes Deep processing.

Question counts are 5/10/15/20, with fewer returned when necessary. Fast notices explain insufficient eligible/unique evidence. Deep notices distinguish model selection/rejection and bounded planning from source insufficiency. Zero supported questions produces an actionable error and saves no assessment. No automatic retry or silent invented question fills the gap.

## 5. Assessment and scoring

MCQ/true-false compare submitted option IDs exactly. Blank answers normalize Unicode, case, whitespace and punctuation. Nonmatching possible alternatives remain pending manual review rather than receiving an automatic penalty.

Short answers accept normalized source wording. Explicit `and`/semicolon rubric points support partial credit for unambiguous subsets. Extra unsupported wording, negation changes or unrecognized paraphrases require manual review. This conservative rubric is not a semantic equivalence model. No LLM is called for scoring.

Finishing atomically records completion and results. Results include total/correct/incorrect/unanswered/partial/pending counts, earned/possible points, overall score, resolved-question score, accuracy among resolved attempts, topic/difficulty breakdowns and elapsed time. Time includes time away from the app; it is not an active-attention measurement.

When review is pending, overall score is `null`, explicitly provisional; uncertain answers do not silently count as wrong. After checking the cited page, the user may record zero/half/full credit through explicit manual self-review. This is persisted and labelled separately from automatic grading, with results recomputed. Completed sessions cannot accept ordinary answer edits. Repeated finish is idempotent.

Weak concepts/revision topics are inferred only from incorrect or partial responses in this assessment. Pending/unanswered items are not diagnosed as weak concepts. Recommendations are labelled as inferences, and link to the existing Learning workspace with the assessment documents and revision topic. No model runs merely by following that link.

## 6. Persistence, cache and isolation

An additive `quiz_sessions` table lives in the existing `storage/chat_history.db`. It contains UUID, status, created/updated timestamps and a private JSON snapshot of configuration, bounded question bank, answers, navigation index, revision, selected-file version, result and explicit manual grades. Existing conversation/message tables and rows are preserved.

Updates use SQLite transactions and optimistic revision checks. Concurrent-tab stale updates return 409 rather than overwrite answers. Starting a job twice returns the same assessment. Fresh-process regression verifies answers and navigation survive restart. Durable source versions use selected-file metadata/content-registered identity and storage root, excluding the process-local cache revision; unrelated cache invalidation/restarts do not invalidate saved sessions.

Before finish, the question-delivery API uses an explicit allowlist: ID, type, difficulty, topic, prompt and options. Correct-answer keys, rubric, explanation, quote and source excerpts are absent. The user's own submitted answers are returned for resume. Job status exposes counts/timings/configuration only, never private banks; assessment listing contains metadata only. Answer keys become available in the completed review. This is local self-assessment privacy, not an authenticated exam-security boundary against someone controlling the computer or original PDFs.

Quiz banks use a bounded 16-entry/8-MiB/15-minute RAM cache. Keys include algorithm version (`quiz-v3`), selected document versions/library revision, document/topic scope, generation mode, type, difficulty, count, model tag and relevant model options. Uploads/deletes/index changes invalidate this cache through the existing mechanism. Changed/deleted sources block old jobs/sessions from serving stale content. Unvalidated empty output is not cached. Each started assessment has isolated answers even when its bank was reused.

Stored question provenance keeps the exact supporting quote and page identity instead of copying entire source sections into every question. This bounds persistence/review payloads. Finished assessments remain in SQLite; the UI lists the most recent 100. Generation jobs expire after 15 minutes or backend restart; started assessments remain durable.

## 7. API endpoints

All endpoints retain existing loopback, host, origin and document-registration protections.

| Method | Endpoint | Purpose |
|---|---|---|
| POST | `/api/quiz/topics` | Deterministic selected-document topic discovery |
| POST | `/api/quiz/jobs` | Explicit bounded generation; 429 while processing is busy |
| GET | `/api/quiz/jobs/{id}` | Progress, terminal status, nonsecret counts/performance |
| POST | `/api/quiz/jobs/{id}/cancel` | Interrupt active generation |
| POST | `/api/quiz/jobs/{id}/start` | Idempotently create/start durable assessment |
| GET | `/api/quiz/sessions` | Recent assessment metadata |
| GET | `/api/quiz/sessions/{id}` | Resume or completed review |
| PATCH | `/api/quiz/sessions/{id}` | Versioned answer/skip/navigation save |
| POST | `/api/quiz/sessions/{id}/finish` | Atomic result calculation |
| POST | `/api/quiz/sessions/{id}/review` | Explicit versioned manual credit for uncertain answers |

Generation payload: `documents`, `topics`, `type` (`mcq/true_false/blank/short`), `difficulty` (`beginner/intermediate/advanced`), `count` and `mode` (`fast/deep`). Save requires current `revision`, `current_index`, optional `question_id`/`answer`/`skip`. Finish requires `revision`; review additionally requires `question_id` and `credit` (0, 0.5 or 1).

## 8. UI implementation

Quiz is a third workspace tab alongside Chat and Learning; the existing PDF panel remains shared. Configuration includes one/two documents, topic discovery/selection, type, difficulty, count and Fast/Deep mode. Generation shows actual job stages, progress and cancellation, followed by a Start assessment action.

Active assessments provide answer controls, Save, Previous/Next, Skip, numbered navigation, progress, Finish and Save & return. Submitted state/navigation live in SQLite. Every unsent draft is synchronously stored in browser local storage before the network save, isolated by assessment/question. Refresh or workspace navigation recovers that draft; acknowledged saves clear only matching drafts. A before-unload notice protects unacknowledged answers. Server conflicts/errors retain drafts. Browser storage must be enabled for unsent-draft recovery.

Results display measured counts/scores/breakdowns, inferred revision suggestions, full answer review, evidence, page citation buttons and manual self-review actions. Existing dark/green styling is extended with wrapping controls, scrollable content and responsive cards/tables. No visual redesign was performed.

Browser automation was unavailable and native inspection timed out. These UI statements describe implementation and automated/static checks; layout, interaction and accessibility acceptance are not claimed as visually verified.

## 9. Files modified

v0.4.1 finalization is captured in the checkpoint above, including `HYBRID_LEARNING.md`, semantic service/tests, benchmark probes and existing v0.4.1 working changes.

v0.5.0 adds:

- `backend/quiz_api.py` — bounded jobs and assessment routes.
- `backend/services/quiz.py` — extraction, semantic planning, rendering and scoring.
- `backend/services/quiz_sessions.py` — additive SQLite persistence/results/manual review.
- `backend/tests/test_quiz.py` — 17 synthetic regression tests.
- `backend/benchmarks/quiz_acceptance.py` — isolated HTTP/real-model acceptance.
- `backend/benchmarks/verify_runtime.py` — read-only document/chat preservation checks.
- `frontend/src/QuizWorkspace.jsx` — configuration, assessment and result screens.
- `frontend/src/quizState.js`, `quizState.test.js` — durable draft handling/regressions.
- `QUIZ_INTELLIGENCE.md` — this milestone report.

Existing files changed: `backend/main.py` (router/version), `backend/services/cache.py` (bank cache/invalidation), `frontend/src/App.jsx` (Quiz navigation/revision link), `frontend/src/App.css` (compatible workspace styles), `frontend/src/LearningWorkspace.jsx` (revision topic banner), `scripts/Start-PDF-Intelligence.ps1` (expected version 0.5.0).

## 10. Tests and validation results

- **67 backend tests passed**: all previous 50 retained, plus 17 quiz regressions. Final full run: 24.866 s.
- **6 frontend tests passed**: existing 3 streaming/recovery cases plus 3 quiz draft refresh/isolation/acknowledgement cases. The final case reproduces and fixes a save acknowledgement erasing a newer draft from another tab; acknowledgements/skips now clear only the exact stored version.
- Frontend lint passed without warnings; production build passed. Final bundle approximately 435.88 kB JS / 133.15 kB gzip; no dependencies added.
- Backend compile check passed; existing process-state regression passed.
- After the final nonsecret job-diagnostics allowlist update, all 17 quiz tests passed again (8.017 s). The final browser-draft fix was followed by the complete 6-test frontend run, lint and build.
- **36 synthetic HTTP acceptance checks passed** with real local Ollama on isolated port 18001, including all question types, Fast zero-generation, Deep beginner/advanced planning, cached repeats, private question delivery, answer resume, normalized grading, pending review, persisted explicit manual grading, exact citations/page ranges, busy duplicate rejection, in-flight cancellation, recovery and existing Fast Learning.
- Runtime preservation passed across the final safe restart: version **0.5.0**, both registered PDF hashes/metadata unchanged, **25 indexed chunks**, **3 conversations / 22 messages** with identical row hashes, and working PDF info/PNG render endpoints. The isolated server was stopped; the normal app remains at `http://127.0.0.1:8000`.

Quiz regressions additionally cover every type/difficulty, ambiguous/conflicting/duplicate/unsupported evidence, injection-like document text, invalid model IDs/types/JSON, exact/normalized/partial scoring, uncertain alternatives, transactional revisions, isolated sessions, idempotency, fresh-process resume, selected topics, multi-document scope, cache settings/invalidation, deleted/modified sources, empty/invalid PDFs, table rows, 40-page bounded planning, model failure, cancellation and chat/Learning processing contention. Long-document Deep tests use a model mock; they do not establish real-model long-document pedagogical quality.

One new fixture initially attempted to start a bank after an unrelated rejected upload invalidated all RAM caches. The fixture was corrected to start before mutation and then verify the durable session survives unrelated invalidation. No existing test was removed or weakened. The original Deep echo-planner HTTP run failed and is documented below.

## 11. Performance benchmarks

Synthetic three-page report; local CPU/Qwen 2.5 3B; existing models/settings. These are individual observations, not distributions, SLAs or controlled speedup claims. HTTP timings include job polling; service timings exclude HTTP polling. Model state/prompt cache differs between runs.

The first Deep planner asked the model to echo answers and quotes with a 768-token cap. It returned no validated questions; the acceptance script failed. At inspection approximately 204 seconds had elapsed since suite start (including preceding Fast cases and inspection delay). This is **not** a precise Deep generation duration, and no token-level timing from that failed attempt is claimed. Failed records remain under `.test-storage/quiz-http-original.log` and `quiz-original-planner.json`.

Replaced redundant prose output with source IDs and a 128-token cap; answers/quotes remain server-controlled and source-validated. The first compact-planner HTTP run took 10.10 s beginner / 10.83 s advanced, with cached repeats about 0.15 s. Later runs benefited from the already warm model and prompt cache:

| Final HTTP operation | Wall time | Service time | AI calls | Questions |
|---|---:|---:|---:|---:|
| Fast MCQ | 163.1 ms | 32.3 ms | 0 | 3 |
| Fast true/false | 150.3 ms | 30.5 ms | 0 | 3 |
| Fast blank | 149.2 ms | 31.4 ms | 0 | 3 |
| Fast short answer | 144.0 ms | 29.5 ms | 0 | 3 |
| Fast MCQ cached | 171.3 ms | 16.6 ms | 0 | 3 |
| Fast advanced scenario | 158.5 ms | 33.5 ms | 0 | 2 |
| Deep beginner, application cache miss / warm Ollama | 1.337 s | 1.234 s | 1 | 1 |
| Deep beginner cached | 228.4 ms | 15.5 ms | 0 | 1 |
| Deep advanced, application cache miss / warm Ollama | 1.552 s | 1.517 s | 1 | 2 |
| Deep advanced cached | 143.2 ms | 15.7 ms | 0 | 2 |
| Deep cancellation to terminal state | 23.9 ms | — | interrupted | none published |

Final warm beginner model components: 14.9 ms load, 205.7 ms prompt evaluation, 847.2 ms token generation, 8 output tokens. Advanced: 19.3 ms load, 193.8 ms prompt, 1225.4 ms generation, 11 tokens. These low warm timings are not cold-start claims. No cold-model quiz benchmark was forced by unloading someone else's local model. v0.4.1's measured load/prefill/inference observations are given above; no equivalent prior quiz benchmark exists.

Raw records are ignored under `.test-storage/quiz-acceptance/http-results*.json`, `.test-storage/quiz-http*.log`. Separate assessment snapshots were preserved across test backend restarts. Fast's cached HTTP request was slightly slower than its uncached request despite lower service time; polling/network scheduling masks small service differences.

## 12. Example assessments

Synthetic acceptance report includes these exact source statements:

- Page 1: “A queue is defined as an ordered event buffer.”
- Page 2: “The collector uses Rust and SQLite.”
- Page 3: “If pressure exceeds 80 kPa, the controller opens the relief valve.”

Rendered question examples from these source frames:

- Beginner blank: `Complete the exact document statement: A queue is defined as ____.` Source answer: `an ordered event buffer`.
- Intermediate short answer: `Which completion preserves the documented relationship: “The collector uses ____”?` Source answer: `Rust and SQLite`. `Rust` alone receives half credit; uncertain paraphrases require review.
- Advanced scenario: `In the documented scenario “If pressure exceeds 80 kPa”, what outcome is specified?` Source answer: `the controller opens the relief valve`.

MCQ options use other exact same-category source completions; answer position is stably permuted per source. True/false can present another slot's completion while explicitly asking whether **the document gives that completion**, avoiding unsupported claims about real-world falsity. Each review includes the actual quote and original PDF page.

Real Deep acceptance selected one beginner slot from three eligible slots, and both advanced conditions. This is evidence selection with grounded templates, not evidence that the model generated novel reasoning explanations. The acceptance review exercised one normalized correct blank, one uncertain alternative and one unanswered blank, then explicit half-credit review; final manually resolved score was 50%.

## 13. Known limitations

- Visual/browser acceptance is pending. No screenshot or DOM-interaction success is claimed.
- Deep mode is a constrained evidence planner; rich free-form reasoning/question prose remains intentionally unsupported. The local model can omit useful facts. Explicit conditions are needed for Advanced questions; many PDFs will produce few or no questions at a requested difficulty.
- Deterministic extraction is English-oriented and conservative. It may miss implicit facts, synonyms, cross-section synthesis, irregular tables or complex layouts. MCQs assess exact source completions; they are not broad conceptual equivalence tests. No general semantic entailment proof is claimed.
- Non-exact valid paraphrases often require manual review. Recorded manual credit is self-assessment, not independent validation of the user's answer.
- OCR is not supported. Existing full-document limits (256 pages, 1,000,000 characters, 512 sections) apply. The 40-page Deep regression is mocked; real long-document quality/latency remains pending.
- Draft recovery requires browser local storage. Submitted answers are durable server-side; browser drafts are not synchronized between devices/tabs. Concurrent server saves require reloading after a conflict. Elapsed time includes offline/away time.
- Local RAM jobs/caches are lost on restart; banks under the same model tag cannot detect an externally replaced model weight file. Restart to clear caches after such a change. Sessions are local, unencrypted SQLite snapshots using the application's existing local trust boundary.
- Assessment retention/export/deletion management, richer semantic rubrics and broad manual question-quality review remain future work. Existing user documents/databases were not deleted to implement this milestone.

## 14. Manual acceptance instructions

Start `Start-PDF-Intelligence.cmd`, open `http://127.0.0.1:8000` and reload. Use authorized documents or the isolated synthetic workflow below; preserve existing production documents.

1. Verify Chat and Learning still open with the original selections/transcript. Check Fast summary/concepts and existing Deep actions, then viewer page navigation/zoom/expand and citations.
2. Open Quiz at desktop and narrow/mobile widths. Check wrapping, vertical scrolling, question-card overflow, horizontal table scrolling, keyboard focus and visible labels. This visual pass is pending.
3. Select one/two PDFs, load topics, choose individual topics or none (entire selected scope), and try counts 5/10/15/20 and all types/difficulties. Confirm fewer/zero-question notices honestly describe source or model limitations. Opening the tab/changing controls must not start Deep generation.
4. Generate a Fast quiz, Start, enter answers, Save, Previous/Next, Skip and numbered navigation. Refresh before Save with a draft, then verify recovery. Refresh after Save and verify submitted answers/navigation. Switch to Chat/Learning and back; resume from Saved assessments.
5. In two tabs, open the same session and save in both. Confirm stale revisions produce a reload message and preserve device drafts. Disconnect/reconnect the backend during a save; verify recovery rather than silent overwrite.
6. Finish with correct/incorrect/unanswered responses. Verify counts, exact option scoring, normalized blanks and source-supported explanations. Use an intermediate short answer with an `and` rubric for partial credit. Try a valid paraphrase: expect pending review, then check its citation and explicitly record manual credit. Confirm manual labels and recomputed score survive refresh.
7. In results, open every citation and verify PDF identity/page/quote. Review inferred weak concepts and follow a revision link: Learning should use the assessment documents and show the revision topic without automatically running a model.
8. Generate Deep beginner/intermediate/advanced quizzes explicitly. Check progress/cancel while generating, duplicate busy rejection and a subsequent successful Fast request. Repeat identical Deep configuration to verify cached/no-generation; change scope, mode, type, count or difficulty to verify isolation.
9. Inspect the local network response for active sessions/jobs: no answer key/rubric/explanation/source excerpts before completion. Completed review should expose the correct answers and citations. A new assessment must start with its own empty answers.
10. On **disposable synthetic files only**, test update/deletion/empty/invalid PDFs and changed scopes. Stale jobs/sessions must refuse removed/modified sources. Confirm both existing production PDFs, chat history and index remain unchanged.

Isolated reproduction (PowerShell):

```powershell
.\.venv\Scripts\python.exe backend\benchmarks\quiz_acceptance.py --prepare
$env:PDF_INTELLIGENCE_STORAGE = Join-Path (Get-Location) '.test-storage/quiz-acceptance'
& .\scripts\Start-PDF-Intelligence.ps1 -Port 18001 -NoBrowser
# Open http://127.0.0.1:18001 for visual testing of the synthetic three-page report.
# A fresh backend has empty RAM caches; the script expects first Deep runs uncached.
.\.venv\Scripts\python.exe backend\benchmarks\quiz_acceptance.py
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

## 15. Remaining tasks and review boundary

Complete the manual visual/accessibility pass and source-by-source question/pedagogical acceptance on authorized real documents. Investigate broader safe concept/rubric extraction and deterministic alternative phrasing; preserve strict grounding and Fast mode. Measure real long-document/cold-start quiz behavior before making latency or quality guarantees. Assessment retention/export and stronger multi-device draft synchronization are pending.

No adaptive cognitive interviews, voice interviews, flashcards, cloud deployment or external knowledge retrieval were implemented. This milestone stops at v0.5.0 for review; no subsequent learning/interview milestone was started.
