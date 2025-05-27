from typing import List, Optional, Dict, Any
from datetime import datetime
from pydantic import BaseModel

# 1. Basic Request/Response Schemas

class SeoAuditPreferencesSchema(BaseModel):
    crawl_depth: Optional[int] = 3
    check_core_web_vitals: Optional[bool] = True
    analyze_backlinks: Optional[bool] = False
    target_keywords: Optional[List[str]] = None

class SeoAuditApiKeysSchema(BaseModel):
    ahrefs_api_key: Optional[str] = None
    semrush_api_key: Optional[str] = None
    # Add other potential paid API keys here

class SeoAuditCreateRequest(BaseModel):
    url: str
    preferences: Optional[SeoAuditPreferencesSchema] = None
    api_keys: Optional[SeoAuditApiKeysSchema] = None

class SeoAuditCreateResponse(BaseModel):
    audit_id: str
    status: str
    message: str
    estimated_completion_time: Optional[str] = None

# 2. Detailed Result Sub-Schemas (Examples)

class RobotsTxtResultSchema(BaseModel):
    status: str  # e.g., "OK", "NOT_FOUND", "HAS_ISSUES"
    content_preview: Optional[str] = None
    issues: Optional[List[str]] = None
    recommendations: Optional[List[str]] = None

class XmlSitemapResultSchema(BaseModel):
    status: str
    sitemap_urls_found: Optional[List[str]] = None
    page_count: Optional[int] = None
    errors: Optional[List[str]] = None
    recommendations: Optional[List[str]] = None

class CoreWebVitalsValuesSchema(BaseModel):
    value: Optional[Any] = None  # Can be float, str
    unit: Optional[str] = None
    rating: Optional[str] = None  # e.g., "good", "needs_improvement", "poor"

class CoreWebVitalsResultSchema(BaseModel):
    lcp: Optional[CoreWebVitalsValuesSchema] = None
    fid: Optional[CoreWebVitalsValuesSchema] = None
    cls: Optional[CoreWebVitalsValuesSchema] = None
    overall_page_speed_score: Optional[int] = None  # 0-100
    recommendations: Optional[List[str]] = None

class MobileFriendlinessResultSchema(BaseModel):
    status: str  # e.g., "PASS", "FAIL"
    is_mobile_friendly: Optional[bool] = None
    details: Optional[str] = None
    recommendations: Optional[List[str]] = None

class HttpsSecurityResultSchema(BaseModel):
    status: str
    uses_https: Optional[bool] = None
    certificate_valid: Optional[bool] = None
    certificate_issuer: Optional[str] = None
    recommendations: Optional[List[str]] = None

class TitleTagResultSchema(BaseModel):
    text: Optional[str] = None
    length: Optional[int] = None
    status: str  # e.g., "OK", "MISSING", "TOO_LONG", "TOO_SHORT"
    recommendations: Optional[List[str]] = None

# ... (Many more sub-schemas would be defined here for each of the 15+ audit points)

# 3. Main Audit Result Categories Schema

class CrawlabilityIndexabilityResults(BaseModel):
    robots_txt: Optional[RobotsTxtResultSchema] = None
    xml_sitemap: Optional[XmlSitemapResultSchema] = None
    google_search_console_guidance: Optional[Dict[str, Any]] = {"notes": "Remember to check your GSC Coverage report for detailed indexing status."}

class TechnicalSeoResults(BaseModel):
    core_web_vitals: Optional[CoreWebVitalsResultSchema] = None
    mobile_friendliness: Optional[MobileFriendlinessResultSchema] = None
    https_security: Optional[HttpsSecurityResultSchema] = None
    # Add Canonicalization, URLStructure results here

class OnPageSeoResults(BaseModel):
    title_tag: Optional[TitleTagResultSchema] = None
    # Add MetaDescription, Headings, ContentQuality, ImageSeo, InternalLinks results here

class OffPageSeoResults(BaseModel):
    # Add BacklinkProfile results here
    pass # Placeholder if complex, or define a BacklinkProfileResultSchema

# 4. Main Audit Response Schema

class SeoAuditResultsContainer(BaseModel): # Holds all category results
    crawlability_indexability: Optional[CrawlabilityIndexabilityResults] = None
    technical_seo: Optional[TechnicalSeoResults] = None
    on_page_seo: Optional[OnPageSeoResults] = None
    off_page_seo: Optional[OffPageSeoResults] = None
    # Add InternalLinking, UXAnalyticsGuidance results here

class SeoAuditResponse(BaseModel):
    audit_id: str
    target_url: str
    status: str  # e.g., "QUEUED", "PROCESSING", "COMPLETED", "FAILED"
    overall_score: Optional[int] = None  # Example: 0-100
    summary: Optional[Dict[str, Any]] = None  # e.g., {"critical_issues": 5, "warnings": 10}
    submitted_at: datetime
    processing_started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    results: Optional[SeoAuditResultsContainer] = None

# 5. List Response Schemas

class SeoAuditSummary(BaseModel):
    audit_id: str
    target_url: str
    status: str
    overall_score: Optional[int] = None
    submitted_at: datetime
    completed_at: Optional[datetime] = None

class SeoAuditListResponse(BaseModel):
    audits: List[SeoAuditSummary]
    pagination: Optional[Dict[str, int]] = None  # e.g., {"limit": 10, "offset": 0, "total": 50}
