"""Victory service for Eclipse: Second Dawn.

Rules-accurate VP sources (all calculated at game end):
  - sector_vp       : printed VP on each tile template owned at game end
  - reputation_vp   : VP from reputation tiles awarded during combat
  - discovery_vp    : VP from resolved VP-bearing discovery tiles (orbital, etc.)
  - structure_vp    : orbital = 1 VP, monolith = 2 VP (HexStructure table)
  - tech_vp         : technologies with effect_type="vp" and trigger="game_end"
  - diplomacy_vp    : 1 VP per active diplomatic relation held at game end
  - traitor_penalty : VP deducted for holding the traitor token (0 in base rules)

Tiebreaker: most money (from PlayerResources) wins ties.

Removed:
  - Direct VP for ship kills (replaced by reputation tile draws in combat)
  - Flat 1-VP-per-controlled-system (replaced by printed sector VP)
  - Ongoing vp_count accumulation as a scoring source
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.data.reputation_tiles import get_reputation_tile
from app.data.system_tiles import get_tile
from app.data.technologies import get_technology
from app.models.discovery_tile import DiscoveryTile
from app.models.game import Game, GameStatus
from app.models.hex_structure import HexStructure, STRUCTURE_VP
from app.models.hex_tile import HexTile
from app.models.player import Player
from app.models.player_resources import PlayerResources
from app.models.player_technology import PlayerTechnology
from app.models.reputation_tile import GameReputationTile

# VP deducted from the player who holds the traitor token.
# Base game rules have no official penalty; set > 0 for a house-rule variant.
TRAITOR_VP_PENALTY: int = 0


# ---------------------------------------------------------------------------
# VP calculation helpers — individual sources
# ---------------------------------------------------------------------------


async def calculate_sector_vp(db: AsyncSession, player_id: int, game_id: int) -> int:
    """Sum printed VP from tile templates for all sectors owned by the player.

    Uses the tile_template_id on each HexTile to look up the printed_vp value
    from the static SystemTile catalog.  Tiles with no template default to 0 VP.
    """
    result = await db.execute(
        select(HexTile).where(
            HexTile.game_id == game_id,
            HexTile.owner_player_id == player_id,
        )
    )
    tiles = list(result.scalars().all())
    total = 0
    for tile in tiles:
        if tile.tile_template_id:
            try:
                template = get_tile(tile.tile_template_id)
                total += template.printed_vp
            except (KeyError, Exception):
                pass
    return total


async def calculate_reputation_vp(db: AsyncSession, player_id: int, game_id: int) -> int:
    """Sum VP values of all reputation tiles awarded to this player."""
    result = await db.execute(
        select(GameReputationTile).where(
            GameReputationTile.game_id == game_id,
            GameReputationTile.awarded_to_player_id == player_id,
            GameReputationTile.is_drawn == True,  # noqa: E712
        )
    )
    tiles = list(result.scalars().all())
    total = 0
    for tile in tiles:
        try:
            template = get_reputation_tile(tile.reputation_template_id)
            total += template.vp_value
        except (KeyError, Exception):
            pass
    return total


async def calculate_discovery_vp(db: AsyncSession, player_id: int, game_id: int) -> int:
    """Sum vp_awarded from resolved discovery tiles drawn by this player."""
    result = await db.execute(
        select(DiscoveryTile).where(
            DiscoveryTile.game_id == game_id,
            DiscoveryTile.drawn_by_player_id == player_id,
            DiscoveryTile.is_resolved == True,  # noqa: E712
        )
    )
    tiles = list(result.scalars().all())
    return sum(t.vp_awarded for t in tiles)


async def calculate_structure_vp(db: AsyncSession, player_id: int, game_id: int) -> int:
    """Sum VP from Orbitals (1 VP) and Monoliths (2 VP) owned by the player."""
    result = await db.execute(
        select(HexStructure)
        .join(HexTile, HexStructure.hex_tile_id == HexTile.id)
        .where(
            HexTile.game_id == game_id,
            HexStructure.owner_player_id == player_id,
        )
    )
    structures = list(result.scalars().all())
    return sum(STRUCTURE_VP.get(s.structure_type, 0) for s in structures)


async def calculate_tech_vp(db: AsyncSession, player_id: int) -> int:
    """Sum VP from technologies with a 'vp' effect triggered at game_end."""
    result = await db.execute(
        select(PlayerTechnology).where(PlayerTechnology.player_id == player_id)
    )
    owned_techs = list(result.scalars().all())
    total = 0
    for pt in owned_techs:
        try:
            tech = get_technology(pt.tech_id)
        except KeyError:
            continue
        for effect in tech.effects:
            if effect.effect_type == "vp" and effect.params.get("trigger") == "game_end":
                total += effect.params.get("vp", 0)
    return total


async def calculate_diplomacy_vp(db: AsyncSession, player_id: int, game_id: int) -> int:
    """Return VP from active diplomatic relations (1 VP per ambassador held)."""
    from app.services.diplomacy_service import get_diplomacy_vp
    return await get_diplomacy_vp(game_id, player_id, db)


async def calculate_traitor_penalty(db: AsyncSession, player_id: int) -> int:
    """Return VP penalty for holding the traitor token (0 in base game rules)."""
    result = await db.execute(select(Player).where(Player.id == player_id))
    player = result.scalar_one_or_none()
    if player and player.traitor_token:
        return TRAITOR_VP_PENALTY
    return 0


# ---------------------------------------------------------------------------
# Backward-compat alias (kept for existing tests that call calculate_colony_vp)
# ---------------------------------------------------------------------------


async def calculate_colony_vp(db: AsyncSession, player_id: int, game_id: int) -> int:
    """Count hex tiles owned by the player (legacy: 1 VP per sector).

    Kept for backward compatibility.  New code should use calculate_sector_vp
    which uses the printed VP value from the tile template.
    """
    result = await db.execute(
        select(HexTile).where(
            HexTile.game_id == game_id,
            HexTile.owner_player_id == player_id,
        )
    )
    tiles = list(result.scalars().all())
    return len(tiles)


# ---------------------------------------------------------------------------
# Final tally
# ---------------------------------------------------------------------------


async def calculate_final_vp(db: AsyncSession, game: Game) -> list[Player]:
    """Compute all end-of-game VP for every player from rules-accurate sources.

    Updates each player's vp_count and score_breakdown in the DB.
    Returns the updated player list sorted by final VP (descending).
    """
    result = await db.execute(select(Player).where(Player.game_id == game.id))
    players = list(result.scalars().all())

    for player in players:
        sector_vp = await calculate_sector_vp(db, player.id, game.id)
        reputation_vp = await calculate_reputation_vp(db, player.id, game.id)
        discovery_vp = await calculate_discovery_vp(db, player.id, game.id)
        structure_vp = await calculate_structure_vp(db, player.id, game.id)
        tech_vp = await calculate_tech_vp(db, player.id)
        diplomacy_vp = await calculate_diplomacy_vp(db, player.id, game.id)
        traitor_penalty = await calculate_traitor_penalty(db, player.id)

        total_vp = (
            sector_vp
            + reputation_vp
            + discovery_vp
            + structure_vp
            + tech_vp
            + diplomacy_vp
            - traitor_penalty
        )
        player.vp_count = total_vp
        player.score_breakdown = {
            "sector": sector_vp,
            "reputation": reputation_vp,
            "discovery": discovery_vp,
            "structure": structure_vp,
            "tech": tech_vp,
            "diplomacy": diplomacy_vp,
            "traitor_penalty": -traitor_penalty,
            "total": total_vp,
        }
        # Keep vp_breakdown populated for API consumers that use the old key
        player.vp_breakdown = player.score_breakdown

    await db.flush()

    return sorted(players, key=lambda p: p.vp_count, reverse=True)


# ---------------------------------------------------------------------------
# Winner determination
# ---------------------------------------------------------------------------


async def determine_winner(
    db: AsyncSession,
    players: list[Player],
) -> Player | None:
    """Return the winning player after final VP calculation.

    Tiebreaker: most money (from PlayerResources).
    Returns None if there are no players.
    """
    if not players:
        return None

    max_vp = max(p.vp_count for p in players)
    contenders = [p for p in players if p.vp_count == max_vp]

    if len(contenders) == 1:
        return contenders[0]

    # Tiebreaker: most money
    best_money = -1
    winner = contenders[0]
    for player in contenders:
        res_result = await db.execute(
            select(PlayerResources).where(PlayerResources.player_id == player.id)
        )
        resources = res_result.scalar_one_or_none()
        money = resources.money if resources else 0
        if money > best_money:
            best_money = money
            winner = player

    return winner


# ---------------------------------------------------------------------------
# Game finalization
# ---------------------------------------------------------------------------


async def finalize_game(db: AsyncSession, game: Game) -> Player | None:
    """Finalize the game: compute final VP, mark as finished, send emails.

    Returns the winning Player (or None if no players).
    """
    sorted_players = await calculate_final_vp(db, game)
    winner = await determine_winner(db, sorted_players)
    game.status = GameStatus.finished
    await db.flush()

    try:
        from app.services.notification_service import notify_game_ended
        await notify_game_ended(db, game, sorted_players, winner)
    except Exception:
        import logging
        logging.getLogger(__name__).exception("Failed to send game-end notifications")

    return winner


# ---------------------------------------------------------------------------
# Scores endpoint helper
# ---------------------------------------------------------------------------


async def get_scores(db: AsyncSession, game_id: int) -> list[dict]:
    """Return current VP standings for all players, sorted by VP descending."""
    result = await db.execute(select(Player).where(Player.game_id == game_id))
    players = sorted(result.scalars().all(), key=lambda p: p.vp_count, reverse=True)

    standings = []
    for player in players:
        standings.append(
            {
                "player_id": player.id,
                "user_id": player.user_id,
                "species": player.species.value if player.species else None,
                "vp_count": player.vp_count,
                "score_breakdown": player.score_breakdown,
                "vp_breakdown": player.vp_breakdown,
            }
        )
    return standings
