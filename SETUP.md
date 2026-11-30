# PDF Intelligence — Windows setup

This is the existing React/FastAPI/Ollama application. PDFs, Chroma and conversation history remain under `storage/`. No data is uploaded to cloud services. The normal launcher binds FastAPI to loopback and serves the built frontend from that same process.

## Start on this computer

1. Close the **old backend terminal** currently using port 8000 with Ctrl+C. The launcher deliberately refuses to terminate processes it did not start. Stop an old Vite terminal too if it is no longer needed.
2. Double-click `Start-PDF-Intelligence.cmd` in the project folder. It validates the virtual environment, dependencies, Ollama models, frontend build and backend health, then opens **http://127.0.0.1:8000**.
3. Double-click `Stop-PDF-Intelligence.cmd` to stop only services recorded as started by this launcher. Existing Ollama or manually started servers stay running.

The launcher resolves its directory dynamically; it does not depend on your terminal working directory. It reuses a compatible server already running on port 8000. It rebuilds a missing/outdated frontend using the existing npm dependencies. It never downloads models or installs dependencies automatically.

Diagnostics appear in the terminal and `.runtime/backend-8000-error.log`. Runtime files are ignored by Git. To check readiness without starting services or opening a browser:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\Start-PDF-Intelligence.ps1 -CheckOnly
```

For a different port, run the script with `-Port 18000`. Use the same `-Port 18000 -Stop` when stopping that instance. Browser storage is separate for each origin/port.

## Set up another Windows computer

Install Python 3.10 (64 bit), a Node.js version compatible with this repository's Vite version, and Ollama from their official distributions. The current development environment uses Python 3.10.11 and Node 26.13.0. Initial dependency installation and model downloads require internet access; routine operation afterwards uses local services and assets.

Copy/clone **source code only** to a local folder. Do not copy `.venv` or `node_modules` between computers. From that folder:

```powershell
py -3.10 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
Set-Location frontend
npm ci
npm run build
Set-Location ..
ollama pull qwen2.5:3b
ollama pull nomic-embed-text
.\Start-PDF-Intelligence.cmd
```

If the Windows Store Python aliases cannot run in a restricted terminal, run these commands in a normal PowerShell terminal or install regular Python 3.10. Do not erase `storage/` to fix a Python problem.

The dependencies in `backend/requirements.txt` match the installed direct dependencies on the development computer; installation on a clean second computer has not yet been verified. `frontend/package-lock.json` locks npm dependencies.

For an optional **private local backup**, stop the application first and copy the entire `storage/` folder to a secure local destination. Keep PDFs, the Chroma directory and `chat_history.db` together. Never add these to Git or an online bug report. Existing databases migrate automatically on the next backend start; the migration adds columns and preserves messages.

## Development mode

Two separate terminals, from the project folder:

```powershell
.\.venv\Scripts\python.exe -m uvicorn main:app --app-dir backend --host 127.0.0.1 --port 8000 --reload
```

```powershell
Set-Location frontend
npm run dev -- --host 127.0.0.1 --port 5173 --strictPort
```

Open **http://127.0.0.1:5173**. Development requests use port 8000; the production build uses its own origin. `VITE_API_URL` can override the API origin at build time. Rebuild with `npm run build` before returning to the one-click launcher.

## Verification

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s backend\tests -v
.\.venv\Scripts\python.exe -m compileall -q backend
Set-Location frontend
npm run build
npm run lint
```

Integration tests use temporary synthetic PDFs, an isolated Chroma index, deterministic test embeddings and mocked generation. They do not use the real document library. Legacy `backend/test_*.py` files remain manual scripts; some require `storage/uploads/sample.pdf` and some are interactive. Do not use broad test discovery over those scripts.

Optional real-model smoke test (slower; uses only local Ollama and synthetic data):

```powershell
.\.venv\Scripts\python.exe backend\tests\live_smoke.py
```

Its fixture library and report are under `.test-storage/live/`, excluded from Git. To inspect these fixtures without touching production data:

```powershell
$env:PDF_INTELLIGENCE_STORAGE = Join-Path $PWD '.test-storage\live'
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\Start-PDF-Intelligence.ps1 -Port 18000
# Later, stop that test server:
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\Start-PDF-Intelligence.ps1 -Port 18000 -Stop
Remove-Item Env:PDF_INTELLIGENCE_STORAGE
```

## Current limits

- Select at most two PDFs per conversation. `null` means all indexed PDFs; `[]` means no PDFs. Unavailable selections are retained and block chat until explicitly changed. Older conversations migrate to all-documents scope because their previous selection was never saved.
- Changing the document scope keeps the visible chat transcript, but starts a fresh follow-up memory scope. This prevents earlier document evidence entering the new scope.
- Retrieval includes up to eight bounded passages and four short history messages. Broad questions can still miss evidence in long PDFs. Quick prompts use retrieved passages; they are **not full-document learning modes or systematic summaries**.
- Generated answers use structured source IDs and exact quotation checks against retrieved passages. This establishes traceability, not semantic proof of every claim. A small local model can still misclassify facts. Clearly labelled resume/course comparisons use exact section matching; unrecognized layouts retain ordinary grounded retrieval.
- PDF viewing renders one page at a time through the existing PyMuPDF dependency, with a 2400-pixel dimension cap and approximately four-million-pixel raster budget. Page navigation, page counts and zoom work without native-browser PDF support or CDN assets. Text selection/search, selectable overlays and screen-reader PDF text remain future work. The original PDF can be opened separately.
- No response streaming, OCR, background summarization or installer is included in this milestone. See `DEVELOPMENT.md` for the remaining roadmap.
