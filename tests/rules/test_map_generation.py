"""rules: Task 6 - Galaxy Setup & Map Generation tests.

Validates the rules-accurate galaxy generator:
  - Correct tile placement for 2/3/4/5/6-player games
  - Guardian sector placement at unused homeworld corners
  - Six-player exception: no guardian sectors
  - SectorToken creation for guardians, ancients, and GCDS
  - Homeworld and starting-sector wormhole orientation (inward-facing)
  - Wormhole-facing validation function
  - Optional module (Hyperlanes / Hyperportals) framework support
  - Map representation builder returns consistent data
"""

import pytest
from sqlalchemy import select

from app.data.setup_rules import (
    SETUP_CONFIGS,
    get_guardian_positions,
    has_guardian_sectors,
)
from app.data.system_tiles import (
    GALACTIC_CENTER,
    GUARDIAN_SECTOR,
    HOMEWORLD_TILES,
    STARTING_SECTOR_TILES,
    SystemTile,
)
from app.models.game import Game
from app.models.hex_tile import HexTile, TileType
from app.models.player import Player
from app.models.sector_token import SectorToken
from app.models.user import User
from app.services.map_generator import (
    build_map_representation,
    effective_wormholes,
    generate_map,
    validate_placement_wormholes,
)


# ---------------------------------------------------------------------------
# Helper fixtures
# ---------------------------------------------------------------------------

FACTION_IDS = [
    "human",
    "eridani_empire",
    "hydran_progress",
    "planta",
    "descendants_of_draco",
    "mechanema",
    "orion_hegemony",
    "exiles",
    "terran_directorate",
    "the_enlightened",
]


async def _make_game_and_players(
    db,
    n_players: int,
    rules_modules: list[str] | None = None,
) -> tuple[Game, list[Player]]:
    """Create a minimal Game and n_players Players in the database."""
    game = Game(
        name=f"Test {n_players}p game",
        max_players=n_players,
        rules_modules=rules_modules,
    )
    db.add(game)
    await db.flush()

    players = []
    faction_list = FACTION_IDS[:n_players]
    for i, fid in enumerate(faction_list):
        # We need a user first (FK constraint)
        user = User(username=f"user_{n_players}_{i}", hashed_password="x", email=f"u{n_players}{i}@t.com")
        db.add(user)
        await db.flush()

        player = Player(
            game_id=game.id,
            user_id=user.id,
            faction_id=fid,
            turn_order=i,
        )
        db.add(player)
    await db.flush()

    players_result = await db.execute(
        select(Player).where(Player.game_id == game.id).order_by(Player.turn_order)
    )
    players = list(players_result.scalars().all())
    return game, players


# ---------------------------------------------------------------------------
# Player-count geometry tests
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("n_players", [2, 3, 4, 5, 6])
async def test_galactic_center_placed(db_session, n_players):
    """GC tile must always be placed at (0,0) and pre-explored."""
    game, players = await _make_game_and_players(db_session, n_players)
    await generate_map(db_session, game.id, players)

    result = await db_session.execute(
        select(HexTile).where(
            HexTile.game_id == game.id,
            HexTile.tile_type == TileType.galactic_center,
        )
    )
    tiles = list(result.scalars().all())
    assert len(tiles) == 1
    gc = tiles[0]
    assert gc.q == 0
    assert gc.r == 0
    assert gc.is_explored is True
    assert gc.tile_template_id == GALACTIC_CENTER.tile_id


@pytest.mark.parametrize("n_players", [2, 3, 4, 5, 6])
async def test_homeworld_count(db_session, n_players):
    """Exactly n_players homeworld tiles placed, each pre-explored and owned."""
    game, players = await _make_game_and_players(db_session, n_players)
    await generate_map(db_session, game.id, players)

    result = await db_session.execute(
        select(HexTile).where(
            HexTile.game_id == game.id,
            HexTile.tile_type == TileType.homeworld,
        )
    )
    hw_tiles = list(result.scalars().all())
    # homeworld type includes guardian sectors in our model (same tile_type)
    # filter to only player-owned ones
    player_hw = [t for t in hw_tiles if t.owner_player_id is not None]
    assert len(player_hw) == n_players
    for t in player_hw:
        assert t.is_explored is True


@pytest.mark.parametrize("n_players", [2, 3, 4, 5, 6])
async def test_starting_sector_count(db_session, n_players):
    """Exactly n_players starting_sector tiles placed, each pre-explored and owned."""
    game, players = await _make_game_and_players(db_session, n_players)
    await generate_map(db_session, game.id, players)

    result = await db_session.execute(
        select(HexTile).where(
            HexTile.game_id == game.id,
            HexTile.tile_type == TileType.starting_sector,
        )
    )
    ss_tiles = list(result.scalars().all())
    assert len(ss_tiles) == n_players
    for t in ss_tiles:
        assert t.is_explored is True
        assert t.owner_player_id is not None


