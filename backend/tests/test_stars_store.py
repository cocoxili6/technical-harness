import hashlib
from datetime import datetime, timedelta, timezone

from app.stars import store as stars_store


def test_password_hash_roundtrip_and_rejects_wrong_password():
    stored = stars_store.hash_password("correct horse")

    assert stored.startswith("scrypt$16384$8$1$")
    assert stars_store.verify_password(stored, "correct horse")
    assert not stars_store.verify_password(stored, "wrong password")
    assert not stars_store.verify_password("not-a-stored-hash", "correct horse")
    assert not stars_store.verify_password("bcrypt$x$y$z$a$b", "correct horse")


def test_iso_formats_naive_and_offset_timestamps_as_utc():
    assert (
        stars_store._iso(datetime(2026, 11, 29, 8, 30, 0))
        == "2026-11-29T08:30:00Z"
    )
    aware = datetime(2026, 11, 29, 16, 30, 0, tzinfo=timezone(timedelta(hours=8)))
    assert stars_store._iso(aware) == "2026-11-29T08:30:00Z"


def test_token_hash_is_sha256_hex():
    assert stars_store._hash_token("abc123") == hashlib.sha256(
        b"abc123"
    ).hexdigest()


def test_like_pattern_escapes_wildcards():
    assert stars_store._like_pattern("汤") == "%汤%"
    assert stars_store._like_pattern("100%") == "%100\\%%"
    assert stars_store._like_pattern("a_b") == "%a\\_b%"
    assert stars_store._like_pattern("c\\d") == "%c\\\\d%"


def test_paper_columns_use_named_binds_for_postgres():
    assert ":viewer_id" in stars_store.PAPER_COLUMNS
    assert "%s" not in stars_store.PAPER_COLUMNS
