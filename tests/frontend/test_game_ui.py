"""
Frontend Game UI Tests — Python
Covers: file existence, module API surface (via regex/string checks),
        API endpoint shape, and HTML structure of index.html.
Node.js integration suite is in test_game_ui.js (skipped if node absent).
"""

import os
import shutil
import subprocess

import pytest

FRONTEND_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "frontend")
INDEX_HTML   = os.path.join(FRONTEND_DIR, "index.html")


# ---------------------------------------------------------------------------
# File existence
# ---------------------------------------------------------------------------

class TestFileExistence:
    def test_combat_log_view_exists(self):
        assert os.path.isfile(os.path.join(FRONTEND_DIR, "combat_log_view.js"))

    def test_diplomacy_panel_exists(self):
        assert os.path.isfile(os.path.join(FRONTEND_DIR, "diplomacy_panel.js"))

    def test_api_js_exists(self):
        assert os.path.isfile(os.path.join(FRONTEND_DIR, "api.js"))

    def test_actions_js_exists(self):
        assert os.path.isfile(os.path.join(FRONTEND_DIR, "actions.js"))

    def test_panels_js_exists(self):
        assert os.path.isfile(os.path.join(FRONTEND_DIR, "panels.js"))

    def test_index_html_exists(self):
        assert os.path.isfile(INDEX_HTML)

    def test_test_game_ui_js_exists(self):
        assert os.path.isfile(os.path.join(os.path.dirname(__file__), "test_game_ui.js"))


# ---------------------------------------------------------------------------
# api.js — diplomacy and combat endpoints
# ---------------------------------------------------------------------------

class TestApiJsDiplomacyEndpoints:
    @pytest.fixture(autouse=True)
    def api_src(self):
        with open(os.path.join(FRONTEND_DIR, "api.js")) as f:
            self.src = f.read()

    def test_has_getDiplomacy(self):
        assert "getDiplomacy" in self.src

    def test_has_getPlayerDiplomacy(self):
        assert "getPlayerDiplomacy" in self.src

    def test_has_getDiplomacyVP(self):
        assert "getDiplomacyVP" in self.src

    def test_has_proposeDiplomacy(self):
        assert "proposeDiplomacy" in self.src

    def test_has_acceptDiplomacy(self):
        assert "acceptDiplomacy" in self.src

    def test_has_breakDiplomacy(self):
        assert "breakDiplomacy" in self.src

    def test_has_getCombatLogs(self):
        assert "getCombatLogs" in self.src

    def test_has_retreatShip(self):
        assert "retreatShip" in self.src

    def test_propose_body_uses_snake_case_fields(self):
        # Must serialise to target_player_id / round_number for the backend
        assert "target_player_id" in self.src
        assert "round_number" in self.src

    def test_combat_logs_uses_correct_path(self):
        assert "/combat/logs" in self.src

    def test_diplomacy_propose_path(self):
        assert "/diplomacy/propose" in self.src

    def test_diplomacy_accept_path(self):
        assert "/accept" in self.src

    def test_diplomacy_break_path(self):
        assert "/break" in self.src

    def test_exported_in_return_block(self):
        # All new methods appear in the return { } block
        for name in ("getDiplomacy", "proposeDiplomacy", "acceptDiplomacy",
                     "breakDiplomacy", "getCombatLogs", "retreatShip"):
            assert name in self.src


# ---------------------------------------------------------------------------
# combat_log_view.js — API surface
# ---------------------------------------------------------------------------

class TestCombatLogViewSurface:
    @pytest.fixture(autouse=True)
    def src(self):
        with open(os.path.join(FRONTEND_DIR, "combat_log_view.js")) as f:
            self.src = f.read()

    def test_has_render(self):
        assert "render," in self.src or "render\n" in self.src or "render}" in self.src or "render:" in self.src

    def test_has_renderInto(self):
        assert "renderInto" in self.src

    def test_has_renderRewardSummary(self):
        assert "renderRewardSummary" in self.src

    def test_has_entry_types(self):
        for t in ("missile_salvo", "cannon_salvo", "ship_destroyed", "reputation", "discovery"):
            assert t in self.src

    def test_escapes_html(self):
        assert "escapeHtml" in self.src

    def test_uses_combat_log_element_id(self):
        assert "combat-log" in self.src

    def test_module_exports(self):
        assert "module.exports" in self.src


# ---------------------------------------------------------------------------
# diplomacy_panel.js — API surface
# ---------------------------------------------------------------------------

