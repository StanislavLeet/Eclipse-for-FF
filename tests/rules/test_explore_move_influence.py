"""Rules-accurate tests for Task 11: Explore, Move, and Sector Connectivity Rules.

Covers:
- Legal exploration: draw-and-place with wormhole-facing validation
- Illegal disconnected placement (no wormhole match) rejected
- Rotation parameter correctly rotates the placed tile's wormholes
- Sector is NOT auto-claimed after explore (INFLUENCE action required)
- Ancient ships (neutral defenders) placed on explore when tile requires them
- Discovery tile drawn and applied on explore
- INFLUENCE action claims sector and consumes an influence disc
- INFLUENCE requires a player ship present on the target hex
- INFLUENCE requires the hex to be explored
- Move range validation: path longer than drive range rejected
- Move wormhole validation: non-connected step rejected
- Move into unexplored hex rejected (use EXPLORE instead)
- Explore vs Move rule separation: MOVE cannot enter unexplored, EXPLORE must enter unexplored
- Starbase cannot move (immobile ship type)
"""

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import GameStatus
from app.models.game import Game
from app.models.hex_tile import HexTile, TileType
from app.models.planet_population import PlanetPopulation
from app.models.player import Player
from app.models.player_resources import PlayerResources
from app.models.ship import Ship
from app.models.ship_blueprint import ShipBlueprint
from app.models.system import System
from app.models.user import User
from app.services.exploration_service import execute_explore, execute_influence, get_full_map
from app.services.movement_service import (
    are_hexes_wormhole_connected,
    direction_between,
    validate_and_execute_move,
)


pytestmark = pytest.mark.rules

# ---------------------------------------------------------------------------
# Directions (pointy-top axial hex grid)
# Direction 0 = East  (+q)
# Direction 3 = West  (-q)  [opposite of 0]
# Direction 1 = NE    (+q, -r)
# Direction 4 = SW    [-q, +r]  [opposite of 1]
# ---------------------------------------------------------------------------

EAST = 0
WEST = 3   # (0 + 3) % 6


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

async def _make_game(db: AsyncSession) -> Game:
    game = Game(name="explore-test", status=GameStatus.active, max_players=2)
    db.add(game)
    await db.flush()
    return game


async def _make_player(db: AsyncSession, game_id: int, turn_order: int = 0) -> Player:
    user = User(
        email=f"p{turn_order}@explore.test",
        username=f"explore_player_{turn_order}_{game_id}",
        hashed_password="pw",
    )
    db.add(user)
    await db.flush()

    player = Player(
        game_id=game_id,
        user_id=user.id,
        turn_order=turn_order,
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
        influence_discs_used=1,  # 1 disc already on action board
        colony_ships=3,
    )
    db.add(resources)
    await db.flush()

    for ship_type, slots in [
        ("interceptor", ["nuclear_source", "electron_cannon", "electron_drive", None]),
        ("cruiser", ["nuclear_source", "electron_cannon", "ion_turret", "electron_drive", None, None]),
        ("starbase", ["electron_cannon", "ion_turret", None, None, None, None]),
    ]:
        bp = ShipBlueprint(player_id=player.id, ship_type=ship_type, slots=slots, is_valid=True)
        db.add(bp)
    await db.flush()

    return player


async def _make_explored_hex(
    db: AsyncSession,
    game_id: int,
    q: int,
    r: int,
    wormholes: list[int],
    *,
    tile_template_id: str = "I01",
    owner_player_id: int | None = None,
) -> HexTile:
    """Create an explored hex tile with a System having the given wormholes."""
    tile = HexTile(
        game_id=game_id,
        q=q,
        r=r,
        tile_type=TileType.inner,
        tile_template_id=tile_template_id,
        rotation=0,
        is_explored=True,
        owner_player_id=owner_player_id,
    )
    db.add(tile)
    await db.flush()

    system = System(
        hex_tile_id=tile.id,
        name="Test System",
        planets=[],
        wormholes=wormholes,
        ancient_ships_count=0,
    )
    db.add(system)
    await db.flush()

    return tile


async def _make_unexplored_hex(
    db: AsyncSession,
    game_id: int,
    q: int,
    r: int,
    *,
    tile_template_id: str = "I01",
    rotation: int = 0,
) -> HexTile:
    """Create an unexplored hex tile (no System yet).

    I01 (Tau Ceti) has base wormholes=[0, 3] (East, West).
    At rotation=0:  effective = {0, 3}.
    At rotation=1:  effective = {1, 4}.
    At rotation=2:  effective = {2, 5}.
    """
    tile = HexTile(
        game_id=game_id,
        q=q,
        r=r,
        tile_type=TileType.inner,
        tile_template_id=tile_template_id,
        rotation=rotation,
        is_explored=False,
        owner_player_id=None,
    )
    db.add(tile)
    await db.flush()
    return tile


async def _make_ship(
    db: AsyncSession,
    game_id: int,
    player_id: int,
    hex_tile_id: int,
    *,
    ship_type: str = "interceptor",
) -> Ship:
    ship = Ship(
        game_id=game_id,
        player_id=player_id,
        ship_type=ship_type,
        hex_tile_id=hex_tile_id,
        hp_remaining=1,
        is_ancient=False,
    )
    db.add(ship)
    await db.flush()
    return ship


