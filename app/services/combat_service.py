"""Combat service — implements the Eclipse combat resolution system.

Combat sequence per round:
  1. Missile phase: ships with missiles fire in descending initiative order.
  2. Cannon phase: ships with cannons fire in descending initiative order.
  3. Damage is applied simultaneously within each weapon phase.
  4. Ships with hp_remaining <= 0 are destroyed and removed from the board.
  5. Repeat until one side is eliminated or max rounds reached.

Hit formula (per plan): 1d6 + attacker computer_accuracy - defender shield_value >= 6.
  - natural 6 base needed; computer makes hitting easier, shield makes it harder.

Post-ship-combat sequence (Task 14):
  - Population attack: surviving cannons fire at enemy population cubes (no shields).
  - Sector claim: winning player places an influence disc on the sector if available.
  - End-of-phase repair: all surviving ships restored to max HP.

Multi-player battle ordering (Task 14):
  - Sectors with ancients AND players: players fight ancients together first.
  - After ancients cleared: surviving players fight each other by turn_order.
  - 3+ players: sequential 1v1 battles until one player remains.

Reputation tile rewards (rules-accurate):
  - 1 reputation tile per enemy player ship destroyed.
  - 2 reputation tiles per Ancient or GCDS ship destroyed.
  Reputation tiles replace direct VP-per-kill scoring.  Their VP values are
  revealed only at end-game scoring.
  Only DESTROYED ships earn reputation tiles; retreated ships do not.
  Combat draws (both sides alive after max rounds) award NO reputation tiles.

Retreat consequences (rules-accurate):
  - Retreat moves a ship before combat resolves; the ship is no longer on the
    contested hex when _resolve_combat_at_hex runs.
  - No reputation tiles are awarded for ships that retreated — only for ships
    that were destroyed.
  - If ALL ships of a player retreat from a contested hex, that player does not
    participate in combat and earns no reputation tiles from that hex.

VP separation:
  - Discovery tiles award vp_awarded (stored on DiscoveryTile) for future
    direct-VP effects; currently the only VP-bearing discovery tile is orbital,
    whose VP is tracked via HexStructure (structure_vp) rather than vp_awarded.
  - Combat earns reputation tiles (GameReputationTile) which are summed at
    game-end scoring (reputation_vp); never via direct vp_count mutation.

GCDS: special ancient ship (ship_type="gcds") with powerful weapon and shield stats.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.data.npc_blueprints import NPC_BLUEPRINTS
from app.data.ship_parts import ComponentCategory, get_component, get_ship_type
from app.models.combat_log import CombatLog
from app.models.enums import GamePhase
from app.models.game import Game
from app.models.hex_tile import HexTile
from app.models.ship import Ship
from app.models.ship_blueprint import ShipBlueprint
from app.services.diplomacy_service import are_in_active_diplomacy
from app.services.movement_service import are_hexes_wormhole_connected

MAX_COMBAT_ROUNDS = 10


# ---------------------------------------------------------------------------
# Combat stats dataclasses
# ---------------------------------------------------------------------------

@dataclass
class WeaponShot:
    """A single weapon's firing stats."""
    weapon_type: str        # "cannon" or "missile"
    damage: int             # damage dealt on hit
    fires_first: bool       # True for missiles (fire before cannons)


@dataclass
class CombatShipStats:
    """Computed combat statistics for a ship participating in a battle."""
    ship_id: int
    player_id: int | None   # None for ancient/GCDS ships
    ship_type: str
    max_hp: int
    current_hp: int
    initiative: int         # base_initiative + computer_accuracy (per plan)
    computer_accuracy: int  # added to attack roll
    shield_value: int       # subtracted from attacker's roll
    weapons: list[WeaponShot] = field(default_factory=list)
    is_ancient: bool = False


# ---------------------------------------------------------------------------
# Ancient / GCDS predefined stats
# ---------------------------------------------------------------------------

def _ancient_interceptor_stats(ship: Ship) -> CombatShipStats:
    """Stats for a generic ancient interceptor-class ship."""
    bp = NPC_BLUEPRINTS["ancient_cruiser"]
    computer_accuracy = bp.computer_bonus
    return CombatShipStats(
        ship_id=ship.id,
        player_id=None,
        ship_type=ship.ship_type,
        max_hp=bp.base_hull,
        current_hp=ship.hp_remaining,
        initiative=bp.initiative + computer_accuracy,
        computer_accuracy=computer_accuracy,
        shield_value=bp.shield_bonus,
        weapons=[WeaponShot("cannon", 2, False) for _ in bp.cannons],
        is_ancient=True,
    )


