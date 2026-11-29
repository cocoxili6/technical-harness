-- 长期记忆图谱：置顶/编辑保护、主题、关系与墓碑

alter table public.memories
    add column if not exists pinned boolean not null default false,
    add column if not exists edited_at timestamptz;

create table if not exists public.memory_topics (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references auth.users(id) on delete cascade,
    name text not null,
    aliases jsonb not null default '[]'::jsonb,
    source text not null default 'manual' check (source in ('auto', 'manual')),
    created_at timestamptz not null default now(),
    unique (user_id, id)
);
create index if not exists memory_topics_user_created_idx
    on public.memory_topics(user_id, created_at);

create table if not exists public.memory_links (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references auth.users(id) on delete cascade,
    source_id uuid not null,
    target_id uuid not null,
    type text not null check (type in ('about', 'related', 'supersedes')),
    origin text not null default 'manual' check (origin in ('auto', 'manual')),
    created_at timestamptz not null default now(),
    unique (user_id, type, source_id, target_id)
);
create index if not exists memory_links_user_type_idx
    on public.memory_links(user_id, type);
create index if not exists memory_links_user_source_idx
    on public.memory_links(user_id, source_id);
create index if not exists memory_links_user_target_idx
    on public.memory_links(user_id, target_id);

create table if not exists public.memory_text_tombstones (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references auth.users(id) on delete cascade,
    text text not null,
    created_at timestamptz not null default now()
);
create index if not exists memory_text_tombstones_user_idx
    on public.memory_text_tombstones(user_id, created_at desc);

create table if not exists public.memory_topic_tombstones (
    user_id uuid not null references auth.users(id) on delete cascade,
    name_key text not null,
    created_at timestamptz not null default now(),
    primary key (user_id, name_key)
);

do $$
declare table_name text;
begin
  foreach table_name in array array[
    'memory_topics', 'memory_links', 'memory_text_tombstones', 'memory_topic_tombstones'
  ] loop
    execute format('alter table public.%I enable row level security', table_name);
    execute format('drop policy if exists user_isolation on public.%I', table_name);
    execute format(
      'create policy user_isolation on public.%I using (user_id = auth.uid()) with check (user_id = auth.uid())',
      table_name
    );
  end loop;
end $$;

grant select, insert, update, delete on
    public.memory_topics,
    public.memory_links,
    public.memory_text_tombstones,
    public.memory_topic_tombstones
to authenticated;
