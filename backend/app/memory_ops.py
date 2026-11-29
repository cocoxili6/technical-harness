import json
import logging
import threading
from datetime import datetime, timezone
from typing import List, Optional, Tuple
from uuid import UUID

from langchain_core.messages import HumanMessage, SystemMessage

from .memory import (
    FORGET_THRESHOLD,
    LINK_TYPES,
    MAX_TOPICS,
    MAX_TOMBSTONES,
    MEMORY_KINDS,
    MERGE_SIMILARITY,
    REBUILD_PROMPT,
    TOMBSTONE_SIMILARITY,
    MemoryItem,
    MemoryStore,
    Topic,
    _content_text,
    _dice,
    _initial_stability,
    _name_key,
    _norm_text,
    _parse_rebuild,
    _tokens,
    reinforce,
)
from .repositories.memory import MemoryRepository

logger = logging.getLogger("harness.memory")


def as_uuid(value: str) -> UUID:
    try:
        return UUID(str(value))
    except (AttributeError, TypeError, ValueError) as exc:
        raise ValueError("无效的标识") from exc


def _iso(value) -> str:
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value or "")


def item_from_row(row: dict) -> MemoryItem:
    return MemoryItem(
        id=str(row["id"]),
        text=str(row["text"]),
        kind=str(row["kind"]),
        importance=int(row.get("importance") or 3),
        stability=float(row.get("stability") or 0.1),
        created_at=_iso(row.get("created_at")),
        last_recalled_at=_iso(row.get("last_recalled_at")),
        recall_count=int(row.get("recall_count") or 0),
        source=str(row.get("source") or "auto"),
        thread_id=str(row.get("thread_id") or ""),
        pinned=bool(row.get("pinned") or False),
        edited_at=_iso(row.get("edited_at")),
    )


def topic_from_row(row: dict) -> Topic:
    aliases = row.get("aliases") or []
    if isinstance(aliases, str):
        try:
            aliases = json.loads(aliases)
        except json.JSONDecodeError:
            aliases = []
    return Topic(
        id=str(row["id"]),
        name=str(row["name"]),
        created_at=_iso(row.get("created_at")),
        source=str(row.get("source") or "manual"),
        aliases=[str(alias) for alias in aliases],
    )


def link_from_row(row: dict) -> dict:
    return {
        "id": str(row["id"]),
        "source": str(row["source_id"]),
        "target": str(row["target_id"]),
        "type": str(row["type"]),
        "origin": str(row.get("origin") or "manual"),
        "created_at": _iso(row.get("created_at")),
    }


def build_snapshot(rows, topic_rows=(), link_rows=(), tombstones: int = 0) -> dict:
    now = datetime.now(timezone.utc)
    items = [item_from_row(row).public(now) for row in rows]
    items.sort(
        key=lambda raw: (raw["forgotten"], not raw["pinned"], -raw["retention"] * raw["importance"])
    )
    topics = [topic_from_row(row) for row in topic_rows]
    links = [link_from_row(row) for row in link_rows]
    counts = {}
    for link in links:
        if link["type"] == "about":
            counts[link["target"]] = counts.get(link["target"], 0) + 1
    topic_payload = [topic.public(counts.get(topic.id, 0)) for topic in topics]
    topic_payload.sort(key=lambda raw: (-raw["count"], raw["name"]))
    links.sort(key=lambda raw: raw["created_at"])
    active = [item for item in items if not item["forgotten"]]
    average = sum(item["retention"] for item in active) / len(active) if active else 0.0
    return {
        "items": items,
        "topics": topic_payload,
        "links": links,
        "stats": {
            "active": len(active),
            "forgotten": len(items) - len(active),
            "avg_retention": round(average, 3),
            "pinned": sum(1 for item in items if item["pinned"]),
            "topics": len(topic_payload),
            "links": len(links),
            "tombstones": tombstones,
        },
    }


def scoped_store(rows, topic_rows, link_rows) -> MemoryStore:
    """把数据库快照包装成 MemoryStore，驱动同一套检索/注入算法。"""
    store = MemoryStore.__new__(MemoryStore)
    store._lock = threading.Lock()
    store._save = lambda: None
    store._items = [item_from_row(row) for row in rows]
    store._topics = [topic_from_row(row) for row in topic_rows]
    store._links = [link_from_row(row) for row in link_rows]
    return store


async def snapshot_for(session, user_id: UUID) -> dict:
    repository = MemoryRepository(session)
    tombstones = await repository.list_text_tombstones(user_id)
    return build_snapshot(
        await repository.list_memories(user_id),
        await repository.list_topics(user_id),
        await repository.list_links(user_id),
        tombstones=len(tombstones),
    )


