"""rules: Task 5 – Static game data catalog tests.

Validates that all static data catalogs (sectors, discovery tiles, reputation
tiles, NPC blueprints, and setup rules) are internally consistent and
rules-accurate.

Coverage:
  - Sector catalog completeness and field validity
  - No duplicate tile IDs across any category
  - All wormhole directions are in range 0-5
  - All planet types are valid
  - Neutral defender types are valid
  - Inner / outer ring tile counts match expected pool sizes
  - printed_vp >= 0 for all tiles
  - ring field set correctly per tile category
  - Discovery tile uniqueness and effect type vocabulary
  - Discovery tile deck size is 18
  - Reputation tile uniqueness and VP value validity
  - Reputation tile deck is 16 tiles with equal distribution across VP values
  - NPC blueprint validity: all three NPC types present, stats non-negative
  - NPC blueprint component references not empty
  - Setup rule player count constraints (2-6 players)
  - Guardian positions mutually exclusive from player positions
  - Player + guardian positions cover all 6 homeworld slots
  - Tile pool sizes fit within available tile counts
  - get_setup_config raises ValueError for invalid player counts
  - Helper function correctness
"""

import pytest

from app.data.discovery_tiles import (
    DISCOVERY_TILE_TEMPLATES,
    VALID_EFFECT_TYPES,
    get_discovery_tile,
    list_discovery_tiles,
)
from app.data.npc_blueprints import (
    NPC_BLUEPRINTS,
    VALID_NPC_TYPES,
    get_npc_blueprint,
    list_npc_blueprints,
)
from app.data.reputation_tiles import (
    REPUTATION_TILES,
    VALID_VP_VALUES,
    get_reputation_tile,
    list_reputation_tiles,
)
from app.data.setup_rules import (
    HOMEWORLD_POSITIONS,
    OPTIONAL_MODULES,
    STARTING_SECTOR_POSITIONS,
    VALID_PLAYER_COUNTS,
    get_guardian_positions,
    get_player_positions,
    get_setup_config,
    has_guardian_sectors,
    validate_player_positions,
    validate_tile_pool_sizes,
)
from app.data.system_tiles import (
    ALL_TILES,
    GALACTIC_CENTER,
    HOMEWORLD_TILES,
    INNER_RING_TILES,
    OUTER_RING_TILES,
    STARTING_SECTOR_TILES,
    get_tile,
    list_inner_tiles,
    list_outer_tiles,
)


pytestmark = pytest.mark.rules


# ===========================================================================
# Sector catalog tests
# ===========================================================================


class TestSectorCatalogCompleteness:
    """Validate the sector tile catalog contains all expected tiles."""

    def test_galactic_center_exists(self):
        assert get_tile("GC") is GALACTIC_CENTER

    def test_inner_ring_has_16_tiles(self):
        assert len(INNER_RING_TILES) == 16, (
            f"Expected 16 inner ring tiles, got {len(INNER_RING_TILES)}"
        )

    def test_outer_ring_has_20_tiles(self):
        assert len(OUTER_RING_TILES) == 20, (
            f"Expected 20 outer ring tiles, got {len(OUTER_RING_TILES)}"
        )

    def test_inner_tile_ids_are_sequential(self):
        expected_ids = {f"I{str(i).zfill(2)}" for i in range(1, 17)}
        actual_ids = {t.tile_id for t in INNER_RING_TILES}
        assert actual_ids == expected_ids, (
            f"Missing inner IDs: {expected_ids - actual_ids}, "
            f"Extra: {actual_ids - expected_ids}"
        )

    def test_outer_tile_ids_are_sequential(self):
        expected_ids = {f"O{str(i).zfill(2)}" for i in range(1, 21)}
        actual_ids = {t.tile_id for t in OUTER_RING_TILES}
        assert actual_ids == expected_ids

    def test_homeworld_tiles_cover_all_ten_factions(self):
        expected_factions = {
            "human", "eridani_empire", "hydran_progress", "planta",
            "descendants_of_draco", "mechanema", "orion_hegemony",
            "exiles", "terran_directorate", "the_enlightened",
        }
        assert set(HOMEWORLD_TILES.keys()) == expected_factions

    def test_starting_sector_tiles_cover_all_ten_factions(self):
        expected_factions = {
            "human", "eridani_empire", "hydran_progress", "planta",
            "descendants_of_draco", "mechanema", "orion_hegemony",
            "exiles", "terran_directorate", "the_enlightened",
        }
        assert set(STARTING_SECTOR_TILES.keys()) == expected_factions

    def test_list_inner_tiles_returns_16(self):
        assert len(list_inner_tiles()) == 16

    def test_list_outer_tiles_returns_20(self):
        assert len(list_outer_tiles()) == 20


