from datetime import datetime, timezone
from typing import Optional
import enum
import uuid as uuid_module

from sqlalchemy import (
    String,
    DateTime,
    Integer,
    Float,
    ForeignKey,
    JSON,
    Index,
    Text,
    Boolean,
)
from sqlalchemy.dialects.postgresql import UUID as pg_UUID, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class DocumentStatus(str, enum.Enum):
    UPLOADED = "uploaded"
    PROCESSING = "processing"
    PROCESSED = "processed"
    NEEDS_REVIEW = "needs_review"
    FAILED = "failed"
    DUPLICATE = "duplicate"


class DocumentSource(str, enum.Enum):
    WEB = "web"
    EMAIL = "email"
    WHATSAPP = "whatsapp"


class Company(Base):
    __tablename__ = "companies"

    id: Mapped[uuid_module.UUID] = mapped_column(pg_UUID(as_uuid=True), primary_key=True, default=uuid_module.uuid4)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    documents: Mapped[list["Document"]] = relationship(
        "Document", back_populates="company", cascade="all, delete-orphan"
    )
    export_templates: Mapped[list["ExportTemplate"]] = relationship(
        "ExportTemplate", back_populates="company", cascade="all, delete-orphan"
    )
    export_destinations: Mapped[list["ExportDestination"]] = relationship(
        "ExportDestination", back_populates="company", cascade="all, delete-orphan"
    )


class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (
        Index("ix_documents_company_id", "company_id"),
        Index("ix_documents_status", "status"),
        Index("ix_documents_sha256", "sha256"),
    )

    id: Mapped[uuid_module.UUID] = mapped_column(pg_UUID(as_uuid=True), primary_key=True, default=uuid_module.uuid4)
    company_id: Mapped[uuid_module.UUID] = mapped_column(
        pg_UUID(as_uuid=True), ForeignKey("companies.id"), nullable=False
    )
    source: Mapped[str] = mapped_column(String(50), nullable=False, default=DocumentSource.WEB.value)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(512), nullable=False)
    mime_type: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    status: Mapped[str] = mapped_column(String(50), nullable=False, default=DocumentStatus.UPLOADED.value)
    duplicate_of_doc_id: Mapped[Optional[uuid_module.UUID]] = mapped_column(
        pg_UUID(as_uuid=True), ForeignKey("documents.id"), nullable=True
    )
    sha256: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)
    phash: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    meta: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    company: Mapped["Company"] = relationship("Company", back_populates="documents")
    extraction_results: Mapped[list["ExtractionResult"]] = relationship(
        "ExtractionResult",
        back_populates="document",
        cascade="all, delete-orphan",
        order_by=lambda: ExtractionResult.created_at.desc(),
    )
    audit_logs: Mapped[list["AuditLog"]] = relationship(
        "AuditLog", back_populates="document", cascade="all, delete-orphan"
    )
    export_runs: Mapped[list["ExportRun"]] = relationship(
        "ExportRun", back_populates="document", cascade="all, delete-orphan"
    )


class ExportTemplate(Base):
    __tablename__ = "export_templates"

    id: Mapped[uuid_module.UUID] = mapped_column(pg_UUID(as_uuid=True), primary_key=True, default=uuid_module.uuid4)
    company_id: Mapped[uuid_module.UUID] = mapped_column(
        pg_UUID(as_uuid=True), ForeignKey("companies.id"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    mapping_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    schema_version: Mapped[str] = mapped_column(String(50), nullable=False, default="v1")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    company: Mapped["Company"] = relationship("Company", back_populates="export_templates")
    destinations: Mapped[list["ExportDestination"]] = relationship(
        "ExportDestination", back_populates="template"
    )


class ExportDestination(Base):
    __tablename__ = "export_destinations"
    __table_args__ = (Index("ix_export_destinations_company_id", "company_id"),)

    id: Mapped[uuid_module.UUID] = mapped_column(pg_UUID(as_uuid=True), primary_key=True, default=uuid_module.uuid4)
    company_id: Mapped[uuid_module.UUID] = mapped_column(
        pg_UUID(as_uuid=True), ForeignKey("companies.id"), nullable=False
    )
    type: Mapped[str] = mapped_column(String(50), nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    auto_export: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    config_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    template_id: Mapped[Optional[uuid_module.UUID]] = mapped_column(
        pg_UUID(as_uuid=True), ForeignKey("export_templates.id"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    company: Mapped["Company"] = relationship("Company", back_populates="export_destinations")
    template: Mapped[Optional["ExportTemplate"]] = relationship(
        "ExportTemplate", back_populates="destinations"
    )
    runs: Mapped[list["ExportRun"]] = relationship(
        "ExportRun", back_populates="destination", cascade="all, delete-orphan"
    )


class ExportRun(Base):
    __tablename__ = "export_runs"
    __table_args__ = (
        Index("ix_export_runs_document_id", "document_id"),
        Index("ix_export_runs_destination_id", "destination_id"),
        Index("ix_export_runs_payload_hash", "payload_hash"),
    )

    id: Mapped[uuid_module.UUID] = mapped_column(pg_UUID(as_uuid=True), primary_key=True, default=uuid_module.uuid4)
    document_id: Mapped[uuid_module.UUID] = mapped_column(
        pg_UUID(as_uuid=True), ForeignKey("documents.id"), nullable=False
    )
    destination_id: Mapped[uuid_module.UUID] = mapped_column(
        pg_UUID(as_uuid=True), ForeignKey("export_destinations.id"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(50), nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    payload_hash: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    payload_s3_key: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    result_json: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    document: Mapped["Document"] = relationship("Document", back_populates="export_runs")
    destination: Mapped["ExportDestination"] = relationship("ExportDestination", back_populates="runs")


class ExtractionResult(Base):
    __tablename__ = "extraction_results"
    __table_args__ = (Index("ix_extraction_results_document_id", "document_id"),)

    id: Mapped[uuid_module.UUID] = mapped_column(pg_UUID(as_uuid=True), primary_key=True, default=uuid_module.uuid4)
    document_id: Mapped[uuid_module.UUID] = mapped_column(
        pg_UUID(as_uuid=True), ForeignKey("documents.id"), nullable=False
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    extracted_json: Mapped[dict] = mapped_column(JSON, nullable=False)
    approved_json: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    flags: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    document: Mapped["Document"] = relationship("Document", back_populates="extraction_results")


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[uuid_module.UUID] = mapped_column(pg_UUID(as_uuid=True), primary_key=True, default=uuid_module.uuid4)
    doc_id: Mapped[uuid_module.UUID] = mapped_column(
        pg_UUID(as_uuid=True), ForeignKey("documents.id"), nullable=False
    )
    event_type: Mapped[str] = mapped_column(String(100), nullable=False)
    event_data: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    document: Mapped["Document"] = relationship("Document", back_populates="audit_logs")
