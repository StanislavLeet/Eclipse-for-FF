"""Task 15 — diplomacy: add diplomatic_relations, drop council_states

Revision ID: 022
Revises: 021
Create Date: 2026-03-08

Changes:
- Create diplomatic_relations table (ambassador exchange between players)
- Drop council_states table (galactic council system replaced by diplomacy)
"""

import sqlalchemy as sa
from alembic import op

revision = "022"
down_revision = "021"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "diplomatic_relations",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("game_id", sa.Integer(), nullable=False),
        sa.Column("player_a_id", sa.Integer(), nullable=False),
        sa.Column("player_b_id", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("proposer_player_id", sa.Integer(), nullable=False),
        sa.Column("proposed_at_round", sa.Integer(), nullable=True),
        sa.Column("accepted_at_round", sa.Integer(), nullable=True),
        sa.Column("broken_by_player_id", sa.Integer(), nullable=True),
        sa.Column("broken_at_round", sa.Integer(), nullable=True),
        sa.Column("traitor_player_id", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(["broken_by_player_id"], ["players.id"]),
        sa.ForeignKeyConstraint(["game_id"], ["games.id"]),
        sa.ForeignKeyConstraint(["player_a_id"], ["players.id"]),
        sa.ForeignKeyConstraint(["player_b_id"], ["players.id"]),
        sa.ForeignKeyConstraint(["proposer_player_id"], ["players.id"]),
        sa.ForeignKeyConstraint(["traitor_player_id"], ["players.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_diplomatic_relations_id", "diplomatic_relations", ["id"])
    op.create_index("ix_diplomatic_relations_game_id", "diplomatic_relations", ["game_id"])

    # Drop the galactic council system (replaced by diplomacy)
    op.drop_table("council_states")


def downgrade() -> None:
    op.drop_index("ix_diplomatic_relations_game_id", table_name="diplomatic_relations")
    op.drop_index("ix_diplomatic_relations_id", table_name="diplomatic_relations")
    op.drop_table("diplomatic_relations")

    op.create_table(
        "council_states",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("game_id", sa.Integer(), nullable=False),
        sa.Column("galactic_center_explored", sa.Boolean(), nullable=False),
        sa.Column("current_resolution_id", sa.String(length=64), nullable=True),
        sa.Column("ambassador_placements", sa.JSON(), nullable=False),
        sa.Column("vp_from_council", sa.JSON(), nullable=False),
        sa.Column("ambassadors_per_player", sa.Integer(), nullable=False),
        sa.Column("last_vote_round", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(["game_id"], ["games.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("game_id"),
    )
