"""rules: Task 8 – player economy, influence, and upkeep state.

Tests cover:
- Starting economy allocation from faction_id data
- Starting economy fallback from species data
- colony_ships initialised from faction data
- Population cube types use money/science/materials (not orbital/advanced/gauss)
- spend_resources atomic validation (single and multi-resource)
- Insufficient resource rejection with no partial mutation
- get_player_economy returns complete breakdown
- Upkeep income calculation from colony planets
- Upkeep influence cost deduction
- Bankruptcy handling during upkeep
- Influence disc reset after upkeep
- Colony income projected correctly in economy breakdown
"""

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import GamePhase, GameStatus
from app.models.game import Game
from app.models.hex_tile import HexTile, TileType
from app.models.planet_population import PlanetPopulation
from app.models.player import Player, Species
from app.models.player_resources import PlayerResources
from app.models.system import System
from app.models.user import User
from app.services.resource_service import (
    _starting_economy_from_faction,
    create_player_resources,
    get_player_economy,
    get_player_resources,
    perform_upkeep_for_player,
    spend_resources,
)


pytestmark = pytest.mark.rules


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


async def _make_player(
    db: AsyncSession,
    *,
    faction_id: str | None = None,
    species: Species | None = None,
) -> Player:
    user = User(
        email=f"econ_{id(db)}_{faction_id or (species.value if species else 'none')}@test.com",
        username=f"econ_{id(db)}_{faction_id or (species.value if species else 'none')}",
        hashed_password="x",
    )
    db.add(user)
    await db.flush()

    game = Game(
        name=f"econ-game-{id(db)}",
        status=GameStatus.active,
        max_players=2,
        current_round=1,
        current_phase=GamePhase.action,
        host_user_id=user.id,
    )
    db.add(game)
    await db.flush()

    player = Player(
        game_id=game.id,
        user_id=user.id,
        faction_id=faction_id,
        species=species,
        turn_order=0,
    )
    db.add(player)
    await db.flush()
    return player


async def _make_resources(
    db: AsyncSession,
    player_id: int,
    *,
    money: int = 10,
    science: int = 10,
    materials: int = 10,
    colony_ships: int = 3,
    influence_discs_total: int = 11,
    influence_discs_used: int = 0,
    population_cubes: dict | None = None,
) -> PlayerResources:
    resources = PlayerResources(
        player_id=player_id,
        money=money,
        science=science,
        materials=materials,
        population_cubes=population_cubes or {"money": 3, "science": 3, "materials": 3},
        tradespheres=0,
        colony_ships=colony_ships,
        influence_discs_total=influence_discs_total,
        influence_discs_used=influence_discs_used,
    )
    db.add(resources)
    await db.flush()
    return resources


async def _make_owned_hex_with_planet(
    db: AsyncSession,
    game_id: int,
    player_id: int,
    planet_type: str,
    advanced: bool = False,
) -> int:
    """Create an explored, player-owned hex with one planet and return hex_tile_id."""
    hex_tile = HexTile(
        game_id=game_id,
        q=0,
        r=0,
        tile_type=TileType.inner,
        is_explored=True,
        owner_player_id=player_id,
    )
    db.add(hex_tile)
    await db.flush()

    system = System(
        hex_tile_id=hex_tile.id,
        name="Econ Test System",
        planets=[{"type": planet_type, "advanced": advanced}],
        wormholes=[0],
        ancient_ships_count=0,
    )
    db.add(system)
    await db.flush()

    pop = PlanetPopulation(
        hex_tile_id=hex_tile.id,
        planet_slot=0,
        population_type=planet_type,
        owner_player_id=player_id,
    )
    db.add(pop)
    await db.flush()

    return hex_tile.id


# ---------------------------------------------------------------------------
# Starting economy from faction data
# ---------------------------------------------------------------------------


class TestStartingEconomyFromFaction:
    def test_terran_directorate_starting_values(self):
        eco = _starting_economy_from_faction("terran_directorate")
        assert eco["money"] == 3
        assert eco["science"] == 3
        assert eco["materials"] == 3
        assert eco["colony_ships"] == 3

    def test_eridani_empire_starting_money(self):
        eco = _starting_economy_from_faction("eridani_empire")
        assert eco["money"] == 6
        assert eco["colony_ships"] == 2

    def test_hydran_progress_starting_science(self):
        eco = _starting_economy_from_faction("hydran_progress")
        assert eco["science"] == 6

    def test_planta_zero_colony_ships(self):
        eco = _starting_economy_from_faction("planta")
        assert eco["colony_ships"] == 0

    def test_mechanema_starting_materials(self):
        eco = _starting_economy_from_faction("mechanema")
        assert eco["materials"] == 6

    def test_unknown_faction_returns_empty(self):
        eco = _starting_economy_from_faction("nonexistent_faction")
        assert eco == {}



