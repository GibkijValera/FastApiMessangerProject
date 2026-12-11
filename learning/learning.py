from typing import Optional

from fastapi import APIRouter, Depends, Path, Query, Request, UploadFile, File, HTTPException, status
from auth.validation import get_current_user
from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession
from databases.databases import (get_db, UserModel, ChatModel, ChatMember, MessageModel, ChatAvatarModel,
                                 PictureModel, TaskModel, TaskTag)
from tasks.TaskInfo import TASK_ROOT, TASK_TEXT
from sqlalchemy import select, update, delete, func, and_, insert, or_
from sqlalchemy.orm import selectinload
from fastapi.responses import FileResponse
learning_router = APIRouter(prefix="/learning", tags=["learning", "education"])


@learning_router.get("/task/{task_id}")
async def get_task(task_id: int = Path(ge=1, description="id must be positive"), db: AsyncSession = Depends(get_db),
                   user_id: int = Depends(get_current_user)):

    request = (
        select(TaskModel)
        .options(selectinload(TaskModel.tags))
        .where(
            and_(
                TaskModel.id == task_id,
                or_(TaskModel.owner_id == user_id, TaskModel.status == "opened"),
            )
        )
    )
    task = (await db.execute(request)).scalar_one_or_none()
    if task is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Task does not exist or you have no permission"
        )
    task_dict = {c.name: getattr(task, c.name) for c in task.__table__.columns}
    task_dict["tags"] = [t.tag for t in task.tags]
    return {"ok": True, "task": task_dict}

@learning_router.get("/tasks/{task_id}/text")
async def get_task_text(task_id: int = Path(ge=1, description="id must be positive"), db: AsyncSession = Depends(get_db),
                   user_id: int = Depends(get_current_user)):
    request = (
        select(TaskModel.id)
        .where(
            and_(
                TaskModel.id == task_id,
                or_(TaskModel.owner_id == user_id, TaskModel.status == "opened"),
            )
        )
    )
    result = await db.execute(request)
    if not result.scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Task does not exist or you have no permission"
        )
    path = TASK_ROOT + '/' + str(task_id) + '/' + TASK_TEXT
    return FileResponse(path=path)

# @learning_router.post("/tasks")
# async def create_task(task_text: UploadFile = File(description="task_text"), tests: list[UploadFile] = File(description="tests"),
#                       test_answers: Optional[list[UploadFile]] = File(description="answers"),
#                       code: Optional[UploadFile] = File(description="code"),
#                       db: AsyncSession = Depends(get_db), user_id: int = Depends(get_current_user)):

