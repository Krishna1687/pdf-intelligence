# PDF Intelligence 0.3.1 — Turbo performance report

Measured on 30 November 2026 using the existing Ryzen 7 3700U (4 cores / 8 logical processors), Windows 11, Ollama 0.40.19, Qwen 2.5 3B Q4_K_M and Nomic Embed Text. No models, GPU settings or frameworks were replaced. Production storage was excluded from all accuracy/latency benchmarks.

## Actual root causes

The unchanged checkpoint `57dea06` reproduced the reported failure on a synthetic one-page resume with two indexed chunks. The exact question was **“So what are the main applicable skills in the document?”**

- Cold run: **110.03 s**. Embedding plus retrieval: **0.23 s**. Qwen load: **8.09 s**; prompt evaluation: **67.62 s** (789 prompt tokens); token generation: **34.03 s** (104 tokens, **3.06 tokens/s**). The answer was discarded by the strict quote validator.
- Warm repeat: **134.24 s**. Qwen load: **0.060 s**; prompt evaluation: **0.397 s**; generation: **133.38 s** (329 tokens, **2.47 tokens/s**). The answer was again discarded.
- Each baseline question used one embedding request and one generation request. This standalone question did **not** trigger rewriting. There were **zero generation retries**. Validation itself was cheap: a separate 1,000-iteration microbenchmark of the original function averaged **0.0377 ms** per validation. That microbenchmark is not a measurement inside the original requests.

The primary bottleneck was CPU prompt/token processing for an extraction task that did not need generation. The long system prompt and repeated evidence quotations in the output increased that cost. Validation caused a quality/usability failure, not minutes of computation. Retrieval was not the dominant bottleneck. Both models were observed loaded simultaneously, so repeated embedding/generation model switching was not established as the main cause.

Available physical RAM during the baseline was approximately **1.04 GiB**, despite approximately 14 GiB usable RAM overall. Qwen occupied approximately 2.2 GB and Nomic approximately 0.39 GB in Ollama's loaded-model report. Other applications and OS memory pressure matter; no unrelated applications were closed.

## Before and after

These are individual observations, not statistical guarantees. Measurements use synthetic local PDFs. “Cold” means Qwen was explicitly unloaded once before that run; it does not mean the Windows filesystem cache or embedding model was cold. Python import/server startup time is excluded from core `ask_question` timings. Wall-clock numbers below are measured around the complete RAG function, including its instrumentation.

| Identical question / condition | Before | Final implementation | Ollama calls after |
|---|---:|---:|---:|
| Reported skills question, first extraction | 110.03 s | **0.36 s** | **0** |
| Reported skills question, cached repeat | 134.24 s | **0.11 s** | **0** |
| “What did Alex build at Example Labs?”, warm model | 31.04 s | **11.75 s** | 1 embedding + 1 generation |
| Same factual question, retrieval-cached repeat | Not measured separately | **8.92 s** | 1 generation |
| Same factual question, cold Qwen | Not measured separately | **63.89 s** | 1 embedding + 1 generation |

An earlier optimized extraction run measured 0.48 s first / 0.02 s cached, illustrating normal scheduler/cache variability. The warm factual comparison has different prompt-cache states; it is not a controlled claim of a fixed speedup on every new question.

Final warm factual telemetry: **427 generation prompt tokens**, **30 generated tokens**, **3.42–3.63 tokens/s**. First raw model token: **2.94 s** / **0.62 s** on repeat. First human-readable provisional text: **4.71 s** / **2.40 s**. The compact source-ID envelope adds some generated tokens but avoids the repeated full evidence quotations and reliably produced a cited answer in these runs. Earlier plain-text output was faster in one run but frequently omitted citations, so it was not retained as the final behavior.

Other measured final cases:

| Case | Time | Route / result |
|---|---:|---|
| Certification extraction | 0.13 s | Direct labelled section, zero AI calls |
| Professional experience extraction | 0.037 s | Direct labelled section, zero AI calls |
| Course module extraction | 0.045 s | Direct labelled section, zero AI calls |
| Resume/course skill comparison | 0.30 s | One embedding, exact section comparison; no generation |
| Contextual follow-up, final absence-claim guard | 19.95 s | One embedding + one generation; local context resolution about 0.47 ms; supported Python statement retained |
| Missing salary | 6.97 s | Explicit insufficient-evidence response |

The first final cold factual response required **11.57 s** loading Qwen and **41.03 s** evaluating the prompt. First visible text was **56.13 s**. Cold-start and deep-analysis latency targets cannot be guaranteed on this CPU. No representative long/deep-generation benchmark establishes a universal under-60-second result.

## CPU settings investigated

Short identical-prompt sweep, 4096 context, up to 48 output tokens:

