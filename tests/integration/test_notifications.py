"""Integration tests for email notifications — diplomacy events, turn/start/end."""

from unittest.mock import AsyncMock, patch

from app.models.game import Game, GamePhase, GameStatus
from app.models.player import Player, Species
from app.models.user import User
from app.services.notification_service import (
    notify_diplomacy_broken,
    notify_diplomacy_proposed,
    notify_game_ended,
    notify_game_started,
    notify_turn_change,
)


# ---------------------------------------------------------------------------
# Shared fixture helpers
# ---------------------------------------------------------------------------


async def _make_user(db, email: str, username: str) -> User:
    user = User(email=email, username=username, hashed_password="x")
    db.add(user)
    await db.flush()
    return user


async def _make_game(db, host_user_id: int, name: str = "Test Game") -> Game:
    game = Game(
        name=name,
        status=GameStatus.active,
        current_round=2,
        current_phase=GamePhase.action,
        max_players=2,
        host_user_id=host_user_id,
    )
    db.add(game)
    await db.flush()
    return game


async def _make_player(db, game_id: int, user_id: int, turn_order: int = 0) -> Player:
    player = Player(
        game_id=game_id,
        user_id=user_id,
        turn_order=turn_order,
        species=Species.human,
    )
    db.add(player)
    await db.flush()
    return player


# ---------------------------------------------------------------------------
# notify_turn_change
# ---------------------------------------------------------------------------


class TestNotifyTurnChange:
    async def test_sends_email_to_next_player(self, db_session):
        user = await _make_user(db_session, "turn@example.com", "turnuser")
        game = await _make_game(db_session, host_user_id=user.id)
        player = await _make_player(db_session, game.id, user.id)

        with patch(
            "app.services.notification_service.send_email",
            new_callable=AsyncMock,
        ) as mock_send:
            await notify_turn_change(db_session, game, player)

        assert mock_send.call_count == 1
        assert mock_send.call_args.args[0] == "turn@example.com"

    async def test_subject_mentions_game_name(self, db_session):
        user = await _make_user(db_session, "turnsubj@example.com", "turnsubjuser")
        game = await _make_game(db_session, host_user_id=user.id, name="Galaxy Battle")
        player = await _make_player(db_session, game.id, user.id)

        with patch(
            "app.services.notification_service.send_email",
            new_callable=AsyncMock,
        ) as mock_send:
            await notify_turn_change(db_session, game, player)

        subject = mock_send.call_args.args[1]
        assert "Galaxy Battle" in subject

    async def test_body_contains_game_link(self, db_session):
        user = await _make_user(db_session, "turnlink@example.com", "turnlinkuser")
        game = await _make_game(db_session, host_user_id=user.id)
        player = await _make_player(db_session, game.id, user.id)

        with patch(
            "app.services.notification_service.send_email",
            new_callable=AsyncMock,
        ) as mock_send:
            await notify_turn_change(db_session, game, player)

        body = mock_send.call_args.args[2]
        assert f"/games/{game.id}" in body

    async def test_body_contains_round_and_phase(self, db_session):
        user = await _make_user(db_session, "turnphase@example.com", "turnphaseuser")
        game = await _make_game(db_session, host_user_id=user.id)
        player = await _make_player(db_session, game.id, user.id)

        with patch(
            "app.services.notification_service.send_email",
            new_callable=AsyncMock,
        ) as mock_send:
            await notify_turn_change(db_session, game, player)

        body = mock_send.call_args.args[2]
        assert "Round: 2" in body  # current_round
        assert "Phase: action" in body  # current_phase

    async def test_skips_when_no_email_found(self, db_session):
        user = await _make_user(db_session, "turnno@example.com", "turnnouser")
        game = await _make_game(db_session, host_user_id=user.id)
        # player with a non-existent user_id
        player = Player(game_id=game.id, user_id=99999, turn_order=0, species=Species.human)
        db_session.add(player)
        await db_session.flush()

        with patch(
            "app.services.notification_service.send_email",
            new_callable=AsyncMock,
        ) as mock_send:
            await notify_turn_change(db_session, game, player)

        assert mock_send.call_count == 0

    async def test_body_uses_rules_accurate_combat_phase_name(self, db_session):
        """Phase name 'combat' (not legacy names like 'battle') appears in email."""
        user = await _make_user(db_session, "turncombat@example.com", "turncombatuser")
        game = Game(
            name="Combat Game",
            status=GameStatus.active,
            current_round=3,
            current_phase=GamePhase.combat,
            max_players=2,
            host_user_id=user.id,
        )
        db_session.add(game)
        await db_session.flush()
        player = await _make_player(db_session, game.id, user.id)

        with patch(
            "app.services.notification_service.send_email",
            new_callable=AsyncMock,
        ) as mock_send:
            await notify_turn_change(db_session, game, player)

        body = mock_send.call_args.args[2]
        assert "combat" in body

    async def test_body_uses_rules_accurate_upkeep_phase_name(self, db_session):
        """Phase name 'upkeep' (not legacy names like 'income') appears in email."""
        user = await _make_user(db_session, "turnupkeep@example.com", "turnupkeepuser")
        game = Game(
            name="Upkeep Game",
            status=GameStatus.active,
            current_round=3,
            current_phase=GamePhase.upkeep,
            max_players=2,
            host_user_id=user.id,
        )
        db_session.add(game)
        await db_session.flush()
        player = await _make_player(db_session, game.id, user.id)

        with patch(
            "app.services.notification_service.send_email",
            new_callable=AsyncMock,
        ) as mock_send:
            await notify_turn_change(db_session, game, player)

        body = mock_send.call_args.args[2]
        assert "upkeep" in body

    async def test_body_uses_action_phase_when_phase_unset(self, db_session):
        """Fallback phase label is 'action' (not legacy 'activation')."""
        user = await _make_user(db_session, "turnfallback@example.com", "turnfallbackuser")
        game = Game(
            name="Fallback Game",
            status=GameStatus.active,
            current_round=1,
            current_phase=None,
            max_players=2,
            host_user_id=user.id,
        )
        db_session.add(game)
        await db_session.flush()
        player = await _make_player(db_session, game.id, user.id)

        with patch(
            "app.services.notification_service.send_email",
            new_callable=AsyncMock,
        ) as mock_send:
            await notify_turn_change(db_session, game, player)

        body = mock_send.call_args.args[2]
        assert "activation" not in body
        assert "action" in body


