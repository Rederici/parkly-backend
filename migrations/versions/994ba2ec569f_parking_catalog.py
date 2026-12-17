"""parking_catalog

Revision ID: 994ba2ec569f
Revises:
Create Date: 2026-12-17 14:30:53.153051

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "994ba2ec569f"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "parkings",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("source", sa.String(), nullable=False),
        sa.Column("global_id", sa.BigInteger(), nullable=False),
        sa.Column("parking_id", sa.BigInteger(), nullable=True),
        sa.Column("name", sa.String(), nullable=True),
        sa.Column("address", sa.String(), nullable=True),
        sa.Column("district", sa.String(), nullable=True),
        sa.Column("adm_area", sa.String(), nullable=True),
        sa.Column("zone_number", sa.String(), nullable=True),
        sa.Column("parking_type", sa.String(), nullable=False),
        sa.Column("capacity", sa.Integer(), nullable=True),
        sa.Column("capacity_disabled", sa.Integer(), nullable=True),
        sa.Column("lon", sa.Double(), nullable=False),
        sa.Column("lat", sa.Double(), nullable=False),
        sa.Column("geometry", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("is_paid", sa.Boolean(), nullable=False),
        sa.Column("pricing_status", sa.String(), nullable=False),
        sa.CheckConstraint("capacity >= 0", name="ck_parkings_capacity"),
        sa.CheckConstraint("capacity_disabled >= 0 AND capacity_disabled <= capacity", name="ck_parkings_disabled"),
        sa.CheckConstraint("lat BETWEEN -90 AND 90", name="ck_parkings_lat"),
        sa.CheckConstraint("lon BETWEEN -180 AND 180", name="ck_parkings_lon"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("source", "global_id", name="uq_parkings_source_global_id"),
    )
    op.create_table(
        "parking_tariffs",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("parking_id", sa.BigInteger(), nullable=False),
        sa.Column("external_id", sa.BigInteger(), nullable=True),
        sa.Column("day_type", sa.String(), nullable=False),
        sa.Column("vehicle_type", sa.String(), nullable=False),
        sa.Column("scheme", sa.String(), nullable=False),
        sa.Column("time_from", sa.Time(), nullable=True),
        sa.Column("time_to", sa.Time(), nullable=True),
        sa.Column("hour_price", sa.Numeric(precision=12, scale=2), nullable=True),
        sa.Column("first_minutes_number", sa.Integer(), nullable=True),
        sa.Column("first_minutes_price", sa.Numeric(precision=12, scale=2), nullable=True),
        sa.Column("first_hours_number", sa.Integer(), nullable=True),
        sa.Column("first_hours_price", sa.Numeric(precision=12, scale=2), nullable=True),
        sa.Column("following_hours_number", sa.Integer(), nullable=True),
        sa.Column("following_hours_price", sa.Numeric(precision=12, scale=2), nullable=True),
        sa.Column("rest_of_day_price", sa.Numeric(precision=12, scale=2), nullable=True),
        sa.CheckConstraint("day_type IN ('weekday','weekend','holiday')", name="ck_tariffs_day"),
        sa.CheckConstraint("scheme IN ('fixed','progressive','free')", name="ck_tariffs_scheme"),
        sa.CheckConstraint("vehicle_type IN ('car','motorcycle','truck')", name="ck_tariffs_vehicle"),
        sa.CheckConstraint("(time_from IS NULL) = (time_to IS NULL)", name="ck_tariffs_times"),
        sa.CheckConstraint(
            "least(first_minutes_number, first_hours_number, following_hours_number) >= 0", name="ck_tariffs_counts"
        ),
        sa.CheckConstraint(
            "least(hour_price, first_minutes_price, first_hours_price, following_hours_price, rest_of_day_price) >= 0",
            name="ck_tariffs_prices",
        ),
        sa.ForeignKeyConstraint(["parking_id"], ["parkings.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_tariff_lookup", "parking_tariffs", ["parking_id", "day_type", "vehicle_type"], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("ix_tariff_lookup", table_name="parking_tariffs")
    op.drop_table("parking_tariffs")
    op.drop_table("parkings")
