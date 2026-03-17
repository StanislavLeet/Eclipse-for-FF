"""Rules-accurate tests for Task 10: Ship Components, Blueprints, and NPC Ship Definitions.

Covers:
- Component taxonomy: reactor category (not "source"), all required categories present
- Ancient ship parts: is_ancient_part flag, no tech requirement
- Default faction blueprints: every faction's blueprint_defaults are power-valid
- Power validation: blueprint power balance rules
- Discovery-part installation: ancient parts can be installed without tech
- Tech-gated upgrade rejection: non-ancient tech-locked components require owned tech
- NPC blueprint setup: Ancients, Guardians, GCDS are valid and distinct
- NPC ship placement: place_npc_ships creates Ship records with correct npc_type
- Faction-based blueprint initialization: faction_id drives default slots
"""

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.data.ship_parts import (
    ComponentCategory,
    compute_power_balance,
    get_component,
    get_ship_type,
    list_ancient_parts,
    list_components,
    list_components_by_category,
    validate_blueprint_power,
)
from app.data.factions import list_factions
from app.data.npc_blueprints import (
    NPC_BLUEPRINTS,
    get_npc_blueprint,
    list_npc_blueprints,
)


# ---------------------------------------------------------------------------
# Component taxonomy
# ---------------------------------------------------------------------------

class TestComponentTaxonomy:
    def test_reactor_category_exists(self):
        """The category must be 'reactor', not 'source'."""
        assert ComponentCategory.reactor == "reactor"

    def test_no_source_category(self):
        """The old 'source' category must not exist after normalization."""
        category_values = {c.value for c in ComponentCategory}
        assert "source" not in category_values

    def test_all_required_categories_present(self):
        required = {"reactor", "drive", "computer", "shield", "hull", "cannon", "missile"}
        category_values = {c.value for c in ComponentCategory}
        assert required.issubset(category_values)

    def test_reactor_components_in_catalog(self):
        reactors = list_components_by_category(ComponentCategory.reactor)
        reactor_ids = {r.component_id for r in reactors}
        assert "nuclear_source" in reactor_ids
        assert "fusion_source" in reactor_ids
        assert "antimatter_source" in reactor_ids

    def test_electron_computer_replaces_basic_computer(self):
        """Rules-accurate name is Electron Computer, not Basic Computer."""
        comp = get_component("electron_computer")
        assert comp.name == "Electron Computer"
        assert comp.requires_tech is None

        with pytest.raises(KeyError):
            get_component("basic_computer")

    def test_standard_reactor_components_generate_power(self):
        reactors = list_components_by_category(ComponentCategory.reactor)
        for r in reactors:
            if not r.is_ancient_part:
                assert r.power_generated > 0, f"{r.component_id} must generate power"
                assert r.power_consumed == 0

    def test_all_components_have_non_negative_stats(self):
        for comp in list_components():
            assert comp.power_generated >= 0
            assert comp.power_consumed >= 0
            assert comp.damage >= 0
            assert comp.movement >= 0
            assert comp.accuracy >= 0
            assert comp.shield >= 0
            assert comp.extra_hp >= 0


# ---------------------------------------------------------------------------
# Ancient ship parts
# ---------------------------------------------------------------------------

class TestAncientShipParts:
    def test_ancient_parts_list_not_empty(self):
        parts = list_ancient_parts()
        assert len(parts) >= 1, "At least one ancient ship part must exist"

    def test_graviton_source_is_ancient(self):
        g = get_component("graviton_source")
        assert g.is_ancient_part is True

    def test_graviton_source_is_reactor_category(self):
        g = get_component("graviton_source")
        assert g.category == ComponentCategory.reactor

    def test_graviton_source_no_tech_requirement(self):
        g = get_component("graviton_source")
        assert g.requires_tech is None

    def test_ancient_drive_exists(self):
        ad = get_component("ancient_drive")
        assert ad.is_ancient_part is True
        assert ad.movement > 0

    def test_ancient_hull_exists(self):
        ah = get_component("ancient_hull")
        assert ah.is_ancient_part is True
        assert ah.extra_hp > 0

    def test_standard_components_are_not_ancient(self):
        non_ancient_ids = {"nuclear_source", "ion_cannon", "electron_drive", "electron_computer"}
        for cid in non_ancient_ids:
            comp = get_component(cid)
            assert comp.is_ancient_part is False, f"{cid} should not be an ancient part"


