import openai
from typing import List, Dict, Optional, Any
from app.core.config import settings
from fastapi import HTTPException # For error handling
import json # For parsing JSON response
import markdown # For Markdown to HTML conversion

class ContentGenerationService:
    def __init__(self):
        if not settings.OPENAI_API_KEY:
            # This check should ideally be part of app startup or settings validation.
            # Raising a ValueError here is okay for immediate feedback during development.
            raise ValueError("OpenAI API key (OPENAI_API_KEY) is not configured in settings.")
        self.client = openai.AsyncOpenAI(api_key=settings.OPENAI_API_KEY)

        # Define the fields to extract from lead_data for the prompt, based on Module 11 example
        self.personal_info_direct_fields = [
            'first_name', 'last_name', 'name', 'linkedin_url', 'title', 
            'email_status', 'photo_url', 'twitter_url', 'github_url', 
            'facebook_url', 'extrapolated_email_confidence', 'headline', 
            'email', 'state', 'city', 'country', 'seniority', 'industry',
            'organization_raw_address' # Note: 'organization_raw_address' from Module 7 output
        ]
        # Fields from the 'organization' sub-dictionary in lead_data
        self.organization_info_fields = [
            'name', 'website_url', 'linkedin_url', 'logo_url', 'primary_domain'
        ]
        # Special case for 'estimated_num_employees' which is 'employees' in prompt
        self.employees_field = 'estimated_num_employees'


    async def extract_structured_data_from_profiles(
        self,
        website_scraped_text: str,
        lead_data: Dict[str, Any], # This is the raw lead data from Apify (Module 7 output)
        model_name: str = "gpt-4-turbo-preview", # As per Module 11, or "gpt-3.5-turbo-1106"
        max_tokens_response: int = 2000, # Max tokens for the AI's response (Module 11 mentioned 4096, prompt asked for 2000)
        temperature: float = 0.7 # Prompt suggests 0.7, Module 11 used 1.0. 0.7 is often better for structured output.
    ) -> Dict[str, Any]:
        """
        Extracts structured data (websiteContext, personContext, uniqueAngles)
        from website text and lead profile data using OpenAI.
        """

        personal_info_parts = []
        # Extract direct fields from lead_data
        for field in self.personal_info_direct_fields:
            if field in lead_data and lead_data[field] is not None:
                personal_info_parts.append(f"{field}: {lead_data[field]}")
        
        # Extract fields from the 'organization' sub-dictionary
        org_data = lead_data.get("organization", {})
        if isinstance(org_data, dict): # Ensure org_data is a dict before trying to get items
            for field in self.organization_info_fields:
                if field in org_data and org_data[field] is not None:
                    personal_info_parts.append(f"organization.{field}: {org_data[field]}")
        
        # Handle 'estimated_num_employees' as 'employees'
        if self.employees_field in lead_data and lead_data[self.employees_field] is not None:
            personal_info_parts.append(f"employees: {lead_data[self.employees_field]}")
        
        personal_info_str = "\n".join(personal_info_parts) if personal_info_parts else "No detailed personal information available."

        user_message_data_input = f"""
Website scrape:

{website_scraped_text if website_scraped_text and website_scraped_text.strip() else 'No website content provided or website content is empty.'}

--

Personal information:
{personal_info_str}
"""

        messages = [
            {
                "role": "system",
                "content": "You are a helpful, intelligent data extraction assistant."
            },
            {
                "role": "user",
                "content": """Your task is to take as input a bunch of unstructured information about a person's website, and their LinkedIn profiles, and then convert this into the following JSON object:

{"websiteContext":"","personContext":"","uniqueAngles":""}

--

You'll receive all of the data you need in an unstructured string. Your task is to parse that out and turn that into the above object.

Rules:
1. Go deep into detail for websiteContext. Write at least two paragraphs.
2. For personContext, use all of the data available.
3. For uniqueAngles, use the website data and the information about the provided person to create three "interesting points" that we could write about in a later article.
4. Return any newlines as \\n (literal backslash n). Ensure the output is a valid JSON string.
"""
            },
            {
                "role": "user",
                "content": user_message_data_input
            }
        ]
        
        # print(f"OpenAI Request Messages: {json.dumps(messages, indent=2)}") # For debugging the prompt

        try:
            completion = await self.client.chat.completions.create(
                model=model_name,
                messages=messages,
                response_format={"type": "json_object"}, # Ensures the response is a JSON object
                temperature=temperature,
                max_tokens=max_tokens_response,
                # top_p=1.0, # As per Module 11, but often not needed with temperature and JSON mode
            )
            
            response_content_str = completion.choices[0].message.content
            if not response_content_str:
                # print("OpenAI Debug: Received empty response content.") # Debug log
                raise HTTPException(status_code=500, detail="OpenAI returned an empty response content.")

            try:
                extracted_data = json.loads(response_content_str)
            except json.JSONDecodeError as e:
                # print(f"OpenAI Debug: Failed to decode JSON. Error: {e}. Response content: {response_content_str[:500]}") # Debug log
                raise HTTPException(status_code=500, detail=f"Failed to decode JSON response from OpenAI. Content: {response_content_str[:200]}") from e

            # Validate that the parsed dictionary contains the expected keys
            expected_keys = ["websiteContext", "personContext", "uniqueAngles"]
            missing_keys = [key for key in expected_keys if key not in extracted_data]
            if missing_keys:
                # print(f"OpenAI Debug: Response JSON missing keys: {missing_keys}. Received data: {extracted_data}") # Debug log
                raise HTTPException(
                    status_code=500, 
                    detail=f"OpenAI response JSON is missing one or more expected keys: {', '.join(missing_keys)}."
                )
            
            # print(f"OpenAI Response (parsed): {extracted_data}") # For debugging
            return extracted_data

        except openai.APIStatusError as e: # More specific for status code errors (e.g., 4xx, 5xx from OpenAI)
            # print(f"OpenAI Debug: APIStatusError - Status: {e.status_code}, Message: {e.message}, Response: {e.response.text if e.response else 'N/A'}") # Debug log
            raise HTTPException(status_code=e.status_code, detail=f"OpenAI API error (status {e.status_code}): {e.message}") from e
        except openai.APITimeoutError as e: # Specific for timeouts
            # print(f"OpenAI Debug: APITimeoutError - {str(e)}") # Debug log
            raise HTTPException(status_code=504, detail=f"OpenAI API request timed out: {str(e)}") from e
        except openai.APIConnectionError as e: # Specific for connection errors
            # print(f"OpenAI Debug: APIConnectionError - {str(e)}") # Debug log
            raise HTTPException(status_code=503, detail=f"Failed to connect to OpenAI API: {str(e)}") from e
        except openai.APIError as e: # General OpenAI client library errors
            # print(f"OpenAI Debug: APIError - {str(e)}") # Debug log
            raise HTTPException(status_code=500, detail=f"OpenAI API error: {str(e)}") from e
        except Exception as e: # Catch any other unexpected errors during the process
            # print(f"OpenAI Debug: Unexpected error in extract_structured_data_from_profiles - {str(e)}") # Debug log
            # Consider logging the full exception details here for better diagnostics
            raise HTTPException(status_code=500, detail=f"An unexpected error occurred while processing data with OpenAI: {str(e)}") from e

    def convert_markdown_to_html(self, markdown_text: str, gfm_extensions: bool = True) -> str:
        """
        Converts Markdown text to HTML.
        Uses GitHub Flavored Markdown extensions by default.
        """
        extensions = []
        if gfm_extensions:
            extensions = [
                'markdown.extensions.extra',    # Includes abbreviations, attr_list, def_list, fenced_code, footnotes, tables, smarty
                'markdown.extensions.nl2br',      # Newline to <br>
                'markdown.extensions.sane_lists', # For improved list parsing
                'markdown.extensions.toc',        # Table of contents, optional
                'markdown.extensions.codehilite', # Code highlighting, optional, needs Pygments
            ]
            # Note: 'markdown.extensions.extra' covers many GFM features.
            # For a stricter GFM, other libraries or more specific extension lists might be used.

        html_output = markdown.markdown(markdown_text, extensions=extensions)
        return html_output

    async def generate_newsletter_content(
        self,
        structured_data: Dict[str, Any], # Output from extract_structured_data_from_profiles
        persons_name: str,
        model_name: str = "gpt-4-turbo-preview", # Or "gpt-3.5-turbo-1106"
        max_tokens_response: int = 3000, # Max tokens for the AI's response
        temperature: float = 0.8 # Temperature for creativity
    ) -> Dict[str, Any]:
        """
        Generates personalized newsletter content using structured data about a lead and their website.
        """

        # Example newsletter string from Module 10, formatted as an f-string
        # Ensure all newlines and formatting are preserved.
        example_newsletter_string_with_persons_name = f"""
# SUBJECT: Your Website & The Future of AI in [Their Industry] – {persons_name}

## SUBHEADING: Discover how AI can revolutionize [Their Company Name]'s approach to [Key Business Area/Challenge]

Hey {persons_name},

I came across [Their Company Name]'s website and was genuinely impressed by [Specific Positive Observation about their website/company]. Your work in [Their Industry] is noteworthy, especially [Mention something specific if possible, e.g., their approach to X, their recent project Y].

At [Your Company Name], we're exploring the cutting edge of AI and how it can be a game-changer for businesses like yours. I was thinking about [Their Company Name] and how AI could specifically address [Challenge or Opportunity relevant to them, derived from websiteContext or personContext].

For instance:

*   **Personalized Customer Experiences:** Imagine leveraging AI to analyze customer data in real-time, offering tailored content and product recommendations on [Their Website URL or a key product page]. This could significantly boost engagement and conversion rates.
*   **Streamlined Operations:** AI-powered tools can automate [Specific task relevant to their industry/company, e.g., content creation, data analysis, customer support responses], freeing up your team to focus on strategic initiatives.
*   **Data-Driven Insights:** Unlocking deeper insights from your existing data through AI analytics can reveal untapped opportunities and drive innovation in [Another relevant business area].

I've seen companies in [Their Industry] achieve [Specific positive outcome, e.g., X% increase in efficiency, Y% growth in customer satisfaction] by integrating AI in similar ways.

Given your role as [Their Title] at [Their Company Name], I thought you might find these possibilities intriguing. AI isn't just a buzzword anymore; it's a practical tool that can deliver tangible results.

Would you be open to a brief chat next week to explore how AI could specifically benefit [Their Company Name]? Or, if you prefer, I can send over a more detailed document with some initial ideas tailored to your business.

Best regards,

[Your Name]

[Your Title]

[Your Company Name]

[Your Website]

[Your Phone Number (Optional)]
"""

        # Construct messages for OpenAI API
        messages = [
            {
                "role": "system",
                "content": "You are a helpful, intelligent newsletter writing assistant."
            },
            {
                "role": "user",
                "content": f"""Your task is to take as input information about a website & a person, and then return a customized, polished newsletter that I will use as a lead magnet to sell them on stuff.

You'll receive your data in JSON using the following format:

{{"websiteContext":"","personContext":"","uniqueAngles":""}}

To write your newsletter, you'll be using the following example.

--
{example_newsletter_string_with_persons_name}
--

Return the entire newsletter in Markdown (atx) format using this JSON:

{{"title":"","subheading":"","newsletterBody":""}}
"""
            },
            {
                "role": "user",
                "content": json.dumps(structured_data) # The input data for the current lead
            }
        ]

        # print(f"OpenAI Newsletter Request Messages: {json.dumps(messages, indent=2)}") # For debugging

        try:
            completion = await self.client.chat.completions.create(
                model=model_name,
                messages=messages,
                response_format={"type": "json_object"}, # Ensures the response is a JSON object
                temperature=temperature,
                max_tokens=max_tokens_response,
            )

            response_content_str = completion.choices[0].message.content
            if not response_content_str:
                # print("OpenAI Debug (Newsletter): Received empty response content.") # Debug log
                raise HTTPException(status_code=500, detail="OpenAI returned an empty response content for newsletter generation.")

            try:
                newsletter_data = json.loads(response_content_str)
            except json.JSONDecodeError as e:
                # print(f"OpenAI Debug (Newsletter): Failed to decode JSON. Error: {e}. Response content: {response_content_str[:500]}") # Debug log
                raise HTTPException(status_code=500, detail=f"Failed to decode JSON response from OpenAI for newsletter. Content: {response_content_str[:200]}") from e

            # Validate that the parsed dictionary contains the expected keys
            expected_keys = ["title", "subheading", "newsletterBody"]
            missing_keys = [key for key in expected_keys if key not in newsletter_data]
            if missing_keys:
                # print(f"OpenAI Debug (Newsletter): Response JSON missing keys: {missing_keys}. Received data: {newsletter_data}") # Debug log
                raise HTTPException(
                    status_code=500,
                    detail=f"OpenAI newsletter response JSON is missing one or more expected keys: {', '.join(missing_keys)}."
                )
            
            # print(f"OpenAI Newsletter Response (parsed): {newsletter_data}") # For debugging
            return newsletter_data

        except openai.APIStatusError as e:
            # print(f"OpenAI Debug (Newsletter): APIStatusError - Status: {e.status_code}, Message: {e.message}, Response: {e.response.text if e.response else 'N/A'}") # Debug log
            raise HTTPException(status_code=e.status_code, detail=f"OpenAI API error (status {e.status_code}) during newsletter generation: {e.message}") from e
        except openai.APITimeoutError as e:
            # print(f"OpenAI Debug (Newsletter): APITimeoutError - {str(e)}") # Debug log
            raise HTTPException(status_code=504, detail=f"OpenAI API request timed out during newsletter generation: {str(e)}") from e
        except openai.APIConnectionError as e:
            # print(f"OpenAI Debug (Newsletter): APIConnectionError - {str(e)}") # Debug log
            raise HTTPException(status_code=503, detail=f"Failed to connect to OpenAI API during newsletter generation: {str(e)}") from e
        except openai.APIError as e:
            # print(f"OpenAI Debug (Newsletter): APIError - {str(e)}") # Debug log
            raise HTTPException(status_code=500, detail=f"OpenAI API error during newsletter generation: {str(e)}") from e
        except Exception as e:
            # print(f"OpenAI Debug (Newsletter): Unexpected error in generate_newsletter_content - {str(e)}") # Debug log
            raise HTTPException(status_code=500, detail=f"An unexpected error occurred while generating newsletter content with OpenAI: {str(e)}") from e


