"""Rules-accurate faction roster for Eclipse: Second Dawn for the Galaxy.

Each faction definition encodes the canonical starting state for a faction as
described in the Eclipse: Second Dawn rulebook.  Factions are referenced
everywhere by their ``faction_id`` string (snake_case).

Dual-sided board rule
---------------------
The Terran Directorate and Eridani Empire share a double-sided player board.
When one is chosen the other becomes unavailable for the same game.  This is
the only board-pair constraint in the base game; all other factions are
independent.  The ``board_pair`` field stores the partner faction_id for the
pair member, or ``None`` for unpaired factions.
"""

from dataclasses import dataclass


@dataclass
class BlueprintDefault:
    """Default component loadout for one ship-type blueprint slot."""

    ship_type: str          # "interceptor" | "cruiser" | "dreadnought" | "starbase"
    components: list[str]   # ordered list of component/part IDs


@dataclass
class FactionData:
    """Complete static definition of one Eclipse: Second Dawn faction."""

    faction_id: str
    name: str
    faction_type: str           # "human" | "alien"

    # Homeworld sector tile used by this faction at setup.
    starting_sector_id: str

    # Starting resource values (before any income in round 1).
    starting_money: int
    starting_science: int
    starting_materials: int

    # Initial colony-ship token count.
    colony_ships: int

    # Technologies pre-owned at game start.  IDs correspond to the tech catalog
    # defined in app/data/technologies.py (Task 9).
    starting_technologies: list[str]

    # Ships placed on the homeworld hex at game start: ship_type -> count.
    starting_ships: dict[str, int]

    # Default blueprint component lists per ship type.
    blueprint_defaults: list[BlueprintDefault]

    # Human-readable rules text for the unique faction ability.
    faction_ability: str

    # Human-readable description of the end-game VP bonus condition.
    faction_vp_bonus: str

    # If this faction shares a dual-sided board with another faction, this
    # field holds that faction's faction_id.  When one board-pair member is
    # chosen the other becomes unavailable.  None means no pairing constraint.
    board_pair: str | None = None


# ---------------------------------------------------------------------------
# Default blueprint component lists shared across most factions
# ---------------------------------------------------------------------------

_DEFAULT_INTERCEPTOR = BlueprintDefault(
    ship_type="interceptor",
    # nuclear_source(+3) + nuclear_drive(-2) + ion_cannon(-1) = 0 power, 1 empty slot
    components=["nuclear_source", "nuclear_drive", "ion_cannon"],
)
_DEFAULT_CRUISER = BlueprintDefault(
    ship_type="cruiser",
    # nuclear_source(+3) + nuclear_drive(-2) + electron_computer(0) + ion_cannon(-1) = 0, 2 empty
    components=["nuclear_source", "nuclear_drive", "electron_computer", "ion_cannon"],
)
_DEFAULT_DREADNOUGHT = BlueprintDefault(
    ship_type="dreadnought",
    # 2x nuclear_source(+6) + 2x nuclear_drive(-4) + electron_computer(0) + 2x ion_cannon(-2) = 0
    components=[
        "nuclear_source",
        "nuclear_source",
        "nuclear_drive",
        "nuclear_drive",
        "electron_computer",
        "ion_cannon",
        "ion_cannon",
    ],
)
_DEFAULT_STARBASE = BlueprintDefault(
    ship_type="starbase",
    # nuclear_source(+3) + electron_computer(0) + 2x ion_cannon(-2) = +1 power, 2 empty slots
    components=["nuclear_source", "electron_computer", "ion_cannon", "ion_cannon"],
)

# ---------------------------------------------------------------------------
# Faction definitions
# ---------------------------------------------------------------------------

