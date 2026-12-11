import uuid
import mimetypes
from typing import Annotated, List
from fastapi.responses import FileResponse
from fastapi import APIRouter, Depends, Path, UploadFile, File, Form, Query
from fastapi import HTTPException, status
from media.MediaInfo import validate_file_type, create_photo_preview
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, delete, update, case
from sqlalchemy.orm import aliased
from media.MediaInfo import MAX_FILE_SIZE, MAX_TOTAL_SIZE, get_ext, MEDIA_ROOT, FORBIDDEN_CONTENT_TYPE, ALLOWED_PICTURE_TYPE
from media.pictures import default_avatar, default_avatar_name, default_preview, default_preview_name
from auth.validation import get_current_user
from databases.databases import get_db, UserModel, ChatMember, ChatModel, MessageModel, AttachmentModel, PictureModel
from pathlib import Path as PathLib
from websocket.ws import manager
from PIL import Image, ImageOps
from io import BytesIO
import base64
users_router = APIRouter(prefix="/users", tags=["users"])


@users_router.post("/id/{user2_id}/message")
async def lazy_creation_chat(text: Annotated[str | None, Form()],  files: List[UploadFile] = File(default=None),
                             user2_id: int = Path(ge=1), user_id: int = Depends(get_current_user),
                             db: AsyncSession = Depends(get_db)):
    if files is None:
        files = []
    if text is None:
        text = ""
    if not files and not text:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Message must contain text or attachments")
    result = await db.execute(select(UserModel.id).where(UserModel.id == user2_id))
    print("fff")
    if not result.scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    if user_id == user2_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot create chat with yourself")
    cm1 = aliased(ChatMember)
    cm2 = aliased(ChatMember)
    request = (
        select(ChatModel.id)
        .join(cm1, ChatModel.id == cm1.chat_id)
        .join(cm2, ChatModel.id == cm2.chat_id)
        .where(
            ChatModel.is_private == True,
            cm1.user_id == user_id,
            cm2.user_id == user2_id
        )
    )
    result = await db.execute(request)
    existing_chat = result.scalar_one_or_none()
    if existing_chat:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"message": "chat already exists", "chat_id": existing_chat.id}
        )
    total_size = 0
    for file in files:
        if file.size is None or file.size > MAX_FILE_SIZE:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail=f"File too large. Max size is {MAX_FILE_SIZE // (1024 * 1024)} MB"
            )
        if file.content_type in FORBIDDEN_CONTENT_TYPE:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="File type not allowed"
            )
        total_size += file.size
    print("fff")
    if total_size > MAX_TOTAL_SIZE:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"Total files size too large. Max total size is {MAX_TOTAL_SIZE // (1024 * 1024)} MB"
        )
    new_chat = ChatModel(
        is_private=True,
        name=None,
        status="opened"
    )
    db.add(new_chat)
    await db.flush()
    new_message = MessageModel(user_id=user_id, chat_id=new_chat.id, text=text)
    db.add(new_message)
    await db.flush()
    member1 = ChatMember(chat_id=new_chat.id, user_id=user_id, role="member")
    member2 = ChatMember(chat_id=new_chat.id, user_id=user2_id, role="member")
    db.add(member1)
    db.add(member2)
    attachment_ids = []
    attachments = []
    data = {
        "action": "send",
        "user_id": user_id,
        "chat_id": new_chat.id,
        "text": text,
        "time": new_message.sent_at.isoformat(),
        "id": new_message.id
    }
    for file in files:
        ext = PathLib(file.filename).suffix.lower() if file.filename else ""
        unique_filename = f"{uuid.uuid4().hex}{ext}"
        filepath = f"attachments/{unique_filename}"
        full_path = PathLib("media") / filepath
        with open(full_path, "wb") as f:
            f.write(await file.read())
        attachment = AttachmentModel(
            message_id=new_message.id,
            filename=file.filename or unique_filename,
            filepath=filepath,
            content_type=file.content_type,
            size=file.size
        )
        db.add(attachment)
        attachment_ids.append(attachment.id)
        attachments.append({"id": attachment.id, "filename": attachment.filename, "content_type": attachment.content_type})
    await db.commit()
    await manager.add_new_chat(chat_id=new_chat.id, user_ids=[user_id, user2_id])
    data["attachments"] = attachments
    await manager.send_notify(chat_id=new_chat.id, message_data=data)
    return {"ok": True, "chat_id": new_chat.id, "message_id": new_message.id, "uploaded_files": attachment_ids}


