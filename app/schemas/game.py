from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, EmailStr, field_validator

from app.models.game import GamePhase, GameStatus
from app.models.hex_tile import TileType
from app.models.player import Species


class GameCreate(BaseModel):
    name: str
    max_players: int = 4

    @field_validator("max_players")
    @classmethod
    def validate_max_players(cls, v: int) -> int:
        if v < 2 or v > 6:
            raise ValueError("max_players must be between 2 and 6")
        return v


class PlayerResponse(BaseModel):
    id: int
    user_id: int
    username: Optional[str] = None
    species: Optional[Species]
    faction_id: Optional[str] = None
    turn_order: Optional[int]
    is_active_turn: bool
    vp_count: int

    model_config = {"from_attributes": True}


class GameResponse(BaseModel):
    id: int
    name: str
    status: GameStatus
    current_round: int
    current_phase: Optional[GamePhase]
    max_players: int
    host_user_id: Optional[int]
    created_at: datetime
    players: list[PlayerResponse] = []
    deletion_status: "GameDeletionStatusResponse | None" = None

    model_config = {"from_attributes": True}


class InviteCreate(BaseModel):
    invitee_email: EmailStr


class InviteResponse(BaseModel):
    id: int
    game_id: int
    invitee_email: str
    token: str
    accepted: bool

    model_config = {"from_attributes": True}


class JoinGame(BaseModel):
    token: str | None = None


class SelectSpecies(BaseModel):
    species: str

    @field_validator("species")
    @classmethod
    def validate_species(cls, v: str) -> str:
        allowed = {s.value for s in Species} | {"random"}
        if v not in allowed:
            raise ValueError("Invalid species")
        return v


class SpeciesInfo(BaseModel):
    species_id: str
    name: str
    description: str
    starting_money: int
    starting_science: int
    starting_materials: int
    homeworld_slots: list[str]
    starting_ships: dict[str, int]
    special_ability: str


class BlueprintDefaultInfo(BaseModel):
    ship_type: str
    components: list[str]


class FactionInfo(BaseModel):
    """Rules-accurate faction summary returned to the frontend during lobby setup."""

    faction_id: str
    name: str
    faction_type: str
    starting_sector_id: str
    starting_money: int
    starting_science: int
    starting_materials: int
    colony_ships: int
    starting_technologies: list[str]
    blueprint_defaults: list[BlueprintDefaultInfo]
    faction_ability: str
    faction_vp_bonus: str
    board_pair: Optional[str]


class SelectFaction(BaseModel):
    """Request body for POST /games/{id}/select-faction."""

    faction_id: str


class SystemResponse(BaseModel):
    id: int
    name: Optional[str]
    planets: Optional[list[Any]]
    wormholes: Optional[list[int]]
    ancient_ships_count: int
    discovery_tile_id: Optional[int]

    model_config = {"from_attributes": True}


class ShipOnTileResponse(BaseModel):
    id: int
    ship_type: str
    player_id: Optional[int]
    hp_remaining: int
    is_ancient: bool
    npc_type: Optional[str] = None  # "ancient", "guardian", "gcds", or None

    model_config = {"from_attributes": True}


class StructureOnTileResponse(BaseModel):
    """An Orbital or Monolith placed on a hex tile."""

    id: int
    structure_type: str  # "orbital" or "monolith"
    owner_player_id: int

    model_config = {"from_attributes": True}


class GameStatusResponse(BaseModel):
    """Lightweight game status for polling without fetching the full map."""

    id: int
    name: str
    status: GameStatus
    current_round: int
    current_phase: Optional[GamePhase]
    active_player_id: Optional[int]

    model_config = {"from_attributes": True}


class PlayerScoreResponse(BaseModel):
    """VP standing for a single player."""

    player_id: int
    user_id: int
    faction_id: Optional[str] = None
    vp_count: int
    vp_breakdown: Optional[dict] = None
    score_breakdown: Optional[dict] = None

    model_config = {"from_attributes": True}


class ScoresResponse(BaseModel):
    """Current VP standings for all players in a game."""

    game_id: int
    game_status: GameStatus
    winner_player_id: Optional[int]
    players: list[PlayerScoreResponse]

    model_config = {"from_attributes": True}


class HexTileResponse(BaseModel):
    id: int
    game_id: int
    q: int
    r: int
    tile_type: TileType
    tile_template_id: Optional[str]
    rotation: int
    is_explored: bool
    owner_player_id: Optional[int]
    system: Optional[SystemResponse] = None
    ships: list[ShipOnTileResponse] = []
    structures: list[StructureOnTileResponse] = []
    printed_vp: int = 0
    has_discovery_token: bool = False

    model_config = {"from_attributes": True}


class GameDeletionStatusResponse(BaseModel):
    request_id: int
    status: str
    requested_by_user_id: int
    pending_approvals: int
    is_current_user_approved: bool
    can_current_user_approve: bool
