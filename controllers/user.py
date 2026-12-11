from fastapi import FastAPI, status, Query, Request
from schemas import user

users = [
    {
        "username":"adin the legend"
    }
]

async def create_user(newUser : user.CreateUser):
    users.append(newUser)
    return newUser


async def get_all_users():
    return users