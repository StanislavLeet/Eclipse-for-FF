from httpx import AsyncClient


async def register_user(client: AsyncClient, email="alice@example.com", username="alice", password="secret123"):
    return await client.post("/auth/register", json={"email": email, "username": username, "password": password})


async def login_user(client: AsyncClient, email="alice@example.com", password="secret123"):
    return await client.post("/auth/login", json={"email": email, "password": password})


async def register_and_login(client: AsyncClient, email: str, username: str, password: str = "secret123") -> str:
    await register_user(client, email=email, username=username, password=password)
    resp = await login_user(client, email=email, password=password)
    return resp.json()["access_token"]


def auth_headers(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


class TestRegister:
    async def test_register_success(self, db_client: AsyncClient):
        resp = await register_user(db_client)
        assert resp.status_code == 201
        data = resp.json()
        assert data["email"] == "alice@example.com"
        assert data["username"] == "alice"
        assert "id" in data
        assert "hashed_password" not in data

    async def test_register_duplicate_email(self, db_client: AsyncClient):
        await register_user(db_client)
        resp = await register_user(db_client)
        assert resp.status_code == 409
        assert "Email" in resp.json()["detail"]

    async def test_register_duplicate_username(self, db_client: AsyncClient):
        await register_user(db_client, email="alice@example.com", username="alice")
        resp = await register_user(db_client, email="other@example.com", username="alice")
        assert resp.status_code == 409
        assert "Username" in resp.json()["detail"]

    async def test_register_invalid_email(self, db_client: AsyncClient):
        resp = await db_client.post(
            "/auth/register", json={"email": "not-an-email", "username": "bob", "password": "pass"}
        )
        assert resp.status_code == 422


class TestLogin:
    async def test_login_success(self, db_client: AsyncClient):
        await register_user(db_client)
        resp = await login_user(db_client)
        assert resp.status_code == 200
        data = resp.json()
        assert "access_token" in data
        assert data["token_type"] == "bearer"

    async def test_login_wrong_password(self, db_client: AsyncClient):
        await register_user(db_client)
        resp = await login_user(db_client, password="wrongpassword")
        assert resp.status_code == 401

    async def test_login_unknown_email(self, db_client: AsyncClient):
        resp = await login_user(db_client, email="nobody@example.com")
        assert resp.status_code == 401


class TestMe:
    async def test_me_success(self, db_client: AsyncClient):
        await register_user(db_client)
        login_resp = await login_user(db_client)
        token = login_resp.json()["access_token"]

        resp = await db_client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 200
        data = resp.json()
        assert data["email"] == "alice@example.com"
        assert data["username"] == "alice"

    async def test_me_no_token(self, db_client: AsyncClient):
        resp = await db_client.get("/auth/me")
        assert resp.status_code == 401

    async def test_me_invalid_token(self, db_client: AsyncClient):
        resp = await db_client.get("/auth/me", headers={"Authorization": "Bearer invalidtoken"})
        assert resp.status_code == 401


class TestLogout:
    async def test_logout_success(self, db_client: AsyncClient):
        await register_user(db_client)
        login_resp = await login_user(db_client)
        token = login_resp.json()["access_token"]

        resp = await db_client.post("/auth/logout", headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 204

    async def test_logout_no_token(self, db_client: AsyncClient):
        resp = await db_client.post("/auth/logout")
        assert resp.status_code == 401

    async def test_protected_route_requires_valid_token(self, db_client: AsyncClient):
        # After logout (stateless JWT), the token itself is still technically valid until expiry.
        # Confirm that a structurally invalid token is rejected on all protected routes.
        bad_token = "this.is.invalid"
        for path, method in [
            ("/auth/me", "GET"),
            ("/auth/logout", "POST"),
            ("/games", "GET"),
        ]:
            if method == "GET":
                resp = await db_client.get(path, headers={"Authorization": f"Bearer {bad_token}"})
            else:
                resp = await db_client.post(path, headers={"Authorization": f"Bearer {bad_token}"})
            assert resp.status_code == 401, f"{method} {path} should reject invalid token"


class TestAccessControl:
    """Authorization guards: participant-only game state, host-only start, active-player-only actions."""

    async def _setup_lobby(self, client: AsyncClient) -> tuple[str, str, int]:
        """Create a lobby game; return (host_token, other_token, game_id)."""
        host_token = await register_and_login(client, "ac_host@example.com", "ac_host")
        other_token = await register_and_login(client, "ac_other@example.com", "ac_other")
        resp = await client.post(
            "/games",
            json={"name": "AC Game", "max_players": 2},
            headers=auth_headers(host_token),
        )
        assert resp.status_code == 201
        return host_token, other_token, resp.json()["id"]

    async def test_invite_join_creates_participant_without_faction(self, db_client: AsyncClient):
        """Joining via invite creates a Player record with no species/faction assigned."""
        host_token = await register_and_login(db_client, "inv_host@example.com", "inv_host")
        player_token = await register_and_login(db_client, "inv_player@example.com", "inv_player")

        game_resp = await db_client.post(
            "/games",
            json={"name": "Invite Game", "max_players": 2},
            headers=auth_headers(host_token),
        )
        game_id = game_resp.json()["id"]

        invite_resp = await db_client.post(
            f"/games/{game_id}/invite",
            json={"invitee_email": "inv_player@example.com"},
            headers=auth_headers(host_token),
        )
        invite_token = invite_resp.json()["token"]

        join_resp = await db_client.post(
            f"/games/{game_id}/join",
            json={"token": invite_token},
            headers=auth_headers(player_token),
        )
        assert join_resp.status_code == 201
        player_data = join_resp.json()
        # species/faction must be unset immediately after joining
        assert player_data.get("species") is None

    async def test_non_host_cannot_start_game(self, db_client: AsyncClient):
        """Only the host may start a game; other authenticated participants get 403."""
        host_token, other_token, game_id = await self._setup_lobby(db_client)

        # Other user joins (no invite required for open lobby)
        await db_client.post(
            f"/games/{game_id}/join",
            json={},
            headers=auth_headers(other_token),
        )

        # Non-host tries to start
        resp = await db_client.post(
            f"/games/{game_id}/start",
            headers=auth_headers(other_token),
        )
        assert resp.status_code == 403

    async def test_host_can_start_game_after_setup(self, db_client: AsyncClient):
        """Host can start a game once all players have selected a faction."""
        host_token, other_token, game_id = await self._setup_lobby(db_client)

        await db_client.post(
            f"/games/{game_id}/join",
            json={},
            headers=auth_headers(other_token),
        )
        # Both players select faction
        await db_client.post(
            f"/games/{game_id}/select-faction",
            json={"faction_id": "terran_directorate"},
            headers=auth_headers(host_token),
        )
        await db_client.post(
            f"/games/{game_id}/select-faction",
            json={"faction_id": "planta"},
            headers=auth_headers(other_token),
        )

        resp = await db_client.post(
            f"/games/{game_id}/start",
            headers=auth_headers(host_token),
        )
        assert resp.status_code == 200
        assert resp.json()["status"] == "active"

    async def test_non_participant_cannot_view_active_game(self, db_client: AsyncClient):
        """An authenticated user who is not a participant gets 403 on GET /games/{id} for active games."""
        host_token = await register_and_login(db_client, "priv_host@example.com", "priv_host")
        p2_token = await register_and_login(db_client, "priv_p2@example.com", "priv_p2")
        outsider_token = await register_and_login(db_client, "outsider@example.com", "outsider")

        game_resp = await db_client.post(
            "/games",
            json={"name": "Private Game", "max_players": 2},
            headers=auth_headers(host_token),
        )
        game_id = game_resp.json()["id"]

        # p2 joins and both select faction, then host starts
        await db_client.post(f"/games/{game_id}/join", json={}, headers=auth_headers(p2_token))
        await db_client.post(
            f"/games/{game_id}/select-faction",
            json={"faction_id": "terran_directorate"},
            headers=auth_headers(host_token),
        )
        await db_client.post(
            f"/games/{game_id}/select-faction",
            json={"faction_id": "planta"},
            headers=auth_headers(p2_token),
        )
        await db_client.post(f"/games/{game_id}/start", headers=auth_headers(host_token))

        # Outsider cannot view the active game
        resp = await db_client.get(f"/games/{game_id}", headers=auth_headers(outsider_token))
        assert resp.status_code == 403

    async def test_participant_can_view_active_game(self, db_client: AsyncClient):
        """A game participant can view an active game."""
        host_token = await register_and_login(db_client, "part_host@example.com", "part_host")
        p2_token = await register_and_login(db_client, "part_p2@example.com", "part_p2")

        game_resp = await db_client.post(
            "/games",
            json={"name": "Part Game", "max_players": 2},
            headers=auth_headers(host_token),
        )
        game_id = game_resp.json()["id"]

        await db_client.post(f"/games/{game_id}/join", json={}, headers=auth_headers(p2_token))
        await db_client.post(
            f"/games/{game_id}/select-faction",
            json={"faction_id": "terran_directorate"},
            headers=auth_headers(host_token),
        )
        await db_client.post(
            f"/games/{game_id}/select-faction",
            json={"faction_id": "planta"},
            headers=auth_headers(p2_token),
        )
        await db_client.post(f"/games/{game_id}/start", headers=auth_headers(host_token))

        # Both participants can view the game
        for token in [host_token, p2_token]:
            resp = await db_client.get(f"/games/{game_id}", headers=auth_headers(token))
            assert resp.status_code == 200

    async def test_non_participant_action_rejected(self, db_client: AsyncClient):
        """A user who is not a player in an active game cannot submit actions."""
        host_token = await register_and_login(db_client, "act_host@example.com", "act_host")
        p2_token = await register_and_login(db_client, "act_p2@example.com", "act_p2")
        outsider_token = await register_and_login(db_client, "act_out@example.com", "act_out")

        game_resp = await db_client.post(
            "/games",
            json={"name": "Action Game", "max_players": 2},
            headers=auth_headers(host_token),
        )
        game_id = game_resp.json()["id"]

        await db_client.post(f"/games/{game_id}/join", json={}, headers=auth_headers(p2_token))
        await db_client.post(
            f"/games/{game_id}/select-faction",
            json={"faction_id": "terran_directorate"},
            headers=auth_headers(host_token),
        )
        await db_client.post(
            f"/games/{game_id}/select-faction",
            json={"faction_id": "planta"},
            headers=auth_headers(p2_token),
        )
        await db_client.post(f"/games/{game_id}/start", headers=auth_headers(host_token))

        resp = await db_client.post(
            f"/games/{game_id}/action",
            json={"action_type": "pass", "payload": {}},
            headers=auth_headers(outsider_token),
        )
        assert resp.status_code == 403
