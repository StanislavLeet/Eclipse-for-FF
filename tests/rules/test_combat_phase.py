"""Rules-accurate tests for Task 14: Full Combat Phase Engine."""

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.diplomacy import DiplomaticRelation
from app.models.enums import GamePhase, GameStatus
from app.models.game import Game
from app.models.hex_structure import HexStructure
from app.models.hex_tile import HexTile, TileType
from app.models.planet_population import PlanetPopulation
from app.models.player import Player
from app.models.player_resources import PlayerResources
from app.models.ship import Ship
from app.models.ship_blueprint import ShipBlueprint
from app.models.user import User
from app.services.combat_service import (
    CombatShipStats,
    WeaponShot,
    _resolve_combat_at_hex,
    _run_single_battle,
    attack_population_in_hex,
    claim_sector_after_combat,
    repair_all_ships_after_combat,
    resolve_combat_for_game,
    resolve_combat_round,
    retreat_ship,
    run_full_combat,
)
from app.services.discovery_service import initialize_reputation_deck

pytestmark = pytest.mark.rules


async def _make_user(db: AsyncSession, username: str = "alice") -> User:
    user = User(username=username, email=f"{username}@test.com", hashed_password="x")
    db.add(user)
    await db.flush()
    return user


async def _make_game(db: AsyncSession, max_players: int = 3) -> Game:
    game = Game(name="Test", status=GameStatus.active, host_user_id=1, max_players=max_players, current_round=1)
    db.add(game)
    await db.flush()
    return game


async def _make_player(db: AsyncSession, game_id: int, user_id: int, turn_order: int = 1) -> Player:
    p = Player(game_id=game_id, user_id=user_id, turn_order=turn_order)
    db.add(p)
    await db.flush()
    return p


async def _make_resources(
    db: AsyncSession,
    player_id: int,
    influence_discs_total: int = 9,
    influence_discs_used: int = 0,
    population_cubes: dict | None = None,
) -> PlayerResources:
    res = PlayerResources(
        player_id=player_id,
        money=10, science=5, materials=5,
        influence_discs_total=influence_discs_total,
        influence_discs_used=influence_discs_used,
        population_cubes=population_cubes or {"money": 3, "science": 3, "materials": 3},
    )
    db.add(res)
    await db.flush()
    return res


async def _make_hex(db: AsyncSession, game_id: int, q: int = 0, r: int = 0, owner_player_id: int | None = None) -> HexTile:
    h = HexTile(game_id=game_id, q=q, r=r, tile_type=TileType.inner, is_explored=True, owner_player_id=owner_player_id)
    db.add(h)
    await db.flush()
    return h


async def _make_system(db: AsyncSession, hex_tile_id: int, wormholes: list[int]) -> None:
    from app.models.system import System
    s = System(hex_tile_id=hex_tile_id, wormholes=wormholes)
    db.add(s)
    await db.flush()


async def _make_ship(db: AsyncSession, game_id: int, player_id: int | None, hex_tile_id: int, ship_type: str = "interceptor", hp: int = 1, is_ancient: bool = False) -> Ship:
    s = Ship(game_id=game_id, player_id=player_id, ship_type=ship_type, hex_tile_id=hex_tile_id, hp_remaining=hp, is_ancient=is_ancient)
    db.add(s)
    await db.flush()
    return s


async def _add_cannon_blueprint(db: AsyncSession, player_id: int, ship_type: str = "interceptor") -> ShipBlueprint:
    bp = ShipBlueprint(player_id=player_id, ship_type=ship_type, slots=["nuclear_source", "electron_cannon", "electron_drive", None], is_valid=True)
    db.add(bp)
    await db.flush()
    return bp


def _stats(ship: Ship, current_hp: int | None = None, computer: int = 0, shield: int = 0, weapons: list | None = None) -> CombatShipStats:
    return CombatShipStats(
        ship_id=ship.id, player_id=ship.player_id, ship_type=ship.ship_type,
        max_hp=ship.hp_remaining, current_hp=current_hp if current_hp is not None else ship.hp_remaining,
        initiative=2, computer_accuracy=computer, shield_value=shield,
        weapons=weapons or [], is_ancient=ship.is_ancient,
    )


# ---------------------------------------------------------------------------
# Missile / cannon sequence (pure logic, no DB)
# ---------------------------------------------------------------------------

def test_missiles_fire_before_cannons():
    """Missile phase events appear before cannon phase events in the log."""
    ship_a = CombatShipStats(ship_id=1, player_id=1, ship_type="interceptor", max_hp=5, current_hp=5, initiative=3, computer_accuracy=0, shield_value=0, weapons=[WeaponShot("missile", 1, True)], is_ancient=False)
    ship_b = CombatShipStats(ship_id=2, player_id=2, ship_type="interceptor", max_hp=5, current_hp=5, initiative=1, computer_accuracy=0, shield_value=0, weapons=[WeaponShot("cannon", 1, False)], is_ancient=False)
    log = []
    resolve_combat_round([ship_a], [ship_b], log, combat_round=1)
    phases = [e["phase"] for e in log if "phase" in e]
    assert "missiles" in phases, "Expected a missiles phase in combat log"
    assert "cannons" in phases, "Expected a cannons phase in combat log"
    assert phases.index("missiles") < phases.index("cannons")


