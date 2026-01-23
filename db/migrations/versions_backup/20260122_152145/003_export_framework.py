"""Add export framework

Revision ID: 003_export_framework
Revises: 002_convert_to_uuid
Create Date: 2026-01-21

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "003_export_framework"
down_revision: Union[str, None] = "002_convert_to_uuid"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "export_templates",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("uuid_generate_v4()"),
            nullable=False,
        ),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("mapping_json", sa.JSON(), nullable=False, server_default=sa.text("'{}'::json")),
        sa.Column("schema_version", sa.String(length=50), nullable=False, server_default="v1"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("NOW()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"]),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_table(
        "export_destinations",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("uuid_generate_v4()"),
            nullable=False,
        ),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("type", sa.String(length=50), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("config_json", sa.JSON(), nullable=False, server_default=sa.text("'{}'::json")),
        sa.Column("template_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("NOW()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"]),
        sa.ForeignKeyConstraint(["template_id"], ["export_templates.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_export_destinations_company_id", "export_destinations", ["company_id"])

    op.create_table(
        "export_runs",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("uuid_generate_v4()"),
            nullable=False,
        ),
        sa.Column("document_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("destination_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("status", sa.String(length=50), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("payload_hash", sa.String(length=64), nullable=True),
        sa.Column("payload_s3_key", sa.String(length=512), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("NOW()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"]),
        sa.ForeignKeyConstraint(["destination_id"], ["export_destinations.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_export_runs_document_id", "export_runs", ["document_id"])
    op.create_index("ix_export_runs_destination_id", "export_runs", ["destination_id"])
    op.create_index("ix_export_runs_payload_hash", "export_runs", ["payload_hash"])


def downgrade() -> None:
    op.drop_index("ix_export_runs_payload_hash", table_name="export_runs")
    op.drop_index("ix_export_runs_destination_id", table_name="export_runs")
    op.drop_index("ix_export_runs_document_id", table_name="export_runs")
    op.drop_table("export_runs")

    op.drop_index("ix_export_destinations_company_id", table_name="export_destinations")
    op.drop_table("export_destinations")

    op.drop_table("export_templates")
