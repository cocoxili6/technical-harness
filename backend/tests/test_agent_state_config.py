from langgraph.constants import CONFIG_KEY_CHECKPOINTER

from app import main


def test_state_config_pins_compiled_checkpointer_for_namespaced_reads(monkeypatch):
    sentinel = object()
    monkeypatch.setattr(main, "get_checkpointer", lambda: sentinel)
    config = {
        "configurable": {"thread_id": "t1", "checkpoint_ns": "user:abc"},
        "recursion_limit": 14,
    }

    pinned = main.state_config(config)

    assert pinned["configurable"][CONFIG_KEY_CHECKPOINTER] is sentinel
    assert pinned["configurable"]["checkpoint_ns"] == "user:abc"
    assert pinned["recursion_limit"] == 14
    assert CONFIG_KEY_CHECKPOINTER not in config["configurable"]


def test_state_config_passes_through_without_checkpointer(monkeypatch):
    monkeypatch.setattr(main, "get_checkpointer", lambda: None)
    config = {"configurable": {"thread_id": "t1"}}

    assert main.state_config(config) is config
