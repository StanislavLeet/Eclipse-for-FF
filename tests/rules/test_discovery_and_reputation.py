"""Rules-accurate tests for Task 13: Discovery Tiles, Reputation Tiles, and Hidden Reward Flow.

Covers:
- Discovery deck initialization: 18 tiles shuffled, correct order
- Draw tiles from deck in draw_order sequence
- Drawing from empty deck returns None
- Discovery effect: money adds to player resources
- Discovery effect: science adds to player resources
- Discovery effect: materials adds to player resources
- Discovery effect: ancient_cruiser places a Ship record on the hex
- Discovery effect: orbital places HexStructure if hex is owned by player
- Discovery effect: orbital on unowned hex skips placement
- Discovery effect: graviton_source marks stored_part_id, is_resolved=False
- Discovery effect: rare_technology marks pending, is_resolved=False
- Discovery effect: empty marks tile resolved with no resource change
- Immediate effects mark is_resolved=True
- Deferred effects (graviton_source, rare_technology) mark is_resolved=False
- VP-bearing discovery tiles record vp_awarded on the tile
- get_player_discovery_tiles returns drawn tiles for player
- Reputation deck initialization: 16 tiles, 4 each of 1/2/3/4 VP
- Reputation deck distribution is correct
- Draw reputation tiles awards them to player
- Drawing more tiles than available returns only remaining tiles
- count_remaining_reputation_tiles decrements correctly
- get_player_reputation_summary for own player shows VP values
- get_player_reputation_summary for other player hides VP values (count only)
- get_reputation_vp_total returns correct sum
- Combat awards reputation tiles instead of direct VP for ancient kills
- Reputation tile count: 1 per player ship, 2 per ancient ship destroyed
"""

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.discovery_tile import DiscoveryTile
from app.models.enums import GameStatus
from app.models.game import Game
from app.models.hex_structure import HexStructure
from app.models.hex_tile import HexTile, TileType
from app.models.player import Player
from app.models.player_resources import PlayerResources
from app.models.reputation_tile import GameReputationTile
from app.models.ship import Ship
from app.models.user import User
from app.services.combat_service import (
    CombatShipStats,
    count_reputation_tiles_for_kills,
)
from app.services.discovery_service import (
    apply_discovery_effect,
    count_remaining_discovery_tiles,
    count_remaining_reputation_tiles,
    draw_discovery_tile,
    draw_reputation_tiles,
    get_player_discovery_tiles,
    get_player_reputation_summary,
    get_reputation_vp_total,
    initialize_discovery_deck,
    initialize_reputation_deck,
)

pytestmark = pytest.mark.rules


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

async def _make_user(db: AsyncSession, username: str = "alice") -> User:
    user = User(username=username, email=f"{username}@test.com", hashed_password="x")
    db.add(user)
    await db.flush()
    return user


async def _make_game(db: AsyncSession) -> Game:
    game = Game(
        name="Test Game",
        status=GameStatus.active,
        host_user_id=1,
        max_players=2,
        current_round=1,
    )
    db.add(game)
    await db.flush()
    return game


async def _make_player(db: AsyncSession, game_id: int, user_id: int) -> Player:
    player = Player(game_id=game_id, user_id=user_id, turn_order=1)
    db.add(player)
    await db.flush()
    return player


async def _make_resources(
    db: AsyncSession,
    player_id: int,
    money: int = 5,
    science: int = 5,
    materials: int = 5,
) -> PlayerResources:
    res = PlayerResources(
        player_id=player_id,
        money=money,
        science=science,
        materials=materials,
    )
    db.add(res)
    await db.flush()
    return res


async def _make_hex(
    db: AsyncSession,
    game_id: int,
    q: int = 0,
    r: int = 0,
    is_explored: bool = True,
    owner_player_id: int | None = None,
) -> HexTile:
    hex_tile = HexTile(
        game_id=game_id,
        q=q,
        r=r,
        tile_type=TileType.inner,
        is_explored=is_explored,
        owner_player_id=owner_player_id,
    )
    db.add(hex_tile)
    await db.flush()
    return hex_tile


async def _make_discovery_tile_in_db(
    db: AsyncSession,
    game_id: int,
    template_id: str,
    draw_order: int,
    player_id: int | None = None,
    hex_tile_id: int | None = None,
    is_drawn: bool = False,
) -> DiscoveryTile:
    tile = DiscoveryTile(
        game_id=game_id,
        discovery_template_id=template_id,
        draw_order=draw_order,
        is_drawn=is_drawn,
        drawn_by_player_id=player_id,
        hex_tile_id=hex_tile_id,
        is_resolved=False,
    )
    db.add(tile)
    await db.flush()
    return tile


# ---------------------------------------------------------------------------
# Discovery deck initialization
# ---------------------------------------------------------------------------

async def test_initialize_discovery_deck_creates_18_tiles(db_session: AsyncSession):
    """Deck should have exactly 18 tiles matching the static catalog."""
    await _make_user(db_session)
    game = await _make_game(db_session)

    tiles = await initialize_discovery_deck(db_session, game.id)
    assert len(tiles) == 18


async def test_initialize_discovery_deck_all_draw_orders_unique(db_session: AsyncSession):
    """Every tile gets a unique draw_order position in 0..17."""
    await _make_user(db_session)
    game = await _make_game(db_session)

    tiles = await initialize_discovery_deck(db_session, game.id)
    orders = [t.draw_order for t in tiles]
    assert sorted(orders) == list(range(18))


async def test_initialize_discovery_deck_tiles_are_undrawn(db_session: AsyncSession):
    """All freshly created tiles start undrawn and unresolved."""
    await _make_user(db_session)
    game = await _make_game(db_session)

    tiles = await initialize_discovery_deck(db_session, game.id)
    assert all(not t.is_drawn for t in tiles)
    assert all(not t.is_resolved for t in tiles)