# ---------------------------------------------------------------------------
# notify_game_started
# ---------------------------------------------------------------------------


class TestNotifyGameStarted:
    async def test_sends_to_all_players(self, db_session):
        u1 = await _make_user(db_session, "start1@example.com", "startuser1")
        u2 = await _make_user(db_session, "start2@example.com", "startuser2")
        game = await _make_game(db_session, host_user_id=u1.id)
        p1 = await _make_player(db_session, game.id, u1.id, turn_order=0)
        p2 = await _make_player(db_session, game.id, u2.id, turn_order=1)

        with patch(
            "app.services.notification_service.send_email",
            new_callable=AsyncMock,
        ) as mock_send:
            await notify_game_started(db_session, game, [p1, p2])

        assert mock_send.call_count == 2
        tos = {c.args[0] for c in mock_send.call_args_list}
        assert "start1@example.com" in tos
        assert "start2@example.com" in tos

    async def test_body_contains_species(self, db_session):
        user = await _make_user(db_session, "startsp@example.com", "startspuser")
        game = await _make_game(db_session, host_user_id=user.id)
        player = await _make_player(db_session, game.id, user.id)
        player.faction_id = "human"
        await db_session.flush()

        with patch(
            "app.services.notification_service.send_email",
            new_callable=AsyncMock,
        ) as mock_send:
            await notify_game_started(db_session, game, [player])

        body = mock_send.call_args.args[2]
        assert "human" in body.lower()


# ---------------------------------------------------------------------------
# notify_game_ended
# ---------------------------------------------------------------------------


