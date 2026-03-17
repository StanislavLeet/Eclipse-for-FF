# CLAUDE.md — Eclipse: Second Dawn Project

This file contains project-specific instructions for Claude Code. Follow these patterns for all code changes.

---

## Environment

- Python 3.11, virtualenv at `./venv`
- Run commands via `venv/bin/<tool>` (e.g. `venv/bin/pytest`, `venv/bin/ruff`)
- Never activate the venv; always use the full path

---

## Architecture

### Layers

```
routers/   →  schemas/  →  services/  →  models/
(HTTP)        (Pydantic)   (business)    (SQLAlchemy)
```

- **Routers** (`app/routers/`) — FastAPI `APIRouter`, HTTP only, no business logic
- **Services** (`app/services/`) — all game logic, called by routers and directly in tests
- **Models** (`app/models/`) — SQLAlchemy 2.0 declarative with `Mapped`/`mapped_column`
- **Schemas** (`app/schemas/`) — Pydantic v2 request/response models
- **Data** (`app/data/`) — static game data (factions, technologies, tiles); pure Python, no DB

### Key files

| File | Purpose |
|---|---|
| `app/models/base.py` | `DeclarativeBase` — import Base from here |
| `app/models/__init__.py` | **Must import every model** so `Base.metadata.create_all` registers all tables |
| `app/models/enums.py` | Centralised enum definitions (`GameStatus`, `GamePhase`, `MapSize`, `ActionTokenState`, `Species`, `RulesModule`). Import enums from here, not from `app.models.game` or `app.models.player`. |
| `app/models/hex_structure.py` | `HexStructure` — Orbitals and Monoliths; `STRUCTURE_VP` dict used by `victory_service` |
| `app/models/game_tech_market.py` | `GameTechMarket` — per-game technology market state (must be initialized at game start) |
| `app/models/diplomacy.py` | `DiplomaticRelation` — ambassador exchange between players |
| `app/models/reputation_tile.py` | `GameReputationTile` — reputation tiles drawn during combat |
| `app/models/discovery_tile.py` | `DiscoveryTile` — per-game shuffled discovery deck; one row per template tile per game (must be initialized at game start) |
| `app/models/sector_token.py` | `SectorToken` — live NPC defenders (Ancient/Guardian/GCDS) on hex tiles; used for frontend rendering |
| `app/models/player_economy.py` | Computed economy dataclass (not a DB table) |
| `app/database.py` | Async engine + `get_db()` dependency |
| `app/config.py` | `Settings` using `pydantic_settings.SettingsConfigDict` (NOT `class Config`) |
| `app/dependencies.py` | `get_current_user()` FastAPI dependency |
| `app/main.py` | App creation, CORS, router registration, static file mount |
| `app/data/factions.py` | Rules-accurate faction roster; `FACTION_DATA` dict + `get_unavailable_factions()` |
| `app/data/discovery_tiles.py` | Discovery tile template catalog (`DISCOVERY_TILE_TEMPLATES`) |
| `app/data/reputation_tiles.py` | Reputation tile catalog (`REPUTATION_TILES`) |
| `app/data/npc_blueprints.py` | Ancient / Guardian / GCDS hardcoded combat stats |
| `app/data/setup_rules.py` | Player-count-dependent map layout rules |
| `app/data/diplomacy_rules.py` | Diplomacy constants: `AMBASSADORS_PER_PLAYER`, `AMBASSADOR_VP` — source of truth for ambassador limit and end-game VP |
| `app/services/discovery_service.py` | `initialize_discovery_deck` / `draw_discovery_tile` / `apply_discovery_effect` / `initialize_reputation_deck` / `draw_reputation_tiles` / `get_unresolved_discovery_tiles` |

---

## Database

- **Production**: `postgresql+asyncpg://...` (set in `.env`)
- **Tests**: `sqlite+aiosqlite:///./test.db`
- All DB operations are async (`await db.execute(...)`, `await db.commit()`, etc.)
- Use `await db.flush()` to get auto-generated IDs before committing

### Adding a new model

1. Create `app/models/<name>.py` with `class Foo(Base)`
2. Add `from app.models.<name> import Foo  # noqa: F401` to `app/models/__init__.py`
3. Generate migration: `venv/bin/alembic revision --autogenerate -m "add foo"`
4. Apply: `venv/bin/alembic upgrade head`

---

## Config

Use `pydantic-settings` with `SettingsConfigDict`:

```python
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    database_url: str = "sqlite+aiosqlite:///./test.db"
```

**Never** use the old-style `class Config` inner class.

---

## Testing

- Framework: `pytest-asyncio` with `asyncio_mode = "auto"` (in `pyproject.toml`)
- All test fixtures are **function-scoped** (not session-scoped)
- Test DB: SQLite via `aiosqlite`

### Fixture chain

```
db_engine  →  db_session  →  db_client
(creates schema)  (async session)  (FastAPI test client with DB override)
```

- `db_client` — `httpx.AsyncClient` with `ASGITransport`; use for integration tests
- `db_session` — `AsyncSession`; use for direct service-level tests (adds coverage)

### Coverage note

**Tests using `db_client` (HTTP) do NOT contribute to `pytest-cov` coverage** for router/service code because `httpx.ASGITransport` does not get traced by `coverage.py` in Python 3.11 + pytest-asyncio 1.3.0. Write direct `db_session` tests for any module where coverage is low.

### Running tests