@pytest.mark.parametrize("n_players", [2, 3, 4, 5, 6])
async def test_no_duplicate_positions(db_session, n_players):
    """No two tiles share the same (q, r) position."""
    game, players = await _make_game_and_players(db_session, n_players)
    await generate_map(db_session, game.id, players)

    result = await db_session.execute(
        select(HexTile).where(HexTile.game_id == game.id)
    )
    tiles = list(result.scalars().all())
    positions = [(t.q, t.r) for t in tiles]
    assert len(positions) == len(set(positions)), "Duplicate positions found in map"


# ---------------------------------------------------------------------------
# Guardian placement tests
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("n_players", [2, 3, 4, 5])
async def test_guardian_sectors_placed(db_session, n_players):
    """Sub-6-player games must have guardian sectors at unused homeworld corners."""
    game, players = await _make_game_and_players(db_session, n_players)
    await generate_map(db_session, game.id, players)

    config = SETUP_CONFIGS[n_players]
    expected_count = len(config.guardian_position_indices)

    result = await db_session.execute(
        select(HexTile).where(
            HexTile.game_id == game.id,
            HexTile.tile_type == TileType.homeworld,
            HexTile.owner_player_id.is_(None),
        )
    )
    guardian_tiles = list(result.scalars().all())
    assert len(guardian_tiles) == expected_count


@pytest.mark.parametrize("n_players", [2, 3, 4, 5])
async def test_guardian_positions_are_correct(db_session, n_players):
    """Guardian sectors must sit at the expected axial coordinates."""
    game, players = await _make_game_and_players(db_session, n_players)
    await generate_map(db_session, game.id, players)

    expected_positions = {
        (p.q, p.r) for p in get_guardian_positions(n_players)
    }

    result = await db_session.execute(
        select(HexTile).where(
            HexTile.game_id == game.id,
            HexTile.tile_type == TileType.homeworld,
            HexTile.owner_player_id.is_(None),
        )
    )
    guardian_tiles = list(result.scalars().all())
    actual_positions = {(t.q, t.r) for t in guardian_tiles}
    assert actual_positions == expected_positions


async def test_six_player_no_guardians(db_session):
    """6-player game must have NO guardian sector tiles."""
    game, players = await _make_game_and_players(db_session, 6)
    await generate_map(db_session, game.id, players)

    assert not has_guardian_sectors(6)

    result = await db_session.execute(
        select(HexTile).where(
            HexTile.game_id == game.id,
            HexTile.tile_type == TileType.homeworld,
            HexTile.owner_player_id.is_(None),
        )
    )
    guardian_tiles = list(result.scalars().all())
    assert len(guardian_tiles) == 0


async def test_guardian_tile_template(db_session):
    """Guardian sectors must reference the GUARDIAN_SECTOR tile template."""
    game, players = await _make_game_and_players(db_session, 2)
    await generate_map(db_session, game.id, players)

    result = await db_session.execute(
        select(HexTile).where(
            HexTile.game_id == game.id,
            HexTile.tile_type == TileType.homeworld,
            HexTile.owner_player_id.is_(None),
        )
    )
    guardian_tiles = list(result.scalars().all())
    for t in guardian_tiles:
        assert t.tile_template_id == GUARDIAN_SECTOR.tile_id
        assert t.is_explored is True


# ---------------------------------------------------------------------------
# SectorToken tests
# ---------------------------------------------------------------------------

async def test_gcds_token_created(db_session):
    """GCDS token must be created at the Galactic Center tile."""
    game, players = await _make_game_and_players(db_session, 2)
    await generate_map(db_session, game.id, players)

    gc_result = await db_session.execute(
        select(HexTile).where(
            HexTile.game_id == game.id,
            HexTile.tile_type == TileType.galactic_center,
        )
    )
    gc_tile = gc_result.scalar_one()

    token_result = await db_session.execute(
        select(SectorToken).where(
            SectorToken.hex_tile_id == gc_tile.id,
            SectorToken.token_type == "gcds",
        )
    )
    tokens = list(token_result.scalars().all())
    assert len(tokens) == 1
    assert tokens[0].ship_count == 1
    assert tokens[0].is_alive is True


