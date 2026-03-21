"""Discovery and Reputation tile service for Eclipse: Second Dawn.

Handles:
- Discovery tile deck management: initialization, draw, effect application,
  resolution tracking.
- Reputation tile deck management: initialization, combat award, VP counting.
- Privacy rules: reputation tiles are hidden from other players until game end.

Discovery tile resolution vocabulary:
  "money"           -> immediately add resources; tile marked resolved
  "science"         -> immediately add resources; tile marked resolved
  "materials"       -> immediately add resources; tile marked resolved
  "ancient_cruiser" -> place a derelict Cruiser owned by the player; tile resolved
  "orbital"         -> place an Orbital HexStructure on the current hex (if owned)
  "graviton_source" -> store the part ID for later blueprint installation; NOT resolved
  "rare_technology" -> grant one free rare-tech research; NOT resolved until selected
  "empty"           -> no effect; tile immediately resolved

Reputation tiles:
  - 16 total per game: four each of 1 VP, 2 VP, 3 VP, 4 VP.
  - Shuffled at game start; held face-down by winning players.
  - Revealed only at end-game scoring.
  - Private API: own tiles show VP values; other players see count only.
"""

from __future__ import annotations

import random
from typing import Any

import logging

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.data.discovery_tiles import DISCOVERY_TILE_TEMPLATES, get_discovery_tile
from app.data.reputation_tiles import REPUTATION_TILES, get_reputation_tile
from app.models.discovery_tile import DiscoveryTile
from app.models.player_resources import PlayerResources
from app.models.reputation_tile import GameReputationTile
from app.models.ship import Ship

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Discovery deck helpers
# ---------------------------------------------------------------------------

async def initialize_discovery_deck(db: AsyncSession, game_id: int) -> list[DiscoveryTile]:
    """Create a shuffled discovery deck for a game.

    One DiscoveryTile row per template, with a random draw_order assigned.
    Should be called from game_service.start_game.
    """
    templates = list(DISCOVERY_TILE_TEMPLATES)
    random.shuffle(templates)

    tiles: list[DiscoveryTile] = []
    for order, template in enumerate(templates):
        tile = DiscoveryTile(
            game_id=game_id,
            discovery_template_id=template.discovery_id,
            draw_order=order,
            is_drawn=False,
            is_resolved=False,
        )
        db.add(tile)
        tiles.append(tile)

    await db.flush()
    return tiles


async def draw_discovery_tile(
    db: AsyncSession,
    game_id: int,
    player_id: int,
    hex_tile_id: int,
) -> DiscoveryTile | None:
    """Draw the next undrawn discovery tile from the deck.

    Returns the DiscoveryTile row (with template ID filled in), or None if
    the deck is exhausted.
    """
    result = await db.execute(
        select(DiscoveryTile)
        .where(
            DiscoveryTile.game_id == game_id,
            DiscoveryTile.is_drawn == False,  # noqa: E712
        )
        .order_by(DiscoveryTile.draw_order)
        .limit(1)
    )
    tile = result.scalar_one_or_none()
    if tile is None:
        return None  # deck exhausted

    tile.is_drawn = True
    tile.drawn_by_player_id = player_id
    tile.hex_tile_id = hex_tile_id
    await db.flush()
    return tile


