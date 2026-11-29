from datetime import datetime, timedelta, timezone
from uuid import uuid4

from app import memory_ops
from app.main import memory_snapshot


def test_progress_memory_older_than_ninety_days_is_reported_forgotten():
    now = datetime.now(timezone.utc)
    snapshot = memory_snapshot(
        [
            {
                "id": uuid4(),
                "text": "completed an old milestone",
                "kind": "progress",
                "importance": 5,
                "stability": 3650,
                "created_at": now - timedelta(days=100),
                "last_recalled_at": now - timedelta(days=100),
                "recall_count": 0,
                "source": "auto",
                "thread_id": None,
            }
        ]
    )

    assert snapshot["items"][0]["forgotten"] is True
    assert snapshot["stats"]["forgotten"] == 1


def test_pinned_memory_is_not_reported_forgotten():
    now = datetime.now(timezone.utc)
    snapshot = memory_snapshot(
        [
            {
                "id": uuid4(),
                "text": "pinned preference",
                "kind": "progress",
                "importance": 3,
                "stability": 1,
                "created_at": now - timedelta(days=100),
                "last_recalled_at": now - timedelta(days=100),
                "recall_count": 0,
                "source": "manual",
                "thread_id": None,
                "pinned": True,
                "edited_at": None,
            }
        ]
    )

    assert snapshot["items"][0]["forgotten"] is False
    assert snapshot["stats"]["pinned"] == 1


def test_snapshot_reports_topics_links_and_topic_counts():
    now = datetime.now(timezone.utc)
    memory_id = str(uuid4())
    topic_id = str(uuid4())
    snapshot = memory_ops.build_snapshot(
        [
            {
                "id": memory_id,
                "text": "对联邦学习隐私保护感兴趣",
                "kind": "interest",
                "importance": 4,
                "stability": 30,
                "created_at": now,
                "last_recalled_at": now,
                "recall_count": 1,
                "source": "auto",
                "thread_id": None,
                "pinned": False,
                "edited_at": None,
            }
        ],
        [
            {
                "id": topic_id,
                "name": "联邦学习",
                "aliases": ["FL"],
                "created_at": now,
                "source": "auto",
            }
        ],
        [
            {
                "id": str(uuid4()),
                "source_id": memory_id,
                "target_id": topic_id,
                "type": "about",
                "origin": "auto",
                "created_at": now,
            }
        ],
    )

    assert snapshot["topics"][0]["name"] == "联邦学习"
    assert snapshot["topics"][0]["count"] == 1
    assert snapshot["topics"][0]["aliases"] == ["FL"]
    assert snapshot["links"][0]["source"] == memory_id
    assert snapshot["stats"]["topics"] == 1
    assert snapshot["stats"]["links"] == 1

