"""Rules-accurate tests for Task 16: Round End, End Game Trigger, and Final Scoring."""

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.discovery_tile import DiscoveryTile
from app.models.enums import GameStatus
from app.models.game import Game
from app.models.hex_structure import HexStructure
from app.models.hex_tile import HexTile, TileType
from app.models.planet_population import PlanetPopulation
from app.models.player import Player
from app.models.player_resources import PlayerResources
from app.models.player_technology import PlayerTechnology
from app.models.reputation_tile import GameReputationTile
from app.models.ship import Ship
from app.models.ship_blueprint import ShipBlueprint
from app.models.user import User
from app.services.victory_service import (
    calculate_diplomacy_vp,
    calculate_discovery_vp,
    calculate_faction_bonus_vp,
    calculate_final_vp,
    calculate_reputation_vp,
    calculate_sector_vp,
    calculate_structure_vp,
    calculate_tech_vp,
    calculate_traitor_penalty,
    determine_winner,
    finalize_game,
)

pytestmark = pytest.mark.rules


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


async def _make_user(db: AsyncSession, username: str = "alice") -> User:
    user = User(username=username, email=f"{username}@test.com", hashed_password="x")
    db.add(user)
    await db.flush()
    return user


async def _make_game(db: AsyncSession, current_round: int = 8) -> Game:
    host = await _make_user(db, username="host")
    game = Game(
        name="Test",
        status=GameStatus.active,
        host_user_id=host.id,
        max_players=4,
        current_round=current_round,
    )
    db.add(game)
    await db.flush()
    return game


async def _make_player(
    db: AsyncSession, game_id: int, user_id: int, turn_order: int = 1
) -> Player:
    p = Player(game_id=game_id, user_id=user_id, turn_order=turn_order)
    db.add(p)
    await db.flush()
    return p


async def _make_resources(
    db: AsyncSession, player_id: int, money: int = 10
) -> PlayerResources:
    res = PlayerResources(
        player_id=player_id,
        money=money,
        science=5,
        materials=5,
        population_cubes={},
        influence_discs_total=9,
        influence_discs_used=0,
    )
    db.add(res)
    await db.flush()
    return res


async def _make_hex(
    db: AsyncSession,
    game_id: int,
    owner_player_id: int | None = None,
    q: int = 0,
    r: int = 0,
    tile_template_id: str | None = None,
) -> HexTile:
    h = HexTile(
        game_id=game_id,
        q=q,
        r=r,
        tile_type=TileType.inner,
        is_explored=True,
        owner_player_id=owner_player_id,
        tile_template_id=tile_template_id,
    )
    db.add(h)
    await db.flush()
    return h


async def _make_reputation_tile(
    db: AsyncSession,
    game_id: int,
    player_id: int,
    rep_id: str = "rep_2_a",  # 2 VP
    draw_order: int = 0,
) -> GameReputationTile:
    tile = GameReputationTile(
        game_id=game_id,
        reputation_template_id=rep_id,
        draw_order=draw_order,
        is_drawn=True,
        awarded_to_player_id=player_id,
    )
    db.add(tile)
    await db.flush()
    return tile


async def _make_discovery_tile(
    db: AsyncSession,
    game_id: int,
    player_id: int,
    vp_awarded: int = 1,
    draw_order: int = 0,
) -> DiscoveryTile:
    tile = DiscoveryTile(
        game_id=game_id,
        discovery_template_id="orbital",
        draw_order=draw_order,
        is_drawn=True,
        drawn_by_player_id=player_id,
        is_resolved=True,
        resolution_effect="orbital",
        vp_awarded=vp_awarded,
    )
    db.add(tile)
    await db.flush()
    return tile


# ---------------------------------------------------------------------------
# Sector VP (printed tile VP)
# ---------------------------------------------------------------------------


async def test_sector_vp_uses_printed_vp_from_template(db_session: AsyncSession):
    """Tile template I01 has printed_vp=2; one owned tile → 2 VP."""
    user = await _make_user(db_session)
    game = await _make_game(db_session)
    player = await _make_player(db_session, game.id, user.id)

    await _make_hex(db_session, game.id, owner_player_id=player.id, q=0, r=0, tile_template_id="I01")
    vp = await calculate_sector_vp(db_session, player.id, game.id)
    assert vp == 2


