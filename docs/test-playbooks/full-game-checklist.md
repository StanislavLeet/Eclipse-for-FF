# Full Game Manual Test Checklist

This checklist describes the end-to-end manual playthrough verification for Eclipse: Second Dawn.
It maps directly to the Task 20 acceptance criteria in the implementation plan.
Work through each section in order; all items must pass before the release is considered complete.

---

## 1. Lobby Setup

- [ ] Register at least two player accounts via `/auth/register`
- [ ] One player creates a new game via `POST /games` (status should be `lobby`)
- [ ] Host invites the second player via `POST /games/{id}/invite`
- [ ] Second player accepts via the invite link / `POST /invites/{token}/accept`
- [ ] Both players select distinct, valid factions via `POST /games/{id}/select-faction`
  - Confirm that picking Terran Directorate removes Eridani Empire from available options (board-pair exclusion)
  - Confirm that two players cannot pick the same faction
- [ ] Host starts the game via `POST /games/{id}/start`
  - Verify game status transitions to `active`
  - Verify starting sectors are placed for each player
  - Verify Galactic Center tile is at center
  - Verify each player has their faction starting economy (materials, science, money, influence discs, colony ships)
  - Verify each player has their faction starting ships on their homeworld
  - Verify each player has correct default ship blueprints

---

## 2. Round 1 — Action Phase

Walk through all six primary action types at least once each round.

### 2a. Explore Action

- [ ] Player submits `EXPLORE` action with a valid `ship_id` and `target_hex_id`
  - Confirm the action costs 1 influence disc (first use)
  - Confirm the unexplored sector is revealed and a System record created
  - Confirm a discovery tile is drawn if the sector template has one
  - Confirm ancient ships are placed if the template requires defenders
  - Confirm the sector is NOT automatically claimed (owner_player_id stays null)
- [ ] Second `EXPLORE` by same player in same round costs 2 influence discs

### 2b. Influence Action

- [ ] Player submits `INFLUENCE` action on an explored, unowned hex where they have a ship
  - Confirm 1 additional influence disc is consumed (separate from action cost)
  - Confirm the hex's `owner_player_id` is now set to the player
- [ ] Verify `INFLUENCE` on an unexplored hex is rejected with a clear error
- [ ] Verify `INFLUENCE` on a hex without a player ship is rejected

### 2c. Move Action

- [ ] Player submits `MOVE` action with a valid `ship_id` and `path`
  - Confirm ship position updates to the destination hex
  - Confirm the path respects wormhole connectivity
  - Confirm path length cannot exceed the ship's drive range
- [ ] Verify `MOVE` into an unexplored hex is rejected (use `EXPLORE` instead)

### 2d. Build Action

- [ ] Player submits `BUILD` action with a valid `ship_type`
  - Confirm materials are deducted correctly
  - Confirm a new Ship record is created on the homeworld hex
- [ ] Verify `BUILD` with insufficient materials is rejected

### 2e. Research Action

- [ ] Player submits `RESEARCH` action with a valid `tech_id` from the market
  - Confirm the tech is added to the player's owned technologies
  - Confirm science resources are deducted (same-category discount applied)
  - Confirm prerequisite enforcement: tech requiring a prior tech is rejected if not owned
- [ ] Verify researching a duplicate technology is rejected

### 2f. Upgrade Action

- [ ] Player submits `UPGRADE` action with a valid `ship_type` and `slots`
  - Confirm the blueprint is updated
  - Confirm tech-gated components require the matching technology to be owned
  - Confirm power balance validation rejects negative-balance blueprints

### 2g. Pass

- [ ] Player submits `PASS` action
  - Confirm `has_passed` is set to `true`
  - Confirm `action_token_state` is `passed`
  - Confirm turn advances to next non-passed player
  - Confirm player cannot take further actions this round after passing
- [ ] After all players pass, game phase transitions to `combat`

---

## 3. Combat Phase

- [ ] Host (or system) advances through the combat phase
  - Confirm all sectors with multiple player fleets trigger battle resolution
  - Confirm initiative order is respected (computer values, then ship type defaults)
  - Confirm missiles fire first, then cannons
  - Confirm hit targets lose HP; destroyed ships are removed
  - Confirm retreat is legally available only before combat starts in a given round
  - Confirm post-ship-combat population attack on any populated sector
  - Confirm sector ownership transfers after ships are cleared from a hex
  - Confirm reputation tiles are awarded for victories (not direct VP)
  - Confirm discovery tiles are drawn when winning a sector with a token

---

## 4. Upkeep Phase

- [ ] Host advances through the upkeep phase
  - Confirm colony ship count refreshes to maximum for each player
  - Confirm influence income from controlled sectors is applied
  - Confirm money/science/materials income from population slots is applied
  - Confirm influence upkeep (one disc per controlled sector) is deducted
  - Confirm bankruptcy handling triggers if a player cannot pay upkeep
- [ ] After upkeep, round counter increments and Action phase begins for round 2

---

## 5. Diplomacy

- [ ] Player A proposes diplomacy to Player B via `POST /games/{id}/diplomacy/propose`
  - Confirm pending relation is created
- [ ] Player B accepts via `POST /games/{id}/diplomacy/accept`
  - Confirm relation status changes to `active`
  - Confirm ambassador tokens are exchanged between players
- [ ] Break diplomacy: Player A breaks via `POST /games/{id}/diplomacy/break`
  - Confirm relation status changes to `broken`
  - Confirm the traitor token is awarded to the other player
  - Confirm the scoring penalty applies to the breaking player
- [ ] Verify the diplomacy panel in the frontend shows the current relation state

---

## 6. End Game Scoring

- [ ] Advance the game to round 8 and let upkeep complete
  - Confirm the game transitions to `finished` status
  - Confirm final scoring breakdown is available via `GET /games/{id}/scores`
- [ ] Verify scoring categories are calculated correctly:
  - Sector printed VP (from sector tiles controlled)
  - Reputation tile VP (from combat reputation awards)
  - VP-bearing discovery tile effects
  - Monolith VP (technology bonus per controlled monolith)
  - Technology track VP where applicable
  - Faction end-game bonus VP (faction-specific condition per `calculate_faction_bonus_vp`)
  - Traitor token penalty (0 VP in base game; configurable via `TRAITOR_VP_PENALTY`)
- [ ] Verify tiebreaker resolves correctly (money, then other criteria)

---

## 7. Automated Test Suite Results

Record the actual results when running against the release build:

| Test area | Command | Expected | Actual |
|---|---|---|---|
| Full backend suite | `venv/bin/pytest` | All pass | 1504 passed, 2 skipped |
| Rules-critical coverage | `venv/bin/pytest tests/rules/ --cov=app/services` | ≥ 85% for rules services | Run `make test-rules-cov` |
| Frontend tests | `venv/bin/pytest tests/frontend/` | All pass | Run `make test-frontend` |
| Linter | `venv/bin/ruff check .` | 0 errors | 0 errors |

---

## 8. Notes on Known Limitations

- The JS test suite (`test_board_rendering.js`, `test_game_ui.js`) requires Node.js to run the native JS tests; the Python wrapper skips them if Node is absent.
- `council_service.py` has been removed; the diplomacy system is the only inter-player relationship system.
- `game_service.py` is primarily exercised via HTTP integration tests (not traced by coverage.py in the current test config); its lower coverage is expected.
- Use `make validate` to run both tests and lint in a single command.