# ---------------------------------------------------------------------------
# Default faction blueprints
# ---------------------------------------------------------------------------

class TestFactionBlueprintDefaults:
    def test_all_factions_have_four_blueprint_defaults(self):
        for faction in list_factions():
            ship_types = {bd.ship_type for bd in faction.blueprint_defaults}
            assert ship_types == {"interceptor", "cruiser", "dreadnought", "starbase"}, (
                f"{faction.faction_id} missing blueprint defaults: "
                f"expected 4 ship types, got {ship_types}"
            )

    def test_all_faction_blueprint_components_exist_in_catalog(self):
        for faction in list_factions():
            for bd in faction.blueprint_defaults:
                for comp_id in bd.components:
                    try:
                        get_component(comp_id)
                    except KeyError:
                        pytest.fail(
                            f"Faction '{faction.faction_id}' blueprint for "
                            f"'{bd.ship_type}' references unknown component '{comp_id}'"
                        )

    def test_all_faction_blueprints_fit_within_slot_count(self):
        for faction in list_factions():
            for bd in faction.blueprint_defaults:
                try:
                    st = get_ship_type(bd.ship_type)
                except KeyError:
                    pytest.fail(f"Unknown ship type '{bd.ship_type}' in {faction.faction_id}")
                assert len(bd.components) <= st.slot_count, (
                    f"{faction.faction_id} {bd.ship_type} has {len(bd.components)} components "
                    f"but ship has only {st.slot_count} slots"
                )

    def test_all_faction_blueprints_are_power_valid(self):
        for faction in list_factions():
            for bd in faction.blueprint_defaults:
                st = get_ship_type(bd.ship_type)
                # Pad with None to fill slots
                slots = list(bd.components) + [None] * (st.slot_count - len(bd.components))
                balance = compute_power_balance(slots)
                assert balance >= 0, (
                    f"{faction.faction_id} {bd.ship_type} blueprint has power balance {balance} < 0"
                )

    def test_orion_hegemony_interceptor_has_extra_cannon(self):
        from app.data.factions import get_faction
        orion = get_faction("orion_hegemony")
        interceptor_bd = next(bd for bd in orion.blueprint_defaults if bd.ship_type == "interceptor")
        cannon_count = sum(1 for c in interceptor_bd.components if "cannon" in c)
        assert cannon_count >= 2, "Orion Hegemony interceptor must have >= 2 cannons"


# ---------------------------------------------------------------------------
# Power validation
# ---------------------------------------------------------------------------

class TestPowerValidation:
    def test_valid_blueprint_accepted(self):
        # nuclear_source(+3) + electron_cannon(-1) + electron_drive(-1) + None = +1
        slots = ["nuclear_source", "electron_cannon", "electron_drive", None]
        assert validate_blueprint_power(slots) is True
        assert compute_power_balance(slots) == 1

    def test_no_source_blueprint_rejected(self):
        slots = ["electron_cannon", "electron_cannon", "electron_drive", None]
        assert validate_blueprint_power(slots) is False

    def test_ancient_part_in_valid_blueprint(self):
        # graviton_source(+3) + electron_cannon(-1) + electron_drive(-1) + None = +1
        slots = ["graviton_source", "electron_cannon", "electron_drive", None]
        assert validate_blueprint_power(slots) is True

    def test_zero_balance_is_valid(self):
        # nuclear_source(+3) + electron_cannon(-1) + electron_drive(-1) + electron_cannon(-1)
        slots = ["nuclear_source", "electron_cannon", "electron_drive", "electron_cannon"]
        balance = compute_power_balance(slots)
        assert balance == 0
        assert validate_blueprint_power(slots) is True

    def test_empty_slots_have_zero_balance(self):
        assert compute_power_balance([None, None, None, None]) == 0


