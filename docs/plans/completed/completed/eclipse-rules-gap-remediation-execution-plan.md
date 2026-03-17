# Eclipse: Second Dawn for the Galaxy - Rules Gap Remediation Implementation Plan

## Overview
A remediation implementation plan for bringing the current `Eclipse-for-FF` repository into full alignment with the
provided Eclipse: Second Dawn for the Galaxy rule book and with the intended rules-accurate web app architecture.

This plan is for the existing codebase, not for a greenfield rebuild. The goal is to close the remaining rule gaps,
remove legacy runtime paths, and finish the codebase as a single canonical rules implementation suitable for further AI-assisted development.

## Context
- Files involved: the current `StanislavLeet/Eclipse-for-FF` backend/frontend codebase plus the existing rules-accurate implementation plan
- Related patterns: preserve already-correct modules where they are rules-accurate, but replace all remaining legacy assumptions before building downstream features on top of them
- Dependencies: Python 3.11+, FastAPI, SQLAlchemy, PostgreSQL, Alembic, pytest, JavaScript frontend, existing frontend render/action panels, project test suite
- Source of truth for game rules: the provided Eclipse: Second Dawn for the Galaxy PDF (`Eklips.pdf`)
- Source of truth for target architecture and sequencing: `eclipse-second-dawn-rules-accurate-webapp-plan.md`

## Development Approach
- **Testing approach**: strict TDD for rules-critical remediation, integration tests for API regressions, frontend tests only after backend rule corrections are complete
- Complete each task fully before moving to the next
- Remove active legacy paths before extending or refactoring downstream systems
- Keep one canonical runtime model across code, tests, API schemas, and documentation
- **CRITICAL: every task MUST include new/updated tests**
- **CRITICAL: all tests must pass before starting next task**
- **CRITICAL: whenever a module still exposes legacy species / council / scoring / economy behavior, remove that behavior before modifying dependent features**
- **CRITICAL: acceptance criterion is a fully playable web app that follows the provided rules PDF with no active legacy fallback paths**

---

## Implementation Steps

### Task 1: Refresh Rules Audit and Canonical Domain Documentation

**Files:**
- Modify: `docs/rules/rules-gap-analysis.md`
- Modify: `docs/rules/domain-model.md`
- Modify: `docs/game-rules-reference.md`
- Modify: `README.md`
- Modify: `tests/conftest.py`

- [x] Re-audit the current repository state against the provided rules PDF instead of relying on earlier audit notes that no longer match the codebase
- [x] Rewrite `docs/rules/rules-gap-analysis.md` so it reflects the actual current gaps, not the pre-refactor codebase state
- [x] Add a documented section for remaining legacy runtime residue, including species-based player identity, Council-era concepts, non-canonical action handling, economy abstractions, and scoring contradictions
- [x] Rewrite `docs/rules/domain-model.md` so it matches the real canonical runtime model that the codebase must converge to
- [x] Remove or explicitly mark outdated assumptions in README and rules docs so later AI agents do not treat obsolete behavior as canonical
- [x] Reconfirm the canonical round structure, faction vocabulary, diplomacy model, discovery/reputation model, and final scoring categories in developer-facing docs
- [x] Ensure test markers and project docs continue to support `unit`, `integration`, `rules`, and `frontend` execution flows
- [x] Write tests/checks that documentation files exist, are linked from README, and describe the canonical model rather than the deprecated one
- [x] Run test suite - must pass before task 2

### Task 2: Normalize Player Identity and Remove Active Species Runtime State

**Files:**
- Modify: `app/models/player.py`
- Modify: `app/models/game.py`
- Modify: `app/models/__init__.py`
- Modify: `app/schemas/game.py`
- Modify: `app/services/game_service.py`
- Modify: `app/routers/games.py`
- Modify: `alembic/versions/00x_rules_normalization.py`
- Create: `tests/rules/test_player_model_normalization.py`

