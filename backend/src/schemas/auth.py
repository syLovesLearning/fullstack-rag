"""鉴权上下文与登录注册请求模型。"""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field


class AuthContext(BaseModel):
    user_id: UUID
    username: str
    role: Literal["admin", "user", "readonly"] = "user"
    groups: list[str] = Field(default_factory=lambda: ["public"])


class DevLoginRequest(BaseModel):
    username: str = "shenyang"
    role: Literal["admin", "user", "readonly"] = "admin"
    groups: list[str] = Field(default_factory=lambda: ["public", "engineering"])


class RegisterRequest(BaseModel):
    username: str = Field(min_length=2, max_length=64)
    password: str = Field(min_length=4, max_length=128)
    role: Literal["user", "readonly"] = "user"
    groups: list[str] = Field(default_factory=lambda: ["public"])


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)


class PasscodeLoginRequest(BaseModel):
    passcode: str = Field(min_length=1, max_length=128)
