"""add game_tech_market table – Task 9 technology market

Revision ID: 019
Revises: 018
Create Date: 2026-03-07

Changes:
- Create game_tech_market table with game_id, tech_id, is_available, market_row
- Unique constraint on (game_id, tech_id)
"""

from alembic import op
import sqlalchemy as sa

revision = "019"
down_revision = "018"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "game_tech_market",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("game_id", sa.Integer(), nullable=False),
        sa.Column("tech_id", sa.String(length=64), nullable=False),
        sa.Column("is_available", sa.Boolean(), nullable=False, server_default="1"),
        sa.Column("market_row", sa.String(length=20), nullable=False),
        sa.ForeignKeyConstraint(["game_id"], ["games.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("game_id", "tech_id", name="uq_game_tech_market"),
    )
    op.create_index("ix_game_tech_market_game_id", "game_tech_market", ["game_id"])


def downgrade() -> None:
    op.drop_index("ix_game_tech_market_game_id", table_name="game_tech_market")
    op.drop_table("game_tech_market")