| Configuration | Observed generation rate |
|---|---:|
| Ollama defaults | **5.05 tokens/s** |
| 4 threads, batch 128 | 3.74 tokens/s |
| 2 threads, batch 128 | 3.75 tokens/s |
| 8 threads, batch 128 | 4.70 tokens/s |
| 4 threads, batch 256 | 4.36 tokens/s |

Changing runner options triggered 6.49–10.10 seconds of model loading in these first requests. This small sweep is noisy and is not proof of a universal best thread count. **Default thread/batch allocation was retained**, with optional bounded `PDF_AI_THREADS` / `PDF_AI_BATCH` environment overrides for further local experiments.

A separate context test measured warm repeats at **4.16 s with 4096** versus **4.06 s with 2048**. Changing to 2048 caused **12.47 s** of loading on its first request. The small warm difference did not justify cutting the available evidence window or repeatedly changing runners. **4096 context remains fixed.**

Generation uses temperature 0 and adaptive limits: Turbo up to 128 tokens; Balanced normally up to 256, reduced to 128 for simple questions; Deep up to 512. Keep-alive is explicitly **five minutes**, matching Ollama's usual default rather than extending residency under low available RAM. Connection timeout is five seconds; generation read inactivity timeout is 90 seconds; cancellable streaming requests have an overall 180-second budget (240 in Deep). These budgets can be exceeded by a blocked external native call until its own timeout returns; they are not hard process-kill deadlines.

