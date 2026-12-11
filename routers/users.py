from fastapi import APIRouter, status
from schemas import user
from controllers import user

router = APIRouter()

@router.post("/")
async def create_user(newUser:user.CreateUser):
    return create_user(newUser)