async def test_sector_vp_no_template_gives_zero(db_session: AsyncSession):
    """Tiles without a template ID score 0 VP."""
    user = await _make_user(db_session)
    game = await _make_game(db_session)
    player = await _make_player(db_session, game.id, user.id)

    await _make_hex(db_session, game.id, owner_player_id=player.id)
    vp = await calculate_sector_vp(db_session, player.id, game.id)
    assert vp == 0


async def test_sector_vp_galactic_center_four_vp(db_session: AsyncSession):
    """Galactic center tile (GC) has printed_vp=4."""
    user = await _make_user(db_session)
    game = await _make_game(db_session)
    player = await _make_player(db_session, game.id, user.id)

    await _make_hex(db_session, game.id, owner_player_id=player.id, q=0, r=0, tile_template_id="GC")
    vp = await calculate_sector_vp(db_session, player.id, game.id)
    assert vp == 4


async def test_sector_vp_multiple_tiles(db_session: AsyncSession):
    """Two I01 tiles (2 VP each) → 4 VP total."""
    user = await _make_user(db_session)
    game = await _make_game(db_session)
    player = await _make_player(db_session, game.id, user.id)

    await _make_hex(db_session, game.id, owner_player_id=player.id, q=0, r=0, tile_template_id="I01")
    await _make_hex(db_session, game.id, owner_player_id=player.id, q=1, r=0, tile_template_id="I01")
    vp = await calculate_sector_vp(db_session, player.id, game.id)
    assert vp == 4


async def test_sector_vp_excludes_other_player_tiles(db_session: AsyncSession):
    u1 = await _make_user(db_session, "alice")
    u2 = await _make_user(db_session, "bob")
    game = await _make_game(db_session)
    p1 = await _make_player(db_session, game.id, u1.id, 1)
    p2 = await _make_player(db_session, game.id, u2.id, 2)

    await _make_hex(db_session, game.id, owner_player_id=p1.id, q=0, r=0, tile_template_id="GC")
    await _make_hex(db_session, game.id, owner_player_id=p2.id, q=1, r=0, tile_template_id="I01")

    assert await calculate_sector_vp(db_session, p1.id, game.id) == 4
    assert await calculate_sector_vp(db_session, p2.id, game.id) == 2


# ---------------------------------------------------------------------------
# Reputation tile VP
# ---------------------------------------------------------------------------


async def test_reputation_vp_awarded_tiles(db_session: AsyncSession):
    user = await _make_user(db_session)
    game = await _make_game(db_session)
    player = await _make_player(db_session, game.id, user.id)

    # rep_2_a = 2 VP, rep_3_a = 3 VP
    await _make_reputation_tile(db_session, game.id, player.id, "rep_2_a", 0)
    await _make_reputation_tile(db_session, game.id, player.id, "rep_3_a", 1)
    vp = await calculate_reputation_vp(db_session, player.id, game.id)
    assert vp == 5


async def test_reputation_vp_unawarded_tile_not_counted(db_session: AsyncSession):
    user = await _make_user(db_session)
    game = await _make_game(db_session)
    player = await _make_player(db_session, game.id, user.id)

    # Tile in deck but not yet awarded
    tile = GameReputationTile(
        game_id=game.id,
        reputation_template_id="rep_4_a",
        draw_order=0,
        is_drawn=False,
        awarded_to_player_id=None,
    )
    db_session.add(tile)
    await db_session.flush()

    vp = await calculate_reputation_vp(db_session, player.id, game.id)
    assert vp == 0


async def test_reputation_vp_one_vp_tile(db_session: AsyncSession):
    user = await _make_user(db_session)
    game = await _make_game(db_session)
    player = await _make_player(db_session, game.id, user.id)

    await _make_reputation_tile(db_session, game.id, player.id, "rep_1_a", 0)
    vp = await calculate_reputation_vp(db_session, player.id, game.id)
    assert vp == 1


