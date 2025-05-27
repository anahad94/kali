import httpx
from typing import Optional, Dict, Any, List
from app.core.config import settings # INSTANTLY_API_KEY should be in settings
from fastapi import HTTPException
import json # For debugging or detailed error parsing

class CrmIntegrationService:
    INSTANTLY_API_BASE_URL = "https://api.instantly.ai/api/v2"

    def __init__(self, client: Optional[httpx.AsyncClient] = None):
        """
        Initializes the CrmIntegrationService.

        Args:
            client: An optional httpx.AsyncClient. If not provided, a new one is created.
        """
        self._client_passed_in = client is not None
        self.client = client if client else httpx.AsyncClient()
        self.instantly_api_key = settings.INSTANTLY_API_KEY
        
        if not self.instantly_api_key:
            # This warning is for development. In production, strict checks or
            # raising an error immediately might be preferred if the key is essential.
            print("Warning: Instantly.ai API key (INSTANTLY_API_KEY) is not configured in settings.")
            # Consider raising ValueError here if the service cannot operate without the key.
            # raise ValueError("INSTANTLY_API_KEY must be set for CrmIntegrationService.")

    async def add_lead_to_instantly_campaign(
        self,
        campaign_id: str,
        email: str,
        first_name: Optional[str] = None,
        last_name: Optional[str] = None,
        company_name: Optional[str] = None,
        website_gdoc_link: Optional[str] = None, # Corresponds to {{14.webViewLink}} used as 'website'
        custom_variables: Optional[Dict[str, Any]] = None,
        timeout: int = 30
    ) -> Dict[str, Any]:
        """
        Adds a lead to a specified Instantly.ai campaign.

        Args:
            campaign_id: The ID of the Instantly.ai campaign.
            email: The email address of the lead.
            first_name: Optional first name of the lead.
            last_name: Optional last name of the lead.
            company_name: Optional company name of the lead.
            website_gdoc_link: Optional URL (e.g., Google Doc link) to be used as the 'website' field.
            custom_variables: Optional dictionary of custom variables to pass to Instantly.ai.
            timeout: Request timeout in seconds.

        Returns:
            A dictionary containing the JSON response from Instantly.ai.

        Raises:
            HTTPException: If the Instantly.ai API key is not configured, or if there are
                           network issues, API errors, or unexpected response formats.
        """
        if not self.instantly_api_key:
            # This check is crucial if the service was allowed to instantiate without a key.
            raise HTTPException(status_code=500, detail="Instantly.ai API key (INSTANTLY_API_KEY) is not configured.")

        url = f"{self.INSTANTLY_API_BASE_URL}/leads"
        headers = {
            "Authorization": f"Bearer {self.instantly_api_key}",
            "Content-Type": "application/json"
        }

        # Construct the base payload with mandatory fields
        data_payload: Dict[str, Any] = {
            "campaign": campaign_id,
            "email": email,
        }

        # Add optional fields to the payload only if they have a value
        if first_name is not None:
            data_payload["first_name"] = first_name
        if last_name is not None:
            data_payload["last_name"] = last_name
        if company_name is not None:
            data_payload["company_name"] = company_name
        if website_gdoc_link is not None:
            # As per Module 18, {{14.webViewLink}} was mapped to the 'website' field
            data_payload["website"] = website_gdoc_link
        
        if custom_variables is not None:
            # Ensure custom_variables itself is a dict and filter out None values within it if necessary,
            # though typically custom_variables would be pre-constructed by the caller.
            # For this service, we'll pass it as is if provided.
            data_payload["custom_variables"] = custom_variables
        
        # print(f"Instantly.ai Request URL: {url}") # Debug
        # print(f"Instantly.ai Request Payload: {json.dumps(data_payload, indent=2)}") # Debug

        try:
            response = await self.client.post(url, headers=headers, json=data_payload, timeout=timeout)
            
            # Instantly.ai specific error handling:
            # A 400 Bad Request often comes with a JSON body detailing validation errors.
            # A 201 Created is typically success for this kind of operation.
            if response.status_code == 400:
                try:
                    error_data = response.json()
                    # Instantly's error structure might be like: {"success": false, "message": "...", "errors": {...}}
                    error_message = error_data.get("message", "Validation error.")
                    error_details = error_data.get("errors", response.text) # Use raw text if 'errors' field not present
                    detail = f"Instantly.ai API Bad Request (400): {error_message}. Details: {error_details}"
                except json.JSONDecodeError:
                    detail = f"Instantly.ai API Bad Request (400): {response.text[:200]}" # Show raw response if not JSON
                # print(f"Instantly.ai 400 Error: {detail}") # Debug
                raise HTTPException(status_code=400, detail=detail)

            # For other client/server errors, raise_for_status() will handle them.
            response.raise_for_status() 

            # Assuming success if no exception was raised (e.g., 200 OK or 201 Created)
            # print(f"Instantly.ai Success: Status {response.status_code}, Response: {response.text[:200]}") # Debug
            return response.json() # Parse and return the JSON response

        except httpx.HTTPStatusError as e: # Handles errors from raise_for_status (other than 400 if already caught)
            # print(f"Instantly.ai HTTPStatusError: Status {e.response.status_code}, Response: {e.response.text[:200]}") # Debug
            # Try to make the error message more informative
            try:
                error_json = e.response.json()
                message = error_json.get('message', e.response.text[:200])
            except json.JSONDecodeError:
                message = e.response.text[:200]
            
            detail = f"Instantly.ai API request failed with status {e.response.status_code}: {message}"
            raise HTTPException(status_code=e.response.status_code, detail=detail) from e
        except httpx.RequestError as e: # Covers network errors, timeouts
            # print(f"Instantly.ai RequestError: {str(e)}") # Debug
            raise HTTPException(status_code=503, detail=f"Network error connecting to Instantly.ai: {str(e)}") from e
        except json.JSONDecodeError as e: # If successful response is not valid JSON
            # print(f"Instantly.ai JSONDecodeError on success response: {str(e)}. Response: {response.text[:200]}") # Debug
            raise HTTPException(status_code=502, detail=f"Failed to decode successful JSON response from Instantly.ai: {str(e)}") from e
        except Exception as e: # Catch-all for other unexpected errors
            # print(f"Instantly.ai Unexpected Error: {str(e)}") # Debug
            raise HTTPException(status_code=500, detail=f"An unexpected error occurred with Instantly.ai integration: {str(e)}") from e

    async def close_client(self):
        """
        Closes the httpx.AsyncClient if it was created by this service instance.
        """
        if hasattr(self, 'client') and self.client and not self._client_passed_in:
            # print("Closing internally managed HTTP client for CrmIntegrationService.")
            await self.client.aclose()

