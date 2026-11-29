from __future__ import annotations

import asyncio
import json
import logging
import re
from typing import Any, Dict, List, Literal, Optional

from fastapi import APIRouter, Depends, Header, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, field_validator

from ..config import get_settings
from . import salon
from .store import (
    FIELDS,
    VERDICTS,
    AlreadyReviewed,
    InsufficientBalance,
    NotMember,
    PaperNotFound,
    SelfReview,
    StarsStore,
    UserNotFound,
    UsernameTaken,
)

logger = logging.getLogger("harness.stars")

settings = get_settings()
store = StarsStore(settings)

stars_router = APIRouter(prefix="/api/stars", tags=["stars"])

RECHARGE_TIERS = (100, 500, 2000)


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


class SalonIn(BaseModel):
    message: str = Field(min_length=1, max_length=1000)

    @field_validator("message")
    @classmethod
    def _strip_message(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("发言不能为空")
        return value


class RechargeIn(BaseModel):
    amount_cents: int = Field(ge=1, le=100000)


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


def _membership_payload(user_id: int) -> Dict[str, Any]:
    return {
        "stats": store.user_stats(user_id),
        "price_cents": settings.stars_salon_price_cents,
        "tiers": list(RECHARGE_TIERS),
    }


def _sse(event: str, data: Dict[str, Any]) -> str:
    return "event: {}\ndata: {}\n\n".format(
        event, json.dumps(data, ensure_ascii=False)
    )


@stars_router.get("/overview", dependencies=[Depends(ensure_db)])
def stars_overview() -> Dict[str, Any]:
    return {
        "overview": store.overview(),
        "fields": FIELDS,
        "verdicts": VERDICTS,
        "salon_price_cents": settings.stars_salon_price_cents,
        "recharge_tiers": list(RECHARGE_TIERS),
    }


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


@stars_router.get("/membership", dependencies=[Depends(ensure_db)])
def stars_membership(user: Dict[str, Any] = Depends(require_user)) -> Dict[str, Any]:
    return _membership_payload(user["id"])


@stars_router.post("/recharge", dependencies=[Depends(ensure_db)])
def stars_recharge(
    payload: RechargeIn, user: Dict[str, Any] = Depends(require_user)
) -> Dict[str, Any]:
    if payload.amount_cents not in RECHARGE_TIERS:
        raise HTTPException(
            status_code=422, detail="仅支持 1 元、5 元、20 元三档模拟充值。"
        )
    stats = store.recharge(user["id"], payload.amount_cents)
    return {
        "stats": stats,
        "price_cents": settings.stars_salon_price_cents,
        "tiers": list(RECHARGE_TIERS),
    }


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


@stars_router.get("/papers/{paper_id}/discussion", dependencies=[Depends(ensure_db)])
def stars_discussion(
    paper_id: int,
    user: Optional[Dict[str, Any]] = Depends(optional_user),
) -> Dict[str, Any]:
    if store.paper_context(paper_id) is None:
        raise HTTPException(status_code=404, detail="本期目录中没有这篇论文。")
    stats = store.user_stats(user["id"]) if user else None
    return {
        "messages": store.salon_messages(paper_id),
        "price_cents": settings.stars_salon_price_cents,
        "balance_cents": stats["balance_cents"] if stats else None,
        "is_member": bool(stats["is_member"]) if stats else False,
    }


@stars_router.post(
    "/papers/{paper_id}/discussion/stream", dependencies=[Depends(ensure_db)]
)
async def stars_salon_stream(
    paper_id: int,
    payload: SalonIn,
    user: Dict[str, Any] = Depends(require_user),
) -> StreamingResponse:
    price = settings.stars_salon_price_cents
    try:
        message, balance_after = store.reserve_salon_turn(
            paper_id, user["id"], payload.message, price
        )
    except PaperNotFound:
        raise HTTPException(status_code=404, detail="本期目录中没有这篇论文。")
    except NotMember:
        raise HTTPException(
            status_code=403, detail="学术沙龙仅对会员开放，请先在会员中心充值。"
        )
    except InsufficientBalance:
        raise HTTPException(
            status_code=402,
            detail="余额不足，本次发言需要 ¥{:.2f}。".format(price / 100),
        )
    except UserNotFound:
        raise HTTPException(status_code=404, detail="学者档案不存在。")

    async def events():
        yield _sse(
            "meta",
            {
                "message": message,
                "price_cents": price,
                "balance_cents": balance_after,
            },
        )
        yield _sse("status", {"text": "值班编辑正在翻阅论文与讨论记录…"})

        settled = False
        refunded = False

        def refund_once() -> Optional[int]:
            nonlocal refunded
            if refunded:
                return None
            refunded = True
            try:
                return store.refund_salon_turn(paper_id, user["id"], price)
            except Exception:
                logger.exception("stars salon refund failed")
                return None

        try:
            async with salon.paper_lock(paper_id):
                paper = store.paper_context(paper_id)
                if paper is None:
                    raise PaperNotFound(paper_id)
                history = store.salon_context(paper_id, limit=salon.HISTORY_LIMIT)
                parts: List[str] = []
                async for chunk in salon.stream_reply(
                    paper, history, payload.message, settings
                ):
                    parts.append(chunk)
                    yield _sse("token", {"text": chunk})
                reply_text = "".join(parts).strip()
                if not reply_text:
                    raise RuntimeError("empty salon reply")
                reply = store.add_salon_reply(paper_id, reply_text)
                settled = True
                yield _sse(
                    "done", {"reply": reply, "balance_cents": balance_after}
                )
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning("stars salon generation failed: %s", exc)
            balance = refund_once()
            settled = True
            yield _sse(
                "error",
                {
                    "message": "值班编辑暂时离席，本次发言已退回余额。",
                    "balance_cents": balance,
                },
            )
        finally:
            if not settled:
                refund_once()

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"X-Accel-Buffering": "no", "Cache-Control": "no-cache"},
    )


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