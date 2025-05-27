import httpx
from typing import List, Dict, Optional, Any
from app.core.config import settings # Assuming GOOGLE_API_KEY is in settings
from fastapi import HTTPException

class TechnicalSeoAnalyzerService:
    PAGESPEED_API_URL = "https://www.googleapis.com/pagespeedonline/v5/runPagespeed"

    def __init__(self, client: Optional[httpx.AsyncClient] = None):
        """
        Initializes the TechnicalSeoAnalyzerService.

        Args:
            client: An optional httpx.AsyncClient. If not provided, a new one is created.
        """
        self._client_passed_in = client is not None
        self.client = client if client else httpx.AsyncClient()
        self.google_api_key = settings.GOOGLE_API_KEY # Ensure this exists in your Settings

        if not self.google_api_key:
            # This warning is for development. In production, strict checks or
            # raising an error immediately might be preferred if the key is essential.
            print("Warning: Google API Key (GOOGLE_API_KEY) for PageSpeed Insights is not configured in settings.")
            # Depending on application requirements, you might raise an error here:
            # raise ValueError("GOOGLE_API_KEY must be set for TechnicalSeoAnalyzerService to operate.")

    def _get_nested_value(self, data: Dict, path: List[str], default: Any = None) -> Any:
        """
        Safely retrieves a nested value from a dictionary.
        """
        current = data
        for key in path:
            if isinstance(current, dict) and key in current:
                current = current[key]
            else:
                return default
        return current

    async def analyze_pagespeed(
        self, url_to_analyze: str, strategy: str = "desktop", timeout: int = 90 # PageSpeed can be slow
    ) -> Dict[str, Any]:
        """
        Analyzes a URL using Google PageSpeed Insights API.

        Args:
            url_to_analyze: The URL to analyze.
            strategy: Analysis strategy, "desktop" or "mobile".
            timeout: Request timeout in seconds.

        Returns:
            A dictionary containing extracted PageSpeed insights.

        Raises:
            HTTPException: If the Google API Key is not configured, or if there are
                           network issues, API errors, or unexpected response formats.
        """
        if not self.google_api_key:
            # This check is crucial if the service was allowed to instantiate without a key.
            raise HTTPException(
                status_code=500,
                detail="Google API Key for PageSpeed Insights is not configured."
            )

        # API expects strategy in uppercase.
        # Categories help focus the audit. PERFORMANCE is key for CWV.
        # PWA category can sometimes provide hints on mobile usability aspects.
        params = {
            "url": url_to_analyze,
            "key": self.google_api_key,
            "strategy": strategy.upper(),
            "category": ["PERFORMANCE", "PWA"] # Requesting PWA for potential mobile insights
        }

        # print(f"Requesting PageSpeed URL: {self.PAGESPEED_API_URL} for {url_to_analyze} with strategy {strategy}") # For debugging

        try:
            response = await self.client.get(self.PAGESPEED_API_URL, params=params, timeout=timeout)
            response.raise_for_status()  # Raises HTTPStatusError for 4xx/5xx responses
            
            data = response.json()

            # Helper to extract Lighthouse audit metric details (value and display string)
            def get_lighthouse_metric_details(audit_key):
                value = self._get_nested_value(data, ['lighthouseResult', 'audits', audit_key, 'numericValue'])
                display = self._get_nested_value(data, ['lighthouseResult', 'audits', audit_key, 'displayValue'])
                return {"value": value, "display": display} if value is not None else None

            # Overall Lighthouse Performance Score
            performance_score_raw = self._get_nested_value(data, ['lighthouseResult', 'categories', 'performance', 'score'])
            performance_score = int(performance_score_raw * 100) if performance_score_raw is not None else None

            # Lighthouse Metrics (Lab Data)
            lcp_lighthouse = get_lighthouse_metric_details('largest-contentful-paint')
            cls_lighthouse = get_lighthouse_metric_details('cumulative-layout-shift')
            tbt_lighthouse = get_lighthouse_metric_details('total-blocking-time') # Total Blocking Time

            # CrUX Metrics (Field Data, if available)
            # Note: CrUX values are typically percentiles (e.g., p75)
            fid_crux_value = self._get_nested_value(data, ['loadingExperience', 'metrics', 'FIRST_INPUT_DELAY_MS', 'percentile'])
            fid_crux_category = self._get_nested_value(data, ['loadingExperience', 'metrics', 'FIRST_INPUT_DELAY_MS', 'category'])
            
            lcp_crux_value = self._get_nested_value(data, ['loadingExperience', 'metrics', 'LARGEST_CONTENTFUL_PAINT_MS', 'percentile'])
            lcp_crux_category = self._get_nested_value(data, ['loadingExperience', 'metrics', 'LARGEST_CONTENTFUL_PAINT_MS', 'category'])

            cls_crux_value = self._get_nested_value(data, ['loadingExperience', 'metrics', 'CUMULATIVE_LAYOUT_SHIFT_SCORE', 'percentile']) # Note: CLS score is x100
            cls_crux_category = self._get_nested_value(data, ['loadingExperience', 'metrics', 'CUMULATIVE_LAYOUT_SHIFT_SCORE', 'category'])
            
            # Approximate Mobile Friendliness score from PWA category (if strategy is mobile)
            # This is an indirect measure. For a definitive test, Google's Mobile-Friendly Test API is better.
            mobile_friendliness_score_raw = None
            if strategy.lower() == "mobile":
                 mobile_friendliness_score_raw = self._get_nested_value(data, ['lighthouseResult', 'categories', 'pwa', 'score'])
            mobile_friendliness_score = int(mobile_friendliness_score_raw * 100) if mobile_friendliness_score_raw is not None else None


            results = {
                "strategy": strategy,
                "overall_performance_score": performance_score,
                "lighthouse_metrics": {
                    "lcp": lcp_lighthouse,
                    "cls": cls_lighthouse,
                    "tbt": tbt_lighthouse,
                },
                "crux_metrics": { # Chrome User Experience Report data (field data)
                    "fid": {"percentile_value": fid_crux_value, "category": fid_crux_category} if fid_crux_value is not None else None,
                    "lcp": {"percentile_value": lcp_crux_value, "category": lcp_crux_category} if lcp_crux_value is not None else None,
                    "cls": {"percentile_value": cls_crux_value / 100 if cls_crux_value is not None else None, "category": cls_crux_category} if cls_crux_value is not None else None, # Convert score to standard CLS value
                },
                "mobile_friendliness_score": mobile_friendliness_score, # Approximation
                "raw_response_summary": { # Optional: a snippet of raw data for debugging/further use
                    "requestedUrl": data.get('id'), # 'id' usually holds the requested URL
                    "finalUrl": self._get_nested_value(data, ['lighthouseResult', 'finalUrl']),
                    "lighthouseVersion": self._get_nested_value(data, ['lighthouseResult', 'lighthouseVersion']),
                    "fetchTime": self._get_nested_value(data, ['lighthouseResult', 'fetchTime'])
                }
            }
            return results

        except httpx.HTTPStatusError as e:
            error_detail = f"PageSpeed API request failed for {url_to_analyze} ({strategy}): {e.response.status_code} - {e.response.text[:250]}"
            # print(f"PageSpeed HTTPStatusError: {error_detail}") # Or use proper logging
            raise HTTPException(status_code=e.response.status_code, detail=error_detail) from e
        except httpx.RequestError as e: # Covers network errors, timeouts if not caught by HTTPStatusError
            error_detail = f"Network error connecting to PageSpeed API for {url_to_analyze} ({strategy}): {str(e)}"
            # print(f"PageSpeed RequestError: {error_detail}") # Or use proper logging
            raise HTTPException(status_code=503, detail=error_detail) from e
        except Exception as e: # Catch-all for other errors like JSONDecodeError
            error_detail = f"An unexpected error occurred during PageSpeed analysis for {url_to_analyze} ({strategy}): {str(e)}"
            # print(f"PageSpeed Unexpected Error: {error_detail}") # Or use proper logging
            raise HTTPException(status_code=500, detail=error_detail) from e

    async def close_client(self):
        """
        Closes the httpx.AsyncClient if it was created by this service instance.
        """
        if hasattr(self, 'client') and self.client and not self._client_passed_in:
            # print("Closing internally managed HTTP client for TechnicalSeoAnalyzerService.")
            await self.client.aclose()