@pytest.mark.parametrize("n_players", [2, 3, 4, 5])
async def test_guardian_tokens_created(db_session, n_players):
    """Each guardian sector tile must have exactly one guardian SectorToken."""
    game, players = await _make_game_and_players(db_session, n_players)
    await generate_map(db_session, game.id, players)

    config = SETUP_CONFIGS[n_players]
    expected_guardian_count = len(config.guardian_position_indices)

    token_result = await db_session.execute(
        select(SectorToken).where(
            SectorToken.game_id == game.id,
            SectorToken.token_type == "guardian",
        )
    )
    guardian_tokens = list(token_result.scalars().all())
    assert len(guardian_tokens) == expected_guardian_count
    for tok in guardian_tokens:
        assert tok.ship_count == 1
        assert tok.is_alive is True


async def test_six_player_no_guardian_tokens(db_session):
    """6-player game must have no guardian tokens."""
    game, players = await _make_game_and_players(db_session, 6)
    await generate_map(db_session, game.id, players)

    token_result = await db_session.execute(
        select(SectorToken).where(
            SectorToken.game_id == game.id,
            SectorToken.token_type == "guardian",
        )
    )
    tokens = list(token_result.scalars().all())
    assert len(tokens) == 0


async def test_ancient_tokens_created_for_defender_tiles(db_session):
    """Tiles with ancient_ships_count > 0 must have ancient SectorTokens."""
    game, players = await _make_game_and_players(db_session, 2)
    await generate_map(db_session, game.id, players)

    token_result = await db_session.execute(
        select(SectorToken).where(
            SectorToken.game_id == game.id,
            SectorToken.token_type == "ancient",
        )
    )
    ancient_tokens = list(token_result.scalars().all())
    # There are multiple inner/outer tiles with ancients; at minimum 1 must be created
    assert len(ancient_tokens) >= 1
    for tok in ancient_tokens:
        assert tok.ship_count >= 1
        assert tok.is_alive is True


# ---------------------------------------------------------------------------
# Wormhole orientation tests
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("n_players,spoke_idx", [
    (2, 0), (2, 3),
    (3, 0), (3, 2), (3, 4),
])
async def test_homeworld_wormhole_faces_inward(db_session, n_players, spoke_idx):
    """Homeworld wormhole must face toward the Galactic Center.

    For spoke `spoke_idx`, the inward direction is (spoke_idx + 3) % 6.
    """
    game, players = await _make_game_and_players(db_session, n_players)
    await generate_map(db_session, game.id, players)

    config = SETUP_CONFIGS[n_players]
    if spoke_idx not in config.player_position_indices:
        pytest.skip(f"spoke {spoke_idx} not used for {n_players}-player game")

    turn_idx = config.player_position_indices.index(spoke_idx)
    sorted_players = sorted(players, key=lambda p: p.turn_order if p.turn_order is not None else 0)
    player = sorted_players[turn_idx]

    result = await db_session.execute(
        select(HexTile).where(
            HexTile.game_id == game.id,
            HexTile.tile_type == TileType.homeworld,
            HexTile.owner_player_id == player.id,
        )
    )
    hw_tile = result.scalar_one()

    faction_key = player.faction_id
    hw_template = HOMEWORLD_TILES[faction_key]
    wormholes = effective_wormholes(hw_template, hw_tile.rotation)

    # Inward direction = (spoke_idx + 3) % 6
    inward = (spoke_idx + 3) % 6
    assert inward in wormholes, (
        f"Homeworld for spoke {spoke_idx} rotation={hw_tile.rotation} "
        f"wormholes={wormholes} does not include inward direction {inward}"
    )


async def test_starting_sector_wormholes(db_session):
    """Starting sector wormholes [0,3] rotated by spoke_idx give correct directions."""
    n_players = 2
    game, players = await _make_game_and_players(db_session, n_players)
    await generate_map(db_session, game.id, players)

    config = SETUP_CONFIGS[n_players]
    sorted_players = sorted(players, key=lambda p: p.turn_order if p.turn_order is not None else 0)

    for turn_idx, player in enumerate(sorted_players):
        spoke_idx = config.player_position_indices[turn_idx]
        faction_key = player.faction_id
        ss_template = STARTING_SECTOR_TILES[faction_key]

        result = await db_session.execute(
            select(HexTile).where(
                HexTile.game_id == game.id,
                HexTile.tile_type == TileType.starting_sector,
                HexTile.owner_player_id == player.id,
            )
        )
        ss_tile = result.scalar_one()
        wormholes = effective_wormholes(ss_template, ss_tile.rotation)

        # The starting sector default wormholes are [0, 3].
        # After rotation by spoke_idx they become [(0+spoke_idx)%6, (3+spoke_idx)%6].
        expected_wh = {spoke_idx % 6, (spoke_idx + 3) % 6}
        assert wormholes == expected_wh, (
            f"Starting sector for spoke {spoke_idx}: expected wormholes {expected_wh}, "
            f"got {wormholes}"
        )