# ---------------------------------------------------------------------------
# Drawing discovery tiles
# ---------------------------------------------------------------------------

async def test_draw_discovery_tile_returns_lowest_draw_order(db_session: AsyncSession):
    """draw_discovery_tile always picks the tile with the lowest draw_order."""
    user = await _make_user(db_session)
    game = await _make_game(db_session)

    tiles = await initialize_discovery_deck(db_session, game.id)
    player = await _make_player(db_session, game.id, user.id)
    hex_tile = await _make_hex(db_session, game.id)

    drawn = await draw_discovery_tile(db_session, game.id, player.id, hex_tile.id)
    assert drawn is not None

    # The drawn tile should have the lowest draw_order among all tiles
    all_orders = sorted(t.draw_order for t in tiles)
    assert drawn.draw_order == all_orders[0]


async def test_draw_discovery_tile_marks_is_drawn(db_session: AsyncSession):
    """After drawing, is_drawn=True and player + hex are linked."""
    user = await _make_user(db_session)
    game = await _make_game(db_session)
    await initialize_discovery_deck(db_session, game.id)
    player = await _make_player(db_session, game.id, user.id)
    hex_tile = await _make_hex(db_session, game.id)

    drawn = await draw_discovery_tile(db_session, game.id, player.id, hex_tile.id)
    assert drawn.is_drawn is True
    assert drawn.drawn_by_player_id == player.id
    assert drawn.hex_tile_id == hex_tile.id


async def test_draw_discovery_tile_depletes_deck(db_session: AsyncSession):
    """Drawing all 18 tiles leaves count_remaining at 0."""
    user = await _make_user(db_session)
    game = await _make_game(db_session)
    await initialize_discovery_deck(db_session, game.id)
    player = await _make_player(db_session, game.id, user.id)
    hex_tile = await _make_hex(db_session, game.id)

    for _ in range(18):
        await draw_discovery_tile(db_session, game.id, player.id, hex_tile.id)

    remaining = await count_remaining_discovery_tiles(db_session, game.id)
    assert remaining == 0


async def test_draw_discovery_tile_empty_deck_returns_none(db_session: AsyncSession):
    """Drawing from an empty deck returns None, no error."""
    user = await _make_user(db_session)
    game = await _make_game(db_session)
    await initialize_discovery_deck(db_session, game.id)
    player = await _make_player(db_session, game.id, user.id)
    hex_tile = await _make_hex(db_session, game.id)

    for _ in range(18):
        await draw_discovery_tile(db_session, game.id, player.id, hex_tile.id)

    extra = await draw_discovery_tile(db_session, game.id, player.id, hex_tile.id)
    assert extra is None


# ---------------------------------------------------------------------------
# Discovery effects: resource tiles
# ---------------------------------------------------------------------------

async def test_apply_money_effect_adds_money(db_session: AsyncSession):
    """Money discovery tile adds effect_value money to player resources."""
    user = await _make_user(db_session)
    game = await _make_game(db_session)
    player = await _make_player(db_session, game.id, user.id)
    resources = await _make_resources(db_session, player.id, money=5)
    hex_tile = await _make_hex(db_session, game.id)

    tile = await _make_discovery_tile_in_db(
        db_session, game.id, "disc_money_2a", 0, player.id, hex_tile.id, is_drawn=True
    )

    result = await apply_discovery_effect(db_session, player.id, tile, game.id)

    assert result["effect_type"] == "money"
    assert tile.is_resolved is True
    assert tile.resolution_effect == "money"
    await db_session.refresh(resources)
    assert resources.money == 7  # 5 + 2


async def test_apply_science_effect_adds_science(db_session: AsyncSession):
    """Science discovery tile adds effect_value science to player resources."""
    user = await _make_user(db_session)
    game = await _make_game(db_session)
    player = await _make_player(db_session, game.id, user.id)
    resources = await _make_resources(db_session, player.id, science=3)
    hex_tile = await _make_hex(db_session, game.id)

    tile = await _make_discovery_tile_in_db(
        db_session, game.id, "disc_science_3", 0, player.id, hex_tile.id, is_drawn=True
    )

    await apply_discovery_effect(db_session, player.id, tile, game.id)

    assert tile.is_resolved is True
    await db_session.refresh(resources)
    assert resources.science == 6  # 3 + 3


async def test_apply_materials_effect_adds_materials(db_session: AsyncSession):
    """Materials discovery tile adds effect_value materials to player resources."""
    user = await _make_user(db_session)
    game = await _make_game(db_session)
    player = await _make_player(db_session, game.id, user.id)
    resources = await _make_resources(db_session, player.id, materials=2)
    hex_tile = await _make_hex(db_session, game.id)

    tile = await _make_discovery_tile_in_db(
        db_session, game.id, "disc_materials_3", 0, player.id, hex_tile.id, is_drawn=True
    )

    await apply_discovery_effect(db_session, player.id, tile, game.id)

    assert tile.is_resolved is True
    await db_session.refresh(resources)
    assert resources.materials == 5  # 2 + 3


# ---------------------------------------------------------------------------
# Discovery effects: empty
# ---------------------------------------------------------------------------

async def test_apply_empty_effect_resolves_immediately(db_session: AsyncSession):
    """Empty (Primitive Life) tiles are resolved immediately with no resource change."""
    user = await _make_user(db_session)
    game = await _make_game(db_session)
    player = await _make_player(db_session, game.id, user.id)
    resources = await _make_resources(db_session, player.id, money=5)
    hex_tile = await _make_hex(db_session, game.id)

    tile = await _make_discovery_tile_in_db(
        db_session, game.id, "disc_empty_1", 0, player.id, hex_tile.id, is_drawn=True
    )

    await apply_discovery_effect(db_session, player.id, tile, game.id)

    assert tile.is_resolved is True
    assert tile.resolution_effect == "empty"
    await db_session.refresh(resources)
    assert resources.money == 5  # unchanged


