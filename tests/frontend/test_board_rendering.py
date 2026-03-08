"""Frontend board rendering tests.

These tests validate:
1. The backend API contract that the frontend board renderer consumes.
2. That the JS rendering modules (render_models.js, hex_renderer.js) exist
   and export the expected public API surface (verified by parsing the JS text).

The JS test file (test_board_rendering.js) runs the coordinate-math, entity-
rendering, and visibility-rule assertions directly in Node.js.  Since Node.js
may not be available in all environments, those tests are marked as skip when
the interpreter is absent.
"""

import re
import shutil
import subprocess
from pathlib import Path

import pytest
from sqlalchemy import select

from app.models.game import Game, GamePhase, GameStatus
from app.models.hex_structure import HexStructure
from app.models.hex_tile import HexTile, TileType
from app.models.player import Player, Species
from app.models.user import User
from app.schemas.game import HexTileResponse, ShipOnTileResponse, StructureOnTileResponse

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------

FRONTEND_DIR = Path(__file__).parent.parent.parent / "frontend"
JS_TEST_FILE = Path(__file__).parent / "test_board_rendering.js"


# ---------------------------------------------------------------------------
# JS file existence / API surface tests
# ---------------------------------------------------------------------------


class TestJSFilesExist:
    def test_render_models_js_exists(self):
        assert (FRONTEND_DIR / "render_models.js").exists()

    def test_hex_renderer_js_exists(self):
        assert (FRONTEND_DIR / "hex_renderer.js").exists()

    def test_board_js_exists(self):
        assert (FRONTEND_DIR / "board.js").exists()

    def test_js_test_file_exists(self):
        assert JS_TEST_FILE.exists()


class TestRenderModelsAPIContract:
    """Verify that render_models.js exports the expected symbols."""

    def _read(self):
        return (FRONTEND_DIR / "render_models.js").read_text()

    def test_exports_entity_type(self):
        src = self._read()
        assert "ENTITY_TYPE" in src

    def test_exports_normalise_tile(self):
        src = self._read()
        assert "normaliseTile" in src

    def test_exports_is_tile_info_public(self):
        src = self._read()
        assert "isTileInfoPublic" in src

    def test_exports_is_discovery_token_visible(self):
        src = self._read()
        assert "isDiscoveryTokenVisible" in src

    def test_exports_are_npcs_visible(self):
        src = self._read()
        assert "areNPCsVisible" in src

    def test_entity_type_includes_orbital(self):
        src = self._read()
        assert "orbital" in src

    def test_entity_type_includes_monolith(self):
        src = self._read()
        assert "monolith" in src

    def test_npc_colors_include_all_three_npc_types(self):
        src = self._read()
        assert "ancient" in src
        assert "guardian" in src
        assert "gcds" in src


class TestHexRendererAPIContract:
    """Verify that hex_renderer.js exports the entity-rendering functions."""

    def _read(self):
        return (FRONTEND_DIR / "hex_renderer.js").read_text()

    def test_exports_render_influence_disc(self):
        assert "renderInfluenceDisc" in self._read()

    def test_exports_render_discovery_token(self):
        assert "renderDiscoveryToken" in self._read()

    def test_exports_render_printed_vp(self):
        assert "renderPrintedVP" in self._read()

    def test_exports_render_npc_entities(self):
        assert "renderNPCEntities" in self._read()

    def test_exports_render_player_ships(self):
        assert "renderPlayerShips" in self._read()

    def test_exports_render_orbitals(self):
        assert "renderOrbitals" in self._read()

    def test_exports_render_monoliths(self):
        assert "renderMonoliths" in self._read()

    def test_wormhole_rendering_uses_rotation(self):
        # Confirm the renderWormholes function applies the rotation parameter
        src = self._read()
        # Should reference rotation in the wormhole function
        wormhole_fn = re.search(r"function renderWormholes.*?\}", src, re.S)
        assert wormhole_fn, "renderWormholes function not found"
        assert "rotation" in wormhole_fn.group()


# ---------------------------------------------------------------------------
# Backend API contract tests (db_session based)
# ---------------------------------------------------------------------------


async def _make_user(db, email: str, username: str = "u") -> User:
    user = User(email=email, username=username, hashed_password="x")
    db.add(user)
    await db.flush()
    return user


async def _make_game(db, host_id: int) -> Game:
    game = Game(
        name="RenderTest",
        status=GameStatus.active,
        current_round=1,
        current_phase=GamePhase.action,
        max_players=2,
        host_user_id=host_id,
    )
    db.add(game)
    await db.flush()
    return game


async def _make_player(db, game_id: int, user_id: int) -> Player:
    player = Player(
        game_id=game_id,
        user_id=user_id,
        turn_order=0,
        species=Species.human,
    )
    db.add(player)
    await db.flush()
    return player


async def _make_tile(db, game_id: int, q: int = 0, r: int = 0) -> HexTile:
    tile = HexTile(
        game_id=game_id,
        q=q, r=r,
        tile_type=TileType.inner,
        tile_template_id="001",
        rotation=0,
        is_explored=True,
    )
    db.add(tile)
    await db.flush()
    return tile


class TestHexTileResponseSchema:
    """Validate the HexTileResponse schema has the new rendering fields."""

    def test_schema_has_structures_field(self):
        fields = HexTileResponse.model_fields
        assert "structures" in fields

    def test_schema_has_printed_vp_field(self):
        fields = HexTileResponse.model_fields
        assert "printed_vp" in fields

    def test_schema_has_has_discovery_token_field(self):
        fields = HexTileResponse.model_fields
        assert "has_discovery_token" in fields

    def test_ship_response_has_npc_type_field(self):
        fields = ShipOnTileResponse.model_fields
        assert "npc_type" in fields

    def test_structure_response_has_structure_type_field(self):
        fields = StructureOnTileResponse.model_fields
        assert "structure_type" in fields

    def test_structure_response_has_owner_player_id_field(self):
        fields = StructureOnTileResponse.model_fields
        assert "owner_player_id" in fields