def test_high_initiative_wins():
    """Ship with massive computer (effectively high initiative) beats weaker foe."""
    high = CombatShipStats(ship_id=1, player_id=1, ship_type="interceptor", max_hp=5, current_hp=5, initiative=10, computer_accuracy=10, shield_value=0, weapons=[WeaponShot("cannon", 10, False)], is_ancient=False)
    low  = CombatShipStats(ship_id=2, player_id=2, ship_type="interceptor", max_hp=1, current_hp=1, initiative=1, computer_accuracy=0, shield_value=0, weapons=[WeaponShot("cannon", 1, False)], is_ancient=False)
    log = run_full_combat([high], [low])
    end = next(e for e in log if e.get("event") == "combat_end")
    assert end["winner"] == "side_a"


# ---------------------------------------------------------------------------
# Retreat
# ---------------------------------------------------------------------------

async def test_retreat_adjacent_succeeds(db_session: AsyncSession):
    user = await _make_user(db_session)
    game = await _make_game(db_session)
    game.current_phase = GamePhase.combat
    await db_session.flush()
    player = await _make_player(db_session, game.id, user.id)
    # (0,0) → (1,0) is direction 0; opposite is direction 3
    hex_a = await _make_hex(db_session, game.id, q=0, r=0)
    hex_b = await _make_hex(db_session, game.id, q=1, r=0)
    await _make_system(db_session, hex_a.id, [0])
    await _make_system(db_session, hex_b.id, [3])
    ship = await _make_ship(db_session, game.id, player.id, hex_a.id)
    await _make_ship(db_session, game.id, None, hex_a.id, is_ancient=True)
    result = await retreat_ship(game.id, player.id, ship.id, hex_b.id, db_session)
    assert result.hex_tile_id == hex_b.id


async def test_retreat_non_adjacent_rejected(db_session: AsyncSession):
    user = await _make_user(db_session)
    game = await _make_game(db_session)
    game.current_phase = GamePhase.combat
    await db_session.flush()
    player = await _make_player(db_session, game.id, user.id)
    hex_a = await _make_hex(db_session, game.id, q=0, r=0)
    hex_far = await _make_hex(db_session, game.id, q=5, r=5)
    ship = await _make_ship(db_session, game.id, player.id, hex_a.id)
    await _make_ship(db_session, game.id, None, hex_a.id, is_ancient=True)
    with pytest.raises(ValueError, match="not wormhole-connected"):
        await retreat_ship(game.id, player.id, ship.id, hex_far.id, db_session)


async def test_retreat_into_enemy_hex_rejected(db_session: AsyncSession):
    user1 = await _make_user(db_session, "alice")
    user2 = await _make_user(db_session, "bob")
    game = await _make_game(db_session)
    game.current_phase = GamePhase.combat
    await db_session.flush()
    p1 = await _make_player(db_session, game.id, user1.id, 1)
    p2 = await _make_player(db_session, game.id, user2.id, 2)
    # (0,0) → (1,0) is direction 0; opposite is direction 3
    hex_a = await _make_hex(db_session, game.id, q=0, r=0)
    hex_b = await _make_hex(db_session, game.id, q=1, r=0)
    await _make_system(db_session, hex_a.id, [0])
    await _make_system(db_session, hex_b.id, [3])
    ship = await _make_ship(db_session, game.id, p1.id, hex_a.id)
    await _make_ship(db_session, game.id, None, hex_a.id, is_ancient=True)
    await _make_ship(db_session, game.id, p2.id, hex_b.id)
    with pytest.raises(ValueError, match="enemy ships"):
        await retreat_ship(game.id, p1.id, ship.id, hex_b.id, db_session)


async def test_retreat_rejected_outside_combat_phase(db_session: AsyncSession):
    user = await _make_user(db_session)
    game = await _make_game(db_session)
    # game.current_phase is None (not combat)
    player = await _make_player(db_session, game.id, user.id)
    hex_a = await _make_hex(db_session, game.id, q=0, r=0)
    hex_b = await _make_hex(db_session, game.id, q=1, r=0)
    ship = await _make_ship(db_session, game.id, player.id, hex_a.id)
    with pytest.raises(ValueError, match="combat phase"):
        await retreat_ship(game.id, player.id, ship.id, hex_b.id, db_session)


# ---------------------------------------------------------------------------
# Population attack
# ---------------------------------------------------------------------------

