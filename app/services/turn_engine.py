"""Turn engine for Eclipse: Second Dawn.

Implements the rules-accurate three-phase round structure:
  Action phase  – players take actions in turn order until all have passed
  Combat phase  – all sector battles resolved (engine or host-triggered)
  Upkeep phase  – income, influence costs, colony ship refresh

Canonical primary action set
-----------------------------
The six canonical primary actions with escalating disc-cost tracks are:
  Explore, Influence, Build, Research, Move, Upgrade
Pass is a special action that always costs 0 discs.
Colonize is NOT a standalone primary action.  Colony ship consumption happens
as a sub-action within the Influence or Explore payload.

Action cost tracks
------------------
Each of the six primary action types has an independent escalating cost track
per player per round.  The first activation costs 1 influence disc, the second
costs 2, the third costs 3, and so on.  Pass always costs 0 discs.

Action token state
------------------
Each player's action_token_state mirrors the physical token on the player board:
  action   – player may take an action (default at round start)
  reaction – player has passed and their token is on the reaction side;
             they can still respond to certain events (diplomacy/tech) but
             cannot take primary actions
  passed   – legacy alias; internally the engine now uses reaction to
             represent a player who has passed

First-player transfer
---------------------
The player who passes first in a round receives the first-player marker and
leads the next round.  This is tracked via the GameAction history: on the
upkeep-to-action transition, the engine queries for the first pass_action of
the completed round and rotates turn_order values accordingly.
"""

import logging
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import ActionTokenState, GamePhase, GameStatus
from app.models.game import Game
from app.models.game_action import ActionType, COSTED_ACTION_TYPES, GameAction
from app.models.player import Player
from app.services.resource_service import (
    apply_upkeep_for_game,
    validate_and_deduct_build_cost,
)
from app.services.ship_service import apply_upgrade, build_ship
from app.services.research_service import get_player_tech_ids

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Action cost tracks
# ---------------------------------------------------------------------------

def get_action_cost(player: Player, action_type: ActionType) -> int:
    """Return the influence-disc cost for the player's next use of action_type.

    In Eclipse: Second Dawn each subsequent use of the same action type within
    a round costs one additional influence disc.  First use costs 1 disc,
    second costs 2, etc.  Pass action always costs 0.

    The ``action_counts`` dict on the Player tracks uses per type this round.
    """
    if action_type not in COSTED_ACTION_TYPES:
        # Pass (and any future non-costed actions) are always free.
        return 0
    counts: dict = player.action_counts or {}
    return counts.get(action_type.value, 0) + 1


def _update_action_counts(player: Player, action_type: ActionType) -> None:
    """Increment the per-type action counter for cost escalation tracking."""
    if action_type not in COSTED_ACTION_TYPES:
        return
    counts: dict = dict(player.action_counts) if player.action_counts else {}
    key = action_type.value
    counts[key] = counts.get(key, 0) + 1
    player.action_counts = counts


def _reset_action_counts(players: list[Player]) -> None:
    """Reset action counts for all players at the start of a new round."""
    for p in players:
        p.action_counts = {}


# ---------------------------------------------------------------------------
# Influence disc helpers
# ---------------------------------------------------------------------------

async def _deduct_influence_discs(player_id: int, count: int, db: AsyncSession) -> None:
    """Remove ``count`` influence discs from the player's available supply.

    Raises ValueError if the player does not have enough discs remaining.
    """
    from app.models.player_resources import PlayerResources
    result = await db.execute(
        select(PlayerResources).where(PlayerResources.player_id == player_id)
    )
    resources = result.scalar_one_or_none()
    if resources is None:
        raise ValueError("Player has no resources record")
    remaining = resources.influence_discs_total - resources.influence_discs_used
    if remaining < count:
        raise ValueError(
            f"Insufficient influence discs: need {count}, have {remaining}"
        )
    resources.influence_discs_used += count
    await db.flush()


# ---------------------------------------------------------------------------
# Queries
# ---------------------------------------------------------------------------

async def get_active_player(db: AsyncSession, game_id: int) -> Player | None:
    result = await db.execute(
        select(Player).where(Player.game_id == game_id, Player.is_active_turn == True)  # noqa: E712
    )
    return result.scalar_one_or_none()


async def get_game_actions(db: AsyncSession, game_id: int) -> list[GameAction]:
    result = await db.execute(
        select(GameAction)
        .where(GameAction.game_id == game_id)
        .order_by(GameAction.round_number, GameAction.sequence_in_round, GameAction.timestamp)
    )
    return list(result.scalars().all())