def _gcds_stats(ship: Ship) -> CombatShipStats:
    """Stats for the Galactic Center Defense System — a powerful guardian."""
    bp = NPC_BLUEPRINTS["gcds"]
    computer_accuracy = bp.computer_bonus
    return CombatShipStats(
        ship_id=ship.id,
        player_id=None,
        ship_type="gcds",
        max_hp=bp.base_hull,
        current_hp=ship.hp_remaining,
        initiative=bp.initiative + computer_accuracy,
        computer_accuracy=computer_accuracy,
        shield_value=bp.shield_bonus,
        weapons=[
            *[WeaponShot("missile", 4, True) for _ in bp.missiles],
            *[WeaponShot("cannon", 2, False) for _ in bp.cannons],
        ],
        is_ancient=True,
    )


def _guardian_stats(ship: Ship) -> CombatShipStats:
    """Stats for a Guardian ship defending an unused homeworld sector."""
    bp = NPC_BLUEPRINTS["guardian"]
    computer_accuracy = bp.computer_bonus
    return CombatShipStats(
        ship_id=ship.id,
        player_id=None,
        ship_type="guardian",
        max_hp=bp.base_hull,
        current_hp=ship.hp_remaining,
        initiative=bp.initiative + computer_accuracy,
        computer_accuracy=computer_accuracy,
        shield_value=bp.shield_bonus,
        weapons=[WeaponShot("cannon", 2, False) for _ in bp.cannons],
        is_ancient=True,
    )


def _get_ancient_combat_stats(ship: Ship) -> CombatShipStats:
    """Return hardcoded combat stats for any ancient/GCDS/guardian ship."""
    if ship.ship_type == "gcds":
        return _gcds_stats(ship)
    if ship.ship_type == "guardian":
        return _guardian_stats(ship)
    return _ancient_interceptor_stats(ship)


# ---------------------------------------------------------------------------
# Player ship stats (computed from blueprint)
# ---------------------------------------------------------------------------

async def get_ship_combat_stats(ship: Ship, db: AsyncSession) -> CombatShipStats:
    """Compute combat statistics for a ship.

    For player ships: reads the ShipBlueprint and derives stats from components.
    For ancient/GCDS ships: returns hardcoded predefined stats.
    """
    if ship.is_ancient or ship.player_id is None:
        return _get_ancient_combat_stats(ship)

    result = await db.execute(
        select(ShipBlueprint).where(
            ShipBlueprint.player_id == ship.player_id,
            ShipBlueprint.ship_type == ship.ship_type,
        )
    )
    blueprint = result.scalar_one_or_none()

    try:
        ship_type_def = get_ship_type(ship.ship_type)
        base_initiative = ship_type_def.base_initiative
        base_hp = ship_type_def.base_hp
    except KeyError:
        base_initiative = 1
        base_hp = 1

    computer_accuracy = 0
    shield_value = 0
    extra_hp = 0
    weapons: list[WeaponShot] = []

    if blueprint:
        for slot in blueprint.slots:
            if slot is None:
                continue
            try:
                comp = get_component(slot)
            except KeyError:
                continue
            if comp.category == ComponentCategory.computer:
                computer_accuracy += comp.accuracy
            elif comp.category == ComponentCategory.shield:
                shield_value += comp.shield
            elif comp.category == ComponentCategory.cannon:
                weapons.append(WeaponShot("cannon", comp.damage, False))
            elif comp.category == ComponentCategory.missile:
                weapons.append(WeaponShot("missile", comp.damage, True))
            elif comp.category == ComponentCategory.hull:
                extra_hp += comp.extra_hp

    initiative = base_initiative + computer_accuracy
    max_hp = base_hp + extra_hp

    return CombatShipStats(
        ship_id=ship.id,
        player_id=ship.player_id,
        ship_type=ship.ship_type,
        max_hp=max_hp,
        current_hp=ship.hp_remaining,
        initiative=initiative,
        computer_accuracy=computer_accuracy,
        shield_value=shield_value,
        weapons=weapons,
        is_ancient=False,
    )


# ---------------------------------------------------------------------------
# Hit resolution
# ---------------------------------------------------------------------------

def roll_attack(
    attacker_computer: int,
    defender_shield: int,
    rng: random.Random | None = None,
) -> tuple[int, bool]:
    """Roll 1d6 and determine if the attack hits.

    Hit if: 1d6 + attacker_computer - defender_shield >= 6.
    Returns (roll, hit).
    """
    r = rng or random
    roll = r.randint(1, 6)
    effective = roll + attacker_computer - defender_shield
    return roll, effective >= 6


def roll_attack_with_value(roll: int, attacker_computer: int, defender_shield: int) -> bool:
    """Deterministic version used in tests (pre-specified roll value)."""
    effective = roll + attacker_computer - defender_shield
    return effective >= 6


# ---------------------------------------------------------------------------
# Combat round resolution (in-memory)
# ---------------------------------------------------------------------------


def _pick_random_target(
    enemies: list[CombatShipStats],
    rng: random.Random | None = None,
) -> CombatShipStats | None:
    """Return a random surviving enemy, or None if all are destroyed."""
    alive = [e for e in enemies if e.current_hp > 0]
    r = rng or random
    return r.choice(alive) if alive else None


