"""Colony service — manages population cubes, colonization, and colony income.

Rules-accurate colonization model (Task 12):
- Colony ships are supply tokens tracked in PlayerResources.colony_ships, NOT
  movable Ship records.  A player spends one token to colonize a planet slot.
- Players without the "orbital" or "morphogenesis" technology must place a
  population cube matching the planet type (money→money, science→science,
  materials→materials).
- Players with the "orbital" technology may mix cube types across planet types.
- Advanced planet slots (planet["advanced"] == True) produce 2 resources per
  upkeep round; standard slots produce 1.  Advanced slots have no separate
  unlock technology — any owned cube counts for income.

Influence withdrawal:
- A player may withdraw an influence disc from a sector via INFLUENCE action
  with withdraw=True.  This relinquishes ownership and removes all population
  cubes from that sector (cubes return to the player's supply).
- The influence disc returns to the player's available pool.
- Homeworld / starting-sector tiles cannot be withdrawn (they represent the
  faction's home system and always remain controlled).

Orbital and Monolith structures:
- Orbitals (1 VP at game end) are placed via discovery tile effect or by
  players who own the "orbital" technology.
- Monoliths (2 VP at game end) are placed by players who own the "monolith"
  ancient technology (acquired via discovery tiles).
- Both are tracked in the HexStructure table per sector.
- When a sector is captured (combat) or withdrawn, its structures are removed.

Colony income (calculated during upkeep):
- Each occupied planet slot contributes per round:
    regular planet: +1 of its resource type
    advanced planet: +2 of its resource type

Influence upkeep cost:
- Each explicitly-claimed hex (inner/outer/galactic_center) costs 1 money
  per upkeep round.  Homeworld and starting_sector tiles are free.
"""

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.hex_structure import HexStructure, STRUCTURE_VP
from app.models.hex_tile import HexTile
from app.models.planet_population import PlanetPopulation
from app.models.player import Player
from app.models.player_resources import PlayerResources
from app.models.system import System


# Mapping: planet resource type → required cube type in player supply.
# Players without special technology must match planet type exactly.
CUBE_TYPE_FOR_PLANET: dict[str, str] = {
    "money": "money",
    "science": "science",
    "materials": "materials",
}

# Technologies that unlock flexible cross-type colonization
_ORBITAL_TECHS: frozenset[str] = frozenset({"orbital", "morphogenesis"})


# ---------------------------------------------------------------------------
# Technology helpers
# ---------------------------------------------------------------------------

async def _player_has_tech(db: AsyncSession, player_id: int, tech_ids: frozenset[str]) -> bool:
    """Return True if the player owns at least one of the given technologies."""
    from app.models.player_technology import PlayerTechnology
    result = await db.execute(
        select(PlayerTechnology).where(
            PlayerTechnology.player_id == player_id,
            PlayerTechnology.tech_id.in_(list(tech_ids)),
        )
    )
    return result.scalar_one_or_none() is not None


# ---------------------------------------------------------------------------
# Core validation helper
# ---------------------------------------------------------------------------

