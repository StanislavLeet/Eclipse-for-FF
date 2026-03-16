from sqlalchemy import ForeignKey, Integer, JSON
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class PlayerResources(Base):
    __tablename__ = "player_resources"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    player_id: Mapped[int] = mapped_column(ForeignKey("players.id"), unique=True, nullable=False)
    money: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    science: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    materials: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    # Population cubes in player supply (not yet placed on planets).
    # Keys match planet resource types: "money", "science", "materials".
    population_cubes: Mapped[dict] = mapped_column(
        JSON,
        default=lambda: {"money": 3, "science": 3, "materials": 3},
        server_default='{"money": 3, "science": 3, "materials": 3}',
        nullable=False,
    )
    tradespheres: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    # Colony ship tokens in reserve (available for colonization actions).
    colony_ships: Mapped[int] = mapped_column(Integer, default=3, nullable=False)
    # 11 influence discs total per player (standard Eclipse rule)
    influence_discs_total: Mapped[int] = mapped_column(Integer, default=11, nullable=False)
    # Discs currently on the board (action tiles this round + colony hexes)
    influence_discs_used: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