# ---------------------------------------------------------------------------
# Discovery-part installation (service-level)
# ---------------------------------------------------------------------------

class TestAncientPartInstallation:
    async def _make_player_with_bp(self, db: AsyncSession):
        from app.models.player import Player
        from app.models.game import Game, GameStatus, GamePhase
        from app.models.user import User
        from app.services.ship_service import initialize_blueprints

        user = User(
            email="ancient_bp_test@example.com",
            username="ancient_bp_tester",
            hashed_password="x",
        )
        db.add(user)
        await db.flush()

        game = Game(
            name="ancient-bp-test",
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
            faction_id="terran_directorate",
            turn_order=0,
        )
        db.add(player)
        await db.flush()
        await initialize_blueprints(player, db)
        return player

    async def test_ancient_part_installable_without_tech(self, db_session: AsyncSession):
        from app.services.ship_service import apply_upgrade
        player = await self._make_player_with_bp(db_session)
        # Install graviton_source (ancient part) — no tech should be required
        slots = ["graviton_source", "electron_cannon", "electron_drive", None]
        bp = await apply_upgrade(
            player_id=player.id,
            ship_type="interceptor",
            new_slots=slots,
            owned_tech_ids=set(),   # no tech owned
            db=db_session,
        )
        assert bp.is_valid is True
        assert "graviton_source" in bp.slots

    async def test_non_ancient_tech_part_rejected_without_tech(self, db_session: AsyncSession):
        from app.services.ship_service import apply_upgrade
        player = await self._make_player_with_bp(db_session)
        # ion_cannon requires ion_cannon tech and is NOT an ancient part
        with pytest.raises(ValueError, match="requires technology"):
            await apply_upgrade(
                player_id=player.id,
                ship_type="interceptor",
                new_slots=["nuclear_source", "ion_cannon", "electron_drive", None],
                owned_tech_ids=set(),
                db=db_session,
            )

    async def test_non_ancient_tech_part_allowed_with_tech(self, db_session: AsyncSession):
        from app.services.ship_service import apply_upgrade
        player = await self._make_player_with_bp(db_session)
        bp = await apply_upgrade(
            player_id=player.id,
            ship_type="interceptor",
            new_slots=["nuclear_source", "ion_cannon", "electron_drive", None],
            owned_tech_ids={"ion_cannon"},
            db=db_session,
        )
        assert bp.is_valid is True


# ---------------------------------------------------------------------------
# NPC blueprint setup
# ---------------------------------------------------------------------------

class TestNPCBlueprintSetup:
    def test_all_three_npc_types_defined(self):
        assert "ancient_cruiser" in NPC_BLUEPRINTS
        assert "guardian" in NPC_BLUEPRINTS
        assert "gcds" in NPC_BLUEPRINTS

    def test_ancient_blueprint_stats(self):
        bp = get_npc_blueprint("ancient_cruiser")
        assert bp.npc_type == "ancient"
        assert bp.initiative >= 1
        assert bp.base_hull >= 1
        assert len(bp.cannons) >= 1

    def test_guardian_blueprint_stronger_than_ancient(self):
        guardian = get_npc_blueprint("guardian")
        ancient = get_npc_blueprint("ancient_cruiser")
        assert guardian.base_hull >= ancient.base_hull
        assert guardian.npc_type == "guardian"

    def test_gcds_blueprint_strongest(self):
        gcds = get_npc_blueprint("gcds")
        guardian = get_npc_blueprint("guardian")
        assert gcds.base_hull > guardian.base_hull
        assert gcds.npc_type == "gcds"
        assert len(gcds.missiles) >= 1, "GCDS must have missiles"

    def test_npc_weapons_reference_valid_component_ids(self):
        for bp in list_npc_blueprints():
            for cannon_id in bp.cannons:
                try:
                    get_component(cannon_id)
                except KeyError:
                    pytest.fail(
                        f"NPC '{bp.npc_id}' cannon '{cannon_id}' "
                        "is not in the component catalog"
                    )
            for missile_id in bp.missiles:
                try:
                    get_component(missile_id)
                except KeyError:
                    pytest.fail(
                        f"NPC '{bp.npc_id}' missile '{missile_id}' "
                        "is not in the component catalog"
                    )

    def test_get_npc_blueprint_unknown_raises(self):
        with pytest.raises(KeyError):
            get_npc_blueprint("fake_npc_type")

    def test_npc_blueprints_have_distinct_ids(self):
        ids = [bp.npc_id for bp in list_npc_blueprints()]
        assert len(ids) == len(set(ids)), "NPC blueprint IDs must be unique"