# Example Usage (conceptual)
# async def main():
#     # This requires INSTANTLY_API_KEY to be set in environment or .env file
#     # and app.core.config to be importable.
#     try:
#         service = CrmIntegrationService()
#         if not service.instantly_api_key:
#             print("Skipping test: INSTANTLY_API_KEY not set.")
#             return
#
#         # Replace with your actual campaign_id and test lead data
#         test_campaign_id = "YOUR_CAMPAIGN_ID_HERE"
#         test_email = "test.lead@example.com"
#         test_first_name = "Test"
#         test_last_name = "Lead"
#         test_company = "Test Corp"
#         test_gdoc_link = "https://docs.google.com/document/d/example"
#         test_custom_vars = {"custom_field_1": "value1", "source": "API_Test"}
#
#         print(f"Adding lead {test_email} to campaign {test_campaign_id}...")
#         response_data = await service.add_lead_to_instantly_campaign(
#             campaign_id=test_campaign_id,
#             email=test_email,
#             first_name=test_first_name,
#             last_name=test_last_name,
#             company_name=test_company,
#             website_gdoc_link=test_gdoc_link,
#             custom_variables=test_custom_vars
#         )
#         print("\n--- Instantly.ai Response ---")
#         print(json.dumps(response_data, indent=2))
#         print("--- End of Response ---")
#
#     except ValueError as e: # Catch API key configuration error from __init__ if raised
#         print(f"Configuration Error: {e}")
#     except HTTPException as e:
#         print(f"HTTP Error: {e.status_code} - {e.detail}")
#     except Exception as e:
#         print(f"Generic Error: {str(e)}")
#     finally:
#         if 'service' in locals() and hasattr(service, 'close_client'):
#             await service.close_client()

# if __name__ == "__main__":
#     import asyncio
#     # To run this example:
#     # 1. Ensure INSTANTLY_API_KEY is set in your environment or .env file.
#     # 2. Ensure app.core.config can be imported (e.g., by adjusting PYTHONPATH or running as a module: python -m app.services.crm_integration_service)
#     # 3. Replace "YOUR_CAMPAIGN_ID_HERE" with an actual campaign ID.
#     asyncio.run(main())
