"""Static definitions for Eclipse: Second Dawn reputation tiles.

Reputation tiles are drawn as rewards for combat victories:
  - Defeating Ancients or Guardians: draw 1 reputation tile per ship destroyed
  - Defeating another player's ships: draw reputation tiles as specified by the
    combat phase rules

At game end, each player reveals their reputation tiles and scores their VP values.
Reputation tiles are held face-down during the game (hidden from other players).

The base game includes 16 reputation tiles with values 1, 2, 3, and 4 VP
(four copies of each value). All 16 tiles form a shared face-down pile at the
start of each game.
"""

from dataclasses import dataclass


@dataclass
class ReputationTile:
    """A single reputation tile with its VP value."""

    reputation_id: str
    vp_value: int           # VP this tile scores at game end (1, 2, 3, or 4)
    name: str               # Display name


# ---------------------------------------------------------------------------
# Reputation tile catalog (16 tiles total: 4x1VP, 4x2VP, 4x3VP, 4x4VP)
# ---------------------------------------------------------------------------

REPUTATION_TILES: list[ReputationTile] = [
    # 1 VP tiles (4 copies)
    ReputationTile(reputation_id="rep_1_a", vp_value=1, name="Minor Victory"),
    ReputationTile(reputation_id="rep_1_b", vp_value=1, name="Minor Victory"),
    ReputationTile(reputation_id="rep_1_c", vp_value=1, name="Minor Victory"),
    ReputationTile(reputation_id="rep_1_d", vp_value=1, name="Minor Victory"),
    # 2 VP tiles (4 copies)
    ReputationTile(reputation_id="rep_2_a", vp_value=2, name="Combat Victory"),
    ReputationTile(reputation_id="rep_2_b", vp_value=2, name="Combat Victory"),
    ReputationTile(reputation_id="rep_2_c", vp_value=2, name="Combat Victory"),
    ReputationTile(reputation_id="rep_2_d", vp_value=2, name="Combat Victory"),
    # 3 VP tiles (4 copies)
    ReputationTile(reputation_id="rep_3_a", vp_value=3, name="Decisive Victory"),
    ReputationTile(reputation_id="rep_3_b", vp_value=3, name="Decisive Victory"),
    ReputationTile(reputation_id="rep_3_c", vp_value=3, name="Decisive Victory"),
    ReputationTile(reputation_id="rep_3_d", vp_value=3, name="Decisive Victory"),
    # 4 VP tiles (4 copies)
    ReputationTile(reputation_id="rep_4_a", vp_value=4, name="Glorious Victory"),
    ReputationTile(reputation_id="rep_4_b", vp_value=4, name="Glorious Victory"),
    ReputationTile(reputation_id="rep_4_c", vp_value=4, name="Glorious Victory"),
    ReputationTile(reputation_id="rep_4_d", vp_value=4, name="Glorious Victory"),
]

# Lookup by reputation_id
REPUTATION_TILE_LOOKUP: dict[str, ReputationTile] = {
    t.reputation_id: t for t in REPUTATION_TILES
}

# Total deck VP for validation / informational purposes
TOTAL_REPUTATION_VP: int = sum(t.vp_value for t in REPUTATION_TILES)

# Valid VP values for reputation tiles
VALID_VP_VALUES: frozenset[int] = frozenset({1, 2, 3, 4})


def get_reputation_tile(reputation_id: str) -> ReputationTile:
    """Return a ReputationTile by ID, or raise KeyError."""
    tile = REPUTATION_TILE_LOOKUP.get(reputation_id)
    if tile is None:
        raise KeyError(f"Unknown reputation tile: '{reputation_id}'")
    return tile


def list_reputation_tiles() -> list[ReputationTile]:
    """Return all reputation tile definitions."""
    return list(REPUTATION_TILES)
