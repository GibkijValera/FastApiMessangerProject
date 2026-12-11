from fastapi import APIRouter, Depends, Path, Query, Request, UploadFile, File
import base64
import mimetypes
import uuid
from pathlib import Path as PathLib
from asyncio import gather
from media.MediaInfo import validate_file_type, ALLOWED_PICTURE_TYPE, get_ext, create_photo_preview
from media.pictures import default_chat_avatar, default_chat_avatar_name, default_chat_avatar_preview, default_chat_avatar_preview_name
from fastapi import HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import or_
from databases.databases import get_db, UserModel, ChatModel, ChatMember, MessageModel, ChatAvatarModel, PictureModel
from sqlalchemy import select, update, delete, func, and_, insert
from typing import List, Set
from auth.validation import get_current_user
from chats.messages.messages import messages_router
from core.core import templates
from websocket.ws import manager
chats_router = APIRouter(prefix="/chats", tags=["chats"])
chats_router.include_router(messages_router)

class SetChatSchema(BaseModel):
    members_id: Set[int] = Field(min_length=2, max_length=15)
    name: None | str = Field(min_length=1, max_length=64)


@chats_router.get("")
async def chat_page(request: Request, user_id: int = Depends(get_current_user)):
    return templates.TemplateResponse("chats.html", {"request": request, "title": "Чаты"})


@chats_router.post("/create")
async def create_chat(schema: SetChatSchema, owner_id: int = Depends(get_current_user),
                      db: AsyncSession = Depends(get_db)):
    for member in schema.members_id:
        result = await db.execute(select(UserModel).where(UserModel.id == member))
        if not result.scalar_one_or_none():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"User {member} does not exist"
            )

    # Если нет имени, формируем default
    if not schema.name:
        result = await db.execute(select(UserModel.name).where(UserModel.id == owner_id))
        name = result.scalar_one_or_none()
        schema.name = name + " chat"
    new_chat = ChatModel(
        is_private=False,
        name=schema.name,
        status="opened"
    )
    db.add(new_chat)
    await db.flush()
    # Записываем владельца
    ownership = ChatMember(user_id=owner_id, chat_id=new_chat.id, role="owner")
    db.add(ownership)
    # Далее всех остальных
    for member in schema.members_id:
        if member == owner_id:
            continue
        new_chat_member = ChatMember(user_id=member, chat_id=new_chat.id, role="member")
        db.add(new_chat_member)
    manager.add_new_chat(schema.members_id, new_chat.id)
    await db.commit()
    return {"ok": True, "chat_id": new_chat.id}