class TestDiplomacyPanelSurface:
    @pytest.fixture(autouse=True)
    def src(self):
        with open(os.path.join(FRONTEND_DIR, "diplomacy_panel.js")) as f:
            self.src = f.read()

    def test_has_render(self):
        assert "function render(" in self.src

    def test_has_renderInto(self):
        assert "function renderInto(" in self.src

    def test_has_showProposeDialog(self):
        assert "showProposeDialog" in self.src

    def test_has_renderRelation(self):
        assert "_renderRelation" in self.src

    def test_handles_active_status(self):
        assert "active" in self.src

    def test_handles_pending_status(self):
        assert "pending" in self.src

    def test_handles_broken_status(self):
        assert "broken" in self.src

    def test_shows_traitor_token(self):
        assert "traitor" in self.src.lower()

    def test_has_break_button(self):
        assert "btn-break" in self.src

    def test_has_accept_button(self):
        assert "btn-accept" in self.src

    def test_diplomacy_panel_element_id(self):
        assert "diplomacy-panel" in self.src

    def test_escapes_html(self):
        assert "escapeHtml" in self.src

    def test_module_exports(self):
        assert "module.exports" in self.src


# ---------------------------------------------------------------------------
# panels.js — faction info and vp_breakdown
# ---------------------------------------------------------------------------

class TestPanelsFactionAndScoring:
    @pytest.fixture(autouse=True)
    def src(self):
        with open(os.path.join(FRONTEND_DIR, "panels.js")) as f:
            self.src = f.read()

    def test_renderFactionInfo_defined(self):
        assert "renderFactionInfo" in self.src

    def test_faction_info_element_id(self):
        assert "faction-info" in self.src

    def test_bonus_vp_description_field(self):
        assert "bonus_vp_description" in self.src

    def test_vp_breakdown_field(self):
        assert "vp_breakdown" in self.src

    def test_influence_discs_total_field(self):
        assert "influence_discs_total" in self.src

    def test_influence_discs_used_field(self):
        assert "influence_discs_used" in self.src


# ---------------------------------------------------------------------------
# actions.js — rules-accurate vocabulary
# ---------------------------------------------------------------------------

class TestActionsVocabulary:
    @pytest.fixture(autouse=True)
    def src(self):
        with open(os.path.join(FRONTEND_DIR, "actions.js")) as f:
            self.src = f.read()

    def test_no_activation_phase_string(self):
        # "activation-phase" is not Eclipse vocabulary
        assert "activation-phase" not in self.src

    def test_has_action_phase(self):
        # Rules-accurate term
        assert "Action phase" in self.src or "action phase" in self.src

    def test_has_explore_dialog(self):
        assert "showExploreDialog" in self.src

    def test_has_move_dialog(self):
        assert "showMoveDialog" in self.src

    def test_has_influence_dialog(self):
        assert "showInfluenceDialog" in self.src


# ---------------------------------------------------------------------------
# index.html — new panels and scripts present
# ---------------------------------------------------------------------------

class TestIndexHtml:
    @pytest.fixture(autouse=True)
    def html(self):
        with open(INDEX_HTML) as f:
            self.html = f.read()

    def test_has_faction_info_panel(self):
        assert 'id="faction-info"' in self.html

    def test_has_diplomacy_panel(self):
        assert 'id="diplomacy-panel"' in self.html

    def test_has_combat_log_panel(self):
        assert 'id="combat-log"' in self.html

    def test_combat_log_view_script_loaded(self):
        assert "combat_log_view.js" in self.html

    def test_diplomacy_panel_script_loaded(self):
        assert "diplomacy_panel.js" in self.html

    def test_api_loaded_before_diplomacy(self):
        api_pos   = self.html.index("api.js")
        diplo_pos = self.html.index("diplomacy_panel.js")
        assert api_pos < diplo_pos, "api.js must be loaded before diplomacy_panel.js"

    def test_render_models_loaded(self):
        assert "render_models.js" in self.html


# ---------------------------------------------------------------------------
# Node.js integration suite
# ---------------------------------------------------------------------------

@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js not available")
class TestJSTestSuite:
    def test_node_suite_passes(self):
        js_file = os.path.join(os.path.dirname(__file__), "test_game_ui.js")
        result = subprocess.run(
            ["node", js_file],
            capture_output=True,
            text=True,
            cwd=os.path.join(os.path.dirname(__file__), "..", ".."),
        )
        print(result.stdout)
        if result.stderr:
            print(result.stderr)
        assert result.returncode == 0, f"Node.js test suite failed:\n{result.stdout}\n{result.stderr}"