# ---------------------------------------------------------------------------
# Discovery tile VP
# ---------------------------------------------------------------------------


async def test_discovery_vp_resolved_tile(db_session: AsyncSession):
    user = await _make_user(db_session)
    game = await _make_game(db_session)
    player = await _make_player(db_session, game.id, user.id)

    await _make_discovery_tile(db_session, game.id, player.id, vp_awarded=1)
    vp = await calculate_discovery_vp(db_session, player.id, game.id)
    assert vp == 1


async def test_discovery_vp_unresolved_tile_not_counted(db_session: AsyncSession):
    user = await _make_user(db_session)
    game = await _make_game(db_session)
    player = await _make_player(db_session, game.id, user.id)

    tile = DiscoveryTile(
        game_id=game.id,
        discovery_template_id="orbital",
        draw_order=0,
        is_drawn=True,
        drawn_by_player_id=player.id,
        is_resolved=False,
        vp_awarded=1,
    )
    db_session.add(tile)
    await db_session.flush()

    vp = await calculate_discovery_vp(db_session, player.id, game.id)
    assert vp == 0


async def test_discovery_vp_multiple_tiles(db_session: AsyncSession):
    user = await _make_user(db_session)
    game = await _make_game(db_session)
    player = await _make_player(db_session, game.id, user.id)

    await _make_discovery_tile(db_session, game.id, player.id, vp_awarded=1, draw_order=0)
    await _make_discovery_tile(db_session, game.id, player.id, vp_awarded=1, draw_order=1)
    vp = await calculate_discovery_vp(db_session, player.id, game.id)
    assert vp == 2


# ---------------------------------------------------------------------------
# Structure VP (orbital / monolith)
# ---------------------------------------------------------------------------


async def test_structure_vp_orbital_gives_one_vp(db_session: AsyncSession):
    user = await _make_user(db_session)
    game = await _make_game(db_session)
    player = await _make_player(db_session, game.id, user.id)
    hex_tile = await _make_hex(db_session, game.id, owner_player_id=player.id)

    structure = HexStructure(
        hex_tile_id=hex_tile.id,
        owner_player_id=player.id,
        structure_type="orbital",
    )
    db_session.add(structure)
    await db_session.flush()

    vp = await calculate_structure_vp(db_session, player.id, game.id)
    assert vp == 1


async def test_structure_vp_monolith_gives_two_vp(db_session: AsyncSession):
    user = await _make_user(db_session)
    game = await _make_game(db_session)
    player = await _make_player(db_session, game.id, user.id)
    hex_tile = await _make_hex(db_session, game.id, owner_player_id=player.id)

    structure = HexStructure(
        hex_tile_id=hex_tile.id,
        owner_player_id=player.id,
        structure_type="monolith",
    )
    db_session.add(structure)
    await db_session.flush()

    vp = await calculate_structure_vp(db_session, player.id, game.id)
    assert vp == 2


async def test_structure_vp_multiple_structures(db_session: AsyncSession):
    """1 orbital + 1 monolith = 3 VP."""
    user = await _make_user(db_session)
    game = await _make_game(db_session)
    player = await _make_player(db_session, game.id, user.id)
    h1 = await _make_hex(db_session, game.id, owner_player_id=player.id, q=0, r=0)
    h2 = await _make_hex(db_session, game.id, owner_player_id=player.id, q=1, r=0)

    db_session.add(HexStructure(hex_tile_id=h1.id, owner_player_id=player.id, structure_type="orbital"))
    db_session.add(HexStructure(hex_tile_id=h2.id, owner_player_id=player.id, structure_type="monolith"))
    await db_session.flush()

    vp = await calculate_structure_vp(db_session, player.id, game.id)
    assert vp == 3


# ---------------------------------------------------------------------------
# Tech VP
# ---------------------------------------------------------------------------


async def test_tech_vp_monolith(db_session: AsyncSession):
    # monolith tech has no vp effect — VP comes from placed structures via calculate_structure_vp
    user = await _make_user(db_session)
    game = await _make_game(db_session)
    player = await _make_player(db_session, game.id, user.id)
    db_session.add(PlayerTechnology(player_id=player.id, tech_id="monolith", acquired_round=1))
    await db_session.flush()

    vp = await calculate_tech_vp(db_session, player.id)
    assert vp == 0