async def test_population_attack_hit_removes_cube(db_session: AsyncSession):
    import app.services.combat_service as cs
    orig = cs.roll_attack
    cs.roll_attack = lambda c, s, rng=None: (6, True)
    try:
        user1 = await _make_user(db_session, "alice")
        user2 = await _make_user(db_session, "bob")
        game = await _make_game(db_session)
        p1 = await _make_player(db_session, game.id, user1.id)
        p2 = await _make_player(db_session, game.id, user2.id)
        await _make_resources(db_session, p2.id)
        hex_tile = await _make_hex(db_session, game.id)
        cube = PlanetPopulation(hex_tile_id=hex_tile.id, planet_slot=0, population_type="money", owner_player_id=p2.id)
        db_session.add(cube)
        await db_session.flush()
        winner_ship = await _make_ship(db_session, game.id, p1.id, hex_tile.id)
        winner_stats = [_stats(winner_ship, current_hp=1, weapons=[WeaponShot("cannon", 1, False)])]
        log_entries: list = []
        killed = await attack_population_in_hex(db=db_session, hex_tile_id=hex_tile.id, winner_player_id=p1.id, survivor_stats=winner_stats, log_entries=log_entries)
        assert killed == 1
        r = await db_session.execute(select(PlanetPopulation).where(PlanetPopulation.hex_tile_id == hex_tile.id))
        assert r.scalar_one_or_none() is None
        assert any(e.get("event") == "population_attack" for e in log_entries)
    finally:
        cs.roll_attack = orig


async def test_population_attack_miss_keeps_cube(db_session: AsyncSession):
    import app.services.combat_service as cs
    orig = cs.roll_attack
    cs.roll_attack = lambda c, s, rng=None: (1, False)
    try:
        user1 = await _make_user(db_session, "alice")
        user2 = await _make_user(db_session, "bob")
        game = await _make_game(db_session)
        p1 = await _make_player(db_session, game.id, user1.id)
        p2 = await _make_player(db_session, game.id, user2.id)
        await _make_resources(db_session, p2.id)
        hex_tile = await _make_hex(db_session, game.id)
        cube = PlanetPopulation(hex_tile_id=hex_tile.id, planet_slot=0, population_type="money", owner_player_id=p2.id)
        db_session.add(cube)
        await db_session.flush()
        winner_ship = await _make_ship(db_session, game.id, p1.id, hex_tile.id)
        winner_stats = [_stats(winner_ship, current_hp=1, weapons=[WeaponShot("cannon", 1, False)])]
        killed = await attack_population_in_hex(db=db_session, hex_tile_id=hex_tile.id, winner_player_id=p1.id, survivor_stats=winner_stats, log_entries=[])
        assert killed == 0
    finally:
        cs.roll_attack = orig


async def test_population_attack_cube_returned_to_supply(db_session: AsyncSession):
    import app.services.combat_service as cs
    orig = cs.roll_attack
    cs.roll_attack = lambda c, s, rng=None: (6, True)
    try:
        user1 = await _make_user(db_session, "alice")
        user2 = await _make_user(db_session, "bob")
        game = await _make_game(db_session)
        p1 = await _make_player(db_session, game.id, user1.id)
        p2 = await _make_player(db_session, game.id, user2.id)
        res2 = await _make_resources(db_session, p2.id, population_cubes={"money": 0, "science": 0, "materials": 0})
        hex_tile = await _make_hex(db_session, game.id)
        cube = PlanetPopulation(hex_tile_id=hex_tile.id, planet_slot=0, population_type="money", owner_player_id=p2.id)
        db_session.add(cube)
        await db_session.flush()
        winner_ship = await _make_ship(db_session, game.id, p1.id, hex_tile.id)
        winner_stats = [_stats(winner_ship, current_hp=1, weapons=[WeaponShot("cannon", 1, False)])]
        await attack_population_in_hex(db=db_session, hex_tile_id=hex_tile.id, winner_player_id=p1.id, survivor_stats=winner_stats, log_entries=[])
        await db_session.refresh(res2)
        assert res2.population_cubes["money"] == 1
    finally:
        cs.roll_attack = orig


async def test_population_attack_skips_own_cubes(db_session: AsyncSession):
    user1 = await _make_user(db_session)
    game = await _make_game(db_session)
    p1 = await _make_player(db_session, game.id, user1.id)
    hex_tile = await _make_hex(db_session, game.id)
    cube = PlanetPopulation(hex_tile_id=hex_tile.id, planet_slot=0, population_type="money", owner_player_id=p1.id)
    db_session.add(cube)
    await db_session.flush()
    winner_ship = await _make_ship(db_session, game.id, p1.id, hex_tile.id)
    winner_stats = [_stats(winner_ship, current_hp=1, weapons=[WeaponShot("cannon", 1, False)])]
    killed = await attack_population_in_hex(db=db_session, hex_tile_id=hex_tile.id, winner_player_id=p1.id, survivor_stats=winner_stats, log_entries=[])
    assert killed == 0


async def test_missiles_do_not_attack_population(db_session: AsyncSession):
    user1 = await _make_user(db_session, "a")
    user2 = await _make_user(db_session, "b")
    game = await _make_game(db_session)
    p1 = await _make_player(db_session, game.id, user1.id)
    p2 = await _make_player(db_session, game.id, user2.id)
    await _make_resources(db_session, p2.id)
    hex_tile = await _make_hex(db_session, game.id)
    cube = PlanetPopulation(hex_tile_id=hex_tile.id, planet_slot=0, population_type="money", owner_player_id=p2.id)
    db_session.add(cube)
    await db_session.flush()
    winner_ship = await _make_ship(db_session, game.id, p1.id, hex_tile.id)
    winner_stats = [_stats(winner_ship, current_hp=1, weapons=[WeaponShot("missile", 2, True)])]
    killed = await attack_population_in_hex(db=db_session, hex_tile_id=hex_tile.id, winner_player_id=p1.id, survivor_stats=winner_stats, log_entries=[])
    assert killed == 0


