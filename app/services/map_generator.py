"""
Galaxy map generation for Eclipse: Second Dawn.

Uses axial coordinate system (pointy-top hexagons):
  Direction 0: (q+1, r  ) - East
  Direction 1: (q+1, r-1) - North-East
  Direction 2: (q,   r-1) - North-West
  Direction 3: (q-1, r  ) - West
  Direction 4: (q-1, r+1) - South-West
  Direction 5: (q,   r+1) - South-East

Opposite of direction d is (d + 3) % 6.
"""

import random
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.data.setup_rules import (
    HOMEWORLD_POSITIONS,
    OPTIONAL_MODULES,
    SETUP_CONFIGS,
    STARTING_SECTOR_POSITIONS,
)
from app.data.system_tiles import (
    ALL_TILES,
    GALACTIC_CENTER,
    GUARDIAN_SECTOR,
    HOMEWORLD_TILES,
    INNER_RING_TILES,
    OUTER_RING_TILES,
    STARTING_SECTOR_TILES,
    SystemTile,
)
from app.data.npc_blueprints import NPC_BLUEPRINTS
from app.models.hex_tile import HexTile, TileType
from app.models.player import Player
from app.models.sector_token import SectorToken
from app.models.ship import Ship
from app.models.system import System

# Axial direction vectors for pointy-top hexagons
DIRECTIONS = [(1, 0), (1, -1), (0, -1), (-1, 0), (-1, 1), (0, 1)]


def hex_ring(center_q: int, center_r: int, radius: int) -> list[tuple[int, int]]:
    """Return all axial coordinates on ring `radius` around (center_q, center_r).

    Uses the standard algorithm: start at center + radius*dir[4], then walk
    in each of the 6 primary directions for `radius` steps.
    """
    if radius == 0:
        return [(center_q, center_r)]
    results: list[tuple[int, int]] = []
    dq, dr = DIRECTIONS[4]
    q = center_q + dq * radius
    r = center_r + dr * radius
    for i in range(6):
        for _ in range(radius):
            results.append((q, r))
            dq2, dr2 = DIRECTIONS[i]
            q += dq2
            r += dr2
    return results


def effective_wormholes(template: SystemTile, rotation: int) -> set[int]:
    """Return the set of wormhole directions after applying `rotation` steps."""
    return {(w + rotation) % 6 for w in template.wormholes}


def tiles_share_wormhole(
    template_a: SystemTile,
    rotation_a: int,
    template_b: SystemTile,
    rotation_b: int,
    direction_a_to_b: int,
) -> bool:
    """Return True if tile A (in direction `direction_a_to_b`) and tile B have aligned wormholes.

    Both tiles must have wormholes facing each other: A must have a wormhole in
    direction_a_to_b and B must have a wormhole in (direction_a_to_b + 3) % 6.
    """
    dir_b_to_a = (direction_a_to_b + 3) % 6
    wh_a = effective_wormholes(template_a, rotation_a)
    wh_b = effective_wormholes(template_b, rotation_b)
    return direction_a_to_b in wh_a and dir_b_to_a in wh_b