async def test_tech_vp_no_vp_tech(db_session: AsyncSession):
    user = await _make_user(db_session)
    game = await _make_game(db_session)
    player = await _make_player(db_session, game.id, user.id)
    db_session.add(PlayerTechnology(player_id=player.id, tech_id="improved_hull", acquired_round=1))
    await db_session.flush()

    vp = await calculate_tech_vp(db_session, player.id)
    assert vp == 0


# ---------------------------------------------------------------------------
# Diplomacy VP
# ---------------------------------------------------------------------------


async def test_diplomacy_vp_active_relation(db_session: AsyncSession):
    from app.services.diplomacy_service import accept_diplomacy, propose_diplomacy

    u1 = await _make_user(db_session, "alice")
    u2 = await _make_user(db_session, "bob")
    game = await _make_game(db_session)
    p1 = await _make_player(db_session, game.id, u1.id, 1)
    p2 = await _make_player(db_session, game.id, u2.id, 2)

    r = await propose_diplomacy(game.id, p1.id, p2.id, round_number=1, db=db_session)
    await accept_diplomacy(game.id, p2.id, r.id, round_number=1, db=db_session)

    vp = await calculate_diplomacy_vp(db_session, p1.id, game.id)
    assert vp == 1


async def test_diplomacy_vp_no_relations(db_session: AsyncSession):
    user = await _make_user(db_session)
    game = await _make_game(db_session)
    player = await _make_player(db_session, game.id, user.id)

    vp = await calculate_diplomacy_vp(db_session, player.id, game.id)
    assert vp == 0


# ---------------------------------------------------------------------------
# Traitor penalty
# ---------------------------------------------------------------------------


async def test_traitor_penalty_default_zero(db_session: AsyncSession):
    """Base rules: TRAITOR_VP_PENALTY = 0; traitor token costs no VP."""
    user = await _make_user(db_session)
    game = await _make_game(db_session)
    player = await _make_player(db_session, game.id, user.id)
    player.traitor_token = True
    await db_session.flush()

    penalty = await calculate_traitor_penalty(db_session, player.id)
    assert penalty == 0


async def test_traitor_penalty_without_token(db_session: AsyncSession):
    user = await _make_user(db_session)
    game = await _make_game(db_session)
    player = await _make_player(db_session, game.id, user.id)

    penalty = await calculate_traitor_penalty(db_session, player.id)
    assert penalty == 0


# ---------------------------------------------------------------------------
# Full calculate_final_vp
# ---------------------------------------------------------------------------


async def test_final_vp_combines_all_sources(db_session: AsyncSession):
    """Full scoring: sector + reputation + discovery + structure + tech + diplomacy."""
    from app.services.diplomacy_service import accept_diplomacy, propose_diplomacy

    u1 = await _make_user(db_session, "alice")
    u2 = await _make_user(db_session, "bob")
    game = await _make_game(db_session)
    p1 = await _make_player(db_session, game.id, u1.id, 1)
    p2 = await _make_player(db_session, game.id, u2.id, 2)

    # sector: 1 tile with "I01" = 2 VP
    h = await _make_hex(db_session, game.id, owner_player_id=p1.id, q=0, r=0, tile_template_id="I01")
    # reputation: 1 tile rep_2_a = 2 VP
    await _make_reputation_tile(db_session, game.id, p1.id, "rep_2_a", 0)
    # discovery: 1 orbital tile = 1 VP
    await _make_discovery_tile(db_session, game.id, p1.id, vp_awarded=1)
    # structure: 1 monolith = 2 VP
    db_session.add(HexStructure(hex_tile_id=h.id, owner_player_id=p1.id, structure_type="monolith"))
    # tech: monolith = 2 VP
    db_session.add(PlayerTechnology(player_id=p1.id, tech_id="monolith", acquired_round=1))
    # diplomacy: active relation = 1 VP
    r = await propose_diplomacy(game.id, p1.id, p2.id, round_number=1, db=db_session)
    await accept_diplomacy(game.id, p2.id, r.id, round_number=1, db=db_session)
    await db_session.flush()

    players = await calculate_final_vp(db_session, game)
    await db_session.refresh(p1)

    assert p1.vp_count == 8  # 2+2+1+2+0+1+0 (no faction_id → 0 faction_bonus; monolith tech has no vp effect; VP from structure)
    bd = p1.score_breakdown
    assert bd["sector"] == 2
    assert bd["reputation"] == 2
    assert bd["discovery"] == 1
    assert bd["structure"] == 2
    assert bd["tech"] == 0
    assert bd["diplomacy"] == 1
    assert bd["total"] == 8
    # sorted by vp desc, p1 should be first
    assert players[0].id == p1.id