class PatchUserProfileSchema(BaseModel):
    name: str = Field(min_length=1, max_length=32)
    lastname: str = Field(min_length=1, max_length=32)
    bio: None | str = Field(max_length=255)


@users_router.patch("/profile")
async def patch_user_profile(schema: PatchUserProfileSchema, user_id: int = Depends(get_current_user),
                             db: AsyncSession = Depends(get_db)):
    result = await db.execute(update(UserModel).where(UserModel.id == user_id)
                              .values(name=schema.name, lastname=schema.lastname, bio=schema.bio))
    if result.rowcount == 0:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No profile found"
        )
    await db.commit()
    return{"ok": True}


@users_router.delete("/profile")
async def delete_user_profile(user_id: int = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    result = await db.execute(delete(UserModel).where(UserModel.id == user_id))
    if result.rowcount == 0:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No account found"
        )
    await db.commit()
    return {"ok": True}


@users_router.get("/me")
async def get_me(user_id: int = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(UserModel).where(UserModel.id == user_id))
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    return {
        "ok": True,
        "user_id": user.id,
        "nickname": user.nickname,
        "name": user.name,
        "lastname": user.lastname,
        "bio": user.bio,
        "email": user.email
    }


@users_router.get("/profile")
async def get_user_profile(user_id: int = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(UserModel).where(UserModel.id == user_id))
    data = result.scalar_one_or_none()
    if not data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No profile found"
        )
    return {
        "ok": True,
        "id": data.id,
        "name": data.name,
        "lastname": data.lastname,

        "bio": data.bio,
        "email": data.email
    }


@users_router.delete("/profile/pictures/avatar")
async def delete_avatar(user_id: int = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    result = await db.execute(delete(PictureModel).where(PictureModel.owner_id == user_id, PictureModel.placement == "avatar"))
    if result.rowcount == 0:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Nothing found or you have no permission"
        )
    await db.commit()
    return {"ok": True}


@users_router.post("/profile/pictures/wall")
async def upload_wall_photo(file: UploadFile = File(default=None), user_id: int = Depends(get_current_user),
                            db: AsyncSession = Depends(get_db)):
    filetype = await validate_file_type(file)
    if filetype not in ALLOWED_PICTURE_TYPE:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"File should be correct format"
        )
    ext = get_ext(filetype)
    unique_filename = f"{uuid.uuid4().hex}.{ext}"
    filepath = f"pictures/{unique_filename}"
    full_path = PathLib("media") / filepath
    with open(full_path, "wb") as f:
        f.write(await file.read())
    picture = PictureModel(
        filename=file.filename or unique_filename,
        filepath=filepath,
        size=file.size,
        owner_id=user_id,
        placement="wall"
    )
    db.add(picture)
    await db.commit()
    return {"ok": True}