# Example Usage (conceptual, assuming settings and lead_data are available)
# async def main_with_markdown_conversion():
#     # This requires OPENAI_API_KEY to be set in environment or .env file
#     # and app.core.config to be importable.
#     try:
#         service = ContentGenerationService()
#         sample_website_text = "This website is about advanced AI solutions for enterprise. We focus on custom LLM deployment and data security."
#         sample_lead_data = {
#             "first_name": "Jane",
#             "last_name": "Doe",
#             "title": "CTO",
#             "linkedin_url": "http://linkedin.com/in/janedoe",
#             "email": "jane.doe@example.com",
#             "organization": {
#                 "name": "Tech Solutions Inc.",
#                 "website_url": "http://techsolutions.example.com"
#             },
#             "industry": "Technology"
#         }
#
#         print("Extracting structured data...")
#         extracted_info = await service.extract_structured_data_from_profiles(
#             website_scraped_text=sample_website_text,
#             lead_data=sample_lead_data
#         )
#         print("\n--- Extracted Data (JSON) ---")
#         print(json.dumps(extracted_info, indent=2))
#
#         print("\nGenerating newsletter content...")
#         newsletter_json = await service.generate_newsletter_content(
#             structured_data=extracted_info,
#             persons_name=sample_lead_data.get("first_name", "Valued Professional")
#         )
#         print("\n--- Generated Newsletter (JSON) ---")
#         print(json.dumps(newsletter_json, indent=2))
#
#         if newsletter_json and 'newsletterBody' in newsletter_json:
#             print("\nConverting newsletter body to HTML...")
#             html_output = service.convert_markdown_to_html(newsletter_json['newsletterBody'])
#             print("\n--- Converted HTML ---")
#             print(html_output)
#             print("--- End of HTML ---")
#
#     except ValueError as e: # Catch OpenAI key configuration error
#         print(f"Configuration Error: {e}")
#     except HTTPException as e:
#         print(f"HTTP Error: {e.status_code} - {e.detail}")
#     except Exception as e:
#         print(f"Generic Error: {str(e)}")

