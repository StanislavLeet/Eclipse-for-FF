"""DiscoveryTile model — tracks the shuffled discovery deck for each game."""

from sqlalchemy import Boolean, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class DiscoveryTile(Base):
    """One discovery tile card in a game's deck.

    A row is created for each template tile at game start (shuffled order
    captured via the draw_order column).  When a player explores a sector,
    the next undrawn tile (lowest draw_order) is marked is_drawn and linked
    to the hex that triggered the draw.

    Resolution tracking:
    - is_resolved: True when the tile's effect has been fully applied.
    - resolution_effect: Which effect type was applied (mirrors template effect_type).
    - vp_awarded: VP this tile directly contributed (orbital = 1 VP).
    - resolution_stored_part_id: For graviton_source tiles held pending blueprint
      installation; stores the component ID string until the player installs it.
    """

    __tablename__ = "discovery_tiles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True, index=True)
    game_id: Mapped[int] = mapped_column(ForeignKey("games.id"), nullable=False, index=True)
    # Which template this instance represents (discovery_id from static data)
    discovery_template_id: Mapped[str] = mapped_column(String(64), nullable=False)
    # Position in the shuffled deck (0 = first to be drawn)
    draw_order: Mapped[int] = mapped_column(Integer, nullable=False)
    is_drawn: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # Which player drew this tile (null until drawn)
    drawn_by_player_id: Mapped[int | None] = mapped_column(
        ForeignKey("players.id"), nullable=True, default=None
    )
    # Which hex tile triggered the draw (null until drawn)
    hex_tile_id: Mapped[int | None] = mapped_column(
        ForeignKey("hex_tiles.id"), nullable=True, default=None
    )
    # Resolution tracking
    is_resolved: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # Effect type applied (mirrors static template, stored for audit trail)
    resolution_effect: Mapped[str | None] = mapped_column(String(64), nullable=True, default=None)
    # VP awarded by this tile (orbital = 1, most = 0)
    vp_awarded: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # For graviton_source: component ID stored awaiting blueprint installation
    resolution_stored_part_id: Mapped[str | None] = mapped_column(
        String(64), nullable=True, default=None
    )
