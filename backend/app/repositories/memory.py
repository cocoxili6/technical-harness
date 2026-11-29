import json
from datetime import datetime
from typing import List, Optional
from uuid import UUID, uuid4

from sqlalchemy import bindparam, text
from sqlalchemy.ext.asyncio import AsyncSession


class MemoryRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def list_memories(self, user_id: UUID) -> list[dict]:
        result = await self.session.execute(
            text("select * from public.memories where user_id = :user_id order by created_at desc"),
            {"user_id": str(user_id)},
        )
        return [dict(row) for row in result.mappings().all()]

    async def get_memory(self, user_id: UUID, memory_id: UUID) -> Optional[dict]:
        result = await self.session.execute(
            text(
                "select * from public.memories where user_id = :user_id and id = :memory_id"
            ),
            {"user_id": str(user_id), "memory_id": str(memory_id)},
        )
        row = result.mappings().first()
        return dict(row) if row else None

    async def create_memory(
        self, user_id: UUID, content: str, kind: str, importance: int,
        stability: float, source: str = "manual", thread_id: UUID | None = None,
    ) -> dict:
        result = await self.session.execute(
            text("""
                insert into public.memories
                    (id, user_id, text, kind, importance, stability, source, thread_id)
                values (:id, :user_id, :text, :kind, :importance, :stability, :source, :thread_id)
                returning *
            """),
            {
                "id": str(uuid4()), "user_id": str(user_id), "text": content,
                "kind": kind, "importance": importance, "stability": stability,
                "source": source, "thread_id": str(thread_id) if thread_id else None,
            },
        )
        return dict(result.mappings().one())

    async def review_memory(self, user_id: UUID, memory_id: UUID) -> bool:
        result = await self.session.execute(
            text("""
                update public.memories
                set last_recalled_at = now(), recall_count = recall_count + 1,
                    stability = least(stability * 1.5 + 0.5, 3650)
                where user_id = :user_id and id = :memory_id
                returning id
            """),
            {"user_id": str(user_id), "memory_id": str(memory_id)},
        )
        return result.first() is not None

    async def delete_memory(self, user_id: UUID, memory_id: UUID) -> bool:
        result = await self.session.execute(
            text("delete from public.memories where user_id = :user_id and id = :memory_id returning id"),
            {"user_id": str(user_id), "memory_id": str(memory_id)},
        )
        return result.first() is not None

    async def replace_memory_fields(
        self,
        user_id: UUID,
        memory_id: UUID,
        text_value: str,
        kind: str,
        importance: int,
        pinned: bool,
        edited_at: Optional[datetime],
    ) -> Optional[dict]:
        result = await self.session.execute(
            text("""
                update public.memories
                set text = :text, kind = :kind, importance = :importance,
                    pinned = :pinned, edited_at = :edited_at
                where user_id = :user_id and id = :memory_id
                returning *
            """),
            {
                "user_id": str(user_id),
                "memory_id": str(memory_id),
                "text": text_value,
                "kind": kind,
                "importance": importance,
                "pinned": pinned,
                "edited_at": edited_at,
            },
        )
        row = result.mappings().first()
        return dict(row) if row else None

    async def reinforce_memory(self, user_id: UUID, memory_id: UUID, stability: float) -> bool:
        result = await self.session.execute(
            text("""
                update public.memories
                set stability = :stability, last_recalled_at = now(),
                    recall_count = recall_count + 1
                where user_id = :user_id and id = :memory_id
                returning id
            """),
            {
                "user_id": str(user_id),
                "memory_id": str(memory_id),
                "stability": stability,
            },
        )
        return result.first() is not None

    async def list_topics(self, user_id: UUID) -> list[dict]:
        result = await self.session.execute(
            text("select * from public.memory_topics where user_id = :user_id order by created_at"),
            {"user_id": str(user_id)},
        )
        return [dict(row) for row in result.mappings().all()]

    async def get_topic(self, user_id: UUID, topic_id: UUID) -> Optional[dict]:
        result = await self.session.execute(
            text(
                "select * from public.memory_topics where user_id = :user_id and id = :topic_id"
            ),
            {"user_id": str(user_id), "topic_id": str(topic_id)},
        )
        row = result.mappings().first()
        return dict(row) if row else None

    async def count_topics(self, user_id: UUID) -> int:
        result = await self.session.execute(
            text("select count(*) as total from public.memory_topics where user_id = :user_id"),
            {"user_id": str(user_id)},
        )
        row = result.mappings().first()
        return int(row["total"]) if row else 0

    async def create_topic(
        self,
        user_id: UUID,
        name: str,
        source: str,
        aliases: Optional[List[str]] = None,
    ) -> dict:
        result = await self.session.execute(
            text("""
                insert into public.memory_topics (id, user_id, name, aliases, source)
                values (:id, :user_id, :name, cast(:aliases as jsonb), :source)
                returning *
            """),
            {
                "id": str(uuid4()),
                "user_id": str(user_id),
                "name": name,
                "aliases": json.dumps(aliases or [], ensure_ascii=False),
                "source": source,
            },
        )
        return dict(result.mappings().one())

    async def update_topic(
        self,
        user_id: UUID,
        topic_id: UUID,
        name: str,
        aliases: List[str],
    ) -> Optional[dict]:
        result = await self.session.execute(
            text("""
                update public.memory_topics
                set name = :name, aliases = cast(:aliases as jsonb)
                where user_id = :user_id and id = :topic_id
                returning *
            """),
            {
                "user_id": str(user_id),
                "topic_id": str(topic_id),
                "name": name,
                "aliases": json.dumps(aliases, ensure_ascii=False),
            },
        )
        row = result.mappings().first()
        return dict(row) if row else None

    async def delete_topic(self, user_id: UUID, topic_id: UUID) -> bool:
        result = await self.session.execute(
            text("delete from public.memory_topics where user_id = :user_id and id = :topic_id returning id"),
            {"user_id": str(user_id), "topic_id": str(topic_id)},
        )
        return result.first() is not None

    async def list_links(self, user_id: UUID) -> list[dict]:
        result = await self.session.execute(
            text("select * from public.memory_links where user_id = :user_id order by created_at"),
            {"user_id": str(user_id)},
        )
        return [dict(row) for row in result.mappings().all()]

    async def get_link(self, user_id: UUID, link_id: UUID) -> Optional[dict]:
        result = await self.session.execute(
            text(
                "select * from public.memory_links where user_id = :user_id and id = :link_id"
            ),
            {"user_id": str(user_id), "link_id": str(link_id)},
        )
        row = result.mappings().first()
        return dict(row) if row else None

    async def create_link(
        self,
        user_id: UUID,
        source_id: UUID,
        target_id: UUID,
        link_type: str,
        origin: str,
    ) -> Optional[dict]:
        result = await self.session.execute(
            text("""
                insert into public.memory_links
                    (id, user_id, source_id, target_id, type, origin)
                values (:id, :user_id, :source_id, :target_id, :type, :origin)
                on conflict (user_id, type, source_id, target_id) do nothing
                returning *
            """),
            {
                "id": str(uuid4()),
                "user_id": str(user_id),
                "source_id": str(source_id),
                "target_id": str(target_id),
                "type": link_type,
                "origin": origin,
            },
        )
        row = result.mappings().first()
        return dict(row) if row else None

    async def delete_link(self, user_id: UUID, link_id: UUID) -> bool:
        result = await self.session.execute(
            text("delete from public.memory_links where user_id = :user_id and id = :link_id returning id"),
            {"user_id": str(user_id), "link_id": str(link_id)},
        )
        return result.first() is not None

    async def delete_links_touching(self, user_id: UUID, node_id: UUID) -> None:
        await self.session.execute(
            text("""
                delete from public.memory_links
                where user_id = :user_id and (source_id = :node_id or target_id = :node_id)
            """),
            {"user_id": str(user_id), "node_id": str(node_id)},
        )

    async def delete_auto_about_links(self, user_id: UUID, memory_ids: List[UUID]) -> None:
        if not memory_ids:
            return
        statement = text("""
            delete from public.memory_links
            where user_id = :user_id and type = 'about' and origin = 'auto'
              and source_id in :memory_ids
        """).bindparams(bindparam("memory_ids", expanding=True))
        await self.session.execute(
            statement,
            {"user_id": str(user_id), "memory_ids": [str(item) for item in memory_ids]},
        )

    async def add_text_tombstone(self, user_id: UUID, content: str) -> None:
        await self.session.execute(
            text("""
                insert into public.memory_text_tombstones (id, user_id, text)
                values (:id, :user_id, :text)
            """),
            {"id": str(uuid4()), "user_id": str(user_id), "text": content},
        )

    async def delete_text_tombstone(self, user_id: UUID, content: str) -> None:
        await self.session.execute(
            text("""
                delete from public.memory_text_tombstones
                where user_id = :user_id and text = :text
            """),
            {"user_id": str(user_id), "text": content},
        )

    async def list_text_tombstones(self, user_id: UUID, limit: int = 200) -> list[str]:
        result = await self.session.execute(
            text("""
                select text from public.memory_text_tombstones
                where user_id = :user_id
                order by created_at desc
                limit :limit
            """),
            {"user_id": str(user_id), "limit": limit},
        )
        return [str(row["text"]) for row in result.mappings().all()]

    async def prune_text_tombstones(self, user_id: UUID, keep: int = 200) -> None:
        await self.session.execute(
            text("""
                delete from public.memory_text_tombstones
                where user_id = :user_id
                  and id not in (
                    select id from public.memory_text_tombstones
                    where user_id = :user_id
                    order by created_at desc
                    limit :keep
                  )
            """),
            {"user_id": str(user_id), "keep": keep},
        )

    async def add_topic_tombstone(self, user_id: UUID, name_key: str) -> None:
        await self.session.execute(
            text("""
                insert into public.memory_topic_tombstones (user_id, name_key)
                values (:user_id, :name_key)
                on conflict (user_id, name_key) do nothing
            """),
            {"user_id": str(user_id), "name_key": name_key},
        )

    async def remove_topic_tombstone(self, user_id: UUID, name_key: str) -> None:
        await self.session.execute(
            text("""
                delete from public.memory_topic_tombstones
                where user_id = :user_id and name_key = :name_key
            """),
            {"user_id": str(user_id), "name_key": name_key},
        )

    async def list_topic_tombstones(self, user_id: UUID) -> list[str]:
        result = await self.session.execute(
            text("""
                select name_key from public.memory_topic_tombstones
                where user_id = :user_id
                order by created_at desc
            """),
            {"user_id": str(user_id)},
        )
        return [str(row["name_key"]) for row in result.mappings().all()]

    async def prune_topic_tombstones(self, user_id: UUID, keep: int = 200) -> None:
        await self.session.execute(
            text("""
                delete from public.memory_topic_tombstones
                where user_id = :user_id
                  and name_key not in (
                    select name_key from public.memory_topic_tombstones
                    where user_id = :user_id
                    order by created_at desc
                    limit :keep
                  )
            """),
            {"user_id": str(user_id), "keep": keep},
        )
