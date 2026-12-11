from pathlib import Path as PathLib
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Path, status
from fastapi.responses import FileResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from databases.databases import get_db

course_router = APIRouter(tags=["course"])
course_api = APIRouter(prefix="/course")

COURSE_HTML = PathLib(__file__).resolve().parent.parent / "FastApiFront" / "course.html"


@course_router.get("/course.html", include_in_schema=False)
async def course_page():
    return FileResponse(COURSE_HTML)


async def _select_all(db: AsyncSession, table: str) -> dict:
    result = await db.execute(text(f"SELECT * FROM {table}"))
    rows = [dict(row) for row in result.mappings().all()]
    return {"ok": True, "table": table, "rows": rows}


async def _delete_by_sql(db: AsyncSession, sql: str, params: dict, not_found: str) -> dict:
    result = await db.execute(text(sql), params)
    if result.rowcount == 0:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=not_found)
    await db.commit()
    return {"ok": True}


async def _ensure_exists(db: AsyncSession, sql: str, params: dict, not_found: str) -> None:
    result = await db.execute(text(sql), params)
    if result.scalar_one_or_none() is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=not_found)


# ---------- users ----------

@course_api.post("/users")
async def create_user(
    name: str,
    lastname: str,
    hash_pwd: str,
    email: str,
    nickname: str = "#",
    bio: Optional[str] = None,
    server_role: str = "student",
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        text(
            """
            INSERT INTO users (name, lastname, nickname, hash_pwd, bio, email, server_role)
            VALUES (:name, :lastname, :nickname, :hash_pwd, :bio, :email, :server_role)
            RETURNING *
            """
        ),
        {
            "name": name,
            "lastname": lastname,
            "nickname": nickname,
            "hash_pwd": hash_pwd,
            "bio": bio,
            "email": email,
            "server_role": server_role,
        },
    )
    row = result.mappings().one()
    await db.commit()
    return {"ok": True, "user": dict(row)}


@course_api.delete("/users/{user_id}")
async def delete_user(user_id: int = Path(ge=1), db: AsyncSession = Depends(get_db)):
    return await _delete_by_sql(
        db,
        "DELETE FROM users WHERE id = :user_id",
        {"user_id": user_id},
        "User not found",
    )


@course_api.get("/users")
async def select_users(db: AsyncSession = Depends(get_db)):
    return await _select_all(db, "users")


# ---------- chats ----------

@course_api.post("/chats")
async def create_chat(
    is_private: bool = True,
    name: Optional[str] = None,
    status_value: str = "opened",
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        text(
            """
            INSERT INTO chats (is_private, name, status)
            VALUES (:is_private, :name, :status)
            RETURNING *
            """
        ),
        {"is_private": is_private, "name": name, "status": status_value},
    )
    row = result.mappings().one()
    await db.commit()
    return {"ok": True, "chat": dict(row)}


@course_api.delete("/chats/{chat_id}")
async def delete_chat(chat_id: int = Path(ge=1), db: AsyncSession = Depends(get_db)):
    return await _delete_by_sql(
        db,
        "DELETE FROM chats WHERE id = :chat_id",
        {"chat_id": chat_id},
        "Chat not found",
    )


@course_api.get("/chats")
async def select_chats(db: AsyncSession = Depends(get_db)):
    return await _select_all(db, "chats")


# ---------- chat_members ----------

@course_api.post("/chat_members")
async def create_chat_member(
    chat_id: int,
    user_id: int,
    role: str = "member",
    db: AsyncSession = Depends(get_db),
):
    await _ensure_exists(db, "SELECT id FROM chats WHERE id = :chat_id", {"chat_id": chat_id}, "Chat not found")
    await _ensure_exists(db, "SELECT id FROM users WHERE id = :user_id", {"user_id": user_id}, "User not found")
    result = await db.execute(
        text(
            """
            INSERT INTO chat_members (chat_id, user_id, role)
            VALUES (:chat_id, :user_id, :role)
            RETURNING *
            """
        ),
        {"chat_id": chat_id, "user_id": user_id, "role": role},
    )
    row = result.mappings().one()
    await db.commit()
    return {"ok": True, "chat_member": dict(row)}