# ---------------------------------------------------------------------------
# Sector claim
# ---------------------------------------------------------------------------

async def test_sector_claim_winner_becomes_owner(db_session: AsyncSession):
    user = await _make_user(db_session)
    game = await _make_game(db_session)
    player = await _make_player(db_session, game.id, user.id)
    await _make_resources(db_session, player.id, influence_discs_total=9, influence_discs_used=0)
    hex_tile = await _make_hex(db_session, game.id, owner_player_id=None)
    log_entries: list = []
    claimed = await claim_sector_after_combat(db=db_session, hex_tile_id=hex_tile.id, winner_player_id=player.id, log_entries=log_entries)
    assert claimed is True
    await db_session.refresh(hex_tile)
    assert hex_tile.owner_player_id == player.id
    assert any(e.get("event") == "sector_claimed" for e in log_entries)


async def test_sector_claim_returns_previous_owner_disc(db_session: AsyncSession):
    user1 = await _make_user(db_session, "alice")
    user2 = await _make_user(db_session, "bob")
    game = await _make_game(db_session)
    p1 = await _make_player(db_session, game.id, user1.id)
    p2 = await _make_player(db_session, game.id, user2.id)
    res1 = await _make_resources(db_session, p1.id, influence_discs_total=9, influence_discs_used=0)
    res2 = await _make_resources(db_session, p2.id, influence_discs_total=9, influence_discs_used=3)
    hex_tile = await _make_hex(db_session, game.id, owner_player_id=p2.id)
    await claim_sector_after_combat(db=db_session, hex_tile_id=hex_tile.id, winner_player_id=p1.id, log_entries=[])
    await db_session.refresh(res2)
    assert res2.influence_discs_used == 2
    await db_session.refresh(res1)
    assert res1.influence_discs_used == 1


async def test_sector_claim_fails_no_discs(db_session: AsyncSession):
    user = await _make_user(db_session)
    game = await _make_game(db_session)
    player = await _make_player(db_session, game.id, user.id)
    await _make_resources(db_session, player.id, influence_discs_total=9, influence_discs_used=9)
    hex_tile = await _make_hex(db_session, game.id, owner_player_id=None)
    log_entries: list = []
    claimed = await claim_sector_after_combat(db=db_session, hex_tile_id=hex_tile.id, winner_player_id=player.id, log_entries=log_entries)
    assert claimed is False
    assert any(e.get("event") == "sector_claim_failed" for e in log_entries)


async def test_sector_claim_skipped_if_already_owner(db_session: AsyncSession):
    user = await _make_user(db_session)
    game = await _make_game(db_session)
    player = await _make_player(db_session, game.id, user.id)
    await _make_resources(db_session, player.id)
    hex_tile = await _make_hex(db_session, game.id, owner_player_id=player.id)
    log_entries: list = []
    claimed = await claim_sector_after_combat(db=db_session, hex_tile_id=hex_tile.id, winner_player_id=player.id, log_entries=log_entries)
    assert claimed is False


# ---------------------------------------------------------------------------
# End-of-phase repair
# ---------------------------------------------------------------------------

async def test_repair_restores_damaged_dreadnought(db_session: AsyncSession):
    """Dreadnought (base_hp=2) at 1 HP gets repaired to 2."""
    user = await _make_user(db_session)
    game = await _make_game(db_session)
    player = await _make_player(db_session, game.id, user.id)
    hex_tile = await _make_hex(db_session, game.id)
    ship = Ship(game_id=game.id, player_id=player.id, ship_type="dreadnought", hex_tile_id=hex_tile.id, hp_remaining=1, is_ancient=False)
    db_session.add(ship)
    await db_session.flush()
    repaired = await repair_all_ships_after_combat(game.id, db_session)
    await db_session.refresh(ship)
    assert ship.hp_remaining == 2
    assert repaired == 1


async def test_repair_skips_destroyed_ships(db_session: AsyncSession):
    user = await _make_user(db_session)
    game = await _make_game(db_session)
    player = await _make_player(db_session, game.id, user.id)
    ship = Ship(game_id=game.id, player_id=player.id, ship_type="dreadnought", hex_tile_id=None, hp_remaining=0, is_ancient=False)
    db_session.add(ship)
    await db_session.flush()
    repaired = await repair_all_ships_after_combat(game.id, db_session)
    assert repaired == 0


async def test_repair_at_max_hp_not_counted(db_session: AsyncSession):
    user = await _make_user(db_session)
    game = await _make_game(db_session)
    player = await _make_player(db_session, game.id, user.id)
    hex_tile = await _make_hex(db_session, game.id)
    await _make_ship(db_session, game.id, player.id, hex_tile.id, hp=1)
    repaired = await repair_all_ships_after_combat(game.id, db_session)
    assert repaired == 0


# ---------------------------------------------------------------------------
# Multi-player battle ordering
# ---------------------------------------------------------------------------

