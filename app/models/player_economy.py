"""Player economy breakdown model for Eclipse: Second Dawn.

This module provides the PlayerEconomy dataclass – a computed, non-persisted
aggregate of all economically relevant player state.  It is assembled on
demand by the resource service and returned via the /economy API endpoint.

It is intentionally a pure Python dataclass (not a SQLAlchemy table) because
it aggregates data from multiple sources (PlayerResources, PlanetPopulation,
HexTile) and has no independent persistence requirement.
"""

from dataclasses import dataclass, field


@dataclass
class PlayerEconomy:
    """Complete economy snapshot for one player.

    Fields
    ------
    player_id
        Database ID of the player.
    money / science / materials
        Current resource totals in the player's treasury.
    colony_ships
        Colony ship tokens currently available in reserve.
    influence_discs_total / used / remaining
        Disc accounting from the player board.
    population_cubes
        Supply of population cubes not yet placed on planets.
        Keys: "money", "science", "materials".
    projected_income
        Resource income that will be collected on the next Upkeep phase,
        based on currently occupied planet slots.
        Keys: "money", "science", "materials".
    influence_upkeep
        Money that will be deducted during the next Upkeep phase for
        influence discs on colony hexes (1 per owned hex).
    net_money_next_upkeep
        Convenience field: projected_income["money"] – influence_upkeep.
        Negative values indicate bankruptcy risk.
    tradespheres
        Number of tradesphere tokens (each adds 1 money income per upkeep).
    """

    player_id: int
    money: int
    science: int
    materials: int
    colony_ships: int
    influence_discs_total: int
    influence_discs_used: int
    influence_discs_remaining: int
    population_cubes: dict[str, int] = field(default_factory=dict)
    projected_income: dict[str, int] = field(default_factory=lambda: {"money": 0, "science": 0, "materials": 0})
    influence_upkeep: int = 0
    net_money_next_upkeep: int = 0
    tradespheres: int = 0