@course_api.delete("/chat_members/{chat_id}/{user_id}")
async def delete_chat_member(
    chat_id: int = Path(ge=1),
    user_id: int = Path(ge=1),
    db: AsyncSession = Depends(get_db),
):
    return await _delete_by_sql(
        db,
        "DELETE FROM chat_members WHERE chat_id = :chat_id AND user_id = :user_id",
        {"chat_id": chat_id, "user_id": user_id},
        "Chat member not found",
    )


@course_api.get("/chat_members")
async def select_chat_members(db: AsyncSession = Depends(get_db)):
    return await _select_all(db, "chat_members")


# ---------- messages ----------

@course_api.post("/messages")
async def create_message(
    user_id: int,
    chat_id: int,
    text_value: str,
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        text(
            """
            INSERT INTO messages (user_id, chat_id, text)
            VALUES (:user_id, :chat_id, :text)
            RETURNING *
            """
        ),
        {"user_id": user_id, "chat_id": chat_id, "text": text_value},
    )
    row = result.mappings().one()
    await db.commit()
    return {"ok": True, "message": dict(row)}


@course_api.delete("/messages/{message_id}")
async def delete_message(message_id: int = Path(ge=1), db: AsyncSession = Depends(get_db)):
    return await _delete_by_sql(
        db,
        "DELETE FROM messages WHERE id = :message_id",
        {"message_id": message_id},
        "Message not found",
    )


@course_api.get("/messages")
async def select_messages(db: AsyncSession = Depends(get_db)):
    return await _select_all(db, "messages")


# ---------- attachments ----------

@course_api.post("/attachments")
async def create_attachment(
    message_id: int,
    filename: str,
    filepath: str,
    content_type: str,
    size: int,
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        text(
            """
            INSERT INTO attachments (message_id, filename, filepath, content_type, size)
            VALUES (:message_id, :filename, :filepath, :content_type, :size)
            RETURNING *
            """
        ),
        {
            "message_id": message_id,
            "filename": filename,
            "filepath": filepath,
            "content_type": content_type,
            "size": size,
        },
    )
    row = result.mappings().one()
    await db.commit()
    return {"ok": True, "attachment": dict(row)}


@course_api.delete("/attachments/{attachment_id}")
async def delete_attachment(attachment_id: int = Path(ge=1), db: AsyncSession = Depends(get_db)):
    return await _delete_by_sql(
        db,
        "DELETE FROM attachments WHERE id = :attachment_id",
        {"attachment_id": attachment_id},
        "Attachment not found",
    )


@course_api.get("/attachments")
async def select_attachments(db: AsyncSession = Depends(get_db)):
    return await _select_all(db, "attachments")


# ---------- attachment_previews ----------

@course_api.post("/attachment_previews")
async def create_attachment_preview(
    attachment_id: int,
    filepath: str,
    size: int,
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        text(
            """
            INSERT INTO attachment_previews (attachment_id, filepath, size)
            VALUES (:attachment_id, :filepath, :size)
            RETURNING *
            """
        ),
        {"attachment_id": attachment_id, "filepath": filepath, "size": size},
    )
    row = result.mappings().one()
    await db.commit()
    return {"ok": True, "attachment_preview": dict(row)}


@course_api.delete("/attachment_previews/{preview_id}")
async def delete_attachment_preview(preview_id: int = Path(ge=1), db: AsyncSession = Depends(get_db)):
    return await _delete_by_sql(
        db,
        "DELETE FROM attachment_previews WHERE id = :preview_id",
        {"preview_id": preview_id},
        "Attachment preview not found",
    )


@course_api.get("/attachment_previews")
async def select_attachment_previews(db: AsyncSession = Depends(get_db)):
    return await _select_all(db, "attachment_previews")


# ---------- chat_avatars ----------

@course_api.post("/chat_avatars")
async def create_chat_avatar(
    chat_id: int,
    filename: str,
    filepath: str,
    size: int,
    placement: str = "avatar",
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        text(
            """
            INSERT INTO chat_avatars (chat_id, filename, filepath, size, placement)
            VALUES (:chat_id, :filename, :filepath, :size, :placement)
            RETURNING *
            """
        ),
        {
            "chat_id": chat_id,
            "filename": filename,
            "filepath": filepath,
            "size": size,
            "placement": placement,
        },
    )
    row = result.mappings().one()
    await db.commit()
    return {"ok": True, "chat_avatar": dict(row)}


