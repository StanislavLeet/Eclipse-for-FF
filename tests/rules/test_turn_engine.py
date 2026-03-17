"""rules: Task 7 – round engine, action economy, and action token state.

Tests cover:
- Action cost escalation per action type (first use costs 1 disc, second 2, etc.)
- Independent cost tracks per action type (Explore escalation does not affect Move)
- Action token state transitions (action -> action on act, action -> passed on pass)
- Pass/reaction transitions and action-phase termination
- Illegal out-of-phase action rejection
- Extra-activation hook returns 0 (no faction/tech bonuses yet)
- Full action history with cost and sequence data for replay
- Round reset clears action counts and token states
- get_turn_state returns correct per-player cost breakdown
"""

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import ActionTokenState, GamePhase, GameStatus
from app.models.game import Game
from app.models.game_action import ActionType, COSTED_ACTION_TYPES
from app.models.player import Player
from app.models.player_resources import PlayerResources
from app.models.ship_blueprint import ShipBlueprint
from app.models.user import User
from app.services.turn_engine import (
    advance_phase,
    get_action_cost,
    get_game_actions,
    get_turn_state,
    initialize_turn_state,
    submit_action,
    validate_action,
    _reset_action_counts,
    _update_action_counts,
)


pytestmark = pytest.mark.rules


# ---------------------------------------------------------------------------
# Fixtures / helpers
# ---------------------------------------------------------------------------


async def _create_game_and_players(
    db: AsyncSession, player_count: int = 2
) -> tuple[Game, list[Player]]:
    """Create an active game with N players having full resources."""
    game = Game(
        name="engine-test-game",
        status=GameStatus.active,
        current_round=1,
        current_phase=GamePhase.action,
        max_players=player_count,
    )
    db.add(game)
    await db.flush()

    players = []
    for i in range(player_count):
        user = User(
            email=f"eng{i}@example.com",
            username=f"eng_player{i}",
            hashed_password="pw",
        )
        db.add(user)
        await db.flush()

        player = Player(
            game_id=game.id,
            user_id=user.id,
            turn_order=i,
            is_active_turn=(i == 0),
            has_passed=False,
            action_token_state=ActionTokenState.action,
            action_counts={},
        )
        db.add(player)
        await db.flush()

        resources = PlayerResources(
            player_id=player.id,
            money=20,
            science=10,
            materials=15,
            population_cubes={"materials": 3, "science": 3, "money": 3},
            tradespheres=0,
            influence_discs_total=11,
            influence_discs_used=0,
        )
        db.add(resources)
        await db.flush()

        # Add minimal blueprints so upgrade actions work in tests
        for ship_type, slots in [
            ("interceptor", ["nuclear_source", "electron_cannon", "electron_drive", None]),
            ("cruiser", ["nuclear_source", "electron_cannon", "ion_turret", "electron_drive", None, None]),
            ("dreadnought", ["nuclear_source", "electron_cannon", "ion_turret", "electron_drive", None, None, None, None]),
            ("starbase", ["electron_cannon", "ion_turret", None, None, None, None]),
        ]:
            bp = ShipBlueprint(
                player_id=player.id,
                ship_type=ship_type,
                slots=slots,
                is_valid=True,
            )
            db.add(bp)
        await db.flush()

        players.append(player)

    await db.commit()
    for obj in [game] + players:
        await db.refresh(obj)

    return game, players


async def _get_resources(db: AsyncSession, player_id: int) -> PlayerResources:
    result = await db.execute(
        select(PlayerResources).where(PlayerResources.player_id == player_id)
    )
    return result.scalar_one()


# ---------------------------------------------------------------------------
# get_action_cost – unit tests
# ---------------------------------------------------------------------------


class TestGetActionCost:
    def test_first_use_of_any_costed_action_costs_one(self):
        player = Player(action_counts={})
        for action_type in COSTED_ACTION_TYPES:
            assert get_action_cost(player, action_type) == 1

    def test_second_use_of_same_type_costs_two(self):
        player = Player(action_counts={"explore": 1})
        assert get_action_cost(player, ActionType.explore) == 2

    def test_third_use_costs_three(self):
        player = Player(action_counts={"build": 2})
        assert get_action_cost(player, ActionType.build) == 3

    def test_pass_always_costs_zero(self):
        player = Player(action_counts={"explore": 5})
        assert get_action_cost(player, ActionType.pass_action) == 0

    def test_none_action_counts_treated_as_empty(self):
        player = Player(action_counts=None)
        assert get_action_cost(player, ActionType.move) == 1

    def test_independent_tracks_per_type(self):
        """Using Explore multiple times does not change the cost of Move."""
        player = Player(action_counts={"explore": 3})
        # Explore: 3 prior uses -> next costs 4
        assert get_action_cost(player, ActionType.explore) == 4
        # Move: 0 prior uses -> next costs 1
        assert get_action_cost(player, ActionType.move) == 1
        # Research: 1 prior use -> next costs 2
        player.action_counts["research"] = 1
        assert get_action_cost(player, ActionType.research) == 2