async def _validate_and_place_cube(
    db: AsyncSession,
    player_id: int,
    hex_tile_id: int,
    planet_slot: int,
    *,
    ignore_type_match: bool = False,
) -> PlanetPopulation:
    """Validate and place a population cube on a planet slot.

    Args:
        ignore_type_match: If True, any cube type may be placed on any planet
                           type (for Orbital/Morphogenesis technology holders).

    Raises ValueError on any validation failure.
    Returns the new PlanetPopulation row.
    """
    # Fetch the system to get planet definitions
    sys_result = await db.execute(
        select(System).where(System.hex_tile_id == hex_tile_id)
    )
    system = sys_result.scalar_one_or_none()
    if system is None or system.planets is None:
        raise ValueError(f"No system or no planets found for hex {hex_tile_id}")

    planets = system.planets
    if planet_slot < 0 or planet_slot >= len(planets):
        raise ValueError(
            f"Planet slot {planet_slot} out of range (0-{len(planets) - 1}) "
            f"for hex {hex_tile_id}"
        )

    planet = planets[planet_slot]
    planet_type = planet.get("type")
    cube_type = CUBE_TYPE_FOR_PLANET.get(planet_type)
    if cube_type is None:
        raise ValueError(f"Unknown planet type '{planet_type}' for slot {planet_slot}")

    # Enforce: only one cube per planet slot
    existing_result = await db.execute(
        select(PlanetPopulation).where(
            PlanetPopulation.hex_tile_id == hex_tile_id,
            PlanetPopulation.planet_slot == planet_slot,
        )
    )
    existing = existing_result.scalar_one_or_none()
    if existing is not None:
        raise ValueError(
            f"Planet slot {planet_slot} on hex {hex_tile_id} is already occupied"
        )

    # Deduct cube from player's supply.
    # With Orbital/Morphogenesis tech, the player may place any matching cube
    # type from their supply; without it the cube type must match the planet.
    res_result = await db.execute(
        select(PlayerResources).where(PlayerResources.player_id == player_id)
    )
    resources = res_result.scalar_one_or_none()
    if resources is None:
        raise ValueError("Player has no resources record")

    cubes = dict(resources.population_cubes)

    if ignore_type_match:
        # Use the cube type with the most available, to mirror sensible default
        # AI behaviour; or fall back to the planet's own type if possible.
        chosen_type = cube_type if cubes.get(cube_type, 0) > 0 else next(
            (t for t in ("money", "science", "materials") if cubes.get(t, 0) > 0),
            None,
        )
        if chosen_type is None:
            raise ValueError("No population cubes remaining in supply")
        actual_cube_type = chosen_type
    else:
        actual_cube_type = cube_type
        available = cubes.get(actual_cube_type, 0)
        if available <= 0:
            raise ValueError(
                f"No {actual_cube_type} cubes remaining in supply to place on "
                f"a {planet_type} planet"
            )

    cubes[actual_cube_type] = cubes.get(actual_cube_type, 0) - 1
    resources.population_cubes = cubes
    await db.flush()

    # Place the cube on the board
    population = PlanetPopulation(
        hex_tile_id=hex_tile_id,
        planet_slot=planet_slot,
        population_type=actual_cube_type,
        owner_player_id=player_id,
    )
    db.add(population)
    await db.flush()
    return population


# ---------------------------------------------------------------------------
# COLONIZE action
# ---------------------------------------------------------------------------

async def execute_colonize(
    db: AsyncSession,
    game_id: int,
    player_id: int,
    hex_tile_id: int,
    planet_slot: int,
) -> dict:
    """Execute a COLONIZE action.

    Requires at least one colony ship token in the player's supply.
    The colony ship token is consumed (decremented) on use.

    Colony ships are supply tokens (PlayerResources.colony_ships), NOT
    physical Ship records on the map.

    Players with the Orbital or Morphogenesis technology may place any
    cube type on any planet type.

    Returns a summary dict.
    Raises ValueError on validation failure.
    """
    # Validate hex exists, is explored, and is owned by the player
    hex_result = await db.execute(
        select(HexTile).where(HexTile.id == hex_tile_id)
    )
    hex_tile = hex_result.scalar_one_or_none()
    if hex_tile is None:
        raise ValueError(f"Hex tile {hex_tile_id} not found")
    if hex_tile.game_id != game_id:
        raise ValueError(f"Hex tile {hex_tile_id} does not belong to this game")
    if not hex_tile.is_explored:
        raise ValueError(f"Hex {hex_tile_id} has not been explored yet")
    if hex_tile.owner_player_id != player_id:
        raise ValueError(
            f"Hex {hex_tile_id} is not owned by you — "
            "you must control a system to colonize it"
        )

    # Require and consume a colony ship token from the player's supply.
    # Planta faction does not use colony ships (faction ability: Spread).
    player_result = await db.execute(select(Player).where(Player.id == player_id))
    player_obj = player_result.scalar_one_or_none()
    is_planta = player_obj is not None and player_obj.faction_id == "planta"

    res_result = await db.execute(
        select(PlayerResources).where(PlayerResources.player_id == player_id)
    )
    resources = res_result.scalar_one_or_none()
    if resources is None:
        raise ValueError("Player has no resources record")
    if not is_planta:
        if resources.colony_ships <= 0:
            raise ValueError(
                "No colony ship available — you need a colony ship token to colonize"
            )
        resources.colony_ships -= 1
        await db.flush()

    # Check for Orbital/Morphogenesis tech (allows cross-type colonization)
    flexible = await _player_has_tech(db, player_id, _ORBITAL_TECHS)

    # Place the population cube (validates planet slot, cube type, supply)
    population = await _validate_and_place_cube(
        db, player_id, hex_tile_id, planet_slot, ignore_type_match=flexible
    )

    sys_result = await db.execute(
        select(System).where(System.hex_tile_id == hex_tile_id)
    )
    system = sys_result.scalar_one_or_none()
    planet_type = system.planets[planet_slot]["type"] if system else "unknown"
    is_advanced = system.planets[planet_slot].get("advanced", False) if system else False

    return {
        "hex_tile_id": hex_tile_id,
        "planet_slot": planet_slot,
        "cube_type": population.population_type,
        "planet_type": planet_type,
        "is_advanced": is_advanced,
        "colony_ship_consumed": not is_planta,
    }