@course_api.delete("/chat_avatars/{avatar_id}")
async def delete_chat_avatar(avatar_id: int = Path(ge=1), db: AsyncSession = Depends(get_db)):
    return await _delete_by_sql(
        db,
        "DELETE FROM chat_avatars WHERE id = :avatar_id",
        {"avatar_id": avatar_id},
        "Chat avatar not found",
    )


@course_api.get("/chat_avatars")
async def select_chat_avatars(db: AsyncSession = Depends(get_db)):
    return await _select_all(db, "chat_avatars")


# ---------- pictures ----------

@course_api.post("/pictures")
async def create_picture(
    filename: str,
    filepath: str,
    size: int,
    owner_id: int,
    placement: str = "avatar",
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        text(
            """
            INSERT INTO pictures (filename, filepath, size, owner_id, placement)
            VALUES (:filename, :filepath, :size, :owner_id, :placement)
            RETURNING *
            """
        ),
        {
            "filename": filename,
            "filepath": filepath,
            "size": size,
            "owner_id": owner_id,
            "placement": placement,
        },
    )
    row = result.mappings().one()
    await db.commit()
    return {"ok": True, "picture": dict(row)}


@course_api.delete("/pictures/{picture_id}")
async def delete_picture(picture_id: int = Path(ge=1), db: AsyncSession = Depends(get_db)):
    return await _delete_by_sql(
        db,
        "DELETE FROM pictures WHERE id = :picture_id",
        {"picture_id": picture_id},
        "Picture not found",
    )


@course_api.get("/pictures")
async def select_pictures(db: AsyncSession = Depends(get_db)):
    return await _select_all(db, "pictures")


# ---------- tasks ----------

@course_api.post("/tasks")
async def create_task(
    name: str,
    owner_id: int,
    tests_count: int,
    status_value: str = "hidden",
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        text(
            """
            INSERT INTO tasks (name, owner_id, tests_count, status)
            VALUES (:name, :owner_id, :tests_count, :status)
            RETURNING *
            """
        ),
        {
            "name": name,
            "owner_id": owner_id,
            "tests_count": tests_count,
            "status": status_value,
        },
    )
    row = result.mappings().one()
    await db.commit()
    return {"ok": True, "task": dict(row)}


@course_api.delete("/tasks/{task_id}")
async def delete_task(task_id: int = Path(ge=1), db: AsyncSession = Depends(get_db)):
    return await _delete_by_sql(
        db,
        "DELETE FROM tasks WHERE id = :task_id",
        {"task_id": task_id},
        "Task not found",
    )


@course_api.get("/tasks")
async def select_tasks(db: AsyncSession = Depends(get_db)):
    return await _select_all(db, "tasks")


# ---------- tags ----------

@course_api.post("/tags")
async def create_tag(
    tag: str,
    owner_id: int,
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        text(
            """
            INSERT INTO tags (tag, owner_id)
            VALUES (:tag, :owner_id)
            RETURNING *
            """
        ),
        {"tag": tag, "owner_id": owner_id},
    )
    row = result.mappings().one()
    await db.commit()
    return {"ok": True, "tag": dict(row)}


@course_api.delete("/tags/{tag_id}")
async def delete_tag(tag_id: int = Path(ge=1), db: AsyncSession = Depends(get_db)):
    return await _delete_by_sql(
        db,
        "DELETE FROM tags WHERE id = :tag_id",
        {"tag_id": tag_id},
        "Tag not found",
    )


@course_api.get("/tags")
async def select_tags(db: AsyncSession = Depends(get_db)):
    return await _select_all(db, "tags")


# ---------- collections ----------

@course_api.post("/collections")
async def create_collection(
    owner_id: int,
    name: str,
    status_value: str = "hidden",
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        text(
            """
            INSERT INTO collections (owner_id, name, status)
            VALUES (:owner_id, :name, :status)
            RETURNING *
            """
        ),
        {"owner_id": owner_id, "name": name, "status": status_value},
    )
    row = result.mappings().one()
    await db.commit()
    return {"ok": True, "collection": dict(row)}


@course_api.delete("/collections/{collection_id}")
async def delete_collection(collection_id: int = Path(ge=1), db: AsyncSession = Depends(get_db)):
    return await _delete_by_sql(
        db,
        "DELETE FROM collections WHERE id = :collection_id",
        {"collection_id": collection_id},
        "Collection not found",
    )


