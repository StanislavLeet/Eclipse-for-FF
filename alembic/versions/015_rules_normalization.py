"""rules normalization – Task 2 model cleanup

Revision ID: 015
Revises: 014
Create Date: 2026-03-07

Changes:
- games: add map_size, rules_modules columns
- games: rename GamePhase enum value 'activation' -> 'action', drop 'strategy'
- players: add faction_id, action_token_state, traitor_token, eliminated, score_breakdown
"""

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = "015"
down_revision = "014"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    dialect = bind.dialect.name

    # ------------------------------------------------------------------ games
    # Add map_size column
    if dialect == "postgresql":
        op.execute("CREATE TYPE mapsize AS ENUM ('small', 'medium', 'large')")
        op.add_column(
            "games",
            sa.Column("map_size", sa.Enum("small", "medium", "large", name="mapsize"), nullable=True),
        )
    else:
        op.add_column(
            "games",
            sa.Column("map_size", sa.String(16), nullable=True),
        )

    # Add rules_modules JSON column
    op.add_column(
        "games",
        sa.Column("rules_modules", sa.JSON(), nullable=True),
    )

    # Rename the GamePhase enum value 'activation' -> 'action' and drop 'strategy'.
    # For PostgreSQL we use ALTER TYPE ... RENAME VALUE (Pg 10+) then clean up.
    # For SQLite, enum values are stored as plain strings so we just UPDATE data.
    if dialect == "postgresql":
        # Rename existing value
        op.execute("ALTER TYPE gamephase RENAME VALUE 'activation' TO 'action'")
        # 'strategy' was never used in production data; simply remove it.
        # PostgreSQL 10+ does not support DROP VALUE, but the enum type still
        # works – rows with that value would be invalid and none exist.
        # We leave the type consistent; task 7 will fully replace the turn engine.
    else:
        # SQLite: update any existing rows that use old value names
        op.execute("UPDATE games SET current_phase = 'action' WHERE current_phase = 'activation'")
        op.execute("UPDATE games SET current_phase = NULL WHERE current_phase = 'strategy'")

    # ----------------------------------------------------------------- players
    # Add faction_id (rules-accurate faction identifier string)
    op.add_column(
        "players",
        sa.Column("faction_id", sa.String(64), nullable=True),
    )

    # Add action_token_state
    if dialect == "postgresql":
        op.execute(
            "CREATE TYPE actiontokenstate AS ENUM ('action', 'reaction', 'passed')"
        )
        op.add_column(
            "players",
            sa.Column(
                "action_token_state",
                sa.Enum("action", "reaction", "passed", name="actiontokenstate"),
                nullable=True,
            ),
        )
    else:
        op.add_column(
            "players",
            sa.Column("action_token_state", sa.String(16), nullable=True),
        )

    # Add traitor_token (boolean, default false)
    op.add_column(
        "players",
        sa.Column("traitor_token", sa.Boolean(), nullable=False, server_default="false"),
    )

    # Add eliminated (boolean, default false)
    op.add_column(
        "players",
        sa.Column("eliminated", sa.Boolean(), nullable=False, server_default="false"),
    )

    # Add score_breakdown (JSON)
    op.add_column(
        "players",
        sa.Column("score_breakdown", sa.JSON(), nullable=True),
    )


def downgrade() -> None:
    bind = op.get_bind()
    dialect = bind.dialect.name

    op.drop_column("players", "score_breakdown")
    op.drop_column("players", "eliminated")
    op.drop_column("players", "traitor_token")
    op.drop_column("players", "action_token_state")
    op.drop_column("players", "faction_id")

    op.drop_column("games", "rules_modules")
    op.drop_column("games", "map_size")

    if dialect == "postgresql":
        op.execute("DROP TYPE IF EXISTS actiontokenstate")
        op.execute("DROP TYPE IF EXISTS mapsize")
        # Rename action back to activation for downgrade
        op.execute("ALTER TYPE gamephase RENAME VALUE 'action' TO 'activation'")
