"""Add documents meta column

Revision ID: 004_add_document_meta
Revises: 003_export_framework
Create Date: 2026-01-21

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "004_add_document_meta"
down_revision: Union[str, None] = "003_export_framework"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("documents", sa.Column("meta", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("documents", "meta")
