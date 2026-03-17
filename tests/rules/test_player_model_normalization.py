"""rules: Task 2 – Player model normalization tests.

Covers:
- faction_id is the single canonical runtime identity for active games
- Species-only state is rejected at game start (no species fallback)
- Player state fields (has_passed, action_token_state, traitor_token,
  eliminated, score_breakdown) are canonically named and persist correctly
- Schema serialization: PlayerScoreResponse uses faction_id, not species
- select-species endpoint is still accessible (Task 3 removes it) but
  species-only players cannot start a game
"""

import pytest
from httpx import AsyncClient

from app.models.game import Game
from app.models.player import Player
from app.models.user import User
from app.schemas.game import PlayerScoreResponse
from app.services.game_service import start_game
from app.services.victory_service import get_scores


pytestmark = pytest.mark.rules


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


async def _create_user(db, email: str, username: str) -> User:
    user = User(email=email, username=username, hashed_password="pw")
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return user


async def _create_game(db, name: str = "norm-game") -> Game:
    game = Game(name=name)
    db.add(game)
    await db.commit()
    await db.refresh(game)
    return game


async def _create_player(db, game: Game, user: User, faction_id: str | None = None) -> Player:
    player = Player(game_id=game.id, user_id=user.id, faction_id=faction_id)
    db.add(player)
    await db.commit()
    await db.refresh(player)
    return player


async def _register_and_login(client: AsyncClient, email: str, username: str) -> str:
    await client.post(
        "/auth/register",
        json={"email": email, "username": username, "password": "secret123"},
    )
    resp = await client.post("/auth/login", json={"email": email, "password": "secret123"})
    return resp.json()["access_token"]


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


# ---------------------------------------------------------------------------
# faction_id as canonical runtime identity
# ---------------------------------------------------------------------------


class TestFactionIdCanonicalIdentity:
    async def test_player_with_faction_id_is_valid_runtime_state(self, db_session):
        game = await _create_game(db_session, "faction-id-test")
        user = await _create_user(db_session, "fid1@example.com", "fid1")
        player = await _create_player(db_session, game, user, faction_id="planta")
        assert player.faction_id == "planta"
        assert player.species is None

    async def test_player_faction_id_survives_roundtrip(self, db_session):
        from sqlalchemy import select

        game = await _create_game(db_session, "faction-roundtrip")
        user = await _create_user(db_session, "frt1@example.com", "frt1")
        player = await _create_player(db_session, game, user, faction_id="orion_hegemony")

        result = await db_session.execute(
            select(Player).where(Player.id == player.id)
        )
        fetched = result.scalar_one()
        assert fetched.faction_id == "orion_hegemony"

    async def test_faction_id_in_player_score_response_schema(self, db_session):
        game = await _create_game(db_session, "schema-test")
        user = await _create_user(db_session, "schema1@example.com", "schema1")
        player = await _create_player(db_session, game, user, faction_id="hydran_progress")
        player.vp_count = 5
        await db_session.commit()

        scores = await get_scores(db_session, game.id)
        assert len(scores) == 1
        score = scores[0]
        assert "faction_id" in score
        assert score["faction_id"] == "hydran_progress"
        assert "species" not in score

    async def test_player_score_response_serializes_faction_id(self, db_session):
        game = await _create_game(db_session, "serialization-test")
        user = await _create_user(db_session, "ser1@example.com", "ser1")
        player = await _create_player(db_session, game, user, faction_id="mechanema")
        player.vp_count = 7
        await db_session.commit()

        scores = await get_scores(db_session, game.id)
        response = PlayerScoreResponse(
            player_id=scores[0]["player_id"],
            user_id=scores[0]["user_id"],
            faction_id=scores[0]["faction_id"],
            vp_count=scores[0]["vp_count"],
        )
        data = response.model_dump()
        assert data["faction_id"] == "mechanema"
        assert "species" not in data


# ---------------------------------------------------------------------------
# Species-only state rejection at game start
# ---------------------------------------------------------------------------