# ---------------------------------------------------------------------------
# Discovery effects: ancient cruiser
# ---------------------------------------------------------------------------

async def test_apply_ancient_cruiser_places_ship(db_session: AsyncSession):
    """Ancient cruiser discovery places a non-ancient cruiser on the hex."""
    user = await _make_user(db_session)
    game = await _make_game(db_session)
    player = await _make_player(db_session, game.id, user.id)
    hex_tile = await _make_hex(db_session, game.id)

    tile = await _make_discovery_tile_in_db(
        db_session,
        game.id,
        "disc_ancient_cruiser_1",
        0,
        player.id,
        hex_tile.id,
        is_drawn=True,
    )

    result = await apply_discovery_effect(db_session, player.id, tile, game.id)

    assert result.get("ship_placed") is True
    assert tile.is_resolved is True

    ship_result = await db_session.execute(
        select(Ship).where(
            Ship.game_id == game.id,
            Ship.player_id == player.id,
            Ship.hex_tile_id == hex_tile.id,
            Ship.is_ancient == False,  # noqa: E712
        )
    )
    ship = ship_result.scalar_one_or_none()
    assert ship is not None
    assert ship.ship_type == "cruiser"


# ---------------------------------------------------------------------------
# Discovery effects: orbital
# ---------------------------------------------------------------------------

async def test_apply_orbital_places_hex_structure_on_owned_hex(db_session: AsyncSession):
    """Orbital discovery places an HexStructure orbital if the player owns the sector."""
    user = await _make_user(db_session)
    game = await _make_game(db_session)
    player = await _make_player(db_session, game.id, user.id)
    hex_tile = await _make_hex(db_session, game.id, owner_player_id=player.id)

    tile = await _make_discovery_tile_in_db(
        db_session, game.id, "disc_orbital_1", 0, player.id, hex_tile.id, is_drawn=True
    )

    result = await apply_discovery_effect(db_session, player.id, tile, game.id)

    assert result.get("orbital_placed") is True
    assert tile.is_resolved is True
    # VP is scored via the HexStructure row (calculate_structure_vp), not vp_awarded.
    # Setting vp_awarded=1 here would double-count the orbital VP at game end.
    assert tile.vp_awarded == 0

    struct_result = await db_session.execute(
        select(HexStructure).where(
            HexStructure.hex_tile_id == hex_tile.id,
            HexStructure.owner_player_id == player.id,
            HexStructure.structure_type == "orbital",
        )
    )
    assert struct_result.scalar_one_or_none() is not None


async def test_apply_orbital_skips_placement_on_unowned_hex(db_session: AsyncSession):
    """Orbital discovery skips placement if the player does not own the sector."""
    user = await _make_user(db_session)
    game = await _make_game(db_session)
    player = await _make_player(db_session, game.id, user.id)
    hex_tile = await _make_hex(db_session, game.id, owner_player_id=None)  # unowned

    tile = await _make_discovery_tile_in_db(
        db_session, game.id, "disc_orbital_2", 0, player.id, hex_tile.id, is_drawn=True
    )

    result = await apply_discovery_effect(db_session, player.id, tile, game.id)

    assert result.get("orbital_placed") is False
    assert tile.is_resolved is True  # opportunity resolved (missed)
    assert tile.vp_awarded == 0  # no VP awarded if not placed


# ---------------------------------------------------------------------------
# Discovery effects: deferred (graviton_source, rare_technology)
# ---------------------------------------------------------------------------

async def test_apply_graviton_source_stores_part_id(db_session: AsyncSession):
    """Graviton source discovery stores the part ID, is_resolved=False until installed."""
    user = await _make_user(db_session)
    game = await _make_game(db_session)
    player = await _make_player(db_session, game.id, user.id)
    hex_tile = await _make_hex(db_session, game.id)

    tile = await _make_discovery_tile_in_db(
        db_session,
        game.id,
        "disc_graviton_source",
        0,
        player.id,
        hex_tile.id,
        is_drawn=True,
    )

    result = await apply_discovery_effect(db_session, player.id, tile, game.id)

    assert result.get("stored_part_id") == "graviton_source"
    assert tile.is_resolved is False
    assert tile.resolution_stored_part_id == "graviton_source"


async def test_apply_rare_technology_marks_pending(db_session: AsyncSession):
    """Rare technology discovery marks tile as pending (not resolved until tech selected)."""
    user = await _make_user(db_session)
    game = await _make_game(db_session)
    player = await _make_player(db_session, game.id, user.id)
    hex_tile = await _make_hex(db_session, game.id)

    tile = await _make_discovery_tile_in_db(
        db_session,
        game.id,
        "disc_rare_technology",
        0,
        player.id,
        hex_tile.id,
        is_drawn=True,
    )

    result = await apply_discovery_effect(db_session, player.id, tile, game.id)

    assert result.get("pending_rare_tech") is True
    assert tile.is_resolved is False
    assert tile.resolution_effect == "rare_technology"


# ---------------------------------------------------------------------------
# get_player_discovery_tiles
# ---------------------------------------------------------------------------

async def test_get_player_discovery_tiles_returns_player_tiles(db_session: AsyncSession):
    """Returns only the tiles drawn by the specified player."""
    user1 = await _make_user(db_session, "alice")
    user2 = await _make_user(db_session, "bob")
    game = await _make_game(db_session)
    player1 = await _make_player(db_session, game.id, user1.id)
    player2 = await _make_player(db_session, game.id, user2.id)
    hex_tile = await _make_hex(db_session, game.id)

    # Give player1 a money tile and player2 a science tile
    await _make_discovery_tile_in_db(
        db_session, game.id, "disc_money_2a", 0, player1.id, hex_tile.id, is_drawn=True
    )
    await _make_discovery_tile_in_db(
        db_session, game.id, "disc_science_2a", 1, player2.id, hex_tile.id, is_drawn=True
    )

    p1_tiles = await get_player_discovery_tiles(db_session, game.id, player1.id)
    assert len(p1_tiles) == 1
    assert p1_tiles[0]["effect_type"] == "money"

    p2_tiles = await get_player_discovery_tiles(db_session, game.id, player2.id)
    assert len(p2_tiles) == 1
    assert p2_tiles[0]["effect_type"] == "science"