def resolve_combat_round(
    side_a: list[CombatShipStats],
    side_b: list[CombatShipStats],
    log_entries: list[dict[str, Any]],
    combat_round: int,
    rng: random.Random | None = None,
) -> None:
    """Resolve one combat round between side_a and side_b (modifies in place).

    Missile phase first (fires_first=True), then cannon phase.
    Damage within each phase is accumulated and applied simultaneously.
    Dead ships (hp <= 0) are skipped as shooters but still absorb damage until
    the simultaneous apply step at the end of each phase.
    """
    _rand = rng or random

    for phase_name, weapon_filter in [("missiles", True), ("cannons", False)]:
        # Collect all shots for this phase from both sides
        # damage_map: target_ship_id -> total damage accumulated this phase
        damage_map: dict[int, int] = {}
        shots_this_phase: list[dict[str, Any]] = []

        # Build ordered list of (shooter, enemies) by initiative desc
        all_shooters: list[tuple[CombatShipStats, list[CombatShipStats]]] = []
        for shooter in sorted(side_a + side_b, key=lambda s: s.initiative, reverse=True):
            if shooter.current_hp <= 0:
                continue
            enemies = side_b if shooter in side_a else side_a
            all_shooters.append((shooter, enemies))

        for shooter, enemies in all_shooters:
            if shooter.current_hp <= 0:
                continue
            for weapon in shooter.weapons:
                if weapon.fires_first != weapon_filter:
                    continue
                target = _pick_random_target(enemies, _rand)
                if target is None:
                    break  # no valid targets
                roll, hit = roll_attack(shooter.computer_accuracy, target.shield_value, _rand)
                damage_dealt = weapon.damage if hit else 0
                if hit:
                    damage_map[target.ship_id] = damage_map.get(target.ship_id, 0) + damage_dealt
                shots_this_phase.append({
                    "round": combat_round,
                    "phase": phase_name,
                    "shooter_ship_id": shooter.ship_id,
                    "target_ship_id": target.ship_id,
                    "roll": roll,
                    "computer": shooter.computer_accuracy,
                    "shield": target.shield_value,
                    "hit": hit,
                    "damage": damage_dealt,
                })

        log_entries.extend(shots_this_phase)

        # Apply simultaneous damage
        all_ships = {s.ship_id: s for s in side_a + side_b}
        for ship_id, total_damage in damage_map.items():
            ship_stats = all_ships[ship_id]
            hp_before = ship_stats.current_hp
            ship_stats.current_hp = max(0, hp_before - total_damage)
            log_entries.append({
                "round": combat_round,
                "event": "damage",
                "ship_id": ship_id,
                "hp_before": hp_before,
                "hp_after": ship_stats.current_hp,
                "destroyed": ship_stats.current_hp == 0,
            })


def _sides_both_alive(
    side_a: list[CombatShipStats], side_b: list[CombatShipStats]
) -> bool:
    return any(s.current_hp > 0 for s in side_a) and any(s.current_hp > 0 for s in side_b)


def run_full_combat(
    side_a: list[CombatShipStats],
    side_b: list[CombatShipStats],
    rng: random.Random | None = None,
) -> list[dict[str, Any]]:
    """Run combat between side_a and side_b to completion.

    Returns the list of log_entries describing every event.
    Max MAX_COMBAT_ROUNDS rounds to prevent infinite loops.
    """
    log_entries: list[dict[str, Any]] = []
    for combat_round in range(1, MAX_COMBAT_ROUNDS + 1):
        if not _sides_both_alive(side_a, side_b):
            break
        resolve_combat_round(side_a, side_b, log_entries, combat_round, rng)

    # Determine winner: draw if neither side eliminated, or both eliminated simultaneously
    a_survivors = [s for s in side_a if s.current_hp > 0]
    b_survivors = [s for s in side_b if s.current_hp > 0]
    if a_survivors and not b_survivors:
        winner = "side_a"
    elif b_survivors and not a_survivors:
        winner = "side_b"
    else:
        winner = "draw"  # both alive (max rounds reached) or both dead simultaneously
    log_entries.append({"event": "combat_end", "winner": winner})
    return log_entries


# ---------------------------------------------------------------------------
# Reputation tile reward helpers
# ---------------------------------------------------------------------------

def count_reputation_tiles_for_kills(destroyed_ships: list[CombatShipStats]) -> int:
    """Count reputation tiles earned for destroying ships.

    Rules-accurate (Task 13):
    - 1 reputation tile per enemy player ship destroyed.
    - 2 reputation tiles per Ancient or GCDS ship destroyed.
    """
    count = 0
    for ship in destroyed_ships:
        if ship.is_ancient:
            count += 2
        else:
            count += 1
    return count



# ---------------------------------------------------------------------------
# DB: find contested hexes
# ---------------------------------------------------------------------------