class TestSectorDuplicateIDs:
    """No tile ID should appear more than once across all catalogs."""

    def test_no_duplicate_tile_ids_in_all_tiles(self):
        seen: dict[str, str] = {}
        duplicates: list[str] = []
        for tile_id in ALL_TILES:
            if tile_id in seen:
                duplicates.append(tile_id)
            seen[tile_id] = tile_id
        assert not duplicates, f"Duplicate tile IDs found: {duplicates}"

    def test_all_tiles_lookup_covers_all_categories(self):
        total_expected = (
            1                             # GC
            + 1                           # GUARDIAN_SECTOR setup tile
            + len(INNER_RING_TILES)       # 16
            + len(OUTER_RING_TILES)       # 20
            + len(HOMEWORLD_TILES)        # 10
            + len(STARTING_SECTOR_TILES)  # 10
        )
        assert len(ALL_TILES) == total_expected, (
            f"ALL_TILES has {len(ALL_TILES)} entries, expected {total_expected}"
        )


class TestSectorFieldValidity:
    """Every tile must have valid field values."""

    VALID_PLANET_TYPES = frozenset({"money", "science", "materials"})
    VALID_TILE_CATEGORIES = frozenset({
        "galactic_center", "inner", "outer", "homeworld", "starting_sector"
    })
    VALID_NEUTRAL_DEFENDERS = frozenset({"ancient", "guardian", "gcds", None})

    def test_all_tiles_have_valid_category(self):
        for tile_id, tile in ALL_TILES.items():
            assert tile.tile_category in self.VALID_TILE_CATEGORIES, (
                f"{tile_id}: invalid tile_category '{tile.tile_category}'"
            )

    def test_all_wormhole_directions_in_range(self):
        for tile_id, tile in ALL_TILES.items():
            for d in tile.wormholes:
                assert 0 <= d <= 5, (
                    f"{tile_id}: wormhole direction {d} is out of range 0-5"
                )

    def test_no_duplicate_wormhole_directions_per_tile(self):
        for tile_id, tile in ALL_TILES.items():
            assert len(tile.wormholes) == len(set(tile.wormholes)), (
                f"{tile_id}: duplicate wormhole directions {tile.wormholes}"
            )

    def test_all_planet_types_valid(self):
        for tile_id, tile in ALL_TILES.items():
            for planet in tile.planets:
                assert planet.type in self.VALID_PLANET_TYPES, (
                    f"{tile_id}: invalid planet type '{planet.type}'"
                )

    def test_all_printed_vp_non_negative(self):
        for tile_id, tile in ALL_TILES.items():
            assert tile.printed_vp >= 0, (
                f"{tile_id}: printed_vp is negative ({tile.printed_vp})"
            )

    def test_all_ancient_ship_counts_non_negative(self):
        for tile_id, tile in ALL_TILES.items():
            assert tile.ancient_ships_count >= 0, (
                f"{tile_id}: ancient_ships_count is negative ({tile.ancient_ships_count})"
            )

    def test_neutral_defender_values_valid(self):
        for tile_id, tile in ALL_TILES.items():
            assert tile.neutral_defender in self.VALID_NEUTRAL_DEFENDERS, (
                f"{tile_id}: invalid neutral_defender '{tile.neutral_defender}'"
            )

    def test_gcds_is_only_tile_with_gcds_defender(self):
        gcds_tiles = [
            tile_id for tile_id, tile in ALL_TILES.items()
            if tile.neutral_defender == "gcds"
        ]
        assert gcds_tiles == ["GC"], (
            f"Expected only GC to have gcds defender, got: {gcds_tiles}"
        )

    def test_ancient_defender_matches_ancient_ship_count(self):
        """Any tile with ancient_ships_count > 0 should have neutral_defender="ancient"
        (except GC which has "gcds")."""
        for tile_id, tile in ALL_TILES.items():
            if tile_id == "GC":
                continue
            if tile.ancient_ships_count > 0:
                assert tile.neutral_defender == "ancient", (
                    f"{tile_id}: has ancient_ships_count={tile.ancient_ships_count} "
                    f"but neutral_defender='{tile.neutral_defender}'"
                )


