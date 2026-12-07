"""add quality_checks.decision

Revision ID: 20261207_0003
Revises: 20261207_0002
Create Date: 2026-12-07
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261207_0003"
down_revision: Union[str, None] = "20261207_0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "quality_checks",
        sa.Column(
            "decision",
            sa.String(length=32),
            nullable=False,
            server_default="REJECTED",
        ),
    )


def downgrade() -> None:
    op.drop_column("quality_checks", "decision")
