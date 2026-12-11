from fastapi import APIRouter, Request
from auth.validation import get_current_user
from fastapi import Depends
from core.core import templates
html_router = APIRouter()


@html_router.get("/index.html")
async def index(request: Request, user_id=Depends(get_current_user)):
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={"title": ""}
    )

@html_router.get("/chats.html")
async def chats(request: Request, user_id=Depends(get_current_user)):
    return templates.TemplateResponse(
        request=request,
        name="chats.html",
        context={"title": ""}
    )

@html_router.get("/profile.html")
async def profile(request: Request, user_id=Depends(get_current_user)):
    return templates.TemplateResponse(
        request=request,
        name="profile.html",
        context={"title": ""}
    )

@html_router.get("/user.html")
async def user_page(request: Request, user_id=Depends(get_current_user)):
    return templates.TemplateResponse(
        request=request,
        name="user.html",
        context={"title": ""}
    )

@html_router.get("/learning.html")
async def learning(request: Request, user_id=Depends(get_current_user)):
    return templates.TemplateResponse(
        request=request,
        name="learning.html",
        context={"title": ""}
    )

@html_router.get("/settings.html")
async def settings(request: Request, user_id=Depends(get_current_user)):
    return templates.TemplateResponse(
        request=request,
        name="settings.html",
        context={"title": ""}
    )