async def test_ancients_fought_before_players(db_session: AsyncSession):
    """Players fight ancients together first; ancient destroyed before player combat."""
    import app.services.combat_service as cs
    orig = cs.roll_attack
    cs.roll_attack = lambda c, s, rng=None: (6, True)
    try:
        user1 = await _make_user(db_session, "alice")
        user2 = await _make_user(db_session, "bob")
        game = await _make_game(db_session)
        p1 = await _make_player(db_session, game.id, user1.id, 1)
        p2 = await _make_player(db_session, game.id, user2.id, 2)
        await _make_resources(db_session, p1.id)
        await _make_resources(db_session, p2.id)
        await initialize_reputation_deck(db_session, game.id)
        hex_tile = await _make_hex(db_session, game.id)
        await _add_cannon_blueprint(db_session, p1.id)
        await _add_cannon_blueprint(db_session, p2.id)
        await _make_ship(db_session, game.id, p1.id, hex_tile.id, hp=20)
        await _make_ship(db_session, game.id, p2.id, hex_tile.id, hp=20)
        await _make_ship(db_session, game.id, None, hex_tile.id, is_ancient=True, hp=1)
        logs = await _resolve_combat_at_hex(game.id, hex_tile.id, 1, db_session)
        # At least 2 logs: vs ancients + player vs player
        assert len(logs) >= 2
        # Ancient destroyed before player combat
        r = await db_session.execute(select(Ship).where(Ship.game_id == game.id, Ship.is_ancient == True, Ship.hex_tile_id.isnot(None)))  # noqa: E712
        assert len(list(r.scalars().all())) == 0
    finally:
        cs.roll_attack = orig


async def test_three_player_sequential_battles(db_session: AsyncSession):
    """Three players fight 1v1 sequentially; only the strongest survives."""
    import app.services.combat_service as cs
    orig = cs.roll_attack
    cs.roll_attack = lambda c, s, rng=None: (6, True)
    try:
        user1 = await _make_user(db_session, "alice")
        user2 = await _make_user(db_session, "bob")
        user3 = await _make_user(db_session, "carol")
        game = await _make_game(db_session)
        p1 = await _make_player(db_session, game.id, user1.id, 1)
        p2 = await _make_player(db_session, game.id, user2.id, 2)
        p3 = await _make_player(db_session, game.id, user3.id, 3)
        await _make_resources(db_session, p1.id)
        await _make_resources(db_session, p2.id)
        await _make_resources(db_session, p3.id)
        await initialize_reputation_deck(db_session, game.id)
        hex_tile = await _make_hex(db_session, game.id)
        await _add_cannon_blueprint(db_session, p1.id)
        await _add_cannon_blueprint(db_session, p2.id)
        await _add_cannon_blueprint(db_session, p3.id)
        await _make_ship(db_session, game.id, p1.id, hex_tile.id, hp=50)
        await _make_ship(db_session, game.id, p2.id, hex_tile.id, hp=1)
        await _make_ship(db_session, game.id, p3.id, hex_tile.id, hp=1)
        logs = await _resolve_combat_at_hex(game.id, hex_tile.id, 1, db_session)
        assert len(logs) >= 2
        r = await db_session.execute(select(Ship).where(Ship.game_id == game.id, Ship.hex_tile_id.isnot(None), Ship.hp_remaining > 0))
        survivors = list(r.scalars().all())
        assert all(s.player_id == p1.id for s in survivors)
    finally:
        cs.roll_attack = orig


# ---------------------------------------------------------------------------
# winner_player_id on CombatLog
# ---------------------------------------------------------------------------

async def test_run_single_battle_sets_winner_player_id(db_session: AsyncSession):
    import app.services.combat_service as cs
    orig = cs.roll_attack
    cs.roll_attack = lambda c, s, rng=None: (6, True)
    try:
        user1 = await _make_user(db_session, "alice")
        user2 = await _make_user(db_session, "bob")
        game = await _make_game(db_session)
        p1 = await _make_player(db_session, game.id, user1.id)
        p2 = await _make_player(db_session, game.id, user2.id)
        await initialize_reputation_deck(db_session, game.id)
        hex_tile = await _make_hex(db_session, game.id)
        await _add_cannon_blueprint(db_session, p1.id)
        ship_a = await _make_ship(db_session, game.id, p1.id, hex_tile.id, hp=20)
        ship_b = await _make_ship(db_session, game.id, p2.id, hex_tile.id, hp=1)
        log = await _run_single_battle(game_id=game.id, hex_tile_id=hex_tile.id, round_number=1, side_a_ships=[ship_a], side_b_ships=[ship_b], db=db_session)
        assert log.winner_player_id == p1.id
    finally:
        cs.roll_attack = orig