# ---------------------------------------------------------------------------
# create_player_resources
# ---------------------------------------------------------------------------


class TestCreatePlayerResources:
    async def test_eridani_empire_starting_economy(self, db_session: AsyncSession):
        """Eridani Empire faction gives 6 money as per faction rules."""
        player = await _make_player(db_session, faction_id="eridani_empire")
        resources = await create_player_resources(player, db_session)
        assert resources.money == 6
        assert resources.colony_ships == 2

    async def test_no_faction_falls_back_to_defaults(self, db_session: AsyncSession):
        """Player with no faction_id gets hardcoded defaults (game_service blocks start, but
        the resource function is defensive)."""
        player = await _make_player(db_session)
        resources = await create_player_resources(player, db_session)
        assert resources.money == 3
        assert resources.science == 3
        assert resources.materials == 3

    async def test_mechanema_materials_from_faction(self, db_session: AsyncSession):
        player = await _make_player(db_session, faction_id="mechanema")
        resources = await create_player_resources(player, db_session)
        assert resources.materials == 6
        assert resources.colony_ships == 3

    async def test_population_cubes_use_correct_type_names(self, db_session: AsyncSession):
        player = await _make_player(db_session, faction_id="terran_directorate")
        resources = await create_player_resources(player, db_session)
        cubes = resources.population_cubes
        # Rules-accurate type names (money/science/materials), not orbital/advanced/gauss
        assert "money" in cubes
        assert "science" in cubes
        assert "materials" in cubes
        assert "orbital" not in cubes
        assert "advanced" not in cubes
        assert "gauss" not in cubes

    async def test_influence_discs_start_at_eleven(self, db_session: AsyncSession):
        player = await _make_player(db_session, faction_id="terran_directorate")
        resources = await create_player_resources(player, db_session)
        assert resources.influence_discs_total == 11
        assert resources.influence_discs_used == 0

    async def test_defaults_when_no_faction_or_species(self, db_session: AsyncSession):
        player = await _make_player(db_session)
        resources = await create_player_resources(player, db_session)
        assert resources.money == 3
        assert resources.colony_ships == 3


# ---------------------------------------------------------------------------
# spend_resources – atomic validation
# ---------------------------------------------------------------------------


class TestSpendResources:
    async def test_deducts_single_resource(self, db_session: AsyncSession):
        player = await _make_player(db_session, faction_id="terran_directorate")
        await _make_resources(db_session, player.id, money=10)

        await spend_resources(player.id, db_session, money=4)

        res = await get_player_resources(player.id, db_session)
        assert res.money == 6

    async def test_deducts_multiple_resources_atomically(self, db_session: AsyncSession):
        player = await _make_player(db_session, faction_id="terran_directorate")
        await _make_resources(db_session, player.id, money=5, science=8, materials=3)

        await spend_resources(player.id, db_session, money=5, science=3, materials=3)

        res = await get_player_resources(player.id, db_session)
        assert res.money == 0
        assert res.science == 5
        assert res.materials == 0

    async def test_raises_if_insufficient_money(self, db_session: AsyncSession):
        player = await _make_player(db_session, faction_id="terran_directorate")
        await _make_resources(db_session, player.id, money=2)

        with pytest.raises(ValueError, match="money"):
            await spend_resources(player.id, db_session, money=5)

    async def test_no_partial_mutation_on_failure(self, db_session: AsyncSession):
        """If any resource check fails, none should be deducted."""
        player = await _make_player(db_session, faction_id="terran_directorate")
        await _make_resources(db_session, player.id, money=10, science=1, materials=10)

        with pytest.raises(ValueError, match="science"):
            await spend_resources(player.id, db_session, money=5, science=5)

        res = await get_player_resources(player.id, db_session)
        # money should NOT have been deducted (no partial state)
        assert res.money == 10
        assert res.science == 1

    async def test_raises_if_no_resources_record(self, db_session: AsyncSession):
        player = await _make_player(db_session, faction_id="terran_directorate")
        # No resources record created
        with pytest.raises(ValueError, match="no resources record"):
            await spend_resources(player.id, db_session, money=1)


