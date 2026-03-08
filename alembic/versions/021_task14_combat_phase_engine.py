"""Task 14 — full combat phase engine: add winner_player_id to combat_logs

Revision ID: 021
Revises: 020
Create Date: 2026-03-08

Changes:
- Add winner_player_id (nullable FK to players.id) to combat_logs table.
  Identifies the player who won each combat encounter for frontend display.
"""

import sqlalchemy as sa
from alembic import op

revision = "021"
down_revision = "020"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "combat_logs",
        sa.Column(
            "winner_player_id",
            sa.Integer(),
            sa.ForeignKey("players.id"),
            nullable=True,
            default=None,
        ),
    )


def downgrade() -> None:
    op.drop_column("combat_logs", "winner_player_id")
