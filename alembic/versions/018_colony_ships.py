"""add colony_ships to player_resources – Task 8 player economy

Revision ID: 018
Revises: 017
Create Date: 2026-03-07

Changes:
- Add colony_ships INT NOT NULL DEFAULT 3 to player_resources
"""

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = "018"
down_revision = "017"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "player_resources",
        sa.Column("colony_ships", sa.Integer(), nullable=False, server_default="3"),
    )


def downgrade() -> None:
    op.drop_column("player_resources", "colony_ships")
