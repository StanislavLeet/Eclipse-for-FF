"""Baseline smoke tests for Task 1.

Verifies:
- Existing health endpoint still passes (smoke test).
- pytest marker registration works without warnings.
- Required documentation files exist and are non-empty.
- docs/rules/rules-gap-analysis.md and domain-model.md exist.
"""

import os

import pytest

DOCS_RULES_DIR = os.path.join(
    os.path.dirname(__file__), "..", "docs", "rules"
)


# ── Smoke test ─────────────────────────────────────────────────────────────────


@pytest.mark.integration
async def test_health_check_smoke(client):
    """The /health endpoint must still return 200 ok after the baseline audit."""
    response = await client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


# ── Documentation files exist ──────────────────────────────────────────────────


@pytest.mark.unit
def test_rules_gap_analysis_exists():
    path = os.path.join(DOCS_RULES_DIR, "rules-gap-analysis.md")
    assert os.path.isfile(path), f"Missing: {path}"
    assert os.path.getsize(path) > 0, "rules-gap-analysis.md is empty"


@pytest.mark.unit
def test_domain_model_exists():
    path = os.path.join(DOCS_RULES_DIR, "domain-model.md")
    assert os.path.isfile(path), f"Missing: {path}"
    assert os.path.getsize(path) > 0, "domain-model.md is empty"


# ── Documentation content checks ───────────────────────────────────────────────


@pytest.mark.unit
def test_gap_analysis_documents_phase_mismatch():
    path = os.path.join(DOCS_RULES_DIR, "rules-gap-analysis.md")
    with open(path) as f:
        content = f.read()
    assert "GamePhase" in content
    assert "action" in content.lower()


@pytest.mark.unit
def test_gap_analysis_documents_council_removal():
    path = os.path.join(DOCS_RULES_DIR, "rules-gap-analysis.md")
    with open(path) as f:
        content = f.read()
    assert "Galactic Council" in content


@pytest.mark.unit
def test_gap_analysis_documents_species_to_faction():
    path = os.path.join(DOCS_RULES_DIR, "rules-gap-analysis.md")
    with open(path) as f:
        content = f.read()
    assert "Faction" in content
    assert "Species" in content


@pytest.mark.unit
def test_domain_model_documents_round_structure():
    path = os.path.join(DOCS_RULES_DIR, "domain-model.md")
    with open(path) as f:
        content = f.read().lower()
    assert "action phase" in content
    assert "combat phase" in content
    assert "upkeep phase" in content


@pytest.mark.unit
def test_domain_model_documents_scoring_sources():
    path = os.path.join(DOCS_RULES_DIR, "domain-model.md")
    with open(path) as f:
        content = f.read()
    assert "Reputation tiles" in content
    assert "Monolith" in content
    assert "Traitor token" in content


@pytest.mark.unit
def test_domain_model_documents_factions():
    path = os.path.join(DOCS_RULES_DIR, "domain-model.md")
    with open(path) as f:
        content = f.read()
    assert "Terran Directorate" in content
    assert "Eridani Empire" in content
    assert "Hydran Progress" in content


@pytest.mark.unit
def test_domain_model_documents_test_markers():
    path = os.path.join(DOCS_RULES_DIR, "domain-model.md")
    with open(path) as f:
        content = f.read()
    assert "unit" in content
    assert "integration" in content
    assert "rules" in content
    assert "frontend" in content


# ── Marker registration smoke test ────────────────────────────────────────────


@pytest.mark.unit
def test_unit_marker_works():
    """Trivially passes — verifies the unit marker is registered without warning."""
    assert True


@pytest.mark.integration
async def test_integration_marker_works(client):
    """Verifies the integration marker runs correctly with the HTTP client fixture."""
    response = await client.get("/health")
    assert response.status_code == 200


@pytest.mark.rules
def test_rules_marker_works(pytestconfig):
    """Verifies the rules marker is declared in pyproject.toml markers."""
    declared_markers = pytestconfig.getini("markers")
    names = {s.split(":")[0].strip() for s in declared_markers}
    assert "rules" in names


@pytest.mark.frontend
def test_frontend_marker_works(pytestconfig):
    """Verifies the frontend marker is declared in pyproject.toml markers."""
    declared_markers = pytestconfig.getini("markers")
    names = {s.split(":")[0].strip() for s in declared_markers}
    assert "frontend" in names