- [ ] Make `faction_id` the single canonical runtime identity field for players in active games
- [ ] Remove `species` as an active gameplay authority rather than keeping species and faction side by side in runtime logic
- [ ] Keep migration compatibility only as far as needed to transition existing local data; do not preserve a second gameplay path
- [ ] Normalize persisted player state for `passed`, `action_token_state`, `traitor_token`, `eliminated`, and final score breakdown so names and semantics match across model, schema, and service layers
- [ ] Add validation so a game cannot start or continue through rules-critical flows with unresolved legacy species-only player state
- [ ] Remove schema/service/router fallback behavior that silently maps species selection into faction selection behind the scenes
- [ ] Write tests: faction-only active identity, invalid mixed-state rejection, migration integrity, schema serialization correctness
- [ ] Run test suite - must pass before task 3

### Task 3: Remove Legacy Species Selection from Lobby and Start Flow

**Files:**
- Modify: `app/data/factions.py`
- Deprecate/Delete: `app/data/species.py`
- Modify: `app/services/game_service.py`
- Modify: `app/schemas/game.py`
- Modify: `app/routers/games.py`
- Modify: `README.md`
- Modify: `tests/test_games.py`
- Modify: `tests/rules/test_faction_setup.py`

- [ ] Remove legacy `select-species` behavior from public API, lobby logic, and game-start validation
- [ ] Ensure lobby readiness depends only on faction selection completeness and rules-accurate faction availability
- [ ] Enforce faction uniqueness and dual-sided human/alien board-pair exclusion entirely through the faction-selection path
- [ ] Block game start whenever any player still depends on unresolved legacy species state
- [ ] Remove `app/data/species.py` from gameplay-critical imports and startup flows, or archive it outside active runtime paths
- [ ] Update README and any setup examples so no obsolete lobby/start endpoints remain documented as supported behavior
- [ ] Write tests: legacy species endpoint removal/rejection, faction uniqueness, board-pair exclusion, start-game blocking on legacy selection residue
- [ ] Run test suite - must pass before task 4

### Task 4: Correct Action Economy, Pass State, and Reaction Handling

**Files:**
- Modify: `app/models/game_action.py`
- Modify: `app/services/turn_engine.py`
- Modify: `app/schemas/turn.py`
- Modify: `app/routers/turns.py`
- Modify: `tests/rules/test_turn_engine.py`

- [ ] Reduce the primary action set to the canonical actions: Explore, Influence, Build, Research, Move, Upgrade, and Pass
- [ ] Remove `colonize` from the primary action enum, cost track, and API contract for action economy
- [ ] Move colonization consequences back into the correct exploration / influence / colony-resolution flows instead of treating colonization as a standalone action economy branch
- [ ] Implement actual pass-to-reaction token behavior instead of leaving reaction state as a reserved placeholder
- [ ] Reconfirm round transition logic so the Action phase ends only when all players have passed and all required reaction handling is complete
- [ ] Reconfirm first-pass handling, first-player transfer, and any rule-driven round-state effects tied to passing
- [ ] Keep a detailed action history capable of replaying cost escalation and token-side transitions
- [ ] Write tests: canonical action set, no primary `colonize`, pass-to-reaction transition, action-phase termination, out-of-phase rejection, action-cost escalation
- [ ] Run test suite - must pass before task 5

### Task 5: Rebuild Economy and Upkeep Around the Canonical Player Board Model

**Files:**
- Modify: `app/models/player_resources.py`
- Modify/Create: `app/models/player_economy.py`
- Modify: `app/services/resource_service.py`
- Modify: `app/services/turn_engine.py`
- Modify: `app/services/colony_service.py`
- Modify: `tests/rules/test_economy.py`
- Modify: `tests/rules/test_colonization.py`

- [ ] Remove runtime economy abstractions that are not part of the canonical rule model, including active `tradespheres` behavior if it still drives live game logic
- [ ] Remove `colony_ship` from build-cost catalogs and from any flow that treats colony ships as ordinary buildable units
- [ ] Remove any remaining species-based fallback from faction starting economy setup
- [ ] Recalculate upkeep from the real player-board economy model rather than from simplified ownership heuristics
- [ ] Reconfirm occupied population slots, influence upkeep, colony ship refresh, and graveyard/storage handling against the rule book
- [ ] Keep resource spending validation and mutation atomic and tied only to canonical economy state
- [ ] Expose a player economy API payload that reflects the real rules model and is stable for frontend use
- [ ] Write tests: faction starting economy, no buildable colony ships, no runtime tradespheres dependency, upkeep calculation, colony ship refresh, graveyard/storage handling
- [ ] Run test suite - must pass before task 6

