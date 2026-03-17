"""Tests for Task 9: Technology Market and Research Rules.

Covers:
- Rules-accurate taxonomy: Military, Grid, Nano, Rare, Ancient (no quantum)
- Tech market setup at game start (all researchable techs populated)
- Market row grouping: military/grid/nano for standard rows, rare for rare row
- Market availability: tech becomes unavailable after research
- Two players cannot research the same tech (market exclusivity)
- Prerequisite enforcement: cannot research without prerequisite
- Same-category discount: cost reduced 1 per owned tech in same category
- Minimum cost floor: effective cost never below 0
- Rare techs get no same-category discount
- Duplicate ownership rejection
- Discovery techs rejected via normal research
- Tech effect activation: flat income bonus applied immediately
- GET /games/{id}/tech-market endpoint
- GET /games/{id}/players/{id}/technologies/available endpoint
"""

import pytest
from sqlalchemy.ext.asyncio import AsyncSession
from httpx import AsyncClient

from app.data.technologies import (
    TechCategory,
    get_technology,
    list_researchable_technologies,
)
from app.models.game import Game, GamePhase, GameStatus
from app.models.player import Player, Species
from app.models.player_resources import PlayerResources
from app.models.user import User
from app.services.research_service import (
    apply_research,
    calculate_effective_cost,
    count_techs_in_category,
    get_player_tech_ids,
    get_tech_market,
    grant_technology,
    initialize_tech_market,
    validate_research,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

async def _make_game_and_player(
    db: AsyncSession, science: int = 20
) -> tuple[Game, Player, PlayerResources]:
    user = User(
        email=f"res_{id(db)}@test.com",
        username=f"res_{id(db)}",
        hashed_password="x",
    )
    db.add(user)
    await db.flush()

    game = Game(
        name=f"res-game-{id(db)}",
        status=GameStatus.active,
        max_players=2,
        current_round=1,
        current_phase=GamePhase.action,
        host_user_id=user.id,
    )
    db.add(game)
    await db.flush()

    player = Player(
        game_id=game.id,
        user_id=user.id,
        species=Species.human,
        turn_order=0,
    )
    db.add(player)
    await db.flush()

    resources = PlayerResources(
        player_id=player.id,
        money=10,
        science=science,
        materials=10,
        population_cubes={"money": 3, "science": 3, "materials": 3},
        tradespheres=0,
        colony_ships=3,
        influence_discs_total=11,
        influence_discs_used=0,
    )
    db.add(resources)
    await db.flush()

    return game, player, resources


async def register_and_login(
    client: AsyncClient, email: str, username: str, password: str = "testpass1"
) -> str:
    await client.post(
        "/auth/register",
        json={"email": email, "username": username, "password": password},
    )
    resp = await client.post("/auth/login", json={"email": email, "password": password})
    return resp.json()["access_token"]


def auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


async def setup_started_game(client: AsyncClient, num_players: int = 2) -> tuple[list[str], dict]:
    factions = ["terran_directorate", "planta", "mechanema", "orion_hegemony"][:num_players]
    tokens = []
    for i in range(num_players):
        t = await register_and_login(
            client, f"res9_{i}_{id(client)}@test.com", f"res9_{i}_{id(client)}"
        )
        tokens.append(t)

    resp = await client.post(
        "/games",
        json={"name": f"res9 game {id(client)}", "max_players": num_players},
        headers=auth(tokens[0]),
    )
    game_id = resp.json()["id"]

    for i in range(1, num_players):
        inv = await client.post(
            f"/games/{game_id}/invite",
            json={"invitee_email": f"res9_{i}_{id(client)}@test.com"},
            headers=auth(tokens[0]),
        )
        tok = inv.json()["token"]
        await client.post(
            f"/games/{game_id}/join",
            json={"token": tok},
            headers=auth(tokens[i]),
        )

    for i in range(num_players):
        await client.post(
            f"/games/{game_id}/select-faction",
            json={"faction_id": factions[i]},
            headers=auth(tokens[i]),
        )

    start = await client.post(f"/games/{game_id}/start", headers=auth(tokens[0]))
    assert start.status_code == 200
    return tokens, start.json()


# ---------------------------------------------------------------------------
# Technology taxonomy
# ---------------------------------------------------------------------------

def test_no_quantum_category():
    """TechCategory must not contain 'quantum' — it was incorrect."""
    assert not hasattr(TechCategory, "quantum")
    categories = {c.value for c in TechCategory}
    assert "quantum" not in categories


def test_standard_categories_exist():
    assert TechCategory.military.value == "military"
    assert TechCategory.grid.value == "grid"
    assert TechCategory.nano.value == "nano"
    assert TechCategory.rare.value == "rare"
    assert TechCategory.ancient.value == "ancient"


def test_weapon_techs_are_military():
    """Cannon and missile techs must be in the military category."""
    for tech_id in ("ion_cannon", "plasma_cannon", "antimatter_cannon",
                    "flux_missile", "plasma_missile", "positron_computer"):
        tech = get_technology(tech_id)
        assert tech.category == TechCategory.military, (
            f"{tech_id} should be military, got {tech.category}"
        )


def test_drive_and_source_techs_are_grid():
    for tech_id in ("nuclear_drive", "fusion_drive", "warp_drive",
                    "nuclear_source", "fusion_source", "antimatter_source"):
        tech = get_technology(tech_id)
        assert tech.category == TechCategory.grid


def test_economy_techs_are_nano():
    for tech_id in ("advanced_mining", "nanorobots", "quantum_grid",
                    "conifold_field", "orbital", "morphogenesis"):
        tech = get_technology(tech_id)
        assert tech.category == TechCategory.nano


def test_special_techs_are_rare():
    for tech_id in ("cloaking_device", "tachyon_drive", "point_defense",
                    "distortion_shield", "absorption_shield", "carapace_hull"):
        tech = get_technology(tech_id)
        assert tech.category == TechCategory.rare


def test_ancient_techs_not_researchable():
    for tech_id in ("artifact_key", "transporter", "monolith", "prospector"):
        tech = get_technology(tech_id)
        assert tech.category == TechCategory.ancient
        assert tech.can_research is False


# ---------------------------------------------------------------------------
# Tech market initialization
# ---------------------------------------------------------------------------

async def test_initialize_tech_market_populates_all_researchable(db_session: AsyncSession):
    game, player, _ = await _make_game_and_player(db_session)
    await initialize_tech_market(db_session, game.id)

    entries = await get_tech_market(game.id, db_session)
    market_ids = {e.tech_id for e in entries}
    researchable_ids = {t.tech_id for t in list_researchable_technologies()}

    assert market_ids == researchable_ids


async def test_initialize_tech_market_all_available(db_session: AsyncSession):
    game, player, _ = await _make_game_and_player(db_session)
    await initialize_tech_market(db_session, game.id)

    entries = await get_tech_market(game.id, db_session)
    assert all(e.is_available for e in entries)


async def test_initialize_tech_market_correct_rows(db_session: AsyncSession):
    game, player, _ = await _make_game_and_player(db_session)
    await initialize_tech_market(db_session, game.id)

    entries = await get_tech_market(game.id, db_session)
    row_map = {e.tech_id: e.market_row for e in entries}

    # Military techs in military row
    assert row_map["ion_cannon"] == "military"
    assert row_map["plasma_cannon"] == "military"
    assert row_map["improved_hull"] == "military"

    # Grid techs in grid row
    assert row_map["nuclear_drive"] == "grid"
    assert row_map["fusion_source"] == "grid"

    # Nano techs in nano row
    assert row_map["advanced_mining"] == "nano"
    assert row_map["morphogenesis"] == "nano"

    # Rare techs in rare row
    assert row_map["cloaking_device"] == "rare"
    assert row_map["tachyon_drive"] == "rare"


async def test_ancient_techs_not_in_market(db_session: AsyncSession):
    game, player, _ = await _make_game_and_player(db_session)
    await initialize_tech_market(db_session, game.id)

    entries = await get_tech_market(game.id, db_session)
    market_ids = {e.tech_id for e in entries}

    for tech_id in ("artifact_key", "transporter", "monolith", "prospector"):
        assert tech_id not in market_ids


async def test_game_start_initializes_market(db_client: AsyncClient):
    """Starting a game via API populates the tech market."""
    tokens, game = await setup_started_game(db_client, num_players=2)
    game_id = game["id"]

    resp = await db_client.get(
        f"/games/{game_id}/tech-market", headers=auth(tokens[0])
    )
    assert resp.status_code == 200
    data = resp.json()
    assert "rows" in data
    assert "military" in data["rows"]
    assert "grid" in data["rows"]
    assert "nano" in data["rows"]
    assert "rare" in data["rows"]
    # All entries should be available at game start
    for row_entries in data["rows"].values():
        for entry in row_entries:
            assert entry["is_available"] is True


# ---------------------------------------------------------------------------
# Market availability and exclusivity
# ---------------------------------------------------------------------------

async def test_research_marks_tech_unavailable(db_session: AsyncSession):
    game, player, _ = await _make_game_and_player(db_session, science=20)
    await initialize_tech_market(db_session, game.id)

    await apply_research(player.id, "advanced_mining", 1, db_session, game_id=game.id)

    entries = await get_tech_market(game.id, db_session)
    market = {e.tech_id: e.is_available for e in entries}
    assert market["advanced_mining"] is False


async def test_second_player_cannot_research_same_tech(db_session: AsyncSession):
    """Once a tech is taken from the market, another player cannot research it."""
    user2 = User(email=f"res2_{id(db_session)}@test.com", username=f"res2_{id(db_session)}", hashed_password="x")
    db_session.add(user2)

    game, player1, _ = await _make_game_and_player(db_session, science=20)

    player2 = Player(game_id=game.id, user_id=user2.id, species=Species.planta, turn_order=1)
    db_session.add(player2)
    await db_session.flush()
    res2 = PlayerResources(
        player_id=player2.id, money=10, science=20, materials=10,
        population_cubes={"money": 3, "science": 3, "materials": 3},
        tradespheres=0, colony_ships=3, influence_discs_total=11, influence_discs_used=0,
    )
    db_session.add(res2)
    await db_session.flush()

    await initialize_tech_market(db_session, game.id)

    # Player 1 researches advanced_mining
    await apply_research(player1.id, "advanced_mining", 1, db_session, game_id=game.id)

    # Player 2 cannot research the same tech (already taken from market)
    with pytest.raises(ValueError, match="already been taken from the market"):
        await apply_research(player2.id, "advanced_mining", 1, db_session, game_id=game.id)


# ---------------------------------------------------------------------------
# Prerequisite enforcement
# ---------------------------------------------------------------------------

async def test_research_with_missing_prerequisite_raises(db_session: AsyncSession):
    game, player, _ = await _make_game_and_player(db_session, science=20)
    await initialize_tech_market(db_session, game.id)

    with pytest.raises(ValueError, match="Missing prerequisite"):
        await apply_research(player.id, "sentient_hull", 1, db_session, game_id=game.id)


async def test_research_with_prerequisite_met_succeeds(db_session: AsyncSession):
    game, player, _ = await _make_game_and_player(db_session, science=20)
    await initialize_tech_market(db_session, game.id)

    # Research the prerequisite first
    await apply_research(player.id, "improved_hull", 1, db_session, game_id=game.id)
    # Now research the next tier
    await apply_research(player.id, "sentient_hull", 1, db_session, game_id=game.id)

    owned = await get_player_tech_ids(player.id, db_session)
    assert "sentient_hull" in owned


async def test_chain_prerequisite_enforcement(db_session: AsyncSession):
    """nuclear_drive → fusion_drive → warp_drive chain is enforced."""
    game, player, _ = await _make_game_and_player(db_session, science=30)
    await initialize_tech_market(db_session, game.id)

    with pytest.raises(ValueError, match="Missing prerequisite"):
        await apply_research(player.id, "warp_drive", 1, db_session, game_id=game.id)

    await apply_research(player.id, "nuclear_drive", 1, db_session, game_id=game.id)

    with pytest.raises(ValueError, match="Missing prerequisite"):
        await apply_research(player.id, "warp_drive", 1, db_session, game_id=game.id)

    await apply_research(player.id, "fusion_drive", 1, db_session, game_id=game.id)
    await apply_research(player.id, "warp_drive", 1, db_session, game_id=game.id)

    owned = await get_player_tech_ids(player.id, db_session)
    assert "warp_drive" in owned


# ---------------------------------------------------------------------------
# Same-category discount and minimum cost floor
# ---------------------------------------------------------------------------

def test_calculate_effective_cost_no_discount():
    tech = get_technology("improved_hull")  # base_cost=2
    assert calculate_effective_cost(tech, 0) == 2


def test_calculate_effective_cost_with_discount():
    tech = get_technology("gauss_shield")  # base_cost=4
    assert calculate_effective_cost(tech, 2) == 2


def test_calculate_effective_cost_floor_at_minimum_one():
    """Category discount can never reduce research cost below 1 (canonical rules)."""
    tech = get_technology("ion_cannon")  # base_cost=2
    # Even with more discounts than the base cost, floor is 1
    assert calculate_effective_cost(tech, 5) == 1
    assert calculate_effective_cost(tech, 2) == 1
    assert calculate_effective_cost(tech, 100) == 1


def test_calculate_effective_cost_exactly_one_when_fully_discounted():
    """Cost lands at exactly 1 when discount equals base cost."""
    tech = get_technology("improved_hull")  # base_cost=2
    assert calculate_effective_cost(tech, 2) == 1


async def test_category_discount_applied_during_research(db_session: AsyncSession):
    """Researching a second tech in the same category costs 1 less science."""
    game, player, resources = await _make_game_and_player(db_session, science=20)
    await initialize_tech_market(db_session, game.id)

    # Research nuclear_drive (base_cost=2, no owned grid → costs 2)
    science_before = resources.science
    await apply_research(player.id, "nuclear_drive", 1, db_session, game_id=game.id)
    await db_session.refresh(resources)
    assert resources.science == science_before - 2

    # Now research nuclear_source (base_cost=3, 1 owned grid → costs 2)
    science_before = resources.science
    await apply_research(player.id, "nuclear_source", 1, db_session, game_id=game.id)
    await db_session.refresh(resources)
    assert resources.science == science_before - 2  # 3 - 1 = 2


async def test_category_discount_accumulates(db_session: AsyncSession):
    """More owned techs in a category means deeper discount."""
    game, player, resources = await _make_game_and_player(db_session, science=50)
    await initialize_tech_market(db_session, game.id)

    # Own 2 military techs first; then neural_targeting (base=5) costs 5 - 2 = 3
    await apply_research(player.id, "improved_hull", 1, db_session, game_id=game.id)
    await apply_research(player.id, "ion_cannon", 1, db_session, game_id=game.id)

    count = await count_techs_in_category(player.id, TechCategory.military, db_session)
    assert count == 2

    tech = get_technology("neural_targeting")  # base_cost=5
    effective = calculate_effective_cost(tech, count)
    assert effective == 3


async def test_rare_tech_gets_no_category_discount(db_session: AsyncSession):
    """Rare techs must not receive same-category discounts."""
    game, player, resources = await _make_game_and_player(db_session, science=30)
    await initialize_tech_market(db_session, game.id)

    # Research two rare techs first
    await apply_research(player.id, "cloaking_device", 1, db_session, game_id=game.id)  # base=5
    await apply_research(player.id, "absorption_shield", 1, db_session, game_id=game.id)  # base=7
    await db_session.refresh(resources)

    # tachyon_drive (base=6); 2 rare owned but no discount applies
    science_before = resources.science
    await apply_research(player.id, "tachyon_drive", 1, db_session, game_id=game.id)
    await db_session.refresh(resources)
    assert resources.science == science_before - 6  # full base cost, no discount


# ---------------------------------------------------------------------------
# Duplicate ownership rejection
# ---------------------------------------------------------------------------

async def test_research_duplicate_raises(db_session: AsyncSession):
    game, player, _ = await _make_game_and_player(db_session, science=20)
    await initialize_tech_market(db_session, game.id)

    await apply_research(player.id, "advanced_mining", 1, db_session, game_id=game.id)

    # Tech is now both owned AND unavailable in market; check ownership error takes priority
    with pytest.raises(ValueError, match="already owns"):
        await validate_research(player.id, "advanced_mining", db_session)


# ---------------------------------------------------------------------------
# Discovery tech rejection
# ---------------------------------------------------------------------------

async def test_research_ancient_tech_raises(db_session: AsyncSession):
    game, player, _ = await _make_game_and_player(db_session)

    with pytest.raises(ValueError, match="cannot be researched"):
        await validate_research(player.id, "monolith", db_session)


async def test_research_transporter_raises(db_session: AsyncSession):
    game, player, _ = await _make_game_and_player(db_session)

    with pytest.raises(ValueError, match="cannot be researched"):
        await validate_research(player.id, "transporter", db_session)


# ---------------------------------------------------------------------------
# Technology effect activation
# ---------------------------------------------------------------------------

async def test_conifold_field_grants_flat_science_immediately(db_session: AsyncSession):
    """Conifold Field grants +2 science flat on acquisition."""
    game, player, resources = await _make_game_and_player(db_session, science=30)
    await initialize_tech_market(db_session, game.id)

    # First research quantum_grid (prerequisite for conifold_field)
    await apply_research(player.id, "quantum_grid", 1, db_session, game_id=game.id)
    await db_session.refresh(resources)
    science_after_qg = resources.science

    await apply_research(player.id, "conifold_field", 1, db_session, game_id=game.id)
    await db_session.refresh(resources)

    # conifold_field base_cost=6; 1 nano owned → effective cost = 5
    # Then +2 science flat from effect
    expected = science_after_qg - 5 + 2
    assert resources.science == expected


async def test_unlock_effect_recorded_via_player_tech(db_session: AsyncSession):
    """'unlock' effects are represented through the PlayerTechnology record."""
    game, player, _ = await _make_game_and_player(db_session, science=20)
    await initialize_tech_market(db_session, game.id)

    await apply_research(player.id, "nuclear_drive", 1, db_session, game_id=game.id)

    owned = await get_player_tech_ids(player.id, db_session)
    assert "nuclear_drive" in owned

    tech = get_technology("nuclear_drive")
    unlock_effects = [e for e in tech.effects if e.effect_type == "unlock"]
    assert len(unlock_effects) == 1
    assert unlock_effects[0].params["component"] == "nuclear_drive"


async def test_grant_technology_bypasses_market(db_session: AsyncSession):
    """grant_technology() works without a market and without science cost."""
    game, player, resources = await _make_game_and_player(db_session, science=5)
    # No market initialized

    record = await grant_technology(player.id, "monolith", 1, db_session)
    assert record.tech_id == "monolith"

    owned = await get_player_tech_ids(player.id, db_session)
    assert "monolith" in owned

    # Science unchanged — no cost
    await db_session.refresh(resources)
    assert resources.science == 5


async def test_grant_technology_rejects_duplicate(db_session: AsyncSession):
    game, player, _ = await _make_game_and_player(db_session)

    await grant_technology(player.id, "artifact_key", 1, db_session)
    with pytest.raises(ValueError, match="already owns"):
        await grant_technology(player.id, "artifact_key", 1, db_session)


# ---------------------------------------------------------------------------
# GET /games/{id}/tech-market endpoint
# ---------------------------------------------------------------------------

async def test_tech_market_endpoint_returns_rows(db_client: AsyncClient):
    tokens, game = await setup_started_game(db_client, num_players=2)
    game_id = game["id"]

    resp = await db_client.get(f"/games/{game_id}/tech-market", headers=auth(tokens[0]))
    assert resp.status_code == 200

    data = resp.json()
    assert data["game_id"] == game_id
    rows = data["rows"]
    assert set(rows.keys()) == {"military", "grid", "nano", "rare"}


async def test_tech_market_entry_fields(db_client: AsyncClient):
    tokens, game = await setup_started_game(db_client, num_players=2)
    game_id = game["id"]

    resp = await db_client.get(f"/games/{game_id}/tech-market", headers=auth(tokens[0]))
    data = resp.json()

    # Pick any entry and check required fields
    first_entry = data["rows"]["military"][0]
    assert "tech_id" in first_entry
    assert "name" in first_entry
    assert "category" in first_entry
    assert "base_cost" in first_entry
    assert "market_row" in first_entry
    assert "is_available" in first_entry
    assert "prerequisites" in first_entry
    assert "effects" in first_entry


async def test_tech_market_requires_auth(db_client: AsyncClient):
    tokens, game = await setup_started_game(db_client, num_players=2)
    resp = await db_client.get(f"/games/{game['id']}/tech-market")
    assert resp.status_code == 401


async def test_tech_market_lobby_game_returns_400(db_client: AsyncClient):
    token = await register_and_login(
        db_client, f"mkt_lobby_{id(db_client)}@t.com", f"mkt_lobby_{id(db_client)}"
    )
    resp = await db_client.post(
        "/games",
        json={"name": "lobby only", "max_players": 2},
        headers=auth(token),
    )
    game_id = resp.json()["id"]
    resp = await db_client.get(f"/games/{game_id}/tech-market", headers=auth(token))
    assert resp.status_code == 400


async def test_tech_market_research_updates_availability(db_client: AsyncClient):
    """After a RESEARCH action, the tech should show is_available=False in the market."""
    tokens, game = await setup_started_game(db_client, num_players=2)
    game_id = game["id"]

    # Advanced mining: no prereqs, nano category
    resp = await db_client.post(
        f"/games/{game_id}/action",
        json={"action_type": "research", "payload": {"tech_id": "advanced_mining"}},
        headers=auth(tokens[0]),
    )
    assert resp.status_code == 201

    # Check market now shows advanced_mining as unavailable
    market_resp = await db_client.get(
        f"/games/{game_id}/tech-market", headers=auth(tokens[0])
    )
    data = market_resp.json()
    nano_row = {e["tech_id"]: e for e in data["rows"]["nano"]}
    assert nano_row["advanced_mining"]["is_available"] is False


# ---------------------------------------------------------------------------
# GET /games/{id}/players/{id}/technologies/available endpoint
# ---------------------------------------------------------------------------

async def test_available_techs_excludes_ancient(db_client: AsyncClient):
    tokens, game = await setup_started_game(db_client, num_players=2)
    game_id = game["id"]
    player = next(p for p in game["players"] if p["turn_order"] == 0)

    resp = await db_client.get(
        f"/games/{game_id}/players/{player['id']}/technologies/available",
        headers=auth(tokens[0]),
    )
    assert resp.status_code == 200
    tech_ids = {t["tech_id"] for t in resp.json()}
    for ancient in ("artifact_key", "transporter", "monolith", "prospector"):
        assert ancient not in tech_ids


async def test_available_techs_excludes_missing_prerequisite(db_client: AsyncClient):
    tokens, game = await setup_started_game(db_client, num_players=2)
    game_id = game["id"]
    player = next(p for p in game["players"] if p["turn_order"] == 0)

    resp = await db_client.get(
        f"/games/{game_id}/players/{player['id']}/technologies/available",
        headers=auth(tokens[0]),
    )
    tech_ids = {t["tech_id"] for t in resp.json()}
    # sentient_hull requires improved_hull — should not appear without it
    assert "sentient_hull" not in tech_ids
    # But improved_hull itself (no prereq) should appear
    assert "improved_hull" in tech_ids


async def test_available_techs_shows_effective_cost(db_client: AsyncClient):
    tokens, game = await setup_started_game(db_client, num_players=2)
    game_id = game["id"]
    player = next(p for p in game["players"] if p["turn_order"] == 0)

    resp = await db_client.get(
        f"/games/{game_id}/players/{player['id']}/technologies/available",
        headers=auth(tokens[0]),
    )
    tech_map = {t["tech_id"]: t for t in resp.json()}

    # advanced_mining: no owned nano techs → effective_cost == base_cost (3)
    assert tech_map["advanced_mining"]["effective_cost"] == 3
    assert tech_map["advanced_mining"]["base_cost"] == 3


# ---------------------------------------------------------------------------
# Minimum cost floor = 1 (rules-canonical)
# ---------------------------------------------------------------------------

async def test_deeply_discounted_tech_costs_minimum_one(db_session: AsyncSession):
    """Even with many same-category techs owned, cost floors at 1, never 0."""
    game, player, resources = await _make_game_and_player(db_session, science=50)
    await initialize_tech_market(db_session, game.id)

    # Research all non-chained military techs to build up a large discount pool
    await apply_research(player.id, "improved_hull", 1, db_session, game_id=game.id)
    await apply_research(player.id, "gauss_shield", 1, db_session, game_id=game.id)
    await apply_research(player.id, "neural_targeting", 1, db_session, game_id=game.id)
    await apply_research(player.id, "ion_cannon", 1, db_session, game_id=game.id)
    await apply_research(player.id, "flux_missile", 1, db_session, game_id=game.id)
    await apply_research(player.id, "positron_computer", 1, db_session, game_id=game.id)

    count = await count_techs_in_category(player.id, TechCategory.military, db_session)
    assert count == 6

    # sentient_hull: base_cost=3, 6 owned military → discount=6, would be -3 without floor
    tech = get_technology("sentient_hull")
    effective = calculate_effective_cost(tech, count)
    assert effective == 1  # floor enforced at 1, not 0 or negative

    # Verify it actually costs 1 when researched (not free)
    science_before = resources.science
    await db_session.refresh(resources)
    science_before = resources.science
    await apply_research(player.id, "sentient_hull", 1, db_session, game_id=game.id)
    await db_session.refresh(resources)
    assert resources.science == science_before - 1


# ---------------------------------------------------------------------------
# Rare technology: prerequisite enforcement and no-discount rule
# ---------------------------------------------------------------------------

async def test_rare_tech_with_prerequisite_requires_rare_prereq(db_session: AsyncSession):
    """distortion_shield requires point_defense (a rare prerequisite)."""
    game, player, resources = await _make_game_and_player(db_session, science=30)
    await initialize_tech_market(db_session, game.id)

    # Cannot research distortion_shield without point_defense
    with pytest.raises(ValueError, match="Missing prerequisite"):
        await validate_research(player.id, "distortion_shield", db_session, game_id=game.id)

    # Research point_defense first
    await apply_research(player.id, "point_defense", 1, db_session, game_id=game.id)  # base=4

    # Now distortion_shield should validate
    tech, effective_cost = await validate_research(
        player.id, "distortion_shield", db_session, game_id=game.id
    )
    assert tech.tech_id == "distortion_shield"
    # distortion_shield is rare (base=7); owned_count must be 0 → effective_cost=7
    assert effective_cost == 7


async def test_rare_tech_prerequisite_satisfied_still_costs_full_base(db_session: AsyncSession):
    """Owning the rare prerequisite does not discount the rare tech being researched."""
    game, player, resources = await _make_game_and_player(db_session, science=30)
    await initialize_tech_market(db_session, game.id)

    # Research point_defense (base=4, no prereq)
    await apply_research(player.id, "point_defense", 1, db_session, game_id=game.id)
    await db_session.refresh(resources)
    science_after_pd = resources.science

    # distortion_shield (base=7, rare) — no category discount for rare
    await apply_research(player.id, "distortion_shield", 1, db_session, game_id=game.id)
    await db_session.refresh(resources)
    assert resources.science == science_after_pd - 7  # full base cost, no rare discount


# ---------------------------------------------------------------------------
# Extra-effect integration: special effects recorded and do not break research
# ---------------------------------------------------------------------------

async def test_research_nanorobots_special_effect_recorded(db_session: AsyncSession):
    """Nanorobots 'build_anywhere' effect is accessible through the PlayerTechnology record."""
    game, player, resources = await _make_game_and_player(db_session, science=20)
    await initialize_tech_market(db_session, game.id)

    # Research advanced_mining first (prerequisite for nanorobots)
    await apply_research(player.id, "advanced_mining", 1, db_session, game_id=game.id)
    await apply_research(player.id, "nanorobots", 1, db_session, game_id=game.id)

    owned = await get_player_tech_ids(player.id, db_session)
    assert "nanorobots" in owned

    tech = get_technology("nanorobots")
    special_effects = [e for e in tech.effects if e.effect_type == "special"]
    assert len(special_effects) == 1
    assert special_effects[0].params["special"] == "build_anywhere"


async def test_research_phase_discount_does_not_bleed_into_next_category(db_session: AsyncSession):
    """Owning N military techs does not reduce cost of a grid tech."""
    game, player, resources = await _make_game_and_player(db_session, science=50)
    await initialize_tech_market(db_session, game.id)

    # Research several military techs
    await apply_research(player.id, "improved_hull", 1, db_session, game_id=game.id)
    await apply_research(player.id, "ion_cannon", 1, db_session, game_id=game.id)
    await apply_research(player.id, "gauss_shield", 1, db_session, game_id=game.id)

    mil_count = await count_techs_in_category(player.id, TechCategory.military, db_session)
    assert mil_count == 3

    # nuclear_drive (grid, base=2) should not be discounted by military count
    tech = get_technology("nuclear_drive")
    grid_count = await count_techs_in_category(player.id, TechCategory.grid, db_session)
    effective = calculate_effective_cost(tech, grid_count)
    # 0 grid techs owned → effective = max(1, 2-0) = 2 (no cross-category bleed)
    assert effective == 2

    science_before = resources.science
    await db_session.refresh(resources)
    science_before = resources.science
    await apply_research(player.id, "nuclear_drive", 1, db_session, game_id=game.id)
    await db_session.refresh(resources)
    assert resources.science == science_before - 2