class TestSectorRingField:
    """Validate ring field values per tile category."""

    def test_galactic_center_ring_is_zero(self):
        assert GALACTIC_CENTER.ring == 0

    def test_all_inner_ring_tiles_have_ring_1(self):
        for tile in INNER_RING_TILES:
            assert tile.ring == 1, (
                f"{tile.tile_id}: expected ring=1, got {tile.ring}"
            )

    def test_all_outer_ring_tiles_have_ring_2(self):
        for tile in OUTER_RING_TILES:
            assert tile.ring == 2, (
                f"{tile.tile_id}: expected ring=2, got {tile.ring}"
            )

    def test_homeworld_and_starting_sectors_have_ring_minus_one(self):
        for tile in list(HOMEWORLD_TILES.values()) + list(STARTING_SECTOR_TILES.values()):
            assert tile.ring == -1, (
                f"{tile.tile_id}: expected ring=-1, got {tile.ring}"
            )


class TestSectorPrintedVP:
    """Validate printed VP values are rules-reasonable."""

    def test_galactic_center_printed_vp_is_4(self):
        assert GALACTIC_CENTER.printed_vp == 4

    def test_homeworld_tiles_have_zero_printed_vp(self):
        for faction_id, tile in HOMEWORLD_TILES.items():
            assert tile.printed_vp == 0, (
                f"Homeworld {faction_id}: expected printed_vp=0, got {tile.printed_vp}"
            )

    def test_starting_sector_tiles_have_zero_printed_vp(self):
        for faction_id, tile in STARTING_SECTOR_TILES.items():
            assert tile.printed_vp == 0, (
                f"Starting sector {faction_id}: expected printed_vp=0, got {tile.printed_vp}"
            )

    def test_all_inner_ring_tiles_have_positive_printed_vp(self):
        for tile in INNER_RING_TILES:
            assert tile.printed_vp > 0, (
                f"{tile.tile_id}: inner ring tiles should have positive printed_vp, "
                f"got {tile.printed_vp}"
            )

    def test_all_outer_ring_tiles_have_positive_printed_vp(self):
        for tile in OUTER_RING_TILES:
            assert tile.printed_vp > 0, (
                f"{tile.tile_id}: outer ring tiles should have positive printed_vp, "
                f"got {tile.printed_vp}"
            )


class TestSpecialFlags:
    """Validate special_flags field for tiles that have full wormhole coverage."""

    def test_galactic_center_has_full_wormhole_flag(self):
        assert "full_wormhole" in GALACTIC_CENTER.special_flags

    def test_i12_has_full_wormhole_flag(self):
        i12 = get_tile("I12")
        assert "full_wormhole" in i12.special_flags

    def test_o10_has_full_wormhole_flag(self):
        o10 = get_tile("O10")
        assert "full_wormhole" in o10.special_flags

    def test_tiles_with_full_wormhole_have_all_six_directions(self):
        for tile_id, tile in ALL_TILES.items():
            if "full_wormhole" in tile.special_flags:
                assert sorted(tile.wormholes) == [0, 1, 2, 3, 4, 5], (
                    f"{tile_id}: has full_wormhole flag but wormholes={tile.wormholes}"
                )


# ===========================================================================
# Discovery tile tests
# ===========================================================================