class TestNotifyGameEnded:
    async def test_sends_to_all_players(self, db_session):
        u1 = await _make_user(db_session, "end1@example.com", "enduser1")
        u2 = await _make_user(db_session, "end2@example.com", "enduser2")
        game = Game(
            name="End Game",
            status=GameStatus.finished,
            current_round=8,
            current_phase=GamePhase.upkeep,
            max_players=2,
            host_user_id=u1.id,
        )
        db_session.add(game)
        await db_session.flush()
        p1 = Player(game_id=game.id, user_id=u1.id, turn_order=0, vp_count=15, species=Species.human)
        p2 = Player(game_id=game.id, user_id=u2.id, turn_order=1, vp_count=10, species=Species.planta)
        db_session.add_all([p1, p2])
        await db_session.flush()

        with patch(
            "app.services.notification_service.send_email",
            new_callable=AsyncMock,
        ) as mock_send:
            await notify_game_ended(db_session, game, [p1, p2], winner=p1)

        assert mock_send.call_count == 2
        tos = {c.args[0] for c in mock_send.call_args_list}
        assert "end1@example.com" in tos
        assert "end2@example.com" in tos

    async def test_body_mentions_winner_vp(self, db_session):
        user = await _make_user(db_session, "endvp@example.com", "endvpuser")
        game = Game(
            name="VP Game",
            status=GameStatus.finished,
            current_round=8,
            current_phase=GamePhase.upkeep,
            max_players=2,
            host_user_id=user.id,
        )
        db_session.add(game)
        await db_session.flush()
        player = Player(game_id=game.id, user_id=user.id, turn_order=0, vp_count=25, species=Species.human)
        db_session.add(player)
        await db_session.flush()

        with patch(
            "app.services.notification_service.send_email",
            new_callable=AsyncMock,
        ) as mock_send:
            await notify_game_ended(db_session, game, [player], winner=player)

        body = mock_send.call_args.args[2]
        assert "25 VP" in body


# ---------------------------------------------------------------------------
# notify_diplomacy_proposed
# ---------------------------------------------------------------------------


class TestNotifyDiplomacyProposed:
    async def test_sends_to_target_player(self, db_session):
        u_proposer = await _make_user(db_session, "prop@example.com", "propuser")
        u_target = await _make_user(db_session, "target@example.com", "targetuser")
        game = await _make_game(db_session, host_user_id=u_proposer.id, name="Diplo Game")
        proposer = await _make_player(db_session, game.id, u_proposer.id, turn_order=0)
        target = await _make_player(db_session, game.id, u_target.id, turn_order=1)

        with patch(
            "app.services.notification_service.send_email",
            new_callable=AsyncMock,
        ) as mock_send:
            await notify_diplomacy_proposed(db_session, game, proposer, target)

        assert mock_send.call_count == 1
        assert mock_send.call_args.args[0] == "target@example.com"

    async def test_does_not_send_to_proposer(self, db_session):
        u_proposer = await _make_user(db_session, "prop2@example.com", "propuser2")
        u_target = await _make_user(db_session, "target2@example.com", "targetuser2")
        game = await _make_game(db_session, host_user_id=u_proposer.id)
        proposer = await _make_player(db_session, game.id, u_proposer.id, turn_order=0)
        target = await _make_player(db_session, game.id, u_target.id, turn_order=1)

        with patch(
            "app.services.notification_service.send_email",
            new_callable=AsyncMock,
        ) as mock_send:
            await notify_diplomacy_proposed(db_session, game, proposer, target)

        called_tos = [c.args[0] for c in mock_send.call_args_list]
        assert "prop2@example.com" not in called_tos

    async def test_subject_mentions_diplomacy(self, db_session):
        u1 = await _make_user(db_session, "dipsubj1@example.com", "dipsubjuser1")
        u2 = await _make_user(db_session, "dipsubj2@example.com", "dipsubjuser2")
        game = await _make_game(db_session, host_user_id=u1.id, name="My Game")
        p1 = await _make_player(db_session, game.id, u1.id, turn_order=0)
        p2 = await _make_player(db_session, game.id, u2.id, turn_order=1)

        with patch(
            "app.services.notification_service.send_email",
            new_callable=AsyncMock,
        ) as mock_send:
            await notify_diplomacy_proposed(db_session, game, p1, p2)

        subject = mock_send.call_args.args[1]
        assert "Diplomacy" in subject or "diplomacy" in subject.lower()
        assert "My Game" in subject

    async def test_body_contains_proposer_id_and_game_link(self, db_session):
        u1 = await _make_user(db_session, "dipbody1@example.com", "dipbodyuser1")
        u2 = await _make_user(db_session, "dipbody2@example.com", "dipbodyuser2")
        game = await _make_game(db_session, host_user_id=u1.id)
        p1 = await _make_player(db_session, game.id, u1.id, turn_order=0)
        p2 = await _make_player(db_session, game.id, u2.id, turn_order=1)

        with patch(
            "app.services.notification_service.send_email",
            new_callable=AsyncMock,
        ) as mock_send:
            await notify_diplomacy_proposed(db_session, game, p1, p2)

        body = mock_send.call_args.args[2]
        assert str(p1.id) in body
        assert f"/games/{game.id}" in body

    async def test_skips_when_target_has_no_email(self, db_session):
        u1 = await _make_user(db_session, "dipnoemail@example.com", "dipnoemailuser")
        game = await _make_game(db_session, host_user_id=u1.id)
        proposer = await _make_player(db_session, game.id, u1.id, turn_order=0)
        # target player with a non-existent user_id
        target = Player(game_id=game.id, user_id=99998, turn_order=1, species=Species.planta)
        db_session.add(target)
        await db_session.flush()

        with patch(
            "app.services.notification_service.send_email",
            new_callable=AsyncMock,
        ) as mock_send:
            await notify_diplomacy_proposed(db_session, game, proposer, target)

        assert mock_send.call_count == 0


