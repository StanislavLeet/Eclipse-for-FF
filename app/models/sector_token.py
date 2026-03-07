"""SectorToken model — tracks live NPC defenders on board tiles.

A SectorToken represents a ship (or group of ships) belonging to a non-player
faction that defends a sector tile during gameplay:

  - ancient : Ancient ships defending inner/outer tiles (from tile template)
  - guardian: Guardian ship placed on an unused homeworld corner at setup
  - gcds    : Galactic Center Defense System in the Galactic Center tile

The model persists live state so combat can remove tokens without modifying
the static HexTile / System records.
"""

from sqlalchemy import Boolean, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class SectorToken(Base):
    __tablename__ = "sector_tokens"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)

    game_id: Mapped[int] = mapped_column(
        ForeignKey("games.id"), nullable=False, index=True
    )
    hex_tile_id: Mapped[int] = mapped_column(
        ForeignKey("hex_tiles.id"), nullable=False, index=True
    )

    # "ancient" | "guardian" | "gcds"
    token_type: Mapped[str] = mapped_column(String(32), nullable=False)

    # Number of NPC ships for this token (e.g., 2 ancient ships on one tile)
    ship_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)

    # False once the token has been defeated in combat
    is_alive: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
