# main.py
# Axiom Backend - Live Integration: Telegram Bot
# This is the feature-complete backend with a live webhook to function as a Telegram Bot.

import os
import random
import httpx
import base64
import logging
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from typing import List, Optional, Dict
from datetime import datetime, timedelta

# Configure basic logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

# --- Live API & Bot Configuration ---
# IMPORTANT: Keys and tokens for live services.
# In a production environment, load these from environment variables.
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
if not GEMINI_API_KEY:
    logging.warning("GEMINI_API_KEY environment variable not set. Using placeholder.")
    GEMINI_API_KEY = "YOUR_GEMINI_API_KEY_HERE" # Placeholder
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
if not TELEGRAM_BOT_TOKEN:
    logging.warning("TELEGRAM_BOT_TOKEN environment variable not set. Using placeholder.")
    TELEGRAM_BOT_TOKEN = "YOUR_TELEGRAM_BOT_TOKEN_HERE" # Placeholder

GEMINI_API_URL = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-pro:generateContent?key={GEMINI_API_KEY}"
TELEGRAM_API_URL = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}"


# --- Pydantic Models ---
class BusinessInfo(BaseModel):
    name: str
    address: str
    phone: str
    category: str

class VibeSelection(BaseModel):
    vibe_name: str
    voice_protocol: str

class Mission(BaseModel):
    primary_objective: str

class Post(BaseModel):
    id: int
    content: str
    platform: str
    status: str
    scheduled: str
    engagement: str

class DashboardStats(BaseModel):
    posts_this_week: int
    total_engagement: str
    new_followers: str
    reviews_handled: int

class AnalyticsDataPoint(BaseModel):
    date: str
    engagement: int

class AnalyticsChart(BaseModel):
    title: str = "Engagement Analytics"
    data: List[AnalyticsDataPoint]

class VisualContentRequest(BaseModel):
    business_id: int
    prompt: str

class VisualContentResponse(BaseModel):
    new_asset_url: str
    message: str

class BusinessDigitalTwin(BaseModel):
    id: int
    business_info: BusinessInfo
    vibe_selection: VibeSelection
    mission: Mission
    asset_urls: List[str] = []
    post_history: List[Post] = []
    mock_customer_profiles: List[str] = [
        "Loves desserts, lives nearby, shops on weekends",
        "Follows local food bloggers",
        "Engaged with last 3 posts"
    ]
    telegram_chat_id: Optional[int] = None

    class Config:
        from_attributes = True

class TelegramChat(BaseModel):
    id: int

class TelegramMessage(BaseModel):
    chat: TelegramChat
    text: Optional[str] = None

class TelegramUpdate(BaseModel):
    update_id: int
    message: Optional[TelegramMessage] = None

# --- Mock Database ---
mock_db: List[BusinessDigitalTwin] = []
def initialize_mock_database():
    mock_db.clear() # Clear existing data

    # Business 1: With a Telegram Chat ID
    business1_info = BusinessInfo(name="The Sweet Spot", address="123 Main St, Anytown, USA", phone="555-0101", category="Bakery")
    business1_vibe = VibeSelection(vibe_name="Friendly & Warm", voice_protocol="Casual and inviting, use emojis often.")
    business1_mission = Mission(primary_objective="Delight customers with fresh pastries and a smile.")
    business1 = BusinessDigitalTwin(
        id=1,
        business_info=business1_info,
        vibe_selection=business1_vibe,
        mission=business1_mission,
        asset_urls=["http://example.com/sweet_spot_logo.png", "http://example.com/cupcake_special.jpg"],
        post_history=[], # Example post history can be added later
        mock_customer_profiles=[
            "Loves chocolate cakes, active on Instagram",
            "Local resident, orders birthday cakes annually",
            "Follows #AnytownFoodies"
        ],
        telegram_chat_id=123456789 # Pre-assigned for testing
    )
    mock_db.append(business1)

    # Business 2: Without a Telegram Chat ID
    business2_info = BusinessInfo(name="QuickFix Tech Repair", address="456 Tech Ave, Circuit City, USA", phone="555-0202", category="Electronics Repair")
    business2_vibe = VibeSelection(vibe_name="Efficient & Knowledgeable", voice_protocol="Professional and direct, focus on solutions.")
    business2_mission = Mission(primary_objective="Provide fast and reliable tech repair services.")
    business2 = BusinessDigitalTwin(
        id=2,
        business_info=business2_info,
        vibe_selection=business2_vibe,
        mission=business2_mission,
        asset_urls=["http://example.com/quickfix_logo.png"],
        post_history=[],
        mock_customer_profiles=[
            "Student with a broken laptop",
            "Small business owner needing urgent phone repair",
            "Gadget enthusiast"
        ],
        telegram_chat_id=None # No pre-assigned chat ID
    )
    mock_db.append(business2)

    logging.info(f"Mock database initialized with {len(mock_db)} businesses.")

# --- FastAPI App Initialization ---
app = FastAPI(title="Axiom Backend API", version="4.0.0 (Telegram Live)")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"]
)

