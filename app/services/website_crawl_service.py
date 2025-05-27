import httpx
from typing import Optional, List, Dict, Any, Set
from bs4 import BeautifulSoup
from urllib.robotparser import RobotFileParser
from urllib.parse import urljoin, urlparse
from fastapi import HTTPException # For error handling examples

class WebsiteCrawlService:
    DEFAULT_USER_AGENT = "Mozilla/5.0 (compatible; SEOAuditBot/1.0; +http://www.example.com/bot.html)"

    def __init__(self, client: Optional[httpx.AsyncClient] = None, user_agent: Optional[str] = None):
        """
        Initializes the WebsiteCrawlService.

        Args:
            client: An optional httpx.AsyncClient. If not provided, a new one is created.
            user_agent: An optional custom user-agent string.
        """
        self._client_passed_in = client is not None
        self.client = client if client else httpx.AsyncClient()
        self.user_agent = user_agent if user_agent else self.DEFAULT_USER_AGENT

    async def get_robots_txt_content(self, site_url: str, timeout: int = 10) -> Optional[str]:
        """
        Fetches the content of robots.txt for a given site URL.

        Args:
            site_url: The base URL of the site (e.g., "https://www.example.com").
            timeout: Request timeout in seconds.

        Returns:
            The content of robots.txt as a string, or None if not found (404).

        Raises:
            HTTPException: For HTTP errors other than 404.
        """
        # Ensure site_url has a scheme for urljoin to work correctly
        parsed_site_url = urlparse(site_url)
        if not parsed_site_url.scheme:
            site_url = "http://" + site_url # Default to http, or decide based on needs
        
        robots_url = urljoin(site_url, "robots.txt")
        headers = {"User-Agent": self.user_agent}
        
        try:
            # print(f"Fetching robots.txt from: {robots_url}") # Debug
            response = await self.client.get(robots_url, headers=headers, timeout=timeout, follow_redirects=True)
            
            if response.status_code == 404:
                # print(f"robots.txt not found at {robots_url}") # Debug
                return None
            
            response.raise_for_status() # Raises HTTPStatusError for other 4xx/5xx responses
            return response.text
        except httpx.HTTPStatusError as e:
            # Log the error
            # print(f"HTTP error {e.response.status_code} fetching robots.txt from {robots_url}: {e.response.text[:200]}")
            raise HTTPException(
                status_code=e.response.status_code,
                detail=f"Error fetching robots.txt from {robots_url}: {e.response.status_code}"
            ) from e
        except httpx.RequestError as e:
            # Log the error
            # print(f"Network error fetching robots.txt from {robots_url}: {str(e)}")
            raise HTTPException(
                status_code=503, # Service Unavailable or a more specific client error
                detail=f"Network error fetching robots.txt from {robots_url}: {str(e)}"
            ) from e

    def parse_robots_txt(self, robots_txt_content: str, site_url: str) -> Dict[str, Any]:
        """
        Parses the content of a robots.txt file.

        Args:
            robots_txt_content: The string content of the robots.txt file.
            site_url: The base URL of the site, used for context by RobotFileParser.

        Returns:
            A dictionary containing extracted sitemap URLs and basic crawl permissions.
        """
        rfp = RobotFileParser()
        # set_url is important for context if robots.txt uses relative paths for sitemaps (though rare)
        # or if other methods of RobotFileParser that depend on the base URL are used.
        rfp.set_url(urljoin(site_url, 'robots.txt'))
        
        # The parse method expects a list of lines.
        rfp.parse(robots_txt_content.splitlines())
        
        sitemap_list_from_parser = rfp.sitemaps()
        # Ensure sitemap_list is always a list, even if None is returned by rfp.sitemaps()
        sitemap_list = list(sitemap_list_from_parser) if sitemap_list_from_parser is not None else []
        
        # Check permission for the root path as an example
        can_fetch_root = rfp.can_fetch(self.user_agent, "/")
        
        # Get crawl delay for the user agent
        crawl_delay = rfp.crawl_delay(self.user_agent)

        # print(f"Parsed robots.txt for {site_url}: Sitemaps: {sitemap_list}, CanFetchRoot: {can_fetch_root}, CrawlDelay: {crawl_delay}") # Debug

        return {
            "sitemaps": sitemap_list,
            "can_fetch_root_for_default_agent": can_fetch_root,
            "crawl_delay_for_default_agent": crawl_delay,
            # "raw_rules": rfp.entries # Could be large, include if detailed rule inspection is needed
        }

    async def _fetch_sitemap_content(self, sitemap_url: str, timeout: int = 20) -> Optional[str]:
        """
        Helper function to fetch the content of a single sitemap URL.

        Args:
            sitemap_url: The URL of the sitemap (XML or text).
            timeout: Request timeout in seconds.

        Returns:
            The sitemap content as a string, or None if an error occurs or content is not XML/text.
        """
        headers = {"User-Agent": self.user_agent}
        try:
            # print(f"Fetching sitemap content from: {sitemap_url}") # Debug
            response = await self.client.get(sitemap_url, headers=headers, timeout=timeout, follow_redirects=True)
            
            if response.status_code == 404:
                # print(f"Sitemap not found (404) at {sitemap_url}") # Debug
                return None
            
            response.raise_for_status() # For other errors

            content_type = response.headers.get("content-type", "").lower()
            # Check for XML or plain text content types, common for sitemaps
            if not ("xml" in content_type or "text/plain" in content_type or "application/octet-stream" in content_type):
                # print(f"Warning: Unexpected content type '{content_type}' for sitemap at {sitemap_url}. Skipping.") # Debug
                return None # Or raise an error if strict type checking is needed

            return response.text
        except httpx.HTTPStatusError as e:
            # print(f"HTTP error {e.response.status_code} fetching sitemap {sitemap_url}. Skipping. Error: {e.response.text[:100]}") # Debug
            return None
        except httpx.RequestError as e:
            # print(f"Network error fetching sitemap {sitemap_url}. Skipping. Error: {str(e)}") # Debug
            return None
        except Exception as e:
            # print(f"Unexpected error fetching sitemap {sitemap_url}. Skipping. Error: {str(e)}") # Debug
            return None


    def _parse_sitemap_xml(self, sitemap_content: str, sitemap_url: str) -> Dict[str, List[str]]:
        """
        Helper function to parse the XML content of a single sitemap.
        Differentiates between sitemap indexes and URL sets.

        Args:
            sitemap_content: The XML string content of the sitemap.
            sitemap_url: The URL from which the sitemap was fetched (for logging/context).

        Returns:
            A dictionary with "sitemap_urls" (for child sitemaps from an index)
            and "page_urls" (for actual page URLs from a urlset).
        """
        # Using 'xml' parser for BeautifulSoup is crucial for XML files.
        # 'lxml-xml' is an alternative if lxml is installed and preferred.
        soup = BeautifulSoup(sitemap_content, 'xml')
        
        sitemap_urls: List[str] = []
        page_urls: List[str] = []

        if soup.find('sitemapindex'):
            # This is a sitemap index file, extract URLs of other sitemaps
            for sitemap_tag in soup.find_all('sitemap'):
                loc_tag = sitemap_tag.find('loc')
                if loc_tag and loc_tag.string:
                    sitemap_urls.append(loc_tag.string.strip())
            # print(f"Parsed sitemap index {sitemap_url}: Found {len(sitemap_urls)} child sitemaps.") # Debug
        elif soup.find('urlset'):
            # This is a URL sitemap file, extract page URLs
            for url_tag in soup.find_all('url'):
                loc_tag = url_tag.find('loc')
                if loc_tag and loc_tag.string:
                    page_urls.append(loc_tag.string.strip())
            # print(f"Parsed URL sitemap {sitemap_url}: Found {len(page_urls)} page URLs.") # Debug
        else:
            # Handle plain text sitemaps (one URL per line)
            # This is a simplified check. A more robust check might look for XML declarations
            # or specific tags before deciding it's plain text.
            if "<?xml" not in sitemap_content[:100] and "<html" not in sitemap_content[:200].lower():
                # print(f"Sitemap at {sitemap_url} does not appear to be XML. Attempting to parse as plain text.") # Debug
                possible_urls = [line.strip() for line in sitemap_content.splitlines() if line.strip().startswith(('http://', 'https://'))]
                if possible_urls:
                    # Check if these look like sitemap index URLs or page URLs
                    # For simplicity, assume they are page URLs if not clearly XML.
                    # A more advanced check might try to fetch one to see if it's an XML sitemap.
                    page_urls.extend(possible_urls)
                    # print(f"Parsed text sitemap {sitemap_url}: Found {len(page_urls)} potential page URLs.") # Debug
                else:
                    # print(f"Warning: Unknown or empty sitemap format at {sitemap_url}. Content preview: {sitemap_content[:200]}") # Debug
                    pass # No standard XML structure and no parsable plain text URLs
            else:
                # print(f"Warning: Sitemap at {sitemap_url} is XML but not a recognized sitemapindex or urlset. Content preview: {sitemap_content[:200]}") # Debug
                pass


        return {"sitemap_urls": sitemap_urls, "page_urls": page_urls}

    async def get_sitemap_urls_from_website(
        self, site_url: str, robots_txt_info: Optional[Dict[str, Any]] = None
    ) -> List[str]:
        """
        Main method to get all unique page URLs from a website's sitemaps.
        Processes sitemap indexes recursively.

        Args:
            site_url: The base URL of the site.
            robots_txt_info: Optional pre-fetched and parsed robots.txt data.

        Returns:
            A list of unique page URLs found in the sitemaps.
        """
        all_page_urls: Set[str] = set()
        sitemaps_to_process_queue: List[str] = [] # Queue for URLs of sitemaps to fetch and parse

        if robots_txt_info and robots_txt_info.get("sitemaps"):
            sitemaps_to_process_queue.extend(robots_txt_info["sitemaps"])
        
        if not sitemaps_to_process_queue:
            # If no sitemaps found in robots.txt, try the common /sitemap.xml location
            parsed_site_url = urlparse(site_url)
            if not parsed_site_url.scheme: # Ensure scheme for urljoin
                site_url = "http://" + site_url 
            common_sitemap_url = urljoin(site_url, "sitemap.xml")
            # print(f"No sitemaps in robots.txt, trying common location: {common_sitemap_url}") # Debug
            sitemaps_to_process_queue.append(common_sitemap_url)

        processed_sitemap_urls: Set[str] = set() # To avoid fetching/processing the same sitemap URL multiple times

        while sitemaps_to_process_queue:
            current_sitemap_url = sitemaps_to_process_queue.pop(0) # FIFO queue

            if current_sitemap_url in processed_sitemap_urls:
                # print(f"Skipping already processed sitemap: {current_sitemap_url}") # Debug
                continue
            processed_sitemap_urls.add(current_sitemap_url)

            # print(f"Processing sitemap URL: {current_sitemap_url}") # Debug
            sitemap_content = await self._fetch_sitemap_content(current_sitemap_url)
            
            if sitemap_content:
                parsed_data = self._parse_sitemap_xml(sitemap_content, current_sitemap_url)
                
                for page_url in parsed_data.get("page_urls", []):
                    all_page_urls.add(page_url)
                
                for child_sitemap_url in parsed_data.get("sitemap_urls", []):
                    if child_sitemap_url not in processed_sitemap_urls and child_sitemap_url not in sitemaps_to_process_queue:
                        sitemaps_to_process_queue.append(child_sitemap_url)
            # else:
                # print(f"No content fetched or parseable for sitemap: {current_sitemap_url}") # Debug
        
        # print(f"Finished sitemap processing for {site_url}. Found {len(all_page_urls)} unique page URLs.") # Debug
        return list(all_page_urls)

    async def close_client(self):
        """
        Closes the httpx.AsyncClient if it was created by this service instance.
        """
        if hasattr(self, 'client') and self.client and not self._client_passed_in:
            # print("Closing internally managed HTTP client for WebsiteCrawlService.")
            await self.client.aclose()

    # --- Conceptual comments for a broader crawl_site method ---
    # async def crawl_site(
    #     self,
    #     start_url: str,
    #     max_depth: int = 2,
    #     max_pages: int = 100,
    #     respect_robots: bool = True,
    #     include_sitemap_urls: bool = True
    # ) -> Dict[str, Any]:
    #     """
    #     Performs a limited crawl of a website starting from start_url.
    #
    #     Args:
    #         start_url: The URL to begin crawling from.
    #         max_depth: Maximum depth of links to follow from the start_url.
    #         max_pages: Maximum number of pages to fetch and analyze.
    #         respect_robots: If True, respects robots.txt rules.
    #         include_sitemap_urls: If True, includes URLs from sitemaps in the crawl scope.
    #
    #     Returns:
    #         A dictionary containing crawl data, e.g.,
    #         {
    #             "crawled_pages": [
    #                 {"url": "...", "status_code": 200, "title": "...", "links_internal": [], ...},
    #                 ...
    #             ],
    #             "robots_info": {...},
    #             "sitemap_urls_found": [...],
    #             "errors": [...]
    #         }
    #     """
    #     # 1. Initialize: robots_parser, queue for URLs to crawl, set for visited URLs.
    #     # 2. Fetch and parse robots.txt if respect_robots is True.
    #     # 3. Optionally, fetch and parse sitemaps to seed the crawl queue if include_sitemap_urls is True.
    #     # 4. Start BFS/DFS crawl from start_url:
    #     #    - For each URL:
    #     #        - Check robots.txt permission if respect_robots.
    #     #        - Fetch page content (e.g., using WebScrapingService.fetch_html).
    #     #        - Store page data (URL, status, title, meta desc, headings, etc.).
    #     #        - Parse HTML to find new internal links (e.g., using WebScrapingService or BeautifulSoup directly).
    #     #        - Add valid, new, within-depth links to the queue.
    #     #    - Respect max_depth and max_pages.
    #     # 5. Handle errors gracefully (network issues, non-HTML content).
    #     # 6. Return structured crawl results.
    #     pass