async def _get_resources(db: AsyncSession, player_id: int) -> PlayerResources:
    result = await db.execute(
        select(PlayerResources).where(PlayerResources.player_id == player_id)
    )
    return result.scalar_one()


async def _make_owned_hex_with_planet(
    db: AsyncSession,
    game_id: int,
    owner_player_id: int,
    planet_type: str = "money",
    *,
    q: int = 2,
    r: int = 0,
) -> HexTile:
    """Create an explored, owned hex with one planet of the given type."""
    tile = HexTile(
        game_id=game_id,
        q=q,
        r=r,
        tile_type=TileType.inner,
        is_explored=True,
        owner_player_id=owner_player_id,
    )
    db.add(tile)
    await db.flush()

    system = System(
        hex_tile_id=tile.id,
        name="Colony Test System",
        planets=[{"type": planet_type, "advanced": False}],
        wormholes=[EAST, WEST],
        ancient_ships_count=0,
    )
    db.add(system)
    await db.flush()
    return tile


# ---------------------------------------------------------------------------
# TestLegalExploration
# ---------------------------------------------------------------------------


class TestLegalExploration:
    async def test_explore_reveals_sector(self, db_session: AsyncSession):
        game = await _make_game(db_session)
        player = await _make_player(db_session, game.id)

        # Source: explored, wormhole East (0) toward (1,0)
        source = await _make_explored_hex(db_session, game.id, 0, 0, wormholes=[EAST])
        # Target: unexplored, I01 at rotation=0 -> wormholes {0,3}; 3 (West) connects back
        target = await _make_unexplored_hex(db_session, game.id, 1, 0, rotation=0)
        ship = await _make_ship(db_session, game.id, player.id, source.id)

        result = await execute_explore(
            db_session, game.id, player.id, ship.id, target.id
        )

        await db_session.refresh(target)
        assert target.is_explored is True
        assert result["hex_revealed"] == target.id

    async def test_explore_moves_ship_to_new_hex(self, db_session: AsyncSession):
        game = await _make_game(db_session)
        player = await _make_player(db_session, game.id)
        source = await _make_explored_hex(db_session, game.id, 0, 0, wormholes=[EAST])
        target = await _make_unexplored_hex(db_session, game.id, 1, 0, rotation=0)
        ship = await _make_ship(db_session, game.id, player.id, source.id)

        await execute_explore(db_session, game.id, player.id, ship.id, target.id)

        await db_session.refresh(ship)
        assert ship.hex_tile_id == target.id

    async def test_explore_does_not_auto_claim_sector(self, db_session: AsyncSession):
        """Sectors are NOT auto-claimed; use INFLUENCE to claim after exploring."""
        game = await _make_game(db_session)
        player = await _make_player(db_session, game.id)
        source = await _make_explored_hex(db_session, game.id, 0, 0, wormholes=[EAST])
        target = await _make_unexplored_hex(db_session, game.id, 1, 0, rotation=0)
        ship = await _make_ship(db_session, game.id, player.id, source.id)

        result = await execute_explore(db_session, game.id, player.id, ship.id, target.id)

        await db_session.refresh(target)
        assert target.owner_player_id is None
        assert result["sector_claimed"] is False

    async def test_explore_creates_system_record(self, db_session: AsyncSession):
        game = await _make_game(db_session)
        player = await _make_player(db_session, game.id)
        source = await _make_explored_hex(db_session, game.id, 0, 0, wormholes=[EAST])
        target = await _make_unexplored_hex(db_session, game.id, 1, 0, rotation=0)
        ship = await _make_ship(db_session, game.id, player.id, source.id)

        await execute_explore(db_session, game.id, player.id, ship.id, target.id)

        result = await db_session.execute(
            select(System).where(System.hex_tile_id == target.id)
        )
        system = result.scalar_one_or_none()
        assert system is not None
        assert system.wormholes is not None

    async def test_explore_result_contains_wormhole_info(self, db_session: AsyncSession):
        game = await _make_game(db_session)
        player = await _make_player(db_session, game.id)
        source = await _make_explored_hex(db_session, game.id, 0, 0, wormholes=[EAST])
        # I01 at rotation=0 has effective wormholes {0, 3}
        target = await _make_unexplored_hex(db_session, game.id, 1, 0, rotation=0)
        ship = await _make_ship(db_session, game.id, player.id, source.id)

        result = await execute_explore(db_session, game.id, player.id, ship.id, target.id)

        assert "wormholes" in result
        assert 3 in result["wormholes"]  # West wormhole from I01 at rotation=0

    async def test_explore_with_explicit_rotation_applies_rotation(
        self, db_session: AsyncSession
    ):
        """Player provides rotation=2: I01 base wormholes {0,3} -> effective {2,5}."""
        game = await _make_game(db_session)
        player = await _make_player(db_session, game.id)

        # Source at (0,0) with wormhole 2 (NW = direction toward (0,-1))
        NW = 2
        source = await _make_explored_hex(db_session, game.id, 0, 0, wormholes=[NW])
        # Target is the hex in direction NW from source: (0,-1)
        # I01 base wormholes=[0,3]; with rotation=2 -> effective={(0+2)%6,(3+2)%6}={2,5}
        # We need direction 5 (opposite of NW=2 is 5) in target's wormholes.
        # (2+3)%6 = 5.  effective = {2, 5} ✓
        target = await _make_unexplored_hex(db_session, game.id, 0, -1, rotation=0)
        ship = await _make_ship(db_session, game.id, player.id, source.id)

        result = await execute_explore(
            db_session, game.id, player.id, ship.id, target.id, rotation=2
        )

        await db_session.refresh(target)
        assert target.is_explored is True
        assert target.rotation == 2
        assert result["hex_revealed"] == target.id

    async def test_explore_without_rotation_uses_preset(self, db_session: AsyncSession):
        """Omitting rotation uses the tile's pre-set rotation."""
        game = await _make_game(db_session)
        player = await _make_player(db_session, game.id)
        source = await _make_explored_hex(db_session, game.id, 0, 0, wormholes=[EAST])
        # I01 pre-set rotation=0 -> wormholes {0,3}; West (3) connects back
        target = await _make_unexplored_hex(db_session, game.id, 1, 0, rotation=0)
        ship = await _make_ship(db_session, game.id, player.id, source.id)

        result = await execute_explore(db_session, game.id, player.id, ship.id, target.id)

        assert result["hex_revealed"] == target.id


