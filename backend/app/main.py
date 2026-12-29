from dotenv import load_dotenv
from fastapi import FastAPI

# Load environment variables before initializing application components.
load_dotenv()

from app.routers import agent, chat, geocoding, health, outing, places

app = FastAPI(
    title="PlaceExplorer AI Backend",
    description="AI-powered place discovery assistant",
    version="0.1.0",
)

app.include_router(health.router)
app.include_router(chat.router)
app.include_router(agent.router)
app.include_router(geocoding.router)
app.include_router(outing.router)
app.include_router(places.router)
