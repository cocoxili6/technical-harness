import json
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncIterator
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from .config import get_settings

logger = logging.getLogger("harness.db")

_engines = {}
_checkpoint_context = None
_checkpoint_saver = None


async def initialize_checkpointer():
    global _checkpoint_context, _checkpoint_saver
    settings = get_settings()
    database_url = settings.supabase_db_url.get_secret_value()
    if not database_url:
        return None
    try:
        from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
    except ImportError as exc:
        # Windows 应用控制策略会拦截 psycopg 的二进制 DLL，
        # 本机无法使用 Postgres 检查点，退回本地 SQLite 保持多轮对话状态
        logger.warning("psycopg 不可用（%s），检查点改用 data/checkpoints.sqlite", exc)
        return await _initialize_sqlite_checkpointer()

    psycopg_url = database_url.replace("postgresql+asyncpg://", "postgresql://", 1)
    if psycopg_url == database_url and psycopg_url.startswith("postgres://"):
        psycopg_url = psycopg_url.replace("postgres://", "postgresql://", 1)
    context = AsyncPostgresSaver.from_conn_string(psycopg_url)
    saver = await context.__aenter__()
    try:
        await saver.setup()
    except Exception as exc:
        await context.__aexit__(type(exc), exc, exc.__traceback__)
        raise
    _checkpoint_context = context
    _checkpoint_saver = saver
    return saver


async def _initialize_sqlite_checkpointer():
    global _checkpoint_context, _checkpoint_saver
    from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

    path = Path(__file__).resolve().parents[1] / "data" / "checkpoints.sqlite"
    path.parent.mkdir(parents=True, exist_ok=True)
    context = AsyncSqliteSaver.from_conn_string(str(path))
    saver = await context.__aenter__()
    conn = saver.conn
    if not hasattr(conn, "is_alive"):
        # langgraph-checkpoint-sqlite 2.x 的 setup() 调用了 aiosqlite
        # 从未提供的 is_alive()，补一个只读的连接线程探活
        conn.is_alive = lambda: (
            getattr(conn, "_thread", None) is not None and conn._thread.is_alive()
        )
    try:
        await saver.setup()
    except Exception as exc:
        await context.__aexit__(type(exc), exc, exc.__traceback__)
        raise
    _checkpoint_context = context
    _checkpoint_saver = saver
    return saver


def get_checkpointer():
    return _checkpoint_saver


async def dispose_checkpointer() -> None:
    global _checkpoint_context, _checkpoint_saver
    if _checkpoint_context is not None:
        await _checkpoint_context.__aexit__(None, None, None)
    _checkpoint_context = None
    _checkpoint_saver = None

def create_session_factory(database_url: str):
    engine = _engines.get(database_url)
    if engine is None:
        engine = create_async_engine(database_url, pool_pre_ping=True)
        _engines[database_url] = engine
    return engine, async_sessionmaker(engine, expire_on_commit=False)


async def dispose_engines() -> None:
    await dispose_checkpointer()
    engines = list(_engines.values())
    _engines.clear()
    for engine in engines:
        await engine.dispose()


async def set_user_rls_context(session: AsyncSession, user_id: UUID) -> None:
    claims = json.dumps({"sub": str(user_id), "role": "authenticated"})
    await session.execute(text("SET LOCAL ROLE authenticated"))
    await session.execute(
        text("select set_config('request.jwt.claims', :claims, true)"),
        {"claims": claims},
    )
    await session.execute(
        text("select set_config('request.jwt.claim.sub', :sub, true)"),
        {"sub": str(user_id)},
    )


@asynccontextmanager
async def user_session(user_id: UUID) -> AsyncIterator[AsyncSession]:
    settings = get_settings()
    raw_url = settings.supabase_db_url.get_secret_value()
    if not raw_url:
        raise RuntimeError("SUPABASE_DB_URL is not configured")
    _, factory = create_session_factory(raw_url)
    async with factory() as session, session.begin():
        await set_user_rls_context(session, user_id)
        yield session