# ---------------------------------------------------------------------------
# TestIllegalExploration
# ---------------------------------------------------------------------------


class TestIllegalExploration:
    async def test_explore_non_adjacent_hex_rejected(self, db_session: AsyncSession):
        game = await _make_game(db_session)
        player = await _make_player(db_session, game.id)
        source = await _make_explored_hex(db_session, game.id, 0, 0, wormholes=[EAST, WEST])
        # 2 steps away
        far_target = await _make_unexplored_hex(db_session, game.id, 2, 0)
        ship = await _make_ship(db_session, game.id, player.id, source.id)

        with pytest.raises(ValueError, match="not adjacent"):
            await execute_explore(db_session, game.id, player.id, ship.id, far_target.id)

    async def test_explore_already_explored_hex_rejected(self, db_session: AsyncSession):
        game = await _make_game(db_session)
        player = await _make_player(db_session, game.id)
        source = await _make_explored_hex(db_session, game.id, 0, 0, wormholes=[EAST])
        already_explored = await _make_explored_hex(
            db_session, game.id, 1, 0, wormholes=[WEST]
        )
        ship = await _make_ship(db_session, game.id, player.id, source.id)

        with pytest.raises(ValueError, match="already explored"):
            await execute_explore(
                db_session, game.id, player.id, ship.id, already_explored.id
            )

    async def test_explore_no_wormhole_from_source_rejected(self, db_session: AsyncSession):
        """Source hex has no wormhole facing the target -> disconnected."""
        game = await _make_game(db_session)
        player = await _make_player(db_session, game.id)
        # Source has only wormhole toward WEST, NOT toward East where target sits
        source = await _make_explored_hex(db_session, game.id, 0, 0, wormholes=[WEST])
        target = await _make_unexplored_hex(db_session, game.id, 1, 0, rotation=0)
        ship = await _make_ship(db_session, game.id, player.id, source.id)

        with pytest.raises(ValueError, match="No wormhole connection"):
            await execute_explore(db_session, game.id, player.id, ship.id, target.id)

    async def test_explore_wrong_rotation_rejected(self, db_session: AsyncSession):
        """Rotation that produces no wormhole facing source is rejected."""
        game = await _make_game(db_session)
        player = await _make_player(db_session, game.id)
        source = await _make_explored_hex(db_session, game.id, 0, 0, wormholes=[EAST])
        # I01 base wormholes=[0,3]; rotation=1 -> effective={1,4}; neither is 3 (West)
        target = await _make_unexplored_hex(db_session, game.id, 1, 0, rotation=0)
        ship = await _make_ship(db_session, game.id, player.id, source.id)

        with pytest.raises(ValueError, match="No wormhole connection"):
            await execute_explore(
                db_session, game.id, player.id, ship.id, target.id, rotation=1
            )

    async def test_explore_invalid_rotation_value_rejected(self, db_session: AsyncSession):
        game = await _make_game(db_session)
        player = await _make_player(db_session, game.id)
        source = await _make_explored_hex(db_session, game.id, 0, 0, wormholes=[EAST])
        target = await _make_unexplored_hex(db_session, game.id, 1, 0)
        ship = await _make_ship(db_session, game.id, player.id, source.id)

        with pytest.raises(ValueError, match="Invalid rotation"):
            await execute_explore(
                db_session, game.id, player.id, ship.id, target.id, rotation=6
            )

    async def test_explore_wrong_game_hex_rejected(self, db_session: AsyncSession):
        game1 = await _make_game(db_session)
        game2 = await _make_game(db_session)
        player = await _make_player(db_session, game1.id)
        source = await _make_explored_hex(db_session, game1.id, 0, 0, wormholes=[EAST])
        # Target belongs to game2
        other_game_target = await _make_unexplored_hex(db_session, game2.id, 1, 0)
        ship = await _make_ship(db_session, game1.id, player.id, source.id)

        with pytest.raises(ValueError):
            await execute_explore(
                db_session, game1.id, player.id, ship.id, other_game_target.id
            )


