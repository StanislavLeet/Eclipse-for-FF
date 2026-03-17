"""Rules-accurate tests for Task 15: Diplomacy, Ambassadors, and Traitor Token Rules."""

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import GameStatus
from app.models.game import Game
from app.models.player import Player
from app.models.user import User
from app.services.diplomacy_service import (
    accept_diplomacy,
    are_in_active_diplomacy,
    break_diplomacy,
    count_ambassadors_held,
    get_diplomacy_vp,
    get_player_relations,
    get_relations_for_game,
    propose_diplomacy,
)

pytestmark = pytest.mark.rules


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


async def _make_user(db: AsyncSession, username: str = "alice") -> User:
    user = User(username=username, email=f"{username}@test.com", hashed_password="x")
    db.add(user)
    await db.flush()
    return user


async def _make_game(db: AsyncSession) -> Game:
    game = Game(name="Test", status=GameStatus.active, host_user_id=1, max_players=4, current_round=1)
    db.add(game)
    await db.flush()
    return game


async def _make_player(db: AsyncSession, game_id: int, user_id: int, turn_order: int = 1) -> Player:
    p = Player(game_id=game_id, user_id=user_id, turn_order=turn_order)
    db.add(p)
    await db.flush()
    return p


# ---------------------------------------------------------------------------
# Propose diplomacy
# ---------------------------------------------------------------------------


async def test_propose_creates_pending_relation(db_session: AsyncSession):
    u1 = await _make_user(db_session, "alice")
    u2 = await _make_user(db_session, "bob")
    game = await _make_game(db_session)
    p1 = await _make_player(db_session, game.id, u1.id, 1)
    p2 = await _make_player(db_session, game.id, u2.id, 2)

    relation = await propose_diplomacy(game.id, p1.id, p2.id, round_number=1, db=db_session)
    assert relation.status == "pending"
    assert relation.proposer_player_id == p1.id
    assert relation.proposed_at_round == 1
    assert relation.game_id == game.id


async def test_propose_canonical_order(db_session: AsyncSession):
    """player_a_id is always the smaller of the two IDs."""
    u1 = await _make_user(db_session, "alice")
    u2 = await _make_user(db_session, "bob")
    game = await _make_game(db_session)
    p1 = await _make_player(db_session, game.id, u1.id, 1)
    p2 = await _make_player(db_session, game.id, u2.id, 2)

    # Propose from the higher-ID player to the lower-ID player
    relation = await propose_diplomacy(game.id, p2.id, p1.id, round_number=1, db=db_session)
    assert relation.player_a_id < relation.player_b_id


async def test_propose_self_raises(db_session: AsyncSession):
    u1 = await _make_user(db_session)
    game = await _make_game(db_session)
    p1 = await _make_player(db_session, game.id, u1.id)

    with pytest.raises(ValueError, match="yourself"):
        await propose_diplomacy(game.id, p1.id, p1.id, round_number=1, db=db_session)


async def test_propose_duplicate_raises(db_session: AsyncSession):
    u1 = await _make_user(db_session, "alice")
    u2 = await _make_user(db_session, "bob")
    game = await _make_game(db_session)
    p1 = await _make_player(db_session, game.id, u1.id, 1)
    p2 = await _make_player(db_session, game.id, u2.id, 2)

    await propose_diplomacy(game.id, p1.id, p2.id, round_number=1, db=db_session)
    with pytest.raises(ValueError, match="already exists"):
        await propose_diplomacy(game.id, p1.id, p2.id, round_number=1, db=db_session)


async def test_can_repropose_after_broken(db_session: AsyncSession):
    """Once a relation is broken, the same pair can propose again."""
    u1 = await _make_user(db_session, "alice")
    u2 = await _make_user(db_session, "bob")
    game = await _make_game(db_session)
    p1 = await _make_player(db_session, game.id, u1.id, 1)
    p2 = await _make_player(db_session, game.id, u2.id, 2)

    r = await propose_diplomacy(game.id, p1.id, p2.id, round_number=1, db=db_session)
    r = await accept_diplomacy(game.id, p2.id, r.id, round_number=1, db=db_session)
    await break_diplomacy(game.id, p1.id, r.id, round_number=2, db=db_session)
    # Can propose again after break
    r2 = await propose_diplomacy(game.id, p1.id, p2.id, round_number=3, db=db_session)
    assert r2.status == "pending"


# ---------------------------------------------------------------------------
# Accept diplomacy
# ---------------------------------------------------------------------------


