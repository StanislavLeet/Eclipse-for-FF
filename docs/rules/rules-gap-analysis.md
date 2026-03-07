# Eclipse: Second Dawn — Rules Gap Analysis

This document audits the current codebase against the Eclipse: Second Dawn for the Galaxy
ruleset and flags every domain mismatch that blocks a rules-accurate implementation.
All items listed here must be corrected before the downstream tasks build on them.

---

## Gap 1: Game Phase Model Is Incorrect

**File:** `app/models/game.py` — `GamePhase` enum
**Current values:** `strategy`, `activation`, `combat`, `upkeep`
**Rules-accurate values:** `action`, `combat`, `upkeep`

Eclipse: Second Dawn has three phases per round:
1. **Action phase** — players take turns performing actions (Explore, Influence, Research,
   Upgrade, Build, Move) or passing. The phase ends when all players have passed.
2. **Combat phase** — all sectors containing ships of more than one player are resolved
   simultaneously (sequentially by host/game order). No player choices are made outside combat.
3. **Upkeep phase** — income is collected, influence upkeep is paid, colony ships refresh,
   and bankruptcy penalties are applied.

The terms "strategy phase" and "activation phase" do not exist in Eclipse: Second Dawn.

**Action required (Task 2):** Replace `GamePhase` with `action`, `combat`, `upkeep`.

---

## Gap 2: Player Model Uses Species Instead of Faction

**File:** `app/models/player.py` — `Species` enum; `app/data/species.py`
**Current model:** A `Species` enum with names like `human`, `eridani_empire`, etc.
**Rules-accurate model:** Each player selects a **faction**. Factions are distinct named
entities; each has its own starting sector, starting ships, starting technologies, resource
income track, and faction ability.

Problems with the current model:
- The field is named `species` but the game term is **faction**.
- The README incorrectly states "human" can be selected by multiple players. Every faction
  is exclusive.
- Technology categories reference faction-specific abilities that are incorrect (see Gap 5).

**Action required (Task 4):** Replace `Species` with `Faction`, rename all references,
encode all 9 canonical factions with accurate starting data.

---

## Gap 3: Galactic Council Does Not Exist in Eclipse: Second Dawn

**Files:** `app/models/council.py`, `app/data/resolutions.py`, `app/services/council_service.py`,
`app/routers/council.py`
**Current model:** A Galactic Council system where players place ambassadors on resolution
cards and vote every Upkeep phase once the Galactic Center is explored.
**Rules-accurate model:** Eclipse: Second Dawn has **no Galactic Council mechanism**.

The Galactic Council was a mechanic from the original Eclipse (1st edition). In Second Dawn
it was replaced with:
- **Ambassador tiles** — given to other players after peaceful contact; grant a bonus
  to each player who holds one.
- **Traitor token** — held by the player who first broke a diplomatic relationship.

There is no resolution voting, no ambassador placement on resolution cards, and no council VP.

**Action required (Task 15):** Remove all council models, services, routers, and data.
Replace with rules-accurate diplomacy (ambassador exchange + traitor token).

---

## Gap 4: Population Cube Types Are Incorrect

**File:** `app/models/player_resources.py` — `population_cubes` JSON
**Current model:** Population cube types `orbital`, `advanced`, `gauss`
**Rules-accurate model:** There are no typed population cubes. All population cubes are
identical. Cubes are placed on planet **slots** of a specific type (material, science, or
money). The slot type determines the resource generated. "Orbital" is a buildable structure
(not a population type). "Gauss" is a technology name (Gauss Shield). "Advanced" is not
a standard Eclipse term for population.

**Action required (Task 8):** Replace typed population cubes with a flat cube count.
Model population as cubes in supply vs. cubes on the board (per-slot placement).

---

## Gap 5: Technology Category Taxonomy Is Incorrect

**File:** `app/data/technologies.py` — `TechCategory` enum
**Current categories:** `military`, `grid`, `nano`, `quantum`, `rare`, `ancient`
**Rules-accurate categories:** `military`, `grid`, `nano` (standard three research tracks)
plus a separate **rare technology row** that is purchased independently.

Problems:
- `quantum` is not a separate category; in Eclipse: Second Dawn quantum-era weapons
  (Ion Cannon, Plasma Cannon, etc.) belong to the **Military** category.