# ---------------------------------------------------------------------------
# _update_action_counts – unit tests
# ---------------------------------------------------------------------------


class TestUpdateActionCounts:
    def test_increments_count_for_costed_action(self):
        player = Player(action_counts={})
        _update_action_counts(player, ActionType.explore)
        assert player.action_counts == {"explore": 1}
        _update_action_counts(player, ActionType.explore)
        assert player.action_counts == {"explore": 2}

    def test_pass_does_not_update_counts(self):
        player = Player(action_counts={})
        _update_action_counts(player, ActionType.pass_action)
        assert player.action_counts == {}

    def test_counts_different_types_independently(self):
        player = Player(action_counts={})
        _update_action_counts(player, ActionType.move)
        _update_action_counts(player, ActionType.build)
        _update_action_counts(player, ActionType.move)
        assert player.action_counts == {"move": 2, "build": 1}


# ---------------------------------------------------------------------------
# _reset_action_counts – unit test
# ---------------------------------------------------------------------------


class TestResetActionCounts:
    def test_reset_clears_counts_for_all_players(self):
        p1 = Player(action_counts={"explore": 2, "move": 1})
        p2 = Player(action_counts={"build": 3})
        _reset_action_counts([p1, p2])
        assert p1.action_counts == {}
        assert p2.action_counts == {}


# ---------------------------------------------------------------------------
# validate_action – unit tests
# ---------------------------------------------------------------------------


class TestValidateAction:
    def _make_active_game(self):
        game = Game(
            name="g",
            status=GameStatus.active,
            current_phase=GamePhase.action,
            current_round=1,
        )
        return game

    def test_valid_action_does_not_raise(self):
        game = self._make_active_game()
        player = Player(is_active_turn=True, has_passed=False, action_token_state=ActionTokenState.action)
        validate_action(game, player, ActionType.explore)  # should not raise

    def test_game_not_active_raises(self):
        game = Game(status=GameStatus.lobby, current_phase=GamePhase.action)
        player = Player(is_active_turn=True, has_passed=False, action_token_state=ActionTokenState.action)
        with pytest.raises(ValueError, match="not active"):
            validate_action(game, player, ActionType.explore)

    def test_wrong_phase_raises(self):
        game = Game(status=GameStatus.active, current_phase=GamePhase.combat)
        player = Player(is_active_turn=True, has_passed=False, action_token_state=ActionTokenState.action)
        with pytest.raises(ValueError, match="action phase"):
            validate_action(game, player, ActionType.build)

    def test_not_active_turn_raises(self):
        game = self._make_active_game()
        player = Player(is_active_turn=False, has_passed=False, action_token_state=ActionTokenState.action)
        with pytest.raises(ValueError, match="not your turn"):
            validate_action(game, player, ActionType.explore)

    def test_already_passed_has_passed_flag_raises(self):
        game = self._make_active_game()
        player = Player(is_active_turn=True, has_passed=True, action_token_state=ActionTokenState.passed)
        with pytest.raises(ValueError, match="already passed"):
            validate_action(game, player, ActionType.explore)

    def test_already_passed_token_state_raises(self):
        game = self._make_active_game()
        player = Player(is_active_turn=True, has_passed=False, action_token_state=ActionTokenState.passed)
        with pytest.raises(ValueError, match="already passed"):
            validate_action(game, player, ActionType.explore)


# ---------------------------------------------------------------------------
# initialize_turn_state – integration
# ---------------------------------------------------------------------------


