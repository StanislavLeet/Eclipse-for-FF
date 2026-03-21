# Eclipse: Second Dawn — Canonical Domain Model

This file is the **authoritative vocabulary reference** for the Eclipse: Second Dawn
implementation. All code, comments, API field names, and test descriptions must use these
terms. Any deviation from this vocabulary is a bug.

---

## Core Entities

### Game
A single game session from lobby creation through final scoring.

| Field | Type | Notes |
|---|---|---|
| `id` | int | Primary key |
| `name` | str | Display name |
| `status` | GameStatus | `lobby`, `active`, `finished` |
| `current_round` | int | 1-based; 0 before game starts |
| `current_phase` | GamePhase | `action`, `combat`, `upkeep` (null during lobby) |
| `max_players` | int | Valid range: 2–6 |
| `host_user_id` | int | FK to User |

### Player
One participant in a game. Created when a user accepts an invitation.

| Field | Type | Notes |
|---|---|---|
| `faction_id` | str | References a faction in the faction catalog |
| `turn_order` | int | 1-based; assigned at game start |
| `action_token_state` | str | `action` (can act) or `reaction` (has passed) |
| `passed` | bool | True when player has passed for the current round |
| `eliminated` | bool | True if player was eliminated |
| `traitor_token` | bool | True if this player holds the traitor token |

---

## Factions

All factions are exclusive — only one player per game may choose a given faction.

The nine canonical factions in Eclipse: Second Dawn:

| Faction | Type | Paired With |
|---|---|---|
| Terran Directorate | Human | Eridani Empire (dual-board) |
| Eridani Empire | Human | Terran Directorate (dual-board) |
| Hydran Progress | Alien | — |
| Planta | Alien | — |
| Descendants of Draco | Alien | — |
| Mechanema | Alien | — |
| Orion Hegemony | Alien | — |
| Exiles | Human | — |
| The Enlightened | Alien | — |

**Dual-board rule:** The Terran Directorate and Eridani Empire share a double-sided board.
When one is chosen, the other becomes unavailable.

Each faction definition encodes:
- `starting_sector_id` — sector tile used as the homeworld
- Starting resources: `money`, `science`, `materials`
- `colony_ships` — initial colony ship count
- `starting_technologies` — list of tech IDs pre-owned at game start
- `blueprint_defaults` — per-ship-type default component loadout
- `faction_ability` — rules text of the unique faction power
- `faction_vp_bonus` — description of end-game bonus VP condition

---

## Round Structure (Canonical)

Each game round has three sequential phases:

### 1. Action Phase
- Players take turns in turn order (clockwise).
- On each turn the active player either performs one **action** or **passes**.
- **Actions available:** Explore, Influence, Research, Upgrade, Build, Move.
- Each action type has an increasing cost track. Performing the same action again costs more.
- When a player passes they move their action token to the **Reaction side**.
- Passed players may still perform **reactions** on other players' turns (faction-specific).
- The Action phase ends when **all players** have passed (all tokens on Reaction side).

### 2. Combat Phase
- The game identifies every sector that contains ships belonging to more than one player.
- Battles are resolved one sector at a time (in a defined order).
- Each battle: missiles fire first (one round), then cannons fire (repeated rounds until one side is eliminated or retreats).
- After ship combat, the winner may attack remaining population cubes in the sector.
- The winner claims the sector (places an influence disc) and draws a reputation tile per
  ship-type destroyed.
- Discovery tokens in a contested sector are available to the winner.
- After all battles, all surviving ships repair damage.

### 3. Upkeep Phase
- Income: each player collects `materials`, `science`, and `money` from occupied planet slots
  and their faction income track.
- Influence upkeep: for each sector under influence the player pays the cost shown on the
  influence track.
- If a player cannot pay influence upkeep they must remove influence discs until they can,
  losing sectors and the resources generated from them.