class TestSpeciesOnlyRejectionAtGameStart:
    async def test_start_game_rejects_player_with_species_but_no_faction(self, db_session):
        """A player with species set but faction_id=None cannot start a game."""
        game = await _create_game(db_session, "species-only-reject")
        user1 = await _create_user(db_session, "sor1@example.com", "sor1")
        user2 = await _create_user(db_session, "sor2@example.com", "sor2")

        # p1 has species set but no faction_id — legacy-only state
        p1 = Player(game_id=game.id, user_id=user1.id)
        p1.species = "human"  # type: ignore[assignment]
        p1.faction_id = None
        db_session.add(p1)

        # p2 has faction_id set correctly
        p2 = Player(game_id=game.id, user_id=user2.id, faction_id="planta")
        db_session.add(p2)
        await db_session.commit()

        # Patch game status for the service call
        from app.models.enums import GameStatus
        game.status = GameStatus.lobby
        game.max_players = 2
        game.host_user_id = user1.id
        await db_session.commit()
        await db_session.refresh(game)

        with pytest.raises(ValueError, match="faction"):
            await start_game(db_session, game=game, user=user1)

    async def test_start_game_rejects_both_players_species_only(self, db_session):
        """Both players having only species (no faction_id) must be rejected."""
        game = await _create_game(db_session, "both-species-only")
        user1 = await _create_user(db_session, "bso1@example.com", "bso1")
        user2 = await _create_user(db_session, "bso2@example.com", "bso2")

        p1 = Player(game_id=game.id, user_id=user1.id)
        p1.species = "human"  # type: ignore[assignment]
        db_session.add(p1)

        p2 = Player(game_id=game.id, user_id=user2.id)
        p2.species = "planta"  # type: ignore[assignment]
        db_session.add(p2)
        await db_session.commit()

        from app.models.enums import GameStatus
        game.status = GameStatus.lobby
        game.max_players = 2
        game.host_user_id = user1.id
        await db_session.commit()
        await db_session.refresh(game)

        with pytest.raises(ValueError, match="faction"):
            await start_game(db_session, game=game, user=user1)

    async def test_start_game_requires_all_players_have_faction_id(self, db_session):
        """Even one player missing faction_id must block game start."""
        game = await _create_game(db_session, "one-missing-faction")
        user1 = await _create_user(db_session, "omf1@example.com", "omf1")
        user2 = await _create_user(db_session, "omf2@example.com", "omf2")

        # user1 has faction but user2 does not
        p1 = Player(game_id=game.id, user_id=user1.id, faction_id="mechanema")
        p2 = Player(game_id=game.id, user_id=user2.id)  # no faction_id
        db_session.add_all([p1, p2])
        await db_session.commit()

        from app.models.enums import GameStatus
        game.status = GameStatus.lobby
        game.max_players = 2
        game.host_user_id = user1.id
        await db_session.commit()
        await db_session.refresh(game)

        with pytest.raises(ValueError, match="faction"):
            await start_game(db_session, game=game, user=user1)


# ---------------------------------------------------------------------------
# Player state field normalization
# ---------------------------------------------------------------------------


