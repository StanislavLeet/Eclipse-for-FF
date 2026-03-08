# Eclipse: Second Dawn for the Galaxy - Rules-Accurate Web App Implementation Plan

## Overview
A browser-based, rules-accurate digital implementation of Eclipse: Second Dawn for the Galaxy.
Built with Python FastAPI + PostgreSQL backend and a JavaScript browser frontend. Supports turn-based async multiplayer
with email notifications. Private use among friends and family.

## Context
- Files involved: existing backend/frontend codebase generated from the prior implementation plan
- Related patterns: preserve project structure where it is useful, but replace incorrect domain assumptions with rules-accurate ones
- Dependencies: Python 3.11+, FastAPI, SQLAlchemy, PostgreSQL, Alembic, Jinja2, pytest, JavaScript (SVG/Canvas board rendering), smtplib or SendGrid for email
- Source of truth for game rules: the provided Eclipse: Second Dawn for the Galaxy PDF and its setup / round / combat / diplomacy / scoring model (Eklips.pdf)

## Development Approach
- **Testing approach**: strict TDD for rules-critical modules, integration tests for APIs, frontend tests for user flows
- Complete each task fully before moving to the next
- Backend: FastAPI REST API serving JSON to a browser frontend
- Frontend: Vanilla JavaScript + SVG/Canvas for the hex board, HTML/CSS for UI panels
- Database: PostgreSQL via SQLAlchemy ORM with Alembic migrations
- **CRITICAL: every task MUST include new/updated tests**
- **CRITICAL: all tests must pass before starting next task**
- **CRITICAL: whenever an existing module encodes incorrect game logic, replace the logic before building downstream features on top of it**
- **CRITICAL: acceptance criterion is a fully playable web app that follows the provided rules PDF, not just a passing test suite**

---

## Implementation Steps

### Task 1: Baseline Audit & Reset Incorrect Domain Assumptions

**Files:**
- Create: `docs/rules/rules-gap-analysis.md`
- Create: `docs/rules/domain-model.md`
- Modify: `README.md`
- Modify: `tests/conftest.py`

- [x] Audit the current codebase against the provided rules PDF and document every domain mismatch blocking a rules-accurate implementation
- [x] Freeze the target vocabulary for the project: factions, sectors, influence discs, colony ships, reputation tiles, ambassadors, traitor token, discovery tiles, rare technologies, Ancients, Guardians, GCDS
- [x] Document the canonical round structure: Action phase -> Combat phase -> Upkeep phase
- [x] Document the canonical scoring model and explicitly mark deprecated assumptions from the previous implementation
- [x] Add a test marker split for `unit`, `integration`, `rules`, and `frontend`
- [x] Add a CI/local test command set in README / Makefile so every later task has a consistent validation flow
- [x] Write tests: baseline smoke tests still pass, test markers work, documentation files exist and are referenced
- [x] Run test suite - must pass before task 2

### Task 2: Core Database & Model Normalization

**Files:**
- Modify: `app/models/game.py`
- Modify: `app/models/player.py`
- Modify: `app/models/base.py`
- Modify: `app/models/__init__.py`
- Create: `app/models/enums.py`
- Create: `alembic/versions/00x_rules_normalization.py`

- [x] Normalize game-level enums and persistence for `status`, `phase`, `map_size`, `player_count`, and `rules_modules`
- [x] Replace incorrect player fields such as simplified `species` assumptions with a rules-accurate `faction_id` model
- [x] Add persistence fields for `passed`, `action_token_state`, `traitor_token`, `eliminated`, and final score breakdown storage
- [x] Add persistent support for optional rules modules (for example Hyperlanes/Hyperportals if enabled)
- [x] Ensure migrations preserve existing data where possible or provide a clean reset migration path for local/private deployment
- [x] Write model tests: enum persistence, migration coverage, player/game relationship integrity, nullable/non-nullable rules validation
- [x] Run test suite - must pass before task 3

### Task 3: Authentication, Sessions, and Lobby Access Control

**Files:**
- Modify: `app/routers/auth.py`
- Modify: `app/schemas/auth.py`
- Modify: `app/services/auth_service.py`
- Modify: `app/dependencies.py`
- Modify: `app/main.py`
- Modify: `tests/test_auth.py`

- [x] Keep registration/login flow working while tightening access control around lobby/game ownership and participant-only game access
- [x] Ensure invite acceptance creates a lobby participant but does not assign faction data until faction selection
- [x] Add authorization guards so only host can start game, only participants can inspect private game state, and only active players can submit actions
- [x] Add session lifecycle coverage for logout / token invalidation across protected routes
- [x] Write tests: register, login, logout, private game access denial, host-only start, non-participant action rejection
- [x] Run test suite - must pass before task 4