# if __name__ == "__main__":
#     import asyncio
#     # To run this example:
#     # Ensure OPENAI_API_KEY is set in your environment or .env file.
#     # Ensure app.core.config can be imported (e.g., by adjusting PYTHONPATH or running as a module: python -m app.services.content_generation_service)
#     # Ensure 'Markdown' and 'Pygments' (for codehilite) are installed: pip install Markdown Pygments
#     asyncio.run(main_with_markdown_conversion())
#
# # Original main function (can be kept or removed)
# # async def main():
#     # This requires OPENAI_API_KEY to be set in environment or .env file
#     # and app.core.config to be importable.
#     try:
#         service = ContentGenerationService()
#         sample_website_text = "This website is about advanced AI solutions for enterprise. We focus on custom LLM deployment and data security."
#         sample_lead_data = {
#             "first_name": "Jane",
#             "last_name": "Doe",
#             "title": "CTO",
#             "linkedin_url": "http://linkedin.com/in/janedoe",
#             "email": "jane.doe@example.com",
#             "organization": {
#                 "name": "Tech Solutions Inc.",
#                 "website_url": "http://techsolutions.example.com"
#             },
#             "industry": "Technology"
#             # Add other fields from the example structure
#         }
#
#         print("Extracting structured data...")
#         extracted_info = await service.extract_structured_data_from_profiles(
#             website_scraped_text=sample_website_text,
#             lead_data=sample_lead_data
#         )
#         print("\n--- Extracted Data ---")
#         print(json.dumps(extracted_info, indent=2))
#         print("--- End of Data ---")
#
#     except ValueError as e: # Catch OpenAI key configuration error
#         print(f"Configuration Error: {e}")
#     except HTTPException as e:
#         print(f"HTTP Error: {e.status_code} - {e.detail}")
#     except Exception as e:
#         print(f"Generic Error: {str(e)}")

# if __name__ == "__main__":
#     import asyncio
#     # To run this example:
#     # Ensure OPENAI_API_KEY is set in your environment or .env file.
#     # Ensure app.core.config can be imported (e.g., by adjusting PYTHONPATH or running as a module: python -m app.services.content_generation_service)
#     asyncio.run(main())