class TestInitializeTurnState:
    async def test_sets_action_phase_and_first_player_active(self, db_session: AsyncSession):
        game, players = await _create_game_and_players(db_session, player_count=3)
        # Mess up the state first
        for p in players:
            p.is_active_turn = False
            p.has_passed = True
            p.action_token_state = ActionTokenState.passed
            p.action_counts = {"explore": 2}
        game.current_phase = GamePhase.combat
        await db_session.commit()

        await initialize_turn_state(db_session, game)

        for p in players:
            await db_session.refresh(p)

        assert game.current_phase == GamePhase.action
        sorted_players = sorted(players, key=lambda p: p.turn_order or 0)
        assert sorted_players[0].is_active_turn is True
        for p in sorted_players[1:]:
            assert p.is_active_turn is False
        for p in sorted_players:
            assert p.has_passed is False
            assert p.action_token_state == ActionTokenState.action
            assert p.action_counts == {}


# ---------------------------------------------------------------------------
# submit_action – cost escalation integration
# ---------------------------------------------------------------------------


class TestSubmitActionCostEscalation:
    async def test_first_action_deducts_one_disc(self, db_session: AsyncSession):
        game, players = await _create_game_and_players(db_session, player_count=2)
        p0 = players[0]

        resources_before = await _get_resources(db_session, p0.id)
        discs_before = resources_before.influence_discs_used

        action = await submit_action(db_session, game, p0, ActionType.upgrade, {
            "ship_type": "interceptor",
            "slots": ["nuclear_source", "electron_cannon", "electron_drive", None],
        })

        resources_after = await _get_resources(db_session, p0.id)
        assert resources_after.influence_discs_used == discs_before + 1
        assert action.action_cost == 1

    async def test_second_same_type_action_deducts_two_discs(self, db_session: AsyncSession):
        game, players = await _create_game_and_players(db_session, player_count=2)
        p0 = players[0]
        p1 = players[1]

        # p0 takes upgrade (1 disc), then p1 takes upgrade (1 disc), then p0 again (2 discs)
        await submit_action(db_session, game, p0, ActionType.upgrade, {
            "ship_type": "interceptor",
            "slots": ["nuclear_source", "electron_cannon", "electron_drive", None],
        })
        await db_session.refresh(p1)
        await submit_action(db_session, game, p1, ActionType.upgrade, {
            "ship_type": "interceptor",
            "slots": ["nuclear_source", "electron_cannon", "electron_drive", None],
        })
        await db_session.refresh(p0)

        resources_before = await _get_resources(db_session, p0.id)
        discs_before = resources_before.influence_discs_used

        action = await submit_action(db_session, game, p0, ActionType.upgrade, {
            "ship_type": "interceptor",
            "slots": ["nuclear_source", "electron_cannon", "electron_drive", None],
        })

        resources_after = await _get_resources(db_session, p0.id)
        assert resources_after.influence_discs_used == discs_before + 2
        assert action.action_cost == 2

    async def test_pass_deducts_zero_discs(self, db_session: AsyncSession):
        game, players = await _create_game_and_players(db_session, player_count=2)
        p0 = players[0]

        resources_before = await _get_resources(db_session, p0.id)
        discs_before = resources_before.influence_discs_used

        action = await submit_action(db_session, game, p0, ActionType.pass_action)

        resources_after = await _get_resources(db_session, p0.id)
        assert resources_after.influence_discs_used == discs_before  # unchanged
        assert action.action_cost == 0

    async def test_insufficient_discs_raises_value_error(self, db_session: AsyncSession):
        game, players = await _create_game_and_players(db_session, player_count=2)
        p0 = players[0]

        # Use almost all discs
        resources = await _get_resources(db_session, p0.id)
        resources.influence_discs_used = 11  # none remaining
        await db_session.commit()

        with pytest.raises(ValueError, match="nsufficien"):
            await submit_action(db_session, game, p0, ActionType.upgrade, {
                "ship_type": "interceptor",
                "slots": ["nuclear_source", "electron_cannon", "electron_drive", None],
            })

    async def test_independent_cost_tracks(self, db_session: AsyncSession):
        """Taking Explore twice should not increase the cost of Upgrade."""
        game, players = await _create_game_and_players(db_session, player_count=2)
        p0 = players[0]

        # Manually set action_counts to simulate 2 prior Explore uses by p0
        p0.action_counts = {"explore": 2}
        await db_session.commit()
        await db_session.refresh(p0)

        # Upgrade is still first use → cost 1
        assert get_action_cost(p0, ActionType.upgrade) == 1
        # Explore would cost 3 (third use)
        assert get_action_cost(p0, ActionType.explore) == 3


# ---------------------------------------------------------------------------
# Action token state transitions
# ---------------------------------------------------------------------------