# ---------------------------------------------------------------------------
# Population growth via INFLUENCE
# ---------------------------------------------------------------------------

async def execute_population_growth(
    db: AsyncSession,
    game_id: int,
    player_id: int,
    hex_tile_id: int,
    planet_slot: int,
) -> dict:
    """Place a population cube on an owned hex via the INFLUENCE action.

    No colony ship required — this represents growing the population through
    administrative influence rather than sending colonists.

    Players with Orbital/Morphogenesis tech may use any cube type.

    Returns a summary dict.
    Raises ValueError on validation failure.
    """
    hex_result = await db.execute(
        select(HexTile).where(HexTile.id == hex_tile_id)
    )
    hex_tile = hex_result.scalar_one_or_none()
    if hex_tile is None:
        raise ValueError(f"Hex tile {hex_tile_id} not found")
    if hex_tile.game_id != game_id:
        raise ValueError(f"Hex tile {hex_tile_id} does not belong to this game")
    if not hex_tile.is_explored:
        raise ValueError(f"Hex {hex_tile_id} has not been explored yet")
    if hex_tile.owner_player_id != player_id:
        raise ValueError(f"Hex {hex_tile_id} is not owned by you")

    flexible = await _player_has_tech(db, player_id, _ORBITAL_TECHS)
    population = await _validate_and_place_cube(
        db, player_id, hex_tile_id, planet_slot, ignore_type_match=flexible
    )

    sys_result = await db.execute(
        select(System).where(System.hex_tile_id == hex_tile_id)
    )
    system = sys_result.scalar_one_or_none()
    planet_type = system.planets[planet_slot]["type"] if system else "unknown"
    is_advanced = system.planets[planet_slot].get("advanced", False) if system else False

    return {
        "hex_tile_id": hex_tile_id,
        "planet_slot": planet_slot,
        "cube_type": population.population_type,
        "planet_type": planet_type,
        "is_advanced": is_advanced,
        "colony_ship_consumed": False,
    }


# ---------------------------------------------------------------------------
# Influence withdrawal (unclaming a sector)
# ---------------------------------------------------------------------------

