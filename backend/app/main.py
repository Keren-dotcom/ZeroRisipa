from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import get_settings
from app.routers import (
    auth,
    cooking_history,
    custom_filters,
    favorites,
    health,
    ingredients,
    pantry,
    recipes,
)

settings = get_settings()

app = FastAPI(title="ZeroRisipa API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health.router)
app.include_router(auth.router)
app.include_router(ingredients.router)
app.include_router(pantry.router)
app.include_router(recipes.router)
app.include_router(custom_filters.router)
app.include_router(favorites.router)
app.include_router(cooking_history.router)
