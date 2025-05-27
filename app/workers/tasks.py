from uuid import uuid4 # For item_id generation
from sqlalchemy.sql import func # For setting processing_completed_at

from app.workers.celery_app import celery_app # Assumes celery_app instance is here
from app.db.database import SessionLocal # To create DB sessions within tasks
from app.db.models import Workflow, WorkflowItem

# Import services that will be used by tasks
# These would be properly instantiated or have methods that can be called with a db_session
# For this draft, we'll assume they exist and can be called as shown conceptually.
# Actual instantiation or method signatures might vary.
# from app.services.data_fetching_service import DataFetchingService
# from app.services.web_scraping_service import WebScrapingService
# from app.services.content_generation_service import ContentGenerationService
# from app.services.document_creation_service import DocumentCreationService
# from app.services.crm_integration_service import CrmIntegrationService

# Mock/Placeholder Service Classes (to make the file runnable for linting/basic checks)
# In a real scenario, these would be imported from their respective service files.
class DataFetchingService:
    def __init__(self, db_session): self.db_session = db_session
    def fetch_dataset_items_from_apify(self, dataset_id: str, limit: int, offset: int):
        print(f"[DataFetchingService] Mock fetching: {dataset_id}, limit {limit}, offset {offset}")
        # Simulate fetching a list of dictionaries
        return [{"id": f"apify_item_{i}", "first_name": f"Name_{i}", "website_url": f"http://example{i}.com"} for i in range(offset, offset + limit if limit else 5)]

class WebScrapingService:
    def __init__(self, db_session): self.db_session = db_session
    def fetch_html(self, url: str): return f"<html><body>Mock HTML for {url}</body></html>"
    def html_to_text(self, html: str): return f"Mock text from HTML: {html}"

class ContentGenerationService:
    def __init__(self, db_session): self.db_session = db_session
    def extract_data_from_profile(self, prompt: str): return {"extracted_field": "mock_value"}
    def generate_newsletter(self, prompt: str): return {"newsletterTitle": "Mock Title", "newsletterBody": "Mock Body Markdown"}
    def markdown_to_html(self, markdown: str): return f"<p>{markdown}</p>"

class DocumentCreationService:
    def __init__(self, db_session): self.db_session = db_session
    def create_document(self, name: str, content_html: str, folder_id: str = None):
        return {"id": f"doc_{uuid4()}", "webViewLink": f"http://docs.example.com/doc_{uuid4()}"}

class CrmIntegrationService:
    def __init__(self, db_session): self.db_session = db_session
    def add_lead_to_campaign(self, payload: dict): return {"status": "success", "lead_id": f"inst_{uuid4()}"}


@celery_app.task(bind=True, name='tasks.process_full_dataset', max_retries=3, default_retry_delay=60)
def process_full_dataset_task(self, workflow_id: str):
    """
    Celery task to process an entire dataset for a given workflow.
    It fetches all items from the dataset and dispatches individual tasks for each item.
    """
    db = SessionLocal()
    try:
        workflow = db.query(Workflow).filter(Workflow.workflow_id == workflow_id).first()
        if not workflow:
            print(f"Workflow {workflow_id} not found. Aborting task.")
            # Consider retry or specific error handling if workflow might appear later
            return

        workflow.status = "PROCESSING_DATASET"
        db.commit()

        data_fetching_service = DataFetchingService(db_session=db)
        limit = workflow.apify_dataset_limit # No default here, rely on workflow value or service default
        offset = workflow.apify_dataset_offset or 0
        
        # Conceptual: Fetch items.
        items_data = data_fetching_service.fetch_dataset_items_from_apify(
            dataset_id=workflow.apify_dataset_id,
            limit=limit if limit is not None else 1000, # Apply a default if limit is None
            offset=offset
        )

        if not items_data:
            workflow.status = "COMPLETED_NO_DATA"
            # workflow.total_items = 0 # Explicitly set total_items
            db.commit()
            print(f"No data found for dataset {workflow.apify_dataset_id} in workflow {workflow_id}.")
            return

        # Assuming Workflow model has a 'total_items' field
        # workflow.total_items = len(items_data)
        # db.commit() # Commit after setting total_items

        for i, item_data_dict in enumerate(items_data):
            apify_item_id_str = item_data_dict.get('id', f"item_missing_id_{i}")
            item_id_str = f"wfi_{uuid4()}"

            new_item = WorkflowItem(
                item_id=item_id_str,
                workflow_id=workflow_id,
                apify_item_id=apify_item_id_str,
                status="QUEUED_FOR_PROCESSING",
                input_data_apify=item_data_dict
            )
            db.add(new_item)
            db.commit() # Commit each new item
            
            process_single_lead_task.delay(item_id=new_item.item_id)
            print(f"Dispatched process_single_lead_task for item {new_item.item_id}")

        workflow.status = "ALL_ITEMS_DISPATCHED"
        db.commit()

    except Exception as e:
        print(f"Error in process_full_dataset_task for workflow {workflow_id}: {e}")
        if 'workflow' in locals() and workflow and db.is_active: # Check if workflow exists and session is active
            workflow.status = "ERROR_PROCESSING_DATASET"
            workflow.error_message = str(e)
            db.commit()
        # Use Celery's retry mechanism for transient errors
        # Example: raise self.retry(exc=e, countdown=60) # Retries after 60s
        # For non-transient errors, log and allow task to fail
        self.update_state(state='FAILURE', meta={'exc_type': type(e).__name__, 'exc_message': str(e)})
    finally:
        if db.is_active:
            db.close()

