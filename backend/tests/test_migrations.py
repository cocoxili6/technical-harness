from pathlib import Path


MIGRATIONS = Path(__file__).parents[1] / "migrations"
MIGRATION = MIGRATIONS / "0001_user_data.sql"
MEMORY_GRAPH_MIGRATION = MIGRATIONS / "0002_memory_graph.sql"
STARS_MIGRATION = MIGRATIONS / "0003_stars.sql"
STARS_TABLES = (
    "stars_users",
    "stars_sessions",
    "stars_papers",
    "stars_reviews",
    "stars_favorites",
    "stars_salon_messages",
    "stars_wallet_ledger",
)
OWNED_TABLES = (
    "threads",
    "messages",
    "memories",
    "paper_catalog",
    "tool_runs",
    "context_summaries",
)
MEMORY_GRAPH_TABLES = (
    "memory_topics",
    "memory_links",
    "memory_text_tombstones",
    "memory_topic_tombstones",
)


def test_each_user_owned_table_has_rls_and_auth_uid_policy():
    sql = MIGRATION.read_text(encoding="utf-8").lower()

    for table in OWNED_TABLES:
        assert f"'{table}'" in sql
    assert "alter table public.%i enable row level security" in sql
    assert "create policy user_isolation on public.%i using" in sql
    assert "using (user_id = auth.uid())" in sql
    assert "with check (user_id = auth.uid())" in sql


def test_child_rows_are_composite_scoped_to_their_parent_user():
    sql = MIGRATION.read_text(encoding="utf-8").lower()

    assert "foreign key (user_id, thread_id)" in sql
    assert "references public.threads(user_id, id)" in sql


def test_memory_graph_migration_adds_pinned_and_scoped_tables_with_rls():
    sql = MEMORY_GRAPH_MIGRATION.read_text(encoding="utf-8").lower()

    assert "add column if not exists pinned" in sql
    assert "add column if not exists edited_at" in sql
    for table in MEMORY_GRAPH_TABLES:
        assert f"'{table}'" in sql
    assert "alter table public.%i enable row level security" in sql
    assert "using (user_id = auth.uid())" in sql
    assert "with check (user_id = auth.uid())" in sql


def test_stars_migration_creates_tables_and_locks_out_supabase_roles():
    sql = STARS_MIGRATION.read_text(encoding="utf-8").lower()

    for table in STARS_TABLES:
        assert f"create table if not exists public.{table}" in sql
        assert f"'{table}'" in sql
    # 群星使用独立账号体系，表权限只留给后端 postgres 连接
    assert "alter table public.%i enable row level security" in sql
    assert "revoke all on table public.%i from anon, authenticated" in sql
    assert "create policy" not in sql
    assert "unique (paper_id, user_id)" in sql
    assert "check (score between 1 and 5)" in sql