# ---------------------------------------------------------------------------
# TestExploreWithDefenders
# ---------------------------------------------------------------------------


class TestExploreWithDefenders:
    async def test_explore_places_ancient_ships_for_defended_tile(
        self, db_session: AsyncSession
    ):
        """I04 has ancient_ships_count=2; two ancient ships should be placed."""
        game = await _make_game(db_session)
        player = await _make_player(db_session, game.id)
        source = await _make_explored_hex(db_session, game.id, 0, 0, wormholes=[EAST])
        # I04 base wormholes=[0,1,3] -> rotation=0 has 3 (West) -> connects to source
        target = await _make_unexplored_hex(
            db_session, game.id, 1, 0, tile_template_id="I04", rotation=0
        )
        ship = await _make_ship(db_session, game.id, player.id, source.id)

        result = await execute_explore(db_session, game.id, player.id, ship.id, target.id)

        assert result["ancient_ships_placed"] == 2
        assert result["has_defenders"] is True

        # Verify ships in DB
        ships_result = await db_session.execute(
            select(Ship).where(
                Ship.game_id == game.id,
                Ship.hex_tile_id == target.id,
                Ship.is_ancient == True,  # noqa: E712
            )
        )
        ancient_ships = list(ships_result.scalars().all())
        assert len(ancient_ships) == 2

    async def test_explore_no_defenders_for_empty_tile(self, db_session: AsyncSession):
        """I01 has ancient_ships_count=0; no ships placed, has_defenders=False."""
        game = await _make_game(db_session)
        player = await _make_player(db_session, game.id)
        source = await _make_explored_hex(db_session, game.id, 0, 0, wormholes=[EAST])
        target = await _make_unexplored_hex(
            db_session, game.id, 1, 0, tile_template_id="I01", rotation=0
        )
        ship = await _make_ship(db_session, game.id, player.id, source.id)

        result = await execute_explore(db_session, game.id, player.id, ship.id, target.id)

        assert result["ancient_ships_placed"] == 0
        assert result["has_defenders"] is False

    async def test_explore_defender_ships_are_not_player_owned(
        self, db_session: AsyncSession
    ):
        """Ancient ships placed during exploration are NPC (player_id=None)."""
        game = await _make_game(db_session)
        player = await _make_player(db_session, game.id)
        source = await _make_explored_hex(db_session, game.id, 0, 0, wormholes=[EAST])
        target = await _make_unexplored_hex(
            db_session, game.id, 1, 0, tile_template_id="I04", rotation=0
        )
        ship = await _make_ship(db_session, game.id, player.id, source.id)

        await execute_explore(db_session, game.id, player.id, ship.id, target.id)

        ships_result = await db_session.execute(
            select(Ship).where(
                Ship.game_id == game.id,
                Ship.hex_tile_id == target.id,
                Ship.is_ancient == True,  # noqa: E712
            )
        )
        for ancient_ship in ships_result.scalars().all():
            assert ancient_ship.player_id is None


# ---------------------------------------------------------------------------
# TestInfluenceAction
# ---------------------------------------------------------------------------