async def _get_sequence_in_round(db: AsyncSession, game_id: int, round_number: int) -> int:
    """Return the next sequence number for an action in the given round."""
    result = await db.execute(
        select(func.count()).select_from(GameAction)
        .where(GameAction.game_id == game_id, GameAction.round_number == round_number)
    )
    return result.scalar() or 0


async def get_turn_state(db: AsyncSession, game_id: int) -> dict:
    """Return a snapshot of the current turn/action state for all players.

    Includes per-player action token state, action counts, and the computed
    cost for each action type's next use.  Suitable for frontend consumption.
    """
    result = await db.execute(select(Player).where(Player.game_id == game_id))
    players = sorted(
        result.scalars().all(),
        key=lambda p: p.turn_order if p.turn_order is not None else 0,
    )

    player_states = []
    for p in players:
        costs = {
            action_type.value: get_action_cost(p, action_type)
            for action_type in COSTED_ACTION_TYPES
        }
        player_states.append({
            "player_id": p.id,
            "user_id": p.user_id,
            "turn_order": p.turn_order,
            "is_active_turn": p.is_active_turn,
            "has_passed": p.has_passed,
            "action_token_state": (
                p.action_token_state.value if p.action_token_state else None
            ),
            "action_counts": p.action_counts or {},
            "next_action_costs": costs,
        })

    return {"players": player_states}


# ---------------------------------------------------------------------------
# Turn initialisation
# ---------------------------------------------------------------------------

async def initialize_turn_state(db: AsyncSession, game: Game) -> None:
    """Set up turn state when a game starts (called from game_service.start_game)."""
    result = await db.execute(select(Player).where(Player.game_id == game.id))
    players = list(result.scalars().all())

    sorted_players = sorted(players, key=lambda p: p.turn_order if p.turn_order is not None else 0)
    for player in sorted_players:
        player.is_active_turn = False
        player.has_passed = False
        player.action_token_state = ActionTokenState.action
        player.action_counts = {}

    if sorted_players:
        sorted_players[0].is_active_turn = True

    game.current_phase = GamePhase.action
    await db.flush()


# ---------------------------------------------------------------------------
# Action validation
# ---------------------------------------------------------------------------

def validate_action(
    game: Game, player: Player, action_type: ActionType
) -> None:
    """Raise ValueError if the action is not legal given the current game state."""
    if game.status != GameStatus.active:
        raise ValueError("Game is not active")
    if game.current_phase != GamePhase.action:
        raise ValueError(
            f"Actions can only be submitted during the action phase, "
            f"current phase: {game.current_phase}"
        )
    if not player.is_active_turn:
        raise ValueError("It is not your turn")
    if player.has_passed:
        raise ValueError("You have already passed this round")
    if player.action_token_state in (ActionTokenState.passed, ActionTokenState.reaction):
        raise ValueError("You have already passed this round")


# ---------------------------------------------------------------------------
# Action submission
# ---------------------------------------------------------------------------