# ---------------------------------------------------------------------------
# get_player_economy – complete breakdown
# ---------------------------------------------------------------------------


class TestGetPlayerEconomy:
    async def test_returns_none_for_missing_resources(self, db_session: AsyncSession):
        player = await _make_player(db_session, faction_id="terran_directorate")
        result = await get_player_economy(player.id, db_session)
        assert result is None

    async def test_basic_fields_populated(self, db_session: AsyncSession):
        player = await _make_player(db_session, faction_id="eridani_empire")
        await _make_resources(db_session, player.id, money=6, science=2, materials=2, colony_ships=2)

        eco = await get_player_economy(player.id, db_session)
        assert eco is not None
        assert eco.player_id == player.id
        assert eco.money == 6
        assert eco.science == 2
        assert eco.materials == 2
        assert eco.colony_ships == 2

    async def test_influence_disc_remaining_calculated(self, db_session: AsyncSession):
        player = await _make_player(db_session, faction_id="terran_directorate")
        await _make_resources(
            db_session, player.id,
            influence_discs_total=11, influence_discs_used=3
        )

        eco = await get_player_economy(player.id, db_session)
        assert eco.influence_discs_remaining == 8

    async def test_projected_income_from_colonies(self, db_session: AsyncSession):
        player = await _make_player(db_session, faction_id="terran_directorate")
        await _make_resources(db_session, player.id)

        result = await db_session.execute(select(Player).where(Player.id == player.id))
        p = result.scalar_one()
        game_id = p.game_id

        # Create money and science colony planets
        await _make_owned_hex_with_planet(db_session, game_id, player.id, "money")
        await _make_owned_hex_with_planet(db_session, game_id, player.id, "science")

        eco = await get_player_economy(player.id, db_session)
        assert eco.projected_income["money"] == 1
        assert eco.projected_income["science"] == 1
        assert eco.projected_income["materials"] == 0

    async def test_influence_upkeep_equals_owned_hex_count(self, db_session: AsyncSession):
        player = await _make_player(db_session, faction_id="terran_directorate")
        await _make_resources(db_session, player.id)

        result = await db_session.execute(select(Player).where(Player.id == player.id))
        p = result.scalar_one()
        game_id = p.game_id

        await _make_owned_hex_with_planet(db_session, game_id, player.id, "money")
        await _make_owned_hex_with_planet(db_session, game_id, player.id, "science")

        eco = await get_player_economy(player.id, db_session)
        assert eco.influence_upkeep == 2

    async def test_net_money_next_upkeep_calculation(self, db_session: AsyncSession):
        player = await _make_player(db_session, faction_id="terran_directorate")
        await _make_resources(db_session, player.id)

        result = await db_session.execute(select(Player).where(Player.id == player.id))
        p = result.scalar_one()
        game_id = p.game_id

        # 1 money planet income, 2 owned hexes → upkeep cost 2 → net = -1
        await _make_owned_hex_with_planet(db_session, game_id, player.id, "money")
        # second hex with science planet (no money income from it)
        await _make_owned_hex_with_planet(db_session, game_id, player.id, "science")

        eco = await get_player_economy(player.id, db_session)
        assert eco.net_money_next_upkeep == 1 - 2  # 1 income - 2 upkeep = -1

    async def test_population_cube_types_are_money_science_materials(self, db_session: AsyncSession):
        player = await _make_player(db_session, faction_id="terran_directorate")
        await _make_resources(db_session, player.id)

        eco = await get_player_economy(player.id, db_session)
        assert "money" in eco.population_cubes
        assert "science" in eco.population_cubes
        assert "materials" in eco.population_cubes
        assert "orbital" not in eco.population_cubes


# ---------------------------------------------------------------------------
# Upkeep calculations
# ---------------------------------------------------------------------------


