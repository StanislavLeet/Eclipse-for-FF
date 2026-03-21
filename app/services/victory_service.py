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
from app.models.planet_population import PlanetPopulation
from app.models.player import Player
from app.models.player_resources import PlayerResources
from app.models.player_technology import PlayerTechnology
from app.models.reputation_tile import GameReputationTile
from app.models.ship import Ship
from app.models.ship_blueprint import ShipBlueprint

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
            except KeyError:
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
        except KeyError:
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


async def calculate_faction_bonus_vp(
    db: AsyncSession, player: Player, game_id: int
) -> int:
    """Compute faction-specific end-game VP bonus for a player.

    Each faction has a unique scoring condition documented in
    FactionData.faction_vp_bonus.  This function implements the conditions
    as executable runtime logic.

    Returns 0 when:
    - the player has no faction_id set
    - the faction's bonus is already captured by another standard scoring source
      (terran_directorate: their bonus equals standard diplomacy VP, already counted)
    """
    faction_id = player.faction_id
    if not faction_id:
        return 0

    if faction_id == "eridani_empire":
        # 1 VP for every 3 money remaining in the treasury
        res_result = await db.execute(
            select(PlayerResources).where(PlayerResources.player_id == player.id)
        )
        resources = res_result.scalar_one_or_none()
        if resources is None:
            return 0
        return resources.money // 3

    if faction_id == "hydran_progress":
        # 1 VP for each technology category in which you own 3 or more technologies
        result = await db.execute(
            select(PlayerTechnology).where(PlayerTechnology.player_id == player.id)
        )
        owned = list(result.scalars().all())
        category_counts: dict[str, int] = {}
        for pt in owned:
            try:
                tech = get_technology(pt.tech_id)
                cat = tech.category.value
                category_counts[cat] = category_counts.get(cat, 0) + 1
            except KeyError:
                pass
        return sum(1 for count in category_counts.values() if count >= 3)

    if faction_id == "planta":
        # 1 VP for each placed population cube beyond the first 8
        result = await db.execute(
            select(PlanetPopulation).where(
                PlanetPopulation.owner_player_id == player.id
            )
        )
        placed = len(list(result.scalars().all()))
        return max(0, placed - 8)

    if faction_id == "descendants_of_draco":
        # 2 VP for each ancient ship part installed on any blueprint
        from app.data.ship_parts import get_component

        result = await db.execute(
            select(ShipBlueprint).where(ShipBlueprint.player_id == player.id)
        )
        blueprints = list(result.scalars().all())
        ancient_count = 0
        for bp in blueprints:
            for slot in (bp.slots or []):
                if slot:
                    try:
                        part = get_component(slot)
                        if part.is_ancient_part:
                            ancient_count += 1
                    except KeyError:
                        pass
        return ancient_count * 2

    if faction_id == "mechanema":
        # 1 VP for every 4 ships currently on the board
        result = await db.execute(
            select(Ship).where(
                Ship.game_id == game_id,
                Ship.player_id == player.id,
                Ship.hex_tile_id.is_not(None),
            )
        )
        ship_count = len(list(result.scalars().all()))
        return ship_count // 4

    if faction_id == "orion_hegemony":
        # 1 VP for each awarded reputation tile with VP value 3 or higher
        result = await db.execute(
            select(GameReputationTile).where(
                GameReputationTile.game_id == game_id,
                GameReputationTile.awarded_to_player_id == player.id,
                GameReputationTile.is_drawn == True,  # noqa: E712
            )
        )
        tiles = list(result.scalars().all())
        bonus = 0
        for tile in tiles:
            try:
                template = get_reputation_tile(tile.reputation_template_id)
                if template.vp_value >= 3:
                    bonus += 1
            except KeyError:
                pass
        return bonus

    if faction_id == "exiles":
        # 2 VP if the player controls the Galactic Center sector
        result = await db.execute(
            select(HexTile).where(
                HexTile.game_id == game_id,
                HexTile.owner_player_id == player.id,
                HexTile.tile_template_id == "GC",
            )
        )
        return 2 if result.scalar_one_or_none() is not None else 0

    if faction_id == "the_enlightened":
        # 1 VP per unique standard tech category in which you own at least one tech,
        # plus 1 additional VP if you own at least one rare technology
        result = await db.execute(
            select(PlayerTechnology).where(PlayerTechnology.player_id == player.id)
        )
        owned = list(result.scalars().all())
        categories_present: set[str] = set()
        has_rare = False
        for pt in owned:
            try:
                tech = get_technology(pt.tech_id)
                cat = tech.category.value
                # Exclude ancient (not researchable) and rare (counted separately)
                if cat not in ("ancient", "rare"):
                    categories_present.add(cat)
                if cat == "rare":
                    has_rare = True
            except KeyError:
                pass
        bonus = len(categories_present)
        if has_rare:
            bonus += 1
        return bonus

    # terran_directorate: faction bonus = standard diplomacy VP (already counted)
    # Any unknown faction: 0
    return 0


async def calculate_traitor_penalty(db: AsyncSession, player_id: int) -> int:
    """Return VP penalty for holding the traitor token.

    TRAITOR_VP_PENALTY is 0 in the base game; skip the DB query in that case.
    When a house-rule penalty is configured (TRAITOR_VP_PENALTY > 0) this
    function reads the player row to check whether they hold the traitor token.
    """
    if TRAITOR_VP_PENALTY == 0:
        return 0
    result = await db.execute(select(Player).where(Player.id == player_id))
    player = result.scalar_one_or_none()
    if player and player.traitor_token:
        return TRAITOR_VP_PENALTY
    return 0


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
        faction_bonus = await calculate_faction_bonus_vp(db, player, game.id)
        traitor_penalty = await calculate_traitor_penalty(db, player.id)

        total_vp = (
            sector_vp
            + reputation_vp
            + discovery_vp
            + structure_vp
            + tech_vp
            + diplomacy_vp
            + faction_bonus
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
            "faction_bonus": faction_bonus,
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

    # Tiebreaker: most money — initialise from first contender so 0-money players
    # can still win the tiebreak when all contenders have the same low balance.
    first_res = await db.execute(
        select(PlayerResources).where(PlayerResources.player_id == contenders[0].id)
    )
    first_resources = first_res.scalar_one_or_none()
    best_money = first_resources.money if first_resources else 0
    winner = contenders[0]
    for player in contenders[1:]:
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
                "faction_id": player.faction_id,
                "vp_count": player.vp_count,
                "score_breakdown": player.score_breakdown,
                "vp_breakdown": player.vp_breakdown,
            }
        )
    return standings