async def find_contested_hex_ids(game_id: int, db: AsyncSession) -> list[int]:
    """Return hex_tile_ids where ships from 2+ factions are present."""
    result = await db.execute(
        select(Ship).where(Ship.game_id == game_id, Ship.hex_tile_id.isnot(None))
    )
    ships = list(result.scalars().all())

    # Group by hex_tile_id, then check faction diversity
    hex_ships: dict[int, list[Ship]] = {}
    for ship in ships:
        if ship.hex_tile_id is not None:
            hex_ships.setdefault(ship.hex_tile_id, []).append(ship)

    contested = []
    for hex_id, hex_ship_list in hex_ships.items():
        factions = set()
        for ship in hex_ship_list:
            factions.add("npc" if ship.player_id is None else str(ship.player_id))
        if len(factions) >= 2:
            contested.append(hex_id)

    return contested


# ---------------------------------------------------------------------------
# Post-combat: population attack
# ---------------------------------------------------------------------------

async def attack_population_in_hex(
    db: AsyncSession,
    hex_tile_id: int,
    winner_player_id: int,
    survivor_stats: list[CombatShipStats],
    log_entries: list[dict[str, Any]],
    rng: random.Random | None = None,
) -> int:
    """Attack enemy population cubes using the winner's surviving cannons.

    Rules-accurate (Task 14):
    - After winning ship combat, each surviving cannon fires at an enemy cube.
    - Roll: 1d6 + computer >= 6 (no shields for population defense).
    - Each hit removes one population cube and returns it to the former owner.
    - Missiles do NOT attack population in standard rules.
    Returns the number of cubes destroyed.
    """
    from app.models.planet_population import PlanetPopulation
    from app.models.player_resources import PlayerResources

    result = await db.execute(
        select(PlanetPopulation).where(PlanetPopulation.hex_tile_id == hex_tile_id)
    )
    all_cubes = list(result.scalars().all())
    enemy_cubes = [c for c in all_cubes if c.owner_player_id != winner_player_id]

    if not enemy_cubes:
        return 0

    cubes_killed = 0
    cube_idx = 0

    for ship_stats in survivor_stats:
        if ship_stats.current_hp <= 0:
            continue
        for weapon in ship_stats.weapons:
            if weapon.fires_first:
                continue  # missiles don't attack population
            if cube_idx >= len(enemy_cubes):
                break

            target_cube = enemy_cubes[cube_idx]
            roll, hit = roll_attack(ship_stats.computer_accuracy, 0, rng)  # no shields

            log_entries.append({
                "event": "population_attack",
                "ship_id": ship_stats.ship_id,
                "target_player_id": target_cube.owner_player_id,
                "planet_slot": target_cube.planet_slot,
                "roll": roll,
                "computer": ship_stats.computer_accuracy,
                "hit": hit,
            })

            if hit:
                res_result = await db.execute(
                    select(PlayerResources).where(
                        PlayerResources.player_id == target_cube.owner_player_id
                    )
                )
                resources = res_result.scalar_one_or_none()
                if resources is None:
                    # No supply record — remove the cube from the board anyway
                    # since it was hit; supply restoration is not possible.
                    await db.delete(target_cube)
                    cubes_killed += 1
                    cube_idx += 1
                    continue
                cubes = dict(resources.population_cubes)
                cube_type = target_cube.population_type
                cubes[cube_type] = cubes.get(cube_type, 0) + 1
                resources.population_cubes = cubes

                log_entries.append({
                    "event": "population_cube_removed",
                    "hex_tile_id": hex_tile_id,
                    "planet_slot": target_cube.planet_slot,
                    "owner_player_id": target_cube.owner_player_id,
                    "cube_type": target_cube.population_type,
                })

                await db.delete(target_cube)
                cubes_killed += 1
                cube_idx += 1  # advance to next cube
            # On a miss, try the same cube again with the next cannon

    if cubes_killed > 0:
        await db.flush()

    return cubes_killed


# ---------------------------------------------------------------------------
# Post-combat: sector claim
# ---------------------------------------------------------------------------