class TestUpkeepCalculations:
    async def test_colony_income_added_on_upkeep(self, db_session: AsyncSession):
        player = await _make_player(db_session, faction_id="terran_directorate")
        await _make_resources(db_session, player.id, money=0, science=0, materials=0)

        result = await db_session.execute(select(Player).where(Player.id == player.id))
        p = result.scalar_one()
        game_id = p.game_id

        await _make_owned_hex_with_planet(db_session, game_id, player.id, "materials")

        upkeep = await perform_upkeep_for_player(player.id, db_session)
        assert upkeep["materials_gained"] == 1

        res = await get_player_resources(player.id, db_session)
        # Influence cost for 1 hex = 1 money; player had 0, so money stays at 0 (bankruptcy)
        assert res.materials == 1

    async def test_influence_cost_deducted_on_upkeep(self, db_session: AsyncSession):
        player = await _make_player(db_session, faction_id="terran_directorate")
        await _make_resources(db_session, player.id, money=10)

        result = await db_session.execute(select(Player).where(Player.id == player.id))
        p = result.scalar_one()
        game_id = p.game_id

        await _make_owned_hex_with_planet(db_session, game_id, player.id, "money")
        await _make_owned_hex_with_planet(db_session, game_id, player.id, "money")

        upkeep = await perform_upkeep_for_player(player.id, db_session)
        assert upkeep["influence_cost"] == 2

        res = await get_player_resources(player.id, db_session)
        # Started with 10, gained 2 money income, paid 2 influence → 10
        assert res.money == 10

    async def test_disc_reset_after_upkeep(self, db_session: AsyncSession):
        player = await _make_player(db_session, faction_id="terran_directorate")
        await _make_resources(
            db_session, player.id, money=10,
            influence_discs_total=11, influence_discs_used=5
        )
        # No colony hexes → upkeep keeps 0 discs on colony tiles, so all discs return
        await perform_upkeep_for_player(player.id, db_session)
        res = await get_player_resources(player.id, db_session)
        # 0 colony hexes → influence_discs_used resets to 0
        assert res.influence_discs_used == 0

    async def test_starting_colony_ships_from_faction(self, db_session: AsyncSession):
        player = await _make_player(db_session, faction_id="eridani_empire")
        resources = await create_player_resources(player, db_session)
        # Eridani Empire has 2 colony ships
        assert resources.colony_ships == 2

    async def test_starting_colony_ships_planta_zero(self, db_session: AsyncSession):
        player = await _make_player(db_session, faction_id="planta")
        resources = await create_player_resources(player, db_session)
        assert resources.colony_ships == 0


# ---------------------------------------------------------------------------
# No buildable colony ships
# ---------------------------------------------------------------------------


class TestNoBuildableColonyShips:
    def test_colony_ship_not_in_build_costs(self):
        from app.services.resource_service import BUILD_COSTS
        assert "colony_ship" not in BUILD_COSTS

    async def test_build_colony_ship_raises_error(self, db_session: AsyncSession):
        from app.services.resource_service import validate_and_deduct_build_cost
        player = await _make_player(db_session, faction_id="terran_directorate")
        await _make_resources(db_session, player.id, materials=10)
        with pytest.raises(ValueError, match="Unknown ship type"):
            await validate_and_deduct_build_cost(player.id, "colony_ship", db_session)

    def test_only_canonical_ship_types_in_build_costs(self):
        from app.services.resource_service import BUILD_COSTS
        assert set(BUILD_COSTS.keys()) == {"interceptor", "cruiser", "dreadnought", "starbase"}


# ---------------------------------------------------------------------------
# No tradespheres in upkeep income
# ---------------------------------------------------------------------------


class TestNoTradesphereUpkeep:
    async def test_upkeep_income_is_colony_only(self, db_session: AsyncSession):
        """Upkeep money income comes only from colony planets, not from tradespheres."""
        player = await _make_player(db_session, faction_id="terran_directorate")
        await _make_resources(db_session, player.id, money=0, science=0, materials=0)

        result = await db_session.execute(select(Player).where(Player.id == player.id))
        p = result.scalar_one()
        game_id = p.game_id

        # One money colony planet
        await _make_owned_hex_with_planet(db_session, game_id, player.id, "money")

        upkeep = await perform_upkeep_for_player(player.id, db_session)
        # money_gained == 1 (one money colony), not inflated by tradespheres
        assert upkeep["money_gained"] == 1

    async def test_upkeep_with_no_colonies_gives_zero_income(self, db_session: AsyncSession):
        """Player with no colony planets receives 0 income during upkeep."""
        player = await _make_player(db_session, faction_id="terran_directorate")
        await _make_resources(db_session, player.id, money=5)

        upkeep = await perform_upkeep_for_player(player.id, db_session)
        assert upkeep["money_gained"] == 0
        assert upkeep["science_gained"] == 0
        assert upkeep["materials_gained"] == 0

        res = await get_player_resources(player.id, db_session)
        assert res.money == 5  # unchanged — no income, no influence cost


# ---------------------------------------------------------------------------
# Colony ship refresh during upkeep
# ---------------------------------------------------------------------------


