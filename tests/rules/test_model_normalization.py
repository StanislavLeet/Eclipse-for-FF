"""rules: Task 2 – model normalization tests.

Covers:
- Enum persistence for GameStatus, GamePhase, MapSize, RulesModule, ActionTokenState, Species
- New game fields: map_size, rules_modules
- New player fields: faction_id, action_token_state, traitor_token, eliminated, score_breakdown
- Player/game relationship integrity
- Nullable/non-nullable column rules
"""

import pytest
from sqlalchemy import select

from app.models.enums import (
    ActionTokenState,
    GamePhase,
    GameStatus,
    MapSize,
    RulesModule,
    Species,
)
from app.models.game import Game
from app.models.player import Player
from app.models.user import User


pytestmark = pytest.mark.rules


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


async def _make_game_and_user(db_session):
    game = Game(name="norm-test-game")
    user = User(email="norm@example.com", username="norm_user", hashed_password="pw")
    db_session.add(game)
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(game)
    await db_session.refresh(user)
    return game, user


# ---------------------------------------------------------------------------
# Enum completeness
# ---------------------------------------------------------------------------


class TestEnumCompleteness:
    def test_game_status_values(self):
        values = {s.value for s in GameStatus}
        assert values == {"lobby", "active", "finished"}

    def test_game_phase_values(self):
        """GamePhase must use rules-accurate names: action / combat / upkeep."""
        values = {p.value for p in GamePhase}
        assert values == {"action", "combat", "upkeep"}, (
            "GamePhase must NOT contain 'strategy' or 'activation'; "
            "rules-accurate names are action, combat, upkeep"
        )

    def test_map_size_values(self):
        values = {m.value for m in MapSize}
        assert values == {"small", "medium", "large"}

    def test_rules_module_values(self):
        values = {r.value for r in RulesModule}
        assert {"hyperlanes", "hyperportals"}.issubset(values)

    def test_action_token_state_values(self):
        values = {a.value for a in ActionTokenState}
        assert values == {"action", "reaction", "passed"}

    def test_species_completeness(self):
        """Species enum should cover all nine factions from the original plan."""
        assert len(Species) >= 9


# ---------------------------------------------------------------------------
# Game model – new columns
# ---------------------------------------------------------------------------


class TestGameModelNormalization:
    async def test_game_defaults_for_new_columns(self, db_session):
        game = Game(name="defaults-check")
        db_session.add(game)
        await db_session.commit()
        await db_session.refresh(game)

        assert game.map_size is None
        assert game.rules_modules is None

    async def test_game_map_size_persistence(self, db_session):
        for size in MapSize:
            game = Game(name=f"mapsize_{size.value}", map_size=size)
            db_session.add(game)
        await db_session.commit()

        result = await db_session.execute(
            select(Game).where(Game.map_size.isnot(None))
        )
        games = result.scalars().all()
        sizes = {g.map_size for g in games}
        assert MapSize.small in sizes
        assert MapSize.medium in sizes
        assert MapSize.large in sizes

    async def test_game_rules_modules_json(self, db_session):
        modules = [RulesModule.hyperlanes.value, RulesModule.hyperportals.value]
        game = Game(name="modules-game", rules_modules=modules)
        db_session.add(game)
        await db_session.commit()
        await db_session.refresh(game)

        assert game.rules_modules == modules

    async def test_game_phase_action_persists(self, db_session):
        """The rules-accurate 'action' phase value must survive a round-trip."""
        game = Game(name="phase-action-game", current_phase=GamePhase.action)
        db_session.add(game)
        await db_session.commit()
        await db_session.refresh(game)

        assert game.current_phase == GamePhase.action

    async def test_all_game_phases_persist(self, db_session):
        for phase in GamePhase:
            game = Game(name=f"phase_{phase.value}", current_phase=phase)
            db_session.add(game)
        await db_session.commit()

        result = await db_session.execute(
            select(Game).where(Game.current_phase.isnot(None))
        )
        persisted_phases = {g.current_phase for g in result.scalars().all()}
        assert persisted_phases == set(GamePhase)


