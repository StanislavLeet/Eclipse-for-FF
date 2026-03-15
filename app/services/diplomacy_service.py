"""Diplomacy service — ambassador exchange and diplomatic relations."""

from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.data.diplomacy_rules import AMBASSADOR_VP, AMBASSADORS_PER_PLAYER
from app.models.diplomacy import DiplomaticRelation
from app.models.player import Player


def _canonical(a: int, b: int) -> tuple[int, int]:
    """Return (player_a_id, player_b_id) with the smaller id first."""
    return (a, b) if a < b else (b, a)


async def _count_active_relations(
    game_id: int, player_id: int, db: AsyncSession
) -> int:
    """Return the number of active (accepted) relations involving a player.

    Pending relations are not counted so that unaccepted proposals do not
    consume ambassador slots — ambassadors are only exchanged on acceptance.
    """
    result = await db.execute(
        select(DiplomaticRelation).where(
            DiplomaticRelation.game_id == game_id,
            or_(
                DiplomaticRelation.player_a_id == player_id,
                DiplomaticRelation.player_b_id == player_id,
            ),
            DiplomaticRelation.status == "active",
        )
    )
    return len(list(result.scalars().all()))



async def _get_existing(
    game_id: int, player_a_id: int, player_b_id: int, db: AsyncSession
) -> DiplomaticRelation | None:
    """Return any non-broken relation between two players, or None."""
    lo, hi = _canonical(player_a_id, player_b_id)
    result = await db.execute(
        select(DiplomaticRelation).where(
            DiplomaticRelation.game_id == game_id,
            DiplomaticRelation.player_a_id == lo,
            DiplomaticRelation.player_b_id == hi,
            DiplomaticRelation.status != "broken",
        ).with_for_update()
    )
    return result.scalar_one_or_none()


async def propose_diplomacy(
    game_id: int,
    proposer_id: int,
    target_id: int,
    round_number: int,
    db: AsyncSession,
) -> DiplomaticRelation:
    """Propose a diplomatic relation from proposer to target.

    Raises ValueError if:
    - proposer and target are the same player
    - a non-broken relation already exists between them
    """
    if proposer_id == target_id:
        raise ValueError("Cannot propose diplomacy with yourself")

    existing = await _get_existing(game_id, proposer_id, target_id, db)
    if existing is not None:
        raise ValueError(
            f"A relation already exists (status={existing.status}) between players "
            f"{proposer_id} and {target_id}"
        )

    proposer_count = await _count_active_relations(game_id, proposer_id, db)
    if proposer_count >= AMBASSADORS_PER_PLAYER:
        raise ValueError(
            f"Player {proposer_id} has already used all {AMBASSADORS_PER_PLAYER} ambassadors"
        )
    target_count = await _count_active_relations(game_id, target_id, db)
    if target_count >= AMBASSADORS_PER_PLAYER:
        raise ValueError(
            f"Player {target_id} has already used all {AMBASSADORS_PER_PLAYER} ambassadors"
        )

    lo, hi = _canonical(proposer_id, target_id)
    relation = DiplomaticRelation(
        game_id=game_id,
        player_a_id=lo,
        player_b_id=hi,
        status="pending",
        proposer_player_id=proposer_id,
        proposed_at_round=round_number,
    )
    db.add(relation)
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        raise ValueError(
            f"A relation already exists between players {proposer_id} and {target_id}"
        )
    return relation


async def accept_diplomacy(
    game_id: int,
    accepter_id: int,
    relation_id: int,
    round_number: int,
    db: AsyncSession,
) -> DiplomaticRelation:
    """Accept a pending diplomatic proposal.

    Raises ValueError if:
    - The relation does not exist or is not pending
    - The accepter is not the target of the proposal (i.e., the other player)
    - Either party has already reached the ambassador limit
    """
    result = await db.execute(
        select(DiplomaticRelation).where(
            DiplomaticRelation.id == relation_id,
            DiplomaticRelation.game_id == game_id,
        )
    )
    relation = result.scalar_one_or_none()
    if relation is None:
        raise ValueError(f"Relation {relation_id} not found in game {game_id}")
    if relation.status != "pending":
        raise ValueError(f"Relation {relation_id} is not pending (status={relation.status})")
    # The accepter must be the non-proposer party
    other_player = (
        relation.player_b_id
        if relation.proposer_player_id == relation.player_a_id
        else relation.player_a_id
    )
    if accepter_id != other_player:
        raise ValueError(
            f"Player {accepter_id} is not the target of relation {relation_id}"
        )

    # Re-check ambassador capacity at acceptance time to prevent races where
    # multiple pending proposals are all accepted before any activates.
    proposer_id = relation.proposer_player_id
    accepter_count = await _count_active_relations(game_id, accepter_id, db)
    if accepter_count >= AMBASSADORS_PER_PLAYER:
        raise ValueError(
            f"Player {accepter_id} has already used all {AMBASSADORS_PER_PLAYER} ambassadors"
        )
    proposer_count = await _count_active_relations(game_id, proposer_id, db)
    if proposer_count >= AMBASSADORS_PER_PLAYER:
        raise ValueError(
            f"Player {proposer_id} has already used all {AMBASSADORS_PER_PLAYER} ambassadors"
        )

    relation.status = "active"
    relation.accepted_at_round = round_number
    await db.flush()
    return relation


