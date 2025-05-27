from sqlalchemy.orm import Session
from typing import List, Optional, Dict, Any
from uuid import uuid4 # For generating unique IDs

# Database Models (assuming they are in app.db.models)
from app.db.models import Workflow, WorkflowItem # WorkflowItem might not be directly used here but good for context

# Pydantic Schemas (for request data, typically used at the API layer but can be used for validation here if needed)
from app.apis.v1.schemas.workflow_schemas import WorkflowCreateRequest

# Celery tasks (assuming they are defined in app.workers.tasks)
# from app.workers.tasks import process_full_dataset_task # Placeholder for the task, real import in method

class WorkflowOrchestrationService:
    def __init__(self, db_session: Session):
        """
        Initializes the service with a database session.
        :param db_session: SQLAlchemy Session for database operations.
        """
        self.db_session = db_session

    async def start_new_workflow(self, request: WorkflowCreateRequest) -> Workflow:
        """
        Initializes a new workflow in the database and triggers the first step(s) by dispatching a Celery task.
        This method is called directly from the API endpoint after request validation.
        """
        workflow_id_str = f"wf_{uuid4()}" # Generate a unique workflow ID

        new_workflow = Workflow(
            workflow_id=workflow_id_str,
            apify_dataset_id=request.apify_dataset_id,
            apify_dataset_limit=request.apify_dataset_limit,
            apify_dataset_offset=request.apify_dataset_offset,
            instantly_campaign_id=request.instantly_campaign_id,
            google_docs_folder_id=request.google_docs_folder_id,
            personalized_message_template=request.personalized_message_template,
            status="PENDING", # Initial status before Celery task is dispatched
            # user_id=current_user.id # Example if you have user context
        )
        self.db_session.add(new_workflow)
        self.db_session.commit()
        self.db_session.refresh(new_workflow)

        # Dispatch a Celery task to handle the entire dataset processing.
        # This is a critical step for background processing.
        # The actual import and call to the Celery task:
        try:
            from app.workers.tasks import process_full_dataset_task # Import here to avoid circular deps at module level
            process_full_dataset_task.delay(workflow_id=new_workflow.workflow_id)
            # Update status to indicate it's been queued
            new_workflow.status = "QUEUED"
            print(f"Workflow {new_workflow.workflow_id} created and dispatched to Celery task 'process_full_dataset_task'.")
        except ImportError:
            # Handle the case where Celery might not be configured or task is missing
            # This could be logging an error and setting status to FAILED or PENDING_DISPATCH_ERROR
            print(f"Error: Celery task 'process_full_dataset_task' not found. Workflow {new_workflow.workflow_id} remains PENDING.")
            new_workflow.status = "ERROR_DISPATCHING" # Or a more specific error status
            new_workflow.error_message = "Failed to dispatch Celery task 'process_full_dataset_task'."

        self.db_session.commit()
        self.db_session.refresh(new_workflow)

        return new_workflow

    async def get_workflow_status(self, workflow_id: str) -> Optional[Workflow]:
        """
        Retrieves the status and details of a specific workflow from the database.
        This includes its current state, progress, and any associated items if the model is queried with relationships.
        """
        workflow = self.db_session.query(Workflow).filter(Workflow.workflow_id == workflow_id).first()
        # If you need to load items as well, you might use:
        # from sqlalchemy.orm import joinedload
        # workflow = self.db_session.query(Workflow).options(joinedload(Workflow.items)).filter(Workflow.workflow_id == workflow_id).first()
        return workflow

    async def list_workflows(self, skip: int = 0, limit: int = 10) -> List[Workflow]:
        """
        Lists workflows with pagination, ordered by creation date.
        This allows for browsing through all initiated workflows.
        """
        workflows = self.db_session.query(Workflow).order_by(Workflow.created_at.desc()).offset(skip).limit(limit).all()
        return workflows

    # Additional methods could be added here, for example:
    # - cancel_workflow(workflow_id: str)
    # - retry_failed_items(workflow_id: str)
    # - update_workflow_details(workflow_id: str, details: Dict[str, Any])