class TestDiscoveryTileCatalog:
    """Validate the discovery tile deck."""

    def test_deck_has_18_tiles(self):
        assert len(DISCOVERY_TILE_TEMPLATES) == 18, (
            f"Expected 18 discovery tiles, got {len(DISCOVERY_TILE_TEMPLATES)}"
        )

    def test_list_discovery_tiles_returns_18(self):
        assert len(list_discovery_tiles()) == 18

    def test_all_discovery_ids_are_unique(self):
        ids = [t.discovery_id for t in DISCOVERY_TILE_TEMPLATES]
        assert len(ids) == len(set(ids)), (
            f"Duplicate discovery IDs found: {[i for i in ids if ids.count(i) > 1]}"
        )

    def test_all_effect_types_are_valid(self):
        for tile in DISCOVERY_TILE_TEMPLATES:
            assert tile.effect_type in VALID_EFFECT_TYPES, (
                f"{tile.discovery_id}: invalid effect_type '{tile.effect_type}'"
            )

    def test_vp_value_non_negative(self):
        for tile in DISCOVERY_TILE_TEMPLATES:
            assert tile.vp_value >= 0, (
                f"{tile.discovery_id}: negative vp_value {tile.vp_value}"
            )

    def test_effect_value_non_negative(self):
        for tile in DISCOVERY_TILE_TEMPLATES:
            assert tile.effect_value >= 0, (
                f"{tile.discovery_id}: negative effect_value {tile.effect_value}"
            )

    def test_orbital_tiles_have_vp_value_1(self):
        orbitals = [t for t in DISCOVERY_TILE_TEMPLATES if t.effect_type == "orbital"]
        assert len(orbitals) == 2, f"Expected 2 orbital tiles, got {len(orbitals)}"
        for tile in orbitals:
            assert tile.vp_value == 1, (
                f"{tile.discovery_id}: orbital tile should have vp_value=1, got {tile.vp_value}"
            )

    def test_empty_tiles_have_zero_effect_value(self):
        empties = [t for t in DISCOVERY_TILE_TEMPLATES if t.effect_type == "empty"]
        assert len(empties) >= 1
        for tile in empties:
            assert tile.effect_value == 0

    def test_resource_tiles_have_positive_effect_value(self):
        resource_types = {"money", "science", "materials"}
        resource_tiles = [t for t in DISCOVERY_TILE_TEMPLATES if t.effect_type in resource_types]
        assert len(resource_tiles) >= 6
        for tile in resource_tiles:
            assert tile.effect_value > 0, (
                f"{tile.discovery_id}: resource tile should have positive effect_value"
            )

    def test_get_discovery_tile_returns_correct_tile(self):
        tile = get_discovery_tile("disc_money_2a")
        assert tile.effect_type == "money"
        assert tile.effect_value == 2

    def test_get_discovery_tile_raises_for_unknown(self):
        with pytest.raises(KeyError):
            get_discovery_tile("nonexistent_discovery")

    def test_ancient_cruiser_tiles_present(self):
        ancient = [t for t in DISCOVERY_TILE_TEMPLATES if t.effect_type == "ancient_cruiser"]
        assert len(ancient) == 2, f"Expected 2 ancient_cruiser tiles, got {len(ancient)}"

    def test_graviton_source_tile_present(self):
        graviton = [t for t in DISCOVERY_TILE_TEMPLATES if t.effect_type == "graviton_source"]
        assert len(graviton) == 1, f"Expected 1 graviton_source tile, got {len(graviton)}"

    def test_rare_technology_tile_present(self):
        rare = [t for t in DISCOVERY_TILE_TEMPLATES if t.effect_type == "rare_technology"]
        assert len(rare) == 1, f"Expected 1 rare_technology tile, got {len(rare)}"


# ===========================================================================
# Reputation tile tests
# ===========================================================================