async def execute_withdraw_influence(
    db: AsyncSession,
    game_id: int,
    player_id: int,
    hex_tile_id: int,
) -> dict:
    """Remove an influence disc from a sector the player controls.

    Rules:
    - The player must own the hex (owner_player_id == player_id).
    - Homeworld and starting_sector tiles cannot be withdrawn.
    - All population cubes on the hex are removed and returned to supply.
    - All structures (Orbitals, Monoliths) on the hex are removed.
    - The influence disc returns to the player's available pool.
    - Sector ownership is set to None.

    Returns a summary dict.
    Raises ValueError on validation failure.
    """
    from app.models.hex_tile import TileType

    hex_result = await db.execute(select(HexTile).where(HexTile.id == hex_tile_id))
    hex_tile = hex_result.scalar_one_or_none()
    if hex_tile is None:
        raise ValueError(f"Hex tile {hex_tile_id} not found")
    if hex_tile.game_id != game_id:
        raise ValueError(f"Hex tile {hex_tile_id} does not belong to this game")
    if hex_tile.owner_player_id != player_id:
        raise ValueError(
            f"Hex {hex_tile_id} is not controlled by you — cannot withdraw influence"
        )
    if hex_tile.tile_type in (TileType.homeworld, TileType.starting_sector):
        raise ValueError(
            "Cannot withdraw influence from your home system"
        )

    # Remove population cubes and return to supply
    cubes_removed = await remove_population_from_hex(db, hex_tile_id)

    # Remove structures from the hex
    structures_removed = await _remove_structures_from_hex(db, hex_tile_id)

    # Return influence disc to player's available pool
    res_result = await db.execute(
        select(PlayerResources).where(PlayerResources.player_id == player_id)
    )
    resources = res_result.scalar_one_or_none()
    if resources is not None:
        # Decrement used count (disc returns from board to supply)
        resources.influence_discs_used = max(0, resources.influence_discs_used - 1)

    # Relinquish ownership
    hex_tile.owner_player_id = None
    await db.flush()

    return {
        "hex_tile_id": hex_tile_id,
        "cubes_returned": cubes_removed,
        "structures_removed": structures_removed,
        "disc_returned": True,
    }


# ---------------------------------------------------------------------------
# Orbital placement
# ---------------------------------------------------------------------------

async def execute_place_orbital(
    db: AsyncSession,
    game_id: int,
    player_id: int,
    hex_tile_id: int,
) -> dict:
    """Place an Orbital structure on a sector the player controls.

    Requirements:
    - Player must control the hex.
    - Player must own the "orbital" or "morphogenesis" technology.
    - Only one Orbital per hex is allowed.

    Returns a summary dict.
    Raises ValueError on validation failure.
    """
    hex_result = await db.execute(select(HexTile).where(HexTile.id == hex_tile_id))
    hex_tile = hex_result.scalar_one_or_none()
    if hex_tile is None:
        raise ValueError(f"Hex tile {hex_tile_id} not found")
    if hex_tile.game_id != game_id:
        raise ValueError(f"Hex tile {hex_tile_id} does not belong to this game")
    if hex_tile.owner_player_id != player_id:
        raise ValueError(
            f"Hex {hex_tile_id} is not controlled by you — cannot place Orbital"
        )

    has_orbital_tech = await _player_has_tech(db, player_id, _ORBITAL_TECHS)
    if not has_orbital_tech:
        raise ValueError(
            "You need the Orbital technology to place an Orbital structure"
        )

    # Enforce: only one orbital per hex
    existing = await db.execute(
        select(HexStructure).where(
            HexStructure.hex_tile_id == hex_tile_id,
            HexStructure.structure_type == "orbital",
        )
    )
    if existing.scalar_one_or_none() is not None:
        raise ValueError(f"An Orbital is already placed on hex {hex_tile_id}")

    structure = HexStructure(
        hex_tile_id=hex_tile_id,
        owner_player_id=player_id,
        structure_type="orbital",
    )
    db.add(structure)
    await db.flush()

    return {
        "hex_tile_id": hex_tile_id,
        "structure_type": "orbital",
        "vp_at_game_end": STRUCTURE_VP["orbital"],
    }


async def place_orbital_from_discovery(
    db: AsyncSession,
    player_id: int,
    hex_tile_id: int,
) -> HexStructure | None:
    """Place an Orbital structure from a discovery tile effect.

    Called by the exploration service when a discovery tile with
    effect_type == "orbital" is drawn.  No tech requirement — the
    discovery tile IS the award.  Returns the HexStructure created, or
    None if the player does not control the hex (graceful skip).
    """
    hex_result = await db.execute(select(HexTile).where(HexTile.id == hex_tile_id))
    hex_tile = hex_result.scalar_one_or_none()
    if hex_tile is None or hex_tile.owner_player_id != player_id:
        # Player does not control the sector yet; store orbital for later or skip
        return None

    # Skip if an orbital is already present (prevents duplicate VP when
    # multiple orbital discovery tiles are drawn on the same sector).
    existing = await db.execute(
        select(HexStructure).where(
            HexStructure.hex_tile_id == hex_tile_id,
            HexStructure.structure_type == "orbital",
        )
    )
    if existing.scalar_one_or_none() is not None:
        return None

    structure = HexStructure(
        hex_tile_id=hex_tile_id,
        owner_player_id=player_id,
        structure_type="orbital",
    )
    db.add(structure)
    await db.flush()
    return structure


