"""Resource management service for player economies in Eclipse: Second Dawn.

Economy model
-------------
Each player has:
  money / science / materials   – the three resource currencies
  population_cubes              – supply of cubes keyed by resource type
                                  ("money", "science", "materials")
  colony_ships                  – token count for colonization actions
  influence_discs_total/used    – disc tracking for the action cost system
  tradespheres                  – each adds 1 money per upkeep round

Starting economy is allocated from faction data (faction_id → FACTION_DATA)
when available, falling back to the legacy species data for backward
compatibility with tests and APIs that still use the species flow.
"""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.player import Player
from app.models.player_economy import PlayerEconomy
from app.models.player_resources import PlayerResources

# Material cost to build each ship type (standard Eclipse rules)
BUILD_COSTS: dict[str, int] = {
    "interceptor": 3,
    "cruiser": 5,
    "dreadnought": 8,
    "starbase": 3,
    "colony_ship": 2,
}

# Default starting population cube supply per resource type
_DEFAULT_POPULATION_CUBES: dict[str, int] = {"money": 3, "science": 3, "materials": 3}

# Default colony ship count when neither faction_id nor species supplies the value
_DEFAULT_COLONY_SHIPS: int = 3


# ---------------------------------------------------------------------------
# Starting economy helpers
# ---------------------------------------------------------------------------

def _starting_economy_from_faction(faction_id: str) -> dict:
    """Return starting resource values from the rules-accurate faction roster."""
    from app.data.factions import FACTION_DATA

    faction = FACTION_DATA.get(faction_id)
    if faction is None:
        return {}
    return {
        "money": faction.starting_money,
        "science": faction.starting_science,
        "materials": faction.starting_materials,
        "colony_ships": faction.colony_ships,
    }


def _starting_economy_from_species(species) -> dict:
    """Return starting resource values from the legacy species catalog."""
    if species is None:
        return {}
    try:
        from app.data.species import get_species
        species_data = get_species(species)
        return {
            "money": species_data.starting_money,
            "science": species_data.starting_science,
            "materials": species_data.starting_materials,
            "colony_ships": _DEFAULT_COLONY_SHIPS,
        }
    except KeyError:
        return {}


# ---------------------------------------------------------------------------
# Resource record lifecycle
# ---------------------------------------------------------------------------

async def create_player_resources(player: Player, db: AsyncSession) -> PlayerResources:
    """Create and persist starting resources for a player.

    Resolves starting values in this priority order:
    1. faction_id  → FACTION_DATA (rules-accurate)
    2. species     → SPECIES_DATA (legacy fallback)
    3. hardcoded defaults
    """
    economy: dict = {}

    if player.faction_id:
        economy = _starting_economy_from_faction(player.faction_id)

    if not economy and player.species is not None:
        economy = _starting_economy_from_species(player.species)

    resources = PlayerResources(
        player_id=player.id,
        money=economy.get("money", 3),
        science=economy.get("science", 3),
        materials=economy.get("materials", 3),
        population_cubes=dict(_DEFAULT_POPULATION_CUBES),
        tradespheres=0,
        colony_ships=economy.get("colony_ships", _DEFAULT_COLONY_SHIPS),
        influence_discs_total=11,
        influence_discs_used=0,
    )
    db.add(resources)
    await db.flush()
    return resources


async def get_player_resources(player_id: int, db: AsyncSession) -> PlayerResources | None:
    """Fetch the PlayerResources record for a given player."""
    result = await db.execute(
        select(PlayerResources).where(PlayerResources.player_id == player_id)
    )
    return result.scalar_one_or_none()


# ---------------------------------------------------------------------------
# Atomic spend / validation helpers
# ---------------------------------------------------------------------------

async def spend_resources(
    player_id: int,
    db: AsyncSession,
    *,
    money: int = 0,
    science: int = 0,
    materials: int = 0,
) -> None:
    """Atomically validate and deduct one or more resource types.

    Raises ValueError if the player cannot afford any of the requested amounts.
    All checks are performed before any deduction so the state is never
    partially mutated on failure.
    """
    resources = await get_player_resources(player_id, db)
    if resources is None:
        raise ValueError("Player has no resources record")

    errors: list[str] = []
    if resources.money < money:
        errors.append(f"money: need {money}, have {resources.money}")
    if resources.science < science:
        errors.append(f"science: need {science}, have {resources.science}")
    if resources.materials < materials:
        errors.append(f"materials: need {materials}, have {resources.materials}")
    if errors:
        raise ValueError(f"Insufficient resources — {'; '.join(errors)}")

    resources.money -= money
    resources.science -= science
    resources.materials -= materials
    await db.flush()


async def use_influence_disc(player_id: int, db: AsyncSession) -> None:
    """Place one influence disc on the board when a player takes an action.

    Kept for backward compatibility.  New code should call
    turn_engine._deduct_influence_discs with the escalating cost instead.
    Raises ValueError if the player has no discs remaining.
    """
    resources = await get_player_resources(player_id, db)
    if resources is None:
        raise ValueError("Player has no resources record")
    remaining = resources.influence_discs_total - resources.influence_discs_used
    if remaining <= 0:
        raise ValueError(
            "No influence discs remaining — all are placed on the board"
        )
    resources.influence_discs_used += 1
    await db.flush()