class TestReputationTileCatalog:
    """Validate the reputation tile deck."""

    def test_deck_has_16_tiles(self):
        assert len(REPUTATION_TILES) == 16, (
            f"Expected 16 reputation tiles, got {len(REPUTATION_TILES)}"
        )

    def test_list_reputation_tiles_returns_16(self):
        assert len(list_reputation_tiles()) == 16

    def test_all_reputation_ids_are_unique(self):
        ids = [t.reputation_id for t in REPUTATION_TILES]
        assert len(ids) == len(set(ids)), (
            f"Duplicate reputation IDs found: {[i for i in ids if ids.count(i) > 1]}"
        )

    def test_all_vp_values_are_valid(self):
        for tile in REPUTATION_TILES:
            assert tile.vp_value in VALID_VP_VALUES, (
                f"{tile.reputation_id}: invalid vp_value {tile.vp_value}, "
                f"must be one of {VALID_VP_VALUES}"
            )

    def test_four_tiles_per_vp_value(self):
        for vp in [1, 2, 3, 4]:
            count = sum(1 for t in REPUTATION_TILES if t.vp_value == vp)
            assert count == 4, (
                f"Expected 4 tiles with vp_value={vp}, got {count}"
            )

    def test_total_deck_vp_is_40(self):
        """4x1 + 4x2 + 4x3 + 4x4 = 4 + 8 + 12 + 16 = 40 VP total in deck."""
        total = sum(t.vp_value for t in REPUTATION_TILES)
        assert total == 40, f"Expected total deck VP of 40, got {total}"

    def test_get_reputation_tile_returns_correct_tile(self):
        tile = get_reputation_tile("rep_4_a")
        assert tile.vp_value == 4

    def test_get_reputation_tile_raises_for_unknown(self):
        with pytest.raises(KeyError):
            get_reputation_tile("nonexistent_reputation")

    def test_all_reputation_names_non_empty(self):
        for tile in REPUTATION_TILES:
            assert tile.name, f"{tile.reputation_id}: name is empty"


# ===========================================================================
# NPC blueprint tests
# ===========================================================================


class TestNPCBlueprintCatalog:
    """Validate NPC ship blueprint definitions."""

    def test_three_npc_types_defined(self):
        assert len(NPC_BLUEPRINTS) == 3, (
            f"Expected 3 NPC blueprints (ancient, guardian, gcds), "
            f"got {len(NPC_BLUEPRINTS)}: {list(NPC_BLUEPRINTS)}"
        )

    def test_all_npc_types_present(self):
        assert "ancient_cruiser" in NPC_BLUEPRINTS
        assert "guardian" in NPC_BLUEPRINTS
        assert "gcds" in NPC_BLUEPRINTS

    def test_npc_types_are_valid(self):
        for npc_id, bp in NPC_BLUEPRINTS.items():
            assert bp.npc_type in VALID_NPC_TYPES, (
                f"{npc_id}: invalid npc_type '{bp.npc_type}'"
            )

    def test_all_stats_non_negative(self):
        for npc_id, bp in NPC_BLUEPRINTS.items():
            assert bp.initiative >= 0, f"{npc_id}: negative initiative"
            assert bp.base_hull >= 0, f"{npc_id}: negative base_hull"
            assert bp.computer_bonus >= 0, f"{npc_id}: negative computer_bonus"
            assert bp.shield_bonus >= 0, f"{npc_id}: negative shield_bonus"
            assert bp.count_per_sector >= 1, f"{npc_id}: count_per_sector < 1"

    def test_each_npc_has_at_least_one_weapon(self):
        for npc_id, bp in NPC_BLUEPRINTS.items():
            has_weapon = len(bp.cannons) > 0 or len(bp.missiles) > 0
            assert has_weapon, f"{npc_id}: NPC has no cannons or missiles"

    def test_ancient_stats(self):
        bp = get_npc_blueprint("ancient_cruiser")
        assert bp.npc_type == "ancient"
        assert bp.initiative >= 1
        assert bp.base_hull >= 1
        assert len(bp.cannons) >= 1

    def test_guardian_stronger_than_ancient(self):
        ancient = get_npc_blueprint("ancient_cruiser")
        guardian = get_npc_blueprint("guardian")
        # Guardians should be harder to defeat than basic Ancients
        assert (
            guardian.base_hull > ancient.base_hull
            or guardian.initiative > ancient.initiative
            or len(guardian.cannons) > len(ancient.cannons)
        ), "Guardian should be stronger than Ancient on at least one stat"

    def test_gcds_is_strongest(self):
        guardian = get_npc_blueprint("guardian")
        gcds = get_npc_blueprint("gcds")
        assert gcds.base_hull > guardian.base_hull, (
            f"GCDS hull {gcds.base_hull} should exceed Guardian hull {guardian.base_hull}"
        )
        assert gcds.initiative >= guardian.initiative

    def test_gcds_has_missiles(self):
        gcds = get_npc_blueprint("gcds")
        assert len(gcds.missiles) > 0, "GCDS should have missile weapons"

    def test_get_npc_blueprint_raises_for_unknown(self):
        with pytest.raises(KeyError):
            get_npc_blueprint("nonexistent_npc")

    def test_list_npc_blueprints_returns_three(self):
        assert len(list_npc_blueprints()) == 3