# --- AI Engine Logic & Helpers ---
async def call_gemini_api(prompt: str) -> str:
    payload = {
        "contents": [{
            "parts": [{"text": prompt}]
        }]
    }
    headers = {"Content-Type": "application/json"}

    # Check if API key is a placeholder, if so, return a mock response
    if "YOUR_GEMINI_API_KEY_HERE" in GEMINI_API_KEY:
        logging.info("Using mock AI response because GEMINI_API_KEY is a placeholder.")
        return f"Mock AI Response: Processed prompt - '{prompt[:50]}...'"

    async with httpx.AsyncClient() as client:
        try:
            response = await client.post(GEMINI_API_URL, json=payload, headers=headers)
            response.raise_for_status()  # Raise an exception for bad status codes (4xx or 5xx)

            data = response.json()

            # Safely access the generated text
            # Path: response.json()['candidates'][0]['content']['parts'][0]['text']
            candidates = data.get('candidates')
            if candidates and isinstance(candidates, list) and len(candidates) > 0:
                content = candidates[0].get('content')
                if content and isinstance(content, dict):
                    parts = content.get('parts')
                    if parts and isinstance(parts, list) and len(parts) > 0:
                        text_response = parts[0].get('text')
                        if text_response:
                            return text_response

            # If the expected structure isn't found
            logging.error(f"Error: AI response format not recognized or empty. Response: {data}")
            return "Error: AI response format not recognized or empty."

        except httpx.HTTPStatusError as e:
            logging.error(f"Gemini API request failed with status {e.response.status_code}: {e.response.text}")
            return "Error: Could not get response from AI due to server error."
        except httpx.RequestError as e:
            logging.error(f"Error making request to Gemini API: {e}")
            return "Error: Could not connect to AI service."
        except Exception as e:
            logging.error(f"An unexpected error occurred while calling Gemini API: {e}")
            return "Error: An unexpected error occurred while contacting AI."

async def handle_chatbot_logic(message_text: str, business: BusinessDigitalTwin) -> str:
    prompt = f'''
    You are Axiom's chatbot brain for the business '{business.business_info.name}'. A customer sent: "{message_text}".
    Business Info: Address is {business.business_info.address}, Phone is {business.business_info.phone}.
    Your task: Determine intent and generate a helpful reply.
    - If 'faq_query' (hours, location), answer directly.
    - If 'order_intent', ask clarifying questions.
    - If 'complaint' or 'praise', state you will pass the message to the owner.
    - If 'unclear', ask them to rephrase.
    Generate only the reply text.
    '''
    return await call_gemini_api(prompt)

async def send_telegram_message(chat_id: int, text: str):
    url = f"{TELEGRAM_API_URL}/sendMessage" # Escaped
    payload = {"chat_id": chat_id, "text": text}
    async with httpx.AsyncClient() as client:
        try:
            response = await client.post(url, json=payload)
            response.raise_for_status()
            logging.info(f"Successfully sent message to chat_id: {chat_id}")
        except httpx.HTTPStatusError as e:
            logging.error(f"Error sending Telegram message to chat_id {chat_id}: {e.response.text}")
        except Exception as e:
            logging.error(f"An unexpected error occurred while sending Telegram message to chat_id {chat_id}: {e}")

# --- API Endpoints ---
@app.on_event("startup")
async def startup_event():
    initialize_mock_database()
    logging.info("Server started. Ensure your Telegram webhook is set.")

@app.post("/telegram/webhook")
async def handle_telegram_webhook(update: TelegramUpdate):
    try:
        if not update.message or not update.message.text:
            logging.info("Received an update without a message or message text.")
            return {"status": "ok", "message": "not a text message or no message object"}

        chat_id = update.message.chat.id
        incoming_text = update.message.text
        logging.info(f"Received message from Telegram chat_id {chat_id}: '{incoming_text}'")

        # Find business by telegram_chat_id
        business = next((b for b in mock_db if b.telegram_chat_id == chat_id), None)

        if not business:
            logging.info(f"No business directly found for chat_id {chat_id}. Attempting to find an unassigned business.")
            unassigned_business = next((b for b in mock_db if b.telegram_chat_id is None), None)
            if unassigned_business:
                unassigned_business.telegram_chat_id = chat_id
                business = unassigned_business
                logging.info(f"Associated chat_id {chat_id} with business ID {business.id} ('{business.business_info.name}').")
                await send_telegram_message(chat_id, f"Hello! This chat is now associated with '{business.business_info.name}'. How can I help you today?")
            else:
                logging.warning(f"No business found for chat_id {chat_id} and no unassigned businesses available.")
                await send_telegram_message(chat_id, "Sorry, this bot is not configured for a business yet, or all businesses are already assigned.")
                return Response(status_code=200)
        else:
            logging.info(f"Found business '{business.business_info.name}' for chat_id {chat_id}.")

        reply_text = await handle_chatbot_logic(incoming_text, business)
        await send_telegram_message(chat_id, reply_text)
        return Response(status_code=200)

    except Exception as e:
        logging.error(f"Unexpected error in handle_telegram_webhook: {e}", exc_info=True)
        # Try to send a generic error message to the user if chat_id is available
        if 'chat_id' in locals() and chat_id: # locals() check if chat_id was defined
            try:
                await send_telegram_message(chat_id, "Sorry, an error occurred while processing your request.")
            except Exception as send_e:
                logging.error(f"Failed to send error message to Telegram chat_id {chat_id}: {send_e}", exc_info=True)
        return Response(status_code=200) # Always return 200 to Telegram to avoid retries

# To run: uvicorn main:app --reload