async def test_combat_log_winner_set_after_resolve(db_session: AsyncSession):
    import app.services.combat_service as cs
    orig = cs.roll_attack
    cs.roll_attack = lambda c, s, rng=None: (6, True)
    try:
        user1 = await _make_user(db_session, "alice")
        user2 = await _make_user(db_session, "bob")
        game = await _make_game(db_session)
        p1 = await _make_player(db_session, game.id, user1.id)
        p2 = await _make_player(db_session, game.id, user2.id)
        await _make_resources(db_session, p1.id)
        await _make_resources(db_session, p2.id)
        await initialize_reputation_deck(db_session, game.id)
        hex_tile = await _make_hex(db_session, game.id)
        await _add_cannon_blueprint(db_session, p1.id)
        await _make_ship(db_session, game.id, p1.id, hex_tile.id, hp=20)
        await _make_ship(db_session, game.id, p2.id, hex_tile.id, hp=1)
        logs = await resolve_combat_for_game(game.id, round_number=1, db=db_session)
        assert len(logs) >= 1
        assert logs[0].winner_player_id == p1.id
    finally:
        cs.roll_attack = orig


# ---------------------------------------------------------------------------
# Full flow: repair after resolve_combat_for_game
# ---------------------------------------------------------------------------

async def test_resolve_combat_repairs_surviving_dreadnought(db_session: AsyncSession):
    """resolve_combat_for_game repairs surviving dreadnought to max HP (2)."""
    import app.services.combat_service as cs
    orig = cs.roll_attack
    cs.roll_attack = lambda c, s, rng=None: (6, True)
    try:
        user1 = await _make_user(db_session, "alice")
        user2 = await _make_user(db_session, "bob")
        game = await _make_game(db_session)
        p1 = await _make_player(db_session, game.id, user1.id)
        p2 = await _make_player(db_session, game.id, user2.id)
        await _make_resources(db_session, p1.id)
        await _make_resources(db_session, p2.id)
        await initialize_reputation_deck(db_session, game.id)
        hex_tile = await _make_hex(db_session, game.id)
        await _add_cannon_blueprint(db_session, p1.id, ship_type="dreadnought")
        # Dreadnought with 1 HP (damaged, max is 2)
        survivor = Ship(game_id=game.id, player_id=p1.id, ship_type="dreadnought", hex_tile_id=hex_tile.id, hp_remaining=1, is_ancient=False)
        db_session.add(survivor)
        await _make_ship(db_session, game.id, p2.id, hex_tile.id, hp=1)
        await db_session.flush()
        await resolve_combat_for_game(game.id, round_number=1, db=db_session)
        await db_session.refresh(survivor)
        assert survivor.hex_tile_id is not None, "Surviving dreadnought should remain on the board"
        assert survivor.hp_remaining == 2
    finally:
        cs.roll_attack = orig


async def test_full_combat_population_attack_and_sector_claim(db_session: AsyncSession):
    """End-to-end: winner attacks population cubes and claims the sector."""
    import app.services.combat_service as cs
    orig = cs.roll_attack
    cs.roll_attack = lambda c, s, rng=None: (6, True)
    try:
        user1 = await _make_user(db_session, "alice")
        user2 = await _make_user(db_session, "bob")
        game = await _make_game(db_session)
        p1 = await _make_player(db_session, game.id, user1.id)
        p2 = await _make_player(db_session, game.id, user2.id)
        await _make_resources(db_session, p1.id, influence_discs_total=9, influence_discs_used=0)
        res2 = await _make_resources(db_session, p2.id, influence_discs_total=9, influence_discs_used=3, population_cubes={"money": 2, "science": 2, "materials": 2})
        await initialize_reputation_deck(db_session, game.id)
        hex_tile = await _make_hex(db_session, game.id, owner_player_id=p2.id)
        cube = PlanetPopulation(hex_tile_id=hex_tile.id, planet_slot=0, population_type="money", owner_player_id=p2.id)
        db_session.add(cube)
        await db_session.flush()
        await _add_cannon_blueprint(db_session, p1.id)
        await _make_ship(db_session, game.id, p1.id, hex_tile.id, hp=20)
        await _make_ship(db_session, game.id, p2.id, hex_tile.id, hp=1)
        await _resolve_combat_at_hex(game.id, hex_tile.id, 1, db_session)
        await db_session.refresh(hex_tile)
        assert hex_tile.owner_player_id == p1.id
        r = await db_session.execute(select(PlanetPopulation).where(PlanetPopulation.hex_tile_id == hex_tile.id))
        assert r.scalar_one_or_none() is None
        await db_session.refresh(res2)
        assert res2.population_cubes["money"] == 3
    finally:
        cs.roll_attack = orig


