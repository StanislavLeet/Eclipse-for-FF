"""add action cost tracking fields – Task 7 round engine

Revision ID: 017
Revises: 016
Create Date: 2026-03-07

Changes:
- Add action_cost INT NOT NULL DEFAULT 0 to game_actions
- Add sequence_in_round INT NOT NULL DEFAULT 0 to game_actions
- Add phase VARCHAR(32) nullable to game_actions
- Add action_counts JSON nullable to players
"""

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = "017"
down_revision = "016"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # game_actions additions
    op.add_column("game_actions", sa.Column("action_cost", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("game_actions", sa.Column("sequence_in_round", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("game_actions", sa.Column("phase", sa.String(length=32), nullable=True))

    # players addition
    op.add_column("players", sa.Column("action_counts", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("players", "action_counts")
    op.drop_column("game_actions", "phase")
    op.drop_column("game_actions", "sequence_in_round")
    op.drop_column("game_actions", "action_cost")
