# Eclipse: Second Dawn — Rules Gap Analysis

This document audits the current codebase against the Eclipse: Second Dawn for the Galaxy
ruleset and records all domain mismatches. Items marked **CLOSED** have already been
corrected. Items marked **OPEN** still need remediation; the responsible task from the
remediation plan is noted for each.

---

## CLOSED Gap 1: Game Phase Model

**File:** `app/models/enums.py`

**Previously:** `GamePhase` had `strategy`, `activation`, `combat`, `upkeep` values.
**Current state:** `GamePhase` correctly has `action`, `combat`, `upkeep` only.
**Status: CLOSED**

---

## CLOSED Gap 7: Action Token State

**File:** `app/models/player.py`

**Previously:** Only `is_active_turn: bool` existed; no token-side concept.
**Current state:** `action_token_state: ActionTokenState` exists with `action`/`reaction` values
plus `has_passed: bool` and `is_active_turn` (legacy compat column still present but action logic
uses `action_token_state`).
**Status: CLOSED** (`is_active_turn` is kept for legacy queries but `action_token_state` is the
canonical runtime field; `is_active_turn` can be removed when the frontend no longer reads it).

---

## CLOSED Gap 8: Colony Ships as Ship Units

**File:** `app/models/player_resources.py`

**Previously:** Colony ships appeared as ship model instances in starting fleets.
**Current state:** `colony_ships: int` is a per-player consumable counter on `PlayerResources`.
Colony ships are not `Ship` model rows.
**Status: CLOSED**

---

## PARTIALLY CLOSED Gap 3: Galactic Council Residue

**Files:** `app/data/resolutions.py`, `tests/test_council.py`

The Council model, service, and router have been removed. `tests/test_council.py` is now a
two-line stub confirming removal. However:
- `app/data/resolutions.py` still exists in the active source tree (not archived, not deleted).
  It defines `ResolutionCard`, `ResolutionEffect`, and `ResolutionCategory` which have no
  active caller in the codebase.

**Remaining action (Task 10):** Delete or archive `app/data/resolutions.py`. Remove
`tests/test_council.py` stub (or replace with a test that confirms no council route is exposed).

---

## OPEN Gap 2: Player Dual-Path Identity (Species + Faction)

**Files:** `app/models/player.py`, `app/models/enums.py`, `app/data/species.py`,
`app/routers/games.py`, `app/services/resource_service.py`, `app/services/ship_service.py`

**Current state:** `Player` has both `species: Species | None` and `faction_id: str | None`.
- `Species` enum remains in `app/models/enums.py` with values like `human`, `eridani_empire`.
- `app/data/species.py` defines `SPECIES_DATA` with starting resources and `special_ability`
  strings that reference Galactic Council voting — a non-existent mechanic.
- `app/routers/games.py` still exposes `GET /games/species` (returns species list) and
  `POST /games/{game_id}/select-species` (still wires species into `player.species`).
- `app/services/resource_service.py` has an active fallback: if no faction data is found,
  the code falls back to `SPECIES_DATA` for starting economy.
- `app/services/ship_service.py` has a similar fallback to `SPECIES_DATA` for blueprints.
- Player `score_breakdown` payload includes a `species` key in some code paths.

**Problems:**
- Two competing player identity systems create branching logic in services.
- Species-only lobby selection can produce a player with `faction_id = None` who can still
  enter the Action phase because the legacy router does not block game start.
- `"human"` species is documented as non-exclusive (multiple players can pick it). This is
  wrong — every faction is exclusive.
- SPECIES_DATA `special_ability` strings reference "Galactic Council votes" — a removed mechanic.

**Action required (Tasks 2 and 3):** Make `faction_id` the single canonical runtime identity.
Remove `player.species`, the species router endpoints, and all species fallback code in services.

---

## OPEN Gap 4: Population Cube Representation

**File:** `app/models/player_resources.py`