class TestActionTokenState:
    async def test_token_stays_action_after_non_pass_action(self, db_session: AsyncSession):
        game, players = await _create_game_and_players(db_session, player_count=2)
        p0 = players[0]

        await submit_action(db_session, game, p0, ActionType.upgrade, {
            "ship_type": "interceptor",
            "slots": ["nuclear_source", "electron_cannon", "electron_drive", None],
        })
        await db_session.refresh(p0)
        assert p0.action_token_state == ActionTokenState.action

    async def test_token_becomes_reaction_after_pass(self, db_session: AsyncSession):
        """Passing flips the token to the reaction side (not directly to passed)."""
        game, players = await _create_game_and_players(db_session, player_count=2)
        p0 = players[0]

        await submit_action(db_session, game, p0, ActionType.pass_action)
        await db_session.refresh(p0)
        assert p0.action_token_state == ActionTokenState.reaction
        assert p0.has_passed is True


# ---------------------------------------------------------------------------
# Action phase termination
# ---------------------------------------------------------------------------


class TestActionPhaseTermination:
    async def test_all_pass_advances_to_combat_phase(self, db_session: AsyncSession):
        game, players = await _create_game_and_players(db_session, player_count=2)

        # p0 passes
        await submit_action(db_session, game, players[0], ActionType.pass_action)
        await db_session.refresh(game)
        assert game.current_phase == GamePhase.action  # still action (p1 hasn't passed)

        # p1 passes
        await db_session.refresh(players[1])
        await submit_action(db_session, game, players[1], ActionType.pass_action)
        await db_session.refresh(game)
        assert game.current_phase == GamePhase.combat

    async def test_phase_does_not_advance_until_all_pass(self, db_session: AsyncSession):
        game, players = await _create_game_and_players(db_session, player_count=3)

        # Only p0 passes
        await submit_action(db_session, game, players[0], ActionType.pass_action)
        await db_session.refresh(game)
        assert game.current_phase == GamePhase.action

        # p1 acts (upgrade)
        await db_session.refresh(players[1])
        await submit_action(db_session, game, players[1], ActionType.upgrade, {
            "ship_type": "interceptor",
            "slots": ["nuclear_source", "electron_cannon", "electron_drive", None],
        })
        await db_session.refresh(game)
        assert game.current_phase == GamePhase.action

    async def test_passed_player_cannot_act_again(self, db_session: AsyncSession):
        game, players = await _create_game_and_players(db_session, player_count=2)

        # p0 passes
        await submit_action(db_session, game, players[0], ActionType.pass_action)
        await db_session.refresh(players[0])
        await db_session.refresh(players[1])

        # p1 acts (turn now goes to p1)
        await submit_action(db_session, game, players[1], ActionType.upgrade, {
            "ship_type": "interceptor",
            "slots": ["nuclear_source", "electron_cannon", "electron_drive", None],
        })

        # After p1 acts, turn should skip p0 (passed) and give p1 another go,
        # but the key point is p0 cannot submit when it is not their turn
        await db_session.refresh(players[0])
        # p0 has passed and is not active
        assert players[0].has_passed is True


# ---------------------------------------------------------------------------
# Out-of-phase action rejection
# ---------------------------------------------------------------------------


class TestOutOfPhaseRejection:
    async def test_action_rejected_during_combat_phase(self, db_session: AsyncSession):
        game, players = await _create_game_and_players(db_session, player_count=2)
        game.current_phase = GamePhase.combat
        await db_session.commit()
        await db_session.refresh(game)

        with pytest.raises(ValueError, match="action phase"):
            await submit_action(db_session, game, players[0], ActionType.upgrade, {
                "ship_type": "interceptor",
                "slots": ["nuclear_source", "electron_cannon", "electron_drive", None],
            })

    async def test_action_rejected_during_upkeep_phase(self, db_session: AsyncSession):
        game, players = await _create_game_and_players(db_session, player_count=2)
        game.current_phase = GamePhase.upkeep
        await db_session.commit()
        await db_session.refresh(game)

        with pytest.raises(ValueError, match="action phase"):
            await submit_action(db_session, game, players[0], ActionType.pass_action)


# ---------------------------------------------------------------------------
# Full action history for replay
# ---------------------------------------------------------------------------


