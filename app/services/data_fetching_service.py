import httpx
from typing import List, Dict, Optional, Any
from app.core.config import settings
from fastapi import HTTPException # For error handling example

class DataFetchingService:
    """
    A service responsible for fetching data from external sources, initially Apify.
    """
    BASE_APIFY_API_URL = "https://api.apify.com/v2"

    def __init__(self, client: Optional[httpx.AsyncClient] = None):
        """
        Initializes the DataFetchingService.

        Args:
            client: An optional httpx.AsyncClient. If not provided, a new one is created.
        """
        self._client_passed_in = client is not None
        self.client = client if client else httpx.AsyncClient()
        self.apify_api_token = settings.APIFY_API_TOKEN

        if not self.apify_api_token:
            # This warning is for development. In production, strict checks or
            # raising an error immediately might be preferred if the token is essential.
            print("Warning: Apify API token (APIFY_API_TOKEN) is not configured in settings.")
            # Depending on application requirements, you might raise an error here:
            # raise ValueError("APIFY_API_TOKEN must be set for DataFetchingService to operate.")

    async def fetch_dataset_items_from_apify(
        self,
        dataset_id: str,
        limit: int = 100,
        offset: int = 0,
        clean: bool = True,
        timeout: int = 30, # Default timeout for the request in seconds
        fields: Optional[List[str]] = None, # Example of another Apify parameter
        unwind: Optional[str] = None        # Example of another Apify parameter
    ) -> List[Dict[str, Any]]:
        """
        Fetches items from a specified Apify dataset.

        Args:
            dataset_id: The ID of the Apify dataset.
            limit: Number of items to retrieve.
            offset: Number of items to skip from the beginning.
            clean: If true, returns clean items (no Apify metadata fields).
            timeout: Request timeout in seconds.
            fields: Optional list of fields to include in the results.
            unwind: Optional field name to unwind (if it's an array).

        Returns:
            A list of dictionaries, where each dictionary represents an item from the dataset.

        Raises:
            HTTPException: If the Apify API token is not configured, or if there are
                           network issues, API errors, or unexpected response formats.
        """
        if not self.apify_api_token:
            # This check is crucial if the service was allowed to instantiate without a token.
            raise HTTPException(
                status_code=500,
                detail="Apify API token is not configured. Cannot fetch from Apify."
            )

        url = f"{self.BASE_APIFY_API_URL}/datasets/{dataset_id}/items"
        params = {
            "token": self.apify_api_token,
            "limit": str(limit),
            "offset": str(offset),
            "format": "json", # Apify typically defaults to JSON but explicit is good
            "clean": "1" if clean else "0",
        }
        # Add optional parameters if provided
        if fields:
            params["fields"] = ",".join(fields)
        if unwind:
            params["unwind"] = unwind
        
        # print(f"Requesting Apify URL: {url} with params: {params}") # For debugging

        try:
            response = await self.client.get(url, params=params, timeout=timeout)
            response.raise_for_status()  # Raises HTTPStatusError for 4xx/5xx responses

            content_type = response.headers.get("content-type", "")
            if "application/json" not in content_type:
                # Log the unexpected content type for debugging
                error_detail = f"Apify returned non-JSON content type: {content_type}. Response preview: {response.text[:200]}"
                # print(error_detail) # Or use proper logging
                raise HTTPException(status_code=502, detail="Unexpected response format from Apify: Not JSON.")

            data = response.json()

            # Apify's /items endpoint with format=json usually returns a list directly.
            if isinstance(data, list):
                return data
            else:
                # Log the unexpected structure for debugging
                error_detail = f"Unexpected JSON structure from Apify. Expected a list, got {type(data).__name__}. Data preview: {str(data)[:200]}"
                # print(error_detail) # Or use proper logging
                raise HTTPException(status_code=502, detail="Unexpected JSON structure from Apify.")

        except httpx.HTTPStatusError as e:
            # Handle specific HTTP status codes from Apify
            status_code = e.response.status_code
            if status_code == 401: # Unauthorized
                detail = "Authentication failed with Apify. Please check your APIFY_API_TOKEN."
            elif status_code == 403: # Forbidden (e.g. token valid but no access to resource)
                detail = "Access to the Apify resource is forbidden. Check token permissions or resource ID."
            elif status_code == 404: # Not Found
                detail = f"Dataset '{dataset_id}' not found on Apify."
            elif status_code >= 500: # Server errors on Apify's side
                detail = f"Apify server error ({status_code}). Please try again later."
            else: # Other 4xx errors
                detail = f"Apify API request failed with status {status_code}. Response: {e.response.text[:200]}"
            # print(f"Apify HTTPStatusError: {detail} - Full response: {e.response.text}") # Or use proper logging
            raise HTTPException(status_code=status_code, detail=detail) from e
        except httpx.TimeoutException as e:
            # print(f"Apify request timed out: {str(e)}") # Or use proper logging
            raise HTTPException(status_code=504, detail=f"Request to Apify timed out: {str(e)}") from e
        except httpx.RequestError as e:
            # General network errors (DNS failure, connection refused, etc.)
            # print(f"Apify request error: {str(e)}") # Or use proper logging
            raise HTTPException(status_code=503, detail=f"Network error connecting to Apify: {str(e)}") from e
        except Exception as e: # Catch-all for other errors like JSONDecodeError if content type was misleading
            # print(f"Unexpected error fetching from Apify: {str(e)}") # Or use proper logging
            raise HTTPException(status_code=500, detail=f"An unexpected error occurred: {str(e)}") from e

    async def close_client(self):
        """
        Closes the httpx.AsyncClient if it was created by this service instance.
        This should be called when the service is no longer needed, typically during
        application shutdown or if the service instance is managed per-request.
        """
        if hasattr(self, 'client') and self.client and not self._client_passed_in:
            # print("Closing internally managed HTTP client for DataFetchingService.")
            await self.client.aclose()