@chats_router.get("/private_partners")
async def load_privates(user_id: int = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    request = (
        select(UserModel.id, UserModel.nickname, UserModel.name, UserModel.lastname)
        .join(ChatMember, ChatMember.user_id == UserModel.id)
        .join(ChatModel, ChatModel.id == ChatMember.chat_id)
        .where(ChatModel.is_private, UserModel.id != user_id, ChatModel.id.in_(
            select(ChatMember.chat_id).where(ChatMember.user_id == user_id)
        )
               )
        .distinct()
    )
    users = await db.execute(request)
    result = users.mappings().all()
    return {"ok": True, "partners": result}


@chats_router.patch("/{chat_id}/avatar")
async def set_chat_avatar(file: UploadFile = File(default=None), chat_id: int = Path(ge=1, description="id must be positive"),
                          user_id: int = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    # Проверяем, что чат существует и пользователь в нем админ/владелец
    result = await db.execute(select(ChatMember)
                     .where(ChatMember.chat_id == chat_id,
                            ChatMember.user_id == user_id,
                            ChatMember.role.in_(["admin", "owner"])))
    if not result.scalar_one_or_none():
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN,
                            detail="Chat does not exist or you have no permission")
    filetype = await validate_file_type(file)
    if filetype not in ALLOWED_PICTURE_TYPE:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"File should be correct format"
        )
    # Сохраняем файл и превью
    ext = get_ext(filetype)
    unique_filename = f"{uuid.uuid4().hex}.{ext}"
    filepath = f"pictures/{unique_filename}"
    full_path = PathLib("media") / filepath
    preview_filename = f"{uuid.uuid4().hex}.jpg"
    preview_filepath = f"pictures/{preview_filename}"
    preview_fullpath = PathLib("media") / preview_filepath
    await file.seek(0)
    content = await file.read()
    with open(full_path, "wb") as f:
        f.write(content)
    preview_content = create_photo_preview(content)
    preview_size = len(preview_content)
    with open(preview_fullpath, "wb") as f:
        f.write(preview_content)
    old_avatars_result = await db.execute(
        select(ChatAvatarModel).where(ChatAvatarModel.chat_id == chat_id)
    )
    old_avatars = old_avatars_result.scalars().all()
    old_filepaths = [avatar.filepath for avatar in old_avatars]
    await db.execute(delete(ChatAvatarModel).where(ChatAvatarModel.chat_id == chat_id))
    new_chat_avatar = ChatAvatarModel(
        chat_id=chat_id,
        filename=file.filename or unique_filename,
        filepath=filepath,
        size=file.size,
        placement="avatar"
    )
    new_chat_avatar_preview = ChatAvatarModel(
        chat_id=chat_id,
        filename=file.filename or unique_filename,
        filepath=preview_filepath,
        size=preview_size,
        placement="avatar_preview"
    )
    db.add(new_chat_avatar)
    db.add(new_chat_avatar_preview)
    await db.commit()
    for old_filepath in old_filepaths:
        try:
            old_file = PathLib("media") / old_filepath
            if old_file.is_file():
                old_file.unlink()
        except OSError as e:
            print(f"Error deleting old chat avatar {old_filepath}: {e}")
    return {"ok": True}


@chats_router.get("/{chat_id}/members")
async def get_chat_members(chat_id: int = Path(ge=1), user_id: int = Depends(get_current_user),
                           db: AsyncSession = Depends(get_db)):
    member_result = await db.execute(
        select(ChatMember).where(ChatMember.chat_id == chat_id, ChatMember.user_id == user_id)
    )
    if not member_result.scalar_one_or_none():
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You are not in this chat")

    members_result = await db.execute(
        select(ChatMember.user_id, ChatMember.role, UserModel.nickname)
        .join(UserModel, UserModel.id == ChatMember.user_id)
        .where(ChatMember.chat_id == chat_id)
    )
    role_order = {"owner": 0, "admin": 1, "member": 2}
    members = [
        {"user_id": row.user_id, "nickname": row.nickname, "role": row.role}
        for row in members_result.all()
    ]
    members.sort(key=lambda m: (role_order.get(m["role"], 3), m["nickname"] or ""))

    my_role = next((m["role"] for m in members if m["user_id"] == user_id), None)
    return {"ok": True, "members": members, "my_role": my_role}


@chats_router.get("/{chat_id}/avatar/previews")
async def get_chat_avatar_preview(chat_id: int = Path(ge=1), user_id: int = Depends(get_current_user),
                                  db: AsyncSession = Depends(get_db)):
    member_result = await db.execute(
        select(ChatMember).where(ChatMember.chat_id == chat_id, ChatMember.user_id == user_id)
    )
    if not member_result.scalar_one_or_none():
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You are not in this chat")

    avatar_result = await db.execute(
        select(ChatAvatarModel.filepath, ChatAvatarModel.filename)
        .where(ChatAvatarModel.chat_id == chat_id, ChatAvatarModel.placement == "avatar_preview")
        .limit(1)
    )
    avatar = avatar_result.first()
    if avatar:
        fullpath = PathLib("media") / avatar.filepath
        mime = "image/jpeg"
        filename = avatar.filename
    else:
        fullpath = PathLib("media") / default_chat_avatar_preview
        mime = mimetypes.guess_type(default_chat_avatar_preview_name)[0] or "image/jpeg"
        filename = default_chat_avatar_preview_name

    if not fullpath.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Avatar preview file missing")

    data_bytes = fullpath.read_bytes()
    b64 = base64.b64encode(data_bytes).decode()
    return {"ok": True, "data": f"data:{mime};base64,{b64}", "name": filename}