- `ancient` is not a technology category. Ancient ship parts obtained from discovery tiles
  are **ship components** installable on blueprints, not technologies that grant persistent
  abilities.
- Rare technologies form a separate market row and cannot benefit from category discounts.

**Action required (Task 9):** Correct category taxonomy to `military`, `grid`, `nano`, `rare`.
Move "ancient" parts to the ship-component model.

---

## Gap 6: Tradespheres Do Not Exist in Eclipse: Second Dawn

**File:** `app/models/player_resources.py` — `tradespheres` field
**Current model:** A `tradespheres` integer resource on every player.
**Rules-accurate model:** Tradespheres were a mechanic in the original Eclipse (1st edition).
They do not exist in Eclipse: Second Dawn. The field should be removed.

**Action required (Task 8):** Remove `tradespheres` from `PlayerResources`.

---

## Gap 7: Action Token State Is Not Modeled

**File:** `app/models/player.py` — `is_active_turn` bool
**Current model:** A single `is_active_turn` boolean.
**Rules-accurate model:** Each player has an **action token** that can be on the
**Action side** (player may take an action) or the **Reaction side** (player has passed
for this round and may only react). The Action phase continues until all tokens are on
the Reaction side.

**Action required (Task 7):** Replace `is_active_turn` with an `action_token_state` field
(`action` / `reaction`) and model the pass/reaction transition correctly.

---

## Gap 8: Colony Ships Are Modeled as Ship Units Instead of Consumable Tokens

**Files:** `app/data/species.py` — `starting_ships: dict`; `app/models/ship.py`
**Current model:** Colony ships appear as entries in `starting_ships` and are treated as
buildable/movable ship units.
**Rules-accurate model:** Colony ships in Eclipse: Second Dawn are **consumable tokens**,
not ship units. They are spent when colonizing a planet and refreshed during Upkeep. They
are not moved independently on the map or targeted in combat. They do not have blueprints
or weapon slots.

**Action required (Task 12):** Model colony ships as a per-player counter on `PlayerResources`
(or equivalent), not as Ship model instances.

---

## Gap 9: VP Is Stored as a Flat Count Without Source Breakdown

**File:** `app/models/player.py` — `vp_count` and `vp_breakdown`
**Current model:** A simple integer `vp_count` with an optional JSON `vp_breakdown`.
**Rules-accurate model:** Final VP must be calculable from discrete scored sources:
- Printed sector VP (from controlled sector tiles)
- Reputation tiles held
- VP-granting discovery tiles
- Monoliths (3 VP each)
- Technology track bonus VP (based on number of techs in each track at game end)
- Faction end-game bonus VP
- Ambassador VP (where applicable)
- Traitor token penalty (-2 VP)

Running VP totals during the game can be a derived value; only the sources need persistence.

**Action required (Task 16):** Remove flat `vp_count` in favour of a proper scoring breakdown
model.

---

## Gap 10: max_players Default Is 4 — Should Support 2–6

**File:** `app/models/game.py` — `max_players` default
**Current model:** Default `max_players=4`.
**Rules-accurate model:** Eclipse: Second Dawn supports 2–6 players. The map geometry,
sector pool, and guardian placement all depend on the exact player count. Valid values are
2, 3, 4, 5, and 6.

**Action required (Task 2):** Add validation for `max_players` in range [2, 6] and ensure
map setup logic respects the exact count.

---

## Deprecated Assumptions (Remove in Later Tasks)

| Assumption | Location | Replacement |
|---|---|---|
| Galactic Council / resolutions | `council_service`, `council.py`, `resolutions.py` | Diplomacy: ambassador exchange + traitor token |
| `Species` terminology | `player.py`, `species.py` | `Faction` |
| Population cube types `orbital/advanced/gauss` | `player_resources.py` | Flat cube count |
| `tradespheres` resource | `player_resources.py` | Remove entirely |
| `quantum` and `ancient` tech categories | `technologies.py` | `military`, `grid`, `nano`, `rare` |
| `strategy` and `activation` phases | `game.py` | `action`, `combat`, `upkeep` |
| Colony ships as ship units | `species.py`, `ship.py` | Consumable per-player counter |
| Flat `vp_count` | `player.py` | Source-breakdown scoring model |