### Task 4: Faction Roster & Lobby Setup

**Files:**
- Create: `app/data/factions.py`
- Modify: `app/data/species.py`
- Modify: `app/services/game_service.py`
- Modify: `app/schemas/game.py`
- Modify: `app/routers/games.py`
- Create: `tests/rules/test_faction_setup.py`

- [x] Replace the simplified species list with a rules-accurate faction roster including separate human factions and alien factions
- [x] Encode dual-sided board pairing/exclusion so selecting a human faction removes the paired alien faction from the available pool when applicable
- [x] Store exact faction metadata: starting sector ID, starting resources, colony ship count, starting technologies, blueprint defaults, faction abilities, faction end-game bonus
- [x] Update lobby APIs so faction selection validates uniqueness and rules-accurate availability
- [x] Return faction setup data to the frontend in a UI-friendly format without leaking hidden information
- [x] Write tests: unique faction enforcement, faction pair exclusion, faction metadata completeness, lobby ready-state validation
- [x] Run test suite - must pass before task 5

### Task 5: Sector Data, Discovery Data, and Setup Catalogs

**Files:**
- Modify: `app/data/system_tiles.py`
- Create: `app/data/discovery_tiles.py`
- Create: `app/data/reputation_tiles.py`
- Create: `app/data/npc_blueprints.py`
- Create: `app/data/setup_rules.py`
- Create: `tests/rules/test_static_game_data.py`

- [x] Normalize all sector definitions to a rules-accurate data format: sector ID, ring, wormholes, planets, discovery token presence, neutral defender type, printed VP, special flags
- [x] Add discovery tile data and reputation tile data as separate static catalogs with all gameplay-relevant effects
- [x] Add setup-time NPC blueprint data for Ancients, Guardians, and GCDS
- [x] Add setup helper data for player-count-dependent layouts, start-sector positions, guardian-sector rules, and optional Hyperlanes/Hyperportals inclusion
- [x] Validate all static catalogs for duplicate IDs, invalid references, and impossible setup combinations
- [x] Write tests: sector catalog completeness, discovery/reputation uniqueness, NPC blueprint validity, player-count setup constraints
- [x] Run test suite - must pass before task 6

### Task 6: Galaxy Setup & Map Generation

**Files:**
- Modify: `app/models/hex_tile.py`
- Modify: `app/models/system.py`
- Modify: `app/services/map_generator.py`
- Create: `app/models/sector_token.py`
- Create: `tests/rules/test_map_generation.py`

- [x] Generate a rules-accurate initial galaxy with Galactic Center, ring layout, faction-specific starting sectors, and correct player-count geometry
- [x] Add guardian-sector placement in unused start zones and enforce the six-player exception
- [x] Respect optional Hyperlanes/Hyperportals module configuration during sector pool creation and map setup
- [x] Persist sector orientation / rotation because wormhole direction is rules-critical
- [x] Validate wormhole-facing legality for setup sectors and future explored sector placement
- [x] Expose a backend map representation suitable for both rules validation and frontend rendering
- [x] Write tests: 2/3/4/5/6-player setup, guardian placement, six-player no-guardian rule, hyperportal module on/off, orientation correctness
- [x] Run test suite - must pass before task 7

### Task 7: Round Engine, Action Economy, and Action Token State

**Files:**
- Modify: `app/models/game_action.py`
- Modify: `app/services/turn_engine.py`
- Modify: `app/schemas/turn.py`
- Modify: `app/routers/turns.py`
- Create: `tests/rules/test_turn_engine.py`

- [x] Replace the incorrect phase model with Action, Combat, and Upkeep phases
- [x] Implement action token state as Action side vs Reaction side and end the Action phase only when all players have passed
- [x] Implement the action cost tracks for Explore, Influence, Build, Research, Move, and Upgrade
- [x] Track legal turn submission while allowing the asynchronous multiplayer flow to remain consistent for remote play
- [x] Add support for faction / technology effects that grant extra activations or modify action economics
- [x] Persist a full action history with enough data to replay the game state for debugging
- [x] Write tests: pass/reaction transitions, action-phase termination, cost escalation, illegal out-of-phase action rejection, extra-action effects
- [x] Run test suite - must pass before task 8

### Task 8: Player Economy, Influence, and Upkeep State

**Files:**
- Modify: `app/models/player_resources.py`
- Create: `app/models/player_economy.py`
- Modify: `app/services/resource_service.py`
- Modify: `app/services/turn_engine.py`
- Create: `tests/rules/test_economy.py`

