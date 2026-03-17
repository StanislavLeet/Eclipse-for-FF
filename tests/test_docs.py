"""Tests that verify project documentation files exist, are linked from README,
and describe the canonical domain model rather than deprecated behavior.

These are unit-level tests (no DB, no HTTP) that guard against documentation
rot: if a key reference document is removed or a deprecated term is re-introduced
into a canonical doc, these tests will fail.
"""

import pathlib

import pytest

REPO_ROOT = pathlib.Path(__file__).parent.parent


# ---------------------------------------------------------------------------
# Required documentation files
# ---------------------------------------------------------------------------

REQUIRED_DOCS = [
    "README.md",
    "docs/game-rules-reference.md",
    "docs/rules/rules-gap-analysis.md",
    "docs/rules/domain-model.md",
]


@pytest.mark.unit
@pytest.mark.parametrize("rel_path", REQUIRED_DOCS)
def test_doc_file_exists(rel_path):
    """Each required documentation file must exist in the repository."""
    path = REPO_ROOT / rel_path
    assert path.exists(), f"Required doc file missing: {rel_path}"
    assert path.stat().st_size > 0, f"Required doc file is empty: {rel_path}"


# ---------------------------------------------------------------------------
# README links required docs
# ---------------------------------------------------------------------------

@pytest.mark.unit
def test_readme_links_game_rules_reference():
    readme = (REPO_ROOT / "README.md").read_text()
    assert "docs/game-rules-reference.md" in readme, (
        "README must link to docs/game-rules-reference.md"
    )


@pytest.mark.unit
def test_readme_links_rules_gap_analysis():
    readme = (REPO_ROOT / "README.md").read_text()
    assert "docs/rules/rules-gap-analysis.md" in readme, (
        "README must link to docs/rules/rules-gap-analysis.md"
    )


@pytest.mark.unit
def test_readme_links_domain_model():
    readme = (REPO_ROOT / "README.md").read_text()
    assert "docs/rules/domain-model.md" in readme, (
        "README must link to docs/rules/domain-model.md"
    )


# ---------------------------------------------------------------------------
# README must NOT document deprecated behavior as supported
# ---------------------------------------------------------------------------

@pytest.mark.unit
def test_readme_does_not_document_species_selection_endpoint():
    readme = (REPO_ROOT / "README.md").read_text()
    assert "select-species" not in readme, (
        "README must not document the deprecated select-species endpoint as supported behavior"
    )


@pytest.mark.unit
def test_readme_does_not_claim_human_is_non_exclusive():
    readme = (REPO_ROOT / "README.md").read_text()
    # The old incorrect statement was: 'All species are exclusive except "human"'
    assert 'except "human"' not in readme, (
        "README must not claim that 'human' can be selected by multiple players"
    )


@pytest.mark.unit
def test_readme_does_not_reference_galactic_council():
    readme = (REPO_ROOT / "README.md").read_text()
    assert "Galactic Council" not in readme, (
        "README must not reference the Galactic Council (removed in Second Dawn)"
    )


# ---------------------------------------------------------------------------
# domain-model.md uses canonical vocabulary
# ---------------------------------------------------------------------------

@pytest.mark.unit
def test_domain_model_uses_faction_not_species():
    domain_model = (REPO_ROOT / "docs/rules/domain-model.md").read_text()
    # Must contain 'faction_id' as the canonical player identity field
    assert "faction_id" in domain_model, (
        "domain-model.md must document faction_id as the canonical player identity"
    )


@pytest.mark.unit
def test_domain_model_has_canonical_phases():
    domain_model = (REPO_ROOT / "docs/rules/domain-model.md").read_text()
    for phase in ("action", "combat", "upkeep"):
        assert phase in domain_model, (
            f"domain-model.md must document canonical phase '{phase}'"
        )


@pytest.mark.unit
def test_domain_model_has_no_strategy_phase():
    domain_model = (REPO_ROOT / "docs/rules/domain-model.md").read_text()
    assert "strategy phase" not in domain_model.lower(), (
        "domain-model.md must not reference the deprecated 'strategy' phase"
    )


@pytest.mark.unit
def test_domain_model_has_no_council():
    domain_model = (REPO_ROOT / "docs/rules/domain-model.md").read_text()
    assert "Galactic Council" not in domain_model, (
        "domain-model.md must not document the Galactic Council as a canonical system"
    )


@pytest.mark.unit
def test_domain_model_documents_scoring_sources():
    domain_model = (REPO_ROOT / "docs/rules/domain-model.md").read_text()
    for term in ("Reputation tiles", "Monolith", "Traitor token", "Ambassador VP"):
        assert term in domain_model, (
            f"domain-model.md must document scoring source '{term}'"
        )


# ---------------------------------------------------------------------------
# rules-gap-analysis.md documents the canonical round structure
# ---------------------------------------------------------------------------

@pytest.mark.unit
def test_gap_analysis_documents_canonical_phases():
    gap_analysis = (REPO_ROOT / "docs/rules/rules-gap-analysis.md").read_text()
    for phase in ("Action phase", "Combat phase", "Upkeep phase"):
        assert phase in gap_analysis, (
            f"rules-gap-analysis.md must document canonical phase '{phase}'"
        )


@pytest.mark.unit
def test_gap_analysis_documents_legacy_residue_section():
    gap_analysis = (REPO_ROOT / "docs/rules/rules-gap-analysis.md").read_text()
    assert "Legacy Runtime Residue" in gap_analysis, (
        "rules-gap-analysis.md must have a 'Legacy Runtime Residue' section"
    )


@pytest.mark.unit
def test_gap_analysis_all_gaps_closed():
    """All remediation gaps are now CLOSED; no OPEN items should remain."""
    gap_analysis = (REPO_ROOT / "docs/rules/rules-gap-analysis.md").read_text()
    assert "CLOSED" in gap_analysis, (
        "rules-gap-analysis.md must document gaps with their CLOSED status"
    )
    assert "OPEN" not in gap_analysis, (
        "rules-gap-analysis.md must not have any remaining OPEN gaps after remediation"
    )


# ---------------------------------------------------------------------------
# pyproject.toml registers all four test markers
# ---------------------------------------------------------------------------

@pytest.mark.unit
def test_pyproject_registers_all_test_markers():
    pyproject = (REPO_ROOT / "pyproject.toml").read_text()
    for marker in ("unit", "integration", "rules", "frontend"):
        assert f'"{marker}' in pyproject or f"'{marker}" in pyproject, (
            f"pyproject.toml must register the '{marker}' pytest marker"
        )