@users_router.get("/id/{user2_id}/pictures/wall")
async def get_wall_photos(user2_id: int = Path(ge=1), user_id: int = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    result = await get_pictures(user2_id, db, "wall")
    return {
        "ok": True,
        "files": [{"id": file.id, "URL": file.filepath} for file in result]
    }


@users_router.get("/profile/pictures/wall")
async def get_profile_wall_photos(user_id: int = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    result = await get_pictures(user_id, db, "wall")
    return {
        "ok": True,
        "files": [{"id": file.id, "URL": file.filepath} for file in result]
    }


@users_router.delete("/profile/pictures/wall/{picture_id}")
async def delete_wall_photo(user_id: int= Depends(get_current_user), db: AsyncSession = Depends(get_db), picture_id: int = Path(ge=1)):
    result = await db.execute(delete(PictureModel).where(PictureModel.owner_id == user_id,
                                                         PictureModel.id == picture_id, PictureModel.placement == "wall"))
    if result.rowcount == 0:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Nothing found or you have no permission"
        )
    await db.commit()
    return{"ok": True}


async def get_pictures(user_id, db: AsyncSession, placement: str):
    result = await db.execute(select(PictureModel).where(PictureModel.owner_id == user_id, PictureModel.placement == placement))
    pictures = result.scalars().all()
    return pictures


@users_router.get("/id/previews")
async def get_avatar_preview(user_ids: List[int] = Query(default=[]), user_id: int = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    unique_ids = list(dict.fromkeys(user_ids))

    db_result = await db.execute(select(PictureModel.owner_id, PictureModel.filepath, PictureModel.filename)
                              .where(PictureModel.owner_id.in_(unique_ids), PictureModel.placement == "avatar_preview"))
    data = db_result.all()
    data_dict = {elem.owner_id: [elem.filepath, elem.filename] for elem in data}

    default_bytes = None
    result = []
    for uid in unique_ids:
        if uid in data_dict:
            fullpath = PathLib(MEDIA_ROOT) / data_dict[uid][0]
            data_bytes = fullpath.read_bytes()
            filename = data_dict[uid][1]
            mime = "image/jpeg"
        else:
            default_path = PathLib(MEDIA_ROOT) / default_preview
            default_bytes = default_path.read_bytes()
            default_mime = mimetypes.guess_type(default_path.name)[0] or "image/webp"
            data_bytes = default_bytes
            mime = default_mime
            filename = default_preview_name
        b64 = base64.b64encode(data_bytes).decode()
        result.append({
            "user_id": uid,
            "name": filename,
            "data": f"data:{mime};base64,{b64}"
        })
    return {"ok": True, "previews": result}


@users_router.get("/profile/pictures/avatar")
async def get_profile_avatar(user_id: int = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    result = await get_pictures(user_id, db, "avatar")
    avatar = next(iter(result), None)
    if avatar:
        return FileResponse(
            path=PathLib(MEDIA_ROOT) / avatar.filepath,
            headers={
                "Content-Disposition": f'inline; filename="{avatar.filename}"'
            }
        )
    else:
        return FileResponse(
            path=PathLib(MEDIA_ROOT) / default_avatar,
            headers={
                "Content-Disposition": f'inline; filename="{default_avatar_name}"'
            }
        )


@users_router.get("/id/{user2_id}/pictures/avatar")
async def get_avatar(user2_id: int = Path(ge=1), user_id: int = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    result = await get_pictures(user2_id, db, "avatar")
    avatar = next(iter(result), None)
    if avatar:
        avatar_path = PathLib(MEDIA_ROOT) / avatar.filepath
        content_type = mimetypes.guess_type(avatar.filename)[0] or "image/webp"
    else:
        avatar_path = PathLib(MEDIA_ROOT) / default_avatar
        content_type = "image/webp"
    return FileResponse(
        path=avatar_path,
        media_type=content_type,
        headers={
            "Content-Disposition": f'inline; filename="{avatar.filename if avatar else default_avatar_name}"'
        }
    )


@users_router.post("/profile/pictures/avatar")
async def upload_avatar(file: UploadFile = File(default=None), user_id: int = Depends(get_current_user),
                        db: AsyncSession = Depends(get_db)):
    filetype = await validate_file_type(file)
    print(filetype)
    print(filetype, ALLOWED_PICTURE_TYPE)
    if filetype not in ALLOWED_PICTURE_TYPE:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"File should be correct format"
        )
    await db.execute(update(PictureModel)
                     .where(PictureModel.owner_id == user_id, PictureModel.placement.in_(("avatar", "avatar_preview")))
                     .values(placement=case(
        (PictureModel.placement == "avatar", "wall"),
        (PictureModel.placement == "avatar_preview", "wall_preview"),
        )
    ))
    ext = get_ext(filetype)
    unique_filename = f"{uuid.uuid4().hex}.{ext}"
    filepath = f"pictures/{unique_filename}"
    full_path = PathLib("media") / filepath
    preview_filename = f"{uuid.uuid4().hex}.jpg"
    preview_filepath = f"pictures/{preview_filename}"
    preview_fullpath = PathLib("media") / preview_filepath
    file.file.seek(0)
    content = await file.read()
    preview_content = create_photo_preview(content)
    preview_size = len(preview_content)
    with open(preview_fullpath, "wb") as f:
        f.write(preview_content)
    with open(full_path, "wb") as f:
        f.write(content)
    picture = PictureModel(
        filename=file.filename or unique_filename,
        filepath=filepath,
        size=len(content),
        owner_id=user_id,
        placement="avatar"
    )
    preview_picture = PictureModel(
        filename=file.filename or unique_filename,
        filepath=preview_filepath,
        size=preview_size,
        owner_id=user_id,
        placement="avatar_preview"
    )
    db.add(picture)
    db.add(preview_picture)
    await db.commit()
    return {"ok": True}


@users_router.get("/id/{user_id}")
async def get_user(user_id: int = Path(ge=1), requester_id: int = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(UserModel).where(UserModel.id == user_id))
    data = result.scalar_one_or_none()
    if not data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Not found"
        )
    return {
        "ok": True,
        "id": data.id,
        "name": data.name,
        "lastname": data.lastname,
        "nickname": data.nickname,
        "bio": data.bio
        }