@celery_app.task(bind=True, name='tasks.process_single_lead', max_retries=3, default_retry_delay=60)
def process_single_lead_task(self, item_id: str):
    """
    Celery task to process a single lead/item through all workflow steps.
    """
    db = SessionLocal()
    item = None # Initialize item to None
    try:
        item = db.query(WorkflowItem).filter(WorkflowItem.item_id == item_id).first()
        if not item:
            print(f"WorkflowItem {item_id} not found. Aborting task.")
            return # No retry if item not found, it's a permanent issue.

        # 0. Update status
        item.processing_started_at = func.now()
        item.status = "LEAD_PROCESSING_STARTED"
        db.commit()

        # Retrieve parent workflow details if needed for templates, etc.
        workflow = db.query(Workflow).filter(Workflow.workflow_id == item.workflow_id).first()
        if not workflow:
            raise Exception(f"Parent workflow {item.workflow_id} not found for item {item.item_id}")


        # 1. Web Scraping (Module 8 & 9)
        # item.website_url = item.input_data_apify.get('website_url') # Assuming input_data_apify has 'website_url'
        # if item.website_url:
        #     web_scraping_service = WebScrapingService(db_session=db)
        #     html_content = web_scraping_service.fetch_html(item.website_url)
        #     item.website_scraped_text = web_scraping_service.html_to_text(html_content)
        #     item.status = "SCRAPED_WEBSITE"
        #     db.commit()
        # else:
        #     item.status = "SKIPPED_SCRAPING_NO_URL"
        #     db.commit()
        print(f"Item {item_id}: Step 1 - Web Scraping (Conceptual Placeholder)")

        # 2. Content Generation - Data Extraction (Module 11)
        # content_generation_service = ContentGenerationService(db_session=db)
        # # Construct a detailed prompt using item data and scraped text
        # extracted_data_prompt = f"Extract key information from: {item.website_scraped_text} and profile: {item.input_data_apify}"
        # item.ai_extracted_data = content_generation_service.extract_data_from_profile(extracted_data_prompt)
        # item.status = "EXTRACTED_AI_DATA"
        # db.commit()
        print(f"Item {item_id}: Step 2 - AI Data Extraction (Conceptual Placeholder)")

        # 3. Content Generation - Newsletter (Module 10)
        # newsletter_prompt = f"Generate a newsletter based on: {item.ai_extracted_data}"
        # item.ai_generated_newsletter_json = content_generation_service.generate_newsletter(newsletter_prompt)
        # item.status = "GENERATED_AI_NEWSLETTER"
        # db.commit()
        print(f"Item {item_id}: Step 3 - AI Newsletter Generation (Conceptual Placeholder)")

        # 4. Markdown to HTML (Module 13)
        # if item.ai_generated_newsletter_json and 'newsletterBody' in item.ai_generated_newsletter_json:
        #     item.newsletter_html = content_generation_service.markdown_to_html(item.ai_generated_newsletter_json['newsletterBody'])
        #     item.status = "COMPILED_MARKDOWN_TO_HTML"
        #     db.commit()
        print(f"Item {item_id}: Step 4 - Markdown to HTML (Conceptual Placeholder)")

        # 5. Document Creation - Google Docs (Module 14)
        # doc_creation_service = DocumentCreationService(db_session=db)
        # lead_first_name = item.input_data_apify.get('first_name', 'Lead')
        # personalized_intro = workflow.personalized_message_template.format(firstName=lead_first_name) # Example personalization
        # doc_name = f"For {lead_first_name}: Custom Outreach Document"
        # # Combine personalized intro with newsletter HTML
        # doc_content_html = f"<p>{personalized_intro}</p><hr>{item.newsletter_html}"
        # gdoc_details = doc_creation_service.create_document(
        #     doc_name,
        #     doc_content_html,
        #     workflow.google_docs_folder_id
        # )
        # item.google_doc_id = gdoc_details.get('id')
        # item.google_doc_webview_link = gdoc_details.get('webViewLink')
        # item.status = "CREATED_GOOGLE_DOC"
        # db.commit()
        print(f"Item {item_id}: Step 5 - Google Doc Creation (Conceptual Placeholder)")

        # 6. CRM Integration - Instantly.ai (Module 18)
        # crm_integration_service = CrmIntegrationService(db_session=db)
        # crm_payload = {
        #     "campaign_id": workflow.instantly_campaign_id,
        #     "email": item.input_data_apify.get('email'), # Assuming email is in input_data_apify
        #     "first_name": item.input_data_apify.get('first_name'),
        #     # ... other fields ...
        #     "custom_fields": [
        #         {"name": "google_doc_link", "value": item.google_doc_webview_link}
        #     ]
        # }
        # crm_response = crm_integration_service.add_lead_to_campaign(crm_payload)
        # item.instantly_api_response = crm_response
        # item.instantly_lead_status = "ADDED_TO_CAMPAIGN" # Or parse from crm_response
        # item.status = "INTEGRATED_WITH_CRM"
        # db.commit()
        print(f"Item {item_id}: Step 6 - CRM Integration (Conceptual Placeholder)")

        item.status = "COMPLETED_LEAD_PROCESSING"
        item.processing_completed_at = func.now()
        db.commit()
        print(f"Item {item_id} processed successfully.")

    except Exception as e:
        print(f"Error processing item {item_id}: {e}")
        if item and db.is_active: # Check if item exists and session is active
            item.status = "FAILED_LEAD_PROCESSING"
            item.error_message = str(e)
            item.processing_completed_at = func.now() # Mark completion time even for failure
            db.commit()
        # Use Celery's retry mechanism for transient errors
        # Example: raise self.retry(exc=e, countdown= (self.request.retries + 1) * 60) # Exponential backoff
        # For non-transient errors, log and allow task to fail
        self.update_state(state='FAILURE', meta={'exc_type': type(e).__name__, 'exc_message': str(e)})
    finally:
        if db.is_active:
            db.close()

# Note: For actual implementation:
# - Ensure services (DataFetchingService, etc.) are designed to be callable from Celery tasks.
#   This might mean they don't rely on FastAPI's Depends system directly if called from a task,
#   or you pass necessary dependencies (like db session) explicitly.
# - Robust error handling, retries (e.g., Celery's built-in retry mechanisms), and logging are crucial.
# - Database session management in tasks (`db = SessionLocal(); ...; db.close()`) is important.
# - The mock service classes are for structural demonstration and should be replaced by actual service imports.
# - The fields like `workflow.total_items` are assumed to exist on the DB model. If not, they should be added via a migration.
# - Ensure all necessary fields (like `item.input_data_apify.get('website_url')`, `item.input_data_apify.get('email')`)
#   are consistently available or handled gracefully if missing.
