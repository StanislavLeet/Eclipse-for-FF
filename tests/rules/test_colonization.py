"""Rules-accurate tests for Task 12: Influence Control, Colonization, Population Slots,
Orbitals, and Monoliths.

Covers:
- Colony ship token is consumed on colonize (PlayerResources.colony_ships decrements)
- Colonize fails when player has no colony ship tokens
- Colonize fails if hex is not owned by the player
- Colonize fails if hex is not explored
- Colonize places correct cube type matching the planet type
- Colonize deducts population cube from player's supply
- Cross-type colonization blocked without Orbital/Morphogenesis technology
- Cross-type colonization allowed with Orbital technology
- Cross-type colonization allowed with Morphogenesis technology
- Planet slot already occupied is rejected
- Planet slot out of range is rejected
- Influence withdrawal returns influence disc and clears ownership
- Influence withdrawal returns population cubes to supply
- Influence withdrawal cannot target homeworld
- Influence withdrawal cannot target starting_sector
- Influence withdrawal removes structures (Orbitals, Monoliths)
- Orbital placement requires Orbital or Morphogenesis technology
- Orbital placement without tech is rejected
- Only one Orbital allowed per hex
- Monolith placement requires Monolith ancient technology
- Monolith placement without tech is rejected
- Only one Monolith allowed per hex
- count_structures_vp: Orbital = 1 VP, Monolith = 2 VP, combined totals correct
- Discovery orbital placement bypasses tech requirement
- Discovery orbital placement on unowned hex returns None
"""

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import GameStatus
from app.models.game import Game
from app.models.hex_structure import HexStructure
from app.models.hex_tile import HexTile, TileType
from app.models.planet_population import PlanetPopulation
from app.models.player import Player
from app.models.player_resources import PlayerResources
from app.models.player_technology import PlayerTechnology
from app.models.system import System
from app.models.user import User
from app.services.colony_service import (
    count_structures_vp,
    execute_colonize,
    execute_place_monolith,
    execute_place_orbital,
    execute_withdraw_influence,
    place_orbital_from_discovery,
)


pytestmark = pytest.mark.rules


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

async def _make_game(db: AsyncSession) -> Game:
    game = Game(name="colony-test", status=GameStatus.active, max_players=2)
    db.add(game)
    await db.flush()
    return game


async def _make_player(db: AsyncSession, game_id: int, *, index: int = 0) -> tuple[Player, PlayerResources]:
    user = User(
        email=f"p{index}@colony.test",
        username=f"colony_player_{index}_{game_id}",
        hashed_password="pw",
    )
    db.add(user)
    await db.flush()

    player = Player(
        game_id=game_id,
        user_id=user.id,
        turn_order=index,
        is_active_turn=True,
        has_passed=False,
        action_counts={},
    )
    db.add(player)
    await db.flush()

    resources = PlayerResources(
        player_id=player.id,
        money=10,
        science=5,
        materials=8,
        influence_discs_total=11,
        influence_discs_used=2,
        colony_ships=3,
        population_cubes={"money": 10, "science": 10, "materials": 10},
    )
    db.add(resources)
    await db.flush()
    return player, resources


async def _make_owned_hex(
    db: AsyncSession,
    game_id: int,
    owner_player_id: int,
    planets: list[dict],
    *,
    q: int = 1,
    r: int = 0,
    tile_type: TileType = TileType.inner,
    is_explored: bool = True,
) -> HexTile:
    hex_tile = HexTile(
        game_id=game_id,
        q=q,
        r=r,
        tile_type=tile_type,
        is_explored=is_explored,
        owner_player_id=owner_player_id,
    )
    db.add(hex_tile)
    await db.flush()

    system = System(
        hex_tile_id=hex_tile.id,
        name="Test System",
        planets=planets,
        wormholes=[0, 3],
    )
    db.add(system)
    await db.flush()
    return hex_tile


async def _grant_tech(db: AsyncSession, player_id: int, tech_id: str) -> None:
    db.add(PlayerTechnology(player_id=player_id, tech_id=tech_id, acquired_round=1))
    await db.flush()