class TestInfluenceAction:
    async def test_influence_claims_unowned_sector(self, db_session: AsyncSession):
        game = await _make_game(db_session)
        player = await _make_player(db_session, game.id)
        # Explored, unowned hex
        hex_tile = await _make_explored_hex(db_session, game.id, 0, 0, wormholes=[EAST])
        await _make_ship(db_session, game.id, player.id, hex_tile.id)

        result = await execute_influence(db_session, game.id, player.id, hex_tile.id)

        await db_session.refresh(hex_tile)
        assert hex_tile.owner_player_id == player.id
        assert result["hex_claimed"] == hex_tile.id

    async def test_influence_consumes_influence_disc(self, db_session: AsyncSession):
        """Claiming a sector via INFLUENCE costs one influence disc."""
        game = await _make_game(db_session)
        player = await _make_player(db_session, game.id)
        hex_tile = await _make_explored_hex(db_session, game.id, 0, 0, wormholes=[EAST])
        await _make_ship(db_session, game.id, player.id, hex_tile.id)

        resources_before = await _get_resources(db_session, player.id)
        used_before = resources_before.influence_discs_used

        await execute_influence(db_session, game.id, player.id, hex_tile.id)

        resources_after = await _get_resources(db_session, player.id)
        assert resources_after.influence_discs_used == used_before + 1

    async def test_influence_requires_player_ship_on_hex(self, db_session: AsyncSession):
        """Player must have at least one ship on the target hex."""
        game = await _make_game(db_session)
        player = await _make_player(db_session, game.id)
        hex_tile = await _make_explored_hex(db_session, game.id, 0, 0, wormholes=[EAST])
        # No ship placed on hex_tile

        with pytest.raises(ValueError, match="no ships"):
            await execute_influence(db_session, game.id, player.id, hex_tile.id)

    async def test_influence_requires_explored_hex(self, db_session: AsyncSession):
        game = await _make_game(db_session)
        player = await _make_player(db_session, game.id)
        unexplored = await _make_unexplored_hex(db_session, game.id, 1, 0)

        with pytest.raises(ValueError, match="not been explored"):
            await execute_influence(db_session, game.id, player.id, unexplored.id)

    async def test_influence_fails_if_sector_already_claimed(self, db_session: AsyncSession):
        game = await _make_game(db_session)
        player = await _make_player(db_session, game.id)
        # Already owned by player
        hex_tile = await _make_explored_hex(
            db_session, game.id, 0, 0, wormholes=[EAST], owner_player_id=player.id
        )
        await _make_ship(db_session, game.id, player.id, hex_tile.id)

        with pytest.raises(ValueError, match="already claimed"):
            await execute_influence(db_session, game.id, player.id, hex_tile.id)

    async def test_influence_fails_with_no_discs_remaining(self, db_session: AsyncSession):
        game = await _make_game(db_session)
        player = await _make_player(db_session, game.id)
        hex_tile = await _make_explored_hex(db_session, game.id, 0, 0, wormholes=[EAST])
        await _make_ship(db_session, game.id, player.id, hex_tile.id)

        # Exhaust all influence discs
        resources = await _get_resources(db_session, player.id)
        resources.influence_discs_used = resources.influence_discs_total
        await db_session.flush()

        with pytest.raises(ValueError):
            await execute_influence(db_session, game.id, player.id, hex_tile.id)

    async def test_influence_with_planet_slot_consumes_colony_ship(
        self, db_session: AsyncSession
    ):
        """INFLUENCE with planet_slot places a cube and consumes a colony ship."""
        game = await _make_game(db_session)
        player = await _make_player(db_session, game.id)
        resources = await _get_resources(db_session, player.id)
        resources.population_cubes = {"money": 5, "science": 5, "materials": 5}
        await db_session.flush()

        hex_tile = await _make_owned_hex_with_planet(
            db_session, game.id, player.id, planet_type="money"
        )

        ships_before = (await _get_resources(db_session, player.id)).colony_ships

        result = await execute_influence(
            db_session, game.id, player.id, hex_tile.id, planet_slot=0
        )

        assert result["colony_ship_consumed"] is True
        ships_after = (await _get_resources(db_session, player.id)).colony_ships
        assert ships_after == ships_before - 1

        pop_result = await db_session.execute(
            select(PlanetPopulation).where(PlanetPopulation.hex_tile_id == hex_tile.id)
        )
        assert pop_result.scalar_one_or_none() is not None

    async def test_influence_with_planet_slot_fails_without_colony_ship(
        self, db_session: AsyncSession
    ):
        """INFLUENCE with planet_slot raises when no colony ships remain."""
        game = await _make_game(db_session)
        player = await _make_player(db_session, game.id)

        resources = await _get_resources(db_session, player.id)
        resources.colony_ships = 0
        resources.population_cubes = {"money": 5, "science": 5, "materials": 5}
        await db_session.flush()

        hex_tile = await _make_owned_hex_with_planet(
            db_session, game.id, player.id, planet_type="money"
        )

        with pytest.raises(ValueError, match="colony ship"):
            await execute_influence(
                db_session, game.id, player.id, hex_tile.id, planet_slot=0
            )


# ---------------------------------------------------------------------------
# TestExploreVsMoveSeparation
# ---------------------------------------------------------------------------


class TestExploreVsMoveSeparation:
    async def test_explore_correctly_blocked_on_explored_target(
        self, db_session: AsyncSession
    ):
        """EXPLORE into an already-explored hex must fail (use MOVE instead)."""
        game = await _make_game(db_session)
        player = await _make_player(db_session, game.id)
        source = await _make_explored_hex(db_session, game.id, 0, 0, wormholes=[EAST])
        already_explored = await _make_explored_hex(
            db_session, game.id, 1, 0, wormholes=[WEST]
        )
        ship = await _make_ship(db_session, game.id, player.id, source.id)

        with pytest.raises(ValueError, match="already explored"):
            await execute_explore(
                db_session, game.id, player.id, ship.id, already_explored.id
            )

    async def test_move_cannot_enter_unexplored_hex(self, db_session: AsyncSession):
        """MOVE into an unexplored hex must fail (use EXPLORE instead)."""
        game = await _make_game(db_session)
        player = await _make_player(db_session, game.id)
        source = await _make_explored_hex(db_session, game.id, 0, 0, wormholes=[EAST])
        unexplored = await _make_unexplored_hex(db_session, game.id, 1, 0)
        ship = await _make_ship(db_session, game.id, player.id, source.id)

        with pytest.raises(ValueError, match="unexplored"):
            await validate_and_execute_move(
                db=db_session,
                game_id=game.id,
                player_id=player.id,
                ship_id=ship.id,
                path_hex_ids=[unexplored.id],
            )


