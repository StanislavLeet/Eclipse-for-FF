"""Invariant tests: Galactic Council system has been removed.

The old council system (council_service, council router, council model,
resolutions.py) was replaced by the diplomacy system (Task 10 / Task 15).

These tests enforce that:
- Council modules are not importable (fully removed from active code)
- No /council routes exist in the FastAPI application
- app/data/resolutions.py is not present as an active module
- The diplomacy system is the only inter-player relationship system
"""

import importlib
import sys

import pytest


pytestmark = pytest.mark.unit


# ---------------------------------------------------------------------------
# Council modules must not be importable
# ---------------------------------------------------------------------------


def test_council_model_not_importable():
    """app.models.council must not exist in the active codebase."""
    for module_name in list(sys.modules.keys()):
        if "council" in module_name and "models" in module_name:
            del sys.modules[module_name]
    with pytest.raises((ImportError, ModuleNotFoundError)):
        importlib.import_module("app.models.council")


def test_council_service_not_importable():
    """app.services.council_service must not exist in the active codebase."""
    for module_name in list(sys.modules.keys()):
        if "council_service" in module_name:
            del sys.modules[module_name]
    with pytest.raises((ImportError, ModuleNotFoundError)):
        importlib.import_module("app.services.council_service")


def test_council_router_not_importable():
    """app.routers.council must not exist in the active codebase."""
    for module_name in list(sys.modules.keys()):
        if "routers" in module_name and "council" in module_name:
            del sys.modules[module_name]
    with pytest.raises((ImportError, ModuleNotFoundError)):
        importlib.import_module("app.routers.council")


def test_resolutions_not_importable_as_active_module():
    """app.data.resolutions must not be importable (archived as _resolutions_archived)."""
    for module_name in list(sys.modules.keys()):
        if module_name == "app.data.resolutions":
            del sys.modules[module_name]
    with pytest.raises((ImportError, ModuleNotFoundError)):
        importlib.import_module("app.data.resolutions")


# ---------------------------------------------------------------------------
# No /council routes in the FastAPI application
# ---------------------------------------------------------------------------


def test_no_council_routes_in_app():
    """The FastAPI application must not expose any /council routes."""
    from app.main import app

    routes = [route.path for route in app.routes]
    council_routes = [r for r in routes if "council" in r.lower()]
    assert council_routes == [], (
        f"Found council routes that should have been removed: {council_routes}"
    )


def test_diplomacy_routes_registered():
    """Diplomacy routes must be registered in the FastAPI application."""
    from app.main import app

    routes = [route.path for route in app.routes]
    diplomacy_routes = [r for r in routes if "diplomacy" in r.lower()]
    assert len(diplomacy_routes) > 0, (
        "No diplomacy routes found; app/routers/diplomacy.py must be registered in app/main.py"
    )


# ---------------------------------------------------------------------------
# Diplomacy is the only inter-player relationship system
# ---------------------------------------------------------------------------


def test_diplomacy_model_is_importable():
    """app.models.diplomacy must be importable and expose DiplomaticRelation."""
    from app.models.diplomacy import DiplomaticRelation

    assert hasattr(DiplomaticRelation, "__tablename__")
    assert DiplomaticRelation.__tablename__ == "diplomatic_relations"


def test_diplomacy_service_is_importable():
    """app.services.diplomacy_service must expose all canonical diplomacy functions."""
    from app.services import diplomacy_service

    for fn_name in (
        "propose_diplomacy",
        "accept_diplomacy",
        "break_diplomacy",
        "are_in_active_diplomacy",
        "count_ambassadors_held",
        "get_diplomacy_vp",
        "get_player_relations",
        "get_relations_for_game",
    ):
        assert hasattr(diplomacy_service, fn_name), (
            f"diplomacy_service is missing canonical function '{fn_name}'"
        )


def test_no_council_import_in_main():
    """app/main.py must not import any council module."""
    import pathlib
    import re

    main_text = (
        pathlib.Path(__file__).parent.parent / "app" / "main.py"
    ).read_text()
    assert not re.search(r"^\s*(import|from)\s+\S*council", main_text, re.MULTILINE), (
        "app/main.py must not import or reference the council system"
    )


def test_no_resolutions_import_in_active_code():
    """No active app/ module may import app.data.resolutions."""
    import pathlib

    app_dir = pathlib.Path(__file__).parent.parent / "app"
    for py_file in app_dir.rglob("*.py"):
        # Skip the archived file itself
        if py_file.name.startswith("_resolutions"):
            continue
        text = py_file.read_text()
        assert "from app.data.resolutions import" not in text, (
            f"{py_file} imports the archived resolutions module"
        )
        assert "import app.data.resolutions" not in text, (
            f"{py_file} imports the archived resolutions module"
        )