# ---------------------------------------------------------------------------
# NPC ship placement (service-level)
# ---------------------------------------------------------------------------

class TestNPCShipPlacement:
    async def _make_game_with_tile(self, db: AsyncSession):
        from app.models.user import User
        from app.models.game import Game, GameStatus, GamePhase
        from app.models.hex_tile import HexTile, TileType

        user = User(
            email="npc_place_test@example.com",
            username="npc_place_tester",
            hashed_password="x",
        )
        db.add(user)
        await db.flush()

        game = Game(
            name="npc-place-test",
            status=GameStatus.active,
            max_players=2,
            current_round=1,
            current_phase=GamePhase.action,
            host_user_id=user.id,
        )
        db.add(game)
        await db.flush()

        tile = HexTile(
            game_id=game.id,
            q=0,
            r=0,
            tile_type=TileType.inner,
        )
        db.add(tile)
        await db.flush()
        return game, tile

    async def test_place_ancient_cruiser_creates_ship(self, db_session: AsyncSession):
        from app.services.ship_service import place_npc_ships
        game, tile = await self._make_game_with_tile(db_session)
        ships = await place_npc_ships(
            game_id=game.id,
            hex_tile_id=tile.id,
            npc_id="ancient_cruiser",
            db=db_session,
            count=1,
        )
        assert len(ships) == 1
        ship = ships[0]
        assert ship.npc_type == "ancient"
        assert ship.is_ancient is True
        assert ship.player_id is None
        assert ship.hex_tile_id == tile.id

    async def test_place_guardian_creates_ship(self, db_session: AsyncSession):
        from app.services.ship_service import place_npc_ships
        game, tile = await self._make_game_with_tile(db_session)
        ships = await place_npc_ships(
            game_id=game.id,
            hex_tile_id=tile.id,
            npc_id="guardian",
            db=db_session,
        )
        assert len(ships) == 1
        assert ships[0].npc_type == "guardian"
        assert ships[0].is_ancient is True  # all NPC ships have is_ancient=True (NPC sentinel)

    async def test_place_gcds_creates_ship_with_high_hp(self, db_session: AsyncSession):
        from app.services.ship_service import place_npc_ships
        from app.data.npc_blueprints import get_npc_blueprint
        game, tile = await self._make_game_with_tile(db_session)
        ships = await place_npc_ships(
            game_id=game.id,
            hex_tile_id=tile.id,
            npc_id="gcds",
            db=db_session,
        )
        assert len(ships) == 1
        gcds_bp = get_npc_blueprint("gcds")
        assert ships[0].hp_remaining == gcds_bp.base_hull
        assert ships[0].npc_type == "gcds"

    async def test_place_multiple_npc_ships(self, db_session: AsyncSession):
        from app.services.ship_service import place_npc_ships
        game, tile = await self._make_game_with_tile(db_session)
        ships = await place_npc_ships(
            game_id=game.id,
            hex_tile_id=tile.id,
            npc_id="ancient_cruiser",
            db=db_session,
            count=3,
        )
        assert len(ships) == 3

    async def test_place_unknown_npc_raises(self, db_session: AsyncSession):
        from app.services.ship_service import place_npc_ships
        game, tile = await self._make_game_with_tile(db_session)
        with pytest.raises(ValueError, match="Unknown NPC blueprint"):
            await place_npc_ships(
                game_id=game.id,
                hex_tile_id=tile.id,
                npc_id="fake_npc",
                db=db_session,
            )