@chats_router.get("/search_people")
async def search_people(search_str: str, user_id: int = Depends(get_current_user),
                        db: AsyncSession = Depends(get_db),
                        limit: int = Query(default=20, ge=1, le=100),
                        offset: int = Query(default=0, ge=0)):
    search_str = search_str.strip()
    only_nickname = False
    if search_str.startswith('@'):
        only_nickname = True
        search_str = search_str[1:].strip()
    if not search_str:
        return {"ok": True, "people": []}
    pattern = f"{search_str}%"
    if only_nickname:
        condition = UserModel.nickname.ilike(pattern)
    else:
        condition = or_(
            UserModel.nickname.ilike(pattern),
            UserModel.lastname.ilike(pattern),
            UserModel.name.ilike(pattern),
        )
    people_list = select(
        UserModel.id, UserModel.nickname, UserModel.name, UserModel.lastname
    ).where(condition, UserModel.id != user_id).limit(limit).offset(offset)
    result = await db.execute(people_list)
    return {"ok": True, "people": result.mappings().all()}


@chats_router.get("/load")
async def load_all_chats(user_id: int = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    chats_query = (
        select(ChatMember.chat_id, ChatModel.name, ChatModel.is_private)
        .join(ChatModel, ChatMember.chat_id == ChatModel.id)
        .where(ChatMember.user_id == user_id)
    )
    chats_result = await db.execute(chats_query)
    chats_rows = chats_result.all()

    if not chats_rows:
        return {"ok": True, "chat_list": []}

    chat_ids = [row[0] for row in chats_rows]
    subquery = (
        select(
            MessageModel.chat_id,
            func.max(MessageModel.id).label('max_msg_id')
        )
        .where(MessageModel.chat_id.in_(chat_ids))
        .group_by(MessageModel.chat_id)
        .subquery()
    )

    last_messages_query = (
        select(MessageModel.chat_id, MessageModel.text, MessageModel.user_id, MessageModel.sent_at)
        .join(subquery, and_(
            MessageModel.chat_id == subquery.c.chat_id,
            MessageModel.id == subquery.c.max_msg_id
        ))
    )

    messages_result = await db.execute(last_messages_query)
    last_msg_map = {}
    for row in messages_result.all():
        last_msg_map[row.chat_id] = {
            "text": row.text,
            "user_id": row.user_id,
            "sent_at": row.sent_at.isoformat() if row.sent_at else None
        }
    avatars_result = await db.execute(
        select(ChatAvatarModel.chat_id, ChatAvatarModel.placement, ChatAvatarModel.filepath)
        .where(ChatAvatarModel.chat_id.in_(chat_ids))
    )
    chat_avatar_map = {}
    chat_avatar_preview_map = {}
    for row in avatars_result.all():
        if row.placement == "avatar_preview":
            chat_avatar_preview_map[row.chat_id] = row.filepath
        else:
            chat_avatar_map[row.chat_id] = row.filepath

    # Аватары собеседников для личных чатов: chat_id -> user_id партнера
    partner_ids_result = await db.execute(
        select(ChatMember.chat_id, ChatMember.user_id)
        .where(ChatMember.chat_id.in_(chat_ids), ChatMember.user_id != user_id)
    )
    chat_partner_map = {}
    for row in partner_ids_result.all():
        chat_partner_map.setdefault(row.chat_id, row.user_id)

    loaded_chats = []

    for row in chats_rows:
        chat_id, chat_name_db, is_private = row
        final_chat_name = chat_name_db
        chat_partner_user_id = None
        if is_private:
            user_res = await db.execute(
                select(UserModel.nickname)
                .join(ChatMember, ChatMember.user_id == UserModel.id)
                .where(ChatMember.chat_id == chat_id, UserModel.id != user_id)
            )
            final_chat_name = user_res.first().nickname
            chat_partner_user_id = chat_partner_map.get(chat_id)
        last_msg = last_msg_map.get(chat_id)

        # Аватар чата: для группового — аватар чата, для личного — аватар партнера
        chat_avatar = chat_avatar_map.get(chat_id)
        chat_avatar_preview = chat_avatar_preview_map.get(chat_id)
        if is_private and chat_partner_user_id is not None:
            partner_avatar_result = await db.execute(
                select(PictureModel.filepath)
                .where(PictureModel.owner_id == chat_partner_user_id,
                       PictureModel.placement == "avatar")
                .limit(1)
            )
            partner_avatar = partner_avatar_result.scalar_one_or_none()
            if partner_avatar:
                chat_avatar = partner_avatar
            partner_preview_result = await db.execute(
                select(PictureModel.filepath)
                .where(PictureModel.owner_id == chat_partner_user_id,
                       PictureModel.placement == "avatar_preview")
                .limit(1)
            )
            partner_preview = partner_preview_result.scalar_one_or_none()
            if partner_preview:
                chat_avatar_preview = partner_preview

        loaded_chats.append({
            "chat_id": chat_id,
            "chat_name": final_chat_name,
            "is_private": is_private,
            "last_message": last_msg,
            "avatar": chat_avatar,
            "avatar_preview": chat_avatar_preview,
            "partner_user_id": chat_partner_user_id
        })

    return {
        "ok": True,
        "chat_list": loaded_chats
    }

class PatchChatSchema(BaseModel):
    name: None | str = Field(min_length=1, max_length=64)


@chats_router.patch("/{chat_id}/settings")
async def change_chat_settings(schema: PatchChatSchema, user_id: int = Depends(get_current_user),
                               chat_id: int = Path(ge=1, description="id must be positive"),
                               db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(ChatModel).join(ChatMember, ChatMember.chat_id == ChatModel.id)
                              .where(ChatModel.id == chat_id, ChatMember.user_id == user_id,
                                     ChatMember.role != "member"))
    data = result.scalar_one_or_none()
    if not data:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Permission denied"
        )

    if schema.name:
        data.name = schema.name

    await db.commit()
    return {"ok": True}


