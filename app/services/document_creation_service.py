import io
from typing import Optional, Dict, Any

from google.oauth2 import service_account
from googleapiclient.discovery import build as build_google_service
from googleapiclient.http import MediaInMemoryUpload
from googleapiclient.errors import HttpError as GoogleHttpError

from app.core.config import settings # GOOGLE_APPLICATION_CREDENTIALS should be in settings
from fastapi import HTTPException # For error handling

class DocumentCreationService:
    SCOPES = ['https://www.googleapis.com/auth/drive.file'] # Scope to create files in Drive

    def __init__(self):
        """
        Initializes the DocumentCreationService.
        Sets up Google Drive API credentials and service client.
        """
        if not settings.GOOGLE_APPLICATION_CREDENTIALS:
            # This error should ideally be caught at application startup if the service is essential.
            raise ValueError(
                "GOOGLE_APPLICATION_CREDENTIALS path is not configured in settings. "
                "This service cannot operate without Google Cloud credentials."
            )
        
        try:
            self.credentials = service_account.Credentials.from_service_account_file(
                settings.GOOGLE_APPLICATION_CREDENTIALS,
                scopes=self.SCOPES
            )
            # build_google_service is a renamed import of googleapiclient.discovery.build
            # static_discovery=False can be helpful in environments where the discovery
            # document might not be automatically reachable or is outdated.
            # It forces the client to use a bundled version of the discovery document.
            self.drive_service = build_google_service(
                'drive', 'v3', credentials=self.credentials, static_discovery=False
            )
            # print("Google Drive service initialized successfully.") # Debug log
        except FileNotFoundError:
            # print(f"Error: Google credentials file not found at {settings.GOOGLE_APPLICATION_CREDENTIALS}") # Debug log
            raise RuntimeError(
                f"Google credentials file not found at path: {settings.GOOGLE_APPLICATION_CREDENTIALS}. "
                "Please ensure the GOOGLE_APPLICATION_CREDENTIALS environment variable is set correctly."
            ) from None # Using None to break the chain, as FileNotFoundError is clear enough
        except Exception as e:
            # print(f"Error: Failed to initialize Google Drive service: {str(e)}") # Debug log
            # This service would be unusable if initialization fails.
            raise RuntimeError(f"Failed to initialize Google Drive service: {str(e)}") from e

    async def create_google_document(
        self,
        doc_name: str,
        html_content: str,
        folder_id: Optional[str] = None,
        target_mime_type: str = 'application/vnd.google-apps.document' # Default to Google Docs format
    ) -> Dict[str, Any]:
        """
        Creates a new Google Document from HTML content and uploads it to Google Drive.

        Args:
            doc_name: The name for the new Google Document.
            html_content: The HTML content (as a string) to be converted into the document.
            folder_id: Optional ID of the Google Drive folder to create the document in.
            target_mime_type: The MIME type for the created file on Google Drive.
                              Defaults to Google Docs. Can be other types if Drive supports conversion.

        Returns:
            A dictionary containing the 'id', 'webViewLink', and 'name' of the created file.

        Raises:
            HTTPException: If there are errors during the API call or file creation process.
        """
        if not html_content or not html_content.strip():
            raise HTTPException(status_code=400, detail="HTML content cannot be empty.")

        try:
            # Convert HTML string to bytes for MediaInMemoryUpload
            html_bytes = io.BytesIO(html_content.encode('utf-8'))
            
            media_body = MediaInMemoryUpload(
                html_bytes,
                mimetype='text/html', # Source MIME type is HTML
                resumable=True
            )

            file_metadata = {
                'name': doc_name,
                'mimeType': target_mime_type # Target MIME type (e.g., Google Doc)
            }
            if folder_id:
                file_metadata['parents'] = [folder_id]
            
            # print(f"Creating Google Doc: Name='{doc_name}', FolderID='{folder_id}', TargetMIME='{target_mime_type}'") # Debug log

            # TODO: For true async behavior, this synchronous Google client call should be wrapped,
            # e.g., using `await asyncio.to_thread(self.drive_service.files().create(...).execute())`
            # for Python 3.9+. For this draft, it's called directly.
            file = self.drive_service.files().create(
                body=file_metadata,
                media_body=media_body,
                fields='id, webViewLink, name' # Specify which fields to return for efficiency
            ).execute()
            
            # print(f"Google Doc created successfully: ID='{file.get('id')}', Link='{file.get('webViewLink')}'") # Debug log

            return {
                "id": file.get('id'),
                "webViewLink": file.get('webViewLink'),
                "name": file.get('name')
            }
        except GoogleHttpError as e:
            # Attempt to decode error content for better logging/details
            error_content = e.content.decode('utf-8') if isinstance(e.content, bytes) else str(e.content)
            # print(f"Google Drive API HttpError: Status={e.resp.status}, Content='{error_content}'") # Debug log
            # Try to parse the error_content if it's JSON for a cleaner message
            try:
                error_json = json.loads(error_content)
                message = error_json.get('error', {}).get('message', error_content)
            except json.JSONDecodeError:
                message = error_content
            
            raise HTTPException(
                status_code=e.resp.status if hasattr(e.resp, 'status') else 500,
                detail=f"Google Drive API error ({e.resp.status}): {message}"
            ) from e
        except Exception as e: # Catch any other unexpected errors
            # print(f"Unexpected error during Google Doc creation: {str(e)}") # Debug log
            raise HTTPException(
                status_code=500,
                detail=f"An unexpected error occurred while creating the Google Document: {str(e)}"
            ) from e

