import openai
from typing import List, Dict, Optional, Any
from app.core.config import settings
import json # For serializing data for prompts
import re # For parsing recommendations

class AiSeoReportEnhancerService:
    def __init__(self):
        if not settings.OPENAI_API_KEY:
            raise ValueError("OpenAI API key (OPENAI_API_KEY) is not configured in settings.")
        self.client = openai.AsyncOpenAI(api_key=settings.OPENAI_API_KEY)

    async def _call_openai_for_text_generation(
        self,
        prompt_messages: List[Dict[str, str]],
        model_name: str,
        max_tokens: int,
        temperature: float
    ) -> str:
        """
        Helper to make the actual OpenAI call for text generation.
        Handles API errors and returns the text content.
        """
        try:
            completion = await self.client.chat.completions.create(
                model=model_name,
                messages=prompt_messages,
                temperature=temperature,
                max_tokens=max_tokens,
            )
            response_content = completion.choices[0].message.content
            return response_content.strip() if response_content else ""
        except openai.APIStatusError as e:
            # print(f"OpenAI APIStatusError: {e.status_code} - {e.message}") # Debug log
            # Consider re-raising as a specific application exception or HTTPException
            raise Exception(f"OpenAI API error (status {e.status_code}): {e.message}") from e
        except openai.APIError as e:
            # print(f"OpenAI APIError: {str(e)}") # Debug log
            raise Exception(f"OpenAI API error: {str(e)}") from e

    async def _generate_insights_for_section(
        self,
        section_name: str,
        section_data: Dict[str, Any],
        model_name: str = "gpt-4-turbo-preview", # Or "gpt-3.5-turbo-1106" as specified
        max_tokens_summary: int = 300, # For the summary part
        max_tokens_recs: int = 500,    # For the recommendations part
        temperature: float = 0.7
    ) -> Dict[str, Any]:
        """
        Generates a summary and actionable recommendations for a specific SEO audit section.
        """
        # Construct prompt for OpenAI
        # Using json.dumps with ensure_ascii=False to handle non-ASCII characters gracefully in data
        # Limiting length of section_data string to prevent overly long prompts.
        section_data_str = json.dumps(section_data, indent=2, ensure_ascii=False)
        if len(section_data_str) > 3000: # Truncate if too long, adjust limit as needed
            section_data_str = section_data_str[:3000] + "\n... (data truncated)"

        system_message = "You are an expert SEO analyst. Your task is to provide clear, concise, and actionable insights based on the provided SEO data. Use markdown for recommendations."
        user_message = f"""
Regarding the section: '{section_name}'
The following data was found:
{section_data_str}

Please provide:
1. A concise summary of these findings (1-2 paragraphs). Use "SUMMARY:" as a prefix.
2. A bulleted list of the top 3-5 actionable recommendations based *only* on this data. Use "RECOMMENDATIONS:" as a prefix for the list. For each recommendation, briefly explain its importance. Ensure each recommendation starts with a markdown bullet (e.g., '- ' or '* ').
Focus on clarity and practical advice.
"""
        prompt_messages = [
            {"role": "system", "content": system_message},
            {"role": "user", "content": user_message}
        ]

        # Calculate total max_tokens needed for the combined response
        # (add some buffer for delimiters and general structure)
        total_max_tokens = max_tokens_summary + max_tokens_recs + 100 

        generated_text = await self._call_openai_for_text_generation(
            prompt_messages, model_name, total_max_tokens, temperature
        )

        # Parse the text response
        summary_text = "Could not parse summary from AI response."
        recommendations_list = ["Could not parse recommendations from AI response."]

        # Try to split based on "SUMMARY:" and "RECOMMENDATIONS:"
        summary_match = re.search(r"SUMMARY:(.*?)RECOMMENDATIONS:", generated_text, re.DOTALL | re.IGNORECASE)
        if summary_match:
            summary_text = summary_match.group(1).strip()
        
        recommendations_match = re.search(r"RECOMMENDATIONS:(.*)", generated_text, re.DOTALL | re.IGNORECASE)
        if recommendations_match:
            recommendations_section = recommendations_match.group(1).strip()
            # Split recommendations by markdown bullets or newlines followed by bullets
            # This regex looks for lines starting with '-' or '*' optionally followed by spaces.
            raw_recs = re.split(r'\n\s*[-*]\s+', recommendations_section)
            recommendations_list = [rec.strip() for rec in raw_recs if rec.strip()]
            if not recommendations_list and recommendations_section: # If split failed but section exists
                recommendations_list = [recommendations_section] # Use the whole section as one item

        return {"summary": summary_text, "recommendations": recommendations_list}

    async def _generate_executive_summary(
        self,
        overall_score: Optional[int],
        summary_counts: Dict[str, Any], # e.g. {"critical_issues": 5, "warnings": 10}
        key_findings_data: Dict[str, Any], # Pass selected key data points for summary
        model_name: str = "gpt-4-turbo-preview",
        max_tokens: int = 500,
        temperature: float = 0.75
    ) -> str:
        prompt_parts = []
        if overall_score is not None:
            prompt_parts.append(f"The website achieved an overall SEO score of {overall_score}/100.")
        if summary_counts:
            critical_issues = summary_counts.get('critical_issues', summary_counts.get('critical', 0)) # Allow for different key names
            warnings = summary_counts.get('warnings', summary_counts.get('warning', 0))
            passed_checks = summary_counts.get('passed_checks', summary_counts.get('passed', 0))
            prompt_parts.append(f"Key issue counts: Critical - {critical_issues}, Warnings - {warnings}, Passed - {passed_checks}.")
        
        prompt_parts.append("\nKey findings included:")
        for section, data in key_findings_data.items():
            if data: # Only include if data is not empty or None
                # Truncate individual data sections to keep the prompt manageable
                data_str = json.dumps(data, indent=2, ensure_ascii=False)[:300] + "..."
                prompt_parts.append(f"\n- Section: {section}\n  Data Highlights: {data_str}")
            else:
                prompt_parts.append(f"\n- Section: {section}\n  Data: Not available or not applicable.")


        prompt_parts.append("\nBased on the above, provide a concise executive summary (2-3 paragraphs) highlighting the most important areas of strength and weakness, and suggesting the overall priority for SEO improvement efforts. Be direct and focus on actionable insights.")
        
        system_message = "You are an expert SEO analyst. Your task is to write a concise and impactful executive summary for an SEO audit report based on the provided data."
        user_message = "\n".join(prompt_parts)

        messages = [{"role": "system", "content": system_message}, {"role": "user", "content": user_message}]
        # print(f"Executive Summary Prompt: {user_message}") # Debug
        summary_text = await self._call_openai_for_text_generation(messages, model_name, max_tokens, temperature)
        return summary_text # Already stripped in helper

    async def enhance_report_with_ai(
        self,
        aggregated_audit_data: Dict[str, Any] # This is the full JSON like SeoAuditResponse.results
    ) -> Dict[str, Any]:
        ai_enhancements: Dict[str, Any] = {}
        
        # Ensure aggregated_audit_data is not None and is a dict
        if not isinstance(aggregated_audit_data, dict):
            # print("Error: aggregated_audit_data is not a dictionary or is None.") # Debug
            return {"error": "Invalid aggregated_audit_data format."}

        # Executive Summary
        overall_score = aggregated_audit_data.get('overall_score')
        # The 'summary' key might hold counts like {"critical_issues": X, "warnings": Y}
        # This comes from the SeoAuditResponse schema, not directly from results container.
        # For this service, let's assume aggregated_audit_data is the top-level SeoAuditResponse model dict.
        summary_counts = aggregated_audit_data.get('summary', {}) 
        
        results_container = aggregated_audit_data.get('results', {})
        if not isinstance(results_container, dict):
            # print("Warning: 'results' container not found or not a dict in aggregated_audit_data.") # Debug
            results_container = {} # Ensure it's a dict to avoid errors in .get calls below

        key_findings_for_summary = {
            "Core Web Vitals": results_container.get('technical_seo', {}).get('core_web_vitals', {}),
            "Title Tag Status": results_container.get('on_page_seo', {}).get('title_tag', {}),
            "Meta Description Status": results_container.get('on_page_seo', {}).get('meta_description', {}),
            "Image SEO (Alt Text)": results_container.get('on_page_seo', {}).get('images', {}), # Assuming 'images' key from OnPageAnalyzer
            "Robots.txt Status": results_container.get('crawlability_indexability', {}).get('robots_txt', {}),
            "XML Sitemap Status": results_container.get('crawlability_indexability', {}).get('xml_sitemap', {}),
        }
        
        # Generate executive summary only if there's some data to base it on
        # Filter out empty key_findings for the prompt
        filtered_key_findings = {k: v for k, v in key_findings_for_summary.items() if v}

        if overall_score is not None or summary_counts or filtered_key_findings:
            ai_enhancements["executive_summary"] = await self._generate_executive_summary(
                overall_score, summary_counts, filtered_key_findings
            )
        else:
            ai_enhancements["executive_summary"] = "Not enough data to generate an executive summary."


        # Section-specific insights
        section_map = {
            "core_web_vitals_insights": (results_container.get('technical_seo', {}), 'core_web_vitals', "Core Web Vitals"),
            "mobile_friendliness_insights": (results_container.get('technical_seo', {}), 'mobile_friendliness', "Mobile Friendliness"),
            "https_security_insights": (results_container.get('technical_seo', {}), 'https_security', "HTTPS Security"),
            "title_tag_insights": (results_container.get('on_page_seo', {}), 'title_tag', "Title Tag Analysis"),
            "meta_description_insights": (results_container.get('on_page_seo', {}), 'meta_description', "Meta Description Analysis"),
            "headings_insights": (results_container.get('on_page_seo', {}), 'headings', "Headings Structure"),
            "content_basic_insights": (results_container.get('on_page_seo', {}), 'content_basic', "Basic Content Analysis (Word Count, Text/HTML Ratio)"),
            "image_seo_insights": (results_container.get('on_page_seo', {}), 'images', "Image SEO (Alt Attributes)"),
            "robots_txt_insights": (results_container.get('crawlability_indexability', {}), 'robots_txt', "Robots.txt Analysis"),
            "xml_sitemap_insights": (results_container.get('crawlability_indexability', {}), 'xml_sitemap', "XML Sitemap Analysis"),
        }

        for key_name, (section_parent, section_key, display_name) in section_map.items():
            if isinstance(section_parent, dict) and section_parent.get(section_key):
                section_data = section_parent[section_key]
                if section_data: # Ensure data is not empty
                    ai_enhancements[key_name] = await self._generate_insights_for_section(
                        display_name, section_data
                    )
                else:
                    ai_enhancements[key_name] = {"summary": "No data provided for this section.", "recommendations": []}
            else:
                 ai_enhancements[key_name] = {"summary": "Data for this section not found in audit.", "recommendations": []}


        return ai_enhancements

