"""Task 13 — discovery tile resolution tracking + game_reputation_tiles table

Revision ID: 020
Revises: 019
Create Date: 2026-03-08

Changes:
- Add is_resolved, resolution_effect, vp_awarded, resolution_stored_part_id
  columns to discovery_tiles table.
- Create game_reputation_tiles table (16 tiles per game, face-down until scoring).
"""

import sqlalchemy as sa
from alembic import op

revision = "020"
down_revision = "019"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # --- discovery_tiles: add resolution tracking columns ---
    op.add_column(
        "discovery_tiles",
        sa.Column("is_resolved", sa.Boolean(), nullable=False, server_default="0"),
    )
    op.add_column(
        "discovery_tiles",
        sa.Column("resolution_effect", sa.String(length=64), nullable=True),
    )
    op.add_column(
        "discovery_tiles",
        sa.Column("vp_awarded", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "discovery_tiles",
        sa.Column("resolution_stored_part_id", sa.String(length=64), nullable=True),
    )

    # --- game_reputation_tiles: new table ---
    op.create_table(
        "game_reputation_tiles",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("game_id", sa.Integer(), nullable=False),
        sa.Column("reputation_template_id", sa.String(length=32), nullable=False),
        sa.Column("draw_order", sa.Integer(), nullable=False),
        sa.Column("is_drawn", sa.Boolean(), nullable=False, server_default="0"),
        sa.Column("awarded_to_player_id", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(["game_id"], ["games.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["awarded_to_player_id"], ["players.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_game_reputation_tiles_id", "game_reputation_tiles", ["id"], unique=False
    )
    op.create_index(
        "ix_game_reputation_tiles_game_id",
        "game_reputation_tiles",
        ["game_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_game_reputation_tiles_game_id", table_name="game_reputation_tiles")
    op.drop_index("ix_game_reputation_tiles_id", table_name="game_reputation_tiles")
    op.drop_table("game_reputation_tiles")
    op.drop_column("discovery_tiles", "resolution_stored_part_id")
    op.drop_column("discovery_tiles", "vp_awarded")
    op.drop_column("discovery_tiles", "resolution_effect")
    op.drop_column("discovery_tiles", "is_resolved")