# ---------------------------------------------------------------------------
# Monolith placement
# ---------------------------------------------------------------------------

async def execute_place_monolith(
    db: AsyncSession,
    game_id: int,
    player_id: int,
    hex_tile_id: int,
) -> dict:
    """Place a Monolith structure on a sector the player controls.

    Requirements:
    - Player must control the hex.
    - Player must own the "monolith" ancient technology.
    - Only one Monolith per hex is allowed.

    Returns a summary dict.
    Raises ValueError on validation failure.
    """
    hex_result = await db.execute(select(HexTile).where(HexTile.id == hex_tile_id))
    hex_tile = hex_result.scalar_one_or_none()
    if hex_tile is None:
        raise ValueError(f"Hex tile {hex_tile_id} not found")
    if hex_tile.game_id != game_id:
        raise ValueError(f"Hex tile {hex_tile_id} does not belong to this game")
    if hex_tile.owner_player_id != player_id:
        raise ValueError(
            f"Hex {hex_tile_id} is not controlled by you — cannot place Monolith"
        )

    has_monolith_tech = await _player_has_tech(db, player_id, frozenset({"monolith"}))
    if not has_monolith_tech:
        raise ValueError(
            "You need the Monolith ancient technology to place a Monolith"
        )

    # Enforce: only one monolith per hex
    existing = await db.execute(
        select(HexStructure).where(
            HexStructure.hex_tile_id == hex_tile_id,
            HexStructure.structure_type == "monolith",
        )
    )
    if existing.scalar_one_or_none() is not None:
        raise ValueError(f"A Monolith is already placed on hex {hex_tile_id}")

    structure = HexStructure(
        hex_tile_id=hex_tile_id,
        owner_player_id=player_id,
        structure_type="monolith",
    )
    db.add(structure)
    await db.flush()

    return {
        "hex_tile_id": hex_tile_id,
        "structure_type": "monolith",
        "vp_at_game_end": STRUCTURE_VP["monolith"],
    }


# ---------------------------------------------------------------------------
# Structure scoring
# ---------------------------------------------------------------------------

async def count_structures_vp(db: AsyncSession, player_id: int) -> int:
    """Return total VP from all Orbital and Monolith structures owned by the player."""
    result = await db.execute(
        select(HexStructure).where(HexStructure.owner_player_id == player_id)
    )
    structures = list(result.scalars().all())
    return sum(STRUCTURE_VP.get(s.structure_type, 0) for s in structures)


async def get_structures_for_tile(db: AsyncSession, hex_tile_id: int) -> list[HexStructure]:
    """Return all HexStructure rows for a given tile."""
    result = await db.execute(
        select(HexStructure).where(HexStructure.hex_tile_id == hex_tile_id)
    )
    return list(result.scalars().all())


async def _remove_structures_from_hex(db: AsyncSession, hex_tile_id: int) -> int:
    """Remove all structures from a hex tile.  Returns the count removed."""
    result = await db.execute(
        select(HexStructure).where(HexStructure.hex_tile_id == hex_tile_id)
    )
    structures = list(result.scalars().all())
    await db.execute(
        delete(HexStructure).where(HexStructure.hex_tile_id == hex_tile_id)
    )
    await db.flush()
    return len(structures)


# ---------------------------------------------------------------------------
# Colony income calculation
# ---------------------------------------------------------------------------

