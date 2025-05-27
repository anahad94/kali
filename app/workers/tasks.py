import httpx # For service client management if needed, and for handling httpx.HTTPStatusError
from uuid import uuid4
from sqlalchemy.sql import func
from fastapi import HTTPException # Services might raise this

from app.workers.celery_app import celery_app
from app.db.database import SessionLocal
from app.db.models import Workflow, WorkflowItem

# Actual Service Imports
from app.services.data_fetching_service import DataFetchingService
from app.services.web_scraping_service import WebScrapingService
from app.services.content_generation_service import ContentGenerationService
from app.services.document_creation_service import DocumentCreationService
from app.services.crm_integration_service import CrmIntegrationService

# Helper function to manage service client lifecycles if they create their own clients
async def close_service_clients(*services):
    for service in services:
        if hasattr(service, 'close_client') and callable(service.close_client):
            await service.close_client()

@celery_app.task(bind=True, name='tasks.process_full_dataset_outreach', max_retries=3, default_retry_delay=300) # 5 min delay
async def process_full_dataset_task_outreach(self, workflow_id: str):
    """
    Celery task to process an entire dataset for a given outreach workflow.
    Fetches all items from the dataset and dispatches individual tasks for each item.
    """
    db = SessionLocal()
    data_fetching_service = DataFetchingService() # Assumes client is managed internally by service

    try:
        workflow = db.query(Workflow).filter(Workflow.workflow_id == workflow_id).first()
        if not workflow:
            print(f"Outreach Workflow {workflow_id} not found. Aborting task.")
            return

        workflow.status = "PROCESSING_DATASET"
        workflow.current_step = "FetchingDatasetItems"
        db.commit()

        items_data = await data_fetching_service.fetch_dataset_items_from_apify(
            dataset_id=workflow.apify_dataset_id,
            limit=workflow.apify_dataset_limit if workflow.apify_dataset_limit is not None else 10000, # High default if not set
            offset=workflow.apify_dataset_offset or 0,
            clean=True # Assuming we want clean data
        )

        if not items_data:
            workflow.status = "COMPLETED_NO_DATA"
            workflow.current_step = "NoDataFound"
            # workflow.total_items = 0 # Ensure this field exists or add it
            db.commit()
            print(f"No data found for dataset {workflow.apify_dataset_id} in outreach workflow {workflow_id}.")
            return
        
        # if hasattr(workflow, 'total_items'): # Check if the attribute exists
        #     workflow.total_items = len(items_data)
        #     db.commit()

        for i, lead_item_data in enumerate(items_data):
            apify_item_id_str = lead_item_data.get('id', f"item_missing_id_{i}")
            item_id_str = f"wfi_{uuid4()}" # Workflow Item ID

            new_db_item = WorkflowItem(
                item_id=item_id_str,
                workflow_id=workflow_id,
                apify_item_id=apify_item_id_str,
                status="QUEUED_FOR_PROCESSING", # Initial status for the new item
                input_data_apify=lead_item_data # Store the raw lead data
            )
            db.add(new_db_item)
            db.commit()
            
            # Dispatch task for this single item
            process_single_lead_task_outreach.delay(item_id=new_db_item.item_id, workflow_id=workflow_id)
            print(f"Dispatched process_single_lead_task_outreach for item {new_db_item.item_id}")

        workflow.status = "ALL_ITEMS_DISPATCHED"
        workflow.current_step = "AllItemsDispatchedToWorker"
        db.commit()

    except HTTPException as e: # Catch errors raised by services
        print(f"HTTPException in process_full_dataset_outreach for workflow {workflow_id}: {e.detail}")
        if 'workflow' in locals() and workflow and db.is_active:
            workflow.status = "ERROR_PROCESSING_DATASET"
            workflow.current_step = "DatasetFetchingError"
            workflow.error_message = f"Service Error: {e.detail}"
            db.commit()
        self.update_state(state='FAILURE', meta={'exc_type': type(e).__name__, 'exc_message': e.detail})
    except Exception as e:
        print(f"Error in process_full_dataset_task_outreach for workflow {workflow_id}: {e}")
        if 'workflow' in locals() and workflow and db.is_active:
            workflow.status = "ERROR_PROCESSING_DATASET"
            workflow.current_step = "DatasetFetchingError"
            workflow.error_message = str(e)
            db.commit()
        # Consider retry for certain exceptions: e.g., httpx.TimeoutException, etc.
        # For now, generic retry is set on the task decorator.
        self.update_state(state='FAILURE', meta={'exc_type': type(e).__name__, 'exc_message': str(e)})
        # raise self.retry(exc=e) # To utilize Celery's retry mechanism
    finally:
        await close_service_clients(data_fetching_service)
        if db.is_active:
            db.close()

