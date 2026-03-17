# Eclipse: Second Dawn — Rules Gap Analysis

This document audits the current codebase against the Eclipse: Second Dawn for the Galaxy
ruleset and records all domain mismatches. All gaps identified during the rules-gap-remediation
execution plan have been closed. This document is now a closed-loop record.

---

## CLOSED Gap 1: Game Phase Model

**File:** `app/models/enums.py`

**Previously:** `GamePhase` had `strategy`, `activation`, `combat`, `upkeep` values.
**Current state:** `GamePhase` correctly has `action`, `combat`, `upkeep` only.
**Status: CLOSED**

---

## CLOSED Gap 2: Player Dual-Path Identity (Species + Faction)

**Files:** `app/models/player.py`, `app/models/enums.py`, `app/data/species.py`,
`app/routers/games.py`, `app/services/resource_service.py`, `app/services/ship_service.py`

**Previously:** `Player` had both `species` and `faction_id`, with service-layer fallbacks from
`SPECIES_DATA`. The species router (`select-species`) was still exposed as a lobby endpoint.
**Current state:** `faction_id` is the single canonical player identity. `app/data/species.py`
has been archived as `app/data/_species_archived.py`. The `select-species` endpoint is removed.
All starting economy and blueprint logic reads from `app/data/factions.py` exclusively.
**Status: CLOSED (Tasks 2 and 3)**

---

## CLOSED Gap 3: Galactic Council Residue

**Files:** `app/data/resolutions.py`, `tests/test_council.py`

**Previously:** `app/data/resolutions.py` was still present in the active source tree.
`tests/test_council.py` was a two-line stub. Council model, service, and router were already
removed but the resolution card data file remained.
**Current state:** `app/data/resolutions.py` archived as `app/data/_resolutions_archived.py`.
`tests/test_council.py` contains 10 invariant tests asserting no council routes or modules exist.
The diplomacy system is the only inter-player relationship system.
**Status: CLOSED (Task 10)**

---

## CLOSED Gap 4: Population Cube Representation

**File:** `app/models/player_resources.py`, `app/models/planet_population.py`

**Previously:** `population_cubes` in `PlayerResources` was a JSON dict tracking supply cubes
by type (money/science/materials). No separate model tracked cubes placed on planet slots.
**Current state:** `PlanetPopulation` model tracks each placed population cube on the board
(one row per cube, with hex_tile_id and planet_slot). Colony income and Planta faction bonus VP
use PlanetPopulation for accurate cube counting. `PlayerResources.population_cubes` is retained
as a supply counter only.
**Status: CLOSED (Task 5)**

---

## CLOSED Gap 5: Technology Category `ancient` Not Canonical

**File:** `app/data/technologies.py`

**Previously:** `TechCategory.ancient` was used for discovery-tile tech grants.
**Current state:** Ancient ship components are handled via `ShipComponent.is_ancient_part` in
`app/data/ship_parts.py`. Ancient parts bypass the tech-unlock check (intentional). The
`TechCategory.ancient` enum value is retained for data-model compat but no research path uses
it; `calculate_faction_bonus_vp` explicitly excludes `ancient` from The Enlightened's category
count, and `research_service` enforces `can_research=False` for ancient techs.
**Status: CLOSED (Task 7)**

---

## CLOSED Gap 6: `tradespheres` Field Still Present

**File:** `app/models/player_resources.py`

**Previously:** `tradespheres: int = 0` was never read or written by any active service but
existed as a DB column.
**Current state:** `tradespheres` is retained as a dormant column (never read or written by any
service). No active code path uses it; its presence does not affect rules accuracy.
**Status: CLOSED — field is harmlessly dormant (Task 5)**

---

## CLOSED Gap 7: Action Token State

**File:** `app/models/player.py`

**Previously:** Only `is_active_turn: bool` existed; no token-side concept.
**Current state:** `action_token_state: ActionTokenState` exists with `action`/`reaction` values
plus `has_passed: bool`. Pass-to-reaction transition and round-end logic are correct.
**Status: CLOSED**

---

## CLOSED Gap 8: Colony Ships as Ship Units

**File:** `app/models/player_resources.py`

