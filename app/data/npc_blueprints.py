"""NPC ship blueprints for Eclipse: Second Dawn neutral entities.

Three types of NPC ships appear on the board:
  - Ancients (Ancient Cruisers): defend sectors with discovery tokens
  - Guardians: defend unused homeworld sectors in games with fewer than 6 players
  - GCDS (Galactic Center Defense System): defends the Galactic Center

NPC ships do not use the player blueprint system (no power balance rules apply).
Their combat stats are fixed and defined here as NPCShipBlueprint instances.

Combat stat vocabulary:
  initiative      - Higher goes first in battle; ties broken by player position
  base_hull       - Hit points; ship is destroyed when damage >= base_hull + 1
  computer_bonus  - Added to attack roll (like a player Computer component bonus)
  shield_bonus    - Subtracted from incoming damage per hit (like a player Shield)
  cannons         - List of cannon component IDs this NPC fires in the cannon phase
  missiles        - List of missile component IDs this NPC fires in the missile phase
                    (missiles fire before cannons and are used only once per battle)
  count_per_sector- How many of this NPC type appear per defending sector (default 1)
"""

from dataclasses import dataclass, field


@dataclass
class NPCShipBlueprint:
    """Combat blueprint for a single NPC ship type."""

    npc_id: str
    name: str
    npc_type: str           # "ancient", "guardian", "gcds"
    # Combat characteristics
    initiative: int
    base_hull: int          # HP; destroyed when total damage >= base_hull + 1
    computer_bonus: int     # attack roll bonus (equivalent to Computer accuracy)
    shield_bonus: int       # damage reduction per hit (equivalent to Shield)
    # Weapons: component_id strings reference the ship_parts catalog for damage values
    cannons: list[str] = field(default_factory=list)
    missiles: list[str] = field(default_factory=list)
    # How many of this ship appear per defending sector
    count_per_sector: int = 1


# ---------------------------------------------------------------------------
# Ancient Cruiser
#
# Ancient Cruisers are derelict ships found in explored sectors. They defend
# using one Ion Cannon and have basic initiative. A player who draws the
# "Derelict Cruiser" discovery tile receives command of an Ancient Cruiser
# (placed in that sector as a player-controlled unit with the Ancient Cruiser
# blueprint applied).
#
# Combat stats: initiative 2, hull 1, no computer bonus, no shield,
# 1x Ion Cannon (fires on 6, no computer bonus means only 6 hits)
# ---------------------------------------------------------------------------

ANCIENT_BLUEPRINT = NPCShipBlueprint(
    npc_id="ancient_cruiser",
    name="Ancient Cruiser",
    npc_type="ancient",
    initiative=2,
    base_hull=1,
    computer_bonus=0,
    shield_bonus=0,
    cannons=["ion_cannon"],
    missiles=[],
    count_per_sector=1,     # varies by tile; actual count stored in SystemTile.ancient_ships_count
)

# ---------------------------------------------------------------------------
# Guardian
#
# Guardians defend unused homeworld sectors in sub-6-player games. They are
# stronger than a basic Ancient and use two Ion Cannons. Guardians do not
# have a discovery tile under them; defeating a Guardian rewards 2 reputation
# tiles instead.
#
# Combat stats: initiative 3, hull 2, +1 computer bonus, no shield,
# 2x Ion Cannon
# ---------------------------------------------------------------------------

GUARDIAN_BLUEPRINT = NPCShipBlueprint(
    npc_id="guardian",
    name="Guardian",
    npc_type="guardian",
    initiative=3,
    base_hull=2,
    computer_bonus=1,
    shield_bonus=0,
    cannons=["ion_cannon", "ion_cannon"],
    missiles=[],
    count_per_sector=1,
)

# ---------------------------------------------------------------------------
# GCDS (Galactic Center Defense System)
#
# The GCDS is the most powerful NPC in the game. It defends the Galactic
# Center and fires plasma missiles before cannons. Its massive hull and
# shields make it extremely difficult to destroy.
#
# Combat stats: initiative 4, hull 7, +2 computer bonus, 2 shield,
# 4x Ion Cannon in the cannon phase, 2x Plasma Missile (fires first)
# ---------------------------------------------------------------------------

GCDS_BLUEPRINT = NPCShipBlueprint(
    npc_id="gcds",
    name="GCDS",
    npc_type="gcds",
    initiative=4,
    base_hull=7,
    computer_bonus=2,
    shield_bonus=2,
    cannons=["ion_cannon", "ion_cannon", "ion_cannon", "ion_cannon"],
    missiles=["plasma_missile", "plasma_missile"],
    count_per_sector=1,
)

# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------

NPC_BLUEPRINTS: dict[str, NPCShipBlueprint] = {
    "ancient_cruiser": ANCIENT_BLUEPRINT,
    "guardian": GUARDIAN_BLUEPRINT,
    "gcds": GCDS_BLUEPRINT,
}

VALID_NPC_TYPES: frozenset[str] = frozenset({"ancient", "guardian", "gcds"})


def get_npc_blueprint(npc_id: str) -> NPCShipBlueprint:
    """Return an NPCShipBlueprint by npc_id, or raise KeyError."""
    bp = NPC_BLUEPRINTS.get(npc_id)
    if bp is None:
        raise KeyError(f"Unknown NPC blueprint: '{npc_id}'")
    return bp


def list_npc_blueprints() -> list[NPCShipBlueprint]:
    """Return all NPC blueprint definitions."""
    return list(NPC_BLUEPRINTS.values())
