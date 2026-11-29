import asyncio
from datetime import datetime, timezone
from uuid import uuid4

import pytest

from app import memory_ops
from app.memory import _name_key


class EmptyResult:
    def mappings(self):
        return self

    def first(self):
        return None

    def all(self):
        return []


class EmptySession:
    async def execute(self, statement, params=None):
        return EmptyResult()


class FakeTopicRepo:
    def __init__(self, topics=None, tombstones=None):
        self.topics = list(topics or [])
        self.tombstones = list(tombstones or [])
        self.created = []
        self.removed = []

    async def list_topics(self, user_id):
        return self.topics

    async def list_topic_tombstones(self, user_id):
        return self.tombstones

    async def remove_topic_tombstone(self, user_id, name_key):
        self.removed.append(name_key)

    async def create_topic(self, user_id, name, source):
        row = {
            "id": str(uuid4()),
            "name": name,
            "aliases": [],
            "source": source,
            "created_at": datetime.now(timezone.utc),
        }
        self.topics.append(row)
        self.created.append(row)
        return row


def test_ensure_topic_reuses_alias_instead_of_creating_duplicate():
    repo = FakeTopicRepo(
        [
            {
                "id": str(uuid4()),
                "name": "联邦学习",
                "aliases": ["FL"],
                "source": "auto",
                "created_at": datetime.now(timezone.utc),
            }
        ]
    )

    row = asyncio.run(memory_ops.ensure_topic(repo, uuid4(), "fl", "auto"))

    assert row is not None
    assert row["name"] == "联邦学习"
    assert repo.created == []


def test_deleted_topic_is_not_recreated_by_auto_extraction():
    repo = FakeTopicRepo(tombstones=[_name_key("联邦学习")])

    row = asyncio.run(memory_ops.ensure_topic(repo, uuid4(), "联邦学习", "auto"))

    assert row is None
    assert repo.created == []


def test_manual_topic_creation_lifts_the_tombstone():
    repo = FakeTopicRepo(tombstones=[_name_key("联邦学习")])

    row = asyncio.run(memory_ops.ensure_topic(repo, uuid4(), "联邦学习", "manual"))

    assert row is not None
    assert repo.created
    assert repo.removed == [_name_key("联邦学习")]


def test_link_key_treats_related_as_symmetric_but_keeps_direction_elsewhere():
    assert memory_ops._link_key("related", "a", "b") == memory_ops._link_key("related", "b", "a")
    assert memory_ops._link_key("about", "a", "b") != memory_ops._link_key("about", "b", "a")
    assert memory_ops._link_key("supersedes", "a", "b") != memory_ops._link_key("supersedes", "b", "a")


def test_about_link_requires_existing_memory_and_topic():
    with pytest.raises(ValueError):
        asyncio.run(
            memory_ops.add_link(
                EmptySession(), uuid4(), str(uuid4()), str(uuid4()), "about"
            )
        )


def test_link_cannot_point_at_itself():
    node = str(uuid4())
    with pytest.raises(ValueError):
        asyncio.run(memory_ops.add_link(EmptySession(), uuid4(), node, node, "supersedes"))


def test_unknown_link_type_is_rejected():
    with pytest.raises(ValueError):
        asyncio.run(
            memory_ops.add_link(
                EmptySession(), uuid4(), str(uuid4()), str(uuid4()), "parent"
            )
        )

