from fastapi import FastAPI, status, Query, Request
from routers import users

app = FastAPI()

app.include_router(router = users.router)