# ---------------------------------------------------------------------------
# Colonize: basic success
# ---------------------------------------------------------------------------

async def test_colonize_places_cube_on_money_planet(db_session: AsyncSession):
    game = await _make_game(db_session)
    player, resources = await _make_player(db_session, game.id)
    planets = [{"type": "money", "advanced": False}]
    hex_tile = await _make_owned_hex(db_session, game.id, player.id, planets)

    result = await execute_colonize(db_session, game.id, player.id, hex_tile.id, 0)

    assert result["cube_type"] == "money"
    assert result["planet_type"] == "money"
    assert result["colony_ship_consumed"] is True


async def test_colonize_places_cube_on_science_planet(db_session: AsyncSession):
    game = await _make_game(db_session)
    player, resources = await _make_player(db_session, game.id)
    hex_tile = await _make_owned_hex(db_session, game.id, player.id, [{"type": "science", "advanced": False}])

    result = await execute_colonize(db_session, game.id, player.id, hex_tile.id, 0)

    assert result["cube_type"] == "science"


async def test_colonize_places_cube_on_materials_planet(db_session: AsyncSession):
    game = await _make_game(db_session)
    player, resources = await _make_player(db_session, game.id)
    hex_tile = await _make_owned_hex(db_session, game.id, player.id, [{"type": "materials", "advanced": False}])

    result = await execute_colonize(db_session, game.id, player.id, hex_tile.id, 0)

    assert result["cube_type"] == "materials"


# ---------------------------------------------------------------------------
# Colonize: colony ship token consumption
# ---------------------------------------------------------------------------

async def test_colonize_consumes_colony_ship_token(db_session: AsyncSession):
    game = await _make_game(db_session)
    player, resources = await _make_player(db_session, game.id)
    hex_tile = await _make_owned_hex(db_session, game.id, player.id, [{"type": "money", "advanced": False}])

    initial_ships = resources.colony_ships
    await execute_colonize(db_session, game.id, player.id, hex_tile.id, 0)

    await db_session.refresh(resources)
    assert resources.colony_ships == initial_ships - 1


async def test_colonize_fails_when_no_colony_ships(db_session: AsyncSession):
    game = await _make_game(db_session)
    player, resources = await _make_player(db_session, game.id)
    hex_tile = await _make_owned_hex(db_session, game.id, player.id, [{"type": "money", "advanced": False}])

    resources.colony_ships = 0
    await db_session.flush()

    with pytest.raises(ValueError, match="colony ship"):
        await execute_colonize(db_session, game.id, player.id, hex_tile.id, 0)


# ---------------------------------------------------------------------------
# Colonize: cube supply deduction
# ---------------------------------------------------------------------------

async def test_colonize_deducts_cube_from_supply(db_session: AsyncSession):
    game = await _make_game(db_session)
    player, resources = await _make_player(db_session, game.id)
    hex_tile = await _make_owned_hex(db_session, game.id, player.id, [{"type": "science", "advanced": False}])

    initial_science = resources.population_cubes.get("science", 0)
    await execute_colonize(db_session, game.id, player.id, hex_tile.id, 0)

    await db_session.refresh(resources)
    assert resources.population_cubes["science"] == initial_science - 1


async def test_colonize_creates_planet_population_row(db_session: AsyncSession):
    game = await _make_game(db_session)
    player, resources = await _make_player(db_session, game.id)
    hex_tile = await _make_owned_hex(db_session, game.id, player.id, [{"type": "materials", "advanced": False}])

    await execute_colonize(db_session, game.id, player.id, hex_tile.id, 0)

    pop_result = await db_session.execute(
        select(PlanetPopulation).where(
            PlanetPopulation.hex_tile_id == hex_tile.id,
            PlanetPopulation.planet_slot == 0,
        )
    )
    pop = pop_result.scalar_one_or_none()
    assert pop is not None
    assert pop.owner_player_id == player.id
    assert pop.population_type == "materials"