async def claim_sector_after_combat(
    db: AsyncSession,
    hex_tile_id: int,
    winner_player_id: int,
    log_entries: list[dict[str, Any]],
) -> bool:
    """Claim the sector for the combat winner if they have an influence disc.

    Rules-accurate (Task 14):
    - If the winner already owns the sector, no change.
    - If another player owns the sector, their disc is returned before claiming.
    - The winner must have at least one available influence disc.
    Returns True if the sector was claimed or transferred.
    """
    from app.models.player_resources import PlayerResources

    result = await db.execute(select(HexTile).where(HexTile.id == hex_tile_id))
    hex_tile = result.scalar_one_or_none()
    if hex_tile is None:
        return False

    if hex_tile.owner_player_id == winner_player_id:
        return False  # already owned by winner

    res_result = await db.execute(
        select(PlayerResources).where(PlayerResources.player_id == winner_player_id)
    )
    winner_resources = res_result.scalar_one_or_none()
    if winner_resources is None:
        return False

    available_discs = (
        winner_resources.influence_discs_total - winner_resources.influence_discs_used
    )
    if available_discs <= 0:
        log_entries.append({
            "event": "sector_claim_failed",
            "hex_tile_id": hex_tile_id,
            "winner_player_id": winner_player_id,
            "reason": "no_influence_discs",
        })
        return False

    # Return the previous owner's disc, remove their population and structures
    previous_owner_id = hex_tile.owner_player_id
    if previous_owner_id is not None:
        prev_res_result = await db.execute(
            select(PlayerResources).where(PlayerResources.player_id == previous_owner_id)
        )
        prev_resources = prev_res_result.scalar_one_or_none()
        if prev_resources is not None:
            prev_resources.influence_discs_used = max(
                0, prev_resources.influence_discs_used - 1
            )
        from app.services.colony_service import (
            _remove_structures_from_hex,
            remove_population_from_hex,
        )
        await remove_population_from_hex(db, hex_tile_id)
        await _remove_structures_from_hex(db, hex_tile_id)

    hex_tile.owner_player_id = winner_player_id
    winner_resources.influence_discs_used += 1

    log_entries.append({
        "event": "sector_claimed",
        "hex_tile_id": hex_tile_id,
        "winner_player_id": winner_player_id,
        "previous_owner_id": previous_owner_id,
    })

    await db.flush()
    return True


# ---------------------------------------------------------------------------
# End-of-phase: repair all surviving ships
# ---------------------------------------------------------------------------

async def repair_all_ships_after_combat(
    game_id: int,
    db: AsyncSession,
) -> int:
    """Restore all surviving ships to their maximum HP after the combat phase.

    Called at the end of resolve_combat_for_game. Ships destroyed in combat
    (hex_tile_id=None) are skipped. Returns the number of ships repaired.
    """
    result = await db.execute(
        select(Ship).where(
            Ship.game_id == game_id,
            Ship.hex_tile_id.isnot(None),
            Ship.hp_remaining > 0,
        )
    )
    ships = list(result.scalars().all())

    repaired = 0
    for ship in ships:
        if ship.is_ancient:
            blueprint = NPC_BLUEPRINTS.get(ship.ship_type or "")
            max_hp = blueprint.base_hull if blueprint else 1
        else:
            try:
                ship_type_def = get_ship_type(ship.ship_type)
                base_hp = ship_type_def.base_hp
            except KeyError:
                base_hp = 1

            extra_hp = 0
            if ship.player_id is not None:
                bp_result = await db.execute(
                    select(ShipBlueprint).where(
                        ShipBlueprint.player_id == ship.player_id,
                        ShipBlueprint.ship_type == ship.ship_type,
                    )
                )
                blueprint = bp_result.scalar_one_or_none()
                if blueprint:
                    for slot in blueprint.slots:
                        if slot is None:
                            continue
                        try:
                            comp = get_component(slot)
                            if comp.category == ComponentCategory.hull:
                                extra_hp += comp.extra_hp
                        except KeyError:
                            continue

            max_hp = base_hp + extra_hp

        if ship.hp_remaining < max_hp:
            ship.hp_remaining = max_hp
            repaired += 1

    if repaired > 0:
        await db.flush()

    return repaired


# ---------------------------------------------------------------------------
# DB: run a single two-sided battle
# ---------------------------------------------------------------------------

async def _run_single_battle(
    game_id: int,
    hex_tile_id: int,
    round_number: int,
    side_a_ships: list[Ship],
    side_b_ships: list[Ship],
    db: AsyncSession,
) -> CombatLog:
    """Run one two-sided battle, persist results, and return a CombatLog record."""
    side_a_stats = [await get_ship_combat_stats(s, db) for s in side_a_ships]
    side_b_stats = [await get_ship_combat_stats(s, db) for s in side_b_ships]

    log_entries = run_full_combat(side_a_stats, side_b_stats)

    # Determine attacker (first player in side_a)
    attacker_id: int | None = None
    for stats in side_a_stats:
        if stats.player_id is not None:
            attacker_id = stats.player_id
            break

    # Determine winner player_id
    a_survivors = [s for s in side_a_stats if s.current_hp > 0]
    b_survivors = [s for s in side_b_stats if s.current_hp > 0]

    winner_player_id: int | None = None
    if a_survivors and not b_survivors:
        for s in a_survivors:
            if s.player_id is not None:
                winner_player_id = s.player_id
                break
    elif b_survivors and not a_survivors:
        for s in b_survivors:
            if s.player_id is not None:
                winner_player_id = s.player_id
                break

    await _apply_combat_results(
        side_a_stats=side_a_stats,
        side_b_stats=side_b_stats,
        side_a_ships=side_a_ships,
        side_b_ships=side_b_ships,
        db=db,
        game_id=game_id,
    )

    combat_log = CombatLog(
        game_id=game_id,
        hex_tile_id=hex_tile_id,
        round_number=round_number,
        attacker_id=attacker_id,
        winner_player_id=winner_player_id,
        log_entries=log_entries,
    )
    db.add(combat_log)
    await db.flush()
    return combat_log


