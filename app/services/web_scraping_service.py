import httpx
from typing import Optional, List, Any # Added Any for broader type hints if needed
from bs4 import BeautifulSoup
from fastapi import HTTPException # For error examples
from urllib.parse import urljoin # For resolving relative URLs if needed (e.g., for link extraction)

class WebScrapingService:
    DEFAULT_USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/98.0.4758.102 Safari/537.36"

    def __init__(self, client: Optional[httpx.AsyncClient] = None, user_agent: Optional[str] = None):
        """
        Initializes the WebScrapingService.

        Args:
            client: An optional httpx.AsyncClient. If not provided, a new one is created.
            user_agent: An optional custom user-agent string.
        """
        self._client_passed_in = client is not None
        self.client = client if client else httpx.AsyncClient()
        self.user_agent = user_agent if user_agent else self.DEFAULT_USER_AGENT

    async def fetch_html(self, url: str, timeout: int = 20) -> str:
        """
        Fetches HTML content from a given URL.

        Args:
            url: The URL to fetch HTML from.
            timeout: Request timeout in seconds.

        Returns:
            The HTML content as a string.

        Raises:
            HTTPException: If the content type is not HTML, or if there are
                           network issues or HTTP errors.
        """
        headers = {"User-Agent": self.user_agent}
        try:
            # print(f"Fetching URL: {url} with User-Agent: {self.user_agent}") # Debug
            response = await self.client.get(url, headers=headers, timeout=timeout, follow_redirects=True)
            response.raise_for_status()  # Raises HTTPStatusError for 4xx/5xx responses

            content_type = response.headers.get("content-type", "").lower()
            if "text/html" not in content_type:
                # Log the unexpected content type for debugging
                error_detail = f"Expected HTML content from {url}, but got content type: {content_type}. Response preview: {response.text[:200]}"
                # print(error_detail) # Or use proper logging
                raise HTTPException(
                    status_code=400, # Bad Request or 415 Unsupported Media Type
                    detail=error_detail
                )
            return response.text
        except httpx.HTTPStatusError as e:
            error_detail = f"HTTP error {e.response.status_code} while fetching {url}. Response: {e.response.text[:200]}"
            # print(f"WebScrapingService HTTPStatusError: {error_detail}") # Or use proper logging
            raise HTTPException(
                status_code=e.response.status_code,
                detail=error_detail
            ) from e
        except httpx.RequestError as e: # Covers network errors, timeouts if not caught by HTTPStatusError
            error_detail = f"Network error while fetching {url}: {str(e)}"
            # print(f"WebScrapingService RequestError: {error_detail}") # Or use proper logging
            raise HTTPException(
                status_code=503, # Service Unavailable or a more specific client error
                detail=error_detail
            ) from e
        except Exception as e: # Catch-all for other unexpected errors
            error_detail = f"An unexpected error occurred while fetching HTML from {url}: {str(e)}"
            # print(f"WebScrapingService Unexpected Error: {error_detail}") # Or use proper logging
            raise HTTPException(
                status_code=500,
                detail=error_detail
            ) from e

    def convert_html_to_text(
        self, html_content: str, base_url: Optional[str] = None, uppercase_headings: bool = True
    ) -> str:
        """
        Converts HTML content to a cleaner plain text representation.

        Args:
            html_content: The HTML content string.
            base_url: Optional base URL for resolving relative links (not used in current text extraction).
            uppercase_headings: If True, converts H1-H6 tag content to uppercase.

        Returns:
            A string containing the extracted and cleaned text.
        """
        soup = BeautifulSoup(html_content, 'lxml') # 'lxml' is generally faster and more robust

        # Remove script, style, and other non-visible or irrelevant elements
        for element in soup(["script", "style", "head", "meta", "link", "noscript", "iframe", "svg", "path", "nav", "footer", "aside"]):
            element.decompose()

        text_parts = []
        
        # Iterate over all relevant tags to extract text and manage newlines
        # Using a broader selection and then filtering can be effective.
        # The goal is to simulate how a browser renders text flow.
        for element in soup.find_all(True): # Iterate over all tags
            tag_name = element.name

            if tag_name == 'br':
                text_parts.append('\n')
            # Block-level elements that typically introduce a line break before/after
            elif tag_name in ['p', 'div', 'li', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 
                              'article', 'section', 'header', 'main', 'figure', 'figcaption',
                              'tr', 'th', 'td', 'dt', 'dd', 'blockquote', 'address', 'pre', 'form']:
                
                # Extract text using .stripped_strings to get cleaner segments
                element_text_segments = [s for s in element.stripped_strings]
                
                if not element_text_segments: # Skip if element has no actual text content
                    # If it's a block element, it might still warrant a newline if it's empty but structural
                    # However, for simplicity, we'll only add newlines if there's text or it's a heading.
                    if tag_name in ['h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'p', 'div'] and text_parts and text_parts[-1] != '\n':
                         text_parts.append('\n') # Ensure a break after previous content if this block is empty
                    continue

                current_text = " ".join(element_text_segments)

                if tag_name in ['h1', 'h2', 'h3', 'h4', 'h5', 'h6'] and uppercase_headings:
                    current_text = current_text.upper()
                
                # Prepend a newline if the last part wasn't already a newline (to separate blocks)
                if text_parts and text_parts[-1] != '\n' and text_parts[-1].strip() != '':
                    text_parts.append('\n')
                
                text_parts.append(current_text)
                text_parts.append('\n') # Add newline after the block's content
            
            # Inline elements are typically handled by their parent block elements' .stripped_strings
            # Additional specific handling for inline elements like 'a' (links) could be added here if needed
            # For example, to append the URL:
            # elif tag_name == 'a' and base_url:
            #     href = element.get('href')
            #     link_text = element.get_text(separator=' ', strip=True)
            #     if href and link_text:
            #         full_url = urljoin(base_url, href)
            #         text_parts.append(f"{link_text} [{full_url}]")
            #     elif link_text:
            #         text_parts.append(link_text)


        # Join parts and then clean up excessive newlines and whitespace
        raw_text = "".join(text_parts)
        
        # Normalize newlines: split by newline, strip each line, then join non-empty lines
        lines = [line.strip() for line in raw_text.split('\n')]
        cleaned_lines = [line for line in lines if line] # Remove empty lines that resulted from stripping
        
        final_text = "\n".join(cleaned_lines)
        
        # Further cleanup: reduce multiple consecutive newlines to a maximum of two
        import re
        final_text = re.sub(r'\n{3,}', '\n\n', final_text)
        
        return final_text.strip() # Final strip to remove leading/trailing newlines from the whole text

    async def close_client(self):
        """
        Closes the httpx.AsyncClient if it was created by this service instance.
        """
        if hasattr(self, 'client') and self.client and not self._client_passed_in:
            # print("Closing internally managed HTTP client for WebScrapingService.")
            await self.client.aclose()

# Example Usage (conceptual)
# async def main():
#     service = WebScrapingService()
#     try:
#         # Test with a known URL
#         test_url = "https://www.google.com" # Replace with a more complex HTML page for better testing
#         print(f"Fetching HTML from {test_url}...")
#         html_content = await service.fetch_html(test_url)
#         print(f"Fetched HTML content (first 500 chars): {html_content[:500]}")
#
#         print("\nConverting HTML to text...")
#         text_content = service.convert_html_to_text(html_content, base_url=test_url)
#         print("\n--- Extracted Text ---")
#         print(text_content)
#         print("--- End of Text ---")
#
#     except HTTPException as e:
#         print(f"HTTP Error: {e.status_code} - {e.detail}")
#     except Exception as e:
#         print(f"Generic Error: {str(e)}")
#     finally:
#         await service.close_client()

# if __name__ == "__main__":
#     import asyncio
#     # To run this example:
#     # Make sure httpx, beautifulsoup4, lxml are installed.
#     # Run as a module if path issues: python -m app.services.web_scraping_service
#     asyncio.run(main())