- Colony ships refresh (returned to the player's supply).
- If a player has negative money after upkeep they go bankrupt (lose VP per unpaid unit).
- Round counter increments; check for end-game trigger.

---

## Canonical Scoring Sources

VP is always calculated from distinct sources. There is no runtime VP accumulation counter.

| Source | When Scored |
|---|---|
| Printed sector VP | Controlled sector tiles at game end |
| Reputation tiles | Each tile has a VP value (1–4); counted at game end |
| VP discovery tiles | Scored at game end |
| Monoliths | 3 VP each, counted at game end |
| Technology track VP | Based on number of technologies owned per category at game end |
| Faction end-game bonus VP | Varies by faction; scored at game end |
| Ambassador VP | Holding another player's ambassador tile at game end (if applicable) |
| Traitor token penalty | Holder loses 2 VP at game end |

---

## Technology Categories (Canonical)

| Category | Description |
|---|---|
| Military | Combat systems: hulls, shields, computers, cannons |
| Grid | Propulsion and power: drives, reactors |
| Nano | Economy and population: income bonuses, colony abilities |
| Rare | Separate market row; unique effects; no category discount |

Standard research: pay science equal to base cost minus one per technology already owned
in the same category (minimum 1). Rare technologies do not benefit from category discounts.

Ancient ship **components** (obtained from discovery tiles) are ship parts installed on
blueprints — they are not technologies and do not appear on the tech market.

---

## Key Gameplay Objects

### Influence Discs
- Each player has **13 influence discs** (11 on standard rules variant; use the faction sheet).
- Discs are placed on action tiles to perform actions and on sectors to claim control.
- Removing a disc from a sector abandons control of that sector.

### Colony Ships
- Each player starts with a fixed number of colony ships (faction-dependent, typically 3).
- A colony ship is **spent** (consumed) to place a population cube on a planet slot.
- Colony ships are not Ship model instances. They are a consumable per-player counter.
- Colony ships **refresh** during the Upkeep phase (returned to supply).

### Reputation Tiles
- Drawn from a face-down stack when destroying an enemy ship in combat (one draw per
  ship class destroyed, keeping the best result).
- Each tile shows a VP value (1–4).
- Held face-down until game end; counted as part of final scoring.

### Discovery Tiles
- Present on certain sector tiles when first explored.
- Drawing a discovery tile reveals an immediate effect or item (resource bonus, ancient ship
  part, technology, monolith, VP tile, etc.).
- Some effects are applied immediately; others (VP tiles, ancient parts) are held.

### Ancients
- NPC defenders found on certain unexplored sectors.
- Have a defined ship blueprint (2 hull, 1 computer, 2 ion cannons, no drive).
- Destroyed Ancients yield a reputation tile to the attacker.

### Guardians
- NPC defenders placed in unused starting-zone sectors (specific to player count).
- Stronger than Ancients; defined blueprint.
- Six-player exception: no Guardians are placed.

### GCDS (Galactic Center Defense System)
- NPC defender in the Galactic Center sector.
- Strongest NPC; unique blueprint.

---

## Diplomacy Model (Not Council Voting)

Eclipse: Second Dawn uses a bilateral diplomacy system — no voting or council.

- When two players' ships first occupy the same sector without combat, they may form a
  **diplomatic relationship**.
- Each gives the other player one of their **ambassador tiles**.
- Holding an ambassador tile grants a passive bonus (typically +1 to a resource or ability).
- A player who **breaks** diplomacy (attacks a player they have an ambassador relationship
  with) receives the **traitor token** and loses 2 VP at game end.
- Ambassadors may be returned when diplomacy is broken.

---

## Test Marker Categories

| Marker | Description |
|---|---|
| `unit` | Pure Python tests with no DB or HTTP (fast) |
| `integration` | Tests using DB session or HTTP client |
| `rules` | Tests verifying rules-accurate game logic |
| `frontend` | Frontend/JS tests |

---

## Current Implementation Divergences

The following items describe where the live codebase currently diverges from the canonical
model above. All divergences are tracked in `docs/rules/rules-gap-analysis.md`.

| Canonical Model | Current Implementation | Status |
|---|---|---|
| `faction_id` only on Player | `species` field still exists on Player (legacy compat); services use `faction_id` as primary identity | open |
| No running VP counter | `vp_count` column still present as a legacy alias alongside `score_breakdown` | open |
| Ancient parts = ship components | `TechCategory.ancient` still in tech enum | open |
| No tradespheres | `tradespheres` column still on `PlayerResources`; not read by any service | open |
| Six primary actions (no colonize) | Resolved: `colonize` removed from `COSTED_ACTION_TYPES`; submitting it raises `ValueError` | resolved |
| No Council / resolutions | Resolved: `app/data/resolutions.py` removed; diplomacy system replaces Council | resolved |

New code must target the **canonical model** described above, not the current divergent
implementation.
