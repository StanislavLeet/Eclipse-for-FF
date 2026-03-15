"""Diplomacy router — ambassador exchange endpoints."""

import logging

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import get_current_user
from app.models.game import Game, GameStatus
from app.models.player import Player
from app.models.user import User
from app.services.diplomacy_service import (
    accept_diplomacy,
    break_diplomacy,
    count_ambassadors_held,
    get_diplomacy_vp,
    get_player_relations,
    get_relations_for_game,
    propose_diplomacy,
)
from app.services.notification_service import notify_diplomacy_broken, notify_diplomacy_proposed

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/games", tags=["diplomacy"])


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------


class ProposeRequest(BaseModel):
    target_player_id: int


class RelationOut(BaseModel):
    id: int
    game_id: int
    player_a_id: int
    player_b_id: int
    status: str
    proposer_player_id: int
    proposed_at_round: int | None
    accepted_at_round: int | None
    broken_by_player_id: int | None
    broken_at_round: int | None
    traitor_player_id: int | None

    model_config = {"from_attributes": True}


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------


@router.get("/{game_id}/diplomacy", response_model=list[RelationOut])
async def list_diplomacy(
    game_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """List all diplomatic relations for a game."""
    game_result = await db.execute(select(Game).where(Game.id == game_id))
    game = game_result.scalar_one_or_none()
    if game is None:
        raise HTTPException(status_code=404, detail="Game not found")
    if game.status != GameStatus.lobby:
        participant = await db.execute(
            select(Player).where(Player.game_id == game_id, Player.user_id == current_user.id)
        )
        if participant.scalar_one_or_none() is None:
            raise HTTPException(status_code=403, detail="You are not a player in this game")
    relations = await get_relations_for_game(game_id, db)
    return [RelationOut.model_validate(r) for r in relations]


@router.get("/{game_id}/diplomacy/player/{player_id}", response_model=list[RelationOut])
async def list_player_diplomacy(
    game_id: int,
    player_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """List non-broken relations for a specific player."""
    game_result = await db.execute(select(Game).where(Game.id == game_id))
    game = game_result.scalar_one_or_none()
    if game is None:
        raise HTTPException(status_code=404, detail="Game not found")
    if game.status != GameStatus.lobby:
        participant = await db.execute(
            select(Player).where(Player.game_id == game_id, Player.user_id == current_user.id)
        )
        if participant.scalar_one_or_none() is None:
            raise HTTPException(status_code=403, detail="You are not a player in this game")
    relations = await get_player_relations(game_id, player_id, db)
    return [RelationOut.model_validate(r) for r in relations]


@router.get("/{game_id}/diplomacy/player/{player_id}/vp")
async def player_diplomacy_vp(
    game_id: int,
    player_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Return VP this player earns from active diplomatic relations."""
    game_result = await db.execute(select(Game).where(Game.id == game_id))
    game = game_result.scalar_one_or_none()
    if game is None:
        raise HTTPException(status_code=404, detail="Game not found")
    if game.status != GameStatus.lobby:
        participant = await db.execute(
            select(Player).where(Player.game_id == game_id, Player.user_id == current_user.id)
        )
        if participant.scalar_one_or_none() is None:
            raise HTTPException(status_code=403, detail="You are not a player in this game")
    vp = await get_diplomacy_vp(game_id, player_id, db)
    count = await count_ambassadors_held(game_id, player_id, db)
    return {"player_id": player_id, "ambassadors_held": count, "diplomacy_vp": vp}


@router.post("/{game_id}/diplomacy/propose", response_model=RelationOut)
async def propose(
    game_id: int,
    body: ProposeRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Propose a diplomatic relation to another player."""
    game_result = await db.execute(select(Game).where(Game.id == game_id))
    game = game_result.scalar_one_or_none()
    if game is None:
        raise HTTPException(status_code=404, detail="Game not found")
    if game.status != GameStatus.active:
        raise HTTPException(status_code=400, detail="Diplomacy actions require an active game")

    result = await db.execute(
        select(Player).where(Player.game_id == game_id, Player.user_id == current_user.id)
    )
    proposer = result.scalar_one_or_none()
    if proposer is None:
        raise HTTPException(status_code=404, detail="Player not found in this game")

    # Validate target_player_id belongs to this game
    target_check = await db.execute(
        select(Player).where(Player.id == body.target_player_id, Player.game_id == game_id)
    )
    if target_check.scalar_one_or_none() is None:
        raise HTTPException(status_code=404, detail="Target player not found in this game")

    try:
        relation = await propose_diplomacy(
            game_id, proposer.id, body.target_player_id, game.current_round, db
        )
        await db.commit()
        await db.refresh(relation)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    # Best-effort notification — never fail the request on email error
    try:
        target_result = await db.execute(select(Player).where(Player.id == body.target_player_id))
        target = target_result.scalar_one_or_none()
        if target:
            await notify_diplomacy_proposed(db, game, proposer, target)
    except Exception as exc:
        logger.error("Failed to send diplomacy proposal notification: %s", exc)

    return RelationOut.model_validate(relation)


@router.post("/{game_id}/diplomacy/{relation_id}/accept", response_model=RelationOut)
async def accept(
    game_id: int,
    relation_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Accept a pending diplomatic proposal."""
    game_result = await db.execute(select(Game).where(Game.id == game_id))
    game = game_result.scalar_one_or_none()
    if game is None:
        raise HTTPException(status_code=404, detail="Game not found")
    if game.status != GameStatus.active:
        raise HTTPException(status_code=400, detail="Diplomacy actions require an active game")

    result = await db.execute(
        select(Player).where(Player.game_id == game_id, Player.user_id == current_user.id)
    )
    accepter = result.scalar_one_or_none()
    if accepter is None:
        raise HTTPException(status_code=404, detail="Player not found in this game")

    try:
        relation = await accept_diplomacy(game_id, accepter.id, relation_id, game.current_round, db)
        await db.commit()
        await db.refresh(relation)
        return RelationOut.model_validate(relation)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{game_id}/diplomacy/{relation_id}/break", response_model=RelationOut)
async def break_relation(
    game_id: int,
    relation_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Break an active or pending diplomatic relation."""
    game_result = await db.execute(select(Game).where(Game.id == game_id))
    game = game_result.scalar_one_or_none()
    if game is None:
        raise HTTPException(status_code=404, detail="Game not found")
    if game.status != GameStatus.active:
        raise HTTPException(status_code=400, detail="Diplomacy actions require an active game")

    result = await db.execute(
        select(Player).where(Player.game_id == game_id, Player.user_id == current_user.id)
    )
    player = result.scalar_one_or_none()
    if player is None:
        raise HTTPException(status_code=404, detail="Player not found in this game")

    try:
        relation = await break_diplomacy(game_id, player.id, relation_id, game.current_round, db)
        await db.commit()
        await db.refresh(relation)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    # Best-effort notification — never fail the request on email error
    try:
        other_id = (
            relation.player_b_id if relation.player_a_id == player.id else relation.player_a_id
        )
        other_result = await db.execute(select(Player).where(Player.id == other_id))
        other = other_result.scalar_one_or_none()
        if other:
            await notify_diplomacy_broken(db, game, player, other)
    except Exception as exc:
        logger.error("Failed to send diplomacy broken notification: %s", exc)

    return RelationOut.model_validate(relation)