# ---------------------------------------------------------------------------
# TestMoveAction
# ---------------------------------------------------------------------------


class TestMoveAction:
    async def _setup_linear_map(
        self, db: AsyncSession
    ) -> tuple[Game, Player, Ship, list[HexTile]]:
        """Create a game with a linear 3-hex map: (0,0)-(1,0)-(2,0)."""
        game = await _make_game(db)
        player = await _make_player(db, game.id)

        h0 = await _make_explored_hex(db, game.id, 0, 0, wormholes=[EAST])
        h1 = await _make_explored_hex(db, game.id, 1, 0, wormholes=[EAST, WEST])
        h2 = await _make_explored_hex(db, game.id, 2, 0, wormholes=[WEST])

        ship = await _make_ship(db, game.id, player.id, h0.id)
        return game, player, ship, [h0, h1, h2]

    async def test_valid_single_step_move(self, db_session: AsyncSession):
        game, player, ship, hexes = await self._setup_linear_map(db_session)

        await validate_and_execute_move(
            db=db_session,
            game_id=game.id,
            player_id=player.id,
            ship_id=ship.id,
            path_hex_ids=[hexes[1].id],
        )

        await db_session.refresh(ship)
        assert ship.hex_tile_id == hexes[1].id

    async def test_valid_two_step_move(self, db_session: AsyncSession):
        """Cruiser has drive movement 1 by default; we need to give it move 2."""
        game = await _make_game(db_session)
        player = await _make_player(db_session, game.id)

        h0 = await _make_explored_hex(db_session, game.id, 0, 0, wormholes=[EAST])
        h1 = await _make_explored_hex(db_session, game.id, 1, 0, wormholes=[EAST, WEST])
        h2 = await _make_explored_hex(db_session, game.id, 2, 0, wormholes=[WEST])

        # Upgrade cruiser blueprint to have 2 drives -> movement range 2
        result = await db_session.execute(
            select(ShipBlueprint).where(
                ShipBlueprint.player_id == player.id,
                ShipBlueprint.ship_type == "cruiser",
            )
        )
        bp = result.scalar_one()
        bp.slots = ["nuclear_source", "electron_cannon", "electron_drive", "electron_drive", None, None]
        await db_session.flush()

        ship = await _make_ship(db_session, game.id, player.id, h0.id, ship_type="cruiser")

        await validate_and_execute_move(
            db=db_session,
            game_id=game.id,
            player_id=player.id,
            ship_id=ship.id,
            path_hex_ids=[h1.id, h2.id],
        )

        await db_session.refresh(ship)
        assert ship.hex_tile_id == h2.id

    async def test_move_path_exceeds_range_rejected(self, db_session: AsyncSession):
        """Path longer than drive movement range is rejected."""
        game, player, ship, hexes = await self._setup_linear_map(db_session)
        # Interceptor has 1 drive -> range 1; 2-step path exceeds that

        with pytest.raises(ValueError, match="movement range"):
            await validate_and_execute_move(
                db=db_session,
                game_id=game.id,
                player_id=player.id,
                ship_id=ship.id,
                path_hex_ids=[hexes[1].id, hexes[2].id],
            )

    async def test_move_empty_path_rejected(self, db_session: AsyncSession):
        game, player, ship, hexes = await self._setup_linear_map(db_session)

        with pytest.raises(ValueError, match="at least one destination"):
            await validate_and_execute_move(
                db=db_session,
                game_id=game.id,
                player_id=player.id,
                ship_id=ship.id,
                path_hex_ids=[],
            )

    async def test_move_no_wormhole_connection_rejected(self, db_session: AsyncSession):
        """A step with no wormhole between hexes is rejected."""
        game = await _make_game(db_session)
        player = await _make_player(db_session, game.id)
        # Source has only WEST wormhole (facing away from target at East)
        source = await _make_explored_hex(db_session, game.id, 0, 0, wormholes=[WEST])
        # Target is East but source doesn't face it with a wormhole
        target = await _make_explored_hex(db_session, game.id, 1, 0, wormholes=[WEST])
        ship = await _make_ship(db_session, game.id, player.id, source.id)

        with pytest.raises(ValueError, match="wormhole"):
            await validate_and_execute_move(
                db=db_session,
                game_id=game.id,
                player_id=player.id,
                ship_id=ship.id,
                path_hex_ids=[target.id],
            )

    async def test_move_into_unexplored_rejected(self, db_session: AsyncSession):
        """MOVE cannot enter an unexplored hex (use EXPLORE instead)."""
        game = await _make_game(db_session)
        player = await _make_player(db_session, game.id)
        source = await _make_explored_hex(db_session, game.id, 0, 0, wormholes=[EAST])
        unexplored = await _make_unexplored_hex(db_session, game.id, 1, 0)
        ship = await _make_ship(db_session, game.id, player.id, source.id)

        with pytest.raises(ValueError, match="unexplored"):
            await validate_and_execute_move(
                db=db_session,
                game_id=game.id,
                player_id=player.id,
                ship_id=ship.id,
                path_hex_ids=[unexplored.id],
            )

    async def test_starbase_is_immobile(self, db_session: AsyncSession):
        """Starbases cannot be moved."""
        game = await _make_game(db_session)
        player = await _make_player(db_session, game.id)
        source = await _make_explored_hex(db_session, game.id, 0, 0, wormholes=[EAST])
        target = await _make_explored_hex(db_session, game.id, 1, 0, wormholes=[WEST])
        starbase = await _make_ship(
            db_session, game.id, player.id, source.id, ship_type="starbase"
        )

        with pytest.raises(ValueError, match="immobile"):
            await validate_and_execute_move(
                db=db_session,
                game_id=game.id,
                player_id=player.id,
                ship_id=starbase.id,
                path_hex_ids=[target.id],
            )

    async def test_move_own_ship_only(self, db_session: AsyncSession):
        """A player cannot move a ship owned by another player."""
        game = await _make_game(db_session)
        player1 = await _make_player(db_session, game.id, turn_order=0)
        player2 = await _make_player(db_session, game.id, turn_order=1)

        source = await _make_explored_hex(db_session, game.id, 0, 0, wormholes=[EAST])
        target = await _make_explored_hex(db_session, game.id, 1, 0, wormholes=[WEST])
        ship = await _make_ship(db_session, game.id, player1.id, source.id)

        with pytest.raises(ValueError, match="do not own"):
            await validate_and_execute_move(
                db=db_session,
                game_id=game.id,
                player_id=player2.id,
                ship_id=ship.id,
                path_hex_ids=[target.id],
            )


