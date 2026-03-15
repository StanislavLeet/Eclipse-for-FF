"""Add hex_structures table and ships.npc_type column

Revision ID: 023
Revises: 022
Create Date: 2026-03-15

Changes:
- Create hex_structures table (Orbitals and Monoliths placed on hex tiles)
- Add npc_type column to ships table
"""

import sqlalchemy as sa
from alembic import op

revision = "023"
down_revision = "022"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # --- hex_structures: new table ---
    op.create_table(
        "hex_structures",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("hex_tile_id", sa.Integer(), nullable=False),
        sa.Column("owner_player_id", sa.Integer(), nullable=False),
        sa.Column("structure_type", sa.String(length=32), nullable=False),
        sa.ForeignKeyConstraint(["owner_player_id"], ["players.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["hex_tile_id"], ["hex_tiles.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_hex_structures_id", "hex_structures", ["id"], unique=False
    )
    op.create_index(
        "ix_hex_structures_hex_tile_id", "hex_structures", ["hex_tile_id"], unique=False
    )
    op.create_index(
        "ix_hex_structures_owner_player_id", "hex_structures", ["owner_player_id"], unique=False
    )

    # --- ships: add npc_type column ---
    op.add_column(
        "ships",
        sa.Column("npc_type", sa.String(length=16), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("ships", "npc_type")
    op.drop_index("ix_hex_structures_owner_player_id", table_name="hex_structures")
    op.drop_index("ix_hex_structures_hex_tile_id", table_name="hex_structures")
    op.drop_index("ix_hex_structures_id", table_name="hex_structures")
    op.drop_table("hex_structures")