# Conceptual Notes for Celery Tasks (to be defined in `app.workers.tasks.py`):
#
# 1. `process_full_dataset_task(workflow_id: str)`:
#    - Retrieves `Workflow` object from DB using `workflow_id`.
#    - Updates `Workflow.status` to `PROCESSING_DATASET`.
#    - Initializes `DataFetchingService` (or similar service for Apify interaction).
#    - Fetches item data from Apify according to `Workflow.apify_dataset_id`, `limit`, `offset`.
#    - For each item/lead retrieved from Apify:
#        - Creates a `WorkflowItem` record in the database, linking it to the `Workflow`.
#          - `item_id` (unique ID for the item), `workflow_id`, `input_data_apify` (raw data from Apify), `status` ('PENDING_LEAD_PROCESSING').
#        - Dispatches another Celery task for individual lead processing:
#          `process_single_lead_task.delay(item_id=new_item.item_id)`.
#    - After all items are fetched and individual tasks are dispatched:
#        - Updates `Workflow.total_items` (count of items fetched).
#        - Updates `Workflow.status` to `DISPATCHED_LEADS` (or similar, indicating sub-tasks are running).
#    - Handles errors during dataset fetching (e.g., Apify API error, DB errors) and updates `Workflow.status` to `FAILED` with an error message.
#
# 2. `process_single_lead_task(item_id: str)`:
#    - Retrieves `WorkflowItem` object from DB using `item_id`.
#    - Updates `WorkflowItem.status` to `PROCESSING_LEAD_STARTED`.
#    - Sequence of operations using various services:
#        a. `WebScrapingService`: If needed, scrape additional data from `WorkflowItem.input_data_apify.website_url`.
#           - Updates `WorkflowItem.website_scraped_text`, `WorkflowItem.status` to `SCRAPING_COMPLETED` / `SCRAPING_FAILED`.
#        b. `ContentGenerationService` (e.g., using OpenAI): Generate personalized content.
#           - Takes `WorkflowItem.website_scraped_text`, `Workflow.personalized_message_template`, and other lead data.
#           - Updates `WorkflowItem.ai_extracted_data`, `WorkflowItem.ai_generated_newsletter_json`, `WorkflowItem.status` to `CONTENT_GENERATED` / `CONTENT_FAILED`.
#        c. `DocumentCreationService` (e.g., using Google Docs API): Create a Google Doc.
#           - Takes `WorkflowItem.ai_generated_newsletter_json` (or HTML version).
#           - Updates `WorkflowItem.newsletter_html`, `WorkflowItem.google_doc_id`, `WorkflowItem.google_doc_webview_link`, `WorkflowItem.status` to `DOCUMENT_CREATED` / `DOCUMENT_FAILED`.
#        d. `CrmIntegrationService` (e.g., Instantly API): Add lead to campaign.
#           - Takes `WorkflowItem.input_data_apify.email`, `WorkflowItem.google_doc_webview_link` (as part of message/custom field).
#           - Updates `WorkflowItem.instantly_lead_status`, `WorkflowItem.instantly_api_response`, `WorkflowItem.status` to `CRM_INTEGRATION_COMPLETED` / `CRM_INTEGRATION_FAILED`.
#    - If all steps are successful, updates `WorkflowItem.status` to `COMPLETED`.
#    - If any step fails, updates `WorkflowItem.status` to `FAILED` and stores `WorkflowItem.error_message`.
#    - Updates `WorkflowItem.processing_completed_at`.
#    - (Optionally) This task could also update aggregate counts on the parent `Workflow` (processed_items, failed_items) or this could be handled by another periodic task or DB trigger.
#
# Note: The actual implementation of these Celery tasks would require careful state management, error handling, retries, and interaction with the database session (passed to services or managed by the task context).
# The services (DataFetchingService, WebScrapingService, etc.) would encapsulate the logic for interacting with external APIs and processing data.
# They would be instantiated within the Celery tasks, likely with a DB session passed to them.
# Example:
# @celery_app.task
# def process_full_dataset_task(workflow_id: str):
#     db = SessionLocal() # Assuming SessionLocal is your SQLAlchemy session factory
#     try:
#         workflow_service = WorkflowOrchestrationService(db) # Or directly use db
#         # ... logic ...
#     finally:
#         db.close()