class ChangeRole(BaseModel):
    is_admin: bool


@chats_router.patch("/{chat_id}/settings/roles/{user_id}")
async def change_role(schema: ChangeRole, owner_id: int = Depends(get_current_user), chat_id: int = Path(ge=1),
                      user_id: int = Path(ge=1),
                      db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(ChatMember)
                              .where(ChatMember.user_id == owner_id,
                                     ChatMember.chat_id == chat_id, ChatMember.role == "owner"))
    data = result.scalar_one_or_none()
    if not data:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Permission denied"
        )
    if user_id == owner_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Сan not make the owner an admin"
        )
    result = await db.execute(select(ChatMember).where(ChatMember.user_id == user_id, ChatMember.chat_id == chat_id))
    if not result.scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not in chat"
        )
    await db.execute(update(ChatMember).where(ChatMember.user_id == user_id, ChatMember.chat_id == chat_id)
                     .values(role="admin" if schema.is_admin else "member"))
    await db.commit()
    return {"ok": True}


@chats_router.delete("/{chat_id}")
async def delete_chat(owner_id: int = Depends(get_current_user),
                      chat_id: int = Path(ge=1), db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(ChatMember)
                              .where(ChatMember.user_id == owner_id,
                                     ChatMember.chat_id == chat_id, ChatMember.role == "owner"))
    data = result.scalar_one_or_none()
    if not data:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Permission denied"
        )
    await db.execute(delete(ChatModel).where(ChatModel.id == chat_id))
    await db.commit()
    return {"ok": True}
