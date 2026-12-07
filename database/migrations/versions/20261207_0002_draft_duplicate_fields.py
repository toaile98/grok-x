"""add content draft duplicate hash fields

Revision ID: 20261207_0002
Revises: 20261207_0001
Create Date: 2026-12-07
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261207_0002"
down_revision: Union[str, None] = "20261207_0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("content_drafts", sa.Column("body_hash", sa.String(length=64), nullable=True))
    op.add_column(
        "content_drafts",
        sa.Column("is_duplicate", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )
    op.create_index("ix_content_drafts_body_hash", "content_drafts", ["body_hash"])


def downgrade() -> None:
    op.drop_index("ix_content_drafts_body_hash", table_name="content_drafts")
    op.drop_column("content_drafts", "is_duplicate")
    op.drop_column("content_drafts", "body_hash")