```bash
venv/bin/pytest                           # full suite
venv/bin/pytest --cov=app -q              # with coverage
venv/bin/pytest tests/test_games.py -v   # single module
venv/bin/pytest tests/rules/ --cov=app/services --cov-report=term-missing -q  # rules coverage
venv/bin/pytest tests/integration/ -v    # notification integration tests
venv/bin/pytest tests/frontend/ -v       # frontend rendering tests
```

Coverage target: **85%+** for rules-critical backend services.

---

## Linting

```bash
venv/bin/ruff check .        # check
venv/bin/ruff check . --fix  # auto-fix
```

All new code must pass ruff before committing. Never use `# noqa` to suppress errors in production code (only in `__init__.py` for re-export imports).

---

## Migrations

```bash
venv/bin/alembic upgrade head                              # apply all
venv/bin/alembic downgrade -1                             # roll back one
venv/bin/alembic revision --autogenerate -m "description" # generate
```

Migration files live in `alembic/versions/`. The `env.py` uses `asyncio.run` to handle async engines.

---

## Commit conventions

- Prefix: `feat:`, `fix:`, `test:`, `docs:`, `refactor:`
- Example: `feat: Task 5 - resource income, colonization, upkeep engine`
- One logical change per commit; always include tests

---

## Common pitfalls

1. **Missing model import in `__init__.py`** — causes "no such table" in tests even though the model file exists. Always add new models to `app/models/__init__.py`.
2. **`class Config` in Settings** — use `SettingsConfigDict` instead or pydantic will warn/error.
3. **`asyncio_mode = "auto"`** — do NOT add `@pytest.mark.asyncio` to individual tests; the global setting covers all async tests.
4. **Function-scoped fixtures** — using session-scoped fixtures with `asyncio_mode = "auto"` causes event loop conflicts. Keep all fixtures function-scoped.
5. **Game deletion is status-dependent** — `DELETE /games/{id}` for a **lobby** game calls `delete_game_directly()` and returns immediately. For an **active** game it calls `request_or_approve_game_deletion()` to start an approval workflow. Never route lobby deletions through the approval workflow; doing so creates a `GameDeletionRequest` record instead of deleting the game.
6. **`select-species` endpoint is permanently removed — returns HTTP 410** — `POST /games/{id}/select-species` always raises 410 Gone. Use `POST /games/{id}/select-faction` with `{"faction_id": "random"}` for random faction assignment. Do not call the species endpoint in any new code or test.
7. **`GamePhase` values changed** — the old `"strategy"` and `"activation"` phase values no longer exist. The canonical phases are `"action"`, `"combat"`, `"upkeep"`. Any code or test constructing `GamePhase.strategy` / `GamePhase.activation` will fail with an enum lookup error.
8. **Faction dual-board exclusion** — `terran_directorate` and `eridani_empire` share a physical double-sided board. Selecting one blocks the other via `get_unavailable_factions()`. The `select_faction` service enforces this; `select_species` does not. Do not bypass `select_faction` by assigning `faction_id` directly without calling `get_unavailable_factions`.
9. **Ancient ship parts bypass the tech-unlock check** — components with `is_ancient_part = True` (obtained from discovery tiles) can be installed on blueprints without owning the associated `requires_tech`. Do not add a tech-lock guard for ancient parts; the bypass is intentional and rules-accurate.
10. **`action_counts` must be reset each round** — `Player.action_counts` accumulates per-action-type usage within a round to drive cost escalation. It is reset to `{}` by `_reset_action_counts()` in `turn_engine.py` at the start of each round. Tests that call `submit_action` multiple times in the same round without going through `advance_phase` must not expect round-1 costs after the first action of each type.
11. **`score_breakdown` is canonical; `vp_breakdown` is a legacy alias** — both fields exist on `Player` and are written simultaneously by `calculate_final_vp`. All new scoring code must write to `Player.score_breakdown`. Reading `vp_breakdown` in new services is acceptable (they are always identical) but `score_breakdown` is the primary key.
12. **`council` module is gone** — `app/routers/council.py`, `app/services/council_service.py`, and `app/models/council.py` have been replaced by the diplomacy system. Any import of these old paths will raise `ImportError`. Use `app/routers/diplomacy.py` and `app/services/diplomacy_service.py` instead.
13. **Game-start initialization** — some models require rows to be inserted when a game starts (not just by Alembic). `GameTechMarket` and the discovery/reputation decks are initialized by `initialize_tech_market` / `initialize_discovery_deck` / `initialize_reputation_deck` called from `game_service.start_game`. New models that require per-game rows must follow the same pattern.
14. **`faction_vp_bonus` is display-only text; `faction_bonus` in `score_breakdown` is the computed value** — `FactionData.faction_vp_bonus` in `app/data/factions.py` is a human-readable description string. The actual end-game computation is in `victory_service.calculate_faction_bonus_vp`, which is called by `calculate_final_vp` and writes its result to `score_breakdown["faction_bonus"]`. Do NOT read `faction_vp_bonus` as a numeric value; use `score_breakdown["faction_bonus"]` for the scored amount.
15. **`combat_service` skips battles between diplomatically allied players** — `_resolve_combat_at_hex` calls `are_in_active_diplomacy` before resolving each player-vs-player battle. Players with an active diplomatic relation are never placed in combat against each other. Do not remove or bypass this call; it is the rules-correct implementation of the ambassador protection rule.
16. **`SectorToken` rows are created by `map_generator`, not manually** — `app/services/map_generator.py` inserts `SectorToken` rows for Ancient/Guardian/GCDS defenders when a game starts. Do not insert `SectorToken` rows directly in tests or other services; always let `start_game` → `map_generator` handle them. Manually inserted tokens bypass shuffle logic and NPC placement rules.
