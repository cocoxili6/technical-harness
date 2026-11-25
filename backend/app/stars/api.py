from __future__ import annotations

import logging
import re
from typing import Any, Dict, Literal, Optional

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field, field_validator

from ..config import get_settings
from .store import (
    FIELDS,
    VERDICTS,
    AlreadyReviewed,
    PaperNotFound,
    SelfReview,
    StarsStore,
    UsernameTaken,
)

logger = logging.getLogger("harness.stars")

settings = get_settings()
store = StarsStore(settings)

stars_router = APIRouter(prefix="/api/stars", tags=["stars"])


def init_stars() -> None:
    try:
        store.ensure_ready()
    except Exception as exc:  # 数据库不可用时不影响研究台本身
        logger.warning("stars journal unavailable: %s", exc)


def ensure_db() -> None:
    store.ensure_ready()


class RegisterIn(BaseModel):
    username: str = Field(min_length=3, max_length=20)
    password: str = Field(min_length=6, max_length=64)
    nickname: str = Field(min_length=1, max_length=20)
    affiliation: str = Field(default="", max_length=40)

    @field_validator("username")
    @classmethod
    def _username(cls, value: str) -> str:
        value = value.strip()
        if not re.fullmatch(r"[A-Za-z0-9_]{3,20}", value):
            raise ValueError("账号只能使用 3-20 位字母、数字或下划线")
        return value

    @field_validator("nickname", "affiliation")
    @classmethod
    def _strip(cls, value: str) -> str:
        return value.strip()


class LoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=20)
    password: str = Field(min_length=1, max_length=64)

    @field_validator("username")
    @classmethod
    def _strip_username(cls, value: str) -> str:
        return value.strip()


class PaperIn(BaseModel):
    title: str = Field(min_length=2, max_length=120)
    field: str
    abstract: str = Field(min_length=10, max_length=1200)
    keywords: str = Field(default="", max_length=120)
    content: str = Field(min_length=20, max_length=20000)

    @field_validator("title", "abstract", "content")
    @classmethod
    def _strip_required(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("不能为空")
        return value

    @field_validator("keywords")
    @classmethod
    def _strip_keywords(cls, value: str) -> str:
        return value.strip()

    @field_validator("field")
    @classmethod
    def _known_field(cls, value: str) -> str:
        if value not in FIELDS:
            raise ValueError("请选择本刊开设的栏目")
        return value


class ReviewIn(BaseModel):
    verdict: str
    score: int = Field(ge=1, le=5)
    content: str = Field(min_length=2, max_length=2000)

    @field_validator("verdict")
    @classmethod
    def _known_verdict(cls, value: str) -> str:
        if value not in VERDICTS:
            raise ValueError("请选择有效的审稿结论")
        return value

    @field_validator("content")
    @classmethod
    def _strip_content(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("评审意见不能为空")
        return value


def optional_user(
    x_stars_token: Optional[str] = Header(default=None, alias="X-Stars-Token"),
) -> Optional[Dict[str, Any]]:
    if not x_stars_token:
        return None
    return store.user_for_token(x_stars_token)


def require_user(user: Optional[Dict[str, Any]] = Depends(optional_user)) -> Dict[str, Any]:
    if user is None:
        raise HTTPException(status_code=401, detail="请先登录学者账号。")
    return user


@stars_router.get("/overview", dependencies=[Depends(ensure_db)])
def stars_overview() -> Dict[str, Any]:
    return {"overview": store.overview(), "fields": FIELDS, "verdicts": VERDICTS}


@stars_router.post("/register", dependencies=[Depends(ensure_db)])
def stars_register(payload: RegisterIn) -> Dict[str, Any]:
    try:
        user = store.register(
            payload.username, payload.password, payload.nickname, payload.affiliation
        )
    except UsernameTaken:
        raise HTTPException(status_code=409, detail="这个账号已经被别的学者占用了。")
    token = store.create_session(user["id"])
    return {"token": token, "user": user, "stats": store.user_stats(user["id"])}


@stars_router.post("/login", dependencies=[Depends(ensure_db)])
def stars_login(payload: LoginIn) -> Dict[str, Any]:
    user = store.authenticate(payload.username, payload.password)
    if user is None:
        raise HTTPException(status_code=401, detail="账号或密码不正确。")
    token = store.create_session(user["id"])
    return {"token": token, "user": user, "stats": store.user_stats(user["id"])}


@stars_router.post("/logout", dependencies=[Depends(ensure_db)])
def stars_logout(
    x_stars_token: Optional[str] = Header(default=None, alias="X-Stars-Token"),
) -> Dict[str, Any]:
    if x_stars_token:
        store.delete_session(x_stars_token)
    return {"ok": True}


@stars_router.get("/me", dependencies=[Depends(ensure_db)])
def stars_me(user: Dict[str, Any] = Depends(require_user)) -> Dict[str, Any]:
    return {"user": user, "stats": store.user_stats(user["id"])}


@stars_router.get("/papers", dependencies=[Depends(ensure_db)])
def stars_papers(
    q: str = "",
    field: str = "",
    sort: Literal["latest", "hot"] = "latest",
    scope: Literal["all", "favorites", "mine"] = "all",
    user: Optional[Dict[str, Any]] = Depends(optional_user),
) -> Dict[str, Any]:
    if scope != "all" and user is None:
        raise HTTPException(status_code=401, detail="登录后才能查看个人文献库。")
    papers = store.list_papers(
        q=q.strip(),
        field=field,
        sort=sort,
        scope=scope,
        user_id=user["id"] if user else None,
    )
    return {"papers": papers, "total": len(papers)}


@stars_router.post("/papers", dependencies=[Depends(ensure_db)])
def stars_create_paper(
    payload: PaperIn, user: Dict[str, Any] = Depends(require_user)
) -> Dict[str, Any]:
    return store.create_paper(user["id"], payload.model_dump())


@stars_router.get("/papers/{paper_id}", dependencies=[Depends(ensure_db)])
def stars_paper(
    paper_id: int,
    user: Optional[Dict[str, Any]] = Depends(optional_user),
) -> Dict[str, Any]:
    paper = store.get_paper(paper_id, user["id"] if user else None)
    if paper is None:
        raise HTTPException(status_code=404, detail="本期目录中没有这篇论文。")
    return paper


@stars_router.post("/papers/{paper_id}/favorite", dependencies=[Depends(ensure_db)])
def stars_favorite(
    paper_id: int, user: Dict[str, Any] = Depends(require_user)
) -> Dict[str, Any]:
    result = store.toggle_favorite(paper_id, user["id"])
    if result is None:
        raise HTTPException(status_code=404, detail="本期目录中没有这篇论文。")
    return result


@stars_router.post("/papers/{paper_id}/reviews", dependencies=[Depends(ensure_db)])
def stars_review(
    paper_id: int,
    payload: ReviewIn,
    user: Dict[str, Any] = Depends(require_user),
) -> Dict[str, Any]:
    try:
        return store.add_review(
            paper_id, user["id"], payload.verdict, payload.score, payload.content
        )
    except PaperNotFound:
        raise HTTPException(status_code=404, detail="本期目录中没有这篇论文。")
    except SelfReview:
        raise HTTPException(
            status_code=403, detail="作者不能给自己的论文写评审意见。"
        )
    except AlreadyReviewed:
        raise HTTPException(
            status_code=409,
            detail="你已提交过评审意见。本刊实行单盲评审，一位审稿人只评一次。",
        )