# ---------------------------------------------------------------------------
# Colonize: validation failures
# ---------------------------------------------------------------------------

async def test_colonize_fails_on_unowned_hex(db_session: AsyncSession):
    game = await _make_game(db_session)
    player, _ = await _make_player(db_session, game.id)
    other_player, _ = await _make_player(db_session, game.id, index=1)
    hex_tile = await _make_owned_hex(db_session, game.id, other_player.id, [{"type": "money", "advanced": False}])

    with pytest.raises(ValueError, match="not owned by you"):
        await execute_colonize(db_session, game.id, player.id, hex_tile.id, 0)


async def test_colonize_fails_on_unexplored_hex(db_session: AsyncSession):
    game = await _make_game(db_session)
    player, _ = await _make_player(db_session, game.id)
    hex_tile = await _make_owned_hex(
        db_session, game.id, player.id,
        [{"type": "money", "advanced": False}],
        is_explored=False,
    )

    with pytest.raises(ValueError, match="not been explored"):
        await execute_colonize(db_session, game.id, player.id, hex_tile.id, 0)


async def test_colonize_fails_invalid_planet_slot(db_session: AsyncSession):
    game = await _make_game(db_session)
    player, _ = await _make_player(db_session, game.id)
    hex_tile = await _make_owned_hex(db_session, game.id, player.id, [{"type": "money", "advanced": False}])

    with pytest.raises(ValueError, match="out of range"):
        await execute_colonize(db_session, game.id, player.id, hex_tile.id, 5)


async def test_colonize_fails_slot_already_occupied(db_session: AsyncSession):
    game = await _make_game(db_session)
    player, _ = await _make_player(db_session, game.id)
    hex_tile = await _make_owned_hex(db_session, game.id, player.id, [{"type": "money", "advanced": False}])

    # First colonization succeeds
    await execute_colonize(db_session, game.id, player.id, hex_tile.id, 0)

    # Second colonization of same slot fails
    with pytest.raises(ValueError, match="already occupied"):
        await execute_colonize(db_session, game.id, player.id, hex_tile.id, 0)


async def test_colonize_fails_wrong_game_hex(db_session: AsyncSession):
    game1 = await _make_game(db_session)
    game2 = await _make_game(db_session)
    player, _ = await _make_player(db_session, game1.id)
    # Hex belongs to game2, not game1
    hex_tile = await _make_owned_hex(db_session, game2.id, player.id, [{"type": "money", "advanced": False}])

    with pytest.raises(ValueError, match="does not belong to this game"):
        await execute_colonize(db_session, game1.id, player.id, hex_tile.id, 0)


# ---------------------------------------------------------------------------
# Colonize: multi-slot systems
# ---------------------------------------------------------------------------

async def test_colonize_second_slot_independently(db_session: AsyncSession):
    game = await _make_game(db_session)
    player, resources = await _make_player(db_session, game.id)
    planets = [
        {"type": "money", "advanced": False},
        {"type": "science", "advanced": False},
    ]
    hex_tile = await _make_owned_hex(db_session, game.id, player.id, planets)

    await execute_colonize(db_session, game.id, player.id, hex_tile.id, 0)
    await execute_colonize(db_session, game.id, player.id, hex_tile.id, 1)

    await db_session.refresh(resources)
    assert resources.colony_ships == 1  # started with 3, consumed 2


# ---------------------------------------------------------------------------
# Colonize: cross-type (Orbital / Morphogenesis tech)
# ---------------------------------------------------------------------------

async def test_colonize_cross_type_blocked_without_tech(db_session: AsyncSession):
    """Without tech, money cube cannot go on science planet."""
    game = await _make_game(db_session)
    player, resources = await _make_player(db_session, game.id)
    # Give player 0 science cubes so the only available cubes are money/materials
    resources.population_cubes = {"money": 10, "science": 0, "materials": 10}
    await db_session.flush()
    hex_tile = await _make_owned_hex(db_session, game.id, player.id, [{"type": "science", "advanced": False}])

    with pytest.raises(ValueError, match="No science cubes"):
        await execute_colonize(db_session, game.id, player.id, hex_tile.id, 0)


async def test_colonize_cross_type_allowed_with_orbital_tech(db_session: AsyncSession):
    """With Orbital tech, player can place any cube type on any planet."""
    game = await _make_game(db_session)
    player, resources = await _make_player(db_session, game.id)
    resources.population_cubes = {"money": 10, "science": 0, "materials": 0}
    await db_session.flush()
    await _grant_tech(db_session, player.id, "orbital")
    hex_tile = await _make_owned_hex(db_session, game.id, player.id, [{"type": "science", "advanced": False}])

    result = await execute_colonize(db_session, game.id, player.id, hex_tile.id, 0)

    # Should succeed — placed a money cube on science planet
    assert result["cube_type"] == "money"


async def test_colonize_cross_type_allowed_with_morphogenesis_tech(db_session: AsyncSession):
    """Morphogenesis tech also enables cross-type colonization."""
    game = await _make_game(db_session)
    player, resources = await _make_player(db_session, game.id)
    resources.population_cubes = {"money": 0, "science": 0, "materials": 10}
    await db_session.flush()
    await _grant_tech(db_session, player.id, "morphogenesis")
    hex_tile = await _make_owned_hex(db_session, game.id, player.id, [{"type": "money", "advanced": False}])

    result = await execute_colonize(db_session, game.id, player.id, hex_tile.id, 0)

    assert result["cube_type"] == "materials"


# ---------------------------------------------------------------------------
# Influence withdrawal
# ---------------------------------------------------------------------------

async def test_withdraw_influence_clears_ownership(db_session: AsyncSession):
    game = await _make_game(db_session)
    player, resources = await _make_player(db_session, game.id)
    hex_tile = await _make_owned_hex(db_session, game.id, player.id, [])

    result = await execute_withdraw_influence(db_session, game.id, player.id, hex_tile.id)

    assert result["disc_returned"] is True
    await db_session.refresh(hex_tile)
    assert hex_tile.owner_player_id is None


async def test_withdraw_influence_returns_disc(db_session: AsyncSession):
    game = await _make_game(db_session)
    player, resources = await _make_player(db_session, game.id)
    hex_tile = await _make_owned_hex(db_session, game.id, player.id, [])

    initial_used = resources.influence_discs_used
    await execute_withdraw_influence(db_session, game.id, player.id, hex_tile.id)

    await db_session.refresh(resources)
    assert resources.influence_discs_used == initial_used - 1


async def test_withdraw_influence_returns_cubes_to_supply(db_session: AsyncSession):
    game = await _make_game(db_session)
    player, resources = await _make_player(db_session, game.id)
    planets = [{"type": "money", "advanced": False}, {"type": "science", "advanced": False}]
    hex_tile = await _make_owned_hex(db_session, game.id, player.id, planets)

    # Manually place population cubes
    db_session.add(PlanetPopulation(
        hex_tile_id=hex_tile.id, planet_slot=0,
        population_type="money", owner_player_id=player.id,
    ))
    db_session.add(PlanetPopulation(
        hex_tile_id=hex_tile.id, planet_slot=1,
        population_type="science", owner_player_id=player.id,
    ))
    await db_session.flush()

    initial_money = resources.population_cubes.get("money", 0)
    initial_science = resources.population_cubes.get("science", 0)

    result = await execute_withdraw_influence(db_session, game.id, player.id, hex_tile.id)

    assert result["cubes_returned"] == 2
    await db_session.refresh(resources)
    assert resources.population_cubes["money"] == initial_money + 1
    assert resources.population_cubes["science"] == initial_science + 1


async def test_withdraw_influence_removes_structures(db_session: AsyncSession):
    game = await _make_game(db_session)
    player, resources = await _make_player(db_session, game.id)
    hex_tile = await _make_owned_hex(db_session, game.id, player.id, [])

    # Manually place an orbital
    db_session.add(HexStructure(
        hex_tile_id=hex_tile.id, owner_player_id=player.id, structure_type="orbital"
    ))
    await db_session.flush()

    result = await execute_withdraw_influence(db_session, game.id, player.id, hex_tile.id)

    assert result["structures_removed"] == 1

    # Verify structure is gone
    struct_result = await db_session.execute(
        select(HexStructure).where(HexStructure.hex_tile_id == hex_tile.id)
    )
    assert struct_result.scalar_one_or_none() is None


