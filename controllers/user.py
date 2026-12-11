from fastapi import FastAPI, status, Query, Request
from schemas import user

users = [

]

async def create_user(newUser : user.CreateUser):
    user.append(newUser)
    return newUser