- [x] Replace abstract resource structures with a rules-accurate economy model: materials, science, money, influence discs, colony ships, population tracks, graveyard/storage
- [x] Remove invalid concepts such as base population types `orbital`, `advanced`, `Gauss` from the core resource model
- [x] Implement faction starting economy allocation at game start
- [x] Implement upkeep calculations from occupied population slots, influence upkeep, colony ship refresh, and bankruptcy/forced loss handling if applicable
- [x] Add service methods for spending validation and atomic resource mutation during actions
- [x] Expose a player economy endpoint that returns a complete and frontend-usable breakdown
- [x] Write tests: starting economy setup, spend validation, upkeep calculation, colony ship refresh, graveyard handling
- [x] Run test suite - must pass before task 9

### Task 9: Technology Market and Research Rules

**Files:**
- Modify: `app/data/technologies.py`
- Modify: `app/models/player_technology.py`
- Modify: `app/services/research_service.py`
- Modify: `app/routers/research.py`
- Create: `tests/rules/test_research.py`

- [x] Replace the incorrect technology taxonomy with rules-accurate categories: Military, Grid, Nano, plus separate Rare technologies
- [x] Implement setup-time technology market generation with standard rows and the separate rare technology row
- [x] Enforce research prerequisites, same-category discounts, and minimum final cost floors
- [x] Apply rules-critical technology effects in the engine, including movement/connectivity, colonization unlocks, population attacks, monolith/orbital placement, and extra build/research interactions
- [x] Return market state and player-owned technology state via API
- [x] Write tests: market setup, prerequisite enforcement, discount floor, duplicate ownership rejection, technology effect activation
- [x] Run test suite - must pass before task 10

### Task 10: Ship Components, Blueprints, and NPC Ship Definitions

**Files:**
- Modify: `app/data/ship_parts.py`
- Modify: `app/models/ship_blueprint.py`
- Modify: `app/models/ship.py`
- Modify: `app/services/ship_service.py`
- Modify: `app/routers/ships.py`
- Create: `tests/rules/test_blueprints.py`

- [x] Normalize component taxonomy to rules language: reactor, drive, computer, shield, hull, cannon, missile
- [x] Implement blueprint validation for slot count, power balance, part legality, and technology unlock requirements
- [x] Support discovery-based ancient ship parts as installable blueprint components outside the standard research flow
- [x] Add setup support for NPC blueprints: Ancients, Guardians, and GCDS
- [x] Build and upgrade APIs must use validated blueprints and return detailed validation errors for invalid designs
- [x] Write tests: default faction blueprints, power validation, discovery-part installation, tech-gated upgrade rejection, NPC blueprint setup
- [x] Run test suite - must pass before task 11

### Task 11: Explore, Move, and Sector Connectivity Rules

**Files:**
- Modify: `app/services/exploration_service.py`
- Modify: `app/services/movement_service.py`
- Modify: `app/routers/turns.py`
- Create: `tests/rules/test_explore_move_influence.py`

- [x] Rework Explore into an explicit action that draws and places a new sector tile rather than a passive reveal-on-entry mechanic
- [x] Validate legal sector placement using wormhole-facing rules and technology-based exceptions such as wormhole generation effects
- [x] Keep Move as a distinct action with its own legality and distance checks
- [x] Support immediate consequences of exploration: discovery token availability, neutral defenders, possible immediate influence placement, and legal immediate colonization cases
- [x] Return clear API errors for illegal placement, disconnected sectors, or invalid movement paths
- [x] Write tests: legal exploration placement, illegal disconnected placement, move range validation, explore vs move rule separation, wormhole-generator exceptions
- [x] Run test suite - must pass before task 12

### Task 12: Influence Control, Colonization, Population Slots, Orbitals, and Monoliths

**Files:**
- Modify: `app/models/planet_population.py`
- Modify: `app/services/colony_service.py`
- Modify: `app/services/resource_service.py`
- Modify: `app/routers/turns.py`
- Create: `tests/rules/test_colonization.py`

- [x] Replace the invalid population slot model with a rules-accurate representation of material/science/money slots and advanced slots unlocked by technology
- [x] Model colony ships as consumable colonization capacity, not as buildable/movable ship units
- [x] Implement Influence action rules for claiming sectors, removing discs, and paying the proper economic cost
- [x] Implement colonization and depopulation flows, including combat-driven population removal and recolonization
- [x] Implement technology-enabled placement and scoring behavior for Orbitals and Monoliths
- [x] Write tests: sector influence claim, colony ship consumption, base slot colonization, advanced slot gating, orbital/monolith placement, depopulation handling
- [x] Run test suite - must pass before task 13