async def test_withdraw_influence_fails_on_unowned_hex(db_session: AsyncSession):
    game = await _make_game(db_session)
    player, _ = await _make_player(db_session, game.id)
    other, _ = await _make_player(db_session, game.id, index=1)
    hex_tile = await _make_owned_hex(db_session, game.id, other.id, [])

    with pytest.raises(ValueError, match="not controlled by you"):
        await execute_withdraw_influence(db_session, game.id, player.id, hex_tile.id)


async def test_withdraw_influence_blocked_on_homeworld(db_session: AsyncSession):
    game = await _make_game(db_session)
    player, _ = await _make_player(db_session, game.id)
    hex_tile = await _make_owned_hex(
        db_session, game.id, player.id, [],
        tile_type=TileType.homeworld,
    )

    with pytest.raises(ValueError, match="home system"):
        await execute_withdraw_influence(db_session, game.id, player.id, hex_tile.id)


async def test_withdraw_influence_blocked_on_starting_sector(db_session: AsyncSession):
    game = await _make_game(db_session)
    player, _ = await _make_player(db_session, game.id)
    hex_tile = await _make_owned_hex(
        db_session, game.id, player.id, [],
        tile_type=TileType.starting_sector,
    )

    with pytest.raises(ValueError, match="home system"):
        await execute_withdraw_influence(db_session, game.id, player.id, hex_tile.id)


# ---------------------------------------------------------------------------
# Orbital placement
# ---------------------------------------------------------------------------

async def test_place_orbital_requires_tech(db_session: AsyncSession):
    game = await _make_game(db_session)
    player, _ = await _make_player(db_session, game.id)
    hex_tile = await _make_owned_hex(db_session, game.id, player.id, [])

    with pytest.raises(ValueError, match="Orbital technology"):
        await execute_place_orbital(db_session, game.id, player.id, hex_tile.id)


async def test_place_orbital_with_orbital_tech_succeeds(db_session: AsyncSession):
    game = await _make_game(db_session)
    player, _ = await _make_player(db_session, game.id)
    await _grant_tech(db_session, player.id, "orbital")
    hex_tile = await _make_owned_hex(db_session, game.id, player.id, [])

    result = await execute_place_orbital(db_session, game.id, player.id, hex_tile.id)

    assert result["structure_type"] == "orbital"
    assert result["vp_at_game_end"] == 1


async def test_place_orbital_with_morphogenesis_tech_succeeds(db_session: AsyncSession):
    game = await _make_game(db_session)
    player, _ = await _make_player(db_session, game.id)
    await _grant_tech(db_session, player.id, "morphogenesis")
    hex_tile = await _make_owned_hex(db_session, game.id, player.id, [])

    result = await execute_place_orbital(db_session, game.id, player.id, hex_tile.id)

    assert result["structure_type"] == "orbital"


async def test_place_orbital_creates_hex_structure_row(db_session: AsyncSession):
    game = await _make_game(db_session)
    player, _ = await _make_player(db_session, game.id)
    await _grant_tech(db_session, player.id, "orbital")
    hex_tile = await _make_owned_hex(db_session, game.id, player.id, [])

    await execute_place_orbital(db_session, game.id, player.id, hex_tile.id)

    struct_result = await db_session.execute(
        select(HexStructure).where(
            HexStructure.hex_tile_id == hex_tile.id,
            HexStructure.structure_type == "orbital",
        )
    )
    assert struct_result.scalar_one_or_none() is not None