def validate_placement_wormholes(
    new_tile: HexTile,
    new_template: SystemTile,
    placed: dict[tuple[int, int], tuple[HexTile, SystemTile]],
) -> list[str]:
    """Validate that a newly placed tile has correct wormhole alignment with its neighbours.

    Returns a list of error strings (empty means valid).

    A placement error occurs when:
    - The new tile has a wormhole facing a neighbour that has NO matching wormhole back.
    - A neighbour has a wormhole facing the new tile but the new tile has no matching wormhole.

    Unexplored neighbours (not in `placed`) are skipped — alignment is only
    enforced between explored tiles.
    """
    errors: list[str] = []
    new_wh = effective_wormholes(new_template, new_tile.rotation)

    for direction, (dq, dr) in enumerate(DIRECTIONS):
        nb_pos = (new_tile.q + dq, new_tile.r + dr)
        if nb_pos not in placed:
            continue

        nb_tile, nb_template = placed[nb_pos]
        nb_wh = effective_wormholes(nb_template, nb_tile.rotation)
        opposite = (direction + 3) % 6

        # New tile has wormhole toward neighbour but neighbour doesn't face back
        if direction in new_wh and opposite not in nb_wh:
            errors.append(
                f"Tile {new_template.tile_id} at ({new_tile.q},{new_tile.r}) has "
                f"wormhole in direction {direction} but neighbour {nb_template.tile_id} "
                f"at {nb_pos} has no matching wormhole in direction {opposite}."
            )

        # Neighbour has wormhole toward new tile but new tile doesn't face back
        if opposite in nb_wh and direction not in new_wh:
            errors.append(
                f"Neighbour {nb_template.tile_id} at {nb_pos} has wormhole in "
                f"direction {opposite} toward ({new_tile.q},{new_tile.r}) but "
                f"tile {new_template.tile_id} has no matching wormhole in direction {direction}."
            )

    return errors


def _faction_key(player: Player) -> str:
    """Return the faction/species key to use for tile lookups.

    Prefers faction_id (rules-accurate, Task 4+) and falls back to the legacy
    species enum value so existing data continues to work.
    """
    if player.faction_id:
        return player.faction_id
    if player.species is not None:
        return player.species.value
    raise ValueError(
        f"Player {player.id} has neither faction_id nor species set; "
        "cannot assign homeworld/starting-sector tiles."
    )


def _make_system(tile: HexTile, template: SystemTile, rotation: int) -> System:
    """Create a System record for an explored tile."""
    eff_wh = sorted(effective_wormholes(template, rotation))
    return System(
        hex_tile_id=tile.id,
        name=template.name,
        planets=[{"type": p.type, "advanced": p.advanced} for p in template.planets],
        wormholes=eff_wh,
        ancient_ships_count=template.ancient_ships_count,
    )