async def calculate_colony_income(
    db: AsyncSession, player_id: int
) -> dict[str, int]:
    """Calculate resource income from all population cubes owned by the player.

    Returns {"money": N, "science": N, "materials": N}.
    Advanced planets contribute 2 of their resource type; regular contribute 1.
    """
    pop_result = await db.execute(
        select(PlanetPopulation).where(PlanetPopulation.owner_player_id == player_id)
    )
    populations = list(pop_result.scalars().all())

    income: dict[str, int] = {"money": 0, "science": 0, "materials": 0}

    for pop in populations:
        sys_result = await db.execute(
            select(System).where(System.hex_tile_id == pop.hex_tile_id)
        )
        system = sys_result.scalar_one_or_none()
        if system is None or system.planets is None:
            continue
        if pop.planet_slot >= len(system.planets):
            continue

        planet = system.planets[pop.planet_slot]
        ptype = planet.get("type")
        if ptype not in income:
            continue
        multiplier = 2 if planet.get("advanced") else 1
        income[ptype] += multiplier

    return income


# ---------------------------------------------------------------------------
# Colony disc count (for influence upkeep)
# ---------------------------------------------------------------------------

async def count_colony_discs_for_player(db: AsyncSession, player_id: int) -> int:
    """Return the number of influence discs the player has placed as colony hexes.

    Homeworld and starting_sector tiles are the player's starting empire and do
    not cost additional influence maintenance.  Only inner/outer/galactic_center
    tiles explicitly claimed via INFLUENCE count toward the upkeep maintenance.
    """
    from app.models.hex_tile import TileType

    result = await db.execute(
        select(HexTile).where(
            HexTile.owner_player_id == player_id,
            HexTile.tile_type.in_([
                TileType.inner,
                TileType.outer,
                TileType.galactic_center,
            ]),
        )
    )
    owned = list(result.scalars().all())
    return len(owned)


# ---------------------------------------------------------------------------
# Population removal (for combat and bankruptcy)
# ---------------------------------------------------------------------------

async def remove_population_from_hex(db: AsyncSession, hex_tile_id: int) -> int:
    """Remove all population cubes from a hex tile and return them to their owners' supplies.

    Used when an attacker captures a hex (combat) or a player withdraws influence.

    Returns the number of cubes removed.
    """
    pop_result = await db.execute(
        select(PlanetPopulation).where(PlanetPopulation.hex_tile_id == hex_tile_id)
    )
    populations = list(pop_result.scalars().all())

    # Return cubes to each owner's supply
    for pop in populations:
        res_result = await db.execute(
            select(PlayerResources).where(PlayerResources.player_id == pop.owner_player_id)
        )
        resources = res_result.scalar_one_or_none()
        if resources is not None:
            cubes = dict(resources.population_cubes)
            cubes[pop.population_type] = cubes.get(pop.population_type, 0) + 1
            resources.population_cubes = cubes

    # Delete all population cubes from the hex
    await db.execute(
        delete(PlanetPopulation).where(PlanetPopulation.hex_tile_id == hex_tile_id)
    )
    await db.flush()
    return len(populations)


async def remove_one_colony_for_bankruptcy(
    db: AsyncSession, player_id: int
) -> bool:
    """Remove the player's influence disc from one claimed hex during bankruptcy.

    Only considers inner/outer/galactic_center hexes (explicitly claimed via
    INFLUENCE) — homeworld and starting_sector tiles cannot be relinquished via
    bankruptcy.

    Removes population cubes and structures from that hex and returns cubes to supply.
    Returns True if a hex was removed, False if the player has no eligible colonies.
    """
    from app.models.hex_tile import TileType

    result = await db.execute(
        select(HexTile).where(
            HexTile.owner_player_id == player_id,
            HexTile.tile_type.in_([
                TileType.inner,
                TileType.outer,
                TileType.galactic_center,
            ]),
        ).limit(1)
    )
    hex_tile = result.scalar_one_or_none()
    if hex_tile is None:
        return False

    # Remove all population from that hex and return cubes to supply
    await remove_population_from_hex(db, hex_tile.id)

    # Remove structures (orbitals, monoliths) from hex
    await _remove_structures_from_hex(db, hex_tile.id)

    # Relinquish ownership and return influence disc
    res_result = await db.execute(
        select(PlayerResources).where(PlayerResources.player_id == player_id)
    )
    resources = res_result.scalar_one_or_none()
    if resources is not None:
        resources.influence_discs_used = max(0, resources.influence_discs_used - 1)

    hex_tile.owner_player_id = None
    await db.flush()
    return True