async def test_accept_makes_active(db_session: AsyncSession):
    u1 = await _make_user(db_session, "alice")
    u2 = await _make_user(db_session, "bob")
    game = await _make_game(db_session)
    p1 = await _make_player(db_session, game.id, u1.id, 1)
    p2 = await _make_player(db_session, game.id, u2.id, 2)

    r = await propose_diplomacy(game.id, p1.id, p2.id, round_number=1, db=db_session)
    accepted = await accept_diplomacy(game.id, p2.id, r.id, round_number=2, db=db_session)
    assert accepted.status == "active"
    assert accepted.accepted_at_round == 2


async def test_accept_by_proposer_raises(db_session: AsyncSession):
    """The proposer cannot accept their own proposal."""
    u1 = await _make_user(db_session, "alice")
    u2 = await _make_user(db_session, "bob")
    game = await _make_game(db_session)
    p1 = await _make_player(db_session, game.id, u1.id, 1)
    p2 = await _make_player(db_session, game.id, u2.id, 2)

    r = await propose_diplomacy(game.id, p1.id, p2.id, round_number=1, db=db_session)
    with pytest.raises(ValueError, match="not the target"):
        await accept_diplomacy(game.id, p1.id, r.id, round_number=1, db=db_session)


async def test_accept_non_pending_raises(db_session: AsyncSession):
    u1 = await _make_user(db_session, "alice")
    u2 = await _make_user(db_session, "bob")
    game = await _make_game(db_session)
    p1 = await _make_player(db_session, game.id, u1.id, 1)
    p2 = await _make_player(db_session, game.id, u2.id, 2)

    r = await propose_diplomacy(game.id, p1.id, p2.id, round_number=1, db=db_session)
    await accept_diplomacy(game.id, p2.id, r.id, round_number=1, db=db_session)
    with pytest.raises(ValueError, match="not pending"):
        await accept_diplomacy(game.id, p2.id, r.id, round_number=2, db=db_session)


# ---------------------------------------------------------------------------
# Break diplomacy / traitor token
# ---------------------------------------------------------------------------


async def test_break_sets_status_and_traitor(db_session: AsyncSession):
    u1 = await _make_user(db_session, "alice")
    u2 = await _make_user(db_session, "bob")
    game = await _make_game(db_session)
    p1 = await _make_player(db_session, game.id, u1.id, 1)
    p2 = await _make_player(db_session, game.id, u2.id, 2)

    r = await propose_diplomacy(game.id, p1.id, p2.id, round_number=1, db=db_session)
    r = await accept_diplomacy(game.id, p2.id, r.id, round_number=1, db=db_session)
    broken = await break_diplomacy(game.id, p1.id, r.id, round_number=3, db=db_session)
    assert broken.status == "broken"
    assert broken.broken_by_player_id == p1.id
    assert broken.traitor_player_id == p1.id
    assert broken.broken_at_round == 3
    await db_session.refresh(p1)
    assert p1.traitor_token is True


async def test_break_pending_relation(db_session: AsyncSession):
    """Can also break a pending (unaccepted) proposal."""
    u1 = await _make_user(db_session, "alice")
    u2 = await _make_user(db_session, "bob")
    game = await _make_game(db_session)
    p1 = await _make_player(db_session, game.id, u1.id, 1)
    p2 = await _make_player(db_session, game.id, u2.id, 2)

    r = await propose_diplomacy(game.id, p1.id, p2.id, round_number=1, db=db_session)
    broken = await break_diplomacy(game.id, p2.id, r.id, round_number=1, db=db_session)
    assert broken.status == "broken"


async def test_break_by_non_party_raises(db_session: AsyncSession):
    u1 = await _make_user(db_session, "alice")
    u2 = await _make_user(db_session, "bob")
    u3 = await _make_user(db_session, "carol")
    game = await _make_game(db_session)
    p1 = await _make_player(db_session, game.id, u1.id, 1)
    p2 = await _make_player(db_session, game.id, u2.id, 2)
    p3 = await _make_player(db_session, game.id, u3.id, 3)

    r = await propose_diplomacy(game.id, p1.id, p2.id, round_number=1, db=db_session)
    with pytest.raises(ValueError, match="not a party"):
        await break_diplomacy(game.id, p3.id, r.id, round_number=1, db=db_session)


