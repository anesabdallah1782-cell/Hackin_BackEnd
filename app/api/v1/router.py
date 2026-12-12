from fastapi import APIRouter

from app.api.v1.endpoints import auth, events, leaderboard, meta, suggestions, users

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(users.router)
api_router.include_router(events.router)
api_router.include_router(leaderboard.router)
api_router.include_router(leaderboard.points_router)
api_router.include_router(meta.router)
api_router.include_router(suggestions.router)