# ---------------------------------------------------------------------------
# Wormhole-facing validation function tests
# ---------------------------------------------------------------------------

def test_validate_placement_no_errors_on_aligned_tiles():
    """Two fully-open (full_wormhole) tiles placed adjacent to each other should have no errors."""
    # GC tile is full_wormhole; placing another full_wormhole adjacent should be fine

    full_wh_tile = SystemTile(
        tile_id="TEST_FWH",
        name="Test Full Wormhole",
        tile_category="inner",
        wormholes=[0, 1, 2, 3, 4, 5],
    )

    placed_tile = HexTile(
        game_id=1,
        q=0,
        r=0,
        tile_template_id=GALACTIC_CENTER.tile_id,
        rotation=0,
    )
    placed = {(0, 0): (placed_tile, GALACTIC_CENTER)}

    new_tile = HexTile(game_id=1, q=1, r=0, tile_template_id="TEST_FWH", rotation=0)
    errors = validate_placement_wormholes(new_tile, full_wh_tile, placed)
    assert errors == [], f"Expected no errors, got: {errors}"


def test_validate_placement_misaligned_wormhole():
    """Tile with wormhole facing a neighbour that has no matching wormhole should error."""

    # Tile A has wormhole in direction 0 (East)
    tile_a_tmpl = SystemTile(
        tile_id="TA",
        name="Tile A",
        tile_category="inner",
        wormholes=[0],  # East only
    )
    # Tile B (to the East, direction 0) has no wormhole in direction 3 (West)
    tile_b_tmpl = SystemTile(
        tile_id="TB",
        name="Tile B",
        tile_category="inner",
        wormholes=[1],  # NE only - does NOT face back toward A
    )

    tile_a = HexTile(game_id=1, q=0, r=0, tile_template_id="TA", rotation=0)
    placed = {(0, 0): (tile_a, tile_a_tmpl)}

    # Place tile_b to the East (q+1)
    tile_b = HexTile(game_id=1, q=1, r=0, tile_template_id="TB", rotation=0)
    errors = validate_placement_wormholes(tile_b, tile_b_tmpl, placed)
    # A has wormhole East toward B, but B has no West wormhole → error
    assert len(errors) >= 1


def test_validate_placement_no_neighbour_no_error():
    """Placing a tile with no explored neighbours should produce no errors."""

    tile_tmpl = SystemTile(
        tile_id="LONE",
        name="Lone Tile",
        tile_category="inner",
        wormholes=[0, 3],
    )
    new_tile = HexTile(game_id=1, q=5, r=5, tile_template_id="LONE", rotation=0)
    errors = validate_placement_wormholes(new_tile, tile_tmpl, {})
    assert errors == []


# ---------------------------------------------------------------------------
# Optional module handling
# ---------------------------------------------------------------------------

async def test_map_generates_with_hyperlanes_module(db_session):
    """Generating a map with the hyperlanes module enabled should not raise."""
    game, players = await _make_game_and_players(db_session, 2, rules_modules=["hyperlanes"])
    tiles = await generate_map(db_session, game.id, players, rules_modules=["hyperlanes"])
    assert len(tiles) > 0


async def test_map_generates_with_hyperportals_module(db_session):
    """Generating a map with the hyperportals module enabled should not raise."""
    game, players = await _make_game_and_players(db_session, 2, rules_modules=["hyperportals"])
    tiles = await generate_map(db_session, game.id, players, rules_modules=["hyperportals"])
    assert len(tiles) > 0


async def test_unknown_module_raises(db_session):
    """Passing an unrecognised module ID should raise ValueError."""
    game, players = await _make_game_and_players(db_session, 2)
    with pytest.raises(ValueError, match="Unknown rules module"):
        await generate_map(db_session, game.id, players, rules_modules=["galactic_council"])


# ---------------------------------------------------------------------------
# Map representation builder tests
# ---------------------------------------------------------------------------

async def test_build_map_representation_keys(db_session):
    """Map representation must contain 'game_id', 'tiles', and 'sector_tokens' keys."""
    game, players = await _make_game_and_players(db_session, 2)
    await generate_map(db_session, game.id, players)
    await db_session.commit()

    rep = await build_map_representation(db_session, game.id)
    assert "game_id" in rep
    assert "tiles" in rep
    assert "sector_tokens" in rep
    assert rep["game_id"] == game.id