async def test_get_player_discovery_tiles_includes_resolution_info(db_session: AsyncSession):
    """Discovery tile list includes is_resolved, resolution_effect, vp_awarded fields."""
    user = await _make_user(db_session)
    game = await _make_game(db_session)
    player = await _make_player(db_session, game.id, user.id)
    await _make_resources(db_session, player.id)
    hex_tile = await _make_hex(db_session, game.id)

    tile = await _make_discovery_tile_in_db(
        db_session, game.id, "disc_money_2b", 0, player.id, hex_tile.id, is_drawn=True
    )
    await apply_discovery_effect(db_session, player.id, tile, game.id)

    tiles = await get_player_discovery_tiles(db_session, game.id, player.id)
    assert len(tiles) == 1
    t = tiles[0]
    assert t["is_resolved"] is True
    assert t["resolution_effect"] == "money"
    assert t["vp_awarded"] == 0  # money tiles don't award VP


# ---------------------------------------------------------------------------
# Reputation deck initialization
# ---------------------------------------------------------------------------

async def test_initialize_reputation_deck_creates_16_tiles(db_session: AsyncSession):
    """Reputation deck should have exactly 16 tiles."""
    await _make_user(db_session)
    game = await _make_game(db_session)

    tiles = await initialize_reputation_deck(db_session, game.id)
    assert len(tiles) == 16


async def test_initialize_reputation_deck_vp_distribution(db_session: AsyncSession):
    """Reputation deck should have 4 tiles each of 1, 2, 3, and 4 VP."""
    from app.data.reputation_tiles import get_reputation_tile

    await _make_user(db_session)
    game = await _make_game(db_session)

    tiles = await initialize_reputation_deck(db_session, game.id)
    vp_counts: dict[int, int] = {}
    for tile in tiles:
        tmpl = get_reputation_tile(tile.reputation_template_id)
        vp_counts[tmpl.vp_value] = vp_counts.get(tmpl.vp_value, 0) + 1

    assert vp_counts == {1: 4, 2: 4, 3: 4, 4: 4}


async def test_initialize_reputation_deck_all_undrawn(db_session: AsyncSession):
    """All reputation tiles start undrawn and unawarded."""
    await _make_user(db_session)
    game = await _make_game(db_session)

    tiles = await initialize_reputation_deck(db_session, game.id)
    assert all(not t.is_drawn for t in tiles)
    assert all(t.awarded_to_player_id is None for t in tiles)


async def test_initialize_reputation_deck_unique_draw_orders(db_session: AsyncSession):
    """Every reputation tile gets a unique draw_order in 0..15."""
    await _make_user(db_session)
    game = await _make_game(db_session)

    tiles = await initialize_reputation_deck(db_session, game.id)
    orders = sorted(t.draw_order for t in tiles)
    assert orders == list(range(16))


# ---------------------------------------------------------------------------
# Drawing reputation tiles
# ---------------------------------------------------------------------------

async def test_draw_reputation_tiles_awards_to_player(db_session: AsyncSession):
    """draw_reputation_tiles assigns tiles to the specified player."""
    user = await _make_user(db_session)
    game = await _make_game(db_session)
    player = await _make_player(db_session, game.id, user.id)
    await initialize_reputation_deck(db_session, game.id)

    awarded = await draw_reputation_tiles(db_session, game.id, player.id, 3)

    assert len(awarded) == 3
    for tile in awarded:
        assert tile.is_drawn is True
        assert tile.awarded_to_player_id == player.id


async def test_draw_reputation_tiles_draws_lowest_order_first(db_session: AsyncSession):
    """Draws tiles with the lowest draw_order first (top of the face-down stack)."""
    user = await _make_user(db_session)
    game = await _make_game(db_session)
    player = await _make_player(db_session, game.id, user.id)
    await initialize_reputation_deck(db_session, game.id)

    first_draw = await draw_reputation_tiles(db_session, game.id, player.id, 2)
    first_orders = sorted(t.draw_order for t in first_draw)

    second_draw = await draw_reputation_tiles(db_session, game.id, player.id, 2)
    second_orders = sorted(t.draw_order for t in second_draw)

    # Second draw orders should be higher than first draw orders
    assert min(second_orders) > max(first_orders)


async def test_draw_reputation_tiles_partial_if_deck_depleted(db_session: AsyncSession):
    """Requesting more tiles than available returns only remaining tiles."""
    user = await _make_user(db_session)
    game = await _make_game(db_session)
    player = await _make_player(db_session, game.id, user.id)
    await initialize_reputation_deck(db_session, game.id)

    # Draw 15 first
    await draw_reputation_tiles(db_session, game.id, player.id, 15)
    # Only 1 left, request 5
    remaining_draw = await draw_reputation_tiles(db_session, game.id, player.id, 5)
    assert len(remaining_draw) == 1


async def test_draw_zero_reputation_tiles_returns_empty(db_session: AsyncSession):
    """Requesting 0 tiles returns an empty list without DB changes."""
    user = await _make_user(db_session)
    game = await _make_game(db_session)
    player = await _make_player(db_session, game.id, user.id)
    await initialize_reputation_deck(db_session, game.id)

    result = await draw_reputation_tiles(db_session, game.id, player.id, 0)
    assert result == []