# ===========================================================================
# Setup rules tests
# ===========================================================================


class TestSetupRulesPlayerCounts:
    """Validate player-count-dependent setup configurations."""

    def test_valid_player_counts_are_2_through_6(self):
        assert VALID_PLAYER_COUNTS == frozenset({2, 3, 4, 5, 6})

    def test_all_valid_player_counts_have_configs(self):
        for pc in VALID_PLAYER_COUNTS:
            config = get_setup_config(pc)
            assert config.player_count == pc

    def test_get_setup_config_raises_for_invalid_count(self):
        for invalid in [0, 1, 7, 10, -1]:
            with pytest.raises(ValueError, match="Invalid player count"):
                get_setup_config(invalid)

    def test_player_position_count_matches_player_count(self):
        for pc in VALID_PLAYER_COUNTS:
            config = get_setup_config(pc)
            assert len(config.player_position_indices) == pc, (
                f"{pc}-player: expected {pc} player positions, "
                f"got {len(config.player_position_indices)}"
            )

    def test_six_player_has_no_guardian_positions(self):
        config = get_setup_config(6)
        assert config.guardian_position_indices == []

    def test_six_player_has_no_guardian_sectors(self):
        assert not has_guardian_sectors(6)

    def test_fewer_than_six_players_have_guardian_sectors(self):
        for pc in [2, 3, 4, 5]:
            assert has_guardian_sectors(pc), f"{pc}-player: should have guardian sectors"

    def test_guardian_plus_player_positions_cover_all_six(self):
        """Player positions and guardian positions together must equal {0,1,2,3,4,5}."""
        for pc in VALID_PLAYER_COUNTS:
            config = get_setup_config(pc)
            combined = set(config.player_position_indices) | set(config.guardian_position_indices)
            assert combined == set(range(6)), (
                f"{pc}-player: combined positions {sorted(combined)} != {{0..5}}"
            )

    def test_player_and_guardian_positions_disjoint(self):
        for pc in VALID_PLAYER_COUNTS:
            config = get_setup_config(pc)
            overlap = set(config.player_position_indices) & set(config.guardian_position_indices)
            assert not overlap, (
                f"{pc}-player: positions {overlap} appear in both player and guardian lists"
            )

    def test_all_position_indices_in_valid_range(self):
        for pc in VALID_PLAYER_COUNTS:
            config = get_setup_config(pc)
            for idx in config.player_position_indices + config.guardian_position_indices:
                assert 0 <= idx <= 5, (
                    f"{pc}-player: position index {idx} out of range 0-5"
                )

    def test_inner_tiles_to_draw_fits_pool(self):
        for pc in VALID_PLAYER_COUNTS:
            config = get_setup_config(pc)
            assert config.inner_tiles_to_draw <= len(INNER_RING_TILES), (
                f"{pc}-player: requests {config.inner_tiles_to_draw} inner tiles "
                f"but pool has {len(INNER_RING_TILES)}"
            )

    def test_outer_tiles_to_draw_fits_pool(self):
        for pc in VALID_PLAYER_COUNTS:
            config = get_setup_config(pc)
            assert config.outer_tiles_to_draw <= len(OUTER_RING_TILES), (
                f"{pc}-player: requests {config.outer_tiles_to_draw} outer tiles "
                f"but pool has {len(OUTER_RING_TILES)}"
            )

    def test_more_players_draw_more_tiles(self):
        """Higher player counts should use more tiles."""
        counts = sorted(VALID_PLAYER_COUNTS)
        inner_draws = [get_setup_config(pc).inner_tiles_to_draw for pc in counts]
        for i in range(len(inner_draws) - 1):
            assert inner_draws[i] <= inner_draws[i + 1], (
                f"Inner tile draw is not monotonically increasing: {list(zip(counts, inner_draws))}"
            )

    def test_max_rounds_is_nine(self):
        for pc in VALID_PLAYER_COUNTS:
            config = get_setup_config(pc)
            assert config.max_rounds == 9


