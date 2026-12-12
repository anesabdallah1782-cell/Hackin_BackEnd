"""cleanup suggestions

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-11 22:00:00

Citizens' photos of dirty places, verified by the garbage-detection model,
that an admin can address by organizing a cleanup campaign.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "cleanup_suggestions",
        sa.Column("citizen_id", sa.UUID(), nullable=False),
        sa.Column("location", sa.String(length=300), nullable=False),
        sa.Column("image_path", sa.String(length=300), nullable=False),
        sa.Column("dirty_confidence", sa.Double(), nullable=False),
        sa.Column(
            "status",
            sa.Enum("pending", "addressed", name="suggestion_status"),
            server_default="pending",
            nullable=False,
        ),
        sa.Column("event_id", sa.UUID(), nullable=True),
        sa.Column("addressed_by", sa.UUID(), nullable=True),
        sa.Column("addressed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["citizen_id"], ["users.id"], name=op.f("fk_cleanup_suggestions_citizen_id_users"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["event_id"],
            ["environmental_events.id"],
            name=op.f("fk_cleanup_suggestions_event_id_environmental_events"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["addressed_by"], ["users.id"], name=op.f("fk_cleanup_suggestions_addressed_by_users"), ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_cleanup_suggestions")),
    )
    op.create_index(op.f("ix_cleanup_suggestions_citizen_id"), "cleanup_suggestions", ["citizen_id"], unique=False)
    op.create_index(
        "ix_cleanup_suggestions_status_created", "cleanup_suggestions", ["status", "created_at"], unique=False
    )


def downgrade() -> None:
    op.drop_index("ix_cleanup_suggestions_status_created", table_name="cleanup_suggestions")
    op.drop_index(op.f("ix_cleanup_suggestions_citizen_id"), table_name="cleanup_suggestions")
    op.drop_table("cleanup_suggestions")
    op.execute("DROP TYPE IF EXISTS suggestion_status")