@course_api.get("/collections")
async def select_collections(db: AsyncSession = Depends(get_db)):
    return await _select_all(db, "collections")


# ---------- tasks_in_collection ----------

@course_api.post("/tasks_in_collection")
async def create_task_in_collection(
    task_id: int,
    collection_id: int,
    db: AsyncSession = Depends(get_db),
):
    await _ensure_exists(db, "SELECT id FROM tasks WHERE id = :task_id", {"task_id": task_id}, "Task not found")
    await _ensure_exists(
        db,
        "SELECT id FROM collections WHERE id = :collection_id",
        {"collection_id": collection_id},
        "Collection not found",
    )
    result = await db.execute(
        text(
            """
            INSERT INTO tasks_in_collection (task_id, collection_id)
            VALUES (:task_id, :collection_id)
            RETURNING *
            """
        ),
        {"task_id": task_id, "collection_id": collection_id},
    )
    row = result.mappings().one()
    await db.commit()
    return {"ok": True, "task_in_collection": dict(row)}


@course_api.delete("/tasks_in_collection/{task_id}/{collection_id}")
async def delete_task_from_collection(
    task_id: int = Path(ge=1),
    collection_id: int = Path(ge=1),
    db: AsyncSession = Depends(get_db),
):
    return await _delete_by_sql(
        db,
        "DELETE FROM tasks_in_collection WHERE task_id = :task_id AND collection_id = :collection_id",
        {"task_id": task_id, "collection_id": collection_id},
        "Task not found in collection",
    )


@course_api.get("/tasks_in_collection")
async def select_tasks_in_collection(db: AsyncSession = Depends(get_db)):
    return await _select_all(db, "tasks_in_collection")


# ---------- collection_subscription (подписка на контест) ----------

@course_api.post("/collection_subscription")
async def subscribe_user_to_collection(
    user_id: int,
    collection_id: int,
    db: AsyncSession = Depends(get_db),
):
    await _ensure_exists(db, "SELECT id FROM users WHERE id = :user_id", {"user_id": user_id}, "User not found")
    await _ensure_exists(
        db,
        "SELECT id FROM collections WHERE id = :collection_id",
        {"collection_id": collection_id},
        "Collection not found",
    )
    result = await db.execute(
        text(
            """
            INSERT INTO collection_subscription (user_id, collection_id)
            VALUES (:user_id, :collection_id)
            RETURNING *
            """
        ),
        {"user_id": user_id, "collection_id": collection_id},
    )
    row = result.mappings().one()
    await db.commit()
    return {"ok": True, "subscription": dict(row)}


@course_api.delete("/collection_subscription/{user_id}/{collection_id}")
async def unsubscribe_user_from_collection(
    user_id: int = Path(ge=1),
    collection_id: int = Path(ge=1),
    db: AsyncSession = Depends(get_db),
):
    return await _delete_by_sql(
        db,
        "DELETE FROM collection_subscription WHERE user_id = :user_id AND collection_id = :collection_id",
        {"user_id": user_id, "collection_id": collection_id},
        "Subscription not found",
    )


@course_api.get("/collection_subscription")
async def select_collection_subscriptions(db: AsyncSession = Depends(get_db)):
    return await _select_all(db, "collection_subscription")


# ---------- user_friends ----------

@course_api.post("/user_friends")
async def create_user_friends(
    user_id: int,
    friend_id: int,
    status_value: str = "pending",
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        text(
            """
            INSERT INTO user_friends (user_id, friend_id, status)
            VALUES (:user_id, :friend_id, :status)
            RETURNING *
            """
        ),
        {"user_id": user_id, "friend_id": friend_id, "status": status_value},
    )
    row = result.mappings().one()
    await db.commit()
    return {"ok": True, "user_friends": dict(row)}


@course_api.delete("/user_friends/{user_id}/{friend_id}")
async def delete_user_friends(
    user_id: int = Path(ge=1),
    friend_id: int = Path(ge=1),
    db: AsyncSession = Depends(get_db),
):
    return await _delete_by_sql(
        db,
        "DELETE FROM user_friends WHERE user_id = :user_id AND friend_id = :friend_id",
        {"user_id": user_id, "friend_id": friend_id},
        "Friendship not found",
    )