# ---------------------------------------------------------------------------
# Faction-based blueprint initialization
# ---------------------------------------------------------------------------

class TestFactionBlueprintInitialization:
    async def _make_player_with_faction(
        self, db: AsyncSession, faction_id: str
    ):
        from app.models.player import Player
        from app.models.game import Game, GameStatus, GamePhase
        from app.models.user import User
        from app.services.ship_service import initialize_blueprints

        user = User(
            email=f"faction_{faction_id[:8]}@example.com",
            username=f"fact_{faction_id[:8]}",
            hashed_password="x",
        )
        db.add(user)
        await db.flush()

        game = Game(
            name=f"faction-bp-{faction_id[:8]}",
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
            turn_order=0,
        )
        db.add(player)
        await db.flush()
        blueprints = await initialize_blueprints(player, db)
        return player, blueprints

    async def test_orion_hegemony_interceptor_from_faction_data(self, db_session: AsyncSession):
        _, blueprints = await self._make_player_with_faction(db_session, "orion_hegemony")
        interceptor_bp = next(bp for bp in blueprints if bp.ship_type == "interceptor")
        cannon_count = sum(1 for c in interceptor_bp.slots if c and "cannon" in c)
        assert cannon_count >= 2, "Orion Hegemony interceptor should have >= 2 cannons from faction data"

    async def test_terran_directorate_blueprints_valid(self, db_session: AsyncSession):
        _, blueprints = await self._make_player_with_faction(db_session, "terran_directorate")
        assert len(blueprints) == 4
        for bp in blueprints:
            assert bp.is_valid, f"{bp.ship_type} blueprint must be valid for Terran Directorate"

    async def test_faction_blueprint_uses_electron_computer(self, db_session: AsyncSession):
        _, blueprints = await self._make_player_with_faction(db_session, "terran_directorate")
        # Cruiser blueprint should include electron_computer (not basic_computer)
        cruiser_bp = next(bp for bp in blueprints if bp.ship_type == "cruiser")
        assert "electron_computer" in cruiser_bp.slots, (
            "Faction cruiser blueprint should include 'electron_computer'"
        )

    async def test_player_no_faction_no_species_uses_default_slots(self, db_session: AsyncSession):
        """initialize_blueprints falls back to ship_type.default_slots when no faction_id and no species."""
        from app.models.game import Game, GamePhase, GameStatus
        from app.models.user import User
        from app.services.ship_service import initialize_blueprints

        user = User(email="nospecies@example.com", username="nospecies_u", hashed_password="x")
        db_session.add(user)
        await db_session.flush()

        game = Game(
            name="nofaction-game",
            status=GameStatus.active,
            max_players=2,
            current_round=1,
            current_phase=GamePhase.action,
            host_user_id=user.id,
        )
        db_session.add(game)
        await db_session.flush()

        from app.models.player import Player
        player = Player(
            game_id=game.id,
            user_id=user.id,
            faction_id=None,
            species=None,
            turn_order=0,
        )
        db_session.add(player)
        await db_session.flush()

        blueprints = await initialize_blueprints(player, db_session)
        assert len(blueprints) == 4
        for bp in blueprints:
            assert bp.is_valid is True


# ---------------------------------------------------------------------------
# build_ship and ship queries
# ---------------------------------------------------------------------------