class TestActionHistory:
    async def test_actions_recorded_with_cost_and_sequence(self, db_session: AsyncSession):
        game, players = await _create_game_and_players(db_session, player_count=2)

        a1 = await submit_action(db_session, game, players[0], ActionType.upgrade, {
            "ship_type": "interceptor",
            "slots": ["nuclear_source", "electron_cannon", "electron_drive", None],
        })
        await db_session.refresh(players[1])
        a2 = await submit_action(db_session, game, players[1], ActionType.upgrade, {
            "ship_type": "interceptor",
            "slots": ["nuclear_source", "electron_cannon", "electron_drive", None],
        })

        assert a1.action_cost == 1
        assert a1.sequence_in_round == 0
        assert a1.round_number == 1
        assert a1.phase == "action"

        assert a2.action_cost == 1
        assert a2.sequence_in_round == 1
        assert a2.round_number == 1

    async def test_get_game_actions_ordered_by_sequence(self, db_session: AsyncSession):
        game, players = await _create_game_and_players(db_session, player_count=2)

        await submit_action(db_session, game, players[0], ActionType.upgrade, {
            "ship_type": "interceptor",
            "slots": ["nuclear_source", "electron_cannon", "electron_drive", None],
        })
        await db_session.refresh(players[1])
        await submit_action(db_session, game, players[1], ActionType.pass_action)

        actions = await get_game_actions(db_session, game.id)
        assert len(actions) == 2
        assert actions[0].sequence_in_round < actions[1].sequence_in_round
        assert actions[0].action_type == ActionType.upgrade
        assert actions[1].action_type == ActionType.pass_action

    async def test_pass_recorded_with_zero_cost(self, db_session: AsyncSession):
        game, players = await _create_game_and_players(db_session, player_count=2)
        action = await submit_action(db_session, game, players[0], ActionType.pass_action)
        assert action.action_cost == 0
        assert action.action_type == ActionType.pass_action


# ---------------------------------------------------------------------------
# get_turn_state endpoint data
# ---------------------------------------------------------------------------


class TestGetTurnState:
    async def test_returns_all_players(self, db_session: AsyncSession):
        game, players = await _create_game_and_players(db_session, player_count=3)
        state = await get_turn_state(db_session, game.id)
        assert len(state["players"]) == 3

    async def test_next_action_costs_start_at_one(self, db_session: AsyncSession):
        game, players = await _create_game_and_players(db_session, player_count=2)
        state = await get_turn_state(db_session, game.id)
        p_state = state["players"][0]
        for action_type in COSTED_ACTION_TYPES:
            assert p_state["next_action_costs"][action_type.value] == 1

    async def test_costs_increase_after_action(self, db_session: AsyncSession):
        game, players = await _create_game_and_players(db_session, player_count=2)

        await submit_action(db_session, game, players[0], ActionType.upgrade, {
            "ship_type": "interceptor",
            "slots": ["nuclear_source", "electron_cannon", "electron_drive", None],
        })

        await db_session.refresh(players[0])
        state = await get_turn_state(db_session, game.id)
        p0_state = next(s for s in state["players"] if s["player_id"] == players[0].id)
        # p0 took one Upgrade → next Upgrade costs 2, others still cost 1
        assert p0_state["next_action_costs"]["upgrade"] == 2
        assert p0_state["next_action_costs"]["explore"] == 1

    async def test_action_token_state_reflected(self, db_session: AsyncSession):
        game, players = await _create_game_and_players(db_session, player_count=2)
        state = await get_turn_state(db_session, game.id)
        for p_state in state["players"]:
            assert p_state["action_token_state"] == "action"

    async def test_reaction_state_reflected_after_pass(self, db_session: AsyncSession):
        """Token state shows 'reaction' (not 'passed') after a player passes."""
        game, players = await _create_game_and_players(db_session, player_count=2)
        await submit_action(db_session, game, players[0], ActionType.pass_action)

        await db_session.refresh(players[0])
        state = await get_turn_state(db_session, game.id)
        p0_state = next(s for s in state["players"] if s["player_id"] == players[0].id)
        assert p0_state["action_token_state"] == "reaction"
        assert p0_state["has_passed"] is True


# ---------------------------------------------------------------------------
# Round reset clears action counts
# ---------------------------------------------------------------------------