class TestStructureOnTileResponse:
    """Orbital and Monolith structures are serialised correctly."""

    async def test_orbital_serialises(self, db_session):
        user = await _make_user(db_session, "orb@example.com", "orbuser")
        game = await _make_game(db_session, user.id)
        player = await _make_player(db_session, game.id, user.id)
        tile = await _make_tile(db_session, game.id)

        structure = HexStructure(
            hex_tile_id=tile.id,
            owner_player_id=player.id,
            structure_type="orbital",
        )
        db_session.add(structure)
        await db_session.flush()

        result = await db_session.execute(
            select(HexStructure).where(HexStructure.hex_tile_id == tile.id)
        )
        structures = list(result.scalars().all())
        assert len(structures) == 1
        resp = StructureOnTileResponse.model_validate(structures[0])
        assert resp.structure_type == "orbital"
        assert resp.owner_player_id == player.id

    async def test_monolith_serialises(self, db_session):
        user = await _make_user(db_session, "mon@example.com", "monuser")
        game = await _make_game(db_session, user.id)
        player = await _make_player(db_session, game.id, user.id)
        tile = await _make_tile(db_session, game.id)

        structure = HexStructure(
            hex_tile_id=tile.id,
            owner_player_id=player.id,
            structure_type="monolith",
        )
        db_session.add(structure)
        await db_session.flush()

        result = await db_session.execute(
            select(HexStructure).where(HexStructure.hex_tile_id == tile.id)
        )
        structures = list(result.scalars().all())
        resp = StructureOnTileResponse.model_validate(structures[0])
        assert resp.structure_type == "monolith"

    async def test_multiple_orbitals_on_same_tile(self, db_session):
        user = await _make_user(db_session, "multi@example.com", "multiuser")
        game = await _make_game(db_session, user.id)
        player = await _make_player(db_session, game.id, user.id)
        tile = await _make_tile(db_session, game.id)

        for _ in range(2):
            db_session.add(HexStructure(
                hex_tile_id=tile.id, owner_player_id=player.id, structure_type="orbital"
            ))
        await db_session.flush()

        result = await db_session.execute(
            select(HexStructure).where(HexStructure.hex_tile_id == tile.id)
        )
        assert len(list(result.scalars().all())) == 2


class TestHexTileResponseRendering:
    """HexTileResponse carries all fields needed for rules-accurate rendering."""

    def test_default_printed_vp_is_zero(self):
        tile = HexTileResponse(
            id=1, game_id=1, q=0, r=0, tile_type="inner",
            tile_template_id=None, rotation=0, is_explored=False,
            owner_player_id=None,
        )
        assert tile.printed_vp == 0

    def test_default_has_discovery_token_is_false(self):
        tile = HexTileResponse(
            id=1, game_id=1, q=0, r=0, tile_type="inner",
            tile_template_id=None, rotation=0, is_explored=False,
            owner_player_id=None,
        )
        assert tile.has_discovery_token is False

    def test_default_structures_is_empty(self):
        tile = HexTileResponse(
            id=1, game_id=1, q=0, r=0, tile_type="inner",
            tile_template_id=None, rotation=0, is_explored=False,
            owner_player_id=None,
        )
        assert tile.structures == []

    def test_printed_vp_can_be_set(self):
        tile = HexTileResponse(
            id=1, game_id=1, q=0, r=0, tile_type="inner",
            tile_template_id=None, rotation=0, is_explored=True,
            owner_player_id=None, printed_vp=3,
        )
        assert tile.printed_vp == 3

    def test_has_discovery_token_can_be_true(self):
        tile = HexTileResponse(
            id=1, game_id=1, q=0, r=0, tile_type="inner",
            tile_template_id=None, rotation=0, is_explored=False,
            owner_player_id=None, has_discovery_token=True,
        )
        assert tile.has_discovery_token is True


class TestShipOnTileResponseNPCType:
    """npc_type field allows renderer to distinguish player vs NPC ships."""

    def test_npc_type_defaults_to_none(self):
        resp = ShipOnTileResponse(
            id=1, ship_type="interceptor", player_id=5, hp_remaining=1, is_ancient=False
        )
        assert resp.npc_type is None

    def test_npc_type_ancient(self):
        resp = ShipOnTileResponse(
            id=2, ship_type="ancient", player_id=None, hp_remaining=2,
            is_ancient=True, npc_type="ancient"
        )
        assert resp.npc_type == "ancient"

    def test_npc_type_guardian(self):
        resp = ShipOnTileResponse(
            id=3, ship_type="guardian", player_id=None, hp_remaining=3,
            is_ancient=False, npc_type="guardian"
        )
        assert resp.npc_type == "guardian"

    def test_npc_type_gcds(self):
        resp = ShipOnTileResponse(
            id=4, ship_type="gcds", player_id=None, hp_remaining=7,
            is_ancient=False, npc_type="gcds"
        )
        assert resp.npc_type == "gcds"


# ---------------------------------------------------------------------------
# Node.js JS tests (skipped when node is unavailable)
# ---------------------------------------------------------------------------


@pytest.mark.skipif(
    shutil.which("node") is None,
    reason="Node.js not available in this environment",
)
class TestJSTestSuite:
    def test_js_board_rendering_tests_pass(self):
        result = subprocess.run(
            ["node", str(JS_TEST_FILE)],
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0, (
            f"JS tests failed:\n{result.stdout}\n{result.stderr}"
        )
