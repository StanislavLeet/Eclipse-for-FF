"""rules: Task 4 – Faction Roster & Lobby Setup tests.

Covers:
- Faction catalog completeness: 9 factions, all required fields present
- Dual-sided board pairing: terran_directorate / eridani_empire exclusion
- Faction metadata accuracy: correct types, non-empty strings, valid colony_ships
- Unique faction enforcement: two players cannot choose the same faction
- Board-pair exclusion: choosing one side of a dual board blocks the other
- Lobby ready-state validation: game start requires faction selection
- Available-factions endpoint: correct filtering after selections
- select-faction API: returns PlayerResponse with faction_id populated
"""

import pytest
from httpx import AsyncClient

from app.data.factions import (
    FACTION_DATA,
    FactionData,
    get_board_pair,
    get_faction,
    get_unavailable_factions,
    list_factions,
)
from app.models.game import Game
from app.models.player import Player
from app.models.user import User
from app.services.game_service import select_faction


pytestmark = pytest.mark.rules


# ---------------------------------------------------------------------------
# Helpers shared by HTTP tests
# ---------------------------------------------------------------------------


async def _register_and_login(client: AsyncClient, email: str, username: str) -> str:
    await client.post(
        "/auth/register",
        json={"email": email, "username": username, "password": "secret123"},
    )
    resp = await client.post(
        "/auth/login", json={"email": email, "password": "secret123"}
    )
    return resp.json()["access_token"]


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


# ---------------------------------------------------------------------------
# Unit tests: faction catalog (no DB required)
# ---------------------------------------------------------------------------


class TestFactionCatalogCompleteness:
    """Pure-unit tests; no DB or HTTP needed."""

    def test_nine_factions_defined(self):
        assert len(FACTION_DATA) == 9, (
            f"Expected 9 factions, got {len(FACTION_DATA)}: {list(FACTION_DATA)}"
        )

    def test_all_canonical_faction_ids_present(self):
        expected = {
            "terran_directorate",
            "eridani_empire",
            "hydran_progress",
            "planta",
            "descendants_of_draco",
            "mechanema",
            "orion_hegemony",
            "exiles",
            "the_enlightened",
        }
        assert set(FACTION_DATA.keys()) == expected

    def test_each_faction_has_required_fields(self):
        for fid, faction in FACTION_DATA.items():
            assert isinstance(faction, FactionData), f"{fid} is not a FactionData"
            assert faction.faction_id == fid, f"{fid}: faction_id mismatch"
            assert faction.name, f"{fid}: name is empty"
            assert faction.faction_type in ("human", "alien"), (
                f"{fid}: faction_type '{faction.faction_type}' is not human or alien"
            )
            assert faction.starting_sector_id, f"{fid}: starting_sector_id is empty"
            assert faction.starting_money >= 0, f"{fid}: negative starting_money"
            assert faction.starting_science >= 0, f"{fid}: negative starting_science"
            assert faction.starting_materials >= 0, f"{fid}: negative starting_materials"
            assert faction.colony_ships >= 0, f"{fid}: negative colony_ships"
            assert isinstance(faction.starting_technologies, list), (
                f"{fid}: starting_technologies is not a list"
            )
            assert isinstance(faction.blueprint_defaults, list), (
                f"{fid}: blueprint_defaults is not a list"
            )
            assert faction.faction_ability, f"{fid}: faction_ability is empty"
            assert faction.faction_vp_bonus, f"{fid}: faction_vp_bonus is empty"

    def test_blueprint_defaults_cover_standard_ship_types(self):
        standard_types = {"interceptor", "cruiser", "dreadnought", "starbase"}
        for fid, faction in FACTION_DATA.items():
            ship_types = {b.ship_type for b in faction.blueprint_defaults}
            assert standard_types.issubset(ship_types), (
                f"{fid}: missing blueprint_defaults for ship types "
                f"{standard_types - ship_types}"
            )

    def test_blueprint_components_are_non_empty_lists(self):
        for fid, faction in FACTION_DATA.items():
            for bp in faction.blueprint_defaults:
                assert bp.components, (
                    f"{fid}/{bp.ship_type}: blueprint components list is empty"
                )