class TestSetupRulesPositions:
    """Validate homeworld and starting sector position coordinates."""

    def test_six_homeworld_positions_defined(self):
        assert len(HOMEWORLD_POSITIONS) == 6

    def test_six_starting_sector_positions_defined(self):
        assert len(STARTING_SECTOR_POSITIONS) == 6

    def test_homeworld_positions_are_all_at_radius_3(self):
        """All homeworld positions should be exactly 3 hexes from the origin."""
        for i, pos in enumerate(HOMEWORLD_POSITIONS):
            # Axial distance from origin = max(|q|, |r|, |q+r|)
            dist = max(abs(pos.q), abs(pos.r), abs(pos.q + pos.r))
            assert dist == 3, (
                f"Homeworld position {i} ({pos.q},{pos.r}) has distance {dist}, expected 3"
            )

    def test_homeworld_positions_are_unique(self):
        assert len(set(HOMEWORLD_POSITIONS)) == 6

    def test_starting_sector_positions_are_unique(self):
        assert len(set(STARTING_SECTOR_POSITIONS)) == 6

    def test_starting_sectors_closer_to_center_than_homeworlds(self):
        """Starting sectors should be at radius 2 (closer to GC than homeworlds)."""
        for i, pos in enumerate(STARTING_SECTOR_POSITIONS):
            dist = max(abs(pos.q), abs(pos.r), abs(pos.q + pos.r))
            assert dist == 2, (
                f"Starting sector position {i} ({pos.q},{pos.r}) has distance {dist}, expected 2"
            )

    def test_get_player_positions_returns_correct_count(self):
        for pc in VALID_PLAYER_COUNTS:
            positions = get_player_positions(pc)
            assert len(positions) == pc, (
                f"{pc}-player: expected {pc} player positions, got {len(positions)}"
            )

    def test_get_guardian_positions_returns_correct_count(self):
        for pc in VALID_PLAYER_COUNTS:
            config = get_setup_config(pc)
            guardian_pos = get_guardian_positions(pc)
            assert len(guardian_pos) == len(config.guardian_position_indices)

    def test_get_guardian_positions_empty_for_six_players(self):
        assert get_guardian_positions(6) == []


class TestSetupRulesValidators:
    """Validate the built-in validation helper functions."""

    def test_validate_tile_pool_sizes_returns_no_errors(self):
        errors = validate_tile_pool_sizes()
        assert errors == [], f"Tile pool size validation errors: {errors}"

    def test_validate_player_positions_returns_no_errors(self):
        errors = validate_player_positions()
        assert errors == [], f"Player position validation errors: {errors}"


class TestOptionalModules:
    """Validate optional module catalog."""

    def test_two_optional_modules_defined(self):
        assert "hyperlanes" in OPTIONAL_MODULES
        assert "hyperportals" in OPTIONAL_MODULES

    def test_modules_disabled_by_default(self):
        for module_id, module in OPTIONAL_MODULES.items():
            assert not module.enabled_by_default, (
                f"Module '{module_id}' should be disabled by default"
            )

    def test_modules_have_non_empty_descriptions(self):
        for module_id, module in OPTIONAL_MODULES.items():
            assert module.description, f"Module '{module_id}' has empty description"
            assert module.name, f"Module '{module_id}' has empty name"