# ---------------------------------------------------------------------------
# DB: resolve all combat for a single hex sector
# ---------------------------------------------------------------------------

async def _resolve_combat_at_hex(
    game_id: int,
    hex_tile_id: int,
    round_number: int,
    db: AsyncSession,
) -> list[CombatLog]:
    """Resolve all battles in one hex sector. Returns list of CombatLog records.

    Battle ordering (Task 14):
    1. All players fight ancients together (if ancients present).
    2. Surviving players fight each other 1v1 sorted by player_id ascending.
    3. After final battle: population attack + sector claim by winner.
    """
    result = await db.execute(
        select(Ship).where(Ship.game_id == game_id, Ship.hex_tile_id == hex_tile_id)
    )
    ships = list(result.scalars().all())

    player_ships: dict[int, list[Ship]] = {}
    ancient_ships: list[Ship] = []
    for ship in ships:
        if ship.player_id is None:  # all NPC ships (ancient, guardian, gcds)
            ancient_ships.append(ship)
        else:
            player_ships.setdefault(ship.player_id, []).append(ship)

    combat_logs: list[CombatLog] = []

    # --- Phase 1: All players vs Ancients ---
    if ancient_ships:
        all_player_ships = [s for pid_ships in player_ships.values() for s in pid_ships]
        if all_player_ships:
            log = await _run_single_battle(
                game_id=game_id,
                hex_tile_id=hex_tile_id,
                round_number=round_number,
                side_a_ships=all_player_ships,
                side_b_ships=ancient_ships,
                db=db,
            )
            combat_logs.append(log)

            # Reload surviving player ships after fighting ancients
            result = await db.execute(
                select(Ship).where(
                    Ship.game_id == game_id,
                    Ship.hex_tile_id == hex_tile_id,
                    Ship.is_ancient == False,  # noqa: E712
                )
            )
            surviving = list(result.scalars().all())
            player_ships = {}
            for ship in surviving:
                if ship.player_id is not None:
                    player_ships.setdefault(ship.player_id, []).append(ship)

    # --- Phase 2: Player vs Player (sequential 1v1 by player_id order) ---
    # Players in an active diplomatic relation skip each other; we scan for the
    # first hostile pair so that e.g. [allied(1,2), enemy(2,3)] still works.
    player_ids = sorted(player_ships.keys())
    while len(player_ids) >= 2:
        # Prune players with no ships first
        player_ids = [p for p in player_ids if player_ships.get(p)]
        if len(player_ids) < 2:
            break

        # Find the first hostile pair in sorted order
        hostile_a: int | None = None
        hostile_b: int | None = None
        for i in range(len(player_ids)):
            for j in range(i + 1, len(player_ids)):
                if not await are_in_active_diplomacy(game_id, player_ids[i], player_ids[j], db):
                    hostile_a = player_ids[i]
                    hostile_b = player_ids[j]
                    break
            if hostile_a is not None:
                break

        if hostile_a is None:
            break  # All remaining pairs are in active diplomacy; no combat possible

        if hostile_b is None:
            raise RuntimeError("hostile_a was set without hostile_b; search loop invariant violated")  # pragma: no cover
        pid_a, pid_b = hostile_a, hostile_b
        ships_a = player_ships.get(pid_a, [])
        ships_b = player_ships.get(pid_b, [])

        log = await _run_single_battle(
            game_id=game_id,
            hex_tile_id=hex_tile_id,
            round_number=round_number,
            side_a_ships=ships_a,
            side_b_ships=ships_b,
            db=db,
        )
        combat_logs.append(log)

        # Reload surviving player ships after each 1v1
        result = await db.execute(
            select(Ship).where(
                Ship.game_id == game_id,
                Ship.hex_tile_id == hex_tile_id,
                Ship.is_ancient == False,  # noqa: E712
            )
        )
        surviving = list(result.scalars().all())
        player_ships = {}
        for ship in surviving:
            if ship.player_id is not None:
                player_ships.setdefault(ship.player_id, []).append(ship)
        player_ids = sorted(player_ships.keys())

    # --- Post-combat: population attack + sector claim ---
    result = await db.execute(
        select(Ship).where(
            Ship.game_id == game_id,
            Ship.hex_tile_id == hex_tile_id,
            Ship.is_ancient == False,  # noqa: E712
        )
    )
    final_player_ships = list(result.scalars().all())
    surviving_player_ids = {s.player_id for s in final_player_ships if s.player_id}

    # Do not claim the sector if NPC defenders (Ancients/GCDS) are still alive.
    # Destroyed NPCs have hex_tile_id=None; surviving ones remain on the hex.
    npc_result = await db.execute(
        select(Ship).where(
            Ship.game_id == game_id,
            Ship.hex_tile_id == hex_tile_id,
            Ship.is_ancient == True,  # noqa: E712
        )
    )
    surviving_npc_ships = list(npc_result.scalars().all())

    if len(surviving_player_ids) == 1 and not surviving_npc_ships:
        winner_player_id = next(iter(surviving_player_ids))
        winner_ship_objs = [s for s in final_player_ships if s.player_id == winner_player_id]
        winner_stats = [await get_ship_combat_stats(s, db) for s in winner_ship_objs]

        post_log_entries: list[dict[str, Any]] = []

        await attack_population_in_hex(
            db=db,
            hex_tile_id=hex_tile_id,
            winner_player_id=winner_player_id,
            survivor_stats=winner_stats,
            log_entries=post_log_entries,
        )

        await claim_sector_after_combat(
            db=db,
            hex_tile_id=hex_tile_id,
            winner_player_id=winner_player_id,
            log_entries=post_log_entries,
        )

        # Append post-combat events to the last combat log, or create a new
        # log record if no ship-combat happened at this hex (e.g. player moved
        # into a sector that was already empty of enemies).
        if post_log_entries:
            if combat_logs:
                combat_logs[-1].log_entries = (
                    list(combat_logs[-1].log_entries) + post_log_entries
                )
            else:
                fallback_log = CombatLog(
                    game_id=game_id,
                    hex_tile_id=hex_tile_id,
                    round_number=round_number,
                    attacker_id=winner_player_id,
                    winner_player_id=winner_player_id,
                    log_entries=post_log_entries,
                )
                db.add(fallback_log)
                await db.flush()
                combat_logs.append(fallback_log)

    return combat_logs