async def test_build_map_representation_tile_count(db_session):
    """Map representation tiles list must have the same count as HexTile records."""
    game, players = await _make_game_and_players(db_session, 2)
    await generate_map(db_session, game.id, players)
    await db_session.commit()

    tiles_result = await db_session.execute(
        select(HexTile).where(HexTile.game_id == game.id)
    )
    db_tile_count = len(list(tiles_result.scalars().all()))

    rep = await build_map_representation(db_session, game.id)
    assert len(rep["tiles"]) == db_tile_count


async def test_build_map_representation_gc_tile(db_session):
    """GC tile in representation must be at (0,0) and have 'gcds' in defenders."""
    game, players = await _make_game_and_players(db_session, 2)
    await generate_map(db_session, game.id, players)
    await db_session.commit()

    rep = await build_map_representation(db_session, game.id)
    gc_entries = [t for t in rep["tiles"] if t["q"] == 0 and t["r"] == 0]
    assert len(gc_entries) == 1
    gc = gc_entries[0]
    assert gc["tile_type"] == "galactic_center"
    assert gc["is_explored"] is True
    gcds_defenders = [d for d in gc["defenders"] if d["token_type"] == "gcds"]
    assert len(gcds_defenders) == 1


async def test_build_map_representation_unexplored_hides_info(db_session):
    """Unexplored tiles should have empty wormholes and planets in the representation."""
    game, players = await _make_game_and_players(db_session, 2)
    await generate_map(db_session, game.id, players)
    await db_session.commit()

    rep = await build_map_representation(db_session, game.id)
    unexplored = [t for t in rep["tiles"] if not t["is_explored"]]
    assert len(unexplored) > 0
    for t in unexplored:
        assert t["wormholes"] == []
        assert t["planets"] == []


# ---------------------------------------------------------------------------
# Faction ID lookup tests
# ---------------------------------------------------------------------------

async def test_faction_id_lookup_used_over_species(db_session):
    """If faction_id is set, homeworld tile should match faction_id not species."""
    game = Game(name="Faction ID Test", max_players=2)
    db_session.add(game)
    await db_session.flush()

    user1 = User(username="u1_fid", hashed_password="x", email="u1fid@t.com")
    user2 = User(username="u2_fid", hashed_password="x", email="u2fid@t.com")
    db_session.add_all([user1, user2])
    await db_session.flush()

    # Player with faction_id="human" (species set to something different would be ignored)
    p1 = Player(game_id=game.id, user_id=user1.id, faction_id="human", turn_order=0)
    p2 = Player(game_id=game.id, user_id=user2.id, faction_id="mechanema", turn_order=1)
    db_session.add_all([p1, p2])
    await db_session.flush()

    await generate_map(db_session, game.id, [p1, p2])

    result = await db_session.execute(
        select(HexTile).where(
            HexTile.game_id == game.id,
            HexTile.tile_type == TileType.homeworld,
            HexTile.owner_player_id == p1.id,
        )
    )
    hw = result.scalar_one()
    assert hw.tile_template_id == HOMEWORLD_TILES["human"].tile_id


async def test_invalid_player_count_raises(db_session):
    """generate_map must raise ValueError for unsupported player counts."""
    game = Game(name="Bad Count", max_players=1)
    db_session.add(game)
    await db_session.flush()

    user = User(username="bad_u", hashed_password="x", email="bad@t.com")
    db_session.add(user)
    await db_session.flush()

    player = Player(game_id=game.id, user_id=user.id, faction_id="human", turn_order=0)
    db_session.add(player)
    await db_session.flush()

    with pytest.raises(ValueError, match="Unsupported player count"):
        await generate_map(db_session, game.id, [player])


async def test_player_without_faction_raises(db_session):
    """generate_map must raise ValueError if a player has no faction_id or species."""
    game = Game(name="No Faction", max_players=2)
    db_session.add(game)
    await db_session.flush()

    users = []
    for i in range(2):
        u = User(username=f"nofac{i}", hashed_password="x", email=f"nf{i}@t.com")
        db_session.add(u)
        await db_session.flush()
        users.append(u)

    players = [
        Player(game_id=game.id, user_id=users[0].id, faction_id=None, species=None, turn_order=0),
        Player(game_id=game.id, user_id=users[1].id, faction_id="human", turn_order=1),
    ]
    db_session.add_all(players)
    await db_session.flush()

    with pytest.raises(ValueError, match="neither faction_id nor species"):
        await generate_map(db_session, game.id, players)