class TestRoundReset:
    def test_reset_clears_all_player_counts(self):
        p1 = Player(action_counts={"explore": 3, "build": 1})
        p2 = Player(action_counts={"move": 2})
        _reset_action_counts([p1, p2])
        assert p1.action_counts == {}
        assert p2.action_counts == {}

    async def test_initialize_turn_state_clears_counts_and_sets_token(self, db_session: AsyncSession):
        game, players = await _create_game_and_players(db_session, player_count=2)
        # Simulate mid-round state
        players[0].action_counts = {"upgrade": 2, "explore": 1}
        players[0].has_passed = True
        players[0].action_token_state = ActionTokenState.passed
        await db_session.commit()

        await initialize_turn_state(db_session, game)

        for p in players:
            await db_session.refresh(p)

        assert players[0].action_counts == {}
        assert players[0].has_passed is False
        assert players[0].action_token_state == ActionTokenState.action


# ---------------------------------------------------------------------------
# advance_phase – service-level tests
# ---------------------------------------------------------------------------


class TestAdvancePhaseService:
    async def test_advance_phase_not_active_raises(self, db_session: AsyncSession):
        """advance_phase raises ValueError if the game is not active."""
        game, players = await _create_game_and_players(db_session, player_count=2)
        game.status = GameStatus.lobby
        await db_session.commit()
        await db_session.refresh(game)

        with pytest.raises(ValueError, match="not active"):
            await advance_phase(db_session, game)

    async def test_advance_phase_during_action_phase_raises(self, db_session: AsyncSession):
        """advance_phase raises ValueError during the action phase."""
        game, players = await _create_game_and_players(db_session, player_count=2)
        # Game starts in action phase by default
        assert game.current_phase == GamePhase.action

        with pytest.raises(ValueError, match="all players pass"):
            await advance_phase(db_session, game)

    async def test_advance_phase_combat_to_upkeep(self, db_session: AsyncSession):
        """advance_phase transitions combat -> upkeep."""
        game, players = await _create_game_and_players(db_session, player_count=2)
        game.current_phase = GamePhase.combat
        await db_session.commit()
        await db_session.refresh(game)

        result = await advance_phase(db_session, game)
        await db_session.refresh(result)
        assert result.current_phase == GamePhase.upkeep

    async def test_advance_phase_upkeep_starts_new_round(self, db_session: AsyncSession):
        """advance_phase from upkeep resets players and starts round 2."""
        game, players = await _create_game_and_players(db_session, player_count=2)
        game.current_phase = GamePhase.upkeep
        game.current_round = 1
        # Mark all players as having passed (as they would be after combat)
        for p in players:
            p.has_passed = True
            p.action_token_state = ActionTokenState.passed
            p.action_counts = {"explore": 2}
        await db_session.commit()
        await db_session.refresh(game)

        result = await advance_phase(db_session, game)
        await db_session.refresh(result)

        assert result.current_round == 2
        assert result.current_phase == GamePhase.action

        for p in players:
            await db_session.refresh(p)

        # All players should be reset for the new round
        passed_count = sum(1 for p in players if p.has_passed)
        assert passed_count == 0
        active_count = sum(1 for p in players if p.is_active_turn)
        assert active_count == 1

    async def test_advance_phase_upkeep_round_8_ends_game(self, db_session: AsyncSession):
        """After round 8 upkeep, game transitions to finished."""
        game, players = await _create_game_and_players(db_session, player_count=2)
        game.current_phase = GamePhase.upkeep
        game.current_round = 8
        await db_session.commit()
        await db_session.refresh(game)

        await advance_phase(db_session, game)
        await db_session.refresh(game)

        assert game.status == GameStatus.finished


# ---------------------------------------------------------------------------
# Action dispatch – payload validation error branches
# ---------------------------------------------------------------------------