async def test_final_vp_score_breakdown_key_set(db_session: AsyncSession):
    """score_breakdown always present with all keys after finalization."""
    user = await _make_user(db_session)
    game = await _make_game(db_session)
    player = await _make_player(db_session, game.id, user.id)

    await calculate_final_vp(db_session, game)
    await db_session.refresh(player)

    keys = {"sector", "reputation", "discovery", "structure", "tech", "diplomacy", "faction_bonus", "traitor_penalty", "total"}
    assert keys.issubset(set(player.score_breakdown.keys()))


# ---------------------------------------------------------------------------
# End-game trigger (turn_engine already handles round 8 limit)
# ---------------------------------------------------------------------------


async def test_finalize_game_sets_status_finished(db_session: AsyncSession):
    user = await _make_user(db_session)
    game = await _make_game(db_session, current_round=8)
    await _make_player(db_session, game.id, user.id)

    await finalize_game(db_session, game)
    await db_session.refresh(game)
    assert game.status == GameStatus.finished


async def test_finalize_game_returns_winner(db_session: AsyncSession):
    u1 = await _make_user(db_session, "alice")
    u2 = await _make_user(db_session, "bob")
    game = await _make_game(db_session, current_round=8)
    p1 = await _make_player(db_session, game.id, u1.id, 1)
    await _make_player(db_session, game.id, u2.id, 2)

    # p1 has galactic center (4 VP), p2 has nothing
    await _make_hex(db_session, game.id, owner_player_id=p1.id, q=0, r=0, tile_template_id="GC")
    await db_session.flush()

    winner = await finalize_game(db_session, game)
    assert winner is not None
    assert winner.id == p1.id


# ---------------------------------------------------------------------------
# Tiebreaker
# ---------------------------------------------------------------------------


async def test_tiebreaker_most_money_wins(db_session: AsyncSession):
    u1 = await _make_user(db_session, "alice")
    u2 = await _make_user(db_session, "bob")
    game = await _make_game(db_session)
    p1 = await _make_player(db_session, game.id, u1.id, 1)
    p2 = await _make_player(db_session, game.id, u2.id, 2)
    # Give both same VP (5 money each)
    p1.vp_count = 5
    p2.vp_count = 5
    await _make_resources(db_session, p1.id, money=3)
    await _make_resources(db_session, p2.id, money=10)
    await db_session.flush()

    winner = await determine_winner(db_session, [p1, p2])
    assert winner is not None
    assert winner.id == p2.id  # p2 has more money


async def test_no_tie_highest_vp_wins(db_session: AsyncSession):
    u1 = await _make_user(db_session, "alice")
    u2 = await _make_user(db_session, "bob")
    game = await _make_game(db_session)
    p1 = await _make_player(db_session, game.id, u1.id, 1)
    p2 = await _make_player(db_session, game.id, u2.id, 2)
    p1.vp_count = 12
    p2.vp_count = 8
    await db_session.flush()

    winner = await determine_winner(db_session, [p1, p2])
    assert winner.id == p1.id


async def test_no_players_returns_none(db_session: AsyncSession):
    winner = await determine_winner(db_session, [])
    assert winner is None


# ---------------------------------------------------------------------------
# Faction bonus VP — per-faction scoring rules
# ---------------------------------------------------------------------------