async def break_diplomacy(
    game_id: int,
    player_id: int,
    relation_id: int,
    round_number: int,
    db: AsyncSession,
) -> DiplomaticRelation:
    """Break an active or pending diplomatic relation.

    The player who breaks the relation is recorded as the traitor.
    Raises ValueError if the relation does not exist or the player is not a party.
    """
    result = await db.execute(
        select(DiplomaticRelation).where(
            DiplomaticRelation.id == relation_id,
            DiplomaticRelation.game_id == game_id,
        )
    )
    relation = result.scalar_one_or_none()
    if relation is None:
        raise ValueError(f"Relation {relation_id} not found in game {game_id}")
    if player_id not in (relation.player_a_id, relation.player_b_id):
        raise ValueError(
            f"Player {player_id} is not a party to relation {relation_id}"
        )
    if relation.status == "broken":
        raise ValueError(f"Relation {relation_id} is already broken")

    relation.status = "broken"
    relation.broken_by_player_id = player_id
    relation.broken_at_round = round_number
    relation.traitor_player_id = player_id

    # Mark the breaking player as traitor on their Player record for scoring
    player_result = await db.execute(select(Player).where(Player.id == player_id))
    player_obj = player_result.scalar_one_or_none()
    if player_obj is not None:
        player_obj.traitor_token = True

    await db.flush()
    return relation


async def get_relations_for_game(
    game_id: int, db: AsyncSession
) -> list[DiplomaticRelation]:
    """Return all diplomatic relations for a game (all statuses)."""
    result = await db.execute(
        select(DiplomaticRelation).where(DiplomaticRelation.game_id == game_id)
    )
    return list(result.scalars().all())


async def get_player_relations(
    game_id: int, player_id: int, db: AsyncSession
) -> list[DiplomaticRelation]:
    """Return all non-broken relations involving a player."""
    result = await db.execute(
        select(DiplomaticRelation).where(
            DiplomaticRelation.game_id == game_id,
            or_(
                DiplomaticRelation.player_a_id == player_id,
                DiplomaticRelation.player_b_id == player_id,
            ),
            DiplomaticRelation.status != "broken",
        )
    )
    return list(result.scalars().all())


async def are_in_active_diplomacy(
    game_id: int, player_a_id: int, player_b_id: int, db: AsyncSession
) -> bool:
    """Return True if the two players have an active diplomatic relation."""
    lo, hi = _canonical(player_a_id, player_b_id)
    result = await db.execute(
        select(DiplomaticRelation).where(
            DiplomaticRelation.game_id == game_id,
            DiplomaticRelation.player_a_id == lo,
            DiplomaticRelation.player_b_id == hi,
            DiplomaticRelation.status == "active",
        )
    )
    return result.scalar_one_or_none() is not None


async def count_ambassadors_held(
    game_id: int, player_id: int, db: AsyncSession
) -> int:
    """Return the number of active relations the player is part of.

    Each active relation means this player holds one ambassador from
    the other party, worth AMBASSADOR_VP VP at end of game.
    """
    result = await db.execute(
        select(DiplomaticRelation).where(
            DiplomaticRelation.game_id == game_id,
            or_(
                DiplomaticRelation.player_a_id == player_id,
                DiplomaticRelation.player_b_id == player_id,
            ),
            DiplomaticRelation.status == "active",
        )
    )
    return len(list(result.scalars().all()))


async def get_diplomacy_vp(
    game_id: int, player_id: int, db: AsyncSession
) -> int:
    """Return VP earned from diplomacy (AMBASSADOR_VP per active relation)."""
    count = await count_ambassadors_held(game_id, player_id, db)
    return count * AMBASSADOR_VP
