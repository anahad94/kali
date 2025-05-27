from bs4 import BeautifulSoup
from typing import Optional, List, Dict, Any
import re # For word count and text cleaning in analyze_content_basic

class OnPageAnalyzerService:
    def __init__(self):
        """
        Initializes the OnPageAnalyzerService.
        No specific state is needed for this service as methods operate on provided soup objects.
        """
        pass

    def _clean_text(self, text: Optional[str]) -> str:
        """Helper to clean and normalize text."""
        if text is None:
            return ""
        text = text.strip()
        text = re.sub(r'\s+', ' ', text) # Replace multiple whitespace with single space
        return text

    def analyze_title(self, soup: BeautifulSoup, url: str) -> Dict[str, Any]:
        """
        Analyzes the <title> tag of a page.
        """
        title_tag = soup.find('title')
        if title_tag and title_tag.string:
            title_text = self._clean_text(title_tag.string)
            if not title_text: # Title tag exists but string is empty after cleaning
                 return {"text": "", "length": 0, "status": "EMPTY"}
            return {"text": title_text, "length": len(title_text), "status": "OK"}
        elif title_tag: # Title tag exists but has no string content (e.g. <title></title>)
            return {"text": "", "length": 0, "status": "EMPTY"}
        else:
            return {"text": None, "length": 0, "status": "MISSING"}

    def analyze_meta_description(self, soup: BeautifulSoup, url: str) -> Dict[str, Any]:
        """
        Analyzes the <meta name="description"> tag.
        """
        desc_tag = soup.find('meta', attrs={'name': lambda x: x and x.lower() == 'description'})
        if desc_tag and desc_tag.get('content'):
            desc_text = self._clean_text(desc_tag['content'])
            if not desc_text: # Meta description exists but content is empty after cleaning
                return {"text": "", "length": 0, "status": "EMPTY"}
            return {"text": desc_text, "length": len(desc_text), "status": "OK"}
        elif desc_tag: # Meta description tag exists but content attribute is missing or empty
             return {"text": "", "length": 0, "status": "EMPTY"}
        else:
            return {"text": None, "length": 0, "status": "MISSING"}

    def analyze_headings(self, soup: BeautifulSoup, url: str) -> Dict[str, Any]:
        """
        Analyzes H1 to H6 heading tags.
        """
        results: Dict[str, Any] = {
            "status_notes": []
        }
        
        total_headings_found = 0
        for i in range(1, 7):
            heading_key = f"h{i}"
            headings = soup.find_all(heading_key)
            results[f"{heading_key}_count"] = len(headings)
            results[f"{heading_key}_texts"] = [self._clean_text(h.get_text(separator=' ', strip=True)) for h in headings if h.get_text(strip=True)]
            if headings:
                total_headings_found += len(headings)

        if results.get("h1_count", 0) == 0:
            results["status_notes"].append("Missing H1 tag.")
        elif results.get("h1_count", 0) > 1:
            results["status_notes"].append("Multiple H1 tags found.")
        
        if total_headings_found == 0:
            results["status_notes"].append("No heading tags (H1-H6) found on the page.")
        
        if not results["status_notes"]: # If no specific issues, note that headings structure seems okay
            results["status_notes"].append("Headings structure appears reasonable (H1 check passed, other headings present or absent).")
            
        return results

    def analyze_images(self, soup: BeautifulSoup, url: str) -> Dict[str, Any]:
        """
        Analyzes <img> tags for presence, alt attributes.
        """
        images = soup.find_all('img')
        total_images = len(images)
        missing_alt_count = 0
        empty_alt_count = 0
        alt_texts_summary: List[str] = []

        for img in images:
            alt_text = img.get('alt')
            if alt_text is None:
                missing_alt_count += 1
                if len(alt_texts_summary) < 10: # Collect a few examples
                    alt_texts_summary.append(f"Image (src: {img.get('src', 'N/A')[:50]}...) is missing alt attribute.")
            elif alt_text.strip() == "":
                empty_alt_count += 1
                if len(alt_texts_summary) < 10:
                    alt_texts_summary.append(f"Image (src: {img.get('src', 'N/A')[:50]}...) has an empty alt attribute.")
            else:
                if len(alt_texts_summary) < 5 and len(alt_text) < 100 : # Collect a few good examples
                    alt_texts_summary.append(self._clean_text(alt_text))
        
        if total_images == 0:
            alt_texts_summary.append("No images found on the page.")
        elif missing_alt_count == 0 and empty_alt_count == 0:
            alt_texts_summary.insert(0, "All images have non-empty alt attributes.")


        return {
            "total_images": total_images,
            "missing_alt": missing_alt_count,
            "empty_alt": empty_alt_count,
            "alt_texts_summary": alt_texts_summary[:10] # Limit summary size
        }

    def analyze_content_basic(self, soup: BeautifulSoup, url: str, original_html_len: int) -> Dict[str, Any]:
        """
        Performs basic content analysis: word count and text-to-HTML ratio.
        Uses a more robust text extraction similar to WebScrapingService.convert_html_to_text.
        """
        # Create a deep copy of the soup to avoid modifying the original passed to other analyzers
        temp_soup = BeautifulSoup(str(soup), 'lxml')

        # Remove script, style, and other non-visible or typically irrelevant elements
        for element in temp_soup(["script", "style", "head", "meta", "link", "noscript", "iframe", "svg", "path", "nav", "footer", "aside", "form", "button"]):
            element.decompose()

        text_parts = []
        for element in temp_soup.find_all(True):
            tag_name = element.name
            if tag_name == 'br':
                text_parts.append('\n')
            elif tag_name in ['p', 'div', 'li', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 
                              'article', 'section', 'header', 'main', 'figure', 'figcaption',
                              'tr', 'th', 'td', 'dt', 'dd', 'blockquote', 'address', 'pre']:
                element_text_segments = [s for s in element.stripped_strings]
                if not element_text_segments:
                    if tag_name in ['h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'p', 'div'] and text_parts and text_parts[-1] != '\n':
                         text_parts.append('\n')
                    continue
                current_text = " ".join(element_text_segments)
                if text_parts and text_parts[-1] != '\n' and text_parts[-1].strip() != '':
                    text_parts.append('\n')
                text_parts.append(current_text)
                text_parts.append('\n')

        raw_text = "".join(text_parts)
        lines = [line.strip() for line in raw_text.split('\n')]
        cleaned_lines = [line for line in lines if line]
        visible_text = "\n".join(cleaned_lines)
        visible_text = re.sub(r'\n{3,}', '\n\n', visible_text).strip()
        
        visible_text_len = len(visible_text)
        
        # Word count (simple split by space, can be improved for punctuation)
        words = re.findall(r'\b\w+\b', visible_text.lower())
        word_count = len(words)
        
        text_to_html_ratio = 0
        if original_html_len > 0:
            text_to_html_ratio = visible_text_len / original_html_len
        
        return {
            "word_count": word_count,
            "text_to_html_ratio": round(text_to_html_ratio, 4), # Round for readability
            "estimated_visible_text_length": visible_text_len
        }

    def analyze_page_content(self, html_content: str, url: str) -> Dict[str, Any]:
        """
        Orchestrates the analysis of various on-page elements from HTML content.

        Args:
            html_content: The raw HTML content of the page.
            url: The URL of the page (for context in analysis results).

        Returns:
            A dictionary aggregating results from all on-page analysis methods.
        """
        if not html_content:
            # Handle cases where HTML content might be empty or None
            # Return a structure indicating failure or inability to parse
            return {
                "error": "HTML content is empty or missing.",
                "title": {"status": "ERROR_NO_CONTENT"},
                "meta_description": {"status": "ERROR_NO_CONTENT"},
                "headings": {"status_notes": ["ERROR_NO_CONTENT"]},
                "images": {"status": "ERROR_NO_CONTENT"},
                "content_basic": {"status": "ERROR_NO_CONTENT"}
            }

        soup = BeautifulSoup(html_content, 'lxml') # Use 'lxml' for performance and robustness
        original_html_len = len(html_content)

        page_analysis_results = {
            "url_analyzed": url, # Add the URL for reference in the results
            "title": self.analyze_title(soup, url),
            "meta_description": self.analyze_meta_description(soup, url),
            "headings": self.analyze_headings(soup, url),
            "images": self.analyze_images(soup, url),
            "content_basic": self.analyze_content_basic(soup, url, original_html_len=original_html_len)
            # Future analysis methods can be added here:
            # "internal_links": self.analyze_internal_links(soup, url),
            # "external_links": self.analyze_external_links(soup, url),
            # "schema_markup": self.analyze_schema_markup(soup, url),
            # "keyword_density": self.analyze_keyword_density(visible_text, target_keywords),
        }
        
        return page_analysis_results

# Example Usage (conceptual)
# if __name__ == "__main__":
#     # This example assumes you have HTML content available.
#     # In a real scenario, this service would be used after fetching HTML via WebScrapingService.
#
#     sample_html_content = """
#     <html>
#         <head>
#             <title>Sample Page Title</title>
#             <meta name="description" content="This is a sample meta description.">
#         </head>
#         <body>
#             <h1>Main Heading</h1>
#             <p>This is a paragraph with some text. It helps illustrate basic content analysis.</p>
#             <h2>Subheading 1</h2>
#             <p>Another paragraph here.</p>
#             <img src="image1.jpg" alt="Sample Image 1">
#             <img src="image2.png"> <!-- Missing alt -->
#             <img src="image3.gif" alt=""> <!-- Empty alt -->
#             <nav>Navigation links here</nav>
#             <footer>Footer content here</footer>
#         </body>
#     </html>
#     """
#     sample_url = "http://www.example.com"
#
#     analyzer = OnPageAnalyzerService()
#     analysis_results = analyzer.analyze_page_content(sample_html_content, sample_url)
#
#     import json
#     print(json.dumps(analysis_results, indent=2))
#
#     # Example of empty title
#     empty_title_html = "<html><head><title></title></head><body><h1>H1</h1></body></html>"
#     empty_title_results = analyzer.analyze_page_content(empty_title_html, sample_url)
#     print("\n--- Empty Title Test ---")
#     print(json.dumps(empty_title_results["title"], indent=2))
#
#     # Example of missing title
#     missing_title_html = "<html><head></head><body><h1>H1</h1></body></html>"
#     missing_title_results = analyzer.analyze_page_content(missing_title_html, sample_url)
#     print("\n--- Missing Title Test ---")
#     print(json.dumps(missing_title_results["title"], indent=2))
#
#     # Example of missing H1
#     missing_h1_html = "<html><head><title>Test</title></head><body><h2>H2</h2></body></html>"
#     missing_h1_results = analyzer.analyze_page_content(missing_h1_html, sample_url)
#     print("\n--- Missing H1 Test ---")
#     print(json.dumps(missing_h1_results["headings"], indent=2))