async def test_break_already_broken_raises(db_session: AsyncSession):
    u1 = await _make_user(db_session, "alice")
    u2 = await _make_user(db_session, "bob")
    game = await _make_game(db_session)
    p1 = await _make_player(db_session, game.id, u1.id, 1)
    p2 = await _make_player(db_session, game.id, u2.id, 2)

    r = await propose_diplomacy(game.id, p1.id, p2.id, round_number=1, db=db_session)
    r = await accept_diplomacy(game.id, p2.id, r.id, round_number=1, db=db_session)
    await break_diplomacy(game.id, p1.id, r.id, round_number=2, db=db_session)
    with pytest.raises(ValueError, match="already broken"):
        await break_diplomacy(game.id, p2.id, r.id, round_number=2, db=db_session)


# ---------------------------------------------------------------------------
# Queries
# ---------------------------------------------------------------------------


async def test_get_relations_for_game(db_session: AsyncSession):
    u1 = await _make_user(db_session, "alice")
    u2 = await _make_user(db_session, "bob")
    u3 = await _make_user(db_session, "carol")
    game = await _make_game(db_session)
    p1 = await _make_player(db_session, game.id, u1.id, 1)
    p2 = await _make_player(db_session, game.id, u2.id, 2)
    p3 = await _make_player(db_session, game.id, u3.id, 3)

    await propose_diplomacy(game.id, p1.id, p2.id, round_number=1, db=db_session)
    await propose_diplomacy(game.id, p1.id, p3.id, round_number=1, db=db_session)
    relations = await get_relations_for_game(game.id, db_session)
    assert len(relations) == 2


async def test_get_player_relations_excludes_broken(db_session: AsyncSession):
    u1 = await _make_user(db_session, "alice")
    u2 = await _make_user(db_session, "bob")
    u3 = await _make_user(db_session, "carol")
    game = await _make_game(db_session)
    p1 = await _make_player(db_session, game.id, u1.id, 1)
    p2 = await _make_player(db_session, game.id, u2.id, 2)
    p3 = await _make_player(db_session, game.id, u3.id, 3)

    r12 = await propose_diplomacy(game.id, p1.id, p2.id, round_number=1, db=db_session)
    r12 = await accept_diplomacy(game.id, p2.id, r12.id, round_number=1, db=db_session)
    await break_diplomacy(game.id, p1.id, r12.id, round_number=2, db=db_session)
    await propose_diplomacy(game.id, p1.id, p3.id, round_number=2, db=db_session)

    relations = await get_player_relations(game.id, p1.id, db_session)
    assert len(relations) == 1  # Only the pending one with p3
    assert all(r.status != "broken" for r in relations)


# ---------------------------------------------------------------------------
# Active diplomacy check
# ---------------------------------------------------------------------------


async def test_are_in_active_diplomacy_true(db_session: AsyncSession):
    u1 = await _make_user(db_session, "alice")
    u2 = await _make_user(db_session, "bob")
    game = await _make_game(db_session)
    p1 = await _make_player(db_session, game.id, u1.id, 1)
    p2 = await _make_player(db_session, game.id, u2.id, 2)

    r = await propose_diplomacy(game.id, p1.id, p2.id, round_number=1, db=db_session)
    await accept_diplomacy(game.id, p2.id, r.id, round_number=1, db=db_session)
    assert await are_in_active_diplomacy(game.id, p1.id, p2.id, db_session) is True


async def test_are_in_active_diplomacy_pending_is_false(db_session: AsyncSession):
    """Pending relation does not count as active diplomacy."""
    u1 = await _make_user(db_session, "alice")
    u2 = await _make_user(db_session, "bob")
    game = await _make_game(db_session)
    p1 = await _make_player(db_session, game.id, u1.id, 1)
    p2 = await _make_player(db_session, game.id, u2.id, 2)

    await propose_diplomacy(game.id, p1.id, p2.id, round_number=1, db=db_session)
    assert await are_in_active_diplomacy(game.id, p1.id, p2.id, db_session) is False


async def test_are_in_active_diplomacy_after_break_is_false(db_session: AsyncSession):
    u1 = await _make_user(db_session, "alice")
    u2 = await _make_user(db_session, "bob")
    game = await _make_game(db_session)
    p1 = await _make_player(db_session, game.id, u1.id, 1)
    p2 = await _make_player(db_session, game.id, u2.id, 2)

    r = await propose_diplomacy(game.id, p1.id, p2.id, round_number=1, db=db_session)
    r = await accept_diplomacy(game.id, p2.id, r.id, round_number=1, db=db_session)
    await break_diplomacy(game.id, p1.id, r.id, round_number=2, db=db_session)
    assert await are_in_active_diplomacy(game.id, p1.id, p2.id, db_session) is False