# Example Usage (conceptual)
# async def main():
#     # This requires OPENAI_API_KEY to be set in environment or .env file
#     # and app.core.config to be importable.
#     try:
#         service = AiSeoReportEnhancerService()
#         # Example aggregated_audit_data structure (simplified)
#         # This would typically come from the SeoAuditResponse.results part of your main audit process.
#         sample_audit_data = {
#             "overall_score": 75,
#             "summary": {"critical_issues": 2, "warnings": 5, "passed_checks": 50},
#             "results": {
#                 "technical_seo": {
#                     "core_web_vitals": {
#                         "lcp": {"value": 2.4, "unit": "s", "rating": "needs_improvement"},
#                         "cls": {"value": 0.15, "rating": "needs_improvement"}
#                     },
#                     "mobile_friendliness": {"status": "PASS", "is_mobile_friendly": True}
#                 },
#                 "on_page_seo": {
#                     "title_tag": {"text": "Example Title", "length": 13, "status": "TOO_SHORT"},
#                     "meta_description": {"text": "A sample description.", "length": 20, "status": "TOO_SHORT"},
#                     "headings": {"h1_count": 1, "h1_texts": ["Main Heading"], "status_notes": ["OK"]},
#                     "images": {"total_images": 5, "missing_alt": 1, "empty_alt": 0},
#                     "content_basic": {"word_count": 500, "text_to_html_ratio": 0.25}
#                 },
#                 "crawlability_indexability": {
#                     "robots_txt": {"status": "OK", "issues": []},
#                     "xml_sitemap": {"status": "OK", "page_count": 100}
#                 }
#             }
#         }
#
#         print("Enhancing report with AI...")
#         enhancements = await service.enhance_report_with_ai(sample_audit_data)
#
#         print("\n--- AI Enhancements ---")
#         print(json.dumps(enhancements, indent=2))
#         print("--- End of Enhancements ---")
#
#     except ValueError as e: # Catch OpenAI key configuration error
#         print(f"Configuration Error: {e}")
#     except Exception as e:
#         print(f"Generic Error: {str(e)}")

# if __name__ == "__main__":
#     import asyncio
#     # To run this example:
#     # Ensure OPENAI_API_KEY is set in your environment or .env file.
#     # Ensure app.core.config can be imported (e.g., by adjusting PYTHONPATH or running as a module: python -m app.services.ai_seo_report_enhancer_service)
#     asyncio.run(main())
