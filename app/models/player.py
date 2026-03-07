from sqlalchemy import JSON, Boolean, Enum, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base
from app.models.enums import ActionTokenState, Species  # noqa: F401 (re-exported)


class Player(Base):
    __tablename__ = "players"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    game_id: Mapped[int] = mapped_column(ForeignKey("games.id"), nullable=False, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)

    # Legacy species selection; Task 4 will replace with the full faction roster.
    # New code should prefer faction_id.
    species: Mapped[Species | None] = mapped_column(Enum(Species), nullable=True, default=None)

    # Rules-accurate faction identifier (e.g. "eridani_empire", "human_descendants").
    # Populated during lobby faction selection from Task 4 onwards.
    faction_id: Mapped[str | None] = mapped_column(String(64), nullable=True, default=None)

    turn_order: Mapped[int | None] = mapped_column(Integer, nullable=True, default=None)
    is_active_turn: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    has_passed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    # Per-player action token state for the action phase.
    action_token_state: Mapped[ActionTokenState | None] = mapped_column(
        Enum(ActionTokenState), nullable=True, default=None
    )

    # Diplomacy: this player currently holds the traitor token.
    traitor_token: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    # Player has been eliminated from the game (all sectors lost).
    eliminated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    vp_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    # Legacy flat VP breakdown; preserved for backward compat.
    vp_breakdown: Mapped[dict | None] = mapped_column(JSON, nullable=True, default=None)

    # Rules-accurate scoring breakdown with all VP sources.
    score_breakdown: Mapped[dict | None] = mapped_column(JSON, nullable=True, default=None)

    # Tracks how many times each action type has been taken this round.
    # Keys are ActionType string values (e.g. "explore", "build").
    # Used to calculate escalating influence-disc costs per action type.
    # Reset to {} at the start of each new round.
    action_counts: Mapped[dict | None] = mapped_column(JSON, nullable=True, default=None)