class TestBoardPairing:
    """Unit tests for the dual-sided board pairing logic."""

    def test_terran_directorate_pairs_with_eridani_empire(self):
        assert get_board_pair("terran_directorate") == "eridani_empire"

    def test_eridani_empire_pairs_with_terran_directorate(self):
        assert get_board_pair("eridani_empire") == "terran_directorate"

    def test_unpaired_factions_have_no_board_pair(self):
        unpaired = [
            "hydran_progress",
            "planta",
            "descendants_of_draco",
            "mechanema",
            "orion_hegemony",
            "exiles",
            "the_enlightened",
        ]
        for fid in unpaired:
            assert get_board_pair(fid) is None, (
                f"{fid} should have no board pair but got '{get_board_pair(fid)}'"
            )

    def test_exactly_one_board_pair_in_base_game(self):
        paired = [fid for fid, f in FACTION_DATA.items() if f.board_pair]
        assert len(paired) == 2, (
            f"Expected exactly 2 paired factions (both sides of one board), got: {paired}"
        )
        assert set(paired) == {"terran_directorate", "eridani_empire"}

    def test_board_pair_is_symmetric(self):
        """If A pairs with B, B must pair with A."""
        for fid, faction in FACTION_DATA.items():
            if faction.board_pair:
                partner = FACTION_DATA[faction.board_pair]
                assert partner.board_pair == fid, (
                    f"Pairing is not symmetric: {fid} -> {faction.board_pair} but "
                    f"{faction.board_pair} -> {partner.board_pair}"
                )


class TestGetUnavailableFactions:
    def test_no_selections_returns_empty(self):
        assert get_unavailable_factions([]) == set()

    def test_choosing_unpaired_faction_blocks_only_itself(self):
        unavailable = get_unavailable_factions(["hydran_progress"])
        assert unavailable == {"hydran_progress"}

    def test_choosing_terran_directorate_blocks_eridani_empire(self):
        unavailable = get_unavailable_factions(["terran_directorate"])
        assert "eridani_empire" in unavailable
        assert "terran_directorate" in unavailable

    def test_choosing_eridani_empire_blocks_terran_directorate(self):
        unavailable = get_unavailable_factions(["eridani_empire"])
        assert "terran_directorate" in unavailable
        assert "eridani_empire" in unavailable

    def test_multiple_chosen_factions_all_blocked(self):
        unavailable = get_unavailable_factions(["hydran_progress", "planta"])
        assert "hydran_progress" in unavailable
        assert "planta" in unavailable

    def test_unknown_faction_id_is_ignored(self):
        # Should not raise; unknown IDs simply have no data to look up
        unavailable = get_unavailable_factions(["nonexistent_faction"])
        assert "nonexistent_faction" in unavailable

    def test_list_factions_returns_all_nine(self):
        assert len(list_factions()) == 9

    def test_get_faction_returns_correct_data(self):
        faction = get_faction("mechanema")
        assert faction.name == "Mechanema"
        assert faction.faction_type == "alien"

    def test_get_faction_raises_key_error_for_unknown(self):
        with pytest.raises(KeyError):
            get_faction("not_a_faction")


# ---------------------------------------------------------------------------
# Service-level tests: select_faction (uses db_session)
# ---------------------------------------------------------------------------


