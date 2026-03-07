"""GameTechMarket — per-game technology market state.

One row per technology tile in the game.  When a player successfully
researches a technology the corresponding row is marked is_available=False
so that no other player can take the same tile.

Market rows map to the rules-accurate category names:
  "military"  — Military tech row
  "grid"      — Grid tech row
  "nano"      — Nano tech row
  "rare"      — Rare tech row (separate from standard rows)

Ancient techs are NOT placed in the market — they are obtained exclusively
through discovery tiles.
"""

from __future__ import annotations

from sqlalchemy import ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class GameTechMarket(Base):
    __tablename__ = "game_tech_market"
    __table_args__ = (
        UniqueConstraint("game_id", "tech_id", name="uq_game_tech_market"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    game_id: Mapped[int] = mapped_column(
        ForeignKey("games.id", ondelete="CASCADE"), index=True
    )
    tech_id: Mapped[str] = mapped_column(String(64))
    # False once a player has successfully researched this tech
    is_available: Mapped[bool] = mapped_column(default=True)
    # Category / row name: "military", "grid", "nano", "rare"
    market_row: Mapped[str] = mapped_column(String(20))
