# Eclipse: Second Dawn — Developer Game Rules Reference

This document is a developer-oriented summary of the rules model implemented in the codebase. It describes how the rules are encoded, what invariants the engine enforces, and where to find the relevant code. It is NOT a complete rulebook — refer to the official Eclipse: Second Dawn for the Galaxy rulebook for full player-facing rules.

---

## Round Structure

Every game round has exactly three sequential phases:

```
Action phase  →  Combat phase  →  Upkeep phase
```

The phase is stored in `games.current_phase` (enum: `action`, `combat`, `upkeep`).

### Action Phase

- Players take actions in turn order (round-robin by `players.turn_order`).
- Each primary action type has an **escalating disc cost**: first use costs 1 influence disc, second costs 2, third costs 3, etc.
- Action types: `explore`, `influence`, `build`, `research`, `move`, `upgrade`, `pass`. (`colonize` is a sub-effect of explore/influence, not a standalone primary action.)
- `pass` always costs 0 discs; it flips `action_token_state` to `reaction` (`ActionTokenState.reaction`) and sets `has_passed = True`.
- The phase ends when **all** players have passed (`has_passed = True` for everyone).
- Implementation: `app/services/turn_engine.py`

### Combat Phase

All hex tiles where ships from more than one faction are present trigger combat.

#### Weapon fire order within a combat round

Each combat round has two sequential phases:
1. **Missile phase**: all ships with missile weapons fire simultaneously (in descending initiative order for log ordering, but damage is applied simultaneously across all shooters in the phase).
2. **Cannon phase**: all ships with cannon weapons fire simultaneously (same initiative-order log, simultaneous damage application).

Initiative = base ship initiative + computer accuracy bonus. Ships with higher initiative appear first in the log within a phase, but simultaneous damage application means a ship destroyed in the same phase still fires before damage is resolved.

#### Multi-player sector conflict resolution (chosen interpretation)

When a sector contains ships from multiple players **and** neutral defenders (Ancients, Guardians, GCDS):

1. **All players fight neutral defenders together as a single side** (Phase 1). Player ships are treated as one combined fleet vs. the NPC fleet. Reputation tiles earned from NPC kills are split evenly among surviving attackers (remainder to the player with the lowest player_id).
2. **After neutral defenders are eliminated**, surviving player fleets fight each other.

When a sector contains ships from 3 or more players (no neutral defenders):

- **Sequential 1v1 battles** in ascending player_id order. The engine finds the first hostile pair (not in active diplomacy) and resolves their battle fully before moving to the next pair.
- After each 1v1, ships are reloaded from the database so that destroyed ships are excluded from subsequent battles.
- Players in an **active diplomatic relation** are skipped as opponents — they do not fight each other.
- This continues until only one player's ships remain in the sector, or all remaining pairs are in active diplomacy.

**Why sequential 1v1, not FFA (free-for-all)?** The Eclipse rulebook does not specify a simultaneous multi-way combat mechanic. The project adopts sequential 1v1 in sorted player_id order as the deterministic, unambiguous interpretation. This is documented here so future changes do not silently alter the interpretation.

#### Retreat

- Retreat moves a ship before combat resolves; the retreating ship is no longer on the contested hex when `_resolve_combat_at_hex` runs.
- Retreat is only valid during the `combat` game phase.
- Target hex must be wormhole-connected to the current hex and must contain no enemy ships.
- Ships that retreated are NOT counted as destroyed; no reputation tiles are awarded for them.
- If all ships of a player retreat from a hex, that player does not participate in combat and earns no reputation tiles from that hex.

#### Damage persistence

- Damage dealt to a ship accumulates across combat rounds within a single battle (HP does not reset between rounds).
- Ships are only repaired at the **end of the entire combat phase** (after all hexes resolved), not between individual combat rounds or between sequential battles at the same hex.

#### Post-combat sequence (in order)

After the final battle at a hex, if exactly one player's ships remain and all neutral defenders are destroyed:

1. **Population attack**: surviving cannons (not missiles) each fire at one enemy population cube on the hex. No shields protect population cubes (roll needed: 1d6 + computer ≥ 6). Killed cubes are returned to the former owner's supply.
2. **Sector claim**: if the winner has an available influence disc, they place it on the sector. Any previous owner's disc is returned (and their disc count decremented). Previous owner's population cubes and structures are removed.
3. **Discovery collection**: discovery tiles are collected at **explore time** (when the sector is first revealed), not after combat. There is no additional discovery draw after defeating Ancients at combat time. The sector may already have had its discovery tile collected when it was explored.

#### End-of-phase repair

After all contested hexes are resolved, `repair_all_ships_after_combat` restores every surviving on-board ship to its blueprint maximum HP. This is called once per combat phase, not once per battle.

- Implementation: `app/services/combat_service.py`

### Upkeep Phase

- Each player collects income: money, science, and materials from occupied population slots.
- Each player pays influence disc upkeep: one disc per controlled sector.
- Colony ships refresh to the faction maximum.
- After upkeep, `current_round` increments. If `current_round > 8` the game ends.
- Implementation: `app/services/resource_service.py` (`apply_upkeep_for_game`)

---

## Factions

All faction data: `app/data/factions.py` (`FACTION_DATA` dict).

Each faction record contains:
- `faction_id` — canonical string key
- `name`, `home_sector_id` — setup data
- `starting_resources` — materials, science, money, influence discs, colony ships
- `starting_ships` — map of `ship_type → count` placed on homeworld at game start
- `blueprint_defaults` — per-ship-type starting component slots
- `faction_abilities` — list of ability descriptions
- `bonus_vp_description` — faction end-game scoring bonus (human-readable)

Faction selection is exclusive. Human factions and alien factions come in paired boards; selecting one side locks out the paired side. Enforced at lobby time in `app/services/game_service.py`.

---

## Sectors (Hex Tiles)

All sector templates: `app/data/system_tiles.py` (`ALL_TILES` dict).

Each template defines:
- `sector_id` — canonical ID (e.g. `"I01"`, `"II07"`)
- `ring` — 1 (inner) or 2 (outer)
- `wormholes` — list of directions (0–5, pointy-top axial, 0 = East)
- `planets` — list of `{type, advanced}` — `type` is `metal`, `science`, or `money`
- `has_discovery` — whether a discovery token is present on reveal
- `ancient_ships_count` — number of Ancient ships placed on reveal
- `printed_vp` — VP printed on the tile (counted at end-game scoring)
- `special_flags` — e.g. `galactic_center`, `guardian_sector`

Sector **rotation** (0–5) is stored per placed tile and is rules-critical: it rotates all wormhole directions by the rotation amount. A placed tile is valid only if at least one of its rotated wormholes faces back toward the exploring ship's source sector.

---

## Technologies

Technology data: `app/data/technologies.py`.

Three standard categories: `military`, `grid`, `nano`.
One separate row: `rare` technologies (separate market row).

Each tech entry:
- `tech_id`, `name`, `category`
- `base_cost`, `discount_category` (same-category tiles already on the track reduce cost by 1 each)
- `min_cost` floor (discounts cannot go below this)
- `requires_tech` — prerequisite tech_id or None
- `vp_effect` — VP bonus at scoring (e.g. Monolith grants 2 VP per controlled Monolith)
- `game_effect` — short description of in-game mechanical effect

Technology market initialisation: `app/services/research_service.py`.

---

## Ship Components and Blueprints

Component data: `app/data/ship_parts.py`.

Component categories: `reactor`, `drive`, `computer`, `shield`, `hull`, `cannon`, `missile`.

Each component:
- `component_id`, `name`, `category`
- `power_output` — positive for reactors, negative for weapons/drives
- Combat stats: `initiative`, `hull`, `shields`, `computers`, `cannons`, `missiles`
- `requires_tech` — tech_id that must be owned to install (None for default parts)
- `is_ancient_part` — True for parts obtained via discovery tiles; bypasses tech requirements