@course_api.get("/user_friends")
async def select_user_friends(db: AsyncSession = Depends(get_db)):
    return await _select_all(db, "user_friends")


# ---------- select: учебные SELECT-запросы ----------

async def _select_rows(db: AsyncSession, sql: str, params: Optional[dict] = None) -> dict:
    result = await db.execute(text(sql), params or {})
    rows = [dict(row) for row in result.mappings().all()]
    return {"ok": True, "rows": rows}


@course_api.get("/select/tasks_in_collections")
async def select_tasks_in_collections(db: AsyncSession = Depends(get_db)):
    """Метка: INNER JOIN.

    Описание: Получить перечень всех задач, включенных в подборки (контесты),
    с указанием названия подборки, а также фамилии, имени и никнейма автора
    задачи. Ручка не принимает параметров (по всем подборкам должна выводить).
    """
    return await _select_rows(
        db,
        """
        SELECT
            tasks.id AS task_id,
            tasks.name AS task_name,
            collections.name AS collection_name,
            users.lastname AS author_lastname,
            users.name AS author_name,
            users.nickname AS author_nickname
        FROM tasks_in_collection
        INNER JOIN tasks ON tasks.id = tasks_in_collection.task_id
        INNER JOIN collections ON collections.id = tasks_in_collection.collection_id
        INNER JOIN users ON users.id = tasks.owner_id
        ORDER BY collections.id, tasks.id
        """,
    )


@course_api.get("/select/chat_messages")
async def select_chat_messages(chat_id: int = 1, db: AsyncSession = Depends(get_db)):
    """Метка: INNER JOIN + LEFT JOIN.

    Описание: Выгрузить все сообщения из чата 1, указав никнейм отправителя,
    время отправки, текст сообщения, а также имя файла и путь к вложению,
    если к сообщению был прикреплен файл (если вложения нет, вывести NULL).
    """
    return await _select_rows(
        db,
        """
        SELECT
            messages.id AS message_id,
            users.nickname AS sender_nickname,
            messages.sent_at AS sent_at,
            messages.text AS message_text,
            attachments.filename AS attachment_filename,
            attachments.filepath AS attachment_filepath
        FROM messages
        INNER JOIN users ON users.id = messages.user_id
        LEFT JOIN attachments ON attachments.message_id = messages.id
        WHERE messages.chat_id = :chat_id
        ORDER BY messages.sent_at, messages.id
        """,
        {"chat_id": chat_id},
    )


@course_api.get("/select/contest_author_stats")
async def select_contest_author_stats(db: AsyncSession = Depends(get_db)):
    """Метка: CROSS JOIN + Агрегатные функции COUNT, SUM.

    Описание: Для каждого контеста посчитать количество задач в нем,
    количество задач, которые придуманы каждым из авторов задач контеста,
    а также долю, которую их задачи составляют от общего числа задач.
    Произведение одной таблицы на другую: если авторов n, контест повторяется
    в таблице n раз — для вывода информации по каждому автору.
    """
    return await _select_rows(
        db,
        """
        WITH author_tasks AS (
            SELECT
                tasks_in_collection.collection_id AS collection_id,
                tasks.owner_id AS owner_id,
                COUNT(*) AS author_tasks
            FROM tasks_in_collection
            INNER JOIN tasks ON tasks.id = tasks_in_collection.task_id
            GROUP BY tasks_in_collection.collection_id, tasks.owner_id
        ),
        contest_totals AS (
            SELECT
                collection_id,
                SUM(author_tasks) AS tasks_total
            FROM author_tasks
            GROUP BY collection_id
        )
        SELECT
            contest_totals.collection_id AS collection_id,
            author_tasks.owner_id AS author_id,
            contest_totals.tasks_total AS tasks_in_contest,
            author_tasks.author_tasks AS author_tasks,
            ROUND(author_tasks.author_tasks * 100.0 / contest_totals.tasks_total, 2) AS author_share_percent
        FROM contest_totals
        CROSS JOIN author_tasks
        WHERE contest_totals.collection_id = author_tasks.collection_id
        ORDER BY contest_totals.collection_id, author_share_percent DESC, author_tasks.owner_id
        """,
    )