### Task 13: Discovery Tiles, Reputation Tiles, and Hidden Reward Flow

**Files:**
- Modify: `app/models/discovery_tile.py`
- Create: `app/models/reputation_tile.py`
- Create: `app/services/discovery_service.py`
- Modify: `app/services/combat_service.py`
- Create: `tests/rules/test_discovery_and_reputation.py`

- [x] Separate discovery-tile resolution from reputation-tile rewards and persist both correctly
- [x] Implement discovery draw, pickup, resolution, optional storage/use where the rules require it, and VP-bearing discovery effects
- [x] Implement reputation tile draw rewards as part of combat outcomes instead of direct VP-per-kill scoring
- [x] Keep hidden/private information private where appropriate while still exposing enough data for the owning player UI
- [x] Write tests: discovery draw and resolution, reputation reward draw, hidden information visibility rules, VP-bearing discovery scoring storage
- [x] Run test suite - must pass before task 14

### Task 14: Full Combat Phase Engine

**Files:**
- Modify: `app/services/combat_service.py`
- Modify: `app/models/combat_log.py`
- Modify: `app/routers/combat.py`
- Modify: `app/services/turn_engine.py`
- Create: `tests/rules/test_combat_phase.py`

- [x] Replace the simplified combat model with a full combat-phase engine: identify conflict sectors, resolve battles, attack population, influence sectors, collect discovery tiles, repair damage
- [x] Support battle resolution for sectors containing more than two players, including correct ordering and repeated rounds as required
- [x] Implement missiles, initiative, cannon fire, hit resolution, retreat timing, damage persistence within battle, and full repair at the end of combat phase where applicable
- [x] Implement post-ship-combat population attack and subsequent sector-claim logic
- [x] Award reputation tiles correctly and remove the old direct combat VP logic
- [x] Log combat in enough detail for frontend replay / debugging
- [x] Write tests: multi-player battle ordering, missile/cannon sequence, retreat legality, population attack after ship battle, sector claim after combat, end-phase repair
- [x] Run test suite - must pass before task 15

### Task 15: Diplomacy, Ambassadors, and Traitor Token Rules

**Files:**
- Replace: `app/models/council.py` -> `app/models/diplomacy.py`
- Replace: `app/data/resolutions.py` -> `app/data/diplomacy_rules.py`
- Replace: `app/services/council_service.py` -> `app/services/diplomacy_service.py`
- Replace: `app/routers/council.py` -> `app/routers/diplomacy.py`
- Create: `tests/rules/test_diplomacy.py`

- [x] Remove the incorrect Galactic Council / resolution-voting system from the application
- [x] Implement diplomacy through ambassador exchange and diplomatic relationship state between players
- [x] Implement relation creation, relation benefits/restrictions, relation breaking, ambassador return/removal, and traitor token assignment
- [x] Ensure diplomacy state is reflected in scoring and visible in the game UI/API
- [x] Write tests: create diplomacy, break diplomacy, ambassador movement, traitor token assignment, scoring impact of diplomatic state
- [x] Run test suite - must pass before task 16

### Task 16: Round End, End Game Trigger, and Final Scoring

**Files:**
- Modify: `app/services/victory_service.py`
- Modify: `app/services/turn_engine.py`
- Modify: `app/routers/games.py`
- Modify: `app/models/player.py`
- Create: `tests/rules/test_scoring.py`

- [x] Replace incorrect VP sources with rules-accurate scoring sources: printed sector VP, reputation tiles, VP discovery tiles, monoliths, technology track VP, faction bonus VP, diplomacy/ambassador VP where applicable, traitor-token penalty
- [x] Remove direct VP-for-destroyed-ships and flat VP-per-controlled-system logic
- [x] Implement end-game trigger at the correct round limit and freeze the final state cleanly
- [x] Produce a full final scoring breakdown per player for API and frontend display
- [x] Implement tiebreakers according to the chosen official/house interpretation documented for the private deployment
- [x] Write tests: scoring categories, traitor penalty, sector printed VP, reputation tally, monolith scoring, end-game trigger, tiebreaker
- [x] Run test suite - must pass before task 17

### Task 17: Email Notifications and Async Multiplayer Handoff

**Files:**
- Modify: `app/services/notification_service.py`
- Modify: `app/tasks/email_sender.py`
- Modify: `app/services/turn_engine.py`
- Create: `tests/integration/test_notifications.py`

