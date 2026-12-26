# Bugle

Bugle is a repository analysis backend. A client sends a public GitHub URL, Bugle stores that repository, and an analysis job later clones the code so it can be inspected. The long-term product flow is: register a repository, clone it, parse source with Tree-sitter, build a structure graph, investigate likely issues, and report findings.

This README is the map of the project. It explains **what each folder is for**, **which layer it belongs to**, and **what happens inside each layer when an HTTP request hits the backend**.

---

## Table of contents

1. [What the project is](#what-the-project-is)
2. [Why the code is structured this way](#why-the-code-is-structured-this-way)
3. [The layers, and the job of each layer](#the-layers-and-the-job-of-each-layer)
4. [Top-level folders](#top-level-folders)
5. [Backend package map (`src/bugle`)](#backend-package-map-srcbugle)
6. [Feature modules](#feature-modules)
7. [What happens when an API request arrives](#what-happens-when-an-api-request-arrives)
8. [End-to-end flows for every current endpoint](#end-to-end-flows-for-every-current-endpoint)
9. [The analysis pipeline after the HTTP request](#the-analysis-pipeline-after-the-http-request)
10. [HTTP API reference](#http-api-reference)
11. [Database, migrations, and configuration](#database-migrations-and-configuration)
12. [Frontend](#frontend)
13. [Tests](#tests)
14. [What is implemented today, and what is reserved](#what-is-implemented-today-and-what-is-reserved)
15. [How to run](#how-to-run)

---

## What the project is

Bugle has two running pieces:

| Piece | Location | Role |
|---|---|---|
| Backend API | `src/bugle` | FastAPI application. Owns HTTP, business rules, persistence, cloning, and parsing. |
| Frontend | `frontend/` | React + Vite UI. Talks to the backend over HTTP. |

The backend is a **modular monolith**. One Python process serves all HTTP routes. Inside that process, the code is split by **feature module** (`repository`, `analysis`, `code_intelligence`, and later `investigation` and `reporting`) and by **layer** (`api`, `application`, `domain`, `infrastructure`).

The intended user journey:

1. The UI (or any HTTP client) registers a public GitHub repository.
2. The UI asks Bugle to start an analysis for that repository.
3. The API **queues** a job and returns immediately. Cloning is slow, so it does not happen inside the HTTP request.
4. A worker (the process that will live in `src/bugle/workers`) later claims the job, clones the repository into a private workspace, and records the result.
5. Later stages will discover files, parse them, build a graph, investigate, and write findings.

Today, steps 1–3 are on the HTTP API. Step 4 exists as application code (`RunAnalysisJob`) and is covered by tests. The worker entry point that would call it in production is not wired yet. File discovery and Tree-sitter parsing already exist as library code in `code_intelligence`. Graph building, investigation, and reporting are reserved modules.

---

## Why the code is structured this way

The structure exists so that **an HTTP request never has to know how PostgreSQL, Git, or Tree-sitter work**, and so that **business rules can be tested without starting a web server**.

Three rules drive the layout:

1. **Each folder has one job.** The API folder speaks HTTP. The application folder runs use cases. The domain folder holds the meaning of a repository or a job. The infrastructure folder talks to the outside world (database, `git`, filesystem, Tree-sitter).
2. **Dependencies point inward.** HTTP and database code may depend on use cases and domain objects. Domain objects do not import FastAPI, SQLAlchemy, or `git`. That keeps the core of Bugle independent of frameworks.
3. **Ports and adapters.** Use cases depend on small interfaces (Python `Protocol`s) such as `RepositoryStore` and `GitClient`. Production code plugs in SQLAlchemy and subprocess Git. Tests plug in fakes. The use case stays the same.

That is why you will see the same feature (`repository`) appear in several places: `api/repositories.py` is the HTTP door, `modules/repository/application` is the use case, `modules/repository/domain` is the entity, and `modules/repository/infrastructure` is the database and Git implementation.

---

## The layers, and the job of each layer

Read this table whenever you open a file and need to know **which layer you are in** and **what that layer is allowed to do**.

| Layer | Where it lives | Purpose when an API hits | Allowed to know about |
|---|---|---|---|
| **HTTP / API** | `src/bugle/api/` and `src/bugle/main.py` | Accept the request, validate the JSON/path, open a DB session, call a use case, translate domain errors into HTTP status codes, return JSON. | FastAPI, Pydantic, application use cases, infrastructure adapters (to construct them), domain types for response mapping. |
| **Application (use cases)** | `src/bugle/modules/*/application/` | Run one business operation: register a repository, get a job, start analysis, clone, discover files, parse files. Orchestrates domain objects and ports. | Domain objects, ports (`Protocol`s), application exceptions. |
| **Domain** | `src/bugle/modules/*/domain/` | Define what a `Repository` or `AnalysisJob` *is*, including valid statuses and legal state changes. | Python standard library only (plus other domain code in the same module). |
| **Infrastructure (adapters)** | `src/bugle/modules/*/infrastructure/` and `src/bugle/infrastructure/` | Implement the ports: SQLAlchemy stores, Git subprocess, temporary workspaces, Tree-sitter parsers. Map database rows to domain objects. | SQLAlchemy, `git`, filesystem, Tree-sitter, application ports, domain objects. |
| **Shared core** | `src/bugle/core/` | Load settings from environment variables and `.env`. | Pydantic settings. |
| **Workers** | `src/bugle/workers/` | Future background process that claims queued jobs and runs the analysis pipeline outside the HTTP request. | Will call application use cases and infrastructure factories. |

### Layer responsibilities in one sentence each

- **API layer:** “Turn HTTP into a use-case call, and turn the result back into HTTP.”
- **Application layer:** “Do the business operation, using ports, without caring which database or Git client is underneath.”
- **Domain layer:** “Hold the facts and rules of the business objects.”
- **Infrastructure layer:** “Talk to PostgreSQL, Git, the filesystem, and Tree-sitter.”
- **Core:** “Provide configuration.”
- **Workers:** “Run long work after the HTTP response has already been sent.”

### What each layer is supposed to do on every request

When a request arrives, the layers always play the same roles:

```
Client
  │  HTTP JSON
  ▼
API layer          validate input, open session, choose the use case
  │  plain Python values (UUID, URL, name)
  ▼
Application layer  enforce business rules, call ports
  │  domain objects in, domain objects out
  ▼
Domain layer       construct / validate entities and state
  │
  ▼
Infrastructure     read/write PostgreSQL, clone Git, parse source
  │
  ▼
Application layer  return a domain object or raise a domain/application error
  │
  ▼
API layer          map to JSON, commit or roll back, set status code
  │
  ▼
Client
```

The API layer **owns the transaction** for HTTP requests: it calls `db.commit()` after a successful write, and `db.rollback()` if the use case fails. Stores flush to the database so errors appear immediately, and they leave commit/rollback to the caller.

---

## Top-level folders

```
bugle/
├── src/bugle/          Backend Python package
├── frontend/           React UI
├── migrations/         Alembic schema history
├── tests/              Backend unit and integration tests
├── docs/               Architecture decision records
├── alembic.ini         Alembic configuration
├── pyproject.toml      Python package, dependencies, pytest, ruff
├── .env.example        Sample environment variables
└── README.md           This document
```

| Path | Importance | What it is for |
|---|---|---|
| `src/bugle/` | The backend itself | All server code. Installed as the `bugle` package (`src` layout). |
| `frontend/` | The product UI | Landing page, repository registration, workspace pages. Calls the backend at `VITE_API_BASE_URL` (default `http://127.0.0.1:8000`). |
| `migrations/` | Schema source of truth | Creates and evolves PostgreSQL tables (`repositories`, `analysis_jobs`). The running app does **not** create tables itself. |
| `tests/` | Proof that layers behave | Unit tests for use cases and domain rules; integration tests for API + database. |
| `docs/decisions/` | Why certain technical choices were made | Currently records the Tree-sitter parsing decision. |
| `alembic.ini` | Migration runner config | Points Alembic at `migrations/` and the app settings. |
| `pyproject.toml` | Backend packaging | FastAPI, SQLAlchemy, Alembic, Tree-sitter, pytest, ruff. |
| `.env` / `.env.example` | Runtime configuration | Database URL, CORS origin, clone timeout and size limits. |

Folders such as `.venv`, `.git`, `.pytest_cache`, and `build` are tooling output. They are not part of the application architecture.

---

## Backend package map (`src/bugle`)

```
src/bugle/
├── main.py                 FastAPI app factory, CORS, router registration
├── api/                    HTTP layer (routers and request/response models)
│   ├── health.py
│   ├── repositories.py
│   └── analyses.py
├── core/                   Settings
│   └── settings.py
├── infrastructure/         Shared technical services
│   └── database.py         Engine, sessions, request-scoped get_db, worker session_scope
├── modules/                Feature modules (the real business code)
│   ├── repository/
│   ├── analysis/
│   ├── code_intelligence/
│   ├── investigation/      Reserved
│   └── reporting/          Reserved
├── workers/                Reserved background worker package
└── application/            Empty placeholder at package root; use cases live inside modules
```

### `src/bugle/main.py` — process entry

**Layer:** HTTP / composition.

**Purpose:** Build the FastAPI application.

When the server starts, `create_app()`:

1. Loads settings (`app name`, frontend origin).
2. Enables CORS so the Vite frontend (`localhost:5173` and `127.0.0.1:5173`) can call the API from the browser.
3. Registers the three routers: health, repositories, analyses.

`main.py` does not contain business logic. It only wires the HTTP surface.

### `src/bugle/api/` — HTTP layer

**Layer:** API.

**Purpose:** The only place that should speak HTTP for Bugle’s public endpoints.

Each file is a FastAPI `APIRouter`:

| File | Endpoints | What this file does on a request |
|---|---|---|
| `health.py` | `GET /health` | Returns `{ status, app_name }`. Used as a liveness check. Does not touch the database. |
| `repositories.py` | `POST /repositories`, `GET /repositories/{id}` | Validates the body/path, constructs `RegisterRepository` or `GetRepository` with a SQLAlchemy store, maps the domain `Repository` to `RepositoryResponse`, converts application errors to 400/404/409. |
| `analyses.py` | `POST /repositories/{id}/analyses`, `GET /analyses/{job_id}` | Starts or reuses an analysis job, or fetches a job by id. Returns 202 when a new job is queued, 200 when an active job already exists, 404 when the repository or job is missing. |

On a write request the API file also:

- Receives a SQLAlchemy `Session` from `get_db`.
- Instantiates the concrete store (`SqlAlchemyRepositoryStore`, `SqlAlchemyAnalysisJobStore`).
- Instantiates the use case with that store.
- Commits on success, rolls back on failure.

That construction step is called **composition**: the API layer is allowed to know the concrete adapter, because something has to plug PostgreSQL into the use case. The use case itself only sees the `RepositoryStore` / `AnalysisJobStore` port.

Pydantic models in these files (`RegisterRepositoryRequest`, `RepositoryResponse`, `AnalysisJobResponse`) are **HTTP shapes**. They are separate from domain entities on purpose: the public JSON can stay stable even if the domain object grows internal fields (for example `commit_sha` on a job, or a clone workspace path).

### `src/bugle/core/` — configuration

**Layer:** Core.

**Purpose:** One place to read environment configuration.

`settings.py` defines `Settings` and `get_settings()`. Values include:

| Setting | Meaning |
|---|---|
| `APP_NAME` | Name returned by `/health` and used as the FastAPI title. |
| `APP_ENV`, `DEBUG` | Environment flags. |
| `DATABASE_URL` | PostgreSQL connection string. |
| `FRONTEND_ORIGIN` | Extra CORS origin. |
| `CLONE_TIMEOUT_SECONDS` | How long `git clone` may run. |
| `CLONE_MAX_BYTES` | Maximum size of a cloned workspace. |
| `CLONE_WORKSPACE_ROOT` | Optional directory for clone workspaces. Defaults to a temp folder. |

Any layer that needs a limit or a connection string reads it from here, so secrets and environment differences stay out of business code.

### `src/bugle/infrastructure/` — shared technical services

**Layer:** Infrastructure (shared).

**Purpose:** Database connectivity used by every module.

`database.py` provides:

| Function | Used by | Job |
|---|---|---|
| `Base` | ORM models | Shared SQLAlchemy declarative base. |
| `get_engine()` | App and Alembic | Creates the SQLAlchemy engine once, with `pool_pre_ping`. |
| `get_session_factory()` | App and workers | Builds sessions (`autoflush=False`, `autocommit=False`). |
| `get_db()` | FastAPI routes | Yields one session per HTTP request and always closes it. |
| `session_scope()` | Background analysis | Opens a **short** transaction for worker steps: commit on success, roll back on error. Slow work such as `git clone` must happen **outside** this block so a connection is not held during the clone. |

This folder is shared because the database is a process-wide resource. Feature-specific persistence (the `repositories` table vs the `analysis_jobs` table) lives inside each module’s own `infrastructure/` folder.

### `src/bugle/modules/` — feature modules

**Layer:** mixed; each module contains its own application, domain, and infrastructure folders.

**Purpose:** Keep one business capability together.

A module is a vertical slice of the product:

```
modules/<feature>/
├── domain/            What the objects are
├── application/       What operations you can perform
└── infrastructure/    How those operations are stored or executed
```

Current modules:

| Module | Product meaning | Status |
|---|---|---|
| `repository` | Track a GitHub repository, validate its URL, clone it into a workspace. | Implemented. |
| `analysis` | Queue, claim, run, and report analysis jobs. | HTTP + job lifecycle implemented. Pipeline currently clones. |
| `code_intelligence` | Discover source files and parse them with Tree-sitter. | Library implemented; not yet called from the job runner. |
| `investigation` | Later: inspect the graph / code for issues. | Empty package, reserved. |
| `reporting` | Later: turn investigation output into findings and reports. | Empty package, reserved. |

### `src/bugle/workers/` — background execution

**Layer:** Workers.

**Purpose:** Host the Celery worker that picks up queued analysis jobs.

`celery_app.py` configures the Redis broker. Analysis tasks acknowledge late, reject on worker loss, prefetch one message, and use an explicit Redis visibility timeout. `analysis_tasks.py` registers `execute_analysis`, which calls `RunAnalysisJob`. `dispatcher.py` publishes a newly committed job ID to that task. The API dispatches only after the database commit, and only when `StartAnalysis` created a new job. After a successful dispatch the API records `last_dispatched_at`. `republish.py` is a one-shot recovery command that republishes queued jobs whose Celery message may have been lost. `recover.py` is a one-shot command that marks stale running jobs failed with `worker_lost` when heartbeats stop; it does not requeue the same job and does not delete the old workspace, which remains owned by the original runner until that analysis scope ends. PostgreSQL remains the source of truth for job state. The atomic claim (`status = queued`) remains the only execution gate.

### `src/bugle/application/` — unused package-root placeholder

This folder is empty. Use cases live under `modules/<feature>/application/`, next to the feature they belong to. When you look for “the application layer,” look inside the module, not at `src/bugle/application/`.

---

## Feature modules

Every implemented module repeats the same inner layout. Learn this once and you can navigate all of them.

```
modules/<feature>/
├── domain/           Entities, enums, domain validation
├── application/      Use cases, ports (Protocols), application errors
└── infrastructure/   SQLAlchemy models, mappers, stores, external tools
```

### How the three inner folders cooperate

| Inner folder | Question it answers | Example |
|---|---|---|
| `domain/` | “What is this thing, and which states are legal?” | `AnalysisJob.start()` moves `queued` → `running`. |
| `application/` | “What should happen when the user asks for this operation?” | `StartAnalysis.start(repository_id)` checks the repository exists, then saves a queued job. |
| `infrastructure/` | “How do we persist or execute that in the real world?” | `SqlAlchemyAnalysisJobStore.save()` writes a row; `SubprocessGitClient.clone()` runs `git`. |

Application code depends on **ports** defined in `application/` (`RepositoryStore`, `GitClient`, `AnalysisJobStore`, `SourceParser`). Infrastructure classes implement those ports. Domain code never imports infrastructure.

---

### Module: `repository`

**Product job:** Accept a public GitHub URL, remember it, and later clone it safely.

```
modules/repository/
├── domain/
│   └── repository.py              Repository entity and RepositoryStatus
├── application/
│   ├── register_repository.py     RegisterRepository use case
│   ├── get_repository.py          GetRepository use case
│   ├── clone_repository.py        CloneRepository use case
│   ├── remote_url.py              Canonicalize and reject unsafe URLs
│   ├── repository_store.py        RepositoryStore port
│   ├── git_client.py              GitClient and CommitResolver ports
│   ├── workspace.py               Workspace ports
│   └── exceptions.py              Application errors
└── infrastructure/
    ├── models.py                  repositories table
    ├── mappers.py                 ORM row ↔ Repository entity
    ├── repository_store.py        SqlAlchemyRepositoryStore
    ├── git_client.py              SubprocessGitClient
    └── workspace.py               Temporary clone directories
```

#### Domain: `modules/repository/domain/`

`Repository` is the business object:

- `id`, `name`, `remote_url`, `default_branch`, `status`, `created_at`
- Status values: `pending`, `cloning`, `ready`, `failed`

A newly registered repository starts as `pending`. After a successful analysis run, the runner sets status to `ready`.

The domain object is a plain dataclass. It does not know about HTTP or SQL.

#### Application: `modules/repository/application/`

| File | Job when it is called |
|---|---|
| `register_repository.py` | Reject empty input, canonicalize the URL, derive a name from the URL if needed, reject duplicates, create a `Repository`, save it through the store. |
| `get_repository.py` | Load by id; raise `RepositoryNotFoundError` if missing. |
| `remote_url.py` | Accept only public `https://github.com/<owner>/<repo>` URLs. Reject credentials, SSH/`git@` URLs, local paths, private IPs, query strings, and non-GitHub hosts. Lowercase owner and repo, and always store the `.git` clone URL. |
| `clone_repository.py` | Re-validate the URL, clone into a caller-owned workspace, then enforce the size limit. Returns an internal `ClonedRepository` that includes the workspace path. That path must never be sent to API clients. |
| `repository_store.py` | Port: `save`, `get_by_id`, `get_by_remote_url`. |
| `git_client.py` | Ports: clone a remote; resolve `HEAD` to a commit SHA. |
| `workspace.py` | Ports: a private directory owned by one operation, created by a factory, cleaned up with a `with` block. |
| `exceptions.py` | Errors the API or job runner can catch: duplicate, not found, invalid URL, clone timeout, repository too large, and so on. |

URL checks live in the application layer because they are product rules (“Bugle only analyses public GitHub HTTPS repositories”), and they must run **before** anything is saved or cloned.

#### Infrastructure: `modules/repository/infrastructure/`

| File | Job |
|---|---|
| `models.py` | SQLAlchemy `RepositoryModel` for table `repositories`. |
| `mappers.py` | Convert between `Repository` and `RepositoryModel`. Timestamps are normalized to UTC when reading. |
| `repository_store.py` | Implements `RepositoryStore` with a caller-owned session. Flushes, never commits. |
| `git_client.py` | Runs `git clone` in a locked-down environment: no hooks, no credential prompts, HTTPS only (unless tests allow local clones), timeout, isolated `HOME`. Maps Git failures to safe application errors. Also resolves the checked-out commit. |
| `workspace.py` | Creates `<root>/job-<id>` directories with mode `0700`, refuses a second workspace for the same owner, deletes the tree afterwards. |

The Git client is written so that cloning a repository **does not execute repository code**. Hooks are disabled, credential helpers are cleared, and submodule recursion is off. That matters because Bugle clones untrusted public repositories.

---

### Module: `analysis`

**Product job:** Represent “please analyse this repository” as a job with a lifecycle, and run that job.

```
modules/analysis/
├── domain/
│   ├── analysis_job.py            Job entity, statuses, stages, transitions
│   └── exceptions.py              Invalid job state / illegal transition
├── application/
│   ├── start_analysis.py          Queue a job (or reuse the active one)
│   ├── get_analysis_job.py        Fetch a job by id
│   ├── run_analysis_job.py        Claim and execute a job
│   ├── analysis_job_store.py      AnalysisJobStore port
│   ├── unit_of_work.py            Transaction port for the runner
│   ├── failures.py                Map exceptions to safe error_code / error_message
│   └── exceptions.py
└── infrastructure/
    ├── models.py                  analysis_jobs table + uniqueness of active jobs
    ├── mappers.py
    ├── analysis_job_store.py      SQLAlchemy store, including atomic claim
    ├── unit_of_work.py            One short DB transaction for the runner
    └── run_analysis_job.py        build_run_analysis_job() production wiring
```

#### Domain: `modules/analysis/domain/`

`AnalysisJob` is immutable. State changes return a **new** validated job.

**Statuses**

| Status | Meaning |
|---|---|
| `queued` | Accepted by the API, waiting for a worker. |
| `running` | Claimed; work is in progress. |
| `succeeded` | Finished successfully. |
| `failed` | Finished with an error. |

`queued` and `running` are **active**. A repository may have only one active job at a time.

**Stages** (planned execution order)

| Stage | Meaning |
|---|---|
| `cloning` | Fetch the repository. |
| `discovering_files` | List analysable source files. |
| `parsing` | Parse files with Tree-sitter. |
| `building_graph` | Build the structure / dependency graph. |
| `investigating` | Look for issues. |

The domain also enforces consistency: a running job must have `started_at` and `stage`; a failed job must have `error_code` and `error_message`; only failed jobs may carry error details; `commit_sha` must look like a Git object id.

#### Application: `modules/analysis/application/`

| File | Job |
|---|---|
| `start_analysis.py` | Confirm the repository exists. If an active job already exists, return it (`created=False`). Otherwise insert a new queued job (`created=True`). Retries a few times if two requests race. Does **not** commit. |
| `get_analysis_job.py` | Load by id or raise `AnalysisJobNotFoundError`. |
| `run_analysis_job.py` | Claim the job, clone the repository, record the commit, mark success or failure. Each database step is its own short transaction. The clone happens with **no** open DB transaction. The workspace is deleted when the run ends. |
| `analysis_job_store.py` | Port for save, atomic claim, get by id, get active job, get latest job. |
| `unit_of_work.py` | Port that exposes both job and repository stores on one transaction. |
| `failures.py` | Convert exceptions into stable, user-safe `error_code` / `error_message` values. Raw exception text is never stored as the public message. |

`StartAnalysis` is the HTTP-facing use case. `RunAnalysisJob` is the worker-facing use case. Splitting them is why the API can return in milliseconds while cloning takes seconds or minutes.

#### Infrastructure: `modules/analysis/infrastructure/`

| File | Job |
|---|---|
| `models.py` | `analysis_jobs` table, foreign key to `repositories`, check constraints, and a **partial unique index** so PostgreSQL itself rejects a second queued/running job for the same repository. |
| `analysis_job_store.py` | Persist jobs. `save` uses a savepoint so a uniqueness conflict becomes `ActiveAnalysisJobExistsError` without poisoning the caller’s transaction. `claim` is one conditional `UPDATE ... WHERE status = 'queued'`, so two workers cannot both claim the same job. |
| `unit_of_work.py` | Opens a fresh session, yields job + repository stores, commits or rolls back. Never reuses a request-scoped session. |
| `run_analysis_job.py` | Factory that builds `RunAnalysisJob` with `SubprocessGitClient`, `TemporaryWorkspaceFactory`, and SQLAlchemy unit of work. |

---

### Module: `code_intelligence`

**Product job:** After a repository is cloned, decide which files are worth reading, then parse those files into syntax trees.

This module is **not** on the HTTP path today. It is the next stage of the analysis pipeline (`discovering_files` and `parsing`). The runner will call it with the clone workspace.

```
modules/code_intelligence/
├── domain/
│   ├── languages.py       Language enum and extension → language
│   ├── exclusions.py      Directories never descended into
│   ├── binary.py          NUL-byte binary sniff (Git-style)
│   └── discovery.py       DiscoveredFile, SkipReason, DiscoveryResult
├── application/
│   ├── file_discovery.py  Walk the workspace safely
│   ├── workspace_files.py Read a file without following symlinks
│   ├── parsing.py         SourceParser port and parse result types
│   ├── parse_files.py     Parse every discovered file
│   └── exceptions.py
└── infrastructure/
    ├── grammar_registry.py    Language → Tree-sitter grammar
    └── tree_sitter_parser.py  TreeSitterParser adapter
```

#### Domain

- **Languages:** Python, JavaScript, TypeScript, and others detected from file extension. Ambiguous extensions such as `.h` stay unknown.
- **Exclusions:** `.git`, `node_modules`, `dist`, caches, and similar directories are skipped by name.
- **Binary detection:** a NUL byte in the first 8000 bytes means “treat as binary.”
- **Discovery result:** the list of candidate files, skipped paths with reasons, counts, and whether the walk hit the file limit.

#### Application

- `FileDiscovery` walks the clone **without following symbolic links**. Every open uses `O_NOFOLLOW` relative to an already-open parent, so a path cannot escape the workspace.
- Files that are too large, binary, unreadable, or not regular files are skipped with a reason.
- `ParseFiles` reads each discovered file the same safe way and asks a `SourceParser` to parse it. One file failing does not stop the batch; the failure is recorded in `ParseResult.failures`.
- Syntax errors inside a file are **not** treated as parser crashes. They are kept as diagnostics on the tree, because partial trees are still useful.

#### Infrastructure

- `GrammarRegistry` maps a language (and sometimes an extension) to a Tree-sitter grammar package. `.tsx` uses the TSX grammar; other TypeScript files use the TypeScript grammar. Grammars are imported lazily.
- `TreeSitterParser` implements `SourceParser`. It currently parses Python, JavaScript, and TypeScript.

See `docs/decisions/0001-tree-sitter-parsing.md` for the pinned grammar versions and why TSX is registered separately.

---

### Modules: `investigation` and `reporting`

These packages exist so the later pipeline stages have a home:

- `investigation` will consume parsed structure and look for issues.
- `reporting` will turn those results into findings the UI can show on `/repositories/:id/findings` and `/report`.

They are empty today. They are part of the architecture because the analysis job already lists `investigating` as a stage, and the frontend already has pages for findings and reports.

---

## What happens when an API request arrives

This is the main flow. Every current endpoint follows it, with small differences noted later.

### Step 0 — The process is already running

Uvicorn loads `bugle.main:app`. The FastAPI app has CORS middleware and three routers. Settings and the database engine are created lazily on first use.

### Step 1 — HTTP enters `main.py` / FastAPI

FastAPI matches method + path to a router function in `src/bugle/api/`.

If the path or body is invalid at the HTTP level (for example `repository_id` is not a UUID, or `remote_url` is missing), FastAPI returns **422** before any Bugle use case runs. That check belongs to the API layer.

### Step 2 — CORS and routing

CORS middleware decides whether the browser origin is allowed. Then the matching router function runs.

### Step 3 — The API layer prepares the call

For endpoints that need the database, FastAPI injects a session through `Depends(get_db)`:

1. `get_db` opens a session.
2. The route builds the concrete store with that session.
3. The route builds the use case with the store.
4. The route calls the use case with plain values (`remote_url`, `repository_id`, `job_id`).

The API layer does **not** canonicalize GitHub URLs, decide duplicates, or write SQL. Those belong further in.

### Step 4 — The application layer runs the use case

The use case:

- Applies business rules.
- Creates or loads domain objects.
- Calls ports (`store.save`, `store.get_by_id`, …).
- Raises an application error when the operation cannot succeed.

### Step 5 — Domain objects enforce meaning

When a use case constructs `Repository(...)` or `AnalysisJob(...)`, the domain object validates itself. Illegal combinations (for example a failed job with no error code) cannot exist.

### Step 6 — Infrastructure talks to PostgreSQL (or Git, later)

The store maps the domain object to an ORM model, `merge`s it, and `flush`es. Flush sends SQL now, so unique-constraint and check-constraint errors appear inside the request, while the API can still roll back.

Reads reverse the mapping: ORM row → domain entity.

### Step 7 — The API layer finishes the HTTP response

On success:

- Write endpoints `commit`.
- The route maps the domain object to a Pydantic response model.
- FastAPI serializes JSON and sets the status code (`201`, `202`, `200`, …).

On a known application error:

- Write endpoints `rollback`.
- The route raises `HTTPException` with the matching status (`400`, `404`, `409`).

On an unexpected error:

- The route rolls back and re-raises, so FastAPI returns 500.

Finally `get_db` closes the session, whether the request succeeded or failed.

### Transaction ownership (important)

| Caller | Who commits? | Why |
|---|---|---|
| HTTP route | The API layer (`db.commit()` / `db.rollback()`) | One request = one unit of work. |
| `RunAnalysisJob` | `session_scope` inside the unit of work | The runner uses several short transactions, with cloning in between. |
| Store methods | Nobody. They only flush. | Keeps transaction policy in one place. |

---

## End-to-end flows for every current endpoint

### 1. `GET /health`

**Goal:** Prove the API process is up.

```
Client
  → FastAPI
  → api/health.py
  → core/settings.py          (read app_name)
  → JSON { "status": "ok", "app_name": "Bugle" }
```

| Layer | Work |
|---|---|
| API | Return the health payload. |
| Core | Provide `app_name`. |
| Application / domain / database | Not used. |

The frontend calls this from `frontend/src/features/system/api/get-health.ts` to show backend connection status.

---

### 2. `POST /repositories` — register a repository

**Goal:** Store a public GitHub repository and return its id.

**Example request**

```http
POST /repositories
Content-Type: application/json

{ "remote_url": "https://github.com/owner/repo" }
```

**Success:** `201` and a `RepositoryResponse`. New repositories have `status: "pending"`.

```
Client
  → api/repositories.py
       Pydantic checks remote_url length (1..2048) and optional name
       get_db() opens a session
       SqlAlchemyRepositoryStore(session)
       RegisterRepository(store).register(...)
  → application/register_repository.py
       reject empty URL
       remote_url.normalize_github_clone_url()
       derive name from URL if name omitted
       store.get_by_remote_url()  → DuplicateRepositoryError if present
       Repository(name, canonical_url)     # domain, status=pending
       store.save(repository)
  → infrastructure/repository_store.py
       mapper to_model()
       session.merge + flush
  → api/repositories.py
       db.commit()
       to_repository_response()
  → 201 JSON
```

**Error mapping in the API layer**

| Application error | HTTP |
|---|---|
| Invalid / unsupported URL, empty name | 400 |
| Duplicate remote URL | 409 |
| Pydantic / UUID / missing field | 422 (FastAPI, before the use case) |

**Why each folder is touched**

- `api/repositories.py` — HTTP contract and status codes.
- `application/register_repository.py` — registration rules.
- `application/remote_url.py` — URL safety and canonical identity (`https://github.com/owner/repo.git`).
- `domain/repository.py` — the object being created.
- `application/repository_store.py` — persistence port.
- `infrastructure/repository_store.py` + `models.py` + `mappers.py` — PostgreSQL write.
- `infrastructure/database.py` — session lifecycle.

The frontend calls this from `frontend/src/features/repositories/api/register-repository.ts` when the user submits a URL on the landing page.

---

### 3. `GET /repositories/{repository_id}` — fetch a repository

**Goal:** Return one tracked repository.

```
Client
  → api/repositories.py
       FastAPI parses repository_id as UUID
       GetRepository(SqlAlchemyRepositoryStore(db)).get(id)
  → application/get_repository.py
       store.get_by_id(id)
       missing → RepositoryNotFoundError
  → infrastructure
       SELECT by primary key, map to Repository
  → api
       200 RepositoryResponse
       or 404 if not found
```

This is a read. The route does not commit. The frontend workspace loads the repository this way (`get-repository.ts`).

---

### 4. `POST /repositories/{repository_id}/analyses` — start analysis

**Goal:** Queue analysis work and return immediately.

```
Client
  → api/analyses.py
       StartAnalysis(repository store, job store).start(repository_id)
  → application/start_analysis.py
       repository missing → RepositoryNotFoundError
       active job exists → return that job, created=False
       otherwise create AnalysisJob(repository_id)  # status=queued
       jobs.save(job)
       if unique index conflicts, loop and return the winner’s job
  → infrastructure
       repositories lookup
       analysis_jobs insert (partial unique index on active jobs)
  → api
       db.commit()
       created=True  → dispatch job ID to Celery, then 202 + Location: /analyses/{job_id}
       created=False → 200 (same job body, no Location, no second dispatch)
```

**Why 202:** the HTTP request only **accepts** the work. Cloning is not done here. That keeps the API responsive and keeps Git/network failure out of the request thread.

**Dispatch order:** the API commits the queued job first, then publishes only the job ID string to the existing Celery task. Returning an already queued or running job does not enqueue another task. `StartAnalysis` and `RunAnalysisJob` stay unaware of FastAPI and Celery.

**Reliability limitation:** PostgreSQL commit and Redis publication are not atomic. If dispatch fails after commit, the job stays `queued` and is **not** marked failed. The failure is logged and returned as an HTTP 500. Retrying `POST` while that job is still active returns `200` and does **not** dispatch again. A later recovery path (for example a transactional outbox) is not implemented yet.

**Idempotency:** posting again while a job is still `queued` or `running` returns the existing job with `200`. The database unique index is the last line of defence if two requests arrive at the same time.

The current frontend does not call this endpoint yet. The backend and tests already implement it.

---

### 5. `GET /analyses/{job_id}` — poll job status

**Goal:** Let a client watch progress after the 202.

```
Client
  → api/analyses.py
       GetAnalysisJob(job store).get(job_id)
  → application/get_analysis_job.py
       missing → AnalysisJobNotFoundError
  → infrastructure
       load analysis_jobs row, map to AnalysisJob
  → api
       200 AnalysisJobResponse
       or 404
```

The response includes `status`, `stage`, `attempt`, timestamps, and failure fields. A client polls this until `status` is `succeeded` or `failed`.

Public job JSON currently exposes: `job_id`, `repository_id`, `status`, `stage`, `attempt`, `created_at`, `started_at`, `finished_at`, `error_code`, `error_message`. Internal fields such as `commit_sha` stay in the domain/database until an API chooses to publish them.

---

## The analysis pipeline after the HTTP request

HTTP ends when the job is queued. The rest of the work is designed to run **outside** the request, in a worker.

### Current runner flow (`RunAnalysisJob`)

```
Worker (future) or test
  → build_run_analysis_job()          # infrastructure wiring
  → RunAnalysisJob.run(job_id)
       1. short transaction: claim job (queued → running, stage=cloning)
          load the repository
       2. no DB transaction:
          create workspace job-<job_id>
          CloneRepository.clone(remote_url, workspace)
          resolve HEAD commit SHA
          delete workspace
       3. short transaction: record commit, mark job succeeded,
          set repository status to ready
       on any error:
          classify_failure() → safe error_code/message
          short transaction: mark job failed
```

| Step | Folder | Why that folder |
|---|---|---|
| Wire Git + DB + workspace | `analysis/infrastructure/run_analysis_job.py` | Production adapters belong in infrastructure. |
| Claim / succeed / fail | `analysis/application/run_analysis_job.py` | Job lifecycle is a use case. |
| Legal status changes | `analysis/domain/analysis_job.py` | Only the domain may define transitions. |
| Atomic claim | `analysis/infrastructure/analysis_job_store.py` | Concurrency is a database concern. |
| Clone | `repository/application/clone_repository.py` + `repository/infrastructure/git_client.py` | Cloning is a repository capability reused by analysis. |
| Size / timeout limits | settings + clone use case + Git client | Limits are configuration; enforcement is application/infrastructure. |
| Safe error text | `analysis/application/failures.py` | Clients should see stable codes, not Git stderr. |

If the job is missing or not `queued`, `claim` returns false and `run` returns `None`. That is how a second worker stays harmless.

### Planned pipeline (stages already named in the domain)

```
cloning
  → discovering_files     code_intelligence.FileDiscovery
  → parsing               code_intelligence.ParseFiles + TreeSitterParser
  → building_graph        future
  → investigating         modules/investigation (future)
  → reporting/findings    modules/reporting (future)
```

`RunAnalysisJob` currently stops after a successful clone. Discovery and parsing are implemented and tested as libraries, waiting to be called from the runner and to advance `job.stage`.

### Why cloning is isolated

- The clone workspace path is internal. API responses never include filesystem paths.
- Each job gets its own directory named after the job id.
- The workspace is removed after success or failure.
- Database connections are not held during `git clone`.
- Git runs with hooks disabled and prompts disabled.

---

## HTTP API reference

Base URL in development: `http://127.0.0.1:8000`.

Interactive OpenAPI docs: `http://127.0.0.1:8000/docs`.

### `GET /health`

| | |
|---|---|
| Success | `200` `{ "status": "ok", "app_name": "Bugle" }` |
| Layer path | API → core settings |

### `POST /repositories`

| | |
|---|---|
| Body | `{ "remote_url": string, "name"?: string }` |
| Success | `201` repository JSON |
| Errors | `400` invalid/unsupported URL or name; `409` already registered; `422` invalid body |
| Layer path | API → `RegisterRepository` → URL rules + `Repository` → SQLAlchemy store → `repositories` table |

Response fields: `id`, `name`, `remote_url` (canonical `.git` URL), `default_branch`, `status`, `created_at`.

### `GET /repositories/{repository_id}`

| | |
|---|---|
| Success | `200` repository JSON |
| Errors | `404` unknown id; `422` id is not a UUID |
| Layer path | API → `GetRepository` → store → domain → JSON |

### `POST /repositories/{repository_id}/analyses`

| | |
|---|---|
| Success | `202` new job queued and dispatched, header `Location: /analyses/{job_id}` |
| Also | `200` if that repository already has a queued or running job |
| Errors | `404` repository not found; `422` invalid UUID; `500` if Celery dispatch fails after the job was committed |
| Layer path | API → `StartAnalysis` → commit → Celery dispatch of the job ID → `analysis_jobs` table |

### `GET /analyses/{job_id}`

| | |
|---|---|
| Success | `200` job JSON |
| Errors | `404` unknown job; `422` invalid UUID |
| Layer path | API → `GetAnalysisJob` → job store → JSON |

---

## Database, migrations, and configuration

### Tables

**`repositories`**

| Column | Meaning |
|---|---|
| `id` | UUID primary key |
| `name` | Display name |
| `remote_url` | Canonical clone URL |
| `default_branch` | Optional |
| `status` | `pending` / `cloning` / `ready` / `failed` |
| `created_at` | Timezone-aware timestamp |

**`analysis_jobs`**

| Column | Meaning |
|---|---|
| `id` | UUID primary key (`job_id` in the API) |
| `repository_id` | FK to `repositories`, cascade delete |
| `status` | `queued` / `running` / `succeeded` / `failed` |
| `stage` | Current pipeline stage, or null while queued |
| `attempt` | Incremented each time a worker claims the job |
| `commit_sha` | Commit that was cloned |
| `error_code`, `error_message` | Set only when failed |
| `created_at`, `started_at`, `finished_at`, `heartbeat_at` | Lifecycle timestamps |

The partial unique index `uq_analysis_jobs_active_repository` allows many historical jobs per repository, and only one job whose status is `queued` or `running`.

### `migrations/`

Alembic revisions live in `migrations/versions/`:

1. `1db2655c7d7c` — create `repositories`
2. `7c4e2a9d1f3b` — create `analysis_jobs`

`migrations/env.py` loads Bugle settings and ORM metadata so migrations use the same database URL as the app.

Apply schema with:

```bash
alembic upgrade head
```

### Configuration files

Copy `.env.example` to `.env` and set `DATABASE_URL`. Clone limits can be overridden with `CLONE_TIMEOUT_SECONDS`, `CLONE_MAX_BYTES`, and `CLONE_WORKSPACE_ROOT`.

---

## Frontend

The frontend is a separate Vite app. It is a client of the backend API. It does not contain Bugle’s business rules.

```
frontend/src/
├── app/                 Router and providers
├── config/env.ts        API base URL
├── lib/api-client.ts    fetch wrapper and API error parsing
├── features/
│   ├── landing/         Marketing / start page
│   ├── repositories/    Register and load a repository
│   ├── workspace/       Pages for one repository
│   ├── scanning/        Analysis stage labels (UI)
│   ├── graph/           Graph workspace UI
│   ├── system/          Health check
│   └── ...
└── components/          Shared UI
```

| Frontend area | Backend call today |
|---|---|
| `features/system` | `GET /health` |
| `features/repositories` | `POST /repositories`, `GET /repositories/{id}` |
| Workspace routes `/repositories/:id`, `/graph`, `/findings`, `/report` | Load the repository; analysis/graph/findings data is not served by the API yet |

Frontend routes:

| Path | Page |
|---|---|
| `/` | Landing, URL form |
| `/repositories/:repositoryId` | Overview |
| `/repositories/:repositoryId/graph` | Graph |
| `/repositories/:repositoryId/findings` | Findings |
| `/repositories/:repositoryId/report` | Report |

When the landing form succeeds, the UI navigates to `/repositories/{id}` and loads that repository from the API. That is the current browser-to-backend loop.

---

## Tests

```
tests/
├── unit/            Fast tests with fakes; no real GitHub, often no real DB
│   ├── api/         HTTP validation (422) without a database
│   ├── repository/
│   ├── analysis/
│   └── code_intelligence/
├── integration/     Real PostgreSQL
│   ├── api/         Full HTTP → use case → database
│   ├── repository/
│   └── analysis/    Store, claim races, clone pipeline
├── e2e/             Reserved
└── evaluation/      Reserved
```

| Kind | What it proves |
|---|---|
| Unit | A use case or domain rule works with fake ports. |
| Integration API | A real request travels through every layer into PostgreSQL and back. |
| Integration analysis | Claiming, uniqueness, and cloning behave under a real database. |

Run backend tests with `pytest`. Integration tests need PostgreSQL and `alembic upgrade head`.

---

## What is implemented today, and what is reserved

| Capability | HTTP API | Application code | Notes |
|---|---|---|---|
| Health check | Yes | n/a | |
| Register / get repository | Yes | Yes | Frontend uses both. |
| Queue / get analysis job | Yes | Yes | Frontend does not call these yet. |
| Run analysis (clone) | No (worker) | Yes (`RunAnalysisJob`) | Worker package is still empty. |
| Discover files | No | Yes | `code_intelligence` |
| Parse with Tree-sitter | No | Yes | Python, JavaScript, TypeScript |
| Build graph | No | No | Stage name reserved |
| Investigate / report | No | No | Modules reserved |
| Background worker process | No | Wiring factory exists | `workers/` is empty |

Use this table when reading the code: a folder can be real and tested even if no HTTP route calls it yet. `code_intelligence` and `RunAnalysisJob` are in that category.

---

## How to run

### Backend

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env
# edit DATABASE_URL, then:
alembic upgrade head
uvicorn bugle.main:app --reload --host 127.0.0.1 --port 8000
```

### Frontend

```bash
cd frontend
npm install
npm run dev
```

The UI defaults to `http://127.0.0.1:8000`. Override with `VITE_API_BASE_URL` if needed.

### Quick API check

```bash
curl http://127.0.0.1:8000/health

curl -X POST http://127.0.0.1:8000/repositories \
  -H 'Content-Type: application/json' \
  -d '{"remote_url":"https://github.com/owner/repo"}'
```

---

## How to read the codebase from here

1. Start at `src/bugle/main.py` to see which routers exist.
2. Open the matching file in `src/bugle/api/` to see the HTTP contract.
3. Follow the use case into `src/bugle/modules/<feature>/application/`.
4. Read `domain/` for the object and its rules.
5. Read `infrastructure/` for SQL, Git, or Tree-sitter.
6. If the work is slow (clone, parse), look for a worker/use-case runner rather than expecting it inside the HTTP route.

If you remember only one thing: **when an API hits the backend, the API layer translates HTTP, the application layer performs the use case, the domain layer guards the business objects, and the infrastructure layer talks to PostgreSQL, Git, the filesystem, and Tree-sitter.**