class TestBuildShipService:
    async def _setup(self, db: AsyncSession):
        """Create a minimal active game with one player and blueprints."""
        from app.models.game import Game, GamePhase, GameStatus
        from app.models.hex_tile import HexTile, TileType
        from app.models.player import Player
        from app.models.user import User
        from app.services.ship_service import initialize_blueprints

        user = User(email="builder@example.com", username="builder_u", hashed_password="x")
        db.add(user)
        await db.flush()

        game = Game(
            name="build-test",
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
            faction_id=None,
            species=None,
            turn_order=0,
        )
        db.add(player)
        await db.flush()

        # Create a homeworld hex tile
        tile = HexTile(
            game_id=game.id,
            q=0, r=0,
            owner_player_id=player.id,
            tile_type=TileType.homeworld,
        )
        db.add(tile)
        await db.flush()

        await initialize_blueprints(player, db)
        return game, player

    async def test_build_ship_creates_ship_record(self, db_session: AsyncSession):
        from app.services.ship_service import build_ship
        game, player = await self._setup(db_session)

        ship = await build_ship(player.id, game.id, "interceptor", db_session)
        assert ship.id is not None
        assert ship.ship_type == "interceptor"
        assert ship.player_id == player.id
        assert ship.game_id == game.id

    async def test_build_ship_unknown_type_raises(self, db_session: AsyncSession):
        from app.services.ship_service import build_ship
        game, player = await self._setup(db_session)

        with pytest.raises(ValueError):
            await build_ship(player.id, game.id, "flying_saucer", db_session)

    async def test_build_colony_ship_increments_token(self, db_session: AsyncSession):
        """Building a colony ship increments the supply token, not a Ship record."""
        from app.models.player_resources import PlayerResources
        from app.services.ship_service import build_ship
        game, player = await self._setup(db_session)

        # Create a PlayerResources record so the colony ship build can update it
        resources = PlayerResources(
            player_id=player.id,
            money=0, science=0, materials=0,
            colony_ships=2,
        )
        db_session.add(resources)
        await db_session.flush()

        result = await build_ship(player.id, game.id, "colony_ship", db_session)

        # Returns None — colony ships are tokens, not Ship DB records
        assert result is None
        await db_session.refresh(resources)
        assert resources.colony_ships == 3

    async def test_get_ships_for_game(self, db_session: AsyncSession):
        from app.services.ship_service import build_ship, get_ships_for_game
        game, player = await self._setup(db_session)

        await build_ship(player.id, game.id, "interceptor", db_session)
        await build_ship(player.id, game.id, "cruiser", db_session)

        ships = await get_ships_for_game(game.id, db_session)
        ship_types = {s.ship_type for s in ships}
        assert "interceptor" in ship_types
        assert "cruiser" in ship_types

    async def test_get_ships_for_player(self, db_session: AsyncSession):
        from app.services.ship_service import build_ship, get_ships_for_player
        game, player = await self._setup(db_session)

        await build_ship(player.id, game.id, "interceptor", db_session)
        ships = await get_ships_for_player(player.id, game.id, db_session)
        assert len(ships) >= 1
        assert all(s.player_id == player.id for s in ships)

    async def test_get_ships_for_tile(self, db_session: AsyncSession):
        from app.services.ship_service import build_ship, get_ships_for_tile
        game, player = await self._setup(db_session)

        ship = await build_ship(player.id, game.id, "interceptor", db_session)
        assert ship.hex_tile_id is not None, "build_ship must place ship on homeworld tile"
        ships_on_tile = await get_ships_for_tile(ship.hex_tile_id, db_session)
        assert any(s.id == ship.id for s in ships_on_tile)

    async def test_blueprint_not_found_for_upgrade_raises(self, db_session: AsyncSession):
        from app.services.ship_service import apply_upgrade
        game, player = await self._setup(db_session)

        # Use a player with no blueprints created manually
        from app.models.user import User
        from app.models.player import Player
        user2 = User(email="empty@example.com", username="empty_u", hashed_password="x")
        db_session.add(user2)
        await db_session.flush()
        player2 = Player(game_id=game.id, user_id=user2.id, turn_order=1)
        db_session.add(player2)
        await db_session.flush()

        with pytest.raises(ValueError, match="not found"):
            await apply_upgrade(
                player_id=player2.id,
                ship_type="interceptor",
                new_slots=["nuclear_source", "electron_cannon", "electron_drive", None],
                owned_tech_ids=set(),
                db=db_session,
            )

    async def test_upgrade_wrong_slot_count_raises(self, db_session: AsyncSession):
        from app.services.ship_service import apply_upgrade
        game, player = await self._setup(db_session)

        # interceptor has 4 slots; pass only 2
        with pytest.raises(ValueError, match="slots"):
            await apply_upgrade(
                player_id=player.id,
                ship_type="interceptor",
                new_slots=["nuclear_source", "electron_cannon"],
                owned_tech_ids=set(),
                db=db_session,
            )

    async def test_upgrade_unknown_component_raises(self, db_session: AsyncSession):
        from app.services.ship_service import apply_upgrade
        game, player = await self._setup(db_session)

        with pytest.raises(ValueError):
            await apply_upgrade(
                player_id=player.id,
                ship_type="interceptor",
                new_slots=["nuclear_source", "FAKE_CANNON", "electron_drive", None],
                owned_tech_ids=set(),
                db=db_session,
            )

    async def test_upgrade_power_imbalance_raises(self, db_session: AsyncSession):
        from app.services.ship_service import apply_upgrade
        game, player = await self._setup(db_session)

        # No reactor + cannons = negative power balance
        with pytest.raises(ValueError, match="power balance"):
            await apply_upgrade(
                player_id=player.id,
                ship_type="interceptor",
                new_slots=["electron_cannon", "electron_cannon", "electron_drive", None],
                owned_tech_ids=set(),
                db=db_session,
            )

    async def test_get_blueprint_returns_none_for_missing(self, db_session: AsyncSession):
        from app.services.ship_service import get_blueprint
        result = await get_blueprint(99999, "interceptor", db_session)
        assert result is None

    async def test_get_blueprint_returns_record_for_existing(self, db_session: AsyncSession):
        from app.services.ship_service import get_blueprint
        game, player = await self._setup(db_session)
        bp = await get_blueprint(player.id, "interceptor", db_session)
        assert bp is not None
        assert bp.ship_type == "interceptor"

    async def test_no_species_fallback_species_only_player_gets_default_slots(
        self, db_session: AsyncSession
    ):
        """When faction_id is None and species is set, initialize_blueprints must NOT
        apply any species-based override — it must use ShipType.default_slots only.
        This verifies the species fallback path has been removed.
        """
        from app.data.ship_parts import get_ship_type
        from app.models.game import Game, GamePhase, GameStatus
        from app.models.player import Player
        from app.models.enums import Species
        from app.models.user import User
        from app.services.ship_service import initialize_blueprints

        user = User(email="orion_nofaction@example.com", username="orion_nofact_u", hashed_password="x")
        db_session.add(user)
        await db_session.flush()

        game = Game(
            name="orion-no-faction-game",
            status=GameStatus.active,
            max_players=2,
            current_round=1,
            current_phase=GamePhase.action,
            host_user_id=user.id,
        )
        db_session.add(game)
        await db_session.flush()

        # Player has species set but NO faction_id — species must not drive blueprint defaults
        player = Player(
            game_id=game.id,
            user_id=user.id,
            faction_id=None,
            species=Species.orion_hegemony,
            turn_order=0,
        )
        db_session.add(player)
        await db_session.flush()

        blueprints = await initialize_blueprints(player, db_session)
        interceptor_bp = next(bp for bp in blueprints if bp.ship_type == "interceptor")

        # Should match the bare ShipType.default_slots, not a species-boosted set
        st = get_ship_type("interceptor")
        assert interceptor_bp.slots == list(st.default_slots), (
            "initialize_blueprints must use ShipType.default_slots when faction_id is None, "
            "regardless of species"
        )