# Example Usage (conceptual)
# async def main():
#     # Ensure GOOGLE_API_KEY is set in your environment or .env for this to run
#     # and that app.core.config can be imported.
#     service = TechnicalSeoAnalyzerService()
#     try:
#         if service.google_api_key:
#             url_to_test = "https://www.example.com"
#             print(f"Analyzing {url_to_test} for Desktop...")
#             desktop_results = await service.analyze_pagespeed(url_to_test, strategy="desktop")
#             print(desktop_results)
#
#             print(f"\nAnalyzing {url_to_test} for Mobile...")
#             mobile_results = await service.analyze_pagespeed(url_to_test, strategy="mobile")
#             print(mobile_results)
#         else:
#             print("Skipping PageSpeed analysis: GOOGLE_API_KEY not set.")
#     except HTTPException as e:
#         print(f"HTTP Error: {e.status_code} - {e.detail}")
#     except Exception as e:
#         print(f"Generic Error: {str(e)}")
#     finally:
#         await service.close_client()

# if __name__ == "__main__":
#     import asyncio
#     # To run this example:
#     # 1. Make sure app.core.config can be imported (adjust PYTHONPATH or run as module: python -m app.services.technical_seo_analyzer_service)
#     # 2. Set the GOOGLE_API_KEY environment variable.
#     asyncio.run(main())