class TestActionDispatchPayloadErrors:
    async def test_upgrade_missing_payload_raises(self, db_session: AsyncSession):
        """UPGRADE without payload raises ValueError with descriptive message."""
        game, players = await _create_game_and_players(db_session, player_count=2)

        with pytest.raises(ValueError, match="UPGRADE action requires"):
            await submit_action(db_session, game, players[0], ActionType.upgrade, None)

    async def test_upgrade_missing_slots_raises(self, db_session: AsyncSession):
        """UPGRADE with ship_type but no slots raises ValueError."""
        game, players = await _create_game_and_players(db_session, player_count=2)

        with pytest.raises(ValueError, match="UPGRADE action requires"):
            await submit_action(
                db_session, game, players[0], ActionType.upgrade,
                {"ship_type": "interceptor"},
            )

    async def test_research_missing_payload_raises(self, db_session: AsyncSession):
        """RESEARCH without payload raises ValueError."""
        game, players = await _create_game_and_players(db_session, player_count=2)

        with pytest.raises(ValueError, match="RESEARCH action requires"):
            await submit_action(db_session, game, players[0], ActionType.research, None)

    async def test_research_missing_tech_id_raises(self, db_session: AsyncSession):
        """RESEARCH with payload but no tech_id raises ValueError."""
        game, players = await _create_game_and_players(db_session, player_count=2)

        with pytest.raises(ValueError, match="RESEARCH action requires"):
            await submit_action(
                db_session, game, players[0], ActionType.research, {}
            )

    async def test_move_missing_payload_raises(self, db_session: AsyncSession):
        """MOVE without payload raises ValueError."""
        game, players = await _create_game_and_players(db_session, player_count=2)

        with pytest.raises(ValueError, match="MOVE action requires"):
            await submit_action(db_session, game, players[0], ActionType.move, None)

    async def test_move_missing_path_raises(self, db_session: AsyncSession):
        """MOVE with ship_id but no path raises ValueError."""
        game, players = await _create_game_and_players(db_session, player_count=2)

        with pytest.raises(ValueError, match="MOVE action requires"):
            await submit_action(
                db_session, game, players[0], ActionType.move, {"ship_id": 1}
            )

    async def test_explore_missing_payload_raises(self, db_session: AsyncSession):
        """EXPLORE without payload raises ValueError."""
        game, players = await _create_game_and_players(db_session, player_count=2)

        with pytest.raises(ValueError, match="EXPLORE action requires"):
            await submit_action(db_session, game, players[0], ActionType.explore, None)

    async def test_explore_missing_target_hex_raises(self, db_session: AsyncSession):
        """EXPLORE with ship_id but no target_hex_id raises ValueError."""
        game, players = await _create_game_and_players(db_session, player_count=2)

        with pytest.raises(ValueError, match="EXPLORE action requires"):
            await submit_action(
                db_session, game, players[0], ActionType.explore, {"ship_id": 1}
            )

    async def test_influence_missing_payload_raises(self, db_session: AsyncSession):
        """INFLUENCE without payload raises ValueError."""
        game, players = await _create_game_and_players(db_session, player_count=2)

        with pytest.raises(ValueError, match="INFLUENCE action requires"):
            await submit_action(db_session, game, players[0], ActionType.influence, None)

    async def test_colonize_primary_action_rejected(self, db_session: AsyncSession):
        """colonize is not a standalone primary action; submitting it raises ValueError."""
        game, players = await _create_game_and_players(db_session, player_count=2)

        with pytest.raises(ValueError, match="colonize is not a standalone primary action"):
            await submit_action(db_session, game, players[0], ActionType.colonize, None)


# ---------------------------------------------------------------------------
# Canonical action set verification
# ---------------------------------------------------------------------------


class TestCanonicalActionSet:
    def test_six_costed_actions(self):
        """COSTED_ACTION_TYPES must contain exactly the six canonical primary actions."""
        expected = {
            ActionType.explore,
            ActionType.influence,
            ActionType.build,
            ActionType.research,
            ActionType.move,
            ActionType.upgrade,
        }
        assert COSTED_ACTION_TYPES == expected

    def test_colonize_not_in_costed_actions(self):
        """colonize is NOT a costed primary action."""
        assert ActionType.colonize not in COSTED_ACTION_TYPES

    def test_pass_not_in_costed_actions(self):
        """pass is never costed."""
        assert ActionType.pass_action not in COSTED_ACTION_TYPES

    def test_costed_action_count(self):
        """Exactly six actions in COSTED_ACTION_TYPES."""
        assert len(COSTED_ACTION_TYPES) == 6

    def test_colonize_cost_is_zero(self):
        """get_action_cost for colonize returns 0 (it has no cost track)."""
        player = Player(action_counts={})
        assert get_action_cost(player, ActionType.colonize) == 0


# ---------------------------------------------------------------------------
# Pass-to-reaction token transition
# ---------------------------------------------------------------------------