FACTION_DATA: dict[str, FactionData] = {
    # ------------------------------------------------------------------
    # Terran Directorate — Human faction, shares board with Eridani Empire
    # ------------------------------------------------------------------
    "terran_directorate": FactionData(
        faction_id="terran_directorate",
        name="Terran Directorate",
        faction_type="human",
        starting_sector_id="home_terran_directorate",
        starting_money=3,
        starting_science=3,
        starting_materials=3,
        colony_ships=3,
        starting_technologies=["nuclear_drive", "nuclear_source"],
        starting_ships={"interceptor": 2},
        blueprint_defaults=[
            _DEFAULT_INTERCEPTOR,
            _DEFAULT_CRUISER,
            _DEFAULT_DREADNOUGHT,
            _DEFAULT_STARBASE,
        ],
        faction_ability=(
            "Ambassadors: The Terran Directorate starts with two additional "
            "ambassador tiles (four total instead of two), giving them more "
            "diplomatic flexibility than any other faction."
        ),
        faction_vp_bonus=(
            "At game end, score 1 VP for each ambassador tile you hold from "
            "other players."
        ),
        board_pair="eridani_empire",
    ),

    # ------------------------------------------------------------------
    # Eridani Empire — Human faction, shares board with Terran Directorate
    # ------------------------------------------------------------------
    "eridani_empire": FactionData(
        faction_id="eridani_empire",
        name="Eridani Empire",
        faction_type="human",
        starting_sector_id="home_eridani_empire",
        starting_money=6,
        starting_science=2,
        starting_materials=2,
        colony_ships=2,
        starting_technologies=["nuclear_drive", "nuclear_source"],
        starting_ships={"interceptor": 2},
        blueprint_defaults=[
            _DEFAULT_INTERCEPTOR,
            _DEFAULT_CRUISER,
            _DEFAULT_DREADNOUGHT,
            _DEFAULT_STARBASE,
        ],
        faction_ability=(
            "Eridani Banking: The Eridani Empire starts with 6 money instead "
            "of 3, but cannot gain money from influence discs on the money "
            "income track.  They compensate through direct money income from "
            "their starting sector."
        ),
        faction_vp_bonus=(
            "At game end, score 1 VP for every 3 money remaining in the "
            "Eridani treasury."
        ),
        board_pair="terran_directorate",
    ),

    # ------------------------------------------------------------------
    # Hydran Progress — Alien faction, science specialists
    # ------------------------------------------------------------------
    "hydran_progress": FactionData(
        faction_id="hydran_progress",
        name="Hydran Progress",
        faction_type="alien",
        starting_sector_id="home_hydran_progress",
        starting_money=2,
        starting_science=6,
        starting_materials=2,
        colony_ships=3,
        starting_technologies=["nuclear_drive", "nuclear_source"],
        starting_ships={"interceptor": 2},
        blueprint_defaults=[
            _DEFAULT_INTERCEPTOR,
            _DEFAULT_CRUISER,
            _DEFAULT_DREADNOUGHT,
            _DEFAULT_STARBASE,
        ],
        faction_ability=(
            "Advanced Science: During the Upkeep phase, each science planet "
            "slot occupied by the Hydran Progress generates 1 additional "
            "science beyond the normal income."
        ),
        faction_vp_bonus=(
            "At game end, score 1 VP for each technology category in which "
            "you own 3 or more technologies."
        ),
        board_pair=None,
    ),

    # ------------------------------------------------------------------
    # Planta — Alien faction, colonization without ships
    # ------------------------------------------------------------------
    "planta": FactionData(
        faction_id="planta",
        name="Planta",
        faction_type="alien",
        starting_sector_id="home_planta",
        starting_money=3,
        starting_science=3,
        starting_materials=3,
        colony_ships=0,
        starting_technologies=["nuclear_source"],
        starting_ships={},
        blueprint_defaults=[
            _DEFAULT_INTERCEPTOR,
            _DEFAULT_CRUISER,
            _DEFAULT_DREADNOUGHT,
            _DEFAULT_STARBASE,
        ],
        faction_ability=(
            "Spread: Planta does not use colony ships.  Instead, Planta may "
            "place population cubes on any unoccupied planet slot in a sector "
            "under their influence without spending a colony ship.  They "
            "start with 0 colony ships."
        ),
        faction_vp_bonus=(
            "At game end, score 1 VP for each planet slot occupied by a "
            "Planta population cube beyond the first 8."
        ),
        board_pair=None,
    ),

    # ------------------------------------------------------------------
    # Descendants of Draco — Alien faction, ancient tech advantages
    # ------------------------------------------------------------------
    "descendants_of_draco": FactionData(
        faction_id="descendants_of_draco",
        name="Descendants of Draco",
        faction_type="alien",
        starting_sector_id="home_descendants_of_draco",
        starting_money=2,
        starting_science=3,
        starting_materials=4,
        colony_ships=3,
        starting_technologies=["nuclear_drive", "nuclear_source", "artifact_key"],
        starting_ships={"interceptor": 2},
        blueprint_defaults=[
            _DEFAULT_INTERCEPTOR,
            _DEFAULT_CRUISER,
            _DEFAULT_DREADNOUGHT,
            _DEFAULT_STARBASE,
        ],
        faction_ability=(
            "Ancient Knowledge: The Descendants of Draco begin with one free "
            "technology from the advanced tier (Advanced Robotics) and may "
            "install ancient ship parts from discovery tiles without "
            "researching a prerequisite technology."
        ),
        faction_vp_bonus=(
            "At game end, score 2 VP for each ancient ship part installed on "
            "any of your ship blueprints."
        ),
        board_pair=None,
    ),

    # ------------------------------------------------------------------
    # Mechanema — Alien faction, production and build efficiency
    # ------------------------------------------------------------------
    "mechanema": FactionData(
        faction_id="mechanema",
        name="Mechanema",
        faction_type="alien",
        starting_sector_id="home_mechanema",
        starting_money=2,
        starting_science=2,
        starting_materials=6,
        colony_ships=3,
        starting_technologies=["nuclear_drive", "nuclear_source"],
        starting_ships={"interceptor": 2, "cruiser": 1},
        blueprint_defaults=[
            _DEFAULT_INTERCEPTOR,
            _DEFAULT_CRUISER,
            _DEFAULT_DREADNOUGHT,
            _DEFAULT_STARBASE,
        ],
        faction_ability=(
            "Factory: During the Build action, each ship the Mechanema "
            "constructs costs 1 fewer material (minimum 1).  This reduction "
            "applies once per ship, not once per component."
        ),
        faction_vp_bonus=(
            "At game end, score 1 VP for every 4 ships in total on the "
            "board under Mechanema control."
        ),
        board_pair=None,
    ),

    # ------------------------------------------------------------------
    # Orion Hegemony — Alien faction, combat superiority
    # ------------------------------------------------------------------
    "orion_hegemony": FactionData(
        faction_id="orion_hegemony",
        name="Orion Hegemony",
        faction_type="alien",
        starting_sector_id="home_orion_hegemony",
        starting_money=3,
        starting_science=2,
        starting_materials=4,
        colony_ships=3,
        starting_technologies=["nuclear_drive", "nuclear_source"],
        starting_ships={"interceptor": 2},
        blueprint_defaults=[
            # Orion interceptors use electron_drive (cheaper power cost) so they can
            # mount a second ion_cannon while remaining power-valid.
            # nuclear_source(+3) + electron_drive(-1) + ion_cannon(-1) + ion_cannon(-1) = 0
            BlueprintDefault(
                ship_type="interceptor",
                components=["nuclear_source", "electron_drive", "ion_cannon", "ion_cannon"],
            ),
            _DEFAULT_CRUISER,
            _DEFAULT_DREADNOUGHT,
            _DEFAULT_STARBASE,
        ],
        faction_ability=(
            "Warfleet: All Orion Hegemony Interceptors begin with two Ion Cannons "
            "and an Electron Drive (trading raw speed for heavy firepower), giving "
            "them superior combat output compared to standard Interceptors of other factions."
        ),
        faction_vp_bonus=(
            "At game end, score 1 VP for each reputation tile you hold that "
            "has a value of 3 or higher."
        ),
        board_pair=None,
    ),

    # ------------------------------------------------------------------
    # Exiles — Human faction, nomadic space-based civilisation
    # ------------------------------------------------------------------
    "exiles": FactionData(
        faction_id="exiles",
        name="Exiles",
        faction_type="human",
        starting_sector_id="home_exiles",
        starting_money=4,
        starting_science=3,
        starting_materials=3,
        colony_ships=3,
        starting_ships={"interceptor": 2, "starbase": 2},
        starting_technologies=["nuclear_drive", "nuclear_source", "conifold_field"],
        blueprint_defaults=[
            _DEFAULT_INTERCEPTOR,
            _DEFAULT_CRUISER,
            _DEFAULT_DREADNOUGHT,
            # Exiles start with an upgraded Starbase
            # nuclear_source(+3) + electron_computer(0) + 3x ion_cannon(-3) = 0 power, all 5 slots
            BlueprintDefault(
                ship_type="starbase",
                components=["nuclear_source", "electron_computer", "ion_cannon", "ion_cannon", "ion_cannon"],
            ),
        ],
        faction_ability=(
            "Nomadic: The Exiles may colonize asteroid belt squares using "
            "colony ships, treating them as additional homeworld extensions "
            "that generate materials income.  They also start with the "
            "Starbases technology, enabling them to build defensive platforms."
        ),
        faction_vp_bonus=(
            "At game end, score 2 VP if the Exiles control the Galactic "
            "Center sector."
        ),
        board_pair=None,
    ),

    # ------------------------------------------------------------------
    # The Enlightened — Alien faction, philosophical and trade masters
    # ------------------------------------------------------------------
    "the_enlightened": FactionData(
        faction_id="the_enlightened",
        name="The Enlightened",
        faction_type="alien",
        starting_sector_id="home_the_enlightened",
        starting_money=3,
        starting_science=4,
        starting_materials=2,
        colony_ships=3,
        starting_technologies=["nuclear_drive", "nuclear_source", "quantum_grid"],
        starting_ships={"interceptor": 2},
        blueprint_defaults=[
            _DEFAULT_INTERCEPTOR,
            _DEFAULT_CRUISER,
            _DEFAULT_DREADNOUGHT,
            _DEFAULT_STARBASE,
        ],
        faction_ability=(
            "Philosophical: The Enlightened gain 1 additional science during "
            "upkeep for each sector they control that has a discovery tile "
            "that was already resolved.  Additionally, they may use science "
            "income to pay for money costs at a 2:1 ratio."
        ),
        faction_vp_bonus=(
            "At game end, score 1 VP for each unique technology category "
            "in which you own at least one technology, plus 1 VP if you own "
            "at least one rare technology."
        ),
        board_pair=None,
    ),
}


# ---------------------------------------------------------------------------
# Lookup helpers
# ---------------------------------------------------------------------------


def get_faction(faction_id: str) -> FactionData:
    """Return faction data for *faction_id*, raising KeyError if not found."""
    return FACTION_DATA[faction_id]


def list_factions() -> list[FactionData]:
    """Return all factions in a stable order."""
    return list(FACTION_DATA.values())


def get_board_pair(faction_id: str) -> str | None:
    """Return the board-paired faction_id for *faction_id*, or None."""
    return FACTION_DATA[faction_id].board_pair


def get_unavailable_factions(chosen_faction_ids: list[str]) -> set[str]:
    """Return the set of faction_ids that are no longer selectable given
    *chosen_faction_ids*.  This includes the chosen factions themselves and
    any board-paired partners.
    """
    unavailable: set[str] = set()
    for fid in chosen_faction_ids:
        unavailable.add(fid)
        data = FACTION_DATA.get(fid)
        if data and data.board_pair:
            unavailable.add(data.board_pair)
    return unavailable
