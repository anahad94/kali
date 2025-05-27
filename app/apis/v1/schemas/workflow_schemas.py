from typing import List, Optional, Dict
from datetime import datetime
from pydantic import BaseModel

class WorkflowCreateRequest(BaseModel):
    apify_dataset_id: str
    apify_dataset_limit: Optional[int] = None
    apify_dataset_offset: Optional[int] = None
    instantly_campaign_id: str
    google_docs_folder_id: Optional[str] = "/"
    personalized_message_template: Optional[str] = "Hey {firstName}—put this together for you."

class WorkflowCreateResponse(BaseModel):
    workflow_id: str
    status: str
    message: str

class WorkflowStatusItem(BaseModel):
    item_id: str
    status: str
    lead_email: Optional[str] = None
    google_doc_link: Optional[str] = None
    instantly_status: Optional[str] = None
    error_message: Optional[str] = None

class WorkflowStatusResponse(BaseModel):
    workflow_id: str
    status: str
    current_step: Optional[str] = None
    processed_items: Optional[int] = None
    total_items: Optional[int] = None
    created_at: datetime
    updated_at: datetime
    completed_at: Optional[datetime] = None
    details: Optional[str] = None
    items: Optional[List[WorkflowStatusItem]] = None

class WorkflowSummaryResponse(BaseModel):
    workflow_id: str
    status: str
    created_at: datetime
    updated_at: datetime
    completed_at: Optional[datetime] = None
    total_items: Optional[int] = None
    processed_items: Optional[int] = None
    failed_items: Optional[int] = None

class WorkflowListResponse(BaseModel):
    workflows: List[WorkflowSummaryResponse]
    pagination: Optional[Dict] = None # e.g., {"limit": 10, "offset": 0, "total": 100}