async def _matching_tombstone(repository: MemoryRepository, user_id: UUID, tokens: set):
    for tombstone in await repository.list_text_tombstones(user_id):
        if _dice(tokens, _tokens(tombstone)) >= TOMBSTONE_SIMILARITY:
            return tombstone
    return None


async def ensure_topic(
    repository: MemoryRepository, user_id: UUID, name: str, source: str = "manual"
) -> Optional[dict]:
    clean = _norm_text(name)[:40]
    key = _name_key(clean)
    if not clean or not key:
        return None
    topics = await repository.list_topics(user_id)
    for row in topics:
        topic = topic_from_row(row)
        if _name_key(topic.name) == key or any(_name_key(alias) == key for alias in topic.aliases):
            return row
    if key in set(await repository.list_topic_tombstones(user_id)):
        if source == "manual":
            await repository.remove_topic_tombstone(user_id, key)
        else:
            return None
    if len(topics) >= MAX_TOPICS:
        return None
    return await repository.create_topic(
        user_id, clean, source if source in ("auto", "manual") else "auto"
    )


def _link_key(link_type: str, source: str, target: str):
    if link_type == "related" and source > target:
        source, target = target, source
    return (link_type, source, target)


async def _find_link(
    repository: MemoryRepository, user_id: UUID, source_id: UUID, target_id: UUID, link_type: str
):
    for row in await repository.list_links(user_id):
        if str(row["type"]) != link_type:
            continue
        left, right = str(row["source_id"]), str(row["target_id"])
        if left == str(source_id) and right == str(target_id):
            return row
        if link_type == "related" and left == str(target_id) and right == str(source_id):
            return row
    return None


async def _ensure_link(
    repository: MemoryRepository,
    user_id: UUID,
    source_id: UUID,
    target_id: UUID,
    link_type: str,
    origin: str,
) -> Optional[dict]:
    existing = await _find_link(repository, user_id, source_id, target_id, link_type)
    if existing is not None:
        return existing
    created = await repository.create_link(user_id, source_id, target_id, link_type, origin)
    if created is None:
        return await _find_link(repository, user_id, source_id, target_id, link_type)
    return created


async def _remap_links(repository: MemoryRepository, user_id: UUID, old_id: str, new_id: str) -> None:
    links = await repository.list_links(user_id)
    existing = {}
    affected = []
    for row in links:
        source, target = str(row["source_id"]), str(row["target_id"])
        if old_id in (source, target):
            affected.append(row)
        else:
            existing[_link_key(str(row["type"]), source, target)] = row
    for row in affected:
        await repository.delete_link(user_id, UUID(str(row["id"])))
        source = new_id if str(row["source_id"]) == old_id else str(row["source_id"])
        target = new_id if str(row["target_id"]) == old_id else str(row["target_id"])
        if source == target:
            continue
        key = _link_key(str(row["type"]), source, target)
        if key in existing:
            continue
        existing[key] = await repository.create_link(
            user_id, UUID(source), UUID(target), str(row["type"]), str(row.get("origin") or "manual")
        )


async def _merge_or_create(
    repository: MemoryRepository,
    user_id: UUID,
    text: str,
    kind: str,
    importance: int,
    source: str,
    thread_id: Optional[UUID],
) -> Tuple[MemoryItem, bool]:
    tokens = _tokens(text)
    now = datetime.now(timezone.utc)
    for row in await repository.list_memories(user_id):
        item = item_from_row(row)
        if _dice(tokens, _tokens(item.text)) < MERGE_SIMILARITY:
            continue
        if not (item.pinned or item.edited_at):
            if len(text) > len(item.text):
                item.text = text
            if kind in MEMORY_KINDS and item.kind == "fact":
                item.kind = kind
        item.importance = max(item.importance, importance)
        edited_at = row.get("edited_at")
        await repository.replace_memory_fields(
            user_id,
            UUID(item.id),
            item.text,
            item.kind,
            item.importance,
            item.pinned,
            edited_at if isinstance(edited_at, datetime) else None,
        )
        reinforce(item, now)
        await repository.reinforce_memory(user_id, UUID(item.id), item.stability)
        return item, False
    created = await repository.create_memory(
        user_id,
        text,
        kind if kind in MEMORY_KINDS else "fact",
        importance,
        _initial_stability(importance, kind),
        source=source,
        thread_id=thread_id,
    )
    return item_from_row(created), True


