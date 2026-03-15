# API Overview

This document describes all public REST API endpoints and the key frontend data contracts.
All endpoints accept and return JSON. Authentication uses JWT Bearer tokens.

Interactive docs are available at runtime: `GET /docs` (Swagger UI) and `GET /redoc`.

---

## Authentication — `/auth`

| Method | Path | Auth | Description |
|---|---|---|---|
| `POST` | `/auth/register` | No | Create account. Body: `{username, email, password}`. Returns `UserResponse`. |
| `POST` | `/auth/login` | No | Obtain JWT. Body: `{email, password}`. Returns `{access_token, token_type}`. |
| `POST` | `/auth/logout` | Bearer | Invalidate current token. |
| `GET` | `/auth/me` | Bearer | Return current user info (`UserResponse`). |

---

## Games — `/games`

### Catalog

| Method | Path | Auth | Description |
|---|---|---|---|
| `GET` | `/games` | Bearer | List all games visible to the current user. |
| `POST` | `/games` | Bearer | Create a new lobby game. Body: `{name, max_players}`. |
| `GET` | `/games/{game_id}` | Bearer | Get a single game (`GameResponse`). |
| `DELETE` | `/games/{game_id}` | Bearer (host) | Delete lobby game immediately; initiate approval workflow for active game. |
| `POST` | `/games/{game_id}/delete/approve` | Bearer (participant) | Approve pending deletion. |
| `GET` | `/games/{game_id}/status` | Bearer | Lightweight status check (`GameStatusResponse`). |

### Lobby

| Method | Path | Auth | Description |
|---|---|---|---|
| `POST` | `/games/{game_id}/invite` | Bearer (participant) | Send invite email. Body: `{invitee_email}`. Returns `InviteResponse`. |
| `POST` | `/games/{game_id}/join` | Bearer | Join via token. Body: `{token}`. Returns `PlayerResponse`. |
| `POST` | `/games/{game_id}/select-species` | Bearer (participant) | Select faction/species. Body: `{species: "<faction_id or 'random'">}`. |
| `POST` | `/games/{game_id}/select-faction` | Bearer (participant) | Alias for select-species using `faction_id` field. |
| `POST` | `/games/{game_id}/start` | Bearer (host) | Start the game (transitions status to `active`). |

### Catalog helpers

| Method | Path | Auth | Description |
|---|---|---|---|
| `GET` | `/games/species` | Bearer | List all available species/factions (`list[SpeciesInfo]`). |
| `GET` | `/games/factions` | Bearer | List all available factions with full metadata (`list[FactionInfo]`). |
| `GET` | `/games/{game_id}/available-factions` | Bearer | Factions still available for selection in this lobby. |

### In-game

| Method | Path | Auth | Description |
|---|---|---|---|
| `GET` | `/games/{game_id}/map` | Bearer (participant) | Full hex-tile map snapshot (`list[HexTileResponse]`). |
| `GET` | `/games/{game_id}/scores` | Bearer (participant) | Current or final score breakdown (`ScoresResponse`). |

---

## Turns — `/games`

| Method | Path | Auth | Description |
|---|---|---|---|
| `POST` | `/games/{game_id}/action` | Bearer (active player) | Submit a game action. Body: `{action_type, payload}`. |
| `POST` | `/games/{game_id}/advance-phase` | Bearer (host) | Advance combat or upkeep phase manually. |
| `GET` | `/games/{game_id}/actions` | Bearer (participant) | Full action history for the game. |
| `GET` | `/games/{game_id}/turn-state` | Bearer (participant) | Current per-player token state and action costs. |
| `GET` | `/games/{game_id}/players/{player_id}/resources` | Bearer (participant) | Player economy snapshot. |
| `GET` | `/games/{game_id}/players/{player_id}/economy` | Bearer (participant) | Detailed economy breakdown including upkeep projections. |

### Action payload formats

| action_type | Required payload fields | Notes |
|---|---|---|
| `explore` | `ship_id`, `target_hex_id` | `rotation` optional (0–5) |
| `influence` | `hex_tile_id` | `planet_slot` optional (for population growth mode) |
| `build` | `ship_type` | e.g. `"interceptor"`, `"cruiser"` |
| `research` | `tech_id` | Must be available in the market |
| `move` | `ship_id`, `path` | `path` is a list of hex_tile_ids |
| `upgrade` | `ship_type`, `slots` | Full slot list including None for empty slots |
| `colonize` | `hex_tile_id`, `planet_slot` | |
| `pass` | (none) | Always valid when it is the player's turn |

---

## Research — `/games`

| Method | Path | Auth | Description |
|---|---|---|---|
| `GET` | `/games/{game_id}/tech-market` | Bearer | Current technology market state (`TechMarketResponse`). |
| `GET` | `/games/{game_id}/players/{player_id}/technologies` | Bearer | Player's owned technologies. |
| `GET` | `/games/{game_id}/players/{player_id}/technologies/available` | Bearer | Technologies the player can legally research now (prerequisites met, not already owned). |

---

## Ships — `/games`