# ---------------------------------------------------------------------------
# DB: resolve all combat for a game (called from turn_engine)
# ---------------------------------------------------------------------------

async def resolve_combat_for_game(
    game_id: int,
    round_number: int,
    db: AsyncSession,
) -> list[CombatLog]:
    """Find all contested hexes, resolve combat in each, then repair all ships.

    Called by turn_engine when advancing from combat phase to upkeep.
    Returns the list of CombatLog records created.
    """
    contested_hex_ids = await find_contested_hex_ids(game_id, db)
    combat_logs: list[CombatLog] = []

    for hex_tile_id in contested_hex_ids:
        logs = await _resolve_combat_at_hex(game_id, hex_tile_id, round_number, db)
        combat_logs.extend(logs)

    # End-of-phase repair: restore all surviving ships to max HP
    await repair_all_ships_after_combat(game_id, db)

    await db.flush()
    return combat_logs


async def _apply_combat_results(
    side_a_stats: list[CombatShipStats],
    side_b_stats: list[CombatShipStats],
    side_a_ships: list[Ship],
    side_b_ships: list[Ship],
    db: AsyncSession,
    game_id: int,
) -> None:
    """Update ships in DB based on combat outcomes.

    Awards reputation tiles to surviving players instead of direct VP (Task 13).
    - 1 reputation tile per enemy player ship destroyed.
    - 2 reputation tiles per Ancient or GCDS ship destroyed.
    """
    from app.services.discovery_service import draw_reputation_tiles

    ship_map = {s.id: s for s in side_a_ships + side_b_ships}

    side_a_player_ids = {s.player_id for s in side_a_stats if s.player_id is not None}
    side_b_player_ids = {s.player_id for s in side_b_stats if s.player_id is not None}

    # Reputation tiles are awarded only to the winning side (rules: "winning a battle
    # draws reputation tiles").  In a draw (both sides survive max rounds or both
    # eliminated simultaneously) neither side earns tiles.
    a_survivors = [s for s in side_a_stats if s.current_hp > 0]
    b_survivors = [s for s in side_b_stats if s.current_hp > 0]
    a_won = bool(a_survivors) and not bool(b_survivors)
    b_won = bool(b_survivors) and not bool(a_survivors)

    # Split evenly; any remainder goes to the player with the lowest ID.
    if side_a_player_ids and a_won:
        killed_from_b = [s for s in side_b_stats if s.current_hp <= 0]
        tiles_to_draw = count_reputation_tiles_for_kills(killed_from_b)
        if tiles_to_draw > 0:
            sorted_a = sorted(side_a_player_ids)
            tiles_per_player = tiles_to_draw // len(sorted_a)
            remainder = tiles_to_draw % len(sorted_a)
            for i, player_id in enumerate(sorted_a):
                count = tiles_per_player + (1 if i < remainder else 0)
                if count > 0:
                    await draw_reputation_tiles(db, game_id, player_id, count)

    if side_b_player_ids and b_won:
        killed_from_a = [s for s in side_a_stats if s.current_hp <= 0]
        tiles_to_draw = count_reputation_tiles_for_kills(killed_from_a)
        if tiles_to_draw > 0:
            sorted_b = sorted(side_b_player_ids)
            tiles_per_player = tiles_to_draw // len(sorted_b)
            remainder = tiles_to_draw % len(sorted_b)
            for i, player_id in enumerate(sorted_b):
                count = tiles_per_player + (1 if i < remainder else 0)
                if count > 0:
                    await draw_reputation_tiles(db, game_id, player_id, count)

    # Update HP and destroy ships
    for stats in side_a_stats + side_b_stats:
        ship = ship_map.get(stats.ship_id)
        if ship is None:
            continue
        if stats.current_hp <= 0:
            # Ship destroyed: remove from the board
            ship.hp_remaining = 0
            ship.hex_tile_id = None
        else:
            ship.hp_remaining = stats.current_hp

    await db.flush()