async def test_faction_bonus_no_faction_id_is_zero(db_session: AsyncSession):
    """Players without a faction_id score 0 faction bonus VP."""
    user = await _make_user(db_session)
    game = await _make_game(db_session)
    player = await _make_player(db_session, game.id, user.id)
    assert player.faction_id is None

    bonus = await calculate_faction_bonus_vp(db_session, player, game.id)
    assert bonus == 0


async def test_faction_bonus_terran_directorate_zero(db_session: AsyncSession):
    """Terran Directorate bonus = standard diplomacy VP (already counted); extra = 0."""
    user = await _make_user(db_session)
    game = await _make_game(db_session)
    player = await _make_player(db_session, game.id, user.id)
    player.faction_id = "terran_directorate"
    await db_session.flush()

    bonus = await calculate_faction_bonus_vp(db_session, player, game.id)
    assert bonus == 0


async def test_faction_bonus_eridani_empire_money(db_session: AsyncSession):
    """Eridani Empire scores 1 VP per 3 money remaining (floor division)."""
    user = await _make_user(db_session)
    game = await _make_game(db_session)
    player = await _make_player(db_session, game.id, user.id)
    player.faction_id = "eridani_empire"
    await _make_resources(db_session, player.id, money=9)
    await db_session.flush()

    bonus = await calculate_faction_bonus_vp(db_session, player, game.id)
    assert bonus == 3  # 9 // 3 = 3


async def test_faction_bonus_eridani_empire_floor_division(db_session: AsyncSession):
    """Money not divisible by 3 is rounded down."""
    user = await _make_user(db_session)
    game = await _make_game(db_session)
    player = await _make_player(db_session, game.id, user.id)
    player.faction_id = "eridani_empire"
    await _make_resources(db_session, player.id, money=7)
    await db_session.flush()

    bonus = await calculate_faction_bonus_vp(db_session, player, game.id)
    assert bonus == 2  # 7 // 3 = 2


async def test_faction_bonus_hydran_progress_category_threshold(db_session: AsyncSession):
    """Hydran Progress scores 1 VP per tech category with 3+ technologies."""
    user = await _make_user(db_session)
    game = await _make_game(db_session)
    player = await _make_player(db_session, game.id, user.id)
    player.faction_id = "hydran_progress"
    # 3 military techs → 1 VP; 2 grid techs → 0 VP (only 2, not 3)
    for tech_id in ("improved_hull", "phase_shield", "gauss_shield"):
        db_session.add(PlayerTechnology(player_id=player.id, tech_id=tech_id, acquired_round=1))
    for tech_id in ("nuclear_drive", "fusion_drive"):
        db_session.add(PlayerTechnology(player_id=player.id, tech_id=tech_id, acquired_round=1))
    await db_session.flush()

    bonus = await calculate_faction_bonus_vp(db_session, player, game.id)
    assert bonus == 1  # only military reaches 3


async def test_faction_bonus_orion_hegemony_high_rep_tiles(db_session: AsyncSession):
    """Orion Hegemony scores 1 VP per awarded reputation tile with value >= 3."""
    user = await _make_user(db_session)
    game = await _make_game(db_session)
    player = await _make_player(db_session, game.id, user.id)
    player.faction_id = "orion_hegemony"
    # One low tile (2 VP) and two high tiles (3 VP, 4 VP)
    await _make_reputation_tile(db_session, game.id, player.id, "rep_2_a", 0)
    await _make_reputation_tile(db_session, game.id, player.id, "rep_3_a", 1)
    await _make_reputation_tile(db_session, game.id, player.id, "rep_4_a", 2)
    await db_session.flush()

    bonus = await calculate_faction_bonus_vp(db_session, player, game.id)
    assert bonus == 2  # rep_3_a and rep_4_a count; rep_2_a does not


async def test_faction_bonus_exiles_controls_galactic_center(db_session: AsyncSession):
    """Exiles score 2 VP when they control the Galactic Center."""
    user = await _make_user(db_session)
    game = await _make_game(db_session)
    player = await _make_player(db_session, game.id, user.id)
    player.faction_id = "exiles"
    await _make_hex(db_session, game.id, owner_player_id=player.id, q=0, r=0, tile_template_id="GC")
    await db_session.flush()

    bonus = await calculate_faction_bonus_vp(db_session, player, game.id)
    assert bonus == 2