async def test_count_remaining_reputation_tiles(db_session: AsyncSession):
    """count_remaining decrements by the number of tiles drawn."""
    user = await _make_user(db_session)
    game = await _make_game(db_session)
    player = await _make_player(db_session, game.id, user.id)
    await initialize_reputation_deck(db_session, game.id)

    assert await count_remaining_reputation_tiles(db_session, game.id) == 16
    await draw_reputation_tiles(db_session, game.id, player.id, 4)
    assert await count_remaining_reputation_tiles(db_session, game.id) == 12


# ---------------------------------------------------------------------------
# Hidden information: reputation tile privacy
# ---------------------------------------------------------------------------

async def test_get_reputation_summary_own_player_sees_vp(db_session: AsyncSession):
    """A player viewing their own reputation tiles sees VP values and total."""
    user = await _make_user(db_session)
    game = await _make_game(db_session)
    player = await _make_player(db_session, game.id, user.id)
    await initialize_reputation_deck(db_session, game.id)
    await draw_reputation_tiles(db_session, game.id, player.id, 3)

    summary = await get_player_reputation_summary(
        db_session, game.id, player.id, requesting_player_id=player.id
    )

    assert summary["is_own_tiles"] is True
    assert summary["tile_count"] == 3
    assert summary["total_vp"] is not None
    assert summary["tiles"] is not None
    assert len(summary["tiles"]) == 3
    # Each tile should have a vp_value
    for tile_info in summary["tiles"]:
        assert "vp_value" in tile_info
        assert tile_info["vp_value"] in {1, 2, 3, 4}


async def test_get_reputation_summary_other_player_hidden(db_session: AsyncSession):
    """A player viewing another player's reputation tiles sees only the count."""
    user1 = await _make_user(db_session, "alice")
    user2 = await _make_user(db_session, "bob")
    game = await _make_game(db_session)
    player1 = await _make_player(db_session, game.id, user1.id)
    player2 = await _make_player(db_session, game.id, user2.id)
    await initialize_reputation_deck(db_session, game.id)
    await draw_reputation_tiles(db_session, game.id, player1.id, 4)

    # Player2 requests to see player1's tiles
    summary = await get_player_reputation_summary(
        db_session, game.id, player1.id, requesting_player_id=player2.id
    )

    assert summary["is_own_tiles"] is False
    assert summary["tile_count"] == 4
    assert summary["total_vp"] is None    # hidden
    assert summary["tiles"] is None       # hidden


# ---------------------------------------------------------------------------
# VP scoring from reputation tiles
# ---------------------------------------------------------------------------

async def test_get_reputation_vp_total_returns_correct_sum(db_session: AsyncSession):
    """get_reputation_vp_total sums the VP from all tiles held by the player."""
    user = await _make_user(db_session)
    game = await _make_game(db_session)
    player = await _make_player(db_session, game.id, user.id)

    # Manually award two known tiles: rep_1_a (1 VP) and rep_4_a (4 VP)
    tile_a = GameReputationTile(
        game_id=game.id,
        reputation_template_id="rep_1_a",
        draw_order=0,
        is_drawn=True,
        awarded_to_player_id=player.id,
    )
    tile_b = GameReputationTile(
        game_id=game.id,
        reputation_template_id="rep_4_a",
        draw_order=1,
        is_drawn=True,
        awarded_to_player_id=player.id,
    )
    db_session.add(tile_a)
    db_session.add(tile_b)
    await db_session.flush()

    total = await get_reputation_vp_total(db_session, game.id, player.id)
    assert total == 5  # 1 + 4


async def test_get_reputation_vp_total_zero_if_no_tiles(db_session: AsyncSession):
    """Player with no reputation tiles has VP total of 0."""
    user = await _make_user(db_session)
    game = await _make_game(db_session)
    player = await _make_player(db_session, game.id, user.id)

    total = await get_reputation_vp_total(db_session, game.id, player.id)
    assert total == 0


# ---------------------------------------------------------------------------
# Reputation tile count for kills (pure function — no DB needed)
# ---------------------------------------------------------------------------

def test_count_reputation_tiles_for_kills_player_ship():
    """1 reputation tile per enemy player ship destroyed."""
    player_ship = CombatShipStats(
        ship_id=1, player_id=99, ship_type="interceptor",
        max_hp=1, current_hp=0,
        initiative=2, computer_accuracy=0, shield_value=0,
        is_ancient=False,
    )
    assert count_reputation_tiles_for_kills([player_ship]) == 1


def test_count_reputation_tiles_for_kills_ancient_ship():
    """2 reputation tiles per ancient/GCDS ship destroyed."""
    ancient_ship = CombatShipStats(
        ship_id=2, player_id=None, ship_type="cruiser",
        max_hp=1, current_hp=0,
        initiative=2, computer_accuracy=2, shield_value=1,
        is_ancient=True,
    )
    assert count_reputation_tiles_for_kills([ancient_ship]) == 2


def test_count_reputation_tiles_for_kills_mixed():
    """Correct total for a mix of player and ancient ships."""
    player_ship = CombatShipStats(
        ship_id=1, player_id=99, ship_type="interceptor",
        max_hp=1, current_hp=0,
        initiative=1, computer_accuracy=0, shield_value=0,
        is_ancient=False,
    )
    ancient_ship = CombatShipStats(
        ship_id=2, player_id=None, ship_type="cruiser",
        max_hp=1, current_hp=0,
        initiative=2, computer_accuracy=2, shield_value=1,
        is_ancient=True,
    )
    # 1 player ship + 1 ancient = 1 + 2 = 3
    assert count_reputation_tiles_for_kills([player_ship, ancient_ship]) == 3


def test_count_reputation_tiles_for_kills_no_kills():
    """No kills means 0 tiles."""
    assert count_reputation_tiles_for_kills([]) == 0


# ---------------------------------------------------------------------------
# Combat integration: reputation tiles awarded on kill
# ---------------------------------------------------------------------------

