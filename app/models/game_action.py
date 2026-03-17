import enum
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, Enum, ForeignKey, Integer, JSON, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class ActionType(str, enum.Enum):
    explore = "explore"
    influence = "influence"
    build = "build"
    research = "research"
    move = "move"
    upgrade = "upgrade"
    # colonize is NOT a standalone primary action.  Colony ship consumption is
    # triggered via the influence or explore action payload (planet_slot +
    # use_colony_ship flag).  This value is kept in the enum for action-history
    # records only; submitting it as a primary action raises ValueError.
    colonize = "colonize"
    place_orbital = "place_orbital"
    place_monolith = "place_monolith"
    withdraw_influence = "withdraw_influence"
    pass_action = "pass"


# The six canonical primary action types that have escalating influence-disc
# cost tracks.  Pass and sub-actions (colonize, place_orbital, place_monolith,
# withdraw_influence) are excluded from cost tracking.
COSTED_ACTION_TYPES: frozenset[ActionType] = frozenset({
    ActionType.explore,
    ActionType.influence,
    ActionType.build,
    ActionType.research,
    ActionType.move,
    ActionType.upgrade,
})


class GameAction(Base):
    __tablename__ = "game_actions"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    game_id: Mapped[int] = mapped_column(ForeignKey("games.id"), nullable=False, index=True)
    player_id: Mapped[int] = mapped_column(ForeignKey("players.id"), nullable=False, index=True)
    action_type: Mapped[ActionType] = mapped_column(Enum(ActionType), nullable=False)
    payload: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    round_number: Mapped[int] = mapped_column(Integer, nullable=False)

    # Number of influence discs spent for this action (0 for pass, escalates per type).
    action_cost: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    # Ordinal position of this action within the round, for replay ordering.
    sequence_in_round: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    # Game phase during which the action was recorded (for history completeness).
    phase: Mapped[str | None] = mapped_column(String(32), nullable=True, default=None)