async def add_manual_memory(session, user_id: UUID, text: str, kind: str, importance: int) -> None:
    repository = MemoryRepository(session)
    clean = _norm_text(text)
    if not clean:
        raise ValueError("记忆内容不能为空")
    if len(clean) > 300:
        raise ValueError("记忆内容需在 1-300 字之间")
    tombstone = await _matching_tombstone(repository, user_id, _tokens(clean))
    if tombstone is not None:
        await repository.delete_text_tombstone(user_id, tombstone)
    await _merge_or_create(
        repository,
        user_id,
        clean,
        kind if kind in MEMORY_KINDS else "fact",
        max(1, min(5, importance)),
        "manual",
        None,
    )


async def update_memory(
    session,
    user_id: UUID,
    memory_id: UUID,
    text: Optional[str] = None,
    kind: Optional[str] = None,
    importance: Optional[int] = None,
    pinned: Optional[bool] = None,
) -> bool:
    repository = MemoryRepository(session)
    row = await repository.get_memory(user_id, memory_id)
    if row is None:
        return False
    current = item_from_row(row)
    changed = False
    if text is not None:
        clean = _norm_text(text)
        if not clean or len(clean) > 300:
            raise ValueError("记忆内容需在 1-300 字之间")
        if clean != current.text:
            current.text = clean
            changed = True
    if kind is not None:
        if kind not in MEMORY_KINDS:
            raise ValueError("未知的记忆类别")
        if kind != current.kind:
            current.kind = kind
            changed = True
    if importance is not None:
        value = max(1, min(5, int(importance)))
        if value != current.importance:
            current.importance = value
            changed = True
    if pinned is not None:
        current.pinned = bool(pinned)
    edited_at = row.get("edited_at")
    await repository.replace_memory_fields(
        user_id,
        memory_id,
        current.text,
        current.kind,
        current.importance,
        current.pinned,
        datetime.now(timezone.utc)
        if changed
        else (edited_at if isinstance(edited_at, datetime) else None),
    )
    return True


async def delete_memory(session, user_id: UUID, memory_id: UUID) -> bool:
    repository = MemoryRepository(session)
    row = await repository.get_memory(user_id, memory_id)
    if row is None:
        return False
    await repository.add_text_tombstone(user_id, item_from_row(row).text)
    await repository.prune_text_tombstones(user_id, MAX_TOMBSTONES)
    await repository.delete_links_touching(user_id, memory_id)
    return await repository.delete_memory(user_id, memory_id)


async def merge_memories(session, user_id: UUID, source_id: UUID, target_id: UUID) -> bool:
    if source_id == target_id:
        raise ValueError("不能合并到自身")
    repository = MemoryRepository(session)
    source = await repository.get_memory(user_id, source_id)
    target = await repository.get_memory(user_id, target_id)
    if source is None or target is None:
        return False
    source_item = item_from_row(source)
    target_item = item_from_row(target)
    await repository.add_text_tombstone(user_id, source_item.text)
    await repository.prune_text_tombstones(user_id, MAX_TOMBSTONES)
    await repository.replace_memory_fields(
        user_id,
        target_id,
        target_item.text,
        target_item.kind,
        max(source_item.importance, target_item.importance),
        target_item.pinned or source_item.pinned,
        datetime.now(timezone.utc),
    )
    await _remap_links(repository, user_id, str(source_id), str(target_id))
    await repository.delete_memory(user_id, source_id)
    return True


async def create_topic(session, user_id: UUID, name: str) -> None:
    repository = MemoryRepository(session)
    topic = await ensure_topic(repository, user_id, name, "manual")
    if topic is None:
        raise ValueError("主题不可用（可能已被删除）")


async def rename_topic(session, user_id: UUID, topic_id: UUID, name: str) -> bool:
    repository = MemoryRepository(session)
    row = await repository.get_topic(user_id, topic_id)
    if row is None:
        return False
    topic = topic_from_row(row)
    clean = _norm_text(name)[:40]
    if not clean:
        raise ValueError("主题名不能为空")
    if _name_key(clean) == _name_key(topic.name):
        return True
    for other in await repository.list_topics(user_id):
        if str(other["id"]) == str(topic_id):
            continue
        other_topic = topic_from_row(other)
        keys = [_name_key(other_topic.name)] + [_name_key(alias) for alias in other_topic.aliases]
        if _name_key(clean) in keys:
            raise ValueError("同名主题已存在，请使用「合并主题」")
    aliases = list(topic.aliases)
    if all(_name_key(alias) != _name_key(topic.name) for alias in aliases):
        aliases.append(topic.name)
    aliases = aliases[-8:]
    await repository.update_topic(user_id, topic_id, clean, aliases)
    return True