async def test_combat_awards_reputation_tiles_for_ancient_kill(db_session: AsyncSession):
    """Killing an ancient ship via combat resolution awards 2 reputation tiles."""
    from app.services.combat_service import (
        _apply_combat_results,
    )

    user = await _make_user(db_session)
    game = await _make_game(db_session)
    player = await _make_player(db_session, game.id, user.id)
    hex_tile = await _make_hex(db_session, game.id)

    # Initialize reputation deck
    await initialize_reputation_deck(db_session, game.id)

    # Create a player interceptor (side_a) — full HP
    player_ship = Ship(
        game_id=game.id,
        player_id=player.id,
        ship_type="interceptor",
        hex_tile_id=hex_tile.id,
        hp_remaining=1,
        is_ancient=False,
    )
    # Create an ancient ship (side_b) — already destroyed
    ancient_ship = Ship(
        game_id=game.id,
        player_id=None,
        ship_type="cruiser",
        hex_tile_id=hex_tile.id,
        hp_remaining=0,
        is_ancient=True,
    )
    db_session.add(player_ship)
    db_session.add(ancient_ship)
    await db_session.flush()

    # Build combat stats reflecting post-battle state
    side_a_stats = [CombatShipStats(
        ship_id=player_ship.id,
        player_id=player.id,
        ship_type="interceptor",
        max_hp=1,
        current_hp=1,  # player survived
        initiative=2,
        computer_accuracy=0,
        shield_value=0,
        is_ancient=False,
    )]
    side_b_stats = [CombatShipStats(
        ship_id=ancient_ship.id,
        player_id=None,
        ship_type="cruiser",
        max_hp=1,
        current_hp=0,  # ancient destroyed
        initiative=2,
        computer_accuracy=2,
        shield_value=1,
        is_ancient=True,
    )]

    await _apply_combat_results(
        side_a_stats=side_a_stats,
        side_b_stats=side_b_stats,
        side_a_ships=[player_ship],
        side_b_ships=[ancient_ship],
        db=db_session,
        game_id=game.id,
    )

    # Player should have 2 reputation tiles (1 ancient destroyed = 2 tiles)
    rep_result = await db_session.execute(
        select(GameReputationTile).where(
            GameReputationTile.game_id == game.id,
            GameReputationTile.awarded_to_player_id == player.id,
        )
    )
    awarded = list(rep_result.scalars().all())
    assert len(awarded) == 2


async def test_combat_awards_reputation_tiles_for_player_kill(db_session: AsyncSession):
    """Killing a player ship via combat resolution awards 1 reputation tile."""
    from app.services.combat_service import _apply_combat_results

    user1 = await _make_user(db_session, "alice")
    user2 = await _make_user(db_session, "bob")
    game = await _make_game(db_session)
    player1 = await _make_player(db_session, game.id, user1.id)
    player2 = await _make_player(db_session, game.id, user2.id)
    hex_tile = await _make_hex(db_session, game.id)

    await initialize_reputation_deck(db_session, game.id)

    # player1's ship survived
    ship_a = Ship(
        game_id=game.id, player_id=player1.id,
        ship_type="interceptor", hex_tile_id=hex_tile.id,
        hp_remaining=1, is_ancient=False,
    )
    # player2's ship was destroyed
    ship_b = Ship(
        game_id=game.id, player_id=player2.id,
        ship_type="interceptor", hex_tile_id=hex_tile.id,
        hp_remaining=0, is_ancient=False,
    )
    db_session.add(ship_a)
    db_session.add(ship_b)
    await db_session.flush()

    side_a_stats = [CombatShipStats(
        ship_id=ship_a.id, player_id=player1.id, ship_type="interceptor",
        max_hp=1, current_hp=1,
        initiative=2, computer_accuracy=0, shield_value=0, is_ancient=False,
    )]
    side_b_stats = [CombatShipStats(
        ship_id=ship_b.id, player_id=player2.id, ship_type="interceptor",
        max_hp=1, current_hp=0,
        initiative=1, computer_accuracy=0, shield_value=0, is_ancient=False,
    )]

    await _apply_combat_results(
        side_a_stats=side_a_stats,
        side_b_stats=side_b_stats,
        side_a_ships=[ship_a],
        side_b_ships=[ship_b],
        db=db_session,
        game_id=game.id,
    )

    rep_result = await db_session.execute(
        select(GameReputationTile).where(
            GameReputationTile.game_id == game.id,
            GameReputationTile.awarded_to_player_id == player1.id,
        )
    )
    awarded = list(rep_result.scalars().all())
    assert len(awarded) == 1  # 1 player ship destroyed = 1 reputation tile


# ---------------------------------------------------------------------------
# Combat draw: no reputation tiles for either side
# ---------------------------------------------------------------------------

async def test_combat_draw_awards_no_reputation_tiles(db_session: AsyncSession):
    """A combat draw (both sides survive after max rounds) awards no tiles to either side."""
    from app.services.combat_service import _apply_combat_results

    user1 = await _make_user(db_session, "alice")
    user2 = await _make_user(db_session, "bob")
    game = await _make_game(db_session)
    player1 = await _make_player(db_session, game.id, user1.id)
    player2 = await _make_player(db_session, game.id, user2.id)
    hex_tile = await _make_hex(db_session, game.id)

    await initialize_reputation_deck(db_session, game.id)

    ship_a = Ship(
        game_id=game.id, player_id=player1.id,
        ship_type="interceptor", hex_tile_id=hex_tile.id,
        hp_remaining=1, is_ancient=False,
    )
    ship_b = Ship(
        game_id=game.id, player_id=player2.id,
        ship_type="interceptor", hex_tile_id=hex_tile.id,
        hp_remaining=1, is_ancient=False,
    )
    db_session.add(ship_a)
    db_session.add(ship_b)
    await db_session.flush()

    # Both sides survive (draw — neither current_hp reaches 0)
    side_a_stats = [CombatShipStats(
        ship_id=ship_a.id, player_id=player1.id, ship_type="interceptor",
        max_hp=1, current_hp=1,  # survived
        initiative=2, computer_accuracy=0, shield_value=0, is_ancient=False,
    )]
    side_b_stats = [CombatShipStats(
        ship_id=ship_b.id, player_id=player2.id, ship_type="interceptor",
        max_hp=1, current_hp=1,  # also survived — draw
        initiative=2, computer_accuracy=0, shield_value=0, is_ancient=False,
    )]

    await _apply_combat_results(
        side_a_stats=side_a_stats,
        side_b_stats=side_b_stats,
        side_a_ships=[ship_a],
        side_b_ships=[ship_b],
        db=db_session,
        game_id=game.id,
    )

    # Neither side should have earned reputation tiles
    total_result = await db_session.execute(
        select(GameReputationTile).where(
            GameReputationTile.game_id == game.id,
            GameReputationTile.is_drawn == True,  # noqa: E712
        )
    )
    drawn = list(total_result.scalars().all())
    assert len(drawn) == 0