# ---------------------------------------------------------------------------
# Retreat
# ---------------------------------------------------------------------------

def _hex_neighbors(q: int, r: int) -> list[tuple[int, int]]:
    """Return the 6 axial-coordinate neighbors of (q, r)."""
    return [
        (q + 1, r),
        (q - 1, r),
        (q, r + 1),
        (q, r - 1),
        (q + 1, r - 1),
        (q - 1, r + 1),
    ]


async def retreat_ship(
    game_id: int,
    player_id: int,
    ship_id: int,
    target_hex_id: int,
    db: AsyncSession,
) -> Ship:
    """Move a ship to an adjacent non-contested hex before combat resolves.

    Validates:
    - Ship belongs to player.
    - Game is in combat phase.
    - Current hex has enemy ships (retreat is meaningful).
    - Target hex is adjacent to current hex.
    - Target hex has no enemy ships.

    Returns the updated Ship.
    Raises ValueError on validation failure.
    """
    # Validate game phase
    game_result = await db.execute(select(Game).where(Game.id == game_id))
    game = game_result.scalar_one_or_none()
    if game is None:
        raise ValueError(f"Game {game_id} not found")
    if game.current_phase != GamePhase.combat:
        raise ValueError("Retreat is only allowed during the combat phase")

    # Load the ship
    result = await db.execute(
        select(Ship).where(Ship.id == ship_id, Ship.game_id == game_id)
    )
    ship = result.scalar_one_or_none()
    if ship is None:
        raise ValueError(f"Ship {ship_id} not found in game {game_id}")
    if ship.player_id != player_id:
        raise ValueError("Ship does not belong to you")
    if ship.hex_tile_id is None:
        raise ValueError("Ship is not on the board")

    current_hex_id = ship.hex_tile_id

    # Load current hex
    result = await db.execute(select(HexTile).where(HexTile.id == current_hex_id))
    current_hex = result.scalar_one_or_none()
    if current_hex is None:
        raise ValueError("Current hex not found")

    # Load target hex
    result = await db.execute(
        select(HexTile).where(HexTile.id == target_hex_id, HexTile.game_id == game_id)
    )
    target_hex = result.scalar_one_or_none()
    if target_hex is None:
        raise ValueError(f"Target hex {target_hex_id} not found in game {game_id}")

    # Validate wormhole connectivity (same check used by move/explore)
    if not await are_hexes_wormhole_connected(db, current_hex, target_hex):
        raise ValueError(
            f"Target hex ({target_hex.q}, {target_hex.r}) is not wormhole-connected to "
            f"current hex ({current_hex.q}, {current_hex.r})"
        )

    # Check that the current hex has enemies (retreat is meaningful)
    result = await db.execute(
        select(Ship).where(Ship.hex_tile_id == current_hex_id, Ship.game_id == game_id)
    )
    ships_in_current = list(result.scalars().all())
    enemy_in_current = any(
        (s.is_ancient or s.player_id != player_id) for s in ships_in_current
    )
    if not enemy_in_current:
        raise ValueError("No enemies in current hex — no need to retreat")

    # Check that the target hex has no enemies
    result = await db.execute(
        select(Ship).where(Ship.hex_tile_id == target_hex_id, Ship.game_id == game_id)
    )
    ships_in_target = list(result.scalars().all())
    enemy_in_target = any(
        (s.is_ancient or s.player_id != player_id) for s in ships_in_target
    )
    if enemy_in_target:
        raise ValueError("Cannot retreat into a hex containing enemy ships")

    ship.hex_tile_id = target_hex_id
    await db.flush()
    return ship


# ---------------------------------------------------------------------------
# Query helpers
# ---------------------------------------------------------------------------

async def get_combat_logs(
    game_id: int,
    db: AsyncSession,
    round_number: int | None = None,
) -> list[CombatLog]:
    """Return all CombatLog records for a game, optionally filtered by round."""
    query = select(CombatLog).where(CombatLog.game_id == game_id)
    if round_number is not None:
        query = query.where(CombatLog.round_number == round_number)
    query = query.order_by(CombatLog.id)
    result = await db.execute(query)
    return list(result.scalars().all())
