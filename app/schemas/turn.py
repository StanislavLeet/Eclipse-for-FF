from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, computed_field

from app.models.game_action import ActionType


class ActionRequest(BaseModel):
    action_type: ActionType
    payload: Optional[dict[str, Any]] = None


class ActionResponse(BaseModel):
    id: int
    game_id: int
    player_id: int
    action_type: ActionType
    payload: Optional[dict[str, Any]]
    timestamp: datetime
    round_number: int
    action_cost: int = 0
    sequence_in_round: int = 0
    phase: Optional[str] = None

    model_config = {"from_attributes": True}


class PlayerResourceResponse(BaseModel):
    player_id: int
    money: int
    science: int
    materials: int
    population_cubes: dict[str, int]
    tradespheres: int
    influence_discs_total: int
    influence_discs_used: int

    @computed_field
    @property
    def influence_discs_remaining(self) -> int:
        return self.influence_discs_total - self.influence_discs_used

    model_config = {"from_attributes": True}


class PlayerTurnState(BaseModel):
    """Per-player snapshot of action token and cost track state."""

    player_id: int
    user_id: int
    turn_order: Optional[int]
    is_active_turn: bool
    has_passed: bool
    action_token_state: Optional[str]
    action_counts: dict[str, int]
    next_action_costs: dict[str, int]


class TurnStateResponse(BaseModel):
    """Current turn/action state for all players in a game."""

    players: list[PlayerTurnState]


class PlayerEconomyResponse(BaseModel):
    """Complete economy breakdown for a player (frontend-usable)."""

    player_id: int
    money: int
    science: int
    materials: int
    colony_ships: int
    influence_discs_total: int
    influence_discs_used: int
    influence_discs_remaining: int
    population_cubes: dict[str, int]
    tradespheres: int
    projected_income: dict[str, int]
    influence_upkeep: int
    net_money_next_upkeep: int