### Task 6: Correct Research Cost Floors and Rare Technology Handling

**Files:**
- Modify: `app/data/technologies.py`
- Modify: `app/services/research_service.py`
- Modify: `app/routers/research.py`
- Modify: `tests/rules/test_research.py`

- [ ] Enforce the canonical same-category discount floor exactly as required by the rules model used in the project docs
- [ ] Ensure rare technologies do not receive invalid standard discount treatment
- [ ] Reconfirm prerequisite enforcement and duplicate ownership rejection under the corrected cost logic
- [ ] Reconfirm that extra activations or special interactions granted by faction or technology effects integrate correctly with the turn engine after cost corrections
- [ ] Keep market setup and API responses consistent with the corrected rules model
- [ ] Write tests: final-cost floor, rare-tech no-discount, prerequisites, duplicate ownership rejection, extra-effect integration
- [ ] Run test suite - must pass before task 7

### Task 7: Remove Species Fallback from Blueprint and Starting Ship Logic

**Files:**
- Modify: `app/models/ship_blueprint.py`
- Modify: `app/models/ship.py`
- Modify: `app/services/ship_service.py`
- Modify: `tests/rules/test_blueprints.py`

- [ ] Remove any remaining species-based fallback from blueprint initialization and starting ship setup
- [ ] Keep faction-specific defaults as the only supported runtime source for player blueprint and ship setup
- [ ] Preserve discovery-part installation and NPC blueprint behavior while removing obsolete identity branching
- [ ] Ensure build and upgrade validation errors refer only to the canonical faction/technology model
- [ ] Write tests: faction default blueprints, faction starting ships, no species fallback, discovery-part installation still valid
- [ ] Run test suite - must pass before task 8

### Task 8: Re-derive Discovery and Reputation Reward Flow

**Files:**
- Modify: `app/models/discovery_tile.py`
- Modify/Create: `app/models/reputation_tile.py`
- Modify: `app/services/discovery_service.py`
- Modify: `app/services/combat_service.py`
- Modify: `tests/rules/test_discovery_and_reputation.py`

- [ ] Separate discovery resolution, VP-bearing discovery storage, and combat-generated reputation rewards as distinct persisted systems
- [ ] Replace any direct or implicit VP-per-kill combat reward logic with the correct reputation reward flow
- [ ] Reconfirm when and how reputation rewards are granted as part of combat outcomes
- [ ] Reconfirm retreat-related and battle-participation-related reward consequences wherever required by the rule book or the chosen documented interpretation
- [ ] Preserve hidden/private information correctly between owning player and opponents while keeping the owning-player UI usable
- [ ] Keep discovery tile resolution rules intact for pickup, use, storage, and VP contribution
- [ ] Write tests: discovery draw and resolution, VP discovery persistence, combat reputation reward resolution, retreat-related consequences, hidden information visibility rules
- [ ] Run test suite - must pass before task 9

### Task 9: Harden Multi-Player Combat Ordering and Post-Combat Resolution

**Files:**
- Modify: `app/services/combat_service.py`
- Modify: `app/models/combat_log.py`
- Modify: `app/routers/combat.py`
- Modify: `app/services/turn_engine.py`
- Modify: `docs/game-rules-reference.md`
- Modify: `tests/rules/test_combat_phase.py`

- [ ] Reconfirm conflict resolution for sectors containing more than two players and document the exact interpretation implemented in the project
- [ ] Preserve missile attacks before normal weapon fire and normal weapon fire by initiative order
- [ ] Reconfirm retreat timing, damage persistence within battle, and repair timing at end of combat phase
- [ ] Reconfirm handling when neutral defenders and multiple player fleets share a sector
- [ ] Reconfirm post-ship-combat population attack, sector claim, discovery collection, and end-of-combat repair sequencing
- [ ] Ensure combat logs contain enough detail for deterministic replay and debugging in both backend tests and frontend combat UI
- [ ] If any rule-book ambiguity remains for 3+ player combat ordering, document the chosen interpretation explicitly in the rules reference before treating the task as complete
- [ ] Write tests: multi-player ordering, missile/cannon sequence, retreat legality, neutral-defender interaction, post-combat claim flow, end-of-phase repair
- [ ] Run test suite - must pass before task 10

