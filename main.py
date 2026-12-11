from fastapi import FastAPI, status, Query, Request
from routers import users

app = FastAPI()

app.include_router(router = users.router, prefix="/user")

@app.get("/health")
def get_health():
    return {
        "success" : "app running"
    }