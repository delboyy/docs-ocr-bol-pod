"""Add export auto_export + result_json

Revision ID: 005_add_export_auto_and_result_json
Revises: 004_add_document_meta
Create Date: 2026-01-23

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "005_add_export_auto_and_result_json"
down_revision: Union[str, None] = "004_add_document_meta"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "export_destinations",
        sa.Column("auto_export", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )
    op.add_column("export_runs", sa.Column("result_json", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("export_runs", "result_json")
    op.drop_column("export_destinations", "auto_export")
