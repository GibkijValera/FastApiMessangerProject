import asyncio
import http
import uuid
from typing import List, Set
from fastapi import WebSocket, Depends, APIRouter, status, WebSocketDisconnect
from fastapi.exceptions import HTTPException
from redis_manager.redis import redis_manager
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from databases.databases import ChatMember, get_db
from auth.validation import get_current_user_ws
import json


class ConnectionManager:
    def __init__(self):
        self.active_connections: dict[str, WebSocket] = {} #словарь {uuid : websocket}
        self.active_sessions: dict[int, Set[str]] = {} #cловарь {user_id: Set[uuid]}
        self._lock = asyncio.Lock()

    async def add_new_chat(self, user_ids: List[int], chat_id: int):
        async with self._lock:
            online_users = [user_id for user_id in user_ids if self.active_sessions.get(user_id)]
            # Подписку делаем под блокировкой, чтобы она не могла врезаться
            # между "пользователь отключился" и "отписали его от Redis"
            await redis_manager.subscribe_users_to_chat(online_users, chat_id)

    async def connect(self, websocket: WebSocket, db: AsyncSession, user_id: int):
        session = uuid.uuid4().hex
        # Список чатов готовим до блокировки, чтобы не держать её во время БД-запроса
        chat_ids = await self.get_user_chats_from_db(user_id, db)
        async with self._lock:
            self.active_connections[session] = websocket
            sessions = self.active_sessions.get(user_id)
            if sessions:
                # Пользователь уже онлайн в другой вкладке — подписки в Redis уже есть
                sessions.add(session)
            else:
                # Подписываем на все чаты прямо под блокировкой, чтобы параллельный disconnect последней сессии не мог
                # отписать пользователя уже после этой подписки
                self.active_sessions[user_id] = {session}
                await redis_manager.subscribe_user_to_chats(user_id, chat_ids)
        return session

    async def disconnect(self, user_id: int, session: str):
        async with self._lock:
            if session in self.active_connections:
                del self.active_connections[session]
            sessions = self.active_sessions.get(user_id)
            if sessions and session in sessions:
                sessions.remove(session)
                if not sessions:
                    # Теперь удаляем целиком
                    del self.active_sessions[user_id]
                    user_chats_key = f"user:{user_id}:chats"
                    chat_keys = await redis_manager.get_client().smembers(user_chats_key)
                    chat_ids = [int(chat_key.split(":")[1]) for chat_key in chat_keys]
                    if chat_ids:
                        await redis_manager.unsubscribe_user_from_chats(user_id, chat_ids)

    async def send_notify(self, chat_id: int, message_data: dict):
        subscribers = await redis_manager.get_chat_subscribers(chat_id)
        async with self._lock:
            # Снапшот, чтобы не было гонки
            snapshot: dict[int, list[str]] = {
                user_id: list(self.active_sessions[user_id])
                for user_id_str in subscribers
                if (user_id := int(user_id_str)) in self.active_sessions
            }
        for user_id, sessions in snapshot.items():
            for session in sessions:
                try:
                    data = json.dumps(message_data)
                    await self.active_connections[session].send_text(data)
                except Exception:
                    await self.disconnect(user_id, session)

    async def get_user_chats_from_db(self, user_id: int, db: AsyncSession) -> list[int]:
        request = select(ChatMember.chat_id).where(ChatMember.user_id == user_id)
        result = await db.execute(request)
        ans = result.scalars().all()
        return ans


manager = ConnectionManager()

ws_router = APIRouter(prefix="/ws", tags=["WebSocket"])


@ws_router.websocket("/")
async def websocket_endpoint(
        websocket: WebSocket,
        db: AsyncSession = Depends(get_db)
):
    user_id = None
    session = None
    try:
        await websocket.accept()
        user_id = await get_current_user_ws(websocket)

        if not user_id:
            await websocket.close(code=4001, reason="Unauthorized")
            return
        print("Starting Connection")
        session = await manager.connect(websocket, db, user_id)
        print(f"User {user_id} connected successfully via Cookies")
        while True:
            data = await websocket.receive_text()
            try:
                message_data = json.loads(data)
            except json.JSONDecodeError:
                pass

    except WebSocketDisconnect:
        print(f"User {user_id} disconnected normally")

    except Exception as e:
        print(f"Something went wrong with user {user_id}: {e}")

    finally:
        if session and user_id:
            await manager.disconnect(user_id, session)