async def test_place_orbital_one_per_hex(db_session: AsyncSession):
    game = await _make_game(db_session)
    player, _ = await _make_player(db_session, game.id)
    await _grant_tech(db_session, player.id, "orbital")
    hex_tile = await _make_owned_hex(db_session, game.id, player.id, [])

    await execute_place_orbital(db_session, game.id, player.id, hex_tile.id)

    with pytest.raises(ValueError, match="already placed"):
        await execute_place_orbital(db_session, game.id, player.id, hex_tile.id)


async def test_place_orbital_requires_ownership(db_session: AsyncSession):
    game = await _make_game(db_session)
    player, _ = await _make_player(db_session, game.id)
    other, _ = await _make_player(db_session, game.id, index=1)
    await _grant_tech(db_session, player.id, "orbital")
    hex_tile = await _make_owned_hex(db_session, game.id, other.id, [])

    with pytest.raises(ValueError, match="not controlled by you"):
        await execute_place_orbital(db_session, game.id, player.id, hex_tile.id)


# ---------------------------------------------------------------------------
# Monolith placement
# ---------------------------------------------------------------------------

async def test_place_monolith_requires_tech(db_session: AsyncSession):
    game = await _make_game(db_session)
    player, _ = await _make_player(db_session, game.id)
    hex_tile = await _make_owned_hex(db_session, game.id, player.id, [])

    with pytest.raises(ValueError, match="Monolith ancient technology"):
        await execute_place_monolith(db_session, game.id, player.id, hex_tile.id)


async def test_place_monolith_with_tech_succeeds(db_session: AsyncSession):
    game = await _make_game(db_session)
    player, _ = await _make_player(db_session, game.id)
    await _grant_tech(db_session, player.id, "monolith")
    hex_tile = await _make_owned_hex(db_session, game.id, player.id, [])

    result = await execute_place_monolith(db_session, game.id, player.id, hex_tile.id)

    assert result["structure_type"] == "monolith"
    assert result["vp_at_game_end"] == 2


async def test_place_monolith_creates_hex_structure_row(db_session: AsyncSession):
    game = await _make_game(db_session)
    player, _ = await _make_player(db_session, game.id)
    await _grant_tech(db_session, player.id, "monolith")
    hex_tile = await _make_owned_hex(db_session, game.id, player.id, [])

    await execute_place_monolith(db_session, game.id, player.id, hex_tile.id)

    struct_result = await db_session.execute(
        select(HexStructure).where(
            HexStructure.hex_tile_id == hex_tile.id,
            HexStructure.structure_type == "monolith",
        )
    )
    assert struct_result.scalar_one_or_none() is not None


async def test_place_monolith_one_per_hex(db_session: AsyncSession):
    game = await _make_game(db_session)
    player, _ = await _make_player(db_session, game.id)
    await _grant_tech(db_session, player.id, "monolith")
    hex_tile = await _make_owned_hex(db_session, game.id, player.id, [])

    await execute_place_monolith(db_session, game.id, player.id, hex_tile.id)

    with pytest.raises(ValueError, match="already placed"):
        await execute_place_monolith(db_session, game.id, player.id, hex_tile.id)


async def test_place_monolith_requires_ownership(db_session: AsyncSession):
    game = await _make_game(db_session)
    player, _ = await _make_player(db_session, game.id)
    other, _ = await _make_player(db_session, game.id, index=1)
    await _grant_tech(db_session, player.id, "monolith")
    hex_tile = await _make_owned_hex(db_session, game.id, other.id, [])

    with pytest.raises(ValueError, match="not controlled by you"):
        await execute_place_monolith(db_session, game.id, player.id, hex_tile.id)


# ---------------------------------------------------------------------------
# Structure VP scoring
# ---------------------------------------------------------------------------

async def test_count_structures_vp_empty(db_session: AsyncSession):
    game = await _make_game(db_session)
    player, _ = await _make_player(db_session, game.id)

    vp = await count_structures_vp(db_session, player.id)
    assert vp == 0


async def test_count_structures_vp_one_orbital(db_session: AsyncSession):
    game = await _make_game(db_session)
    player, _ = await _make_player(db_session, game.id)
    hex_tile = await _make_owned_hex(db_session, game.id, player.id, [])

    db_session.add(HexStructure(
        hex_tile_id=hex_tile.id, owner_player_id=player.id, structure_type="orbital"
    ))
    await db_session.flush()

    vp = await count_structures_vp(db_session, player.id)
    assert vp == 1