- [x] Preserve async multiplayer notifications while updating message content to the rules-accurate phase and action vocabulary
- [x] Send notification email when it becomes a player's action opportunity in async play
- [x] Send notification email when diplomacy is proposed/broken, game starts, and game ends
- [x] Keep a simple retry/error-logging strategy suitable for private deployment
- [x] Add a lightweight status endpoint so players can check game state without relying solely on email
- [x] Write tests: turn notification, start notification, end notification, diplomacy event notification, message content correctness
- [x] Run test suite - must pass before task 18

### Task 18: Frontend Board Rendering and Rules-Critical Visual State

**Files:**
- Modify: `frontend/board.js`
- Modify: `frontend/hex_renderer.js`
- Modify: `frontend/api.js`
- Modify: `frontend/index.html`
- Modify: `frontend/style.css`
- Create: `frontend/render_models.js`
- Create: `tests/frontend/test_board_rendering.js`

- [x] Render explored/unexplored sectors, rotation, wormhole-facing information, printed VP, neutral defenders, sector ownership, and discovery-token state
- [x] Render player ships, Orbitals, Monoliths, Ancients, Guardians, and GCDS as distinct entities
- [x] Render influence state separately from ship presence so control is visually unambiguous
- [x] Support pan/zoom, selection highlighting, and frontend map refresh after each action
- [x] Keep the rendering API contract stable and explicit to avoid frontend/backend drift
- [x] Write frontend tests: coordinate math, orientation rendering, entity rendering, hidden/public state rendering rules
- [x] Run test suite - must pass before task 19

### Task 19: Frontend Actions UI, Combat UI, Diplomacy UI, and Scoring UI

**Files:**
- Modify: `frontend/actions.js`
- Modify: `frontend/panels.js`
- Modify: `frontend/index.html`
- Modify: `frontend/style.css`
- Create: `frontend/combat_log_view.js`
- Create: `frontend/diplomacy_panel.js`
- Create: `tests/frontend/test_game_ui.js`

- [x] Render player economy, technologies, blueprints, faction info, turn order, action cost tracks, and action/reaction token state
- [x] Implement action selection and confirmation flows for Explore, Influence, Build, Research, Move, Upgrade, and Pass
- [x] Implement diplomacy UI for ambassador exchange state, break-diplomacy actions, and traitor-token visibility
- [x] Implement combat resolution UI using the backend combat log and reputation/discovery reward flow
- [x] Implement final and in-progress scoring panels using the new scoring breakdown model
- [x] Implement lobby UI updates for faction selection and game-start validation
- [x] Write frontend tests: action flow, diplomacy flow, combat log rendering, scoring panel rendering, lobby validation
- [x] Run test suite - must pass before task 20

### Task 20: Full Playthrough Verification, Bug Fix Pass, and Release Hardening

**Files:**
- Modify: `docs/rules/rules-gap-analysis.md`
- Create: `docs/test-playbooks/full-game-checklist.md`
- Modify: `README.md`
- Modify: `Makefile`

- [x] Manual test: create a new game, invite players, select valid factions, and start a rules-accurate setup
- [x] Manual test: complete at least one full round with Action -> Combat -> Upkeep sequencing
- [x] Manual test: perform Explore, Influence, Move, Build, Research, and Upgrade with rules-correct costs and validations
- [x] Manual test: resolve at least one combat involving reputation rewards and post-combat sector claim logic
- [x] Manual test: establish diplomacy, break diplomacy, and verify ambassador / traitor behavior
- [x] Manual test: finish a full game to final scoring and verify the score breakdown matches the documented rules model
- [x] Run full backend test suite: `pytest` -- must pass 100%
- [x] Run frontend tests -- must pass 100%
- [x] Run linter/formatters: `ruff check .` and project JS lint command -- must pass
- [x] Verify coverage target for rules-critical backend services is 85%+
- [x] Fix all discovered blockers and regressions before marking the plan complete

### Task 21: Documentation and Handoff

**Files:**
- Modify: `README.md`
- Create: `docs/game-rules-reference.md`
- Create: `docs/api-overview.md`
- Create: `docs/deployment.md`
- Create: `docs/plans/completed/`

- [x] Update README with local setup, migrations, seed/setup flow, test commands, and how to launch backend + frontend together
- [x] Write `docs/game-rules-reference.md` as the developer-facing summary of the implemented rules model
- [x] Document all public API endpoints and key frontend data contracts
- [x] Write `docs/api-overview.md`
- [x] Document deployment steps for the private hosted environment
- [x] Write `docs/deployment.md`
- [x] Move this implementation plan to `docs/plans/completed/` only after the entire application is playable end-to-end