async def test_faction_bonus_exiles_no_galactic_center(db_session: AsyncSession):
    """Exiles score 0 VP when they do not control the Galactic Center."""
    user = await _make_user(db_session)
    game = await _make_game(db_session)
    player = await _make_player(db_session, game.id, user.id)
    player.faction_id = "exiles"
    await db_session.flush()

    bonus = await calculate_faction_bonus_vp(db_session, player, game.id)
    assert bonus == 0


async def test_faction_bonus_the_enlightened_categories_and_rare(db_session: AsyncSession):
    """The Enlightened score 1 VP per standard tech category present, +1 VP for owning rare tech.

    Rare technology is NOT counted as a standard category — it provides the flat +1 bonus.
    Standard categories are: military, grid, nano.
    """
    user = await _make_user(db_session)
    game = await _make_game(db_session)
    player = await _make_player(db_session, game.id, user.id)
    player.faction_id = "the_enlightened"
    # 1 military, 1 grid, 1 rare → 2 standard categories (military, grid) + 1 rare bonus = 3 VP
    db_session.add(PlayerTechnology(player_id=player.id, tech_id="improved_hull", acquired_round=1))
    db_session.add(PlayerTechnology(player_id=player.id, tech_id="nuclear_drive", acquired_round=1))
    db_session.add(PlayerTechnology(player_id=player.id, tech_id="cloaking_device", acquired_round=1))
    await db_session.flush()

    bonus = await calculate_faction_bonus_vp(db_session, player, game.id)
    assert bonus == 3  # military + grid = 2 standard categories + 1 rare bonus


async def test_faction_bonus_the_enlightened_no_rare(db_session: AsyncSession):
    """The Enlightened without rare technology: no rare VP bonus."""
    user = await _make_user(db_session)
    game = await _make_game(db_session)
    player = await _make_player(db_session, game.id, user.id)
    player.faction_id = "the_enlightened"
    # 1 military only → 1 category, no rare bonus
    db_session.add(PlayerTechnology(player_id=player.id, tech_id="improved_hull", acquired_round=1))
    await db_session.flush()

    bonus = await calculate_faction_bonus_vp(db_session, player, game.id)
    assert bonus == 1  # 1 category, no rare


async def test_faction_bonus_included_in_final_vp(db_session: AsyncSession):
    """calculate_final_vp includes faction_bonus in score_breakdown and total."""
    user = await _make_user(db_session)
    game = await _make_game(db_session)
    player = await _make_player(db_session, game.id, user.id)
    player.faction_id = "eridani_empire"
    await _make_resources(db_session, player.id, money=6)
    await db_session.flush()

    await calculate_final_vp(db_session, game)
    await db_session.refresh(player)

    bd = player.score_breakdown
    assert "faction_bonus" in bd
    assert bd["faction_bonus"] == 2  # 6 // 3 = 2
    assert bd["total"] == bd["sector"] + bd["reputation"] + bd["discovery"] + bd["structure"] + bd["tech"] + bd["diplomacy"] + bd["faction_bonus"] + bd["traitor_penalty"]


async def test_faction_bonus_planta_cubes_beyond_eight(db_session: AsyncSession):
    """Planta scores 1 VP for each placed population cube beyond the first 8."""
    user = await _make_user(db_session)
    game = await _make_game(db_session)
    player = await _make_player(db_session, game.id, user.id)
    player.faction_id = "planta"
    hex_tile = await _make_hex(db_session, game.id, owner_player_id=player.id)
    # Place 10 cubes (2 beyond the 8-cube threshold → 2 VP)
    for i in range(10):
        db_session.add(PlanetPopulation(
            hex_tile_id=hex_tile.id,
            planet_slot=i,
            population_type="materials",
            owner_player_id=player.id,
        ))
    await db_session.flush()

    bonus = await calculate_faction_bonus_vp(db_session, player, game.id)
    assert bonus == 2  # 10 - 8 = 2 VP


