from typing import Optional
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    # Application Settings
    APP_NAME: str = "Asset-Based Cold Outreach System"
    DEBUG_MODE: bool = False
    API_V1_PREFIX: str = "/api/v1" # Example: /api/v1

    # Database Settings
    # Example: DATABASE_URL="postgresql://user:password@localhost:5432/appdb"
    DATABASE_URL: str = "postgresql://user:password@localhost:5432/appdb"

    # External API Keys - these should be set in your .env file
    # Example: OPENAI_API_KEY="your_openai_api_key"
    OPENAI_API_KEY: Optional[str] = None
    # Example: APIFY_API_TOKEN="your_apify_api_token"
    APIFY_API_TOKEN: Optional[str] = None
    # Example: GOOGLE_APPLICATION_CREDENTIALS="/path/to/your/google_credentials.json"
    GOOGLE_APPLICATION_CREDENTIALS: Optional[str] = None
    # Example: INSTANTLY_API_KEY="your_instantly_api_key"
    INSTANTLY_API_KEY: Optional[str] = None

    # Celery Settings
    # Example: CELERY_BROKER_URL="redis://localhost:6379/0"
    CELERY_BROKER_URL: str = "redis://localhost:6379/0"
    # Example: CELERY_RESULT_BACKEND="redis://localhost:6379/0"
    CELERY_RESULT_BACKEND: str = "redis://localhost:6379/0"

    # Pydantic settings configuration
    # Loads environment variables from a .env file
    # Ignores extra fields that are not defined in this Settings model
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

# Instantiate the settings object
settings = Settings()

# Example usage in other files:
# from app.core.config import settings
#
# print(settings.APP_NAME)
# if settings.OPENAI_API_KEY:
#     print("OpenAI API Key is set.")
# else:
#     print("OpenAI API Key is not set. Please set it in your .env file.")