async def test_allied_players_on_same_hex_skip_combat(db_session: AsyncSession):
    """Ships from two allied players sharing a hex must not fight each other.

    CLAUDE.md pitfall #15: _resolve_combat_at_hex checks are_in_active_diplomacy
    before resolving each player-vs-player battle.  If all pairs are allied,
    no CombatLog record should be created.
    """
    user1 = await _make_user(db_session, "alice")
    user2 = await _make_user(db_session, "bob")
    game = await _make_game(db_session)
    p1 = await _make_player(db_session, game.id, user1.id, turn_order=1)
    p2 = await _make_player(db_session, game.id, user2.id, turn_order=2)
    await _make_resources(db_session, p1.id)
    await _make_resources(db_session, p2.id)
    await initialize_reputation_deck(db_session, game.id)

    # Establish active diplomatic relation between p1 and p2
    rel = DiplomaticRelation(
        game_id=game.id,
        player_a_id=min(p1.id, p2.id),
        player_b_id=max(p1.id, p2.id),
        status="active",
        proposer_player_id=p1.id,
    )
    db_session.add(rel)
    hex_tile = await _make_hex(db_session, game.id, owner_player_id=p1.id)
    await _add_cannon_blueprint(db_session, p1.id)
    await _add_cannon_blueprint(db_session, p2.id)
    await _make_ship(db_session, game.id, p1.id, hex_tile.id, hp=5)
    await _make_ship(db_session, game.id, p2.id, hex_tile.id, hp=5)
    await db_session.flush()

    logs = await _resolve_combat_at_hex(game.id, hex_tile.id, 1, db_session)

    assert logs == [], "No combat should occur between diplomatically allied players"

    # Both ships should still be alive on the hex
    result = await db_session.execute(
        select(Ship).where(Ship.game_id == game.id, Ship.hex_tile_id == hex_tile.id)
    )
    surviving = list(result.scalars().all())
    assert len(surviving) == 2, "Both allied ships should survive"


# ---------------------------------------------------------------------------
# Damage persistence across combat rounds
# ---------------------------------------------------------------------------

def test_damage_persists_across_combat_rounds():
    """Damage dealt in round 1 carries over to round 2 — ships are not repaired mid-battle.

    Ship_a: computer_accuracy=100, cannon damage=1, no weapons for ship_b to fire back.
    Hit formula: 1d6 + computer - shield >= 6. With computer=100 and shield=0, any roll hits.
    Ship_b has 2 HP, so it must survive round 1 (takes 1 damage, hp=1) and die in round 2
    (takes 1 more damage, hp=0). This only works if damage persists between rounds.
    """
    # side_a: cannon ship with computer=100, damage=1 per shot — guaranteed to hit every roll
    # side_b: 2 HP, no weapons (so it never fires back), no shield
    ship_a = CombatShipStats(
        ship_id=1, player_id=1, ship_type="interceptor",
        max_hp=5, current_hp=5, initiative=3,
        computer_accuracy=100,  # roll + 100 - 0 = roll + 100 >= 6: always hits
        shield_value=0,
        weapons=[WeaponShot("cannon", 1, False)],
        is_ancient=False,
    )
    ship_b = CombatShipStats(
        ship_id=2, player_id=2, ship_type="interceptor",
        max_hp=2, current_hp=2, initiative=1,
        computer_accuracy=0,
        shield_value=0,
        weapons=[],  # no weapons; cannot retaliate
        is_ancient=False,
    )

    log = run_full_combat([ship_a], [ship_b])
    end = next(e for e in log if e.get("event") == "combat_end")
    # a should win because b's hp was 2 and takes 1 guaranteed damage per round.
    # Round 1: b hp = 2 - 1 = 1. Round 2: b hp = 1 - 1 = 0. Damage must have persisted.
    assert end["winner"] == "side_a", "ship_a should win after accumulating damage over two rounds"
    assert ship_b.current_hp == 0, "ship_b must be at 0 HP after rounds of accumulated damage"


# ---------------------------------------------------------------------------
# Draw: both sides simultaneously destroyed
# ---------------------------------------------------------------------------

def test_draw_when_both_destroyed_simultaneously():
    """When both sides' last ships die in the same phase, result is a draw."""
    # Both ships die on round 1 missile phase simultaneously
    ship_a = CombatShipStats(
        ship_id=1, player_id=1, ship_type="interceptor",
        max_hp=1, current_hp=1, initiative=5,
        computer_accuracy=100,  # always hits
        shield_value=0,
        weapons=[WeaponShot("missile", 10, True)],  # kills b instantly
        is_ancient=False,
    )
    ship_b = CombatShipStats(
        ship_id=2, player_id=2, ship_type="interceptor",
        max_hp=1, current_hp=1, initiative=5,
        computer_accuracy=100,  # always hits
        shield_value=0,
        weapons=[WeaponShot("missile", 10, True)],  # kills a instantly
        is_ancient=False,
    )
    log = run_full_combat([ship_a], [ship_b])
    end = next(e for e in log if e.get("event") == "combat_end")
    assert end["winner"] == "draw"


def test_draw_max_rounds_no_kills():
    """When max rounds is reached with both sides alive, the result is a draw."""
    # Ships with impenetrable shields can never be hit: computer 0, shield 100
    ship_a = CombatShipStats(
        ship_id=1, player_id=1, ship_type="interceptor",
        max_hp=10, current_hp=10, initiative=2,
        computer_accuracy=0,
        shield_value=100,
        weapons=[WeaponShot("cannon", 5, False)],
        is_ancient=False,
    )
    ship_b = CombatShipStats(
        ship_id=2, player_id=2, ship_type="interceptor",
        max_hp=10, current_hp=10, initiative=2,
        computer_accuracy=0,
        shield_value=100,
        weapons=[WeaponShot("cannon", 5, False)],
        is_ancient=False,
    )
    log = run_full_combat([ship_a], [ship_b])
    end = next(e for e in log if e.get("event") == "combat_end")
    assert end["winner"] == "draw"
    # Both still alive
    assert ship_a.current_hp > 0
    assert ship_b.current_hp > 0