async def generate_map(
    db: AsyncSession,
    game_id: int,
    players: list[Player],
    rules_modules: list[str] | None = None,
) -> list[HexTile]:
    """Generate and persist a rules-accurate galaxy map for `game_id`.

    Layout (rules-accurate per setup_rules.SETUP_CONFIGS):
    - (0,0): Galactic Center (pre-explored, GCDS token)
    - Ring 3 corners (player positions): homeworld tiles (pre-explored, one per player)
    - Ring 2 spoke positions (player positions): starting sectors (pre-explored, per player)
    - Ring 3 corners (guardian positions): guardian sectors (pre-explored, guardian token)
      — skipped for 6-player games (all corners occupied by players)
    - Ring 1 (6 positions): shuffled inner tiles (unexplored, face-down)
    - Ring 2 (remaining non-player positions): shuffled inner/outer tiles (unexplored)
    - Ring 3 (remaining non-player/guardian positions for 5-6p): shuffled outer tiles

    Args:
        db: AsyncSession for database writes.
        game_id: ID of the game to generate the map for.
        players: List of Player objects (must have faction_id or species set).
        rules_modules: List of optional module IDs enabled for this game
            (e.g., ["hyperlanes", "hyperportals"]).  Pass None or [] for base game.

    Returns:
        List of all HexTile objects created for the game.
    """
    n_players = len(players)
    if n_players not in SETUP_CONFIGS:
        raise ValueError(
            f"Unsupported player count: {n_players}. "
            f"Must be one of {sorted(SETUP_CONFIGS.keys())}."
        )

    config = SETUP_CONFIGS[n_players]
    modules = list(rules_modules or [])

    # Validate that any specified modules are recognised
    for mod in modules:
        if mod not in OPTIONAL_MODULES:
            raise ValueError(f"Unknown rules module: {mod!r}")

    placed: dict[tuple[int, int], HexTile] = {}
    # Parallel dict: position -> (HexTile, SystemTile) for wormhole validation
    placed_with_template: dict[tuple[int, int], tuple[HexTile, SystemTile]] = {}

    # ---- Galactic Center ----
    gc_tile = HexTile(
        game_id=game_id,
        q=0,
        r=0,
        tile_type=TileType.galactic_center,
        tile_template_id=GALACTIC_CENTER.tile_id,
        rotation=0,
        is_explored=True,
        owner_player_id=None,
    )
    db.add(gc_tile)
    placed[(0, 0)] = gc_tile
    await db.flush()

    gc_system = _make_system(gc_tile, GALACTIC_CENTER, 0)
    db.add(gc_system)

    # GCDS token at Galactic Center (for frontend rendering)
    db.add(SectorToken(
        game_id=game_id,
        hex_tile_id=gc_tile.id,
        token_type="gcds",
        ship_count=1,
        is_alive=True,
    ))
    # GCDS Ship row — required for find_contested_hex_ids to trigger combat
    db.add(Ship(
        game_id=game_id,
        player_id=None,
        ship_type="gcds",
        npc_type="gcds",
        hex_tile_id=gc_tile.id,
        hp_remaining=NPC_BLUEPRINTS["gcds"].base_hull,
        is_ancient=True,
    ))
    placed_with_template[(0, 0)] = (gc_tile, GALACTIC_CENTER)

    # ---- Homeworld and starting sector tiles (one per player) ----
    sorted_players = sorted(
        players,
        key=lambda p: p.turn_order if p.turn_order is not None else 0,
    )

    player_tiles: list[HexTile] = []

    for turn_idx, player in enumerate(sorted_players):
        spoke_idx = config.player_position_indices[turn_idx]
        faction_key = _faction_key(player)

        hw_template = HOMEWORLD_TILES.get(faction_key)
        ss_template = STARTING_SECTOR_TILES.get(faction_key)
        if hw_template is None:
            raise ValueError(
                f"No homeworld tile found for faction {faction_key!r}. "
                "Check that HOMEWORLD_TILES in system_tiles.py includes this faction."
            )
        if ss_template is None:
            raise ValueError(
                f"No starting-sector tile found for faction {faction_key!r}. "
                "Check that STARTING_SECTOR_TILES in system_tiles.py includes this faction."
            )

        hw_pos = HOMEWORLD_POSITIONS[spoke_idx]
        ss_pos = STARTING_SECTOR_POSITIONS[spoke_idx]

        # Rotation: the default homeworld wormhole faces direction 3 (West / inward
        # toward center for spoke 0).  Rotating by spoke_idx shifts it to face the
        # inward direction for that spoke.
        hw_rotation = spoke_idx
        ss_rotation = spoke_idx

        hw_tile = HexTile(
            game_id=game_id,
            q=hw_pos.q,
            r=hw_pos.r,
            tile_type=TileType.homeworld,
            tile_template_id=hw_template.tile_id,
            rotation=hw_rotation,
            is_explored=True,
            owner_player_id=player.id,
        )
        db.add(hw_tile)
        placed[hw_pos] = hw_tile
        player_tiles.append(hw_tile)

        ss_tile = HexTile(
            game_id=game_id,
            q=ss_pos.q,
            r=ss_pos.r,
            tile_type=TileType.starting_sector,
            tile_template_id=ss_template.tile_id,
            rotation=ss_rotation,
            is_explored=True,
            owner_player_id=player.id,
        )
        db.add(ss_tile)
        placed[ss_pos] = ss_tile
        player_tiles.append(ss_tile)

    await db.flush()

    # Create System records for all pre-explored player tiles
    for tile in player_tiles:
        template = ALL_TILES[tile.tile_template_id]
        sys_rec = _make_system(tile, template, tile.rotation)
        db.add(sys_rec)
        placed_with_template[(tile.q, tile.r)] = (tile, template)

    # ---- Guardian sectors (unused homeworld positions in sub-6-player games) ----
    guardian_tiles: list[HexTile] = []
    for guardian_pos_idx in config.guardian_position_indices:
        gpos = HOMEWORLD_POSITIONS[guardian_pos_idx]
        if gpos in placed:
            continue  # Sanity guard; shouldn't happen

        # Rotate so the inward wormhole faces toward the GC
        g_rotation = guardian_pos_idx

        guardian_tile = HexTile(
            game_id=game_id,
            q=gpos.q,
            r=gpos.r,
            tile_type=TileType.homeworld,
            tile_template_id=GUARDIAN_SECTOR.tile_id,
            rotation=g_rotation,
            is_explored=True,
            owner_player_id=None,
        )
        db.add(guardian_tile)
        placed[gpos] = guardian_tile
        guardian_tiles.append(guardian_tile)

    await db.flush()

    for g_tile in guardian_tiles:
        db.add(_make_system(g_tile, GUARDIAN_SECTOR, g_tile.rotation))
        placed_with_template[(g_tile.q, g_tile.r)] = (g_tile, GUARDIAN_SECTOR)
        # Guardian token — for frontend rendering
        db.add(SectorToken(
            game_id=game_id,
            hex_tile_id=g_tile.id,
            token_type="guardian",
            ship_count=1,
            is_alive=True,
        ))
        # Guardian Ship row — required for find_contested_hex_ids to trigger combat
        db.add(Ship(
            game_id=game_id,
            player_id=None,
            ship_type="guardian",
            npc_type="guardian",
            hex_tile_id=g_tile.id,
            hp_remaining=NPC_BLUEPRINTS["guardian"].base_hull,
            is_ancient=True,
        ))

    # ---- Build tile pools ----
    inner_pool = list(INNER_RING_TILES)
    outer_pool = list(OUTER_RING_TILES)
    random.shuffle(inner_pool)
    random.shuffle(outer_pool)
    inner_idx = 0
    outer_idx = 0

    # ---- Ring 1: inner tiles ----
    ring1_positions = hex_ring(0, 0, 1)
    for pos in ring1_positions:
        if pos in placed:
            continue
        template = inner_pool[inner_idx % len(inner_pool)]
        inner_idx += 1
        tile = HexTile(
            game_id=game_id,
            q=pos[0],
            r=pos[1],
            tile_type=TileType.inner,
            tile_template_id=template.tile_id,
            rotation=0,
            is_explored=False,
        )
        db.add(tile)
        placed[pos] = tile

    # ---- Ring 2: remaining positions get outer tiles ----
    ring2_positions = hex_ring(0, 0, 2)
    for pos in ring2_positions:
        if pos in placed:
            continue
        template = outer_pool[outer_idx % len(outer_pool)]
        outer_idx += 1
        tile = HexTile(
            game_id=game_id,
            q=pos[0],
            r=pos[1],
            tile_type=TileType.outer,
            tile_template_id=template.tile_id,
            rotation=0,
            is_explored=False,
        )
        db.add(tile)
        placed[pos] = tile

    # ---- Ring 3: extra outer tiles for 5-6 player games ----
    if n_players >= 5:
        ring3_positions = hex_ring(0, 0, 3)
        for pos in ring3_positions:
            if pos in placed:
                continue
            template = outer_pool[outer_idx % len(outer_pool)]
            outer_idx += 1
            tile = HexTile(
                game_id=game_id,
                q=pos[0],
                r=pos[1],
                tile_type=TileType.outer,
                tile_template_id=template.tile_id,
                rotation=0,
                is_explored=False,
            )
            db.add(tile)
            placed[pos] = tile

    await db.flush()

    # ---- Create SectorToken records for Ancient defenders on unexplored tiles ----
    # We create tokens for all tiles whose template has ancient_ships_count > 0.
    for pos, tile in placed.items():
        template = ALL_TILES.get(tile.tile_template_id)
        if template is None:
            continue
        if template.ancient_ships_count > 0 and template.neutral_defender == "ancient":
            db.add(SectorToken(
                game_id=game_id,
                hex_tile_id=tile.id,
                token_type="ancient",
                ship_count=template.ancient_ships_count,
                is_alive=True,
            ))

    await db.flush()
    return list(placed.values())