[Ollama's API documentation](https://github.com/ollama/ollama/blob/main/docs/api.md) defines the returned nanosecond timing fields and keep-alive behavior. Rates in this report use `eval_count / (eval_duration / 1e9)`, not total time divided by tokens.

## Routing, caching and validation

- **Instant extraction:** recognizes explicit section headings for skills, credentials, education, work experience, course modules, contact fields and dates. It reads source pages with provenance and uses no embeddings or generation. It does not hardcode candidate names or skill values. Ambiguous layouts fall back to RAG.
- **Standard RAG:** one embedding on a retrieval miss, one generation request, no rewrite model and no retries. Retrieval caches can remove the embedding request on repeats.
- **Conversational RAG:** bounded local rules identify genuine references and add a previous topic / ordinal item for retrieval. No model is called merely to classify or rewrite the question. History remains scoped to conversation ID and document-scope version.
- **Comparison:** fair retrieval from each selected PDF, document-ID enforcement, and exact comparison when resume/course sections are recognized. The shared section parser prevents course certifications and duration from becoming course skills.
- **Caches:** bounded in-memory LRU/TTL caches for query embeddings, retrieval, parsed sections/metadata and extraction results. Five-minute TTL; approximately 12 MiB combined serialized-value/key budgets, plus Python object overhead. Results include conversation/scope identity and document signatures (ID, size, modification/creation times and local revision). Upload, indexing and deletion clear caches. Files and registration are revalidated even on cache hits. No generated-answer cache is reused across chats; no cache writes sensitive text to disk.
- **Validation:** compact JSON contains only answer and source IDs. The UI streams the decoded answer string, not JSON syntax. IDs are checked; direct quotations are checked after Unicode, whitespace, soft-hyphen and line-break hyphenation normalization. Unsupported paragraphs/quotes are removed individually. Unverified absence claims are removed unless literally supported. Format failures return relevant original excerpts with page references; insufficient evidence has a separate message. No automatic generation retry is made.

These are provenance and conservative extraction checks, **not a semantic proof of every generated paraphrase**. Broad questions can still miss information; layout ambiguity and unsupported positive claims remain model limitations. A generated follow-up originally asserted that there were no further Python experience details despite the resume's experience section; the new local absence-claim guard removed that sentence, and a real-model rerun retained only the supported technical-skill statement.

Section extraction is intentionally bounded to at most two documents, 128 pages / 250,000 extracted characters per PDF, 12 source entries and 10,000 answer characters. Larger or ambiguous requests use bounded RAG. This feature is not full-document summarization.

## Streaming and persistence

FastAPI emits newline-delimited JSON events: request identity, genuine stages, provisional text deltas, finalized answer or an error. The React workspace labels provisional text until local validation finishes. Stop uses both fetch cancellation and a request-specific cancellation endpoint. HTTPX (already installed/pinned) permits interrupting an Ollama read before its first token. The single-inference lock is released only when the worker exits. No global model unload is used for Stop.

Only a finalized question/answer/source/performance pair is saved atomically. A cancellation/commit lock defines the boundary: stopping before commit saves neither message; stopping after finalization can leave an already completed answer, which the UI reloads rather than falsely claiming nothing was saved. Performance metadata migrates into an additive nullable SQLite column; previous conversations remain intact.

Turbo/Balanced/Deep settings persist in local browser storage. Beneath each new answer, Performance displays actual route, request counts, extraction/retrieval/generation times, raw first-token and first-visible-text times, model timing/speed, cache hits and validation status. Diagnostic metadata contains no PDF passages or question text.

## Verification and limitations

- **22 tests passed**: original 14 regressions plus extraction/category boundaries, compact citation/partial-JSON decoding, quote normalization/partial retention, cache invalidation and namespace separation, streaming finalization/modes/performance persistence, cancellation/duplicate protection and disconnection handling.
- Production frontend build, oxlint and backend compilation passed.
- Final launcher verification stopped only its recorded test/production backends, left existing Ollama running, and started the upgraded production app on port 8000. Its health response reported **version 0.3.1**, backend running and Ollama connected. The test instance on port 18000 was stopped. The launcher's browser auto-open branch was not exercised (`-NoBrowser` was used).
- Embedded-browser checks on synthetic storage: instant extraction with zero-request diagnostics; provisional text grew incrementally; Stop during generation restored the previous completed transcript; mode and document selection survived reload; citations still opened the locally rendered PDF. Browser console showed no errors during that check.
- Real HTTP compact-format streaming/cancellation results are stored in `.test-storage/turbo-benchmark/streaming-smoke.json` after the final smoke test. The cancellation test waits for an actual visible token and checks SQLite history through the API.
- That final real-HTTP test completed a cited factual answer in **13.08 s**, emitted **14** decoded text updates and all five processing stages, and showed the first visible text at **5.14 s** (slightly over the five-second objective). Cancelling a second generation after visible text began completed in **0.45 s**; the API confirmed the cancelled exchange was not saved. These include HTTP/client overhead and are separate from the core function timings above.
- The synthetic corpus is deliberately small. Universal latency/accuracy, long-document memory pressure, adversarial PDF layouts, cross-browser disconnect storms and multi-process shared-index mutation are not established by these tests. Cold generation remains slow; full entailment validation is not implemented.

## GPU investigation

The installed runner reported **zero VRAM allocation**, so measurements are CPU-only. Vega 10 is not listed in the current Windows ROCm support table. Current Ollama documentation also describes a Vulkan backend for additional GPUs, but that does not establish a speedup or compatibility for this particular Vega 10/driver combination. No acceleration settings, drivers or models were changed. Given integrated shared memory and the observed low free RAM, Vulkan would be a separate explicit, measured experiment; it is not the first fix for unnecessary extraction generation. See [official Ollama hardware support](https://github.com/ollama/ollama/blob/main/docs/gpu.mdx).

## Files changed

Backend: `services/rag_engine.py`, new `services/extraction.py`, `services/cache.py`, `services/performance.py`; updated `embeddings.py`, `vector_store.py`, `document_manager.py`, `evidence.py`, `chat_history.py`, `conversation_api.py`, `main.py`; extended `tests/test_integration.py`; added synthetic `benchmarks/benchmark.py`, `tune_cpu.py`, `tune_context.py`, `streaming_smoke.py`.

Frontend: `src/App.jsx`, `src/App.css`, new `src/streaming.js` and `src/performance.jsx`. Launcher: `scripts/Start-PDF-Intelligence.ps1` checks HTTPX and API version 0.3.1. Documentation: `SETUP.md`, `DEVELOPMENT.md`, this report.

No private PDFs, indexes, SQLite databases, credentials, model files or runtime reports are staged in Git. No GitHub publishing, learning features, OCR or packaging were added.

## Reproduce and start

From `C:\Users\chowd\pdf-intelligence`:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s backend\tests -v
.\.venv\Scripts\python.exe backend\benchmarks\benchmark.py --label local-check --cold
```

The benchmark always uses `.test-storage/turbo-benchmark`; `--cold` deliberately unloads Qwen once, so do not run it while another client is generating. Do not label a current-engine run “before” and treat it as the original baseline. Preserved local raw records: `before.json`, `final-cold.json`, `final-warm.json`, `final-followup.json`, `cpu-tuning.json`, `context-tuning.json`, `baseline-validation.json`.

For normal use, double-click `Stop-PDF-Intelligence.cmd` then `Start-PDF-Intelligence.cmd`, and open **http://127.0.0.1:8000**. Subsequent starts reuse a healthy compatible backend. The launcher only stops processes with matching recorded PID/start-time/executable identity. If an old backend was started manually, stop its original terminal with Ctrl+C. Full second-computer setup remains in `SETUP.md`.

Git baseline: `57dea06`. The tested optimization checkpoint is tagged `checkpoint/turbo-performance-20261130`; use `git log -1` for its commit ID. All changes remain local.
