import uvicorn
from fastapi import FastAPI, Depends, Request
from fastapi.responses import RedirectResponse
from contextlib import asynccontextmanager
from users.users import users_router
from chats.chats import chats_router
from auth.auth import auth_router
from auth.validation import RedirectException
from friends.friends import friends_router
from media.nginx_sim import media_router
from redis_manager.redis import redis_manager
from root import root_router
from websocket.ws import ws_router
from html_res.html import html_router
from learning.learning import learning_router
from course.course import course_router
@asynccontextmanager
async def lifespan(app: FastAPI()):
    await redis_manager.connect()
    await redis_manager.clear_online_state()
    yield
    await redis_manager.disconnect()


app = FastAPI(lifespan=lifespan)
app.include_router(users_router)
app.include_router(chats_router)
app.include_router(auth_router)
app.include_router(friends_router)
app.include_router(media_router)
app.include_router(root_router)
app.include_router(ws_router)
app.include_router(html_router)
app.include_router(learning_router)
app.include_router(course_router)
@app.exception_handler(RedirectException)
async def redirect_to_auth_handler(request: Request, exc: RedirectException):
    return RedirectResponse(url=exc.url, status_code=302)

if __name__ == "__main__":
    uvicorn.run("main:app", host="127.0.0.1", port=8000, reload=True)
