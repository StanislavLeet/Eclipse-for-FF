# Eclipse: Second Dawn for the Galaxy

Browser-based digital implementation of the [Eclipse: Second Dawn for the Galaxy](https://lautapelit.fi/eclipse/) board game. Supports async turn-based multiplayer with email notifications.

**Stack:** Python 3.11 · FastAPI · SQLAlchemy 2.0 async · PostgreSQL · Alembic · Vanilla JS + SVG frontend

---

## Локальная инструкция на русском

Подробная пошаговая инструкция для локального запуска и проверки функциональности: [`docs/local-testing-setup-ru.md`](docs/local-testing-setup-ru.md).

---

## Prerequisites

- Python 3.11+
- PostgreSQL (local install or Docker)
- (Optional) `make` for convenience shortcuts

---

## Local Setup

### 1. Clone and create virtualenv

```bash
git clone <repo-url>
cd "Eclipse second dawn project"
python3.11 -m venv venv
source venv/bin/activate
```

> **Note for Claude Code:** Do not activate the venv. Always invoke tools via their full path, e.g. `venv/bin/pytest`, `venv/bin/ruff`. See `CLAUDE.md` for details.

### 2. Install dependencies

```bash
# Runtime + dev dependencies
pip install -r requirements.txt -r requirements-dev.txt

# Or via make
make dev-install
```

### 3. Configure environment

```bash
cp .env.example .env
# Edit .env — set DATABASE_URL and SECRET_KEY at minimum
```

Key variables in `.env`:

| Variable | Example | Notes |
|---|---|---|
| `DATABASE_URL` | `postgresql+asyncpg://user:pass@localhost/eclipse_game` | Production DB |
| `SECRET_KEY` | `change-me-32-chars-min` | JWT signing key |
| `SMTP_HOST` | `smtp.example.com` | Email notifications (optional) |
| `SMTP_PORT` | `587` | |
| `SMTP_USER` | `noreply@example.com` | |
| `SMTP_PASSWORD` | `...` | |
| `BASE_URL` | `https://your-domain.example.com` | Base URL used in email notification links |
| `SMTP_FROM` | `noreply@eclipse-game.local` | Sender address for notification emails |

### 4. Create database and run migrations

```bash
# Create the database (PostgreSQL must be running)
make dev-db          # runs: createdb eclipse_game

# Apply all Alembic migrations
make migrate         # runs: alembic upgrade head
```

### 5. Start the development server

```bash
make run
# or directly:
venv/bin/uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

The API is now at `http://localhost:8000` and the interactive docs at `http://localhost:8000/docs`.

The frontend is served as static files by the same FastAPI process — open `http://localhost:8000/` in your browser to access the game UI.

### 6. Seed / initial setup

No seed script is required. The database schema is fully created by Alembic migrations.
To start a game:

1. Register player accounts via `POST /auth/register` (or the registration UI).
2. One player creates a game via `POST /games`.
3. Invite other players via `POST /games/{id}/invite` and share the token link.
4. Each invited player joins via `POST /games/{id}/join` with their token.
5. Players select factions via `POST /games/{id}/select-faction` — body: `{"faction_id": "<id>"}`.
   Pass `"random"` to have the server assign an available faction at random.
6. The host starts the game via `POST /games/{id}/start`.

For detailed manual playthrough steps see [`docs/test-playbooks/full-game-checklist.md`](docs/test-playbooks/full-game-checklist.md).

---

## Development Commands

| Command | What it does |
|---|---|
| `make run` | Start uvicorn dev server with auto-reload |
| `make test` | Run full test suite (pytest) |
| `make test-unit` | Run only unit-marked tests |
| `make test-integration` | Run only integration-marked tests |
| `make test-rules` | Run only rules-marked tests |
| `make test-frontend` | Run only frontend-marked tests |
| `make test-cov` | Run tests with coverage report |
| `make lint` | Run ruff linter |
| `make lint-fix` | Run ruff linter and auto-fix issues |
| `make migrate` | Apply pending Alembic migrations |
| `make migrate-down` | Roll back the last migration |
| `make install` | Install runtime dependencies only |
| `make dev-install` | Install runtime + dev dependencies |
| `make dev-db` | Create the `eclipse_game` PostgreSQL database |
| `make test-rules-cov` | Run rules tests with service coverage report |

### Run tests directly

```bash
# All tests
venv/bin/pytest

# With coverage
venv/bin/pytest --cov=app --cov-report=term-missing

# By marker
venv/bin/pytest -m unit -v
venv/bin/pytest -m integration -v
venv/bin/pytest -m rules -v
venv/bin/pytest -m frontend -v

# Single file
venv/bin/pytest tests/test_games.py -v
```

### Test marker categories

Tests are tagged with markers for targeted runs:

| Marker | When to use |
|---|---|
| `unit` | Pure Python logic; no DB or HTTP. Fastest to run. |
| `integration` | Requires a DB session or HTTP client (SQLite in tests). |
| `rules` | Asserts rules-accurate game behaviour. May use DB. |
| `frontend` | Frontend/JS tests. |

Apply markers in test files: `@pytest.mark.rules` etc.

### Lint

```bash
venv/bin/ruff check .
venv/bin/ruff check . --fix   # auto-fix
```

### Migrations

```bash
# Apply
venv/bin/alembic upgrade head

# Rollback one
venv/bin/alembic downgrade -1

# Create new migration
venv/bin/alembic revision --autogenerate -m "describe change"
```

---

## Project Structure

```
.
├── app/
│   ├── main.py              # FastAPI app + router registration
│   ├── config.py            # Settings (pydantic-settings)
│   ├── database.py          # Async engine + get_db() dependency
│   ├── dependencies.py      # get_current_user() dependency
│   ├── models/              # SQLAlchemy ORM models
│   ├── routers/             # FastAPI routers (auth, games, turns, …)
│   ├── schemas/             # Pydantic request/response schemas
│   ├── services/            # Business logic layer
│   └── data/                # Static game data (factions, technologies, …)
├── alembic/                 # Database migration scripts
├── frontend/                # Vanilla JS + SVG board frontend
├── tests/                   # pytest test suite
├── docs/                    # Plans and reference docs
├── Makefile
├── pyproject.toml
├── requirements.txt
├── requirements-dev.txt
└── .env.example
```

---

## API Overview

| Router | Base path | Purpose |
|---|---|---|
| auth | `/auth` | Register, login, JWT, logout |
| games | `/games` | Create/join games, lobby, invites, deletion, faction selection |
| turns | `/games/{id}/...` | Submit actions, advance phases, player resources |
| research | `/games/{id}/...` | Tech market, research technologies |
| ships | `/games/{id}/...` | Build ships, upgrade blueprints |
| combat | `/games/{id}/...` | Resolve combat, view logs, retreat |
| diplomacy | `/games/{id}/...` | Ambassador exchange, relation state, traitor token |

Interactive API docs: `GET /docs` (Swagger UI) or `GET /redoc`.

### Game Lifecycle Endpoints

#### Inviting and Joining

| Endpoint | Auth | Description |
|---|---|---|
| `POST /games/{id}/invite` | Player in game | Send an invite; body: `{"invitee_email": "<email>"}`. Returns a token. |
| `POST /games/{id}/join` | Any user | Join via token; body: `{"token": "<token>"}`. |

#### Faction Selection

`POST /games/{id}/select-faction` — body: `{"faction_id": "<faction_id>"}`.

- Pass any valid faction ID (e.g. `"terran_directorate"`, `"hydran_progress"`) to select that faction. All factions are exclusive — each may only be chosen by one player per game.
- Pass `"random"` to have the server assign an available faction at random.
- The Terran Directorate and Eridani Empire share a double-sided physical board; selecting one makes the other unavailable for the same game.

#### Game Deletion

| Endpoint | Auth | Description |
|---|---|---|
| `DELETE /games/{id}` | Host only | Delete a lobby game immediately, or initiate a player-approval workflow for an active game. |
| `POST /games/{id}/delete/approve` | Player in game | Approve a pending deletion request. Game is deleted once all players approve. |

Lobby games are deleted instantly by the host. Active games require the host to initiate deletion and every other player to approve via the approval endpoint.

All `GameResponse` objects include a `deletion_status` field (null when no deletion is in progress) with fields: `request_id`, `status`, `requested_by_user_id`, `pending_approvals`, `is_current_user_approved`, `can_current_user_approve`.

---

## Running Tests

Tests use SQLite (`sqlite+aiosqlite:///./test.db`) — no PostgreSQL required.

```bash
venv/bin/pytest                          # all 1500+ tests
make validate                            # lint + full test suite in one command
venv/bin/pytest --cov=app -q             # with coverage summary
venv/bin/pytest tests/test_combat.py -v  # single module
venv/bin/pytest tests/rules/ -v         # rules-critical service tests only
```

Coverage target: **85%+** for rules-critical backend services (currently met).
See [`docs/test-playbooks/full-game-checklist.md`](docs/test-playbooks/full-game-checklist.md) for the manual end-to-end playthrough checklist.

---

## Docker (Optional)

A `Dockerfile` and `docker-compose.yml` are not yet included. To run with Docker:

1. Build an image from the repo root using a standard Python 3.11 slim base.
2. Set `DATABASE_URL` to point at a PostgreSQL container.
3. Run `alembic upgrade head` as an entrypoint step before starting uvicorn.

---

## Game Rules Reference

See [`docs/game-rules-reference.md`](docs/game-rules-reference.md) for a developer-oriented summary of faction abilities, technology effects, and VP scoring rules.
See [`docs/rules/rules-gap-analysis.md`](docs/rules/rules-gap-analysis.md) for the current audit of implementation gaps vs. the rules PDF.
See [`docs/rules/domain-model.md`](docs/rules/domain-model.md) for the authoritative vocabulary and domain model reference.
