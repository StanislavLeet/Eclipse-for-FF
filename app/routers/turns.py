from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import get_current_user
from app.models.game import GameStatus
from app.models.user import User
from app.schemas.turn import ActionRequest, ActionResponse, PlayerEconomyResponse, PlayerResourceResponse, TurnStateResponse
from app.services.game_service import get_game, get_player_in_game, get_players_for_game
from app.services.resource_service import get_player_economy, get_player_resources
from app.services.turn_engine import advance_phase, get_game_actions, get_turn_state, submit_action

router = APIRouter(prefix="/games", tags=["turns"])


async def _get_active_game_or_404(db: AsyncSession, game_id: int):
    game = await get_game(db, game_id)
    if game is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Game not found")
    return game


@router.post(
    "/{game_id}/action",
    response_model=ActionResponse,
    status_code=status.HTTP_201_CREATED,
)
async def submit_player_action(
    game_id: int,
    body: ActionRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    game = await _get_active_game_or_404(db, game_id)
    if game.status != GameStatus.active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Game is not active"
        )

    player = await get_player_in_game(db, game_id, current_user.id)
    if player is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="You are not a player in this game"
        )

    try:
        action = await submit_action(db, game, player, body.action_type, body.payload)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))

    return action


@router.get("/{game_id}/actions", response_model=list[ActionResponse])
async def get_action_history(
    game_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    game = await _get_active_game_or_404(db, game_id)
    if game.status == GameStatus.lobby:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Game has not started yet",
        )

    requester = await get_player_in_game(db, game_id, current_user.id)
    if requester is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="You are not a player in this game"
        )

    actions = await get_game_actions(db, game_id)
    return actions


@router.post("/{game_id}/advance-phase", response_model=dict)
async def advance_game_phase(
    game_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Advance a non-activation phase (combat/upkeep) to the next phase.
    Only the game host can call this."""
    game = await _get_active_game_or_404(db, game_id)
    if game.host_user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Only the host can advance phases"
        )

    try:
        game = await advance_phase(db, game)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))

    return {"current_phase": game.current_phase, "current_round": game.current_round}


@router.get("/{game_id}/turn-state", response_model=TurnStateResponse)
async def get_game_turn_state(
    game_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Return the current action token and cost-track state for all players.

    Available to any participant in the game (not lobby-only).
    """
    game = await _get_active_game_or_404(db, game_id)
    if game.status == GameStatus.lobby:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Game has not started yet",
        )

    requester = await get_player_in_game(db, game_id, current_user.id)
    if requester is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="You are not a player in this game"
        )

    state = await get_turn_state(db, game_id)
    return state


@router.get(
    "/{game_id}/players/{player_id}/resources",
    response_model=PlayerResourceResponse,
)
async def get_player_resources_endpoint(
    game_id: int,
    player_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Return the current resource state for a player in a game."""
    game = await _get_active_game_or_404(db, game_id)
    if game.status == GameStatus.lobby:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Game has not started yet",
        )

    requester = await get_player_in_game(db, game_id, current_user.id)
    if requester is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not a player in this game",
        )

    # Resource counts are private — only the owning player may view them
    # (except for finished games where all information is revealed)
    if requester.id != player_id and game.status != GameStatus.finished:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Resource counts are private during an active game",
        )

    players = await get_players_for_game(db, game_id)
    player = next((p for p in players if p.id == player_id), None)
    if player is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Player not found in this game",
        )

    resources = await get_player_resources(player_id, db)
    if resources is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Resources not found for player",
        )

    return {
        "player_id": resources.player_id,
        "money": resources.money,
        "science": resources.science,
        "materials": resources.materials,
        "population_cubes": resources.population_cubes,
        "tradespheres": resources.tradespheres,
        "influence_discs_total": resources.influence_discs_total,
        "influence_discs_used": resources.influence_discs_used,
    }


@router.get(
    "/{game_id}/players/{player_id}/economy",
    response_model=PlayerEconomyResponse,
)
async def get_player_economy_endpoint(
    game_id: int,
    player_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Return a complete economy breakdown for a player.

    Includes current resources, colony ships, population cubes,
    projected income for the next upkeep, and influence upkeep cost.
    """
    game = await _get_active_game_or_404(db, game_id)
    if game.status == GameStatus.lobby:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Game has not started yet",
        )

    requester = await get_player_in_game(db, game_id, current_user.id)
    if requester is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not a player in this game",
        )

    # Economy breakdown is private — only the owning player may view it
    # (except for finished games where all information is revealed)
    if requester.id != player_id and game.status != GameStatus.finished:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Economy data is private during an active game",
        )

    players = await get_players_for_game(db, game_id)
    player = next((p for p in players if p.id == player_id), None)
    if player is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Player not found in this game",
        )

    economy = await get_player_economy(player_id, db)
    if economy is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Economy data not found for player",
        )

    return {
        "player_id": economy.player_id,
        "money": economy.money,
        "science": economy.science,
        "materials": economy.materials,
        "colony_ships": economy.colony_ships,
        "influence_discs_total": economy.influence_discs_total,
        "influence_discs_used": economy.influence_discs_used,
        "influence_discs_remaining": economy.influence_discs_remaining,
        "population_cubes": economy.population_cubes,
        "tradespheres": economy.tradespheres,
        "projected_income": economy.projected_income,
        "influence_upkeep": economy.influence_upkeep,
        "net_money_next_upkeep": economy.net_money_next_upkeep,
    }