# ---------------------------------------------------------------------------
# Retreat: retreated ships excluded from combat → no reputation earned
# ---------------------------------------------------------------------------

async def test_retreat_ship_no_reputation_tiles_earned(db_session: AsyncSession):
    """Retreating all ships from a hex means no combat and no reputation tiles.

    If a player retreats all their ships before resolve_combat_for_game runs,
    the contested hex becomes uncontested and no combat occurs.  No reputation
    tiles are awarded to either side because no ships were destroyed.
    """
    from app.services.combat_service import _apply_combat_results

    user1 = await _make_user(db_session, "alice")
    user2 = await _make_user(db_session, "bob")
    game = await _make_game(db_session)
    player1 = await _make_player(db_session, game.id, user1.id)
    player2 = await _make_player(db_session, game.id, user2.id)
    hex_tile = await _make_hex(db_session, game.id)

    await initialize_reputation_deck(db_session, game.id)

    # player1 retreated their ship (both ships survived — draw case used to
    # model "retreat before combat": no destroyed ships → no tiles)
    ship_a = Ship(
        game_id=game.id, player_id=player1.id,
        ship_type="interceptor", hex_tile_id=hex_tile.id,
        hp_remaining=1, is_ancient=False,
    )
    ship_b = Ship(
        game_id=game.id, player_id=player2.id,
        ship_type="interceptor", hex_tile_id=hex_tile.id,
        hp_remaining=1, is_ancient=False,
    )
    db_session.add(ship_a)
    db_session.add(ship_b)
    await db_session.flush()

    # Simulate: player1's ship retreated before combat — still alive (hp=1),
    # but the key fact is that no ships were destroyed.  When no ships reach
    # hp=0, _apply_combat_results awards zero reputation tiles.
    side_a_stats = [CombatShipStats(
        ship_id=ship_a.id, player_id=player1.id, ship_type="interceptor",
        max_hp=1, current_hp=1,
        initiative=1, computer_accuracy=0, shield_value=0, is_ancient=False,
    )]
    side_b_stats = [CombatShipStats(
        ship_id=ship_b.id, player_id=player2.id, ship_type="interceptor",
        max_hp=1, current_hp=1,
        initiative=2, computer_accuracy=0, shield_value=0, is_ancient=False,
    )]

    await _apply_combat_results(
        side_a_stats=side_a_stats,
        side_b_stats=side_b_stats,
        side_a_ships=[ship_a],
        side_b_ships=[ship_b],
        db=db_session,
        game_id=game.id,
    )

    for pid in (player1.id, player2.id):
        rep_result = await db_session.execute(
            select(GameReputationTile).where(
                GameReputationTile.game_id == game.id,
                GameReputationTile.awarded_to_player_id == pid,
            )
        )
        assert len(list(rep_result.scalars().all())) == 0


# ---------------------------------------------------------------------------
# VP-bearing discovery tile storage: orbital VP via structure, not vp_awarded
# ---------------------------------------------------------------------------

async def test_orbital_vp_via_structure_not_discovery_vp(db_session: AsyncSession):
    """Orbital discovery tile VP is tracked in HexStructure (structure_vp),
    not via DiscoveryTile.vp_awarded (discovery_vp).

    This prevents double-counting: the orbital creates a HexStructure row whose
    VP is summed by calculate_structure_vp, while calculate_discovery_vp sums
    DiscoveryTile.vp_awarded which stays 0 for orbitals.
    """
    from app.services.victory_service import calculate_discovery_vp, calculate_structure_vp

    user = await _make_user(db_session)
    game = await _make_game(db_session)
    player = await _make_player(db_session, game.id, user.id)
    hex_tile = await _make_hex(db_session, game.id, owner_player_id=player.id)

    tile = await _make_discovery_tile_in_db(
        db_session, game.id, "disc_orbital_1", 0, player.id, hex_tile.id, is_drawn=True
    )
    await apply_discovery_effect(db_session, player.id, tile, game.id)

    # discovery_vp should remain 0 (vp_awarded is not set for orbitals)
    disc_vp = await calculate_discovery_vp(db_session, player.id, game.id)
    assert disc_vp == 0

    # structure_vp should be 1 (the HexStructure orbital row scores 1 VP)
    struct_vp = await calculate_structure_vp(db_session, player.id, game.id)
    assert struct_vp == 1


# ---------------------------------------------------------------------------
# No direct vp_count modification in combat
# ---------------------------------------------------------------------------