# ---------------------------------------------------------------------------
# Ambassador count and VP scoring
# ---------------------------------------------------------------------------


async def test_count_ambassadors_held_includes_pending(db_session: AsyncSession):
    # Pending relations count against the ambassador limit to prevent limit bypass
    # via simultaneous proposals that get accepted before any count check fires.
    u1 = await _make_user(db_session, "alice")
    u2 = await _make_user(db_session, "bob")
    u3 = await _make_user(db_session, "carol")
    game = await _make_game(db_session)
    p1 = await _make_player(db_session, game.id, u1.id, 1)
    p2 = await _make_player(db_session, game.id, u2.id, 2)
    p3 = await _make_player(db_session, game.id, u3.id, 3)

    # Active relation with p2
    r12 = await propose_diplomacy(game.id, p1.id, p2.id, round_number=1, db=db_session)
    await accept_diplomacy(game.id, p2.id, r12.id, round_number=1, db=db_session)
    # Pending relation with p3 (not yet accepted)
    await propose_diplomacy(game.id, p1.id, p3.id, round_number=1, db=db_session)

    count = await count_ambassadors_held(game.id, p1.id, db_session)
    assert count == 2  # active relation with p2 + pending relation with p3


async def test_get_diplomacy_vp(db_session: AsyncSession):
    u1 = await _make_user(db_session, "alice")
    u2 = await _make_user(db_session, "bob")
    u3 = await _make_user(db_session, "carol")
    game = await _make_game(db_session)
    p1 = await _make_player(db_session, game.id, u1.id, 1)
    p2 = await _make_player(db_session, game.id, u2.id, 2)
    p3 = await _make_player(db_session, game.id, u3.id, 3)

    r12 = await propose_diplomacy(game.id, p1.id, p2.id, round_number=1, db=db_session)
    await accept_diplomacy(game.id, p2.id, r12.id, round_number=1, db=db_session)
    r13 = await propose_diplomacy(game.id, p1.id, p3.id, round_number=1, db=db_session)
    await accept_diplomacy(game.id, p3.id, r13.id, round_number=1, db=db_session)

    vp = await get_diplomacy_vp(game.id, p1.id, db_session)
    assert vp == 2  # 2 active relations × 1 VP each


async def test_get_diplomacy_vp_zero_when_no_relations(db_session: AsyncSession):
    u1 = await _make_user(db_session)
    game = await _make_game(db_session)
    p1 = await _make_player(db_session, game.id, u1.id)

    vp = await get_diplomacy_vp(game.id, p1.id, db_session)
    assert vp == 0


async def test_diplomacy_vp_excludes_broken(db_session: AsyncSession):
    u1 = await _make_user(db_session, "alice")
    u2 = await _make_user(db_session, "bob")
    game = await _make_game(db_session)
    p1 = await _make_player(db_session, game.id, u1.id, 1)
    p2 = await _make_player(db_session, game.id, u2.id, 2)

    r = await propose_diplomacy(game.id, p1.id, p2.id, round_number=1, db=db_session)
    r = await accept_diplomacy(game.id, p2.id, r.id, round_number=1, db=db_session)
    await break_diplomacy(game.id, p1.id, r.id, round_number=2, db=db_session)

    vp = await get_diplomacy_vp(game.id, p1.id, db_session)
    assert vp == 0


async def test_propose_beyond_ambassador_limit_raises(db_session: AsyncSession):
    """A player who has reached AMBASSADORS_PER_PLAYER active relations cannot propose more."""
    u1 = await _make_user(db_session, "alice")
    u2 = await _make_user(db_session, "bob")
    u3 = await _make_user(db_session, "carol")
    u4 = await _make_user(db_session, "dave")
    game = await _make_game(db_session)
    p1 = await _make_player(db_session, game.id, u1.id, 1)
    p2 = await _make_player(db_session, game.id, u2.id, 2)
    p3 = await _make_player(db_session, game.id, u3.id, 3)
    p4 = await _make_player(db_session, game.id, u4.id, 4)

    # Fill p1's ambassador slots (AMBASSADORS_PER_PLAYER == 2)
    r12 = await propose_diplomacy(game.id, p1.id, p2.id, round_number=1, db=db_session)
    await accept_diplomacy(game.id, p2.id, r12.id, round_number=1, db=db_session)
    r13 = await propose_diplomacy(game.id, p1.id, p3.id, round_number=1, db=db_session)
    await accept_diplomacy(game.id, p3.id, r13.id, round_number=1, db=db_session)

    # p1 now has 2 active relations; a third proposal must be rejected
    with pytest.raises(ValueError, match="ambassador"):
        await propose_diplomacy(game.id, p1.id, p4.id, round_number=1, db=db_session)


