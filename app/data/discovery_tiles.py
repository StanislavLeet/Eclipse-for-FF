"""Static definitions for Eclipse: Second Dawn discovery tiles.

When a player explores an unexplored sector that has a discovery token, they
draw a discovery tile from the shuffled deck. Each game starts with one copy
of every template defined here.  The deck is persisted in the DB so draws
are reproducible.

Effect type vocabulary (rules-accurate):
  "money"           -> add effect_value money to player treasury
  "science"         -> add effect_value science to player
  "materials"       -> add effect_value materials to player
  "ancient_cruiser" -> player receives control of a derelict Ancient Cruiser ship
                       (placed in the current sector; can be commanded like a player ship)
  "orbital"         -> place an Orbital marker in the explored sector; the Orbital
                       scores 1 VP at game end for its owner
  "graviton_source" -> ancient ship part (Graviton Source) awarded to the player;
                       can be installed in any ship blueprint slot
  "rare_technology" -> player may immediately research one rare technology from
                       the rare technology row at no cost
  "empty"           -> no effect (Primitive Life: nothing useful found)

vp_value is used for tiles that contribute directly to end-game VP scoring
(currently: "orbital" tiles award 1 VP each via the orbital marker).
"""

from dataclasses import dataclass


@dataclass
class DiscoveryTileTemplate:
    discovery_id: str
    name: str
    # Effect category (see module docstring for vocabulary)
    effect_type: str
    effect_value: int = 0
    # VP contributed to final score by this discovery tile (e.g., orbital = 1 VP)
    vp_value: int = 0
    # True for positive / beneficial effects; False for empty/no-effect tiles
    positive: bool = True


# ---------------------------------------------------------------------------
# Discovery tile templates (18 tiles total — matches base-game deck size)
# ---------------------------------------------------------------------------

DISCOVERY_TILE_TEMPLATES: list[DiscoveryTileTemplate] = [
    # --- Money resource caches (3 tiles) ---
    DiscoveryTileTemplate(
        discovery_id="disc_money_2a",
        name="Money Cache",
        effect_type="money",
        effect_value=2,
        vp_value=0,
        positive=True,
    ),
    DiscoveryTileTemplate(
        discovery_id="disc_money_2b",
        name="Money Cache",
        effect_type="money",
        effect_value=2,
        vp_value=0,
        positive=True,
    ),
    DiscoveryTileTemplate(
        discovery_id="disc_money_3",
        name="Money Vault",
        effect_type="money",
        effect_value=3,
        vp_value=0,
        positive=True,
    ),
    # --- Science resource caches (3 tiles) ---
    DiscoveryTileTemplate(
        discovery_id="disc_science_2a",
        name="Science Lab",
        effect_type="science",
        effect_value=2,
        vp_value=0,
        positive=True,
    ),
    DiscoveryTileTemplate(
        discovery_id="disc_science_2b",
        name="Science Lab",
        effect_type="science",
        effect_value=2,
        vp_value=0,
        positive=True,
    ),
    DiscoveryTileTemplate(
        discovery_id="disc_science_3",
        name="Research Cache",
        effect_type="science",
        effect_value=3,
        vp_value=0,
        positive=True,
    ),
    # --- Materials resource caches (3 tiles) ---
    DiscoveryTileTemplate(
        discovery_id="disc_materials_2a",
        name="Materials Cache",
        effect_type="materials",
        effect_value=2,
        vp_value=0,
        positive=True,
    ),
    DiscoveryTileTemplate(
        discovery_id="disc_materials_2b",
        name="Materials Cache",
        effect_type="materials",
        effect_value=2,
        vp_value=0,
        positive=True,
    ),
    DiscoveryTileTemplate(
        discovery_id="disc_materials_3",
        name="Materials Depot",
        effect_type="materials",
        effect_value=3,
        vp_value=0,
        positive=True,
    ),
    # --- Ancient Cruiser (2 tiles) ---
    # Player gains control of a derelict Ancient Cruiser ship in this sector.
    DiscoveryTileTemplate(
        discovery_id="disc_ancient_cruiser_1",
        name="Derelict Cruiser",
        effect_type="ancient_cruiser",
        effect_value=1,
        vp_value=0,
        positive=True,
    ),
    DiscoveryTileTemplate(
        discovery_id="disc_ancient_cruiser_2",
        name="Derelict Cruiser",
        effect_type="ancient_cruiser",
        effect_value=1,
        vp_value=0,
        positive=True,
    ),
    # --- Orbital marker (2 tiles) ---
    # Player places an Orbital in this sector; scores 1 VP at game end.
    DiscoveryTileTemplate(
        discovery_id="disc_orbital_1",
        name="Orbital",
        effect_type="orbital",
        effect_value=0,
        vp_value=1,
        positive=True,
    ),
    DiscoveryTileTemplate(
        discovery_id="disc_orbital_2",
        name="Orbital",
        effect_type="orbital",
        effect_value=0,
        vp_value=1,
        positive=True,
    ),
    # --- Graviton Source (1 tile) ---
    # Ancient ship part the player may install in any blueprint slot.
    DiscoveryTileTemplate(
        discovery_id="disc_graviton_source",
        name="Graviton Source",
        effect_type="graviton_source",
        effect_value=0,
        vp_value=0,
        positive=True,
    ),
    # --- Rare Technology access (1 tile) ---
    # Player may immediately research one rare technology at no cost.
    DiscoveryTileTemplate(
        discovery_id="disc_rare_technology",
        name="Rare Technology",
        effect_type="rare_technology",
        effect_value=0,
        vp_value=0,
        positive=True,
    ),
    # --- Empty / Primitive Life (3 tiles) ---
    DiscoveryTileTemplate(
        discovery_id="disc_empty_1",
        name="Primitive Life",
        effect_type="empty",
        effect_value=0,
        vp_value=0,
        positive=False,
    ),
    DiscoveryTileTemplate(
        discovery_id="disc_empty_2",
        name="Primitive Life",
        effect_type="empty",
        effect_value=0,
        vp_value=0,
        positive=False,
    ),
    DiscoveryTileTemplate(
        discovery_id="disc_empty_3",
        name="Primitive Life",
        effect_type="empty",
        effect_value=0,
        vp_value=0,
        positive=False,
    ),
]

# Lookup by discovery_id
DISCOVERY_TILE_LOOKUP: dict[str, DiscoveryTileTemplate] = {
    t.discovery_id: t for t in DISCOVERY_TILE_TEMPLATES
}

# Valid effect type vocabulary for validation
VALID_EFFECT_TYPES: frozenset[str] = frozenset(
    {
        "money",
        "science",
        "materials",
        "ancient_cruiser",
        "orbital",
        "graviton_source",
        "rare_technology",
        "empty",
    }
)


def get_discovery_tile(discovery_id: str) -> DiscoveryTileTemplate:
    """Return a DiscoveryTileTemplate by ID, or raise KeyError."""
    tile = DISCOVERY_TILE_LOOKUP.get(discovery_id)
    if tile is None:
        raise KeyError(f"Unknown discovery tile: '{discovery_id}'")
    return tile


def list_discovery_tiles() -> list[DiscoveryTileTemplate]:
    """Return all discovery tile templates."""
    return list(DISCOVERY_TILE_TEMPLATES)