async def get_map_tiles(db: AsyncSession, game_id: int) -> list[HexTile]:
    """Fetch all HexTile records for a game."""
    from sqlalchemy import select

    result = await db.execute(select(HexTile).where(HexTile.game_id == game_id))
    return list(result.scalars().all())


async def get_system_for_tile(db: AsyncSession, hex_tile_id: int) -> System | None:
    """Fetch the System record for a given hex tile."""
    from sqlalchemy import select

    result = await db.execute(select(System).where(System.hex_tile_id == hex_tile_id))
    return result.scalar_one_or_none()


async def get_sector_tokens(db: AsyncSession, game_id: int) -> list[SectorToken]:
    """Fetch all SectorToken records for a game."""
    from sqlalchemy import select

    result = await db.execute(
        select(SectorToken).where(SectorToken.game_id == game_id)
    )
    return list(result.scalars().all())


async def build_map_representation(
    db: AsyncSession,
    game_id: int,
) -> dict[str, Any]:
    """Build a complete map representation for frontend rendering and rules validation.

    Returns a dict with:
      tiles: list of tile descriptors (position, type, exploration state,
             template info, rotation, wormholes, owner, defender)
      sector_tokens: list of live NPC token descriptors
    """
    from sqlalchemy import select

    tiles_result = await db.execute(
        select(HexTile).where(HexTile.game_id == game_id)
    )
    hex_tiles = list(tiles_result.scalars().all())

    systems_result = await db.execute(
        select(System).join(HexTile, System.hex_tile_id == HexTile.id).where(
            HexTile.game_id == game_id
        )
    )
    systems_by_tile: dict[int, System] = {
        s.hex_tile_id: s for s in systems_result.scalars().all()
    }

    tokens_result = await db.execute(
        select(SectorToken).where(SectorToken.game_id == game_id)
    )
    tokens_by_tile: dict[int, list[SectorToken]] = {}
    for tok in tokens_result.scalars().all():
        tokens_by_tile.setdefault(tok.hex_tile_id, []).append(tok)

    tiles_out = []
    for ht in hex_tiles:
        template = ALL_TILES.get(ht.tile_template_id) if ht.tile_template_id else None
        system = systems_by_tile.get(ht.id)
        tile_tokens = tokens_by_tile.get(ht.id, [])

        entry: dict[str, Any] = {
            "id": ht.id,
            "q": ht.q,
            "r": ht.r,
            "tile_type": ht.tile_type.value if ht.tile_type else None,
            "tile_template_id": ht.tile_template_id,
            "rotation": ht.rotation,
            "is_explored": ht.is_explored,
            "owner_player_id": ht.owner_player_id,
            # Template metadata (None for unexplored tiles, or always for explored ones)
            "name": template.name if template and ht.is_explored else None,
            "printed_vp": template.printed_vp if template else None,
            "special_flags": template.special_flags if template else [],
            # Effective wormhole directions (rotation applied)
            "wormholes": (
                sorted(effective_wormholes(template, ht.rotation))
                if template and ht.is_explored
                else []
            ),
            # Planets (only visible when explored)
            "planets": (
                [{"type": p.type, "advanced": p.advanced} for p in template.planets]
                if template and ht.is_explored
                else []
            ),
            # NPC tokens on this tile
            "defenders": [
                {
                    "token_type": t.token_type,
                    "ship_count": t.ship_count,
                    "is_alive": t.is_alive,
                }
                for t in tile_tokens
            ],
            # System record details (ancient count from system record for live tracking)
            "ancient_ships_count": system.ancient_ships_count if system else None,
        }
        tiles_out.append(entry)

    # Sector tokens summary
    all_tokens = [tok for toks in tokens_by_tile.values() for tok in toks]
    tokens_out = [
        {
            "id": t.id,
            "hex_tile_id": t.hex_tile_id,
            "token_type": t.token_type,
            "ship_count": t.ship_count,
            "is_alive": t.is_alive,
        }
        for t in all_tokens
    ]

    return {
        "game_id": game_id,
        "tiles": tiles_out,
        "sector_tokens": tokens_out,
    }