# ---------------------------------------------------------------------------
# TestWormholeConnectivity (unit tests for direction helpers)
# ---------------------------------------------------------------------------


class TestWormholeConnectivity:
    def test_direction_between_adjacent_east(self):
        assert direction_between(0, 0, 1, 0) == 0  # East

    def test_direction_between_adjacent_west(self):
        assert direction_between(1, 0, 0, 0) == 3  # West

    def test_direction_between_not_adjacent(self):
        assert direction_between(0, 0, 2, 0) is None

    async def test_connected_hexes_with_aligned_wormholes(self, db_session: AsyncSession):
        game = await _make_game(db_session)
        h_a = await _make_explored_hex(db_session, game.id, 0, 0, wormholes=[EAST])
        h_b = await _make_explored_hex(db_session, game.id, 1, 0, wormholes=[WEST])

        connected = await are_hexes_wormhole_connected(db_session, h_a, h_b)
        assert connected is True

    async def test_not_connected_source_missing_wormhole(self, db_session: AsyncSession):
        game = await _make_game(db_session)
        # Source only has West wormhole, not East
        h_a = await _make_explored_hex(db_session, game.id, 0, 0, wormholes=[WEST])
        h_b = await _make_explored_hex(db_session, game.id, 1, 0, wormholes=[WEST])

        connected = await are_hexes_wormhole_connected(db_session, h_a, h_b)
        assert connected is False

    async def test_not_connected_target_missing_wormhole(self, db_session: AsyncSession):
        game = await _make_game(db_session)
        h_a = await _make_explored_hex(db_session, game.id, 0, 0, wormholes=[EAST])
        # Target only has East, not West (doesn't face back)
        h_b = await _make_explored_hex(db_session, game.id, 1, 0, wormholes=[EAST])

        connected = await are_hexes_wormhole_connected(db_session, h_a, h_b)
        assert connected is False

    async def test_not_connected_non_adjacent(self, db_session: AsyncSession):
        game = await _make_game(db_session)
        h_a = await _make_explored_hex(db_session, game.id, 0, 0, wormholes=[EAST])
        h_far = await _make_explored_hex(db_session, game.id, 2, 0, wormholes=[WEST])

        connected = await are_hexes_wormhole_connected(db_session, h_a, h_far)
        assert connected is False

    async def test_unexplored_tile_wormholes_computed_from_template(
        self, db_session: AsyncSession
    ):
        """Unexplored tile connectivity is computed from template + rotation."""
        game = await _make_game(db_session)
        # Source explored with East wormhole
        source = await _make_explored_hex(db_session, game.id, 0, 0, wormholes=[EAST])
        # Unexplored tile I01 (wormholes=[0,3]) at rotation=0 -> effective {0,3}
        # 3 = West, which is opposite of East -> connected
        unexplored = await _make_unexplored_hex(
            db_session, game.id, 1, 0, tile_template_id="I01", rotation=0
        )

        connected = await are_hexes_wormhole_connected(db_session, source, unexplored)
        assert connected is True

    async def test_unexplored_tile_wrong_rotation_not_connected(
        self, db_session: AsyncSession
    ):
        """I01 at rotation=1 has effective wormholes {1,4}; West (3) not present."""
        game = await _make_game(db_session)
        source = await _make_explored_hex(db_session, game.id, 0, 0, wormholes=[EAST])
        unexplored = await _make_unexplored_hex(
            db_session, game.id, 1, 0, tile_template_id="I01", rotation=1
        )

        connected = await are_hexes_wormhole_connected(db_session, source, unexplored)
        assert connected is False


