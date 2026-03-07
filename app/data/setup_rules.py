"""Setup rules for Eclipse: Second Dawn for the Galaxy.

This module provides all the data needed to initialise a rules-accurate game:

  - Player-count-dependent tile draw counts (inner and outer ring pools)
  - Homeworld position indices and axial coordinate mappings
  - Guardian sector rules (which unused homeworld positions receive guardians)
  - Six-player special case (no guardian sectors)
  - Optional module configuration (Hyperlanes / Hyperportals)

Axial coordinate system
-----------------------
The galaxy uses a pointy-top hex grid with axial (q, r) coordinates.
  q increases East, r increases South-East.
  Distance between two hexes = max(|q1-q2|, |r1-r2|, |q1-q2+r1-r2|)

Homeworld corner positions (radius 3 from Galactic Center at origin 0,0):
  Index 0: ( 3,  0)  East
  Index 1: ( 3, -3)  North-East
  Index 2: ( 0, -3)  North-West
  Index 3: (-3,  0)  West
  Index 4: (-3,  3)  South-West
  Index 5: ( 0,  3)  South-East

Starting sectors are adjacent to homeworlds pointing toward the center.
  Homeworld at (q, r) -> Starting sector at (q*2//3, r*2//3) [one step inward]

Tile draw rules
---------------
Player count -> tiles drawn from each pool for map setup:
  2 players:  6 inner tiles,  0 outer tiles
  3 players:  9 inner tiles,  0 outer tiles
  4 players: 12 inner tiles,  4 outer tiles
  5 players: 14 inner tiles,  6 outer tiles
  6 players: 16 inner tiles,  8 outer tiles

Guardian rules
--------------
In games with fewer than 6 players, unused homeworld positions receive a
Guardian sector tile.  Guardians defend these positions with a Guardian NPC
ship (see npc_blueprints.py).  Defeating the Guardian rewards 2 reputation
tiles.  The Galactic Center is NEVER counted as a guardian position.

Six-player exception: all 6 homeworld positions are occupied; no guardians.

Optional modules
----------------
Hyperlanes and Hyperportals are optional rules modules that affect the sector
pool used during map generation.  They are disabled by default in the base game.
"""

from dataclasses import dataclass
from typing import NamedTuple


class AxialCoord(NamedTuple):
    """Axial coordinate (q, r) for a hex position."""
    q: int
    r: int


# ---------------------------------------------------------------------------
# Homeworld corner positions (radius-3 corners of the hex galaxy, 6 total)
# Index corresponds to player slot / position number (0-5 clockwise from East)
# ---------------------------------------------------------------------------

HOMEWORLD_POSITIONS: list[AxialCoord] = [
    AxialCoord( 3,  0),   # Index 0 - East
    AxialCoord( 3, -3),   # Index 1 - North-East
    AxialCoord( 0, -3),   # Index 2 - North-West
    AxialCoord(-3,  0),   # Index 3 - West
    AxialCoord(-3,  3),   # Index 4 - South-West
    AxialCoord( 0,  3),   # Index 5 - South-East
]

# Starting sectors are one hex inward from each homeworld corner.
# Derived directly from homeworld positions.
STARTING_SECTOR_POSITIONS: list[AxialCoord] = [
    AxialCoord( 2,  0),   # Index 0 - adjacent to East homeworld
    AxialCoord( 2, -2),   # Index 1 - adjacent to NE homeworld
    AxialCoord( 0, -2),   # Index 2 - adjacent to NW homeworld
    AxialCoord(-2,  0),   # Index 3 - adjacent to West homeworld
    AxialCoord(-2,  2),   # Index 4 - adjacent to SW homeworld
    AxialCoord( 0,  2),   # Index 5 - adjacent to SE homeworld
]


# ---------------------------------------------------------------------------
# Player-count setup configuration
# ---------------------------------------------------------------------------

@dataclass
class PlayerCountConfig:
    """All setup parameters for a given player count."""

    player_count: int
    # Number of tiles to draw from the inner ring pool (shuffled, random draw)
    inner_tiles_to_draw: int
    # Number of tiles to draw from the outer ring pool (shuffled, random draw)
    outer_tiles_to_draw: int
    # Homeworld position indices used by players (subset of 0-5)
    # Players are assigned these positions in the order they joined the lobby.
    player_position_indices: list[int]
    # Position indices NOT occupied by players → these receive Guardian sectors
    # (empty list for 6-player games)
    guardian_position_indices: list[int]
    # Maximum number of rounds before end-game scoring is triggered
    max_rounds: int = 9


SETUP_CONFIGS: dict[int, PlayerCountConfig] = {
    2: PlayerCountConfig(
        player_count=2,
        inner_tiles_to_draw=6,
        outer_tiles_to_draw=0,
        # Two players face each other across the galaxy
        player_position_indices=[0, 3],
        guardian_position_indices=[1, 2, 4, 5],
        max_rounds=9,
    ),
    3: PlayerCountConfig(
        player_count=3,
        inner_tiles_to_draw=9,
        outer_tiles_to_draw=0,
        # Three players spaced 120° apart
        player_position_indices=[0, 2, 4],
        guardian_position_indices=[1, 3, 5],
        max_rounds=9,
    ),
    4: PlayerCountConfig(
        player_count=4,
        inner_tiles_to_draw=12,
        outer_tiles_to_draw=4,
        # Four players on adjacent-pair positions
        player_position_indices=[0, 1, 3, 4],
        guardian_position_indices=[2, 5],
        max_rounds=9,
    ),
    5: PlayerCountConfig(
        player_count=5,
        inner_tiles_to_draw=14,
        outer_tiles_to_draw=6,
        # Five players fill all but one position
        player_position_indices=[0, 1, 2, 3, 4],
        guardian_position_indices=[5],
        max_rounds=9,
    ),
    6: PlayerCountConfig(
        player_count=6,
        inner_tiles_to_draw=16,
        outer_tiles_to_draw=8,
        # Six players: all positions occupied, no guardians
        player_position_indices=[0, 1, 2, 3, 4, 5],
        guardian_position_indices=[],
        max_rounds=9,
    ),
}