async def test_faction_bonus_planta_eight_or_fewer_cubes_is_zero(db_session: AsyncSession):
    """Planta scores 0 VP when 8 or fewer population cubes are placed."""
    user = await _make_user(db_session)
    game = await _make_game(db_session)
    player = await _make_player(db_session, game.id, user.id)
    player.faction_id = "planta"
    hex_tile = await _make_hex(db_session, game.id, owner_player_id=player.id)
    for i in range(8):
        db_session.add(PlanetPopulation(
            hex_tile_id=hex_tile.id,
            planet_slot=i,
            population_type="science",
            owner_player_id=player.id,
        ))
    await db_session.flush()

    bonus = await calculate_faction_bonus_vp(db_session, player, game.id)
    assert bonus == 0  # exactly 8 → no bonus


async def test_faction_bonus_descendants_of_draco_ancient_parts(db_session: AsyncSession):
    """Descendants of Draco score 2 VP per ancient ship part installed on blueprints."""
    user = await _make_user(db_session)
    game = await _make_game(db_session)
    player = await _make_player(db_session, game.id, user.id)
    player.faction_id = "descendants_of_draco"
    # Blueprint with 2 ancient parts → 4 VP
    db_session.add(ShipBlueprint(
        player_id=player.id,
        ship_type="interceptor",
        slots=["graviton_source", "ancient_drive", None, None],
        is_valid=True,
    ))
    # Blueprint with 1 ancient part → 2 VP
    db_session.add(ShipBlueprint(
        player_id=player.id,
        ship_type="cruiser",
        slots=["ancient_hull", None, None, None, None],
        is_valid=True,
    ))
    await db_session.flush()

    bonus = await calculate_faction_bonus_vp(db_session, player, game.id)
    assert bonus == 6  # (2 + 1) ancient parts × 2 VP = 6 VP


async def test_faction_bonus_descendants_of_draco_no_ancient_parts(db_session: AsyncSession):
    """Descendants of Draco score 0 VP when no ancient parts are installed."""
    user = await _make_user(db_session)
    game = await _make_game(db_session)
    player = await _make_player(db_session, game.id, user.id)
    player.faction_id = "descendants_of_draco"
    db_session.add(ShipBlueprint(
        player_id=player.id,
        ship_type="interceptor",
        slots=[None, None, None, None],
        is_valid=True,
    ))
    await db_session.flush()

    bonus = await calculate_faction_bonus_vp(db_session, player, game.id)
    assert bonus == 0


async def test_faction_bonus_mechanema_ships_on_board(db_session: AsyncSession):
    """Mechanema score 1 VP per 4 ships currently on the board."""
    user = await _make_user(db_session)
    game = await _make_game(db_session)
    player = await _make_player(db_session, game.id, user.id)
    player.faction_id = "mechanema"
    hex_tile = await _make_hex(db_session, game.id, owner_player_id=player.id)
    # Place 9 ships on board → 9 // 4 = 2 VP
    for _ in range(9):
        db_session.add(Ship(
            game_id=game.id,
            player_id=player.id,
            ship_type="interceptor",
            hex_tile_id=hex_tile.id,
            hp_remaining=1,
            is_ancient=False,
        ))
    await db_session.flush()

    bonus = await calculate_faction_bonus_vp(db_session, player, game.id)
    assert bonus == 2  # 9 // 4 = 2


async def test_faction_bonus_mechanema_fewer_than_four_ships_is_zero(db_session: AsyncSession):
    """Mechanema score 0 VP when fewer than 4 ships are on the board."""
    user = await _make_user(db_session)
    game = await _make_game(db_session)
    player = await _make_player(db_session, game.id, user.id)
    player.faction_id = "mechanema"
    hex_tile = await _make_hex(db_session, game.id, owner_player_id=player.id)
    for _ in range(3):
        db_session.add(Ship(
            game_id=game.id,
            player_id=player.id,
            ship_type="interceptor",
            hex_tile_id=hex_tile.id,
            hp_remaining=1,
            is_ancient=False,
        ))
    await db_session.flush()

    bonus = await calculate_faction_bonus_vp(db_session, player, game.id)
    assert bonus == 0  # 3 // 4 = 0