class TestPlayerStateFieldNormalization:
    async def test_has_passed_is_canonical_name_for_pass_state(self, db_session):
        game = await _create_game(db_session, "has-passed-canon")
        user = await _create_user(db_session, "hpc1@example.com", "hpc1")
        player = Player(game_id=game.id, user_id=user.id, has_passed=True)
        db_session.add(player)
        await db_session.commit()
        await db_session.refresh(player)
        assert player.has_passed is True

    async def test_traitor_token_is_boolean(self, db_session):
        game = await _create_game(db_session, "traitor-token-bool")
        user = await _create_user(db_session, "tt1@example.com", "tt1")
        player = Player(game_id=game.id, user_id=user.id, traitor_token=True)
        db_session.add(player)
        await db_session.commit()
        await db_session.refresh(player)
        assert player.traitor_token is True

    async def test_eliminated_is_boolean(self, db_session):
        game = await _create_game(db_session, "eliminated-bool")
        user = await _create_user(db_session, "elim1@example.com", "elim1")
        player = Player(game_id=game.id, user_id=user.id, eliminated=True)
        db_session.add(player)
        await db_session.commit()
        await db_session.refresh(player)
        assert player.eliminated is True

    async def test_score_breakdown_is_canonical_scoring_field(self, db_session):
        game = await _create_game(db_session, "score-breakdown-canon")
        user = await _create_user(db_session, "sbc1@example.com", "sbc1")
        breakdown = {
            "sector_vp": 3,
            "reputation_vp": 2,
            "discovery_vp": 1,
            "structure_vp": 0,
            "tech_vp": 2,
            "diplomacy_vp": 1,
            "traitor_penalty": 0,
        }
        player = Player(game_id=game.id, user_id=user.id, score_breakdown=breakdown)
        db_session.add(player)
        await db_session.commit()
        await db_session.refresh(player)
        assert player.score_breakdown == breakdown

    async def test_all_boolean_defaults_are_false(self, db_session):
        game = await _create_game(db_session, "boolean-defaults")
        user = await _create_user(db_session, "bdef1@example.com", "bdef1")
        player = Player(game_id=game.id, user_id=user.id)
        db_session.add(player)
        await db_session.commit()
        await db_session.refresh(player)

        assert player.has_passed is False
        assert player.is_active_turn is False
        assert player.traitor_token is False
        assert player.eliminated is False
        assert player.vp_count == 0
        assert player.faction_id is None
        assert player.score_breakdown is None


# ---------------------------------------------------------------------------
# API: select-species endpoint still accessible (Task 3 removes it)
# ---------------------------------------------------------------------------


class TestSelectSpeciesEndpointStillAccessible:
    async def test_select_species_endpoint_accessible_in_lobby(self, db_client: AsyncClient):
        """select-species still returns 200 in lobby (endpoint removed in Task 3)."""
        token = await _register_and_login(db_client, "spstill@example.com", "spstill")
        create_resp = await db_client.post(
            "/games", json={"name": "Still Accessible", "max_players": 2}, headers=_auth(token)
        )
        game_id = create_resp.json()["id"]

        resp = await db_client.post(
            f"/games/{game_id}/select-species",
            json={"species": "human"},
            headers=_auth(token),
        )
        assert resp.status_code == 200
        assert resp.json()["species"] == "human"

    async def test_species_only_player_cannot_start_game_via_api(self, db_client: AsyncClient):
        """A player who used select-species (not select-faction) cannot start the game."""
        host_token = await _register_and_login(db_client, "sponly-h@example.com", "sponlyhost")
        p2_token = await _register_and_login(db_client, "sponly-p@example.com", "sponlyplayer")

        create_resp = await db_client.post(
            "/games", json={"name": "Species Only Start", "max_players": 2},
            headers=_auth(host_token),
        )
        game_id = create_resp.json()["id"]

        invite_resp = await db_client.post(
            f"/games/{game_id}/invite",
            json={"invitee_email": "sponly-p@example.com"},
            headers=_auth(host_token),
        )
        await db_client.post(
            f"/games/{game_id}/join",
            json={"token": invite_resp.json()["token"]},
            headers=_auth(p2_token),
        )

        # Both players select species only (no faction)
        await db_client.post(
            f"/games/{game_id}/select-species",
            json={"species": "human"},
            headers=_auth(host_token),
        )
        await db_client.post(
            f"/games/{game_id}/select-species",
            json={"species": "planta"},
            headers=_auth(p2_token),
        )

        # Start must be rejected because no player has faction_id
        resp = await db_client.post(f"/games/{game_id}/start", headers=_auth(host_token))
        assert resp.status_code == 400
        assert "faction" in resp.json()["detail"].lower()