# Valid player counts for the base game
VALID_PLAYER_COUNTS: frozenset[int] = frozenset(SETUP_CONFIGS.keys())

# Inner ring pool size (all tiles available for draw)
INNER_RING_POOL_SIZE: int = 16
# Outer ring pool size (all tiles available for draw)
OUTER_RING_POOL_SIZE: int = 20


# ---------------------------------------------------------------------------
# Optional module configuration
# ---------------------------------------------------------------------------

@dataclass
class ModuleConfig:
    """Configuration for an optional rules module."""
    module_id: str
    name: str
    description: str
    # Whether this module is enabled by default
    enabled_by_default: bool = False


OPTIONAL_MODULES: dict[str, ModuleConfig] = {
    "hyperlanes": ModuleConfig(
        module_id="hyperlanes",
        name="Hyperlanes",
        description=(
            "Adds Hyperlane tiles to the sector pool. Hyperlane sectors provide "
            "wormhole-free connectivity between distant sectors, allowing ships to "
            "transit through them without needing matching wormholes."
        ),
        enabled_by_default=False,
    ),
    "hyperportals": ModuleConfig(
        module_id="hyperportals",
        name="Hyperportals",
        description=(
            "Adds Hyperportal tiles to the sector pool. Hyperportals allow instant "
            "travel between paired portal sectors, bypassing normal movement rules."
        ),
        enabled_by_default=False,
    ),
}


# ---------------------------------------------------------------------------
# Helper functions
# ---------------------------------------------------------------------------


def get_setup_config(player_count: int) -> PlayerCountConfig:
    """Return the PlayerCountConfig for *player_count*, or raise ValueError."""
    config = SETUP_CONFIGS.get(player_count)
    if config is None:
        raise ValueError(
            f"Invalid player count: {player_count}. "
            f"Must be one of {sorted(VALID_PLAYER_COUNTS)}."
        )
    return config


def get_guardian_positions(player_count: int) -> list[AxialCoord]:
    """Return the axial coordinates of positions that receive Guardian sectors
    for the given *player_count*.  Returns an empty list for 6-player games."""
    config = get_setup_config(player_count)
    return [HOMEWORLD_POSITIONS[i] for i in config.guardian_position_indices]


def get_player_positions(player_count: int) -> list[AxialCoord]:
    """Return the axial coordinates of homeworld positions for *player_count* players,
    in assignment order (first player gets index 0, second gets index 1, etc.)."""
    config = get_setup_config(player_count)
    return [HOMEWORLD_POSITIONS[i] for i in config.player_position_indices]


def has_guardian_sectors(player_count: int) -> bool:
    """Return True if the given player count results in guardian sectors on the board."""
    config = get_setup_config(player_count)
    return len(config.guardian_position_indices) > 0


def validate_tile_pool_sizes() -> list[str]:
    """Validate that each player-count config does not request more tiles than are
    available in the respective pools.  Returns a list of error messages (empty if valid)."""
    errors: list[str] = []
    for pc, cfg in SETUP_CONFIGS.items():
        if cfg.inner_tiles_to_draw > INNER_RING_POOL_SIZE:
            errors.append(
                f"{pc}-player: requests {cfg.inner_tiles_to_draw} inner tiles "
                f"but pool only has {INNER_RING_POOL_SIZE}"
            )
        if cfg.outer_tiles_to_draw > OUTER_RING_POOL_SIZE:
            errors.append(
                f"{pc}-player: requests {cfg.outer_tiles_to_draw} outer tiles "
                f"but pool only has {OUTER_RING_POOL_SIZE}"
            )
    return errors


def validate_player_positions() -> list[str]:
    """Validate that player + guardian position indices are mutually exclusive and
    together cover exactly the 6 available homeworld positions.
    Returns a list of error messages (empty if valid)."""
    errors: list[str] = []
    all_positions = set(range(6))
    for pc, cfg in SETUP_CONFIGS.items():
        player_set = set(cfg.player_position_indices)
        guardian_set = set(cfg.guardian_position_indices)
        overlap = player_set & guardian_set
        union = player_set | guardian_set
        if overlap:
            errors.append(
                f"{pc}-player: position indices {overlap} appear in both "
                "player_position_indices and guardian_position_indices"
            )
        if union != all_positions:
            errors.append(
                f"{pc}-player: player + guardian positions {sorted(union)} "
                f"do not cover all 6 positions {sorted(all_positions)}"
            )
        if len(cfg.player_position_indices) != pc:
            errors.append(
                f"{pc}-player: player_position_indices has "
                f"{len(cfg.player_position_indices)} entries, expected {pc}"
            )
    return errors