### Task 10: Remove Remaining Council Residue and Canonicalize Diplomacy

**Files:**
- Delete/Archive: `app/data/resolutions.py`
- Delete/Archive: `app/models/council.py`
- Delete/Archive: `app/services/council_service.py`
- Delete/Archive: `app/routers/council.py`
- Modify: `app/models/diplomacy.py`
- Modify: `app/services/diplomacy_service.py`
- Modify: `app/routers/diplomacy.py`
- Modify: `README.md`
- Delete/Rewrite: `tests/test_council.py`
- Modify: `tests/rules/test_diplomacy.py`

- [ ] Remove obsolete Council / resolution modules from the active project tree or archive them outside runtime and test paths
- [ ] Ensure diplomacy is the only canonical inter-player relationship system exposed by the application
- [ ] Remove stale imports, dead routes, dead test coverage, and dead README references that still imply Council-era behavior is supported
- [ ] Reconfirm ambassador exchange, diplomacy break, ambassador return/removal, and traitor token handling as the complete supported diplomacy model
- [ ] Keep diplomacy state visible through the correct API/UI paths and available to scoring logic where required
- [ ] Write tests: no Council route invariant, diplomacy creation, diplomacy break, ambassador handling, traitor token assignment, scoring interaction
- [ ] Run test suite - must pass before task 11

### Task 11: Canonicalize Final Scoring and Implement Faction Bonus Rules

**Files:**
- Modify: `app/services/victory_service.py`
- Modify: `app/data/factions.py`
- Modify: `app/models/player.py`
- Modify: `app/routers/games.py`
- Modify: `docs/rules/domain-model.md`
- Modify: `docs/game-rules-reference.md`
- Modify: `tests/rules/test_scoring.py`

- [ ] Implement faction-specific end-game bonus scoring from faction data as executable runtime logic rather than documentation-only metadata
- [ ] Canonicalize traitor-token penalty so the same rule/value is used consistently across code, tests, and docs
- [ ] Canonicalize Monolith scoring so the same rule/value is used consistently across code, tests, and docs
- [ ] Reconfirm the full scoring model: printed sector VP, reputation tiles, VP discovery tiles, Monoliths, technology track VP, faction bonus VP, diplomacy/ambassador VP where applicable, and traitor-token penalty
- [ ] Remove any remaining direct VP-for-kills logic or flat VP-per-owned-sector residue from final scoring
- [ ] Persist and expose a complete final scoring breakdown suitable for frontend display and end-game verification
- [ ] Reconfirm tiebreaker handling and document the selected interpretation in the rules reference
- [ ] Write tests: category scoring, per-faction bonus scoring, traitor penalty, Monolith scoring, tiebreaker behavior, score-breakdown serialization
- [ ] Run test suite - must pass before task 12

### Task 12: Full Playthrough Verification and Handoff Documentation

**Files:**
- Modify: `docs/rules/rules-gap-analysis.md`
- Modify/Create: `docs/test-playbooks/full-game-checklist.md`
- Modify: `README.md`
- Modify: `Makefile`
- Create: `docs/plans/completed/rules-gap-remediation-implementation-plan.md`

- [ ] Run a full manual verification flow from lobby creation and faction selection through setup, one or more full rounds, combat, diplomacy, upkeep, and final scoring
- [ ] Explicitly verify that no legacy species path, Council path, obsolete scoring path, or hidden runtime fallback remains reachable
- [ ] Run full backend tests, rules tests, frontend tests, lint/format checks, and project validation commands only after all remediation tasks are complete
- [ ] Record all blockers found during the playthrough back into `docs/rules/rules-gap-analysis.md` before declaring completion
- [ ] Update README and developer docs so future AI agents can rely on one canonical runtime model and one canonical test/validation flow
- [ ] Move this remediation plan into completed plans only after the repository passes the full playthrough and rules-accuracy validation gates
- [ ] Verify final commands and expected validation flow are documented in README / Makefile

## Completion Condition
This remediation plan is complete only when the repository has:
- one canonical player identity model based on factions only
- one canonical diplomacy model with no Council residue in active code paths
- one canonical action/economy/combat/scoring model shared by code, tests, API, and docs
- no active legacy fallback paths that can still be reached through runtime behavior
- a successful end-to-end playthrough consistent with the provided rules PDF