async def submit_action(
    db: AsyncSession,
    game: Game,
    player: Player,
    action_type: ActionType,
    payload: dict[str, Any] | None = None,
) -> GameAction:
    """Record an action, update turn state, and trigger phase transitions if needed."""
    # Re-fetch the player with a row-level lock before validating to serialise
    # concurrent requests from the same client.  In PostgreSQL this blocks until
    # any in-flight action for this player commits; in SQLite the FOR UPDATE
    # clause is silently dropped (no concurrent writes in SQLite anyway).
    # populate_existing=True ensures SQLAlchemy overwrites the identity-map
    # instance with the freshly committed DB values after the lock is acquired,
    # so is_active_turn and action_counts reflect what the previous request wrote.
    locked = await db.execute(
        select(Player).where(Player.id == player.id).with_for_update(),
        execution_options={"populate_existing": True},
    )
    locked_player = locked.scalar_one_or_none()
    if locked_player is None:
        raise ValueError("Player not found")
    validate_action(game, locked_player, action_type)

    # Calculate and deduct escalating influence-disc cost
    cost = get_action_cost(locked_player, action_type)
    if cost > 0:
        await _deduct_influence_discs(locked_player.id, cost, db)

    # Execute action-type-specific logic
    if action_type == ActionType.build:
        if not payload or "ship_type" not in payload:
            raise ValueError("BUILD action requires 'ship_type' in payload")
        await validate_and_deduct_build_cost(locked_player.id, payload["ship_type"], db)
        await build_ship(locked_player.id, game.id, payload["ship_type"], db)

    elif action_type == ActionType.upgrade:
        if not payload or "ship_type" not in payload or "slots" not in payload:
            raise ValueError("UPGRADE action requires 'ship_type' and 'slots' in payload")
        owned_tech_ids = await get_player_tech_ids(locked_player.id, db)
        await apply_upgrade(
            player_id=locked_player.id,
            ship_type=payload["ship_type"],
            new_slots=payload["slots"],
            owned_tech_ids=owned_tech_ids,
            db=db,
        )

    elif action_type == ActionType.research:
        if not payload or "tech_id" not in payload:
            raise ValueError("RESEARCH action requires 'tech_id' in payload")
        from app.services.research_service import apply_research
        await apply_research(
            player_id=locked_player.id,
            tech_id=payload["tech_id"],
            acquired_round=game.current_round,
            db=db,
            game_id=game.id,
        )

    elif action_type == ActionType.move:
        if not payload or "ship_id" not in payload or "path" not in payload:
            raise ValueError("MOVE action requires 'ship_id' and 'path' in payload")
        from app.services.movement_service import validate_and_execute_move
        await validate_and_execute_move(
            db=db,
            game_id=game.id,
            player_id=locked_player.id,
            ship_id=payload["ship_id"],
            path_hex_ids=payload["path"],
        )

    elif action_type == ActionType.explore:
        if not payload or "ship_id" not in payload or "target_hex_id" not in payload:
            raise ValueError("EXPLORE action requires 'ship_id' and 'target_hex_id' in payload")
        from app.services.exploration_service import execute_explore
        await execute_explore(
            db=db,
            game_id=game.id,
            player_id=locked_player.id,
            ship_id=payload["ship_id"],
            target_hex_id=payload["target_hex_id"],
            rotation=payload.get("rotation"),
        )

    elif action_type == ActionType.influence:
        if not payload or "hex_tile_id" not in payload:
            raise ValueError("INFLUENCE action requires 'hex_tile_id' in payload")
        from app.services.exploration_service import execute_influence
        await execute_influence(
            db=db,
            game_id=game.id,
            player_id=locked_player.id,
            hex_tile_id=payload["hex_tile_id"],
            planet_slot=payload.get("planet_slot"),
        )

    elif action_type == ActionType.colonize:
        raise ValueError(
            "colonize is not a standalone primary action.  To place a "
            "population cube, use the influence action with 'hex_tile_id' "
            "and 'planet_slot' in the payload (colony ship is consumed)."
        )

    elif action_type == ActionType.place_orbital:
        if not payload or "hex_tile_id" not in payload:
            raise ValueError("PLACE_ORBITAL action requires 'hex_tile_id' in payload")
        from app.services.colony_service import execute_place_orbital
        await execute_place_orbital(
            db=db,
            game_id=game.id,
            player_id=locked_player.id,
            hex_tile_id=payload["hex_tile_id"],
        )

    elif action_type == ActionType.place_monolith:
        if not payload or "hex_tile_id" not in payload:
            raise ValueError("PLACE_MONOLITH action requires 'hex_tile_id' in payload")
        from app.services.colony_service import execute_place_monolith
        await execute_place_monolith(
            db=db,
            game_id=game.id,
            player_id=locked_player.id,
            hex_tile_id=payload["hex_tile_id"],
        )

    elif action_type == ActionType.withdraw_influence:
        if not payload or "hex_tile_id" not in payload:
            raise ValueError("WITHDRAW_INFLUENCE action requires 'hex_tile_id' in payload")
        from app.services.colony_service import execute_withdraw_influence
        await execute_withdraw_influence(
            db=db,
            game_id=game.id,
            player_id=locked_player.id,
            hex_tile_id=payload["hex_tile_id"],
        )

    # Determine sequence number for replay ordering
    sequence_in_round = await _get_sequence_in_round(db, game.id, game.current_round)

    action = GameAction(
        game_id=game.id,
        player_id=locked_player.id,
        action_type=action_type,
        payload=payload,
        round_number=game.current_round,
        action_cost=cost,
        sequence_in_round=sequence_in_round,
        phase=game.current_phase.value if game.current_phase else None,
    )
    db.add(action)

    # Update action cost tracking and token state
    _update_action_counts(locked_player, action_type)

    if action_type == ActionType.pass_action:
        locked_player.has_passed = True
        # Token flips to the reaction side: player has passed primary actions
        # but is still available for reaction-triggering events (diplomacy,
        # technology effects).  has_passed = True prevents further primary actions.
        locked_player.action_token_state = ActionTokenState.reaction
    else:
        locked_player.action_token_state = ActionTokenState.action

    await _advance_turn(db, game, locked_player)

    await db.commit()
    await db.refresh(action)

    # Notify the next active player (best-effort; errors are logged, not raised)
    next_active = await get_active_player(db, game.id)
    if next_active:
        try:
            from app.services.notification_service import notify_turn_change
            await notify_turn_change(db, game, next_active)
        except Exception:
            logger.warning("Failed to send turn-change notification for game %s", game.id, exc_info=True)

    return action


