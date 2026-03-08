"""GameReputationTile model — tracks the per-game reputation tile pile.

Reputation tiles are drawn as combat victory rewards:
- 1 tile per enemy player ship destroyed
- 2 tiles per Ancient or GCDS ship destroyed

The 16-tile deck (four each of 1, 2, 3, 4 VP) is shuffled at game start.
Tiles are held face-down by each player until end-game scoring.
"""

from sqlalchemy import Boolean, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class GameReputationTile(Base):
    """One reputation tile in a game's shared deck.

    Awarded to players for combat victories. Kept face-down (hidden from
    other players) until end-game scoring reveals VP values.
    """

    __tablename__ = "game_reputation_tiles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True, index=True)
    game_id: Mapped[int] = mapped_column(ForeignKey("games.id"), nullable=False, index=True)
    # Which static template this instance represents (e.g. "rep_1_a", "rep_4_d")
    reputation_template_id: Mapped[str] = mapped_column(String(32), nullable=False)
    # Position in the shuffled deck (0 = first to be drawn)
    draw_order: Mapped[int] = mapped_column(Integer, nullable=False)
    is_drawn: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # Which player holds this tile (null until awarded via combat)
    awarded_to_player_id: Mapped[int | None] = mapped_column(
        ForeignKey("players.id"), nullable=True, default=None
    )