async def delete_topic(session, user_id: UUID, topic_id: UUID) -> bool:
    repository = MemoryRepository(session)
    row = await repository.get_topic(user_id, topic_id)
    if row is None:
        return False
    topic = topic_from_row(row)
    for name in [topic.name] + list(topic.aliases):
        key = _name_key(name)
        if key:
            await repository.add_topic_tombstone(user_id, key)
    await repository.prune_topic_tombstones(user_id, MAX_TOMBSTONES)
    await repository.delete_links_touching(user_id, topic_id)
    return await repository.delete_topic(user_id, topic_id)


async def merge_topics(session, user_id: UUID, source_id: UUID, target_id: UUID) -> bool:
    if source_id == target_id:
        raise ValueError("不能合并到自身")
    repository = MemoryRepository(session)
    source = await repository.get_topic(user_id, source_id)
    target = await repository.get_topic(user_id, target_id)
    if source is None or target is None:
        return False
    source_topic = topic_from_row(source)
    target_topic = topic_from_row(target)
    aliases = list(target_topic.aliases)
    for name in [source_topic.name] + list(source_topic.aliases):
        if _name_key(name) == _name_key(target_topic.name):
            continue
        if all(_name_key(alias) != _name_key(name) for alias in aliases):
            aliases.append(name)
    aliases = aliases[-8:]
    await repository.update_topic(user_id, target_id, target_topic.name, aliases)
    await _remap_links(repository, user_id, str(source_id), str(target_id))
    await repository.delete_topic(user_id, source_id)
    return True


async def attach_topic(
    session, user_id: UUID, memory_id: UUID, name: str, origin: str = "manual"
) -> None:
    repository = MemoryRepository(session)
    if await repository.get_memory(user_id, memory_id) is None:
        raise LookupError("记忆不存在")
    topic = await ensure_topic(
        repository, user_id, name, "manual" if origin == "manual" else "auto"
    )
    if topic is None:
        raise ValueError("主题不可用（可能已被删除或数量已达上限）")
    await _ensure_link(
        repository, user_id, memory_id, UUID(str(topic["id"])), "about", origin
    )


async def add_link(session, user_id: UUID, source: str, target: str, link_type: str) -> None:
    if link_type not in LINK_TYPES:
        raise ValueError("未知的关系类型")
    source_id = as_uuid(source)
    target_id = as_uuid(target)
    repository = MemoryRepository(session)
    if source_id == target_id:
        valid = False
    elif link_type == "about":
        valid = (
            await repository.get_memory(user_id, source_id) is not None
            and await repository.get_topic(user_id, target_id) is not None
        )
    elif link_type == "related":
        valid = (
            await repository.get_topic(user_id, source_id) is not None
            and await repository.get_topic(user_id, target_id) is not None
        )
    else:
        valid = (
            await repository.get_memory(user_id, source_id) is not None
            and await repository.get_memory(user_id, target_id) is not None
        )
    if not valid:
        raise ValueError(
            "关系不合法：请检查节点类型（属于：记忆→主题；相关：主题→主题；替代：记忆→记忆）"
        )
    await _ensure_link(repository, user_id, source_id, target_id, link_type, "manual")


async def remove_link(session, user_id: UUID, link_id: UUID) -> bool:
    repository = MemoryRepository(session)
    if await repository.get_link(user_id, link_id) is None:
        return False
    return await repository.delete_link(user_id, link_id)


async def extraction_prompt_parts(
    session,
    user_id: UUID,
    message: str,
    answer: str,
    profile_text: str = "",
) -> List[str]:
    repository = MemoryRepository(session)
    now = datetime.now(timezone.utc)
    items = [
        item
        for item in (item_from_row(row) for row in await repository.list_memories(user_id))
        if item.retention(now) >= FORGET_THRESHOLD
    ]
    items.sort(key=lambda item: item.retention(now) * item.importance, reverse=True)
    memory_lines = [f"{item.id} | {item.kind} | {item.text[:40]}" for item in items[:24]]
    topic_names = [
        topic_from_row(row).name for row in await repository.list_topics(user_id)
    ][:60]
    parts = [f"【用户消息】\n{message[:1500]}", f"【助手回答】\n{answer[:2000]}"]
    if profile_text:
        parts.append(f"【界面学习画像】\n{profile_text}")
    if topic_names:
        parts.append("【已有主题】\n" + "、".join(topic_names))
    if memory_lines:
        parts.append("【已有记忆】\n" + "\n".join(memory_lines))
    return parts