class TestSelectFactionService:
    """Integration tests against real DB session; no HTTP layer."""

    async def test_select_faction_sets_faction_id(self, db_session):
        game = Game(name="faction-svc-test")
        user = User(email="svc1@example.com", username="svc1", hashed_password="pw")
        db_session.add(game)
        db_session.add(user)
        await db_session.commit()
        await db_session.refresh(game)
        await db_session.refresh(user)

        player = Player(game_id=game.id, user_id=user.id, turn_order=0)
        db_session.add(player)
        await db_session.commit()
        await db_session.refresh(player)

        updated = await select_faction(db_session, game=game, user=user, faction_id="mechanema")
        assert updated.faction_id == "mechanema"

    async def test_select_faction_random_assigns_available_faction(self, db_session):
        game = Game(name="random-faction-test")
        user1 = User(email="random1@example.com", username="random1", hashed_password="pw")
        user2 = User(email="random2@example.com", username="random2", hashed_password="pw")
        db_session.add_all([game, user1, user2])
        await db_session.commit()
        await db_session.refresh(game)
        await db_session.refresh(user1)
        await db_session.refresh(user2)

        db_session.add_all([
            Player(game_id=game.id, user_id=user1.id, turn_order=0),
            Player(game_id=game.id, user_id=user2.id, turn_order=1, faction_id="terran_directorate"),
        ])
        await db_session.commit()

        updated = await select_faction(db_session, game=game, user=user1, faction_id="random")
        assert updated.faction_id in FACTION_DATA
        assert updated.faction_id != "terran_directorate"
        assert updated.faction_id != "eridani_empire"

    async def test_select_faction_rejects_unknown_faction(self, db_session):
        game = Game(name="unknown-faction-test")
        user = User(email="svc2@example.com", username="svc2", hashed_password="pw")
        db_session.add(game)
        db_session.add(user)
        await db_session.commit()
        await db_session.refresh(game)
        await db_session.refresh(user)

        player = Player(game_id=game.id, user_id=user.id, turn_order=0)
        db_session.add(player)
        await db_session.commit()

        with pytest.raises(ValueError, match="Unknown faction"):
            await select_faction(db_session, game=game, user=user, faction_id="not_real")

    async def test_select_faction_rejects_non_participant(self, db_session):
        game = Game(name="non-participant-test")
        user = User(email="svc3@example.com", username="svc3", hashed_password="pw")
        db_session.add(game)
        db_session.add(user)
        await db_session.commit()
        await db_session.refresh(game)
        await db_session.refresh(user)
        # No player record created for this user

        with pytest.raises(ValueError, match="Not a player"):
            await select_faction(db_session, game=game, user=user, faction_id="planta")

    async def test_select_faction_enforces_uniqueness(self, db_session):
        game = Game(name="unique-faction-test")
        user1 = User(email="u1@example.com", username="u1", hashed_password="pw")
        user2 = User(email="u2@example.com", username="u2", hashed_password="pw")
        db_session.add_all([game, user1, user2])
        await db_session.commit()
        await db_session.refresh(game)
        await db_session.refresh(user1)
        await db_session.refresh(user2)

        p1 = Player(game_id=game.id, user_id=user1.id, turn_order=0)
        p2 = Player(game_id=game.id, user_id=user2.id, turn_order=1)
        db_session.add_all([p1, p2])
        await db_session.commit()

        await select_faction(db_session, game=game, user=user1, faction_id="orion_hegemony")

        with pytest.raises(ValueError, match="already taken|unavailable"):
            await select_faction(db_session, game=game, user=user2, faction_id="orion_hegemony")

    async def test_select_faction_board_pair_exclusion(self, db_session):
        """Choosing terran_directorate must block eridani_empire."""
        game = Game(name="board-pair-test")
        user1 = User(email="bp1@example.com", username="bp1", hashed_password="pw")
        user2 = User(email="bp2@example.com", username="bp2", hashed_password="pw")
        db_session.add_all([game, user1, user2])
        await db_session.commit()
        await db_session.refresh(game)
        await db_session.refresh(user1)
        await db_session.refresh(user2)

        p1 = Player(game_id=game.id, user_id=user1.id, turn_order=0)
        p2 = Player(game_id=game.id, user_id=user2.id, turn_order=1)
        db_session.add_all([p1, p2])
        await db_session.commit()

        await select_faction(db_session, game=game, user=user1, faction_id="terran_directorate")

        with pytest.raises(ValueError, match="unavailable|board partner"):
            await select_faction(db_session, game=game, user=user2, faction_id="eridani_empire")

    async def test_select_faction_reverse_board_pair_exclusion(self, db_session):
        """Choosing eridani_empire must block terran_directorate."""
        game = Game(name="board-pair-reverse-test")
        user1 = User(email="rbp1@example.com", username="rbp1", hashed_password="pw")
        user2 = User(email="rbp2@example.com", username="rbp2", hashed_password="pw")
        db_session.add_all([game, user1, user2])
        await db_session.commit()
        await db_session.refresh(game)
        await db_session.refresh(user1)
        await db_session.refresh(user2)

        p1 = Player(game_id=game.id, user_id=user1.id, turn_order=0)
        p2 = Player(game_id=game.id, user_id=user2.id, turn_order=1)
        db_session.add_all([p1, p2])
        await db_session.commit()

        await select_faction(db_session, game=game, user=user1, faction_id="eridani_empire")

        with pytest.raises(ValueError, match="unavailable|board partner"):
            await select_faction(db_session, game=game, user=user2, faction_id="terran_directorate")

    async def test_different_players_can_pick_unpaired_factions(self, db_session):
        """Two players may choose distinct unpaired factions without error."""
        game = Game(name="two-factions-test")
        user1 = User(email="tf1@example.com", username="tf1", hashed_password="pw")
        user2 = User(email="tf2@example.com", username="tf2", hashed_password="pw")
        db_session.add_all([game, user1, user2])
        await db_session.commit()
        await db_session.refresh(game)
        await db_session.refresh(user1)
        await db_session.refresh(user2)

        p1 = Player(game_id=game.id, user_id=user1.id, turn_order=0)
        p2 = Player(game_id=game.id, user_id=user2.id, turn_order=1)
        db_session.add_all([p1, p2])
        await db_session.commit()

        r1 = await select_faction(db_session, game=game, user=user1, faction_id="hydran_progress")
        r2 = await select_faction(db_session, game=game, user=user2, faction_id="planta")

        assert r1.faction_id == "hydran_progress"
        assert r2.faction_id == "planta"


