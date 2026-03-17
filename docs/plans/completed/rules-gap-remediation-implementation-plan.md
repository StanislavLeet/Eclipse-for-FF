# Eclipse: Second Dawn — Rules Gap Remediation: Completion Record

**Status:** COMPLETE
**Completed on branch:** `newexperiment`
**Commits:** Tasks 1–12 (see `git log --oneline` for individual task commits)

---

## What Was Done

The rules-gap-remediation execution plan closed all rule-accuracy gaps between the codebase and
the Eclipse: Second Dawn for the Galaxy rulebook. All 12 tasks have been implemented, tested,
and committed.

---

## Task Summary

| Task | Description | Status |
|------|-------------|--------|
| 1 | Refresh Rules Audit and Canonical Domain Documentation | DONE |
| 2 | Normalize Player Identity and Remove Active Species Runtime State | DONE |
| 3 | Remove Legacy Species Selection from Lobby and Start Flow | DONE |
| 4 | Correct Action Economy, Pass State, and Reaction Handling | DONE |
| 5 | Rebuild Economy and Upkeep Around the Canonical Player Board Model | DONE |
| 6 | Correct Research Cost Floors and Rare Technology Handling | DONE |
| 7 | Remove Species Fallback from Blueprint and Starting Ship Logic | DONE |
| 8 | Re-derive Discovery and Reputation Reward Flow | DONE |
| 9 | Harden Multi-Player Combat Ordering and Post-Combat Resolution | DONE |
| 10 | Remove Remaining Council Residue and Canonicalize Diplomacy | DONE |
| 11 | Canonicalize Final Scoring and Implement Faction Bonus Rules | DONE |
| 12 | Full Playthrough Verification and Handoff Documentation | DONE |

---

## Completion Conditions Met

- One canonical player identity model based on factions only (`faction_id`, no `species` fallback)
- One canonical diplomacy model with no Council residue in active code paths
- One canonical action/economy/combat/scoring model shared by code, tests, API, and docs
- No active legacy fallback paths that can be reached through runtime behavior
- Full test suite: 1504 passing, 2 skipped, 0 failures
- Linter: 0 ruff errors

---

## Canonical Runtime Model

After remediation, the canonical runtime model is:

**Player identity:** `Player.faction_id` (string referencing `app/data/factions.py`)

**Action economy:** Seven primary actions: Explore, Influence, Research, Upgrade, Build, Move, Pass.
No standalone Colonize action. Colonization is a consequence of Explore/Influence.

**Economy:** `PlayerResources` for supply; `PlanetPopulation` for placed cubes; faction starting
values from `FACTION_DATA`; no `SPECIES_DATA` fallbacks.

**Combat:** Initiative order, missiles before cannons, reputation tiles replace direct VP kills.
Diplomatically allied players are skipped. Multi-player ordering: each distinct pair fights once
per sector.

**Scoring:** Sector VP + Reputation tiles + VP discovery tiles + Structures + Tech VP +
Faction bonus VP + Diplomacy VP − Traitor penalty. Tiebreaker: most money.

**Diplomacy:** Bilateral ambassador exchange (pending → active → broken). Breaking sets traitor.
No Galactic Council.

---

## Key Source Files

| Area | File |
|------|------|
| Faction data | `app/data/factions.py` |
| Technology data | `app/data/technologies.py` |
| Ship parts | `app/data/ship_parts.py` |
| Victory service | `app/services/victory_service.py` |
| Diplomacy service | `app/services/diplomacy_service.py` |
| Turn engine | `app/services/turn_engine.py` |
| Combat service | `app/services/combat_service.py` |
| Discovery service | `app/services/discovery_service.py` |
| Rules gap analysis | `docs/rules/rules-gap-analysis.md` |
| Domain model | `docs/rules/domain-model.md` |
| Full-game checklist | `docs/test-playbooks/full-game-checklist.md` |

---

## Validation Commands

```bash
# Full validation gate (lint + all tests)
make validate

# Test subsets
make test-rules          # rules-accurate service tests
make test-rules-cov      # rules coverage report
make test-unit           # pure unit tests

# Individual areas
venv/bin/pytest tests/rules/test_scoring.py -v
venv/bin/pytest tests/rules/test_diplomacy.py -v
venv/bin/pytest tests/rules/test_combat_phase.py -v
```
