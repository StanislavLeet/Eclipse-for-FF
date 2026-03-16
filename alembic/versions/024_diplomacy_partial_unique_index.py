"""Add partial unique index on diplomatic_relations for non-broken pairs

Revision ID: 024
Revises: 023
Create Date: 2026-03-15

Changes:
- Add partial unique index on (game_id, player_a_id, player_b_id) WHERE status != 'broken'
  This prevents concurrent proposals from both inserting a row for the same pair
  when no existing non-broken relation is found (the SELECT...FOR UPDATE gap).
  Broken relations are excluded so that re-proposals after a break are still allowed.
"""

from alembic import op

revision = "024"
down_revision = "023"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Remove duplicate non-broken rows before creating the unique index.
    # If the race condition this index prevents has already fired, there may be
    # multiple (game_id, player_a_id, player_b_id) rows with status != 'broken'.
    # Keep only the most recently inserted row (highest id) per pair; broken rows
    # are untouched because the partial index excludes them.
    # Prefer the 'active' row for a pair over any 'pending' duplicate; if no
    # active row exists, keep the newest pending row (MAX id).  Using only
    # MAX(id) would incorrectly discard an older 'active' row in favour of a
    # newer 'pending' duplicate created by the race condition.
    op.execute(
        "DELETE FROM diplomatic_relations "
        "WHERE status != 'broken' "
        "AND id NOT IN ("
        "    SELECT COALESCE("
        "        MAX(CASE WHEN status = 'active' THEN id END),"
        "        MAX(id)"
        "    ) "
        "    FROM diplomatic_relations "
        "    WHERE status != 'broken' "
        "    GROUP BY game_id, player_a_id, player_b_id"
        ")"
    )
    op.execute(
        "CREATE UNIQUE INDEX uq_diplomatic_relations_active_pair "
        "ON diplomatic_relations (game_id, player_a_id, player_b_id) "
        "WHERE status != 'broken'"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS uq_diplomatic_relations_active_pair")