# ---------------------------------------------------------------------------
# HTTP integration tests: faction endpoints (use db_client)
# ---------------------------------------------------------------------------


class TestFactionEndpoints:
    """Integration tests hitting the API over HTTP."""

    async def test_get_factions_returns_nine(self, db_client: AsyncClient):
        resp = await db_client.get("/games/factions")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data) == 9

    async def test_get_factions_schema(self, db_client: AsyncClient):
        resp = await db_client.get("/games/factions")
        assert resp.status_code == 200
        for faction in resp.json():
            assert "faction_id" in faction
            assert "name" in faction
            assert "faction_type" in faction
            assert "starting_sector_id" in faction
            assert "starting_money" in faction
            assert "starting_science" in faction
            assert "starting_materials" in faction
            assert "colony_ships" in faction
            assert "starting_technologies" in faction
            assert "blueprint_defaults" in faction
            assert "faction_ability" in faction
            assert "faction_vp_bonus" in faction
            assert "board_pair" in faction

    async def test_select_faction_endpoint_happy_path(self, db_client: AsyncClient):
        token = await _register_and_login(db_client, "host@example.com", "host")
        create_resp = await db_client.post(
            "/games", json={"name": "Test Game", "max_players": 2}, headers=_auth(token)
        )
        assert create_resp.status_code == 201
        game_id = create_resp.json()["id"]

        resp = await db_client.post(
            f"/games/{game_id}/select-faction",
            json={"faction_id": "planta"},
            headers=_auth(token),
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["faction_id"] == "planta"

    async def test_select_faction_unknown_faction_returns_400(self, db_client: AsyncClient):
        token = await _register_and_login(db_client, "host2@example.com", "host2")
        create_resp = await db_client.post(
            "/games", json={"name": "Test Game 2", "max_players": 2}, headers=_auth(token)
        )
        game_id = create_resp.json()["id"]

        resp = await db_client.post(
            f"/games/{game_id}/select-faction",
            json={"faction_id": "bogus_faction"},
            headers=_auth(token),
        )
        assert resp.status_code == 400

    async def test_select_faction_duplicate_returns_400(self, db_client: AsyncClient):
        host_token = await _register_and_login(db_client, "host3@example.com", "host3")
        guest_token = await _register_and_login(db_client, "guest3@example.com", "guest3")

        create_resp = await db_client.post(
            "/games", json={"name": "Dup Test", "max_players": 3}, headers=_auth(host_token)
        )
        game_id = create_resp.json()["id"]

        # Host selects a faction
        await db_client.post(
            f"/games/{game_id}/select-faction",
            json={"faction_id": "mechanema"},
            headers=_auth(host_token),
        )

        # Guest joins
        await db_client.post(
            f"/games/{game_id}/join", json={"token": None}, headers=_auth(guest_token)
        )

        # Guest tries the same faction
        resp = await db_client.post(
            f"/games/{game_id}/select-faction",
            json={"faction_id": "mechanema"},
            headers=_auth(guest_token),
        )
        assert resp.status_code == 400

    async def test_select_faction_board_pair_exclusion_via_api(self, db_client: AsyncClient):
        host_token = await _register_and_login(db_client, "host4@example.com", "host4")
        guest_token = await _register_and_login(db_client, "guest4@example.com", "guest4")

        create_resp = await db_client.post(
            "/games", json={"name": "Board Pair Test", "max_players": 3}, headers=_auth(host_token)
        )
        game_id = create_resp.json()["id"]

        # Host picks terran_directorate
        r1 = await db_client.post(
            f"/games/{game_id}/select-faction",
            json={"faction_id": "terran_directorate"},
            headers=_auth(host_token),
        )
        assert r1.status_code == 200

        # Guest joins, then tries the paired faction
        await db_client.post(
            f"/games/{game_id}/join", json={"token": None}, headers=_auth(guest_token)
        )
        r2 = await db_client.post(
            f"/games/{game_id}/select-faction",
            json={"faction_id": "eridani_empire"},
            headers=_auth(guest_token),
        )
        assert r2.status_code == 400

    async def test_available_factions_filters_chosen_and_paired(self, db_client: AsyncClient):
        host_token = await _register_and_login(db_client, "host5@example.com", "host5")

        create_resp = await db_client.post(
            "/games", json={"name": "Avail Test", "max_players": 3}, headers=_auth(host_token)
        )
        game_id = create_resp.json()["id"]

        # Initially all 9 factions available
        before_resp = await db_client.get(
            f"/games/{game_id}/available-factions", headers=_auth(host_token)
        )
        assert before_resp.status_code == 200
        assert len(before_resp.json()) == 9

        # Host selects terran_directorate
        await db_client.post(
            f"/games/{game_id}/select-faction",
            json={"faction_id": "terran_directorate"},
            headers=_auth(host_token),
        )

        # For the selecting player, the current faction stays visible so it can be re-selected
        after_resp = await db_client.get(
            f"/games/{game_id}/available-factions", headers=_auth(host_token)
        )
        assert after_resp.status_code == 200
        available_ids = {f["faction_id"] for f in after_resp.json()}
        assert "terran_directorate" in available_ids
        assert "eridani_empire" not in available_ids
        assert len(after_resp.json()) == 8

    async def test_available_factions_hide_current_players_choice_from_others(self, db_client: AsyncClient):
        host_token = await _register_and_login(db_client, "host5b@example.com", "host5b")
        guest_token = await _register_and_login(db_client, "guest5b@example.com", "guest5b")

        create_resp = await db_client.post(
            "/games", json={"name": "Avail Other Player Test", "max_players": 2}, headers=_auth(host_token)
        )
        game_id = create_resp.json()["id"]

        await db_client.post(
            f"/games/{game_id}/join", json={"token": None}, headers=_auth(guest_token)
        )
        await db_client.post(
            f"/games/{game_id}/select-faction",
            json={"faction_id": "terran_directorate"},
            headers=_auth(host_token),
        )

        guest_available_resp = await db_client.get(
            f"/games/{game_id}/available-factions", headers=_auth(guest_token)
        )
        assert guest_available_resp.status_code == 200
        guest_available_ids = {f["faction_id"] for f in guest_available_resp.json()}
        assert "terran_directorate" not in guest_available_ids
        assert "eridani_empire" not in guest_available_ids

    async def test_select_faction_random_via_api(self, db_client: AsyncClient):
        host_token = await _register_and_login(db_client, "host5c@example.com", "host5c")
        guest_token = await _register_and_login(db_client, "guest5c@example.com", "guest5c")

        create_resp = await db_client.post(
            "/games", json={"name": "Random API Test", "max_players": 2}, headers=_auth(host_token)
        )
        game_id = create_resp.json()["id"]

        await db_client.post(
            f"/games/{game_id}/join", json={"token": None}, headers=_auth(guest_token)
        )
        await db_client.post(
            f"/games/{game_id}/select-faction",
            json={"faction_id": "terran_directorate"},
            headers=_auth(guest_token),
        )

        random_resp = await db_client.post(
            f"/games/{game_id}/select-faction",
            json={"faction_id": "random"},
            headers=_auth(host_token),
        )
        assert random_resp.status_code == 200
        faction_id = random_resp.json()["faction_id"]
        assert faction_id in FACTION_DATA
        assert faction_id != "terran_directorate"
        assert faction_id != "eridani_empire"

    async def test_start_game_requires_faction_selection(self, db_client: AsyncClient):
        host_token = await _register_and_login(db_client, "host6@example.com", "host6")
        guest_token = await _register_and_login(db_client, "guest6@example.com", "guest6")

        create_resp = await db_client.post(
            "/games", json={"name": "Start Test", "max_players": 2}, headers=_auth(host_token)
        )
        game_id = create_resp.json()["id"]

        await db_client.post(
            f"/games/{game_id}/join", json={"token": None}, headers=_auth(guest_token)
        )

        # Try to start without any faction selection — should fail
        start_resp = await db_client.post(
            f"/games/{game_id}/start", headers=_auth(host_token)
        )
        assert start_resp.status_code == 400
        assert "faction" in start_resp.json()["detail"].lower()

    async def test_faction_info_board_pair_field_correct(self, db_client: AsyncClient):
        resp = await db_client.get("/games/factions")
        factions = {f["faction_id"]: f for f in resp.json()}

        assert factions["terran_directorate"]["board_pair"] == "eridani_empire"
        assert factions["eridani_empire"]["board_pair"] == "terran_directorate"
        assert factions["hydran_progress"]["board_pair"] is None
        assert factions["planta"]["board_pair"] is None

    async def test_planta_has_zero_colony_ships(self, db_client: AsyncClient):
        resp = await db_client.get("/games/factions")
        factions = {f["faction_id"]: f for f in resp.json()}
        assert factions["planta"]["colony_ships"] == 0


# ---------------------------------------------------------------------------
# Task 3: Legacy species endpoint removal and start-game blocking tests
# ---------------------------------------------------------------------------


class TestLegacySpeciesEndpointRemoval:
    """Verify that all legacy species API paths have been removed."""

    async def test_get_species_endpoint_removed(self, db_client: AsyncClient):
        """GET /games/species no longer exists as a dedicated route.
        The URL matches GET /games/{game_id} which requires authentication."""
        resp = await db_client.get("/games/species")
        # 401 confirms the dedicated species route is gone
        assert resp.status_code == 401

    async def test_post_select_species_returns_410(self, db_client: AsyncClient):
        """POST /games/{id}/select-species returns 410 Gone."""
        token = await _register_and_login(db_client, "t3sp1@example.com", "t3sp1")
        create_resp = await db_client.post(
            "/games", json={"name": "T3 Species Test", "max_players": 2}, headers=_auth(token)
        )
        game_id = create_resp.json()["id"]
        resp = await db_client.post(
            f"/games/{game_id}/select-species",
            json={"species": "human"},
            headers=_auth(token),
        )
        assert resp.status_code == 410

    async def test_select_species_detail_references_select_faction(self, db_client: AsyncClient):
        """410 response body tells the caller to use /select-faction instead."""
        token = await _register_and_login(db_client, "t3sp2@example.com", "t3sp2")
        create_resp = await db_client.post(
            "/games", json={"name": "T3 Detail Test", "max_players": 2}, headers=_auth(token)
        )
        game_id = create_resp.json()["id"]
        resp = await db_client.post(
            f"/games/{game_id}/select-species",
            json={"species": "planta"},
            headers=_auth(token),
        )
        assert resp.status_code == 410
        assert "select-faction" in resp.json()["detail"]

    async def test_species_data_module_not_importable_from_active_paths(self):
        """app.data.species must not be importable (archived as _species_archived)."""
        import importlib
        import sys

        # Ensure the old module path is not importable
        module_name = "app.data.species"
        # Remove from cache if previously loaded
        sys.modules.pop(module_name, None)
        with pytest.raises((ImportError, ModuleNotFoundError)):
            importlib.import_module(module_name)


class TestStartGameBlockingOnLegacyState:
    """Verify start_game rejects players without faction_id."""

    async def test_start_blocked_when_no_faction_selected(self, db_client: AsyncClient):
        """Game cannot start if any player has no faction_id."""
        host_token = await _register_and_login(db_client, "t3sg1h@example.com", "t3sg1h")
        p2_token = await _register_and_login(db_client, "t3sg1p@example.com", "t3sg1p")

        create_resp = await db_client.post(
            "/games", json={"name": "T3 Start Block", "max_players": 2}, headers=_auth(host_token)
        )
        game_id = create_resp.json()["id"]
        await db_client.post(
            f"/games/{game_id}/join", json={}, headers=_auth(p2_token)
        )

        # Neither player selects a faction
        resp = await db_client.post(f"/games/{game_id}/start", headers=_auth(host_token))
        assert resp.status_code == 400
        assert "faction" in resp.json()["detail"].lower()

    async def test_start_blocked_when_only_one_player_has_faction(self, db_client: AsyncClient):
        """Game cannot start if player 2 has no faction_id even if player 1 has one."""
        host_token = await _register_and_login(db_client, "t3sg2h@example.com", "t3sg2h")
        p2_token = await _register_and_login(db_client, "t3sg2p@example.com", "t3sg2p")

        create_resp = await db_client.post(
            "/games", json={"name": "T3 Partial Faction", "max_players": 2}, headers=_auth(host_token)
        )
        game_id = create_resp.json()["id"]
        await db_client.post(
            f"/games/{game_id}/join", json={}, headers=_auth(p2_token)
        )

        await db_client.post(
            f"/games/{game_id}/select-faction",
            json={"faction_id": "mechanema"},
            headers=_auth(host_token),
        )
        # Player 2 has no faction

        resp = await db_client.post(f"/games/{game_id}/start", headers=_auth(host_token))
        assert resp.status_code == 400
        assert "faction" in resp.json()["detail"].lower()

    async def test_start_succeeds_when_all_players_have_faction(self, db_client: AsyncClient):
        """Game start succeeds when every player has a faction_id."""
        host_token = await _register_and_login(db_client, "t3sg3h@example.com", "t3sg3h")
        p2_token = await _register_and_login(db_client, "t3sg3p@example.com", "t3sg3p")

        create_resp = await db_client.post(
            "/games", json={"name": "T3 Full Faction", "max_players": 2}, headers=_auth(host_token)
        )
        game_id = create_resp.json()["id"]
        await db_client.post(
            f"/games/{game_id}/join", json={}, headers=_auth(p2_token)
        )
        await db_client.post(
            f"/games/{game_id}/select-faction",
            json={"faction_id": "hydran_progress"},
            headers=_auth(host_token),
        )
        await db_client.post(
            f"/games/{game_id}/select-faction",
            json={"faction_id": "orion_hegemony"},
            headers=_auth(p2_token),
        )

        resp = await db_client.post(f"/games/{game_id}/start", headers=_auth(host_token))
        assert resp.status_code == 200
        assert resp.json()["status"] == "active"