async def test_accept_beyond_ambassador_limit_raises(db_session: AsyncSession):
    """Accepting a relation that would push a player past AMBASSADORS_PER_PLAYER is rejected.

    The pending-relation count now prevents the normal API path from creating this
    scenario, but we simulate it via direct DB insertion to verify the acceptance
    guard still works as a last-resort safety net.
    """
    from app.models.diplomacy import DiplomaticRelation

    u1 = await _make_user(db_session, "alice")
    u2 = await _make_user(db_session, "bob")
    u3 = await _make_user(db_session, "carol")
    u4 = await _make_user(db_session, "dave")
    game = await _make_game(db_session)
    p1 = await _make_player(db_session, game.id, u1.id, 1)
    p2 = await _make_player(db_session, game.id, u2.id, 2)
    p3 = await _make_player(db_session, game.id, u3.id, 3)
    p4 = await _make_player(db_session, game.id, u4.id, 4)

    # Fill p1's ambassador slots via two active relations
    r12 = await propose_diplomacy(game.id, p1.id, p2.id, round_number=1, db=db_session)
    await accept_diplomacy(game.id, p2.id, r12.id, round_number=1, db=db_session)
    r13 = await propose_diplomacy(game.id, p1.id, p3.id, round_number=1, db=db_session)
    await accept_diplomacy(game.id, p3.id, r13.id, round_number=1, db=db_session)

    # Directly insert a 3rd pending relation (simulates a race not possible via the API)
    lo, hi = (p1.id, p4.id) if p1.id < p4.id else (p4.id, p1.id)
    extra = DiplomaticRelation(
        game_id=game.id,
        player_a_id=lo,
        player_b_id=hi,
        status="pending",
        proposer_player_id=p4.id,
        proposed_at_round=1,
    )
    db_session.add(extra)
    await db_session.flush()

    # p1 now has AMBASSADORS_PER_PLAYER active + 1 pending; acceptance must be rejected
    with pytest.raises(ValueError, match="ambassador"):
        await accept_diplomacy(game.id, p1.id, extra.id, round_number=1, db=db_session)


# ---------------------------------------------------------------------------
# Scoring integration: diplomacy VP flows into victory_service
# ---------------------------------------------------------------------------


async def test_diplomacy_vp_visible_to_victory_service(db_session: AsyncSession):
    """get_diplomacy_vp returns VP that victory_service uses for final scoring."""
    from app.services.victory_service import calculate_diplomacy_vp

    u1 = await _make_user(db_session, "alice")
    u2 = await _make_user(db_session, "bob")
    game = await _make_game(db_session)
    p1 = await _make_player(db_session, game.id, u1.id, 1)
    p2 = await _make_player(db_session, game.id, u2.id, 2)

    # No relation yet — should be 0 VP
    vp_before = await calculate_diplomacy_vp(db_session, p1.id, game.id)
    assert vp_before == 0

    # Activate one relation
    r = await propose_diplomacy(game.id, p1.id, p2.id, round_number=1, db=db_session)
    await accept_diplomacy(game.id, p2.id, r.id, round_number=1, db=db_session)

    vp_after = await calculate_diplomacy_vp(db_session, p1.id, game.id)
    assert vp_after == 1


async def test_broken_diplomacy_does_not_contribute_vp_to_scoring(db_session: AsyncSession):
    """Broken relations must not contribute VP to the victory service."""
    from app.services.victory_service import calculate_diplomacy_vp

    u1 = await _make_user(db_session, "alice")
    u2 = await _make_user(db_session, "bob")
    game = await _make_game(db_session)
    p1 = await _make_player(db_session, game.id, u1.id, 1)
    p2 = await _make_player(db_session, game.id, u2.id, 2)

    r = await propose_diplomacy(game.id, p1.id, p2.id, round_number=1, db=db_session)
    r = await accept_diplomacy(game.id, p2.id, r.id, round_number=1, db=db_session)
    await break_diplomacy(game.id, p1.id, r.id, round_number=2, db=db_session)

    vp = await calculate_diplomacy_vp(db_session, p1.id, game.id)
    assert vp == 0