**Current state:** `population_cubes` is a JSON dict with keys `"money"`, `"science"`,
`"materials"` representing cubes in supply by slot type.
**Rules-accurate model:** Population cubes are identical. Cubes are placed on planet **slots**
whose slot type determines the resource generated. Cubes-in-supply is a single integer
(the canonical "supply" concept); per-slot-type supply breakdown does not exist in the rules.
**Impact:** Economy calculations that read `population_cubes["money"]` etc. are reasonable
approximations but do not match the physical rules model. There is no penalty for mixing
cube types in supply in this edition.
**Status: OPEN (lower priority — correctable as part of Task 5 economy normalization)**

---

## OPEN Gap 5: Technology Category `ancient` Not Canonical

**File:** `app/data/technologies.py`

**Current state:** `TechCategory` has five values: `military`, `grid`, `nano`, `rare`, `ancient`.
**Rules-accurate model:** `ancient` is not a technology category. Parts obtained from discovery
tiles are **ship components** installed on blueprints, not technologies in a research track.
Ancient tech catalog entries have `can_research=False`, which prevents researching them —
but they still appear in the `TechCategory` enum, causing conceptual confusion.

**Action required (Task 7):** Remove `TechCategory.ancient` and move ancient component
definitions to the ship-component / blueprint model. The research service must not reference
`TechCategory.ancient` for any normal research or discount calculation.

---

## OPEN Gap 6: `tradespheres` Field Still Present

**File:** `app/models/player_resources.py`

**Current state:** `tradespheres: int = 0` is a column on `PlayerResources`.
**Rules-accurate model:** Tradespheres do not exist in Eclipse: Second Dawn (1st-edition mechanic).
The field is never incremented or decremented by any active service but it occupies a DB column
and could confuse future developers.

**Action required (Task 5):** Remove `tradespheres` from `PlayerResources` and generate
a migration to drop the column.

---

## OPEN Gap 9: `vp_count` Flat Field Alongside `score_breakdown`

**File:** `app/models/player.py`

**Current state:** `Player` has both `vp_count: int` (flat counter) and
`score_breakdown: dict | None` (source-breakdown). `vp_breakdown` is a legacy alias for
`score_breakdown`.
**Rules-accurate model:** There is no running VP tally during the game. All VP is computed at
game end from `score_breakdown` categories. `vp_count` is inconsistently maintained and
can diverge from `score_breakdown`.

**Action required (Task 11):** Remove `vp_count` (or make it a computed view only, never
a persisted mutable counter). Ensure `calculate_final_vp` only writes `score_breakdown`
and that the scoring API response derives its display total from `score_breakdown`.

---

## OPEN Gap 10: `colonize` in Primary Action COSTED_ACTION_TYPES

**File:** `app/models/game_action.py`

**Current state:** `ActionType` includes `colonize` and it is listed in `COSTED_ACTION_TYPES`
as a primary action with an escalating disc cost.
**Rules-accurate model:** Colonization is not a standalone primary action; it is a consequence
of placing a colony ship during an Explore or Influence action. There is no "colonize" entry
on the action cost track.

**Action required (Task 4):** Remove `colonize` from `COSTED_ACTION_TYPES`. If colonization
still needs to be logged for history purposes, record it as a sub-action or effect rather than
a primary costed action.

---

## OPEN Gap 11: README Documents Obsolete Species Selection Flow

**File:** `README.md`

**Current state:** The README documents `POST /games/{id}/select-species` as a supported
lobby endpoint and states that `"human"` can be selected by multiple players simultaneously.
Both claims are incorrect for the rules-accurate implementation.

**Action required (Task 3):** Update README to document only the faction-selection lobby flow.
Remove all references to `select-species`, species exclusivity exceptions, and species-based
random selection.

---

## Legacy Runtime Residue Summary

The following items represent legacy code that is dead or nearly-dead but still present
in active source paths and must be removed before later tasks build on top of them:

| Residue | Location | Status | Task |
|---|---|---|---|
| `Species` enum and `player.species` field | `enums.py`, `player.py` | OPEN | Task 2 |
| `select-species` router endpoints | `routers/games.py` | OPEN | Task 3 |
| `SPECIES_DATA` fallback in resource_service | `services/resource_service.py` | OPEN | Task 2/3 |
| `SPECIES_DATA` fallback in ship_service | `services/ship_service.py` | OPEN | Task 2/7 |
| `app/data/species.py` | `data/species.py` | OPEN | Task 3 |
| `app/data/resolutions.py` | `data/resolutions.py` | OPEN | Task 10 |
| `tradespheres` column | `player_resources.py` | OPEN | Task 5 |
| `vp_count` flat counter | `player.py` | OPEN | Task 11 |
| `colonize` in `COSTED_ACTION_TYPES` | `game_action.py` | OPEN | Task 4 |
| `TechCategory.ancient` | `technologies.py` | OPEN | Task 7 |
| `is_active_turn` legacy bool | `player.py` | Low priority | Task 2 |

---

## Canonical Round Structure (Confirmed)

Eclipse: Second Dawn uses exactly three sequential phases per round:

1. **Action phase** — players take turns performing one of six primary actions (Explore,
   Influence, Research, Upgrade, Build, Move) or passing. Passing flips the player's action
   token to the Reaction side. The phase ends when all tokens are on the Reaction side.
2. **Combat phase** — all sectors with ships from more than one player are resolved automatically
   (sequentially, host picks order). Missiles fire first, then cannon rounds until one side is
   destroyed or retreats. Winner claims sector and draws reputation tiles per ship type
   destroyed.
3. **Upkeep phase** — income collected, influence upkeep paid, colony ships refreshed, round
   counter incremented.

This is correctly implemented in `app/models/enums.py` (GamePhase) and `app/services/turn_engine.py`.

---

## Canonical Faction Vocabulary (Confirmed)

- Factions, not species. Players select a faction from the canonical nine-faction roster.
- Faction identity is the authority for starting resources, blueprints, and ability rules.
- No two players may select the same faction. Terran Directorate / Eridani Empire share a
  double-sided board and are mutually exclusive.
- Source of truth: `app/data/factions.py` (`FACTION_DATA`).

---

## Canonical Diplomacy Model (Confirmed, No Council)

- Bilateral ambassador exchange between two players who meet peacefully.
- Breaking diplomacy assigns the traitor token to the aggressor (−2 VP at game end).
- No Galactic Council, no resolution voting, no per-ambassador VP from council votes.
- Source of truth: `app/models/diplomacy.py`, `app/services/diplomacy_service.py`.

---

## Canonical Discovery and Reputation Model (Confirmed)

- Discovery tiles: drawn on first exploration of a sector with a discovery token. Effect applied
  immediately or item stored (VP tile, ancient part, monolith).
- Reputation tiles: drawn from a face-down pool during combat — one draw per enemy ship type
  destroyed. Tiles show 1–4 VP and are held face-down until scoring.
- These are two distinct persisted systems; reputation VP is not a direct kill bonus.
- Source of truth: `app/models/discovery_tile.py`, `app/models/reputation_tile.py`,
  `app/services/discovery_service.py`.

---

## Canonical Scoring Categories (Confirmed)

| Source | Notes |
|---|---|
| Sector VP | Printed VP on controlled tiles |
| Reputation tiles | 1–4 VP each; drawn through combat |
| VP discovery tiles | Specific discovery tile type |
| Monoliths | 3 VP each |
| Technology track VP | Per-category bonus based on tech count |
| Faction bonus VP | Faction-specific end-game condition |
| Ambassador VP | Holding another player's ambassador at game end |
| Traitor token | −2 VP penalty |

No direct VP-per-kill or flat VP-per-owned-sector accumulation exists in the rules.
Source of truth: `app/services/victory_service.py`.