# Example Usage (conceptual, actual usage would be via dependency injection in FastAPI)
# async def main():
#     # Scenario 1: Service creates its own client
#     service1 = DataFetchingService()
#     try:
#         # Ensure APIFY_API_TOKEN is set in your environment or .env for this to run
#         if service1.apify_api_token:
#             # Replace 'your_dataset_id' with an actual dataset ID you have access to
#             items = await service1.fetch_dataset_items_from_apify(dataset_id="YOUR_DATASET_ID_HERE", limit=5)
#             print(f"Fetched {len(items)} items.")
#             for item in items:
#                 print(item)
#         else:
#             print("Skipping fetch: APIFY_API_TOKEN not set.")
#     except HTTPException as e:
#         print(f"HTTP Error: {e.status_code} - {e.detail}")
#     except Exception as e:
#         print(f"Generic Error: {str(e)}")
#     finally:
#         await service1.close_client()

#     # Scenario 2: Client is passed to the service
#     async with httpx.AsyncClient() as client:
#         service2 = DataFetchingService(client=client)
#         try:
#             if service2.apify_api_token:
#                 items = await service2.fetch_dataset_items_from_apify(dataset_id="YOUR_DATASET_ID_HERE", limit=2)
#                 print(f"Fetched {len(items)} items (service2).")
#         except HTTPException as e:
#             print(f"HTTP Error (service2): {e.status_code} - {e.detail}")
#         # No need to call service2.close_client() as the client lifecycle is managed externally

# if __name__ == "__main__":
#     import asyncio
#     # To run this example:
#     # 1. Make sure app.core.config can be imported (you might need to adjust PYTHONPATH or run as a module)
#     #    Example: python -m app.services.data_fetching_service
#     # 2. Set the APIFY_API_TOKEN environment variable.
#     # 3. Replace "YOUR_DATASET_ID_HERE" with an actual dataset ID.
#     asyncio.run(main())