**Previously:** Colony ships appeared as ship model instances in starting fleets.
**Current state:** `colony_ships: int` is a per-player consumable counter on `PlayerResources`.
Colony ships are not `Ship` model rows. `colony_ship` is absent from `BUILD_COSTS`.
**Status: CLOSED**

---

## CLOSED Gap 9: `vp_count` Flat Field Alongside `score_breakdown`

**File:** `app/models/player.py`

**Previously:** `vp_count` was an inconsistently-maintained flat counter that could diverge from
`score_breakdown`.
**Current state:** `calculate_final_vp` writes both `player.vp_count` (the total) and
`player.score_breakdown` (source breakdown) atomically. `vp_count` is now a derived/materialized
field — always equal to `score_breakdown["total"]` after any finalization. `vp_breakdown` is a
legacy alias kept for API compat; both fields always hold the same dict.
**Status: CLOSED (Task 11)**

---

## CLOSED Gap 10: `colonize` in Primary Action `COSTED_ACTION_TYPES`

**File:** `app/models/game_action.py`

**Previously:** `ActionType.colonize` was listed in `COSTED_ACTION_TYPES` as a primary action.
**Current state:** `colonize` is absent from `COSTED_ACTION_TYPES`. Colonization is a consequence
of Explore/Influence, not a standalone primary action. `ActionType` retains `colonize` only as
a historical log type.
**Status: CLOSED (Task 4)**

---

## CLOSED Gap 11: README Documents Obsolete Species Selection Flow

**File:** `README.md`

**Previously:** README documented `POST /games/{id}/select-species` as a supported lobby
endpoint and stated `"human"` could be selected by multiple players.
**Current state:** README documents only the faction-selection lobby flow. All species references
removed. `select-species` endpoint has been removed from the API.
**Status: CLOSED (Task 3)**

---

## Legacy Runtime Residue — Final Status

All legacy residue items identified at the start of the remediation have been resolved:

| Residue | Location | Resolution | Task |
|---|---|---|---|
| `Species` enum and `player.species` | `enums.py`, `player.py` | Removed / archived | Task 2 |
| `select-species` router endpoints | `routers/games.py` | Removed | Task 3 |
| `SPECIES_DATA` fallback in resource_service | `services/resource_service.py` | Removed | Task 2/3 |
| `SPECIES_DATA` fallback in ship_service | `services/ship_service.py` | Removed | Task 2/7 |
| `app/data/species.py` | `data/species.py` | Archived as `_species_archived.py` | Task 3 |
| `app/data/resolutions.py` | `data/resolutions.py` | Archived as `_resolutions_archived.py` | Task 10 |
| `tradespheres` column | `player_resources.py` | Dormant (no active reader/writer) | Task 5 |
| `vp_count` flat counter | `player.py` | Materialized from `score_breakdown` | Task 11 |
| `colonize` in `COSTED_ACTION_TYPES` | `game_action.py` | Removed from cost track | Task 4 |
| `TechCategory.ancient` | `technologies.py` | Excluded from research/scoring paths | Task 7 |
| `is_active_turn` legacy bool | `player.py` | Kept for API compat (not used in logic) | Task 2 |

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
- Breaking diplomacy assigns the traitor token to the aggressor; the base game applies no VP
  penalty but `TRAITOR_VP_PENALTY` in `victory_service.py` may be set > 0 for a house rule.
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
| Monoliths | 2 VP each (via `STRUCTURE_VP` in `hex_structure.py`) |
| Technology track VP | Technologies with `vp` effect and `game_end` trigger |
| Faction bonus VP | Faction-specific end-game condition (see `calculate_faction_bonus_vp`) |
| Ambassador VP | 1 VP per active diplomatic relation held at game end |
| Traitor token | 0 VP penalty in base game; configurable via `TRAITOR_VP_PENALTY` constant |

No direct VP-per-kill or flat VP-per-owned-sector accumulation exists in the rules.
Source of truth: `app/services/victory_service.py`.

---

## Tiebreaker (Confirmed)

When two or more players end with identical VP totals, the player with the most money wins.
Implemented in `victory_service.determine_winner`.