Blueprint power balance (sum of all `power_output`) must be ≥ 0.

Ship types and slot counts:
- `interceptor`: 4 slots
- `cruiser`: 6 slots
- `dreadnought`: 8 slots
- `starbase`: 6 slots, immobile

NPC blueprints (Ancients, Guardians, GCDS): `app/data/npc_blueprints.py`.

---

## Discovery Tiles

Discovery tile data: `app/data/discovery_tiles.py`.

Each tile has a `discovery_type` that determines its effect:
- `ancient_technology` — adds an ancient ship part to player's blueprint options
- `vp_X` — awards X VP at end-game scoring
- `money_X` / `science_X` / `materials_X` — immediate resource bonus
- `colony_ship` — grants one extra colony ship
- `orbital` — immediately places an Orbital structure
- `monolith` — immediately places a Monolith structure

Discovery tiles are drawn from a shuffled deck; the deck is initialised at game start.
Implementation: `app/services/discovery_service.py`

---

## Reputation Tiles

Reputation tile data: `app/data/reputation_tiles.py`.

Reputation tiles are drawn as rewards for winning combat. Each tile has a VP value (1–4). Players hold reputation tiles until end-game scoring. The face-down nature means the public score is an estimate.

Awarded in `app/services/combat_service.py` after a combat victory.

---

## Diplomacy

Diplomatic relations between players: `diplomatic_relations` table.

State machine:
- `pending` → proposed by one player, not yet accepted
- `active` → both players have exchanged ambassadors
- `broken` → one player broke the relation; traitor token awarded to the other player

Traitor token applies −1 VP penalty per token held at end-game scoring.

Implementation: `app/services/diplomacy_service.py`

---

## Colony Ships

Colony ships are a **per-player resource count** (`player_resources.colony_ships`), not movable ship units:
- Consumed when placing a population cube on a planet slot
- Refreshed to the faction maximum at the end of each Upkeep phase

Implementation: `app/services/colony_service.py`

---

## Influence Discs

Tracked as `influence_discs_total` and `influence_discs_used` in `player_resources`.

Discs are spent:
1. As the action cost (escalating, paid to the turn engine for each action)
2. As the sector claim cost (one additional disc when using the INFLUENCE action to claim a sector)
3. As upkeep (one disc per controlled sector per round)

---

## Victory Scoring

VP sources applied at end of game (`app/services/victory_service.py`):

| Source | Notes |
|---|---|
| Sector printed VP | Sum of `printed_vp` for all controlled hex tiles |
| Reputation tile VP | Sum of all reputation tiles held |
| VP discovery tiles | Each `vp_X` discovery tile is counted |
| Technology VP effects | e.g. Monolith: +2 VP per Monolith on board |
| Faction bonus VP | Faction-specific end-game bonus from faction data |
| Traitor token penalty | 0 VP in the base game (`TRAITOR_VP_PENALTY = 0`); configurable via house rules |

**Not** VP sources:
- Directly killing enemy ships (reputation tiles replace this)
- Controlling any specific number of sectors (only printed VP on those tiles counts)

Tiebreaker: highest money at game end wins the tie.

---

## Data Module Index

| Module | Contents |
|---|---|
| `app/data/factions.py` | All faction definitions and starting configurations |
| `app/data/system_tiles.py` | All sector tile templates |
| `app/data/technologies.py` | Technology catalog |
| `app/data/ship_parts.py` | Ship component catalog + ShipType definitions |
| `app/data/npc_blueprints.py` | Ancient, Guardian, GCDS ship definitions |
| `app/data/discovery_tiles.py` | Discovery tile effects |
| `app/data/reputation_tiles.py` | Reputation tile VP values |
| `app/data/setup_rules.py` | Player-count-dependent setup rules |
| `app/data/diplomacy_rules.py` | Diplomacy mechanic constants |
| `app/data/_species_archived.py` | Archived species data (no longer imported; `faction_id` is the sole identity field) |