# ---------------------------------------------------------------------------
# Player model – new columns
# ---------------------------------------------------------------------------


class TestPlayerModelNormalization:
    async def test_player_new_field_defaults(self, db_session):
        game, user = await _make_game_and_user(db_session)
        player = Player(game_id=game.id, user_id=user.id)
        db_session.add(player)
        await db_session.commit()
        await db_session.refresh(player)

        assert player.faction_id is None
        assert player.action_token_state is None
        assert player.traitor_token is False
        assert player.eliminated is False
        assert player.score_breakdown is None

    async def test_player_faction_id_string(self, db_session):
        game, user = await _make_game_and_user(db_session)
        player = Player(game_id=game.id, user_id=user.id, faction_id="eridani_empire")
        db_session.add(player)
        await db_session.commit()
        await db_session.refresh(player)

        assert player.faction_id == "eridani_empire"

    async def test_player_action_token_state_persistence(self, db_session):
        game, user = await _make_game_and_user(db_session)
        for i, state in enumerate(ActionTokenState):
            extra_user = User(
                email=f"ats_{i}@example.com",
                username=f"ats_user_{i}",
                hashed_password="pw",
            )
            db_session.add(extra_user)
            await db_session.commit()
            await db_session.refresh(extra_user)

            player = Player(
                game_id=game.id,
                user_id=extra_user.id,
                action_token_state=state,
            )
            db_session.add(player)
        await db_session.commit()

        result = await db_session.execute(
            select(Player)
            .where(Player.game_id == game.id)
            .where(Player.action_token_state.isnot(None))
        )
        states = {p.action_token_state for p in result.scalars().all()}
        assert states == set(ActionTokenState)

    async def test_player_traitor_token_boolean(self, db_session):
        game, user = await _make_game_and_user(db_session)
        player = Player(game_id=game.id, user_id=user.id, traitor_token=True)
        db_session.add(player)
        await db_session.commit()
        await db_session.refresh(player)

        assert player.traitor_token is True

    async def test_player_eliminated_boolean(self, db_session):
        game, user = await _make_game_and_user(db_session)
        player = Player(game_id=game.id, user_id=user.id, eliminated=True)
        db_session.add(player)
        await db_session.commit()
        await db_session.refresh(player)

        assert player.eliminated is True

    async def test_player_score_breakdown_json(self, db_session):
        game, user = await _make_game_and_user(db_session)
        breakdown = {
            "sector_vp": 4,
            "reputation_tiles": 3,
            "discovery_tiles": 1,
            "monoliths": 0,
            "technology_track": 2,
            "faction_bonus": 0,
            "traitor_penalty": 0,
        }
        player = Player(game_id=game.id, user_id=user.id, score_breakdown=breakdown)
        db_session.add(player)
        await db_session.commit()
        await db_session.refresh(player)

        assert player.score_breakdown == breakdown

    async def test_player_relationship_integrity(self, db_session):
        """Player must belong to an existing game and user."""
        game, user = await _make_game_and_user(db_session)
        player = Player(game_id=game.id, user_id=user.id, faction_id="human_1")
        db_session.add(player)
        await db_session.commit()

        result = await db_session.execute(
            select(Player).where(Player.game_id == game.id)
        )
        fetched = result.scalar_one()
        assert fetched.user_id == user.id
        assert fetched.faction_id == "human_1"

    async def test_player_non_nullable_defaults(self, db_session):
        """Non-nullable boolean fields must have explicit False defaults."""
        game, user = await _make_game_and_user(db_session)
        player = Player(game_id=game.id, user_id=user.id)
        db_session.add(player)
        await db_session.commit()
        await db_session.refresh(player)

        assert player.has_passed is False
        assert player.is_active_turn is False
        assert player.traitor_token is False
        assert player.eliminated is False
        assert player.vp_count == 0