async def validate_and_deduct_build_cost(
    player_id: int, ship_type: str, db: AsyncSession
) -> None:
    """Validate the player can afford to build the given ship type and deduct materials."""
    ship_key = ship_type.lower()
    cost = BUILD_COSTS.get(ship_key)
    if cost is None:
        raise ValueError(f"Unknown ship type: '{ship_type}'")
    await spend_resources(player_id, db, materials=cost)


async def validate_and_deduct_research_cost(
    player_id: int, science_cost: int, db: AsyncSession
) -> None:
    """Validate the player has enough science and deduct the research cost."""
    await spend_resources(player_id, db, science=science_cost)


# ---------------------------------------------------------------------------
# Economy breakdown
# ---------------------------------------------------------------------------

async def get_player_economy(player_id: int, db: AsyncSession) -> PlayerEconomy | None:
    """Compute and return a complete economy breakdown for the player.

    Aggregates PlayerResources with projected colony income and influence
    upkeep cost so the frontend can display the player's full financial state.
    """
    from app.services.colony_service import (
        calculate_colony_income,
        count_colony_discs_for_player,
    )

    resources = await get_player_resources(player_id, db)
    if resources is None:
        return None

    projected_income = await calculate_colony_income(db, player_id)
    # Tradespheres each contribute 1 money per upkeep
    projected_income["money"] += resources.tradespheres

    owned_hexes = await count_colony_discs_for_player(db, player_id)
    influence_upkeep = owned_hexes
    net_money = projected_income["money"] - influence_upkeep

    remaining = resources.influence_discs_total - resources.influence_discs_used

    return PlayerEconomy(
        player_id=player_id,
        money=resources.money,
        science=resources.science,
        materials=resources.materials,
        colony_ships=resources.colony_ships,
        influence_discs_total=resources.influence_discs_total,
        influence_discs_used=resources.influence_discs_used,
        influence_discs_remaining=remaining,
        population_cubes=dict(resources.population_cubes),
        projected_income=projected_income,
        influence_upkeep=influence_upkeep,
        net_money_next_upkeep=net_money,
        tradespheres=resources.tradespheres,
    )


# ---------------------------------------------------------------------------
# Upkeep
# ---------------------------------------------------------------------------

async def perform_upkeep_for_player(player_id: int, db: AsyncSession) -> dict:
    """Apply upkeep for a single player.

    Steps:
    1. Add income: tradespheres (1 money each) + colony planet income
    2. Deduct influence costs for colony hexes at 1 money each
    3. Handle bankruptcy: remove colony hexes if player cannot pay
    4. Return action-tile influence discs to player's supply
    5. Replenish colony ships to the faction's starting count
    """
    from app.services.colony_service import (
        calculate_colony_income,
        count_colony_discs_for_player,
        remove_one_colony_for_bankruptcy,
    )

    resources = await get_player_resources(player_id, db)
    if resources is None:
        return {}

    # Colony income from placed population cubes
    colony_income = await calculate_colony_income(db, player_id)

    money_income = resources.tradespheres + colony_income["money"]
    science_income = colony_income["science"]
    materials_income = colony_income["materials"]

    resources.money += money_income
    resources.science += science_income
    resources.materials += materials_income

    # Influence cost: 1 money per owned hex (influence disc on the board)
    colony_disc_count = await count_colony_discs_for_player(db, player_id)
    influence_cost = colony_disc_count

    bankrupt = False
    discs_removed = 0

    if resources.money >= influence_cost:
        resources.money -= influence_cost
    else:
        # Bankruptcy: remove colony hexes until the player can afford the remainder
        shortage = influence_cost - resources.money
        resources.money = 0
        bankrupt = True
        for _ in range(shortage):
            removed = await remove_one_colony_for_bankruptcy(db, player_id)
            if not removed:
                break
            discs_removed += 1

        # Recalculate remaining colony disc count after bankruptcy removals
        colony_disc_count = await count_colony_discs_for_player(db, player_id)

    # Return action-tile discs to the supply; colony hex discs remain on the board.
    resources.influence_discs_used = colony_disc_count

    # Replenish colony ships to faction starting count each round.
    player_result = await db.execute(select(Player).where(Player.id == player_id))
    player = player_result.scalar_one_or_none()
    if player is not None:
        economy = _starting_economy_from_faction(player.faction_id or "")
        if not economy and player.species is not None:
            economy = _starting_economy_from_species(player.species)
        starting_colony_ships = economy.get("colony_ships", _DEFAULT_COLONY_SHIPS)
        resources.colony_ships = starting_colony_ships

    await db.flush()
    return {
        "money_gained": money_income,
        "science_gained": science_income,
        "materials_gained": materials_income,
        "influence_cost": influence_cost,
        "bankrupt": bankrupt,
        "discs_removed": discs_removed,
    }


async def apply_upkeep_for_game(player_ids: list[int], db: AsyncSession) -> None:
    """Run upkeep for all players in a game."""
    for player_id in player_ids:
        await perform_upkeep_for_player(player_id, db)