| Method | Path | Auth | Description |
|---|---|---|---|
| `GET` | `/games/{game_id}/players/{player_id}/blueprints` | Bearer | Player's current ship blueprints with power balance. |
| `GET` | `/games/{game_id}/players/{player_id}/ships` | Bearer | All ships belonging to the player in this game. |

---

## Combat — `/games`

| Method | Path | Auth | Description |
|---|---|---|---|
| `GET` | `/games/{game_id}/combat/logs` | Bearer | Combat log entries for the game (ordered chronologically). |
| `POST` | `/games/{game_id}/combat/retreat` | Bearer (active player) | Retreat a ship from a pending combat. Body: `{ship_id, destination_hex_id}`. |

---

## Diplomacy — `/diplomacy` (nested under `/games`)

| Method | Path | Auth | Description |
|---|---|---|---|
| `GET` | `/games/{game_id}/diplomacy` | Bearer | All diplomatic relations in this game. |
| `GET` | `/games/{game_id}/diplomacy/player/{player_id}` | Bearer | Relations involving a specific player. |
| `GET` | `/games/{game_id}/diplomacy/player/{player_id}/vp` | Bearer | Diplomatic VP summary for a player. |
| `POST` | `/games/{game_id}/diplomacy/propose` | Bearer | Propose a relation. Body: `{target_player_id}`. |
| `POST` | `/games/{game_id}/diplomacy/{relation_id}/accept` | Bearer | Accept a pending proposal. |
| `POST` | `/games/{game_id}/diplomacy/{relation_id}/break` | Bearer | Break an active or pending relation. |

---

## Key Response Schemas

### GameResponse

```json
{
  "id": 1,
  "name": "My Game",
  "status": "lobby",
  "current_phase": "action",
  "current_round": 1,
  "max_players": 4,
  "host_user_id": 1,
  "players": [...],
  "deletion_status": null
}
```

### HexTileResponse

```json
{
  "id": 42,
  "q": 1,
  "r": 0,
  "tile_type": "exploration",
  "is_explored": true,
  "owner_player_id": 2,
  "rotation": 3,
  "printed_vp": 1,
  "has_discovery_token": false,
  "system": {
    "name": "Sigma Draconis",
    "planets": [{"type": "metal", "advanced": false}],
    "wormholes": [0, 3],
    "ancient_ships_count": 0
  },
  "ships": [
    {"id": 7, "ship_type": "interceptor", "player_id": 2, "hp_remaining": 1, "is_ancient": false, "npc_type": null}
  ],
  "structures": [
    {"structure_type": "orbital", "owner_player_id": 2}
  ]
}
```

### TurnStateResponse

```json
{
  "players": [
    {
      "player_id": 1,
      "user_id": 1,
      "turn_order": 0,
      "is_active_turn": true,
      "has_passed": false,
      "action_token_state": "action",
      "action_counts": {"explore": 1},
      "next_action_costs": {"explore": 2, "influence": 1, "build": 1, "research": 1, "move": 1, "upgrade": 1}
    }
  ]
}
```

### RelationOut (Diplomacy)

```json
{
  "id": 5,
  "game_id": 1,
  "player_a_id": 1,
  "player_b_id": 2,
  "status": "active",
  "proposer_player_id": 1,
  "proposed_at_round": 2,
  "accepted_at_round": 2,
  "broken_by_player_id": null,
  "broken_at_round": null,
  "traitor_player_id": null
}
```

### ScoresResponse

```json
{
  "game_id": 1,
  "game_status": "active",
  "winner_player_id": null,
  "players": [
    {
      "player_id": 1,
      "user_id": 1,
      "species": "human",
      "vp_count": 16,
      "score_breakdown": {
        "sector": 6,
        "reputation": 4,
        "discovery": 0,
        "structure": 1,
        "tech": 2,
        "diplomacy": 1,
        "traitor_penalty": 0,
        "total": 16
      },
      "vp_breakdown": {"sector": 6, "reputation": 4, "discovery": 0, "structure": 1, "tech": 2, "diplomacy": 1, "traitor_penalty": 0, "total": 16}
    }
  ]
}
```

---

## Frontend Data Contracts

The frontend (`frontend/`) consumes the following key patterns:

- Map tiles: `GET /games/{id}/map` → array of `HexTileResponse`. Use `q`, `r` for axial coordinates; `rotation` for wormhole rendering.
- Turn state: `GET /games/{id}/turn-state` → `TurnStateResponse`. Use `is_active_turn` to determine if the local player can act.
- Action submission: `POST /games/{id}/action` with `{action_type, payload}`. On success returns the created `GameAction`; on failure returns `400` with `detail` string.
- Combat logs: `GET /games/{game_id}/combat/logs` → array of log entries with `round`, `hex_tile_id`, `attacker_player_id`, `defender_player_id`, `outcome`, `reputation_tiles_drawn`.
- Diplomacy panel: `GET /games/{id}/diplomacy` → array of `RelationOut`. Filter by current player id on client.
- Scores panel: `GET /games/{id}/scores` → `ScoresResponse`. Available during active game for live VP tracking; check `game_status == "finished"` to detect a completed game.
