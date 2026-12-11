import asyncio
import os
from datetime import datetime, timezone
from dotenv import load_dotenv
from sqlalchemy import ForeignKey, String, Index, event, Text, Integer
from sqlalchemy.sql.functions import now
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship
load_dotenv()
IP = os.getenv("DB_HOST", "127.0.0.1")
US_NAME = os.getenv("DB_USER", "messenger1")
PWD = os.getenv("DB_PASSWORD", "")
DB_NAME = os.getenv("DB_NAME", "messenger_db")

DATABASE_URL = f"mysql+aiomysql://{US_NAME}:{PWD}@{IP}:3306/{DB_NAME}"

engine = create_async_engine(
    DATABASE_URL,
    echo=True,
    pool_recycle=3600,
    pool_pre_ping=True
)

AsyncSessionLocal = async_sessionmaker(engine, expire_on_commit=False)

async def get_db():
    async with AsyncSessionLocal() as session:
        yield session

class Base(DeclarativeBase):
    pass


class AttachmentModel(Base):
    __tablename__ = "attachments"
    id: Mapped[int] = mapped_column(primary_key=True)
    message_id: Mapped[int] = mapped_column(ForeignKey("messages.id", ondelete="CASCADE"))
    filename: Mapped[str] = mapped_column(String(255))
    filepath: Mapped[str] = mapped_column(String(511))
    content_type: Mapped[str] = mapped_column(String(255))
    size: Mapped[int] = mapped_column(Integer)


class ChatAvatarModel(Base):
    __tablename__ = "chat_avatars"
    id: Mapped[int] = mapped_column(primary_key=True)
    chat_id: Mapped[int] = mapped_column(ForeignKey("chats.id"))
    filename: Mapped[str] = mapped_column(String(255))
    filepath: Mapped[str] = mapped_column(String(511))
    size: Mapped[int] = mapped_column(Integer)
    placement: Mapped[str] = mapped_column(String(100), default="avatar")


class AttachmentPreviewModel(Base):
    __tablename__ = "attachment_previews"
    id: Mapped[int] = mapped_column(primary_key=True)
    attachment_id: Mapped[int] = mapped_column(ForeignKey("attachments.id", ondelete="CASCADE"), unique=True, index=True)
    filepath: Mapped[str] = mapped_column(String(511))
    size: Mapped[int] = mapped_column(Integer)


class PictureModel(Base):
    __tablename__ = "pictures"
    id: Mapped[int] = mapped_column(primary_key=True)
    filename: Mapped[str] = mapped_column(String(255))
    filepath: Mapped[str] = mapped_column(String(511))
    size: Mapped[int] = mapped_column(Integer)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    placement: Mapped[str] = mapped_column(String(255), default="avatar")
    date: Mapped[datetime] = mapped_column(default=datetime.utcnow)


class MessageModel(Base):
    __tablename__ = "messages"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    chat_id: Mapped[int] = mapped_column(ForeignKey("chats.id", ondelete="CASCADE"))
    text: Mapped[str] = mapped_column(Text)
    sent_at: Mapped[datetime] = mapped_column(default=datetime.utcnow)
    __table_args__ = (Index("idx_messages_chat_sent", chat_id, sent_at),)


class TaskModel(Base):
    __tablename__ = "tasks"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True, index=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    tests_count: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(100), default="hidden")
    tags: Mapped[list["Tag"]] = relationship(secondary="task_tags", back_populates="tasks")


class Tag(Base):
    __tablename__ = "tags"
    id: Mapped[int] = mapped_column(primary_key=True)
    tag: Mapped[str] = mapped_column(String(100), unique=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    tasks: Mapped[list["TaskModel"]] = relationship(secondary="task_tags", back_populates="tags")


class TaskTag(Base):
    __tablename__ = "task_tags"
    task_id: Mapped[int] = mapped_column(ForeignKey("tasks.id", ondelete="CASCADE"), primary_key=True)
    tag: Mapped[str] = mapped_column(String(100), ForeignKey("tags.tag", ondelete="CASCADE"), primary_key=True)


class CollectionModel(Base):
    __tablename__ = "collections"
    id: Mapped[int] = mapped_column(primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(100), index=True)
    status: Mapped[str] = mapped_column(String(100), default="hidden")


class TaskInCollectionModel(Base):
    __tablename__ = "tasks_in_collection"
    task_id: Mapped[int] = mapped_column(ForeignKey("tasks.id", ondelete="CASCADE"), primary_key=True)
    collection_id: Mapped[int] = mapped_column(ForeignKey("collections.id", ondelete="CASCADE"), primary_key=True, index=True)


class CollectionSubscriptionModel(Base):
    __tablename__ = "collection_subscription"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    collection_id: Mapped[int] = mapped_column(ForeignKey("collections.id", ondelete="CASCADE"), primary_key=True, index=True)


class ChatMember(Base):
    __tablename__ = "chat_members"
    chat_id: Mapped[int] = mapped_column(ForeignKey("chats.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True)
    role: Mapped[str] = mapped_column(String(100), default="member")
    joined_at: Mapped[datetime] = mapped_column(default=datetime.utcnow)


class ChatModel(Base):
    __tablename__ = "chats"
    id: Mapped[int] = mapped_column(primary_key=True)
    is_private: Mapped[bool] = mapped_column(default=True)
    name: Mapped[str] = mapped_column(String(100), nullable=True)
    status: Mapped[str] = mapped_column(String(100), default="opened")


class UserFriends(Base):
    __tablename__ = "user_friends"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    friend_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(default=datetime.utcnow)
    status: Mapped[str] = mapped_column(String(100), default="pending")


class UserModel(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), index=True)
    lastname: Mapped[str] = mapped_column(String(100), index=True)
    nickname: Mapped[str] = mapped_column(String(100), index=True, default="#")
    hash_pwd: Mapped[str] = mapped_column(String(255))
    bio: Mapped[str | None] = mapped_column(Text, nullable=True)
    email: Mapped[str] = mapped_column(String(255), index=True)
    server_role: Mapped[str] = mapped_column(String(100), index=True, default="student")
