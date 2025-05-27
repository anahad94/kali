from sqlalchemy import Column, String, Integer, Text, DateTime, ForeignKey, JSON
from sqlalchemy.orm import relationship
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.sql import func
from sqlalchemy.dialects.postgresql import JSONB # Assuming PostgreSQL

Base = declarative_base()

class Workflow(Base):
    __tablename__ = "workflows"

    workflow_id = Column(String, primary_key=True, index=True)
    apify_dataset_id = Column(String, index=True)
    apify_dataset_limit = Column(Integer, nullable=True)
    apify_dataset_offset = Column(Integer, nullable=True)
    instantly_campaign_id = Column(String)
    google_docs_folder_id = Column(String, nullable=True)
    personalized_message_template = Column(Text, nullable=True)
    status = Column(String, index=True, default='PENDING')
    current_step = Column(String, nullable=True)
    error_message = Column(Text, nullable=True)
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())
    completed_at = Column(DateTime, nullable=True)
    user_id = Column(String, nullable=True, index=True) # Assuming user_id is a string

    items = relationship("WorkflowItem", back_populates="workflow")

class WorkflowItem(Base):
    __tablename__ = "workflow_items"

    item_id = Column(String, primary_key=True, index=True)
    workflow_id = Column(String, ForeignKey("workflows.workflow_id"), index=True)
    apify_item_id = Column(String, nullable=True, index=True)
    status = Column(String, index=True, default='PENDING')
    input_data_apify = Column(JSONB) # Or JSON if not PostgreSQL
    website_url = Column(Text, nullable=True)
    website_scraped_text = Column(Text, nullable=True)
    ai_extracted_data = Column(JSONB) # Or JSON
    ai_generated_newsletter_json = Column(JSONB) # Or JSON
    newsletter_html = Column(Text, nullable=True)
    google_doc_id = Column(String, nullable=True)
    google_doc_webview_link = Column(Text, nullable=True)
    instantly_lead_status = Column(String, nullable=True)
    instantly_api_response = Column(JSONB, nullable=True) # Or JSON
    error_message = Column(Text, nullable=True)
    processing_started_at = Column(DateTime, nullable=True)
    processing_completed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    workflow = relationship("Workflow", back_populates="items")


# --- SEO Audit System Models ---

class SeoAudit(Base):
    __tablename__ = "seo_audits"

    audit_id = Column(String, primary_key=True, index=True, unique=True)
    user_id = Column(String, index=True, nullable=True) # Assuming ForeignKey to a users.user_id if users table exists
    target_url = Column(Text, nullable=False)
    status = Column(String(50), nullable=False, index=True, default='QUEUED')
    overall_score = Column(Integer, nullable=True)
    summary_data = Column(JSONB, nullable=True) # e.g., {"critical_issues": 0, "warnings": 0, "passed": 0}
    preferences = Column(JSONB, nullable=True) # Stores SeoAuditPreferencesSchema
    error_message = Column(Text, nullable=True)
    submitted_at = Column(DateTime, server_default=func.now())
    processing_started_at = Column(DateTime, nullable=True)
    completed_at = Column(DateTime, nullable=True)
    pdf_report_path = Column(String(1024), nullable=True)

    api_keys = relationship("SeoAuditApiKey", back_populates="audit", cascade="all, delete-orphan")
    results = relationship("SeoAuditResult", back_populates="audit", cascade="all, delete-orphan")

class SeoAuditApiKey(Base):
    __tablename__ = "seo_audit_api_keys"

    id = Column(Integer, primary_key=True, autoincrement=True)
    audit_id = Column(String, ForeignKey("seo_audits.audit_id"), nullable=False, index=True)
    service_name = Column(String(100), nullable=False)
    encrypted_api_key = Column(Text, nullable=False) # Encryption handled at service layer
    created_at = Column(DateTime, server_default=func.now())

    audit = relationship("SeoAudit", back_populates="api_keys")

class SeoAuditResult(Base):
    __tablename__ = "seo_audit_results"

    result_id = Column(Integer, primary_key=True, autoincrement=True)
    audit_id = Column(String, ForeignKey("seo_audits.audit_id"), nullable=False, index=True)
    category_key = Column(String(100), nullable=False, index=True) # e.g., "robots_txt", "core_web_vitals"
    status = Column(String(50), nullable=True) # e.g., "PASS", "FAIL", "WARNING"
    display_name = Column(String(255), nullable=True)
    score = Column(Integer, nullable=True) # 0-100 for this specific category
    summary_text = Column(Text, nullable=True)
    details = Column(JSONB, nullable=True) # Specific structured data for the category
    recommendations = Column(JSONB, nullable=True) # Array of recommendation objects
    last_updated = Column(DateTime, server_default=func.now(), onupdate=func.now())

    audit = relationship("SeoAudit", back_populates="results")