# ---------------------------------------------------------------------------
# NPC survivors block sector claim
# ---------------------------------------------------------------------------

async def test_surviving_npc_blocks_sector_claim(db_session: AsyncSession):
    """Sector is NOT claimed if NPC defenders survive the combat at that hex.

    If ancients/GCDS remain alive after player combat is resolved, the
    post-combat sector-claim step must be skipped.
    """
    user1 = await _make_user(db_session, "alice")
    game = await _make_game(db_session)
    p1 = await _make_player(db_session, game.id, user1.id, 1)
    await _make_resources(db_session, p1.id)
    await initialize_reputation_deck(db_session, game.id)
    hex_tile = await _make_hex(db_session, game.id, owner_player_id=None)
    await _add_cannon_blueprint(db_session, p1.id)
    # Player ship with low HP — will be destroyed by ancient before the ancient dies
    # To keep this deterministic, patch roll_attack so ancient always hits and player always misses
    import app.services.combat_service as cs
    orig = cs.roll_attack
    call_count = {"n": 0}

    def _alt_roll(c, s, rng=None):
        # Ancient always hits player; player never hits ancient
        call_count["n"] += 1
        # ancient has player_id=None; we can't distinguish caller from here,
        # so use call order: ancient fires first (higher initiative).
        # Alternate: always return (6, True) so both sides hit — but give
        # player low HP so player dies while ancient survives.
        return (6, True)

    cs.roll_attack = _alt_roll
    try:
        # Player with 1 HP (will die first), Ancient with 100 HP (won't die)
        await _make_ship(db_session, game.id, p1.id, hex_tile.id, hp=1)
        await _make_ship(db_session, game.id, None, hex_tile.id, is_ancient=True, ship_type="interceptor", hp=100)
        await _resolve_combat_at_hex(game.id, hex_tile.id, 1, db_session)
        await db_session.refresh(hex_tile)
        # Ancient survived, sector must NOT be claimed by the player
        assert hex_tile.owner_player_id is None, "Sector must not be claimed while NPC defenders survive"
    finally:
        cs.roll_attack = orig


# ---------------------------------------------------------------------------
# Initiative ordering in log
# ---------------------------------------------------------------------------

def test_initiative_order_logged_within_phase():
    """Within the cannon phase, shots are logged in descending initiative order."""
    ship_high = CombatShipStats(
        ship_id=1, player_id=1, ship_type="interceptor",
        max_hp=10, current_hp=10, initiative=10,
        computer_accuracy=0, shield_value=0,
        weapons=[WeaponShot("cannon", 1, False)],
        is_ancient=False,
    )
    ship_low = CombatShipStats(
        ship_id=2, player_id=2, ship_type="interceptor",
        max_hp=10, current_hp=10, initiative=1,
        computer_accuracy=0, shield_value=0,
        weapons=[WeaponShot("cannon", 1, False)],
        is_ancient=False,
    )
    log: list = []
    resolve_combat_round([ship_high], [ship_low], log, combat_round=1)
    cannon_shots = [e for e in log if e.get("phase") == "cannons"]
    assert len(cannon_shots) == 2, "Both ships should fire a cannon shot"
    # High-initiative ship should be logged first
    assert cannon_shots[0]["shooter_ship_id"] == ship_high.ship_id
    assert cannon_shots[1]["shooter_ship_id"] == ship_low.ship_id


# ---------------------------------------------------------------------------
# Test existing sector_claim_removes_previous_owner_structures
# ---------------------------------------------------------------------------

async def test_sector_claim_removes_previous_owner_structures(db_session: AsyncSession):
    """When a winner claims a sector, the previous owner's structures are removed.

    Regression guard: _remove_structures_from_hex must be called by
    claim_sector_after_combat when the hex had an existing owner.
    """
    user1 = await _make_user(db_session, "alice")
    user2 = await _make_user(db_session, "bob")
    game = await _make_game(db_session)
    p1 = await _make_player(db_session, game.id, user1.id)
    p2 = await _make_player(db_session, game.id, user2.id)
    await _make_resources(db_session, p1.id, influence_discs_total=9, influence_discs_used=0)
    await _make_resources(db_session, p2.id, influence_discs_total=9, influence_discs_used=3)

    hex_tile = await _make_hex(db_session, game.id, owner_player_id=p2.id)

    # Place an Orbital on the hex owned by p2
    orbital = HexStructure(
        owner_player_id=p2.id,
        hex_tile_id=hex_tile.id,
        structure_type="orbital",
    )
    db_session.add(orbital)
    await db_session.flush()

    log_entries: list = []
    claimed = await claim_sector_after_combat(db_session, hex_tile.id, p1.id, log_entries)

    assert claimed is True
    await db_session.refresh(hex_tile)
    assert hex_tile.owner_player_id == p1.id

    # The orbital owned by p2 must have been removed
    result = await db_session.execute(
        select(HexStructure).where(HexStructure.hex_tile_id == hex_tile.id)
    )
    assert result.scalar_one_or_none() is None, "Previous owner's orbital must be removed on capture"