@celery_app.task(bind=True, name='tasks.process_single_lead_outreach', max_retries=2, default_retry_delay=180) # 3 min delay
async def process_single_lead_task_outreach(self, item_id: str, workflow_id: str):
    """
    Celery task to process a single lead for an outreach workflow through all steps.
    """
    db = SessionLocal()
    # Initialize services - they manage their own HTTP clients based on global settings
    web_scraping_service = WebScrapingService()
    content_generation_service = ContentGenerationService() # Requires OPENAI_API_KEY
    document_creation_service = DocumentCreationService() # Requires GOOGLE_APPLICATION_CREDENTIALS
    crm_integration_service = CrmIntegrationService() # Requires INSTANTLY_API_KEY

    item = None
    try:
        item = db.query(WorkflowItem).filter(WorkflowItem.item_id == item_id).first()
        workflow = db.query(Workflow).filter(Workflow.workflow_id == workflow_id).first()

        if not item:
            print(f"WorkflowItem {item_id} not found. Aborting task.")
            return 
        if not workflow:
            print(f"Parent Workflow {workflow_id} for item {item_id} not found. Aborting task.")
            if item: # Mark item as failed if workflow is missing
                item.status = "ERROR_WORKFLOW_NOT_FOUND"
                item.error_message = "Parent workflow record missing."
                item.processing_completed_at = func.now()
                db.commit()
            return

        item.processing_started_at = func.now()
        item.status = "PROCESSING_STARTED"
        db.commit()

        # Step 1: Web Scraping
        try:
            item.current_step = "WebScraping"
            db.commit()
            website_url = item.input_data_apify.get("organization", {}).get("website_url")
            if not website_url and item.input_data_apify.get("website_url"): # Fallback if at top level
                 website_url = item.input_data_apify.get("website_url")

            if website_url:
                # Ensure URL has a scheme
                if not website_url.startswith(('http://', 'https://')):
                    website_url = 'http://' + website_url # Default to http, or https
                
                html_content = await web_scraping_service.fetch_html(website_url)
                scraped_text = web_scraping_service.convert_html_to_text(html_content)
                item.website_scraped_text = scraped_text
                item.status = "WEBSITE_SCRAPED"
            else:
                item.status = "SKIPPED_SCRAPING_NO_URL"
            db.commit()
        except Exception as e:
            item.status = "ERROR_SCRAPING"
            item.error_message = f"Scraping: {str(e)[:500]}"
            db.commit()
            print(f"Error scraping for item {item_id}: {e}")
            raise # Re-raise to trigger Celery retry or task failure

        # Step 2: AI Data Extraction
        try:
            item.current_step = "AIDataExtraction"
            db.commit()
            # Ensure website_scraped_text is not None, pass empty string if so
            scraped_text_for_ai = item.website_scraped_text if item.website_scraped_text else ""
            structured_ai_data = await content_generation_service.extract_structured_data_from_profiles(
                website_scraped_text=scraped_text_for_ai,
                lead_data=item.input_data_apify
            )
            item.ai_extracted_data = structured_ai_data
            item.status = "AI_DATA_EXTRACTED"
            db.commit()
        except Exception as e:
            item.status = "ERROR_AI_EXTRACTION"
            item.error_message = f"AI Extraction: {str(e)[:500]}"
            db.commit()
            print(f"Error in AI data extraction for item {item_id}: {e}")
            raise 

        # Step 3: AI Newsletter Generation & MD-to-HTML
        try:
            item.current_step = "NewsletterGeneration"
            db.commit()
            persons_name = item.input_data_apify.get('first_name', 'Valued Prospect')
            newsletter_content_json = await content_generation_service.generate_newsletter_content(
                structured_data=item.ai_extracted_data, # Should not be None if previous step succeeded
                persons_name=persons_name
            )
            item.generated_newsletter_json = newsletter_content_json # Storing the {"title": ..., "body": ...} JSON
            
            if 'newsletterBody' in newsletter_content_json:
                html_newsletter = content_generation_service.convert_markdown_to_html(newsletter_content_json['newsletterBody'])
                item.newsletter_html_content = html_newsletter # Storing the HTML version of the body
            else:
                item.newsletter_html_content = "<p>Error: Newsletter body not found in AI response.</p>"
                # Potentially mark as error or partial success
            
            item.status = "NEWSLETTER_GENERATED"
            db.commit()
        except Exception as e:
            item.status = "ERROR_NEWSLETTER_GENERATION"
            item.error_message = f"Newsletter Gen: {str(e)[:500]}"
            db.commit()
            print(f"Error in newsletter generation for item {item_id}: {e}")
            raise

        # Step 4: Google Doc Creation
        try:
            item.current_step = "GoogleDocCreation"
            db.commit()
            persons_name = item.input_data_apify.get('first_name', 'Valued Prospect')
            org_name = item.input_data_apify.get("organization", {}).get("name", "N/A")
            doc_name = f"For {persons_name} ({org_name}): Custom Newsletter"

            # Construct gdoc_html_body
            personalized_intro = workflow.personalized_message_template.format(
                firstName=persons_name
                # TODO: Add more placeholders if template supports them, e.g. companyName=org_name
            ) if workflow.personalized_message_template else f"Hi {persons_name},"

            gdoc_title_html = f"<h1>{item.generated_newsletter_json.get('title', 'Your Custom Newsletter')}</h1>"
            gdoc_subheading_html = f"<h4>{item.generated_newsletter_json.get('subheading', '')}</h4>"
            
            # Ensure item.newsletter_html_content is used (which is already HTML)
            newsletter_body_html = item.newsletter_html_content if item.newsletter_html_content else "<p>[Newsletter content could not be generated]</p>"
            
            gdoc_html_body = f"<html><body><p>{personalized_intro}</p><br />{gdoc_title_html}{gdoc_subheading_html}{newsletter_body_html}</body></html>"

            gdoc_details = await document_creation_service.create_google_document(
                doc_name=doc_name,
                html_content=gdoc_html_body,
                folder_id=workflow.google_docs_folder_id
            )
            item.google_doc_id = gdoc_details['id']
            item.google_doc_webview_link = gdoc_details['webViewLink']
            item.status = "GDOC_CREATED"
            db.commit()
        except Exception as e:
            item.status = "ERROR_GDOC_CREATION"
            item.error_message = f"GDoc Creation: {str(e)[:500]}"
            db.commit()
            print(f"Error in Google Doc creation for item {item_id}: {e}")
            raise

        # Step 5: CRM Integration
        try:
            item.current_step = "CRMIntegration"
            db.commit()
            # Prepare custom variables for Instantly.ai
            # As per Module 18, {{14.webViewLink}} was mapped to 'website'
            # Here, we are using google_doc_webview_link for the 'website' field in Instantly
            # and any other custom fields can be added to custom_variables dict.
            # Example: custom_vars_for_crm = {"gdoc_link": item.google_doc_webview_link, "source": "API_Outreach_v1"}
            
            # The main website field in Instantly payload will be the GDoc link
            website_for_instantly = item.google_doc_webview_link

            # Other fields from input_data_apify
            lead_email = item.input_data_apify.get('email')
            lead_first_name = item.input_data_apify.get('first_name')
            lead_last_name = item.input_data_apify.get('last_name')
            lead_company_name = item.input_data_apify.get("organization", {}).get("name")
            
            # Custom variables can be more structured if needed
            custom_variables_payload = {
                "original_website_url": item.input_data_apify.get("organization", {}).get("website_url", ""), # Example
                "lead_source": "CeleryOutreachTask"
            }
            if not lead_email: # Instantly requires email
                 raise ValueError("Lead email is missing, cannot add to Instantly.ai campaign.")

            crm_response = await crm_integration_service.add_lead_to_instantly_campaign(
                campaign_id=workflow.instantly_campaign_id,
                email=lead_email,
                first_name=lead_first_name,
                last_name=lead_last_name,
                company_name=lead_company_name,
                website_gdoc_link=website_for_instantly, # This populates Instantly's 'website' field
                custom_variables=custom_variables_payload
            )
            item.instantly_api_response = crm_response 
            # Determine status from crm_response, e.g. crm_response.get('success') == True
            item.instantly_lead_status = "ADDED" # Or parse from crm_response.get('status_message') or similar
            item.status = "ADDED_TO_CRM"
            db.commit()
        except Exception as e:
            item.status = "ERROR_CRM_INTEGRATION"
            item.error_message = f"CRM Integration: {str(e)[:500]}"
            db.commit()
            print(f"Error in CRM integration for item {item_id}: {e}")
            raise

        # Finalization
        item.current_step = "Completed"
        item.status = "COMPLETED"
        item.processing_completed_at = func.now()
        db.commit()
        print(f"Item {item_id} processed successfully for outreach workflow {workflow_id}.")

    except HTTPException as e: # Catch errors raised by services
        print(f"HTTPException processing item {item_id}: {e.detail}")
        if item and db.is_active:
            # Status might have been set by a specific step's error handling.
            # If not, or if it's a general service error, set it here.
            if not item.status.startswith("ERROR_"):
                item.status = "ERROR_PROCESSING_LEAD"
            item.error_message = f"Service Error: {e.detail[:500]}" # Ensure error message is concise
            item.processing_completed_at = func.now()
            db.commit()
        self.update_state(state='FAILURE', meta={'exc_type': type(e).__name__, 'exc_message': e.detail})
        # No automatic retry for HTTPExceptions unless specific status codes are deemed retryable
    except Exception as e:
        print(f"Unexpected error processing item {item_id}: {e}")
        if item and db.is_active:
            item.status = "ERROR_PROCESSING_LEAD" # A general error status
            item.error_message = str(e)[:500] # Ensure error message is concise
            item.processing_completed_at = func.now()
            db.commit()
        # Use Celery's retry mechanism for transient errors
        # This will use the task's max_retries and default_retry_delay settings
        raise self.retry(exc=e)
    finally:
        await close_service_clients(
            web_scraping_service, 
            content_generation_service, 
            document_creation_service, 
            crm_integration_service
        )
        if db.is_active:
            db.close()

# Note: For actual implementation:
# - Ensure all services are robust and handle their specific errors, potentially raising custom exceptions
#   or specific HTTPExceptions that these tasks can catch and interpret.
# - Logging should be more structured (e.g., using Python's logging module).
# - Database session management in tasks is crucial.
# - Ensure all necessary fields (like `item.input_data_apify.get('website_url')`, etc.)
#   are consistently available or handled gracefully if missing within each step.
# - The `total_items` field on the Workflow model should be added via a migration if it doesn't exist.
# - The `current_step` field on Workflow and WorkflowItem models should be added if it doesn't exist.
# - Ensure API keys and credentials for all services are correctly configured in settings.
