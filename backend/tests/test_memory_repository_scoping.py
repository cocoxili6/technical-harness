import asyncio
from uuid import uuid4

from app.repositories.memory import MemoryRepository


class Result:
    def __init__(self, row=None):
        self.row = row

    def mappings(self):
        return self

    def first(self):
        return self.row

    def all(self):
        return []


class RecordingSession:
    def __init__(self, results=None):
        self.calls = []
        self.results = iter(results or [])

    async def execute(self, statement, params=None):
        self.calls.append((str(statement), params or {}))
        return next(self.results, Result())


def test_memory_update_scopes_to_the_authenticated_user():
    user_id = uuid4()
    memory_id = uuid4()
    session = RecordingSession()

    asyncio.run(
        MemoryRepository(session).replace_memory_fields(
            user_id, memory_id, "text", "fact", 3, False, None
        )
    )

    statement, params = session.calls[0]
    assert "user_id = :user_id" in statement
    assert params["user_id"] == str(user_id)
    assert params["memory_id"] == str(memory_id)


def test_topic_listing_scopes_to_the_authenticated_user():
    user_id = uuid4()
    session = RecordingSession()

    asyncio.run(MemoryRepository(session).list_topics(user_id))

    statement, params = session.calls[0]
    assert "where user_id = :user_id" in statement
    assert params == {"user_id": str(user_id)}


def test_link_creation_scopes_to_the_authenticated_user():
    user_id = uuid4()
    session = RecordingSession()

    asyncio.run(
        MemoryRepository(session).create_link(
            user_id, uuid4(), uuid4(), "about", "manual"
        )
    )

    statement, params = session.calls[0]
    assert "user_id" in statement
    assert params["user_id"] == str(user_id)
    assert params["type"] == "about"


def test_link_cleanup_scopes_to_the_authenticated_user():
    user_id = uuid4()
    node_id = uuid4()
    session = RecordingSession()

    asyncio.run(MemoryRepository(session).delete_links_touching(user_id, node_id))

    statement, params = session.calls[0]
    assert "user_id = :user_id" in statement
    assert params == {"user_id": str(user_id), "node_id": str(node_id)}