async def apply_discovery_effect(
    db: AsyncSession,
    player_id: int,
    discovery_tile: DiscoveryTile,
    game_id: int,
) -> dict[str, Any]:
    """Apply the effect of a drawn discovery tile to the player.

    Marks the tile as resolved (or pending for deferred effects).
    Returns a dict describing what happened.
    """
    template = get_discovery_tile(discovery_tile.discovery_template_id)

    effect_summary: dict[str, Any] = {
        "discovery_id": template.discovery_id,
        "name": template.name,
        "effect_type": template.effect_type,
        "effect_value": template.effect_value,
    }

    resolved = True  # most effects are applied immediately

    if template.effect_type in ("money", "science", "materials"):
        res_result = await db.execute(
            select(PlayerResources).where(PlayerResources.player_id == player_id)
        )
        resources = res_result.scalar_one_or_none()
        if resources is not None:
            setattr(resources, template.effect_type, getattr(resources, template.effect_type) + template.effect_value)
            await db.flush()

    elif template.effect_type == "orbital":
        # Place an Orbital HexStructure if the player already owns the sector.
        # If the player does not yet own it, the orbital is skipped (they must
        # claim the sector first via INFLUENCE then build orbitals separately).
        hex_tile_id = discovery_tile.hex_tile_id
        if hex_tile_id is not None:
            from app.services.colony_service import place_orbital_from_discovery
            structure = await place_orbital_from_discovery(db, player_id, hex_tile_id)
            if structure is not None:
                effect_summary["orbital_placed"] = True
                # VP is scored via the HexStructure row in calculate_structure_vp;
                # do not also set vp_awarded or the orbital would be double-counted.
            else:
                effect_summary["orbital_placed"] = False
                effect_summary["note"] = (
                    "Player does not control this sector; orbital not placed"
                )
        # Mark resolved regardless — the opportunity to place was either taken or missed
        resolved = True

    elif template.effect_type == "ancient_cruiser":
        # Place a derelict Cruiser owned by the player on the explored hex.
        hex_tile_id = discovery_tile.hex_tile_id
        if hex_tile_id is not None:
            cruiser = Ship(
                game_id=game_id,
                player_id=player_id,
                ship_type="cruiser",
                hex_tile_id=hex_tile_id,
                hp_remaining=1,
                is_ancient=False,
            )
            db.add(cruiser)
            await db.flush()
            effect_summary["ship_placed"] = True

    elif template.effect_type == "graviton_source":
        # Ancient ship part — stored pending installation in any blueprint slot.
        # Not resolved until the player chooses a ship to upgrade.
        discovery_tile.resolution_stored_part_id = "graviton_source"
        resolved = False
        effect_summary["stored_part_id"] = "graviton_source"

    elif template.effect_type == "rare_technology":
        # Player may research one rare technology for free.
        # Not resolved until the player selects and claims the rare tech.
        resolved = False
        effect_summary["pending_rare_tech"] = True

    # "empty" — no effect; falls through, resolved = True

    discovery_tile.is_resolved = resolved
    discovery_tile.resolution_effect = template.effect_type
    await db.flush()

    return effect_summary


async def get_player_discovery_tiles(
    db: AsyncSession,
    game_id: int,
    player_id: int,
) -> list[dict[str, Any]]:
    """Return all drawn discovery tiles for a player.

    Discovery tiles are public knowledge once drawn (the effect type is known
    to all, though deferred effects like graviton_source remain visible).
    """
    result = await db.execute(
        select(DiscoveryTile).where(
            DiscoveryTile.game_id == game_id,
            DiscoveryTile.drawn_by_player_id == player_id,
            DiscoveryTile.is_drawn == True,  # noqa: E712
        )
    )
    tiles = list(result.scalars().all())

    output = []
    for tile in tiles:
        try:
            template = get_discovery_tile(tile.discovery_template_id)
        except KeyError:
            continue
        output.append({
            "id": tile.id,
            "discovery_template_id": tile.discovery_template_id,
            "name": template.name,
            "effect_type": template.effect_type,
            "effect_value": template.effect_value,
            "vp_value": template.vp_value,
            "is_resolved": tile.is_resolved,
            "resolution_effect": tile.resolution_effect,
            "vp_awarded": tile.vp_awarded,
            "stored_part_id": tile.resolution_stored_part_id,
            "hex_tile_id": tile.hex_tile_id,
        })
    return output


async def count_remaining_discovery_tiles(db: AsyncSession, game_id: int) -> int:
    """Return the number of undrawn discovery tiles remaining in the deck."""
    result = await db.execute(
        select(func.count()).select_from(DiscoveryTile).where(
            DiscoveryTile.game_id == game_id,
            DiscoveryTile.is_drawn == False,  # noqa: E712
        )
    )
    return result.scalar() or 0


async def get_unresolved_discovery_tiles(
    db: AsyncSession,
    game_id: int,
    player_id: int,
) -> list[dict[str, Any]]:
    """Return drawn but unresolved (pending) discovery tiles for a player.

    Deferred effects — graviton_source and rare_technology — are not resolved
    until the player takes the follow-up action (blueprint installation or rare
    tech selection).  This function surfaces them so the frontend can prompt
    the player for the required action.

    Private to the owning player: effect details are only shown to the player
    who holds the tile.
    """
    result = await db.execute(
        select(DiscoveryTile).where(
            DiscoveryTile.game_id == game_id,
            DiscoveryTile.drawn_by_player_id == player_id,
            DiscoveryTile.is_drawn == True,  # noqa: E712
            DiscoveryTile.is_resolved == False,  # noqa: E712
        )
    )
    tiles = list(result.scalars().all())

    output = []
    for tile in tiles:
        try:
            template = get_discovery_tile(tile.discovery_template_id)
        except KeyError:
            logger.warning(
                "Unknown discovery_template_id %r on tile %d — skipping unresolved tile",
                tile.discovery_template_id,
                tile.id,
            )
            continue
        output.append({
            "id": tile.id,
            "discovery_template_id": tile.discovery_template_id,
            "name": template.name,
            "effect_type": template.effect_type,
            "stored_part_id": tile.resolution_stored_part_id,
            "hex_tile_id": tile.hex_tile_id,
        })
    return output


