# 1. Start from an official Python base image
FROM python:3.10-slim

# 2. Set environment variables for Python
ENV PYTHONUNBUFFERED 1
ENV PYTHONDONTWRITEBYTECODE 1

# 3. Install system dependencies for WeasyPrint and other common needs
# Using --no-install-recommends to reduce image size
# Cleaning up apt lists afterwards
RUN apt-get update && \
    apt-get install -y --no-install-recommends \
    libpango-1.0-0 \
    libcairo2 \
    libgdk-pixbuf2.0-0 \
    libffi-dev \
    shared-mime-info \
    && rm -rf /var/lib/apt/lists/*

# 4. Create and set a working directory
WORKDIR /app

# 5. Copy the requirements.txt file into the image
# This should be the combined requirements.txt for both Outreach and SEO Audit systems
COPY requirements.txt .

# 6. Install the Python dependencies
# Using --no-cache-dir to reduce image size
RUN pip install --no-cache-dir -r requirements.txt

# 7. Copy the entire ./app directory into the image's /app/app directory
# This assumes your application code (for both Outreach and SEO Audit)
# is in a directory named 'app' in the same context as the Dockerfile
COPY ./app /app/app

# 8. Expose the port the application will run on
EXPOSE 8000

# 9. Set the command to run the application using Uvicorn
# This assumes your FastAPI application instance is named 'app'
# in a file named 'main.py' inside the 'app' directory (i.e., /app/app/main.py)
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]

# Note:
# - Ensure your `requirements.txt` includes WeasyPrint and all other dependencies
#   for both the Outreach and SEO Audit systems.
# - Ensure you have a `main.py` file inside your `./app` directory,
#   and it contains the FastAPI application instance named `app` that initializes
#   routers for both Outreach and SEO Audit features.
#   For example:
#   ```python
#   # /app/app/main.py
#   from fastapi import FastAPI
#   # from app.apis.v1.endpoints import workflows_router, seo_audits_router # Example imports
#
#   app = FastAPI(title="Combined Outreach and SEO Audit API")
#
#   # app.include_router(workflows_router, prefix="/api/v1/outreach", tags=["Outreach Workflows"])
#   # app.include_router(seo_audits_router, prefix="/api/v1/seo", tags=["SEO Audits"])
#
#   @app.get("/")
#   def read_root():
#       return {"message": "Welcome to the Combined API"}
#   ```
# - The `./app` directory from your project root (where Dockerfile is) will be copied to `/app/app` in the image.
#   The CMD `app.main:app` assumes the FastAPI `app` object is in `/app/app/main.py`.
#   Adjust if your project structure or main application file is different.
