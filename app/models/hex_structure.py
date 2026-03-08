"""HexStructure model — tracks Orbitals and Monoliths placed on hex tiles.

Orbitals (1 VP each at game end):
- Placed via a discovery tile effect ("orbital" discovery).
- Players with the "orbital" technology may also build them using a BUILD action.
- Each orbital represents a space habitat in orbit around a sector.

Monoliths (2 VP each at game end):
- Require the player to own the "monolith" ancient technology
  (acquired via a discovery tile).
- Placed using a BUILD/PLACE action on a sector the player controls.
- Represent alien megastructures of immense cultural significance.

One row per placed structure.  Removed if the controlling player loses the
sector (influence withdrawal or combat capture).

structure_type vocabulary:
  "orbital"  — Orbital station (1 VP at game end)
  "monolith" — Monolith (2 VP at game end)
"""

from sqlalchemy import ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


# VP scored at game end per structure type
STRUCTURE_VP: dict[str, int] = {
    "orbital": 1,
    "monolith": 2,
}


class HexStructure(Base):
    """One Orbital or Monolith structure placed in a hex tile."""

    __tablename__ = "hex_structures"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True, index=True)
    hex_tile_id: Mapped[int] = mapped_column(
        ForeignKey("hex_tiles.id"), nullable=False, index=True
    )
    owner_player_id: Mapped[int] = mapped_column(
        ForeignKey("players.id"), nullable=False, index=True
    )
    # "orbital" or "monolith"
    structure_type: Mapped[str] = mapped_column(String(32), nullable=False)
