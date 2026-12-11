"""initial schema

Revision ID: 0001
Revises:
Create Date: 2026-12-11 13:46:21.378869

Creates users, environmental_events, event_registrations and the immutable
points_transactions ledger (UPDATE/DELETE blocked by a trigger).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ENUM_TYPES = ("points_source_type", "registration_status", "event_status", "activity_type", "user_role")

LEDGER_FUNCTION_SQL = """
CREATE OR REPLACE FUNCTION points_transactions_immutable() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'points_transactions is an append-only ledger (% is not allowed)', TG_OP
        USING ERRCODE = 'integrity_constraint_violation';
END;
$$ LANGUAGE plpgsql
"""

LEDGER_TRIGGER_SQL = """
CREATE TRIGGER trg_points_transactions_immutable
BEFORE UPDATE OR DELETE ON points_transactions
FOR EACH ROW EXECUTE FUNCTION points_transactions_immutable()
"""


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("full_name", sa.String(length=120), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("phone", sa.String(length=20), nullable=True),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column(
            "role", sa.Enum("citizen", "platform_admin", name="user_role"), server_default="citizen", nullable=False
        ),
        sa.Column("wilaya", sa.String(length=64), nullable=False),
        sa.Column("commune", sa.String(length=100), nullable=True),
        sa.Column("avatar_url", sa.String(length=500), nullable=True),
        sa.Column("total_points", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("monthly_points", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("monthly_points_period", sa.Date(), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("monthly_points >= 0", name=op.f("ck_users_monthly_points_non_negative")),
        sa.CheckConstraint("total_points >= 0", name=op.f("ck_users_total_points_non_negative")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_users")),
        sa.UniqueConstraint("email", name=op.f("uq_users_email")),
        sa.UniqueConstraint("phone", name=op.f("uq_users_phone")),
    )
    op.create_index(op.f("ix_users_monthly_points"), "users", ["monthly_points"], unique=False)
    op.create_index(
        "ix_users_period_monthly_points", "users", ["monthly_points_period", "monthly_points"], unique=False
    )
    op.create_index(op.f("ix_users_total_points"), "users", ["total_points"], unique=False)
    op.create_index(op.f("ix_users_wilaya"), "users", ["wilaya"], unique=False)
    op.create_index("ix_users_wilaya_total_points", "users", ["wilaya", "total_points"], unique=False)
    op.create_table(
        "environmental_events",
        sa.Column("created_by_admin_id", sa.UUID(), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), server_default="", nullable=False),
        sa.Column("activity_type", sa.Enum("tree_planting", "cleanup", name="activity_type"), nullable=False),
        sa.Column("wilaya", sa.String(length=64), nullable=False),
        sa.Column("commune", sa.String(length=100), nullable=True),
        sa.Column("address", sa.String(length=300), nullable=True),
        sa.Column("latitude", sa.Double(), nullable=False),
        sa.Column("longitude", sa.Double(), nullable=False),
        sa.Column("start_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("end_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("max_participants", sa.Integer(), nullable=False),
        sa.Column("points_reward", sa.Integer(), nullable=False),
        sa.Column(
            "provided_supplies",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "required_items",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.Enum("upcoming", "ongoing", "completed", "cancelled", name="event_status"),
            server_default="upcoming",
            nullable=False,
        ),
        sa.Column("cancellation_reason", sa.Text(), nullable=True),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("end_at > start_at", name=op.f("ck_environmental_events_end_after_start")),
        sa.CheckConstraint("latitude BETWEEN -90 AND 90", name=op.f("ck_environmental_events_latitude_range")),
        sa.CheckConstraint("longitude BETWEEN -180 AND 180", name=op.f("ck_environmental_events_longitude_range")),
        sa.CheckConstraint("max_participants > 0", name=op.f("ck_environmental_events_max_participants_positive")),
        sa.CheckConstraint("points_reward >= 0", name=op.f("ck_environmental_events_points_reward_non_negative")),
        sa.ForeignKeyConstraint(
            ["created_by_admin_id"],
            ["users.id"],
            name=op.f("fk_environmental_events_created_by_admin_id_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_environmental_events")),
    )
    op.create_index("ix_environmental_events_activity_type", "environmental_events", ["activity_type"], unique=False)
    op.create_index(
        op.f("ix_environmental_events_created_by_admin_id"),
        "environmental_events",
        ["created_by_admin_id"],
        unique=False,
    )
    op.create_index("ix_environmental_events_lat_lng", "environmental_events", ["latitude", "longitude"], unique=False)
    op.create_index(
        "ix_environmental_events_status_start_at", "environmental_events", ["status", "start_at"], unique=False
    )
    op.create_index("ix_environmental_events_wilaya_status", "environmental_events", ["wilaya", "status"], unique=False)
    op.create_table(
        "event_registrations",
        sa.Column("event_id", sa.UUID(), nullable=False),
        sa.Column("citizen_id", sa.UUID(), nullable=False),
        sa.Column(
            "status",
            sa.Enum("registered", "attended_verified", "no_show", "cancelled", name="registration_status"),
            server_default="registered",
            nullable=False,
        ),
        sa.Column("registered_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("verified_by", sa.UUID(), nullable=True),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["citizen_id"], ["users.id"], name=op.f("fk_event_registrations_citizen_id_users"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["event_id"],
            ["environmental_events.id"],
            name=op.f("fk_event_registrations_event_id_environmental_events"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["verified_by"], ["users.id"], name=op.f("fk_event_registrations_verified_by_users"), ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_event_registrations")),
        sa.UniqueConstraint("event_id", "citizen_id", name="uq_event_registrations_event_citizen"),
    )
    op.create_index(op.f("ix_event_registrations_citizen_id"), "event_registrations", ["citizen_id"], unique=False)
    op.create_index("ix_event_registrations_event_status", "event_registrations", ["event_id", "status"], unique=False)
    op.create_table(
        "points_transactions",
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("event_id", sa.UUID(), nullable=False),
        sa.Column("points_delta", sa.Integer(), nullable=False),
        sa.Column(
            "source_type",
            sa.Enum("event_attendance", name="points_source_type"),
            server_default="event_attendance",
            nullable=False,
        ),
        sa.Column("verified_by", sa.UUID(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["event_id"],
            ["environmental_events.id"],
            name=op.f("fk_points_transactions_event_id_environmental_events"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_points_transactions_user_id_users"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["verified_by"], ["users.id"], name=op.f("fk_points_transactions_verified_by_users"), ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_points_transactions")),
        sa.UniqueConstraint("event_id", "user_id", name="uq_points_transactions_event_user"),
    )
    op.create_index(op.f("ix_points_transactions_event_id"), "points_transactions", ["event_id"], unique=False)
    op.create_index(
        "ix_points_transactions_user_created", "points_transactions", ["user_id", "created_at"], unique=False
    )
    op.execute(LEDGER_FUNCTION_SQL)
    op.execute(LEDGER_TRIGGER_SQL)


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_points_transactions_immutable ON points_transactions")
    op.execute("DROP FUNCTION IF EXISTS points_transactions_immutable()")
    op.drop_index("ix_points_transactions_user_created", table_name="points_transactions")
    op.drop_index(op.f("ix_points_transactions_event_id"), table_name="points_transactions")
    op.drop_table("points_transactions")
    op.drop_index("ix_event_registrations_event_status", table_name="event_registrations")
    op.drop_index(op.f("ix_event_registrations_citizen_id"), table_name="event_registrations")
    op.drop_table("event_registrations")
    op.drop_index("ix_environmental_events_wilaya_status", table_name="environmental_events")
    op.drop_index("ix_environmental_events_status_start_at", table_name="environmental_events")
    op.drop_index("ix_environmental_events_lat_lng", table_name="environmental_events")
    op.drop_index(op.f("ix_environmental_events_created_by_admin_id"), table_name="environmental_events")
    op.drop_index("ix_environmental_events_activity_type", table_name="environmental_events")
    op.drop_table("environmental_events")
    op.drop_index("ix_users_wilaya_total_points", table_name="users")
    op.drop_index(op.f("ix_users_wilaya"), table_name="users")
    op.drop_index(op.f("ix_users_total_points"), table_name="users")
    op.drop_index("ix_users_period_monthly_points", table_name="users")
    op.drop_index(op.f("ix_users_monthly_points"), table_name="users")
    op.drop_table("users")
    for enum_name in ENUM_TYPES:
        op.execute(f"DROP TYPE IF EXISTS {enum_name}")