@course_api.get("/select/student_subscriptions")
async def select_student_subscriptions(db: AsyncSession = Depends(get_db)):
    """Метка: LEFT JOIN + Агрегатная функция COUNT.

    Описание: Для всех пользователей с ролью «Студент» вывести их Email,
    фамилию и общее количество контестов, на которые они подписаны.
    """
    return await _select_rows(
        db,
        """
        SELECT
            users.email AS email,
            users.lastname AS lastname,
            COUNT(collection_subscription.collection_id) AS subscribed_contests
        FROM users
        LEFT JOIN collection_subscription ON collection_subscription.user_id = users.id
        WHERE users.server_role = 'student'
        GROUP BY users.id, users.email, users.lastname
        ORDER BY subscribed_contests DESC, users.lastname
        """,
    )


@course_api.get("/select/students_collections_cross")
async def select_students_collections_cross(db: AsyncSession = Depends(get_db)):
    """Метка: CROSS JOIN.

    Описание: Сформировать декартово произведение всех пользователей
    с ролью «Студент» и всех существующих в базе коллекций (контестов)
    для проверки того, какие студенты еще не зарегистрированы
    на какие контесты (is_subscribed = 0 — не зарегистрирован).
    """
    return await _select_rows(
        db,
        """
        SELECT
            users.id AS student_id,
            users.lastname AS student_lastname,
            users.email AS student_email,
            collections.id AS collection_id,
            collections.name AS collection_name,
            EXISTS(
                SELECT 1
                FROM collection_subscription
                WHERE collection_subscription.user_id = users.id
                  AND collection_subscription.collection_id = collections.id
            ) AS is_subscribed
        FROM users
        CROSS JOIN collections
        WHERE users.server_role = 'student'
        ORDER BY users.lastname, users.id, collections.id
        """,
    )


# ---------- insert: учебные ручки INSERT ----------

@course_api.post("/insert/user_with_subscriptions")
async def insert_user_with_subscriptions(
    name: str,
    lastname: str,
    hash_pwd: str,
    email: str,
    nickname: str = "#",
    bio: Optional[str] = None,
    server_role: str = "student",
    db: AsyncSession = Depends(get_db),
):
    """Блок: insert.

    Описание: Добавить пользователя (со всеми необходимыми полями) и сразу
    подписать его на все контесты (коллекции), у которых статус open.
    """
    result = await db.execute(
        text(
            """
            INSERT INTO users (name, lastname, nickname, hash_pwd, bio, email, server_role)
            VALUES (:name, :lastname, :nickname, :hash_pwd, :bio, :email, :server_role)
            RETURNING *
            """
        ),
        {
            "name": name,
            "lastname": lastname,
            "nickname": nickname,
            "hash_pwd": hash_pwd,
            "bio": bio,
            "email": email,
            "server_role": server_role,
        },
    )
    user = result.mappings().one()

    subscriptions_result = await db.execute(
        text(
            """
            INSERT INTO collection_subscription (user_id, collection_id)
            SELECT :user_id, id
            FROM collections
            WHERE status = 'open'
            RETURNING collection_id
            """
        ),
        {"user_id": user["id"]},
    )
    subscribed_ids = [row["collection_id"] for row in subscriptions_result.mappings().all()]

    await db.commit()
    return {"ok": True, "user": dict(user), "subscribed_to": subscribed_ids}


@course_api.post("/insert/students_to_contest")
async def insert_students_to_contest(
    collection_id: int,
    db: AsyncSession = Depends(get_db),
):
    """Блок: insert.

    Описание: Автоматически подписать всех пользователей с ролью «Студент»,
    которые еще не подписаны на выбранный контест (id контеста вводится).
    """
    await _ensure_exists(
        db,
        "SELECT id FROM collections WHERE id = :collection_id",
        {"collection_id": collection_id},
        "Collection not found",
    )
    result = await db.execute(
        text(
            """
            INSERT INTO collection_subscription (user_id, collection_id)
            SELECT users.id, :collection_id
            FROM users
            WHERE users.server_role = 'student'
              AND NOT EXISTS (
                  SELECT 1
                  FROM collection_subscription
                  WHERE collection_subscription.user_id = users.id
                    AND collection_subscription.collection_id = :collection_id
              )
            RETURNING user_id
            """
        ),
        {"collection_id": collection_id},
    )
    inserted_ids = [row["user_id"] for row in result.mappings().all()]

    await db.commit()
    return {"ok": True, "collection_id": collection_id, "subscribed_users": inserted_ids}


