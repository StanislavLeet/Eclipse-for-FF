"""Centralised enum definitions for the Eclipse: Second Dawn domain model.

All game-level and player-level enums live here so that services and schemas
can import from a single location without creating circular imports.
"""

import enum


class GameStatus(str, enum.Enum):
    lobby = "lobby"
    active = "active"
    finished = "finished"


class GamePhase(str, enum.Enum):
    """Rules-accurate phase names for a game round.

    The three canonical phases per round are:
      action  – players take actions in turn order (was incorrectly called
                'activation' in earlier code)
      combat  – all sector battles are resolved automatically
      upkeep  – income, influence costs, and colony ship refresh
    """

    action = "action"
    combat = "combat"
    upkeep = "upkeep"


class MapSize(str, enum.Enum):
    """Galaxy layout variant, driven by player count."""

    small = "small"    # 2–3 players
    medium = "medium"  # 4 players
    large = "large"    # 5–6 players


class RulesModule(str, enum.Enum):
    """Optional rules expansions that can be toggled per game."""

    hyperlanes = "hyperlanes"
    hyperportals = "hyperportals"


class ActionTokenState(str, enum.Enum):
    """Per-player action token orientation during the action phase."""

    action = "action"      # token on the action side – player has acted
    reaction = "reaction"  # token on the reaction side – player may react
    passed = "passed"      # player has passed this round


class Species(str, enum.Enum):
    """Legacy faction identifier.

    Kept for backward-compatibility while the codebase migrates to the
    rules-accurate faction_id string approach introduced in Task 2.  New code
    should use Player.faction_id; this enum continues to drive the existing
    species-selection API until Task 4 replaces it with the full faction roster.
    """

    human = "human"
    eridani_empire = "eridani_empire"
    hydran_progress = "hydran_progress"
    planta = "planta"
    descendants_of_draco = "descendants_of_draco"
    mechanema = "mechanema"
    orion_hegemony = "orion_hegemony"
    exiles = "exiles"
    terran_directorate = "terran_directorate"
