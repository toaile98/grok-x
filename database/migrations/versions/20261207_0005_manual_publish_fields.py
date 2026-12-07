"""Manual publish fields on published_posts (source, posted_url, note).

Revision ID: 20261207_0005
Revises: 20261207_0004
Create Date: 2026-12-07
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "20261207_0005"
down_revision = "20261207_0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "published_posts",
        sa.Column(
            "source",
            sa.String(length=64),
            nullable=False,
            server_default="x_api",
        ),
    )
    op.add_column(
        "published_posts",
        sa.Column("posted_url", sa.Text(), nullable=True),
    )
    op.add_column(
        "published_posts",
        sa.Column("note", sa.Text(), nullable=True),
    )
    op.create_index("ix_published_posts_source", "published_posts", ["source"])


def downgrade() -> None:
    op.drop_index("ix_published_posts_source", table_name="published_posts")
    op.drop_column("published_posts", "note")
    op.drop_column("published_posts", "posted_url")
    op.drop_column("published_posts", "source")