class TestColonyShipRefresh:
    async def test_colony_ships_replenished_to_faction_count_on_upkeep(
        self, db_session: AsyncSession
    ):
        """Colony ships are replenished to the faction starting count each upkeep."""
        player = await _make_player(db_session, faction_id="terran_directorate")
        # Terran starts with 3 colony ships; deplete to 1 before upkeep
        await _make_resources(db_session, player.id, money=10, colony_ships=1)

        await perform_upkeep_for_player(player.id, db_session)

        res = await get_player_resources(player.id, db_session)
        assert res.colony_ships == 3  # replenished to Terran starting count

    async def test_colony_ships_replenished_for_eridani(self, db_session: AsyncSession):
        """Eridani Empire's 2-ship starting count is used during replenishment."""
        player = await _make_player(db_session, faction_id="eridani_empire")
        await _make_resources(db_session, player.id, money=10, colony_ships=0)

        await perform_upkeep_for_player(player.id, db_session)

        res = await get_player_resources(player.id, db_session)
        assert res.colony_ships == 2  # Eridani's starting count

    async def test_planta_colony_ships_remain_zero_after_upkeep(
        self, db_session: AsyncSession
    ):
        """Planta has 0 colony ships — replenishment keeps them at 0."""
        player = await _make_player(db_session, faction_id="planta")
        await _make_resources(db_session, player.id, money=10, colony_ships=0)

        await perform_upkeep_for_player(player.id, db_session)

        res = await get_player_resources(player.id, db_session)
        assert res.colony_ships == 0


# ---------------------------------------------------------------------------
# Population cube graveyard / storage handling
# ---------------------------------------------------------------------------


class TestPopulationCubeStorage:
    async def test_cubes_returned_to_supply_on_bankruptcy_removal(
        self, db_session: AsyncSession
    ):
        """When a colony hex is removed during bankruptcy, its population cubes
        return to the player's supply (the canonical 'graveyard' behavior)."""
        from app.services.colony_service import remove_one_colony_for_bankruptcy
        from app.models.hex_tile import HexTile, TileType

        player = await _make_player(db_session, faction_id="terran_directorate")
        resources = await _make_resources(
            db_session, player.id, money=0,
            population_cubes={"money": 2, "science": 2, "materials": 2},
        )
        result = await db_session.execute(select(Player).where(Player.id == player.id))
        p = result.scalar_one()
        game_id = p.game_id

        # Create owned hex with a money planet and place a cube
        hex_tile = HexTile(
            game_id=game_id, q=5, r=5,
            tile_type=TileType.inner, is_explored=True,
            owner_player_id=player.id,
        )
        db_session.add(hex_tile)
        await db_session.flush()

        from app.models.system import System
        from app.models.planet_population import PlanetPopulation

        system = System(
            hex_tile_id=hex_tile.id, name="Bankrupt System",
            planets=[{"type": "money", "advanced": False}],
            wormholes=[0], ancient_ships_count=0,
        )
        db_session.add(system)
        await db_session.flush()

        pop = PlanetPopulation(
            hex_tile_id=hex_tile.id, planet_slot=0,
            population_type="money", owner_player_id=player.id,
        )
        db_session.add(pop)
        await db_session.flush()

        initial_money_cubes = resources.population_cubes["money"]
        removed = await remove_one_colony_for_bankruptcy(db_session, player.id)

        assert removed is True
        await db_session.refresh(resources)
        # money cube returned to supply
        assert resources.population_cubes["money"] == initial_money_cubes + 1

    async def test_advanced_planet_contributes_double_income(
        self, db_session: AsyncSession
    ):
        """Advanced planet slots produce 2 resources per upkeep round."""
        player = await _make_player(db_session, faction_id="terran_directorate")
        await _make_resources(db_session, player.id, money=0)

        result = await db_session.execute(select(Player).where(Player.id == player.id))
        p = result.scalar_one()
        game_id = p.game_id

        await _make_owned_hex_with_planet(db_session, game_id, player.id, "science", advanced=True)

        upkeep = await perform_upkeep_for_player(player.id, db_session)
        assert upkeep["science_gained"] == 2  # advanced planet = 2 science

    async def test_economy_payload_has_no_tradespheres_field(
        self, db_session: AsyncSession
    ):
        """PlayerEconomy API payload does not expose tradespheres (removed from model)."""
        from app.models.player_economy import PlayerEconomy
        import dataclasses
        field_names = {f.name for f in dataclasses.fields(PlayerEconomy)}
        assert "tradespheres" not in field_names