# ---------------------------------------------------------------------------
# notify_diplomacy_broken
# ---------------------------------------------------------------------------


class TestNotifyDiplomacyBroken:
    async def test_sends_to_other_player(self, db_session):
        u_breaker = await _make_user(db_session, "breaker@example.com", "breakeruser")
        u_other = await _make_user(db_session, "other@example.com", "otheruser")
        game = await _make_game(db_session, host_user_id=u_breaker.id)
        breaker = await _make_player(db_session, game.id, u_breaker.id, turn_order=0)
        other = await _make_player(db_session, game.id, u_other.id, turn_order=1)

        with patch(
            "app.services.notification_service.send_email",
            new_callable=AsyncMock,
        ) as mock_send:
            await notify_diplomacy_broken(db_session, game, breaker, other)

        assert mock_send.call_count == 1
        assert mock_send.call_args.args[0] == "other@example.com"

    async def test_does_not_send_to_breaker(self, db_session):
        u_breaker = await _make_user(db_session, "breaker2@example.com", "breakeruser2")
        u_other = await _make_user(db_session, "other2@example.com", "otheruser2")
        game = await _make_game(db_session, host_user_id=u_breaker.id)
        breaker = await _make_player(db_session, game.id, u_breaker.id, turn_order=0)
        other = await _make_player(db_session, game.id, u_other.id, turn_order=1)

        with patch(
            "app.services.notification_service.send_email",
            new_callable=AsyncMock,
        ) as mock_send:
            await notify_diplomacy_broken(db_session, game, breaker, other)

        called_tos = [c.args[0] for c in mock_send.call_args_list]
        assert "breaker2@example.com" not in called_tos

    async def test_subject_mentions_broken(self, db_session):
        u1 = await _make_user(db_session, "brksubj1@example.com", "brksubjuser1")
        u2 = await _make_user(db_session, "brksubj2@example.com", "brksubjuser2")
        game = await _make_game(db_session, host_user_id=u1.id, name="Traitor Game")
        p1 = await _make_player(db_session, game.id, u1.id, turn_order=0)
        p2 = await _make_player(db_session, game.id, u2.id, turn_order=1)

        with patch(
            "app.services.notification_service.send_email",
            new_callable=AsyncMock,
        ) as mock_send:
            await notify_diplomacy_broken(db_session, game, p1, p2)

        subject = mock_send.call_args.args[1]
        assert "broken" in subject.lower() or "Broken" in subject
        assert "Traitor Game" in subject

    async def test_body_contains_breaker_id_and_game_link(self, db_session):
        u1 = await _make_user(db_session, "brkbody1@example.com", "brkbodyuser1")
        u2 = await _make_user(db_session, "brkbody2@example.com", "brkbodyuser2")
        game = await _make_game(db_session, host_user_id=u1.id)
        p1 = await _make_player(db_session, game.id, u1.id, turn_order=0)
        p2 = await _make_player(db_session, game.id, u2.id, turn_order=1)

        with patch(
            "app.services.notification_service.send_email",
            new_callable=AsyncMock,
        ) as mock_send:
            await notify_diplomacy_broken(db_session, game, p1, p2)

        body = mock_send.call_args.args[2]
        assert str(p1.id) in body
        assert f"/games/{game.id}" in body

    async def test_skips_when_other_has_no_email(self, db_session):
        u1 = await _make_user(db_session, "brknoemail@example.com", "brknouser")
        game = await _make_game(db_session, host_user_id=u1.id)
        breaker = await _make_player(db_session, game.id, u1.id, turn_order=0)
        other = Player(game_id=game.id, user_id=99997, turn_order=1, species=Species.planta)
        db_session.add(other)
        await db_session.flush()

        with patch(
            "app.services.notification_service.send_email",
            new_callable=AsyncMock,
        ) as mock_send:
            await notify_diplomacy_broken(db_session, game, breaker, other)

        assert mock_send.call_count == 0