async def test_count_structures_vp_one_monolith(db_session: AsyncSession):
    game = await _make_game(db_session)
    player, _ = await _make_player(db_session, game.id)
    hex_tile = await _make_owned_hex(db_session, game.id, player.id, [])

    db_session.add(HexStructure(
        hex_tile_id=hex_tile.id, owner_player_id=player.id, structure_type="monolith"
    ))
    await db_session.flush()

    vp = await count_structures_vp(db_session, player.id)
    assert vp == 2


async def test_count_structures_vp_combined(db_session: AsyncSession):
    game = await _make_game(db_session)
    player, _ = await _make_player(db_session, game.id)
    hex1 = await _make_owned_hex(db_session, game.id, player.id, [], q=1, r=0)
    hex2 = await _make_owned_hex(db_session, game.id, player.id, [], q=2, r=0)
    hex3 = await _make_owned_hex(db_session, game.id, player.id, [], q=3, r=0)

    db_session.add(HexStructure(hex_tile_id=hex1.id, owner_player_id=player.id, structure_type="orbital"))
    db_session.add(HexStructure(hex_tile_id=hex2.id, owner_player_id=player.id, structure_type="monolith"))
    db_session.add(HexStructure(hex_tile_id=hex3.id, owner_player_id=player.id, structure_type="orbital"))
    await db_session.flush()

    vp = await count_structures_vp(db_session, player.id)
    # orbital(1) + monolith(2) + orbital(1) = 4
    assert vp == 4


async def test_count_structures_vp_only_own_player(db_session: AsyncSession):
    """VP count is per-player — other players' structures are excluded."""
    game = await _make_game(db_session)
    player, _ = await _make_player(db_session, game.id)
    other, _ = await _make_player(db_session, game.id, index=1)
    hex_tile = await _make_owned_hex(db_session, game.id, other.id, [])

    db_session.add(HexStructure(
        hex_tile_id=hex_tile.id, owner_player_id=other.id, structure_type="monolith"
    ))
    await db_session.flush()

    vp = await count_structures_vp(db_session, player.id)
    assert vp == 0


# ---------------------------------------------------------------------------
# Discovery-tile orbital placement
# ---------------------------------------------------------------------------

async def test_place_orbital_from_discovery_no_tech_required(db_session: AsyncSession):
    game = await _make_game(db_session)
    player, _ = await _make_player(db_session, game.id)
    hex_tile = await _make_owned_hex(db_session, game.id, player.id, [])

    # No tech granted — discovery tile bypasses the tech requirement
    result = await place_orbital_from_discovery(db_session, player.id, hex_tile.id)

    assert result is not None
    assert result.structure_type == "orbital"
    assert result.owner_player_id == player.id


async def test_place_orbital_from_discovery_unowned_hex_returns_none(db_session: AsyncSession):
    game = await _make_game(db_session)
    player, _ = await _make_player(db_session, game.id)
    other, _ = await _make_player(db_session, game.id, index=1)
    # Hex owned by other player
    hex_tile = await _make_owned_hex(db_session, game.id, other.id, [])

    result = await place_orbital_from_discovery(db_session, player.id, hex_tile.id)

    assert result is None


async def test_place_orbital_from_discovery_creates_structure_row(db_session: AsyncSession):
    game = await _make_game(db_session)
    player, _ = await _make_player(db_session, game.id)
    hex_tile = await _make_owned_hex(db_session, game.id, player.id, [])

    await place_orbital_from_discovery(db_session, player.id, hex_tile.id)

    struct_result = await db_session.execute(
        select(HexStructure).where(
            HexStructure.hex_tile_id == hex_tile.id,
            HexStructure.owner_player_id == player.id,
            HexStructure.structure_type == "orbital",
        )
    )
    assert struct_result.scalar_one_or_none() is not None