# ---------- update: учебные ручки UPDATE ----------

@course_api.post("/update/task_tests_count")
async def update_task_tests_count(
    task_id: int,
    db: AsyncSession = Depends(get_db),
):
    """Блок: update.

    Описание: Увеличить количество проверочных тестов на 10 для задачи
    с заданным id.
    """
    result = await db.execute(
        text(
            """
            UPDATE tasks
            SET tests_count = tests_count + 10
            WHERE id = :task_id
            RETURNING *
            """
        ),
        {"task_id": task_id},
    )
    row = result.mappings().first()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
    await db.commit()
    return {"ok": True, "task": dict(row)}


@course_api.post("/update/task_to_tagged_collections")
async def update_task_to_tagged_collections(
    task_id: int,
    tag: str,
    db: AsyncSession = Depends(get_db),
):
    """Блок: update.

    Описание: Добавить задачу ко всем контестам (коллекциям), которые имеют
    заданный тег (вводятся task_id и тег). Повторно добавлять задачу не нужно.
    """
    task_result = await db.execute(
        text("SELECT id, name FROM tasks WHERE id = :task_id"),
        {"task_id": task_id},
    )
    task = task_result.mappings().first()
    if task is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")

    inserted_result = await db.execute(
        text(
            """
            INSERT INTO tasks_in_collection (task_id, collection_id)
            SELECT :task_id, collections.id
            FROM collections
            INNER JOIN task_tags ON task_tags.tag = :tag
            INNER JOIN tags ON tags.tag = task_tags.tag
            INNER JOIN tasks AS tagged_tasks ON tagged_tasks.id = task_tags.task_id
            INNER JOIN tasks_in_collection AS tic ON tic.task_id = tagged_tasks.id
                 AND tic.collection_id = collections.id
            WHERE NOT EXISTS (
                SELECT 1
                FROM tasks_in_collection AS existing
                WHERE existing.task_id = :task_id
                  AND existing.collection_id = collections.id
            )
            RETURNING collection_id
            """
        ),
        {"task_id": task_id, "tag": tag},
    )
    inserted_ids = [row["collection_id"] for row in inserted_result.mappings().all()]

    await db.commit()
    return {"ok": True, "task_id": task_id, "tag": tag, "added_to_collections": inserted_ids}


# ---------- delete: учебные ручки DELETE ----------

@course_api.post("/delete/profile_picture")
async def delete_profile_picture(
    user_id: int,
    db: AsyncSession = Depends(get_db),
):
    """Блок: delete.

    Описание: Удалить фото профиля для пользователя по id (сама картинка
    на диске не стирается — из базы удаляется только ссылка на неё).
    """
    result = await db.execute(
        text(
            """
            DELETE FROM pictures
            WHERE owner_id = :user_id AND placement = 'avatar'
            RETURNING id
            """
        ),
        {"user_id": user_id},
    )
    deleted_ids = [row["id"] for row in result.mappings().all()]
    if not deleted_ids:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Profile picture not found",
        )
    await db.commit()
    return {"ok": True, "user_id": user_id, "deleted_picture_ids": deleted_ids}


@course_api.post("/delete/subscriptions_outside_chat")
async def delete_subscriptions_outside_chat(
    chat_id: int,
    db: AsyncSession = Depends(get_db),
):
    """Блок: delete.

    Описание: Отменить все подписки для участников, не являющихся членами
    чата с заданным id.
    """
    result = await db.execute(
        text(
            """
            DELETE FROM collection_subscription
            WHERE user_id IN (
                SELECT subscribed.user_id
                FROM (
                    SELECT DISTINCT user_id
                    FROM collection_subscription
                ) AS subscribed
                WHERE subscribed.user_id NOT IN (
                    SELECT chat_members.user_id
                    FROM chat_members
                    WHERE chat_members.chat_id = :chat_id
                )
            )
            RETURNING user_id, collection_id
            """
        ),
        {"chat_id": chat_id},
    )
    deleted_rows = [dict(row) for row in result.mappings().all()]

    await db.commit()
    return {"ok": True, "chat_id": chat_id, "deleted_subscriptions": deleted_rows}


course_router.include_router(course_api)
