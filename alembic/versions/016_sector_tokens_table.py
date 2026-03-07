"""add sector_tokens table – Task 6 galaxy setup

Revision ID: 016
Revises: 015
Create Date: 2026-03-07

Changes:
- Add sector_tokens table for tracking live NPC defenders (guardian, ancient, gcds)
"""

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = "016"
down_revision = "015"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "sector_tokens",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("game_id", sa.Integer(), nullable=False),
        sa.Column("hex_tile_id", sa.Integer(), nullable=False),
        sa.Column("token_type", sa.String(length=32), nullable=False),
        sa.Column("ship_count", sa.Integer(), nullable=False),
        sa.Column("is_alive", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(["game_id"], ["games.id"]),
        sa.ForeignKeyConstraint(["hex_tile_id"], ["hex_tiles.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_sector_tokens_id"), "sector_tokens", ["id"], unique=False
    )
    op.create_index(
        op.f("ix_sector_tokens_game_id"), "sector_tokens", ["game_id"], unique=False
    )
    op.create_index(
        op.f("ix_sector_tokens_hex_tile_id"), "sector_tokens", ["hex_tile_id"], unique=False
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_sector_tokens_hex_tile_id"), table_name="sector_tokens")
    op.drop_index(op.f("ix_sector_tokens_game_id"), table_name="sector_tokens")
    op.drop_index(op.f("ix_sector_tokens_id"), table_name="sector_tokens")
    op.drop_table("sector_tokens")