# ---------------------------------------------------------------------------
# Turn advancement and phase transitions
# ---------------------------------------------------------------------------

async def _advance_turn(db: AsyncSession, game: Game, current_player: Player) -> None:
    """Move active turn to the next eligible player, or transition the phase."""
    # Flush so that any in-memory mutations (e.g. has_passed = True set in submit_action)
    # are visible to the subsequent DB query under asyncpg.
    await db.flush()
    result = await db.execute(select(Player).where(Player.game_id == game.id))
    players = list(result.scalars().all())
    sorted_players = sorted(
        players, key=lambda p: p.turn_order if p.turn_order is not None else 0
    )

    # If all players have passed (including the current player who just passed), transition
    all_passed = all(p.has_passed for p in sorted_players)
    if all_passed:
        current_player.is_active_turn = False
        await _transition_phase(db, game, sorted_players)
        return

    # Find the next player who hasn't passed
    current_idx = next(
        (i for i, p in enumerate(sorted_players) if p.id == current_player.id), 0
    )
    n = len(sorted_players)
    current_player.is_active_turn = False

    for offset in range(1, n + 1):
        next_idx = (current_idx + offset) % n
        next_player = sorted_players[next_idx]
        if not next_player.has_passed:
            next_player.is_active_turn = True
            return


async def _transition_phase(
    db: AsyncSession, game: Game, players: list[Player]
) -> None:
    """Advance the game to the next phase."""
    if game.current_phase == GamePhase.action:
        game.current_phase = GamePhase.combat
    elif game.current_phase == GamePhase.combat:
        from app.services.combat_service import resolve_combat_for_game
        await resolve_combat_for_game(game.id, game.current_round, db)
        game.current_phase = GamePhase.upkeep
    elif game.current_phase == GamePhase.upkeep:
        # Apply upkeep (income, influence costs, bankruptcy) for all players
        await apply_upkeep_for_game([p.id for p in players], db)

        # First-player transfer: the player who passed first in the completed
        # round leads the next round (rules-accurate first-player marker rule).
        completed_round = game.current_round
        first_pass_result = await db.execute(
            select(GameAction)
            .where(
                GameAction.game_id == game.id,
                GameAction.round_number == completed_round,
                GameAction.action_type == ActionType.pass_action,
            )
            .order_by(GameAction.sequence_in_round)
            .limit(1)
        )
        first_pass_action = first_pass_result.scalar_one_or_none()

        # Start a new round
        game.current_round += 1

        # End-game trigger: standard Eclipse game ends after round 8
        if game.current_round > 8:
            from app.services.victory_service import finalize_game
            game.current_phase = None
            await finalize_game(db, game)
            return

        game.current_phase = GamePhase.action

        # Reset all players for the new round
        for p in players:
            p.has_passed = False
            p.is_active_turn = False
            p.action_token_state = ActionTokenState.action

        # Reset action cost tracks for the new round
        _reset_action_counts(players)

        # Determine the new first player (first-player transfer rule).
        # If we found a valid first-passer from the completed round, rotate
        # turn_order values so that player leads the next round.
        new_first_player = None
        if first_pass_action is not None:
            new_first_player = next(
                (p for p in players if p.id == first_pass_action.player_id), None
            )

        if new_first_player is not None:
            old_first_order = new_first_player.turn_order or 0
            n = len(players)
            # Rotate: subtract the first-passer's old order (mod n) so they get 0
            for p in players:
                p.turn_order = ((p.turn_order or 0) - old_first_order) % n
            new_first_player.is_active_turn = True
        else:
            # Fallback (e.g. first round or no pass recorded): use lowest turn_order
            first_player = min(
                players, key=lambda p: p.turn_order if p.turn_order is not None else 0
            )
            first_player.is_active_turn = True


async def advance_phase(db: AsyncSession, game: Game) -> Game:
    """Manually advance the game phase (used for combat/upkeep phases that have no actions)."""
    if game.status != GameStatus.active:
        raise ValueError("Game is not active")
    if game.current_phase == GamePhase.action:
        raise ValueError("Action phase ends when all players pass")

    result = await db.execute(select(Player).where(Player.game_id == game.id))
    players = list(result.scalars().all())
    await _transition_phase(db, game, players)
    await db.commit()
    await db.refresh(game)

    # Notify the next active player after a manual phase advance (best-effort)
    next_active = await get_active_player(db, game.id)
    if next_active:
        try:
            from app.services.notification_service import notify_turn_change
            await notify_turn_change(db, game, next_active)
        except Exception:
            logger.warning("Failed to send turn-change notification for game %s", game.id, exc_info=True)

    return game