async def apply_extraction(
    session,
    user_id: UUID,
    entries: List[dict],
    topic_links: List[dict],
    thread_id: UUID,
) -> int:
    repository = MemoryRepository(session)
    created_count = 0
    for entry in entries:
        clean = _norm_text(entry.get("text") or "")
        if not clean:
            continue
        if await _matching_tombstone(repository, user_id, _tokens(clean)) is not None:
            continue
        kind = entry.get("kind") if entry.get("kind") in MEMORY_KINDS else "fact"
        importance = max(1, min(5, int(entry.get("importance") or 3)))
        item, created = await _merge_or_create(
            repository, user_id, clean, kind, importance, "auto", thread_id
        )
        if created:
            created_count += 1
        for name in (entry.get("topics") or [])[:3]:
            topic = await ensure_topic(repository, user_id, name, "auto")
            if topic is None:
                continue
            await _ensure_link(
                repository, user_id, UUID(item.id), UUID(str(topic["id"])), "about", "auto"
            )
        for old_id in entry.get("supersedes") or []:
            try:
                old_uuid = UUID(str(old_id))
            except ValueError:
                continue
            if str(old_uuid) == item.id:
                continue
            if await repository.get_memory(user_id, old_uuid) is None:
                continue
            await _ensure_link(
                repository, user_id, UUID(item.id), old_uuid, "supersedes", "auto"
            )
    for pair in topic_links:
        left = await ensure_topic(repository, user_id, pair.get("from") or "", "auto")
        right = await ensure_topic(repository, user_id, pair.get("to") or "", "auto")
        if left is None or right is None or str(left["id"]) == str(right["id"]):
            continue
        await _ensure_link(
            repository, user_id, UUID(str(left["id"])), UUID(str(right["id"])), "related", "auto"
        )
    return created_count


async def rebuild_graph(session, user_id: UUID, llm, force: bool = False) -> dict:
    repository = MemoryRepository(session)
    now = datetime.now(timezone.utc)
    items = [
        item
        for item in (item_from_row(row) for row in await repository.list_memories(user_id))
        if item.retention(now) >= FORGET_THRESHOLD
    ]
    link_rows = await repository.list_links(user_id)
    tagged = {
        str(row["source_id"])
        for row in link_rows
        if str(row["type"]) == "about" and str(row.get("origin")) == "auto"
    }
    if not force:
        items = [item for item in items if item.id not in tagged]
    items = items[:240]
    if not items:
        return {"tagged": 0, "batches": 0, "candidates": 0}
    topic_names = [
        topic_from_row(row).name for row in await repository.list_topics(user_id)
    ][:60]
    batches = [items[index : index + 30] for index in range(0, len(items), 30)]
    applied = 0
    for batch in batches:
        lines = [f"{item.id} | {item.kind} | {item.text[:60]}" for item in batch]
        parts = []
        if topic_names:
            parts.append("【已有主题】\n" + "、".join(topic_names))
        parts.append("【记忆】\n" + "\n".join(lines))
        try:
            response = await llm.ainvoke(
                [
                    SystemMessage(content=REBUILD_PROMPT),
                    HumanMessage(content="\n\n".join(parts)),
                ]
            )
            entries, pairs = _parse_rebuild(_content_text(response.content))
        except Exception:
            logger.exception("主题整理批次失败，跳过本批")
            continue
        batch_ids = {item.id for item in batch}
        for entry in entries:
            if entry["id"] not in batch_ids or not entry["topics"]:
                continue
            if force:
                await repository.delete_auto_about_links(user_id, [UUID(entry["id"])])
            for name in entry["topics"][:3]:
                topic = await ensure_topic(repository, user_id, name, "auto")
                if topic is None:
                    continue
                await _ensure_link(
                    repository, user_id, UUID(entry["id"]), UUID(str(topic["id"])), "about", "auto"
                )
            applied += 1
        for pair in pairs:
            left = await ensure_topic(repository, user_id, pair["from"], "auto")
            right = await ensure_topic(repository, user_id, pair["to"], "auto")
            if left is None or right is None or str(left["id"]) == str(right["id"]):
                continue
            await _ensure_link(
                repository, user_id, UUID(str(left["id"])), UUID(str(right["id"])), "related", "auto"
            )
    logger.info("主题整理完成：%d 条记忆已标注，%d 批", applied, len(batches))
    return {"tagged": applied, "batches": len(batches), "candidates": len(items)}
