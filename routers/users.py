from fastapi import APIRouter, status
from schemas.user import CreateUser
from controllers import user

router = APIRouter()

@router.post("/", response_model=CreateUser, status_code=status.HTTP_201_CREATED)
async def create_user(newUser:CreateUser):
    return await user.create_user(newUser)

@router.get("/", response_model=list[CreateUser])
async def get_all_users():
    return await user.get_all_users()