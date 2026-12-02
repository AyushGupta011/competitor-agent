# Signal Stack

Signal Stack researches a company from its name and website, runs a 10-question adaptive interview, discovers and verifies sources across four categories (Customers, Competitors, Market, Internal), monitors approved URLs, ranks extracted signals, and generates an executive Monday Morning Brief backed by PostgreSQL.

## Tech Stack

- **Backend:** Python 3.11+, FastAPI, SQLAlchemy (async), Alembic, LiteLLM, Playwright (Chromium)
- **Database:** PostgreSQL 16 with `pgvector`
- **Frontend:** Next.js 16 (App Router), React 19, TypeScript, Tailwind CSS

## Prerequisites

- **Docker & Docker Compose** (used for PostgreSQL + `pgvector`, or to run the full stack)
- **Python 3.11+** (for manual backend setup)
- **Node.js 22+** and **npm** (for manual frontend setup)
- At least one LLM API key: `GEMINI_API_KEY`, `GROQ_API_KEY`, or `OPENROUTER_API_KEY`

## Environment Configuration

Copy `.env.example` to `.env` in the repository root and set at least one LLM API key:

```bash
cp .env.example .env
```

On Windows PowerShell:

```powershell
Copy-Item .env.example .env
```

Key environment variables in `.env`:

- `GEMINI_API_KEY` / `GROQ_API_KEY` / `OPENROUTER_API_KEY` — set at least one
- `POSTGRES_PORT` — defaults to `5432` (if `5432` is already in use locally, change this e.g. to `5433` and update the port in `DATABASE_URL` and `SYNC_DATABASE_URL` to match)
- `NEXT_PUBLIC_API_URL` — leave blank locally to auto-detect the backend URL, or set to your deployed API URL in production

---

## Option 1: Run with Docker Compose

Build and start PostgreSQL, the FastAPI backend (which runs database migrations automatically on startup), and the Next.js frontend:

```bash
docker compose up --build
```

Once running:

- **Frontend:** http://localhost:3000
- **Backend API:** http://localhost:8000
- **API Docs (Swagger):** http://localhost:8000/docs
- **Health Check:** http://localhost:8000/health

---

## Option 2: Manual Local Setup

### 1. Start PostgreSQL (`pgvector`)

From the repository root:

```bash
docker compose up -d db --wait
```

### 2. Backend Setup (`backend/`)

**macOS / Linux:**

```bash
cd backend
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
playwright install chromium
alembic upgrade head
uvicorn signal_stack.interface.main:app --reload --host 127.0.0.1 --port 8000
```

**Windows (PowerShell):**

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\playwright.exe install chromium
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\uvicorn.exe signal_stack.interface.main:app --reload --host 127.0.0.1 --port 8000
```

### 3. Frontend Setup (`frontend/`)

In a separate terminal from the repository root:

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:3000 in your browser.

---

## Verification & Tests

**Backend (from `backend/`):**

```bash
ruff check src tests
pytest -v
```

**Frontend (from `frontend/`):**

```bash
npx tsc --noEmit
npm run build
```