# Notes on Usage:
# 1. Required Python packages: `google-api-python-client`, `google-auth-httplib2`, `google-auth-oauthlib`.
#    Ensure these are in your `requirements.txt`.
# 2. Environment Variable: `GOOGLE_APPLICATION_CREDENTIALS` must be set and point to a valid
#    service account JSON key file.
# 3. Service Account Permissions:
#    - The service account (identified by its email address in the JSON key file) needs
#      permissions to create files in the target Google Drive location.
#    - If `folder_id` is specified: The service account must have "Editor" (or higher) access
#      to that specific folder.
#    - If `folder_id` is None (creating in the service account's "My Drive"): This is usually fine.
#    - If targeting a Shared Drive: The service account must be added as a member of the
#      Shared Drive with at least "Contributor" or "Content manager" rights.
#    - Domain-wide delegation might be required if the service account needs to act on behalf
#      of users in a Google Workspace domain, but for simply creating files in its own space
#      or in explicitly shared folders/drives, it's typically not needed.
# 4. Google Drive API must be enabled for the project associated with the service account.

# Conceptual Example (how it might be called from another service/task):
# async def example_usage():
#     doc_service = DocumentCreationService() # Assuming settings are configured
#     try:
#         html_input = "<h1>Test Document</h1><p>This is a test HTML content.</p>"
#         doc_details = await doc_service.create_google_document(
#             doc_name="My First AI-Generated Doc",
#             html_content=html_input,
#             # folder_id="your_google_drive_folder_id_here" # Optional
#         )
#         print(f"Document created: {doc_details}")
#     except HTTPException as http_exc:
#         print(f"Failed to create document (HTTP Error): {http_exc.status_code} - {http_exc.detail}")
#     except RuntimeError as rt_exc: # From __init__ failure
#         print(f"Service initialization error: {rt_exc}")
#     except ValueError as val_exc: # From __init__ failure (credentials path not set)
#         print(f"Configuration error: {val_exc}")
#
# if __name__ == "__main__":
#     import asyncio
#     # This example requires GOOGLE_APPLICATION_CREDENTIALS to be set and valid.
#     # And app.core.config to be importable.
#     # asyncio.run(example_usage())
