"""DiplomaticRelation model — tracks ambassador exchange between players."""

from sqlalchemy import ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class DiplomaticRelation(Base):
    """Records a diplomatic relation between two players in a game.

    Lifecycle: pending → active → broken
    - pending: player_a proposed; player_b has not yet accepted
    - active: both ambassadors exchanged; neither may attack the other
    - broken: one player ended the relation; traitor_player_id is set

    At end of game each player earns 1 VP per active relation they hold
    (i.e., per ambassador currently held from another player).
    """

    __tablename__ = "diplomatic_relations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True, index=True)
    game_id: Mapped[int] = mapped_column(ForeignKey("games.id"), nullable=False, index=True)
    # Always stored so that player_a_id < player_b_id to avoid duplicates
    player_a_id: Mapped[int] = mapped_column(ForeignKey("players.id"), nullable=False)
    player_b_id: Mapped[int] = mapped_column(ForeignKey("players.id"), nullable=False)
    # "pending" | "active" | "broken"
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    # The player who initiated the proposal
    proposer_player_id: Mapped[int] = mapped_column(ForeignKey("players.id"), nullable=False)
    proposed_at_round: Mapped[int | None] = mapped_column(Integer, nullable=True, default=None)
    accepted_at_round: Mapped[int | None] = mapped_column(Integer, nullable=True, default=None)
    # Set when status → "broken"
    broken_by_player_id: Mapped[int | None] = mapped_column(
        ForeignKey("players.id"), nullable=True, default=None
    )
    broken_at_round: Mapped[int | None] = mapped_column(Integer, nullable=True, default=None)
    # The player who broke diplomacy is the traitor
    traitor_player_id: Mapped[int | None] = mapped_column(
        ForeignKey("players.id"), nullable=True, default=None
    )