async def test_combat_does_not_directly_modify_vp_count(db_session: AsyncSession):
    """combat _apply_combat_results must not directly modify player.vp_count.

    VP from combat is captured via reputation tiles and counted at game end
    by calculate_final_vp, never by direct mutation of Player.vp_count.
    """
    from app.models.player import Player as PlayerModel
    from app.services.combat_service import _apply_combat_results

    user1 = await _make_user(db_session, "alice")
    user2 = await _make_user(db_session, "bob")
    game = await _make_game(db_session)
    player1 = await _make_player(db_session, game.id, user1.id)
    player2 = await _make_player(db_session, game.id, user2.id)
    hex_tile = await _make_hex(db_session, game.id)

    await initialize_reputation_deck(db_session, game.id)

    ship_a = Ship(
        game_id=game.id, player_id=player1.id,
        ship_type="interceptor", hex_tile_id=hex_tile.id,
        hp_remaining=1, is_ancient=False,
    )
    ship_b = Ship(
        game_id=game.id, player_id=player2.id,
        ship_type="interceptor", hex_tile_id=hex_tile.id,
        hp_remaining=0, is_ancient=False,
    )
    db_session.add(ship_a)
    db_session.add(ship_b)
    await db_session.flush()

    # Record vp_count before combat
    p1_before_result = await db_session.execute(
        select(PlayerModel).where(PlayerModel.id == player1.id)
    )
    p1 = p1_before_result.scalar_one()
    vp_before = p1.vp_count

    side_a_stats = [CombatShipStats(
        ship_id=ship_a.id, player_id=player1.id, ship_type="interceptor",
        max_hp=1, current_hp=1,
        initiative=2, computer_accuracy=0, shield_value=0, is_ancient=False,
    )]
    side_b_stats = [CombatShipStats(
        ship_id=ship_b.id, player_id=player2.id, ship_type="interceptor",
        max_hp=1, current_hp=0,
        initiative=1, computer_accuracy=0, shield_value=0, is_ancient=False,
    )]

    await _apply_combat_results(
        side_a_stats=side_a_stats,
        side_b_stats=side_b_stats,
        side_a_ships=[ship_a],
        side_b_ships=[ship_b],
        db=db_session,
        game_id=game.id,
    )

    await db_session.refresh(p1)
    # vp_count must be unchanged — VP from combat goes to reputation tiles only
    assert p1.vp_count == vp_before

    # Confirm reputation tile was drawn (so the kill was recorded correctly)
    rep_result = await db_session.execute(
        select(GameReputationTile).where(
            GameReputationTile.game_id == game.id,
            GameReputationTile.awarded_to_player_id == player1.id,
        )
    )
    assert len(list(rep_result.scalars().all())) == 1


# ---------------------------------------------------------------------------
# get_unresolved_discovery_tiles
# ---------------------------------------------------------------------------

async def test_get_unresolved_discovery_tiles_returns_pending(db_session: AsyncSession):
    """get_unresolved_discovery_tiles returns only tiles with is_resolved=False."""
    from app.services.discovery_service import get_unresolved_discovery_tiles

    user = await _make_user(db_session)
    game = await _make_game(db_session)
    player = await _make_player(db_session, game.id, user.id)
    await _make_resources(db_session, player.id)
    hex_tile = await _make_hex(db_session, game.id)

    # A money tile — resolves immediately
    money_tile = await _make_discovery_tile_in_db(
        db_session, game.id, "disc_money_2a", 0, player.id, hex_tile.id, is_drawn=True
    )
    await apply_discovery_effect(db_session, player.id, money_tile, game.id)

    # A graviton_source tile — stays unresolved pending blueprint installation
    grav_tile = await _make_discovery_tile_in_db(
        db_session, game.id, "disc_graviton_source", 1, player.id, hex_tile.id, is_drawn=True
    )
    await apply_discovery_effect(db_session, player.id, grav_tile, game.id)

    unresolved = await get_unresolved_discovery_tiles(db_session, game.id, player.id)

    assert len(unresolved) == 1
    assert unresolved[0]["effect_type"] == "graviton_source"
    assert unresolved[0]["stored_part_id"] == "graviton_source"


async def test_get_unresolved_discovery_tiles_empty_when_all_resolved(db_session: AsyncSession):
    """get_unresolved_discovery_tiles returns an empty list when no tiles are pending."""
    from app.services.discovery_service import get_unresolved_discovery_tiles

    user = await _make_user(db_session)
    game = await _make_game(db_session)
    player = await _make_player(db_session, game.id, user.id)
    await _make_resources(db_session, player.id, money=5)
    hex_tile = await _make_hex(db_session, game.id)

    tile = await _make_discovery_tile_in_db(
        db_session, game.id, "disc_money_2a", 0, player.id, hex_tile.id, is_drawn=True
    )
    await apply_discovery_effect(db_session, player.id, tile, game.id)

    unresolved = await get_unresolved_discovery_tiles(db_session, game.id, player.id)
    assert unresolved == []


async def test_get_unresolved_tiles_only_for_owning_player(db_session: AsyncSession):
    """get_unresolved_discovery_tiles only returns tiles for the specified player."""
    from app.services.discovery_service import get_unresolved_discovery_tiles

    user1 = await _make_user(db_session, "alice")
    user2 = await _make_user(db_session, "bob")
    game = await _make_game(db_session)
    player1 = await _make_player(db_session, game.id, user1.id)
    player2 = await _make_player(db_session, game.id, user2.id)
    hex_tile = await _make_hex(db_session, game.id)

    # player1 gets a rare_technology tile (deferred)
    tile = await _make_discovery_tile_in_db(
        db_session, game.id, "disc_rare_technology", 0, player1.id, hex_tile.id, is_drawn=True
    )
    await apply_discovery_effect(db_session, player1.id, tile, game.id)

    # player2 has no tiles
    p1_unresolved = await get_unresolved_discovery_tiles(db_session, game.id, player1.id)
    p2_unresolved = await get_unresolved_discovery_tiles(db_session, game.id, player2.id)

    assert len(p1_unresolved) == 1
    assert p1_unresolved[0]["effect_type"] == "rare_technology"
    assert len(p2_unresolved) == 0
