"""Phase 6: extend affiliate/digital product monetization fields.

Revision ID: 20261207_0004
Revises: 20261207_0003
Create Date: 2026-12-07
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "20261207_0004"
down_revision = "20261207_0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "affiliate_products",
        sa.Column(
            "eligibility_status",
            sa.String(length=32),
            nullable=False,
            server_default="unverified",
        ),
    )
    op.add_column(
        "affiliate_products",
        sa.Column(
            "eligibility_region",
            sa.String(length=16),
            nullable=False,
            server_default="VN",
        ),
    )
    op.add_column(
        "affiliate_products",
        sa.Column(
            "disclosure_required",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
    )
    op.add_column(
        "affiliate_products",
        sa.Column(
            "disclosure_template",
            sa.Text(),
            nullable=False,
            server_default=(
                "Affiliate link — I may earn a commission if you purchase through this link."
            ),
        ),
    )
    op.add_column(
        "affiliate_products",
        sa.Column("commission_terms_note", sa.Text(), nullable=True),
    )
    op.add_column(
        "affiliate_products",
        sa.Column("tracking_code", sa.String(length=128), nullable=True),
    )
    op.add_column(
        "affiliate_products",
        sa.Column("notes", sa.Text(), nullable=True),
    )

    op.add_column(
        "affiliate_clicks",
        sa.Column(
            "content_draft_id",
            sa.Uuid(),
            sa.ForeignKey("content_drafts.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "affiliate_clicks",
        sa.Column(
            "converted",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )

    op.add_column(
        "digital_products",
        sa.Column("description", sa.Text(), nullable=True),
    )
    op.add_column(
        "digital_products",
        sa.Column(
            "currency",
            sa.String(length=8),
            nullable=False,
            server_default="USD",
        ),
    )
    op.add_column(
        "digital_products",
        sa.Column("url", sa.Text(), nullable=False, server_default=""),
    )
    op.add_column(
        "digital_products",
        sa.Column(
            "status",
            sa.String(length=32),
            nullable=False,
            server_default="draft",
        ),
    )
    op.add_column(
        "digital_products",
        sa.Column(
            "eligibility_status",
            sa.String(length=32),
            nullable=False,
            server_default="unverified",
        ),
    )
    op.add_column(
        "digital_products",
        sa.Column(
            "eligibility_region",
            sa.String(length=16),
            nullable=False,
            server_default="VN",
        ),
    )
    op.add_column(
        "digital_products",
        sa.Column(
            "metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
    )


def downgrade() -> None:
    op.drop_column("digital_products", "metadata")
    op.drop_column("digital_products", "eligibility_region")
    op.drop_column("digital_products", "eligibility_status")
    op.drop_column("digital_products", "status")
    op.drop_column("digital_products", "url")
    op.drop_column("digital_products", "currency")
    op.drop_column("digital_products", "description")

    op.drop_column("affiliate_clicks", "converted")
    op.drop_column("affiliate_clicks", "content_draft_id")

    op.drop_column("affiliate_products", "notes")
    op.drop_column("affiliate_products", "tracking_code")
    op.drop_column("affiliate_products", "commission_terms_note")
    op.drop_column("affiliate_products", "disclosure_template")
    op.drop_column("affiliate_products", "disclosure_required")
    op.drop_column("affiliate_products", "eligibility_region")
    op.drop_column("affiliate_products", "eligibility_status")