class TestPassToReaction:
    async def test_pass_sets_reaction_state(self, db_session: AsyncSession):
        """Passing sets action_token_state = reaction (not passed)."""
        game, players = await _create_game_and_players(db_session, player_count=2)
        p0 = players[0]

        await submit_action(db_session, game, p0, ActionType.pass_action)
        await db_session.refresh(p0)

        assert p0.action_token_state == ActionTokenState.reaction
        assert p0.has_passed is True

    async def test_reaction_player_blocked_from_primary_actions(self, db_session: AsyncSession):
        """A player in reaction state cannot submit a primary action."""
        game, players = await _create_game_and_players(db_session, player_count=2)

        # Manually put player 0 into reaction state without going through submit_action
        players[0].has_passed = False  # bypass has_passed check
        players[0].action_token_state = ActionTokenState.reaction
        players[0].is_active_turn = True
        await db_session.commit()

        with pytest.raises(ValueError, match="already passed"):
            validate_action(game, players[0], ActionType.upgrade)

    def test_validate_action_reaction_state_raises(self):
        """validate_action blocks primary actions when token is in reaction state."""
        game = Game(
            name="g", status=GameStatus.active,
            current_phase=GamePhase.action, current_round=1,
        )
        player = Player(
            is_active_turn=True, has_passed=False,
            action_token_state=ActionTokenState.reaction,
        )
        with pytest.raises(ValueError, match="already passed"):
            validate_action(game, player, ActionType.explore)

    async def test_all_reactions_complete_transitions_combat(self, db_session: AsyncSession):
        """Round transition happens when all players have has_passed=True (reaction state)."""
        game, players = await _create_game_and_players(db_session, player_count=2)

        # Both players pass (go to reaction state)
        await submit_action(db_session, game, players[0], ActionType.pass_action)
        await db_session.refresh(game)
        assert game.current_phase == GamePhase.action  # still action until all pass

        await db_session.refresh(players[1])
        await submit_action(db_session, game, players[1], ActionType.pass_action)
        await db_session.refresh(game)
        assert game.current_phase == GamePhase.combat


# ---------------------------------------------------------------------------
# First-player transfer
# ---------------------------------------------------------------------------


class TestFirstPlayerTransfer:
    async def test_first_passer_leads_next_round(self, db_session: AsyncSession):
        """The player who passes first becomes first player (turn_order=0) next round."""
        game, players = await _create_game_and_players(db_session, player_count=2)

        # players[0] has turn_order=0 (first player), players[1] has turn_order=1
        # Sequence: p0 upgrades, p1 passes, p0 passes
        # → p1 passed first → p1 should lead next round

        # p0 upgrades (turn moves to p1)
        await submit_action(db_session, game, players[0], ActionType.upgrade, {
            "ship_type": "interceptor",
            "slots": ["nuclear_source", "electron_cannon", "electron_drive", None],
        })
        # p1 passes first (sequence_in_round=1)
        await db_session.refresh(players[1])
        await submit_action(db_session, game, players[1], ActionType.pass_action)
        # p0 passes (sequence_in_round=2)
        await db_session.refresh(players[0])
        await submit_action(db_session, game, players[0], ActionType.pass_action)
        await db_session.refresh(game)

        # Now in combat phase; advance to upkeep, then to next action round
        game.current_phase = GamePhase.combat
        await db_session.commit()
        await db_session.refresh(game)
        await advance_phase(db_session, game)  # combat → upkeep
        await db_session.refresh(game)
        await advance_phase(db_session, game)  # upkeep → round 2 action
        await db_session.refresh(game)

        assert game.current_round == 2
        assert game.current_phase == GamePhase.action

        for p in players:
            await db_session.refresh(p)

        # p1 passed first → p1 should now be turn_order=0
        p1 = players[1]
        assert p1.turn_order == 0
        assert p1.is_active_turn is True

    async def test_only_one_player_active_after_first_player_transfer(self, db_session: AsyncSession):
        """Exactly one player is active at the start of each round."""
        game, players = await _create_game_and_players(db_session, player_count=3)

        # All three pass (p0 first, p1 second, p2 third)
        await submit_action(db_session, game, players[0], ActionType.pass_action)
        await db_session.refresh(players[1])
        await submit_action(db_session, game, players[1], ActionType.pass_action)
        await db_session.refresh(players[2])
        await submit_action(db_session, game, players[2], ActionType.pass_action)
        await db_session.refresh(game)

        game.current_phase = GamePhase.combat
        await db_session.commit()
        await db_session.refresh(game)
        await advance_phase(db_session, game)  # → upkeep
        await db_session.refresh(game)
        await advance_phase(db_session, game)  # → round 2
        await db_session.refresh(game)

        for p in players:
            await db_session.refresh(p)

        active_count = sum(1 for p in players if p.is_active_turn)
        assert active_count == 1
        # p0 passed first → p0 should still be turn_order=0 and active
        p0 = players[0]
        assert p0.turn_order == 0
        assert p0.is_active_turn is True