# Example Usage (conceptual for get_sitemap_urls_from_website)
# async def main():
#     service = WebsiteCrawlService()
#     try:
#         # Test with a known website that has sitemaps
#         # site_to_test = "https://www.python.org" # Has robots.txt, but sitemap might be harder to find directly
#         site_to_test = "https://fastapi.tiangolo.com" # Example with sitemap
#
#         print(f"Fetching robots.txt for {site_to_test}...")
#         robots_content = await service.get_robots_txt_content(site_to_test)
#         robots_info = None
#         if robots_content:
#             print("Robots.txt found. Parsing...")
#             robots_info = service.parse_robots_txt(robots_content, site_to_test)
#             print(f"Robots info: {robots_info}")
#         else:
#             print("No robots.txt found or error fetching.")
#
#         print(f"\nGetting sitemap URLs for {site_to_test}...")
#         sitemap_page_urls = await service.get_sitemap_urls_from_website(site_to_test, robots_txt_info=robots_info)
#         print(f"\nFound {len(sitemap_page_urls)} page URLs from sitemaps:")
#         # for i, page_url in enumerate(sitemap_page_urls):
#         #     if i < 20: # Print first 20
#         #         print(page_url)
#         #     elif i == 20:
#         #         print("...and more.")
#         #         break
#         if not sitemap_page_urls:
#             print("No page URLs found in sitemaps.")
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
#     # Make sure httpx, beautifulsoup4 are installed.
#     # Run as a module if path issues: python -m app.services.website_crawl_service
#     asyncio.run(main())