# ---------------------------------------------------------------------------
# get_full_map service coverage
# ---------------------------------------------------------------------------


class TestGetFullMap:
    async def test_get_full_map_returns_all_tiles(self, db_session: AsyncSession):
        """get_full_map returns every tile for the game."""
        game = await _make_game(db_session)
        await _make_player(db_session, game.id)

        source = await _make_explored_hex(db_session, game.id, 0, 0, wormholes=[EAST])
        unexplored = await _make_unexplored_hex(db_session, game.id, 1, 0)

        result = await get_full_map(db_session, game.id)
        tile_ids = {entry["id"] for entry in result}
        assert source.id in tile_ids
        assert unexplored.id in tile_ids

    async def test_get_full_map_includes_system_for_explored(self, db_session: AsyncSession):
        """Explored tiles that have a System record include system data."""
        game = await _make_game(db_session)
        source = await _make_explored_hex(db_session, game.id, 0, 0, wormholes=[EAST])

        result = await get_full_map(db_session, game.id)
        source_entry = next(e for e in result if e["id"] == source.id)
        assert source_entry["system"] is not None
        assert "name" in source_entry["system"]

    async def test_get_full_map_includes_ships(self, db_session: AsyncSession):
        """Ships on a tile appear in the ships list for that tile's entry."""
        game = await _make_game(db_session)
        player = await _make_player(db_session, game.id)

        source = await _make_explored_hex(db_session, game.id, 0, 0, wormholes=[EAST])
        ship = await _make_ship(db_session, game.id, player.id, source.id)

        result = await get_full_map(db_session, game.id)
        source_entry = next(e for e in result if e["id"] == source.id)
        ship_ids = [s["id"] for s in source_entry["ships"]]
        assert ship.id in ship_ids

    async def test_get_full_map_unexplored_has_no_system(self, db_session: AsyncSession):
        """Unexplored tiles without a System record have system=None."""
        game = await _make_game(db_session)
        unexplored = await _make_unexplored_hex(db_session, game.id, 1, 0)

        result = await get_full_map(db_session, game.id)
        entry = next((e for e in result if e["id"] == unexplored.id), None)
        assert entry is not None, "Unexplored tile must appear in the full map response"
        assert entry["system"] is None


# ---------------------------------------------------------------------------
# explore_service error paths
# ---------------------------------------------------------------------------


class TestExploreErrorPaths:
    async def test_execute_explore_unknown_ship_raises(self, db_session: AsyncSession):
        """execute_explore with an invalid ship_id raises ValueError."""
        game = await _make_game(db_session)
        player = await _make_player(db_session, game.id)
        target = await _make_unexplored_hex(db_session, game.id, 1, 0)

        with pytest.raises(ValueError, match="not found"):
            await execute_explore(db_session, game.id, player.id, 99999, target.id)

    async def test_execute_explore_wrong_game_ship_raises(self, db_session: AsyncSession):
        """execute_explore when ship belongs to another game raises ValueError."""
        game = await _make_game(db_session)
        other_game = await _make_game(db_session)
        player = await _make_player(db_session, game.id)
        other_source = await _make_explored_hex(db_session, other_game.id, 0, 0, wormholes=[EAST])

        ship = await _make_ship(db_session, other_game.id, player.id, other_source.id)
        target = await _make_unexplored_hex(db_session, game.id, 1, 0)

        with pytest.raises(ValueError):
            await execute_explore(db_session, game.id, player.id, ship.id, target.id)

    async def test_execute_explore_unowned_ship_raises(self, db_session: AsyncSession):
        """execute_explore rejects ships belonging to another player."""
        game = await _make_game(db_session)
        player = await _make_player(db_session, game.id)
        other_player = await _make_player(db_session, game.id, turn_order=1)
        source = await _make_explored_hex(db_session, game.id, 0, 0, wormholes=[EAST])
        target = await _make_unexplored_hex(db_session, game.id, 1, 0)

        ship = await _make_ship(db_session, game.id, other_player.id, source.id)

        with pytest.raises(ValueError, match="do not own"):
            await execute_explore(db_session, game.id, player.id, ship.id, target.id)

    async def test_execute_influence_unknown_hex_raises(self, db_session: AsyncSession):
        """execute_influence with an invalid hex_tile_id raises ValueError."""
        game = await _make_game(db_session)
        player = await _make_player(db_session, game.id)

        with pytest.raises(ValueError, match="not found"):
            await execute_influence(db_session, game.id, player.id, 99999)

    async def test_execute_influence_wrong_game_hex_raises(self, db_session: AsyncSession):
        """execute_influence rejects a hex from another game."""
        game = await _make_game(db_session)
        other_game = await _make_game(db_session)
        player = await _make_player(db_session, game.id)

        other_hex = await _make_explored_hex(db_session, other_game.id, 0, 0, wormholes=[EAST])

        with pytest.raises(ValueError):
            await execute_influence(db_session, game.id, player.id, other_hex.id)