# ---------------------------------------------------------------------------
# Reputation deck helpers
# ---------------------------------------------------------------------------

async def initialize_reputation_deck(
    db: AsyncSession, game_id: int
) -> list[GameReputationTile]:
    """Create a shuffled reputation tile deck for a game.

    16 tiles total: four each of 1 VP, 2 VP, 3 VP, 4 VP.
    Should be called from game_service.start_game alongside initialize_discovery_deck.
    """
    templates = list(REPUTATION_TILES)
    random.shuffle(templates)

    tiles: list[GameReputationTile] = []
    for order, template in enumerate(templates):
        tile = GameReputationTile(
            game_id=game_id,
            reputation_template_id=template.reputation_id,
            draw_order=order,
            is_drawn=False,
        )
        db.add(tile)
        tiles.append(tile)

    await db.flush()
    return tiles


async def draw_reputation_tiles(
    db: AsyncSession,
    game_id: int,
    player_id: int,
    count: int,
) -> list[GameReputationTile]:
    """Draw up to count reputation tiles from the shared deck and award to player.

    Called when a player wins a combat and earns reputation rewards.
    Returns the list of tiles awarded (may be fewer if the deck is depleted).
    Draws the tiles with the lowest draw_order first (face-down stack).
    """
    if count <= 0:
        return []

    result = await db.execute(
        select(GameReputationTile)
        .where(
            GameReputationTile.game_id == game_id,
            GameReputationTile.is_drawn == False,  # noqa: E712
        )
        .order_by(GameReputationTile.draw_order)
        .limit(count)
    )
    tiles = list(result.scalars().all())

    for tile in tiles:
        tile.is_drawn = True
        tile.awarded_to_player_id = player_id

    if tiles:
        await db.flush()

    return tiles


async def get_player_reputation_summary(
    db: AsyncSession,
    game_id: int,
    player_id: int,
    requesting_player_id: int,
) -> dict[str, Any]:
    """Return reputation tile summary for a player with privacy enforcement.

    Privacy rules:
    - If requesting_player_id == player_id: reveal all tile VP values.
    - Otherwise: show tile count only (tiles are face-down until game end).
    """
    result = await db.execute(
        select(GameReputationTile).where(
            GameReputationTile.game_id == game_id,
            GameReputationTile.awarded_to_player_id == player_id,
        )
    )
    tiles = list(result.scalars().all())
    total_count = len(tiles)

    if requesting_player_id == player_id:
        # Own tiles: reveal VP values
        tile_details: list[dict[str, Any]] = []
        total_vp = 0
        for tile in tiles:
            try:
                template = get_reputation_tile(tile.reputation_template_id)
                tile_details.append({
                    "id": tile.id,
                    "reputation_template_id": tile.reputation_template_id,
                    "vp_value": template.vp_value,
                    "name": template.name,
                })
                total_vp += template.vp_value
            except KeyError:
                continue
        return {
            "player_id": player_id,
            "tile_count": total_count,
            "total_vp": total_vp,
            "tiles": tile_details,
            "is_own_tiles": True,
        }
    else:
        # Other player's tiles: hidden (face-down)
        return {
            "player_id": player_id,
            "tile_count": total_count,
            "total_vp": None,   # hidden
            "tiles": None,      # hidden
            "is_own_tiles": False,
        }


async def count_remaining_reputation_tiles(db: AsyncSession, game_id: int) -> int:
    """Return the number of undrawn reputation tiles remaining."""
    result = await db.execute(
        select(func.count()).select_from(GameReputationTile).where(
            GameReputationTile.game_id == game_id,
            GameReputationTile.is_drawn == False,  # noqa: E712
        )
    )
    return result.scalar() or 0


async def get_reputation_vp_total(
    db: AsyncSession,
    game_id: int,
    player_id: int,
) -> int:
    """Return total VP from reputation tiles held by a player.

    Used by victory_service for end-game scoring.
    """
    result = await db.execute(
        select(GameReputationTile).where(
            GameReputationTile.game_id == game_id,
            GameReputationTile.awarded_to_player_id == player_id,
        )
    )
    tiles = list(result.scalars().all())

    total_vp = 0
    for tile in tiles:
        try:
            template = get_reputation_tile(tile.reputation_template_id)
            total_vp += template.vp_value
        except KeyError:
            continue

    return total_vp
