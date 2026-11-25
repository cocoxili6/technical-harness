import json
import logging
import math
import os
import re
import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from uuid import uuid4

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI

from .config import Settings

logger = logging.getLogger("harness.memory")

FORGET_THRESHOLD = 0.10
INITIAL_STABILITY_BASE = 3.0
INITIAL_STABILITY_PER_IMPORTANCE = 3.0
RECALL_GROWTH = 1.5
MAX_STABILITY_DAYS = 3650.0
MAX_ITEMS = 300
MAX_TOPICS = 160
MAX_TOMBSTONES = 200
MERGE_SIMILARITY = 0.5
TOMBSTONE_SIMILARITY = 0.8

PINNED_LIMIT = 5
PINNED_CHARS = 300
GRAPH_TOPIC_LIMIT = 4
GRAPH_RELATED_TOPICS = 6

MEMORY_KINDS = ("interest", "background", "goal", "preference", "progress", "fact")
LINK_TYPES = ("about", "related", "supersedes")

PROFILE_KINDS = ("background", "preference")
# 科研辅导场景里，兴趣、目标、进展、事实都绑定具体研究方向，必须按主题检索
EPISODIC_KINDS = ("interest", "goal", "progress", "fact")

KIND_STABILITY_MULTIPLIER = {
    "background": 1.5,
    "preference": 1.5,
    "interest": 1.2,
    "goal": 1.0,
    "progress": 0.6,
    "fact": 1.0,
}

PROFILE_SUMMARY_CHARS = 120
EPISODIC_LIMIT = 5
EPISODIC_CHARS = 600
EPISODIC_MIN_RELEVANCE = 0.12
PROGRESS_TTL_DAYS = 90.0

KIND_LABELS = {
    "interest": "兴趣",
    "background": "背景",
    "goal": "目标",
    "preference": "偏好",
    "progress": "进展",
    "fact": "事实",
}

LINK_LABELS = {
    "about": "属于",
    "related": "相关",
    "supersedes": "替代",
}

EXTRACTION_PROMPT = """你是科研辅导助手的长期记忆整理器。阅读下面一轮对话，只提取"关于用户本人、值得跨会话记住"的信息，并按科研学习场景分类：
- background：知识基础（学过哪些课、数学/编程/机器学习基础）
- preference：阅读与学习偏好（综述/经典/最新、中英文、节奏、每周可投入时间）
- interest：关注或正在研究的方向（必须写清方向）
- goal：某个具体方向上的学习/研究目标（入门、开题、找研究问题），必须带方向，例如"用户希望在联邦学习隐私保护方向准备开题"
- progress：某个方向上的阅读或复现进展，例如"用户读完了某篇联邦学习综述"
- fact：可复用的工具/环境/资源事实，例如"用户使用 PyTorch"
不要提取：泛化目标（如"想了解领域全景"——界面画像里已有）、一次性的问题细节、助手讲的领域知识、论文内容、寒暄。界面学习画像里已有的信息不要重复提取，除非对话补充了新的细节。
如果用户明确要求"记住某事"，必须提取，并把 importance 设为 5。

图谱要求：
- 每条记忆给 1-2 个主题（topics），主题是稳定的研究方向、工具或资源，2-12 字；优先复用【已有主题】，没有合适的才新建，不要凭空发明。
- 如果新记忆替代或更新了【已有记忆】里的某条（例如进展更新、目标变化），把那条记忆的 id 写进 supersedes；拿不准就留空。
- topic_links 只写确有强关联的主题对（例如"联邦学习"与"差分隐私"），最多 4 条，不重复。

只输出一个 JSON 对象：
{"memories": [{"text": "用户……", "kind": "background|preference|interest|goal|progress|fact", "importance": 1-5, "topics": ["主题"], "supersedes": ["旧记忆id"]}], "topic_links": [{"from": "主题A", "to": "主题B"}]}
要求：第三人称"用户……"；每条不超过 50 字；最多 3 条；没有值得记住的就返回 {"memories": [], "topic_links": []}。"""

REBUILD_PROMPT = """你是用户长期记忆图谱的整理器。任务：给下面的每条记忆标注 1-2 个主题，并给出主题之间的强关联。
规则：
1. 主题是稳定的研究方向、工具或资源，2-12 字；优先复用【已有主题】，没有合适的才新建。
2. 每条记忆的 id 必须原样返回，不得编造或遗漏 id。
3. topic_links 只写确有强关联的主题对，最多 6 条，不重复。
只输出一个 JSON 对象：
{"items": [{"id": "记忆id", "topics": ["主题"]}], "topic_links": [{"from": "主题A", "to": "主题B"}]}"""

_LATIN = re.compile(r"[a-z0-9]+")
_CJK = re.compile(r"[\u4e00-\u9fff]+")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(moment: datetime) -> str:
    return moment.isoformat(timespec="seconds")


def _norm_text(text: str) -> str:
    return " ".join(str(text).split()).strip()


def _name_key(name: str) -> str:
    return _norm_text(name).lower()


def _tokens(text: str) -> set:
    lowered = text.lower()
    tokens = set(_LATIN.findall(lowered))
    for run in _CJK.findall(lowered):
        if len(run) == 1:
            tokens.add(run)
        else:
            tokens.update(run[i : i + 2] for i in range(len(run) - 1))
    return tokens


def _overlap(left: set, right: set) -> float:
    if not left or not right:
        return 0.0
    return len(left & right) / min(len(left), len(right))


def _dice(left: set, right: set) -> float:
    if not left or not right:
        return 0.0
    return 2 * len(left & right) / (len(left) + len(right))


def _initial_stability(importance: int, kind: str = "fact") -> float:
    base = INITIAL_STABILITY_BASE + INITIAL_STABILITY_PER_IMPORTANCE * importance
    return base * KIND_STABILITY_MULTIPLIER.get(kind, 1.0)


def _content_text(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(
            str(block.get("text", ""))
            for block in content
            if isinstance(block, dict) and block.get("type") in ("text", "text_delta")
        )
    return ""


def _parse_json_object(raw: str) -> Optional[dict]:
    text = raw.strip()
    if text.startswith("```"):
        text = text.strip("`")
        if text.startswith("json"):
            text = text[4:]
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        return None
    try:
        data = json.loads(text[start : end + 1])
    except (json.JSONDecodeError, TypeError):
        return None
    return data if isinstance(data, dict) else None


def _as_str_list(value, limit: int, max_chars: int) -> List[str]:
    if not isinstance(value, list):
        return []
    cleaned = []
    for entry in value:
        text = _norm_text(entry)[:max_chars]
        if text and text not in cleaned:
            cleaned.append(text)
        if len(cleaned) >= limit:
            break
    return cleaned


def _parse_extraction(raw: str) -> Tuple[List[dict], List[dict]]:
    data = _parse_json_object(raw)
    if data is None:
        return [], []
    entries = data.get("memories")
    if not isinstance(entries, list):
        return [], []

    cleaned = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        text_value = _norm_text(entry.get("text", ""))
        if not 4 <= len(text_value) <= 200:
            continue
        kind = str(entry.get("kind", "fact"))
        if kind not in MEMORY_KINDS:
            kind = "fact"
        try:
            importance = int(entry.get("importance", 3))
        except (TypeError, ValueError):
            importance = 3
        importance = max(1, min(5, importance))
        topics = _as_str_list(entry.get("topics"), 2, 40)
        supersedes = _as_str_list(entry.get("supersedes"), 2, 64)
        cleaned.append(
            {
                "text": text_value,
                "kind": kind,
                "importance": importance,
                "topics": topics,
                "supersedes": supersedes,
            }
        )
        if len(cleaned) >= 3:
            break

    topic_links = []
    for raw_link in data.get("topic_links") or []:
        if not isinstance(raw_link, dict):
            continue
        left = _norm_text(raw_link.get("from", ""))[:40]
        right = _norm_text(raw_link.get("to", ""))[:40]
        if not left or not right or _name_key(left) == _name_key(right):
            continue
        pair = {"from": left, "to": right}
        if pair not in topic_links:
            topic_links.append(pair)
        if len(topic_links) >= 6:
            break
    return cleaned, topic_links


def _parse_rebuild(raw: str) -> Tuple[List[dict], List[dict]]:
    data = _parse_json_object(raw)
    if data is None:
        return [], []
    items = []
    for entry in data.get("items") or []:
        if not isinstance(entry, dict):
            continue
        item_id = _norm_text(entry.get("id", ""))[:64]
        if not item_id:
            continue
        items.append({"id": item_id, "topics": _as_str_list(entry.get("topics"), 2, 40)})
    topic_links = []
    for raw_link in data.get("topic_links") or []:
        if not isinstance(raw_link, dict):
            continue
        left = _norm_text(raw_link.get("from", ""))[:40]
        right = _norm_text(raw_link.get("to", ""))[:40]
        if not left or not right or _name_key(left) == _name_key(right):
            continue
        topic_links.append({"from": left, "to": right})
        if len(topic_links) >= 6:
            break
    return items, topic_links


@dataclass
class Topic:
    id: str
    name: str
    created_at: str
    source: str = "auto"
    aliases: List[str] = field(default_factory=list)

    def public(self, count: int) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "aliases": list(self.aliases),
            "created_at": self.created_at,
            "source": self.source,
            "count": count,
        }


@dataclass
class MemoryItem:
    id: str
    text: str
    kind: str
    importance: int
    stability: float
    created_at: str
    last_recalled_at: str
    recall_count: int = 0
    source: str = "auto"
    thread_id: str = ""
    pinned: bool = False
    edited_at: str = ""

    def retention(self, now: datetime) -> float:
        try:
            last = datetime.fromisoformat(self.last_recalled_at)
        except (TypeError, ValueError):
            last = now
        elapsed_days = max(0.0, (now - last).total_seconds()) / 86400.0
        # 进展类信息会过时：无论稳定度多高，90 天未更新即视为淡忘
        if self.kind == "progress" and elapsed_days > PROGRESS_TTL_DAYS:
            return 0.0
        return math.exp(-elapsed_days / max(self.stability, 0.1))

    def forgotten(self, now: datetime) -> bool:
        # 置顶即"始终参考"，不被遗忘阈值挡掉，但仍保留强度展示
        return self.retention(now) < FORGET_THRESHOLD and not self.pinned

    def public(self, now: datetime) -> dict:
        retention = self.retention(now)
        return {
            "id": self.id,
            "text": self.text,
            "kind": self.kind,
            "importance": self.importance,
            "stability_days": round(self.stability, 1),
            "retention": round(retention, 3),
            "recall_count": self.recall_count,
            "created_at": self.created_at,
            "last_recalled_at": self.last_recalled_at,
            "forgotten": self.forgotten(now),
            "source": self.source,
            "pinned": self.pinned,
            "edited_at": self.edited_at,
        }


def reinforce(item: MemoryItem, now: datetime) -> None:
    retention = item.retention(now)
    floor = _initial_stability(item.importance, item.kind)
    if retention < FORGET_THRESHOLD or item.stability < floor:
        item.stability = max(item.stability, floor)
    item.stability = min(
        item.stability * (1 + RECALL_GROWTH * (1 - retention)) + 0.5,
        MAX_STABILITY_DAYS,
    )
    item.last_recalled_at = _iso(now)
    item.recall_count += 1


class MemoryStore:
    """长期记忆：扁平条目 + 主题/关系图谱，按艾宾浩斯遗忘曲线衰减，持久化到磁盘。"""

    def __init__(self, settings: Settings) -> None:
        self._path = self._resolve_path(settings.memory_file)
        self._lock = threading.Lock()
        self._items: List[MemoryItem] = []
        self._topics: List[Topic] = []
        self._links: List[dict] = []
        self._deleted_texts: List[str] = []
        self._deleted_topics: List[str] = []
        self._load()
        self._llm = None
        if settings.llm_configured:
            self._llm = ChatOpenAI(
                model=settings.deepseek_model,
                api_key=settings.deepseek_api_key,
                base_url=settings.deepseek_base_url,
                temperature=0.1,
                max_retries=1,
                timeout=45,
                model_kwargs={"response_format": {"type": "json_object"}},
            )

    @staticmethod
    def _resolve_path(configured: str) -> Path:
        path = Path(configured)
        if not path.is_absolute():
            path = Path(__file__).resolve().parents[1] / path
        return path

    def _load(self) -> None:
        if not self._path.exists():
            return
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
            items = data.get("items") if isinstance(data, dict) else data
            if not isinstance(items, list):
                raise ValueError("items 不是列表")
            self._items = [
                MemoryItem(
                    id=str(raw.get("id") or uuid4().hex),
                    text=str(raw.get("text", "")),
                    kind=str(raw.get("kind", "fact")),
                    importance=max(1, min(5, int(raw.get("importance", 3)))),
                    stability=float(raw.get("stability", 9.0)),
                    created_at=str(raw.get("created_at", "")),
                    last_recalled_at=str(raw.get("last_recalled_at", "")),
                    recall_count=int(raw.get("recall_count", 0)),
                    source=str(raw.get("source", "auto")),
                    thread_id=str(raw.get("thread_id", "")),
                    pinned=bool(raw.get("pinned", False)),
                    edited_at=str(raw.get("edited_at", "")),
                )
                for raw in items
                if isinstance(raw, dict) and str(raw.get("text", "")).strip()
            ]
            if not isinstance(data, dict):
                return

            seen_topic_keys = set()
            for raw in data.get("topics") or []:
                if not isinstance(raw, dict):
                    continue
                name = _norm_text(raw.get("name", ""))[:40]
                key = _name_key(name)
                if not name or key in seen_topic_keys:
                    continue
                seen_topic_keys.add(key)
                self._topics.append(
                    Topic(
                        id=str(raw.get("id") or uuid4().hex),
                        name=name,
                        created_at=str(raw.get("created_at", "")),
                        source=str(raw.get("source", "auto")),
                        aliases=_as_str_list(raw.get("aliases"), 8, 40),
                    )
                )

            memory_ids = {item.id for item in self._items}
            topic_ids = {topic.id for topic in self._topics}
            seen_edges = set()
            for raw in data.get("links") or []:
                if not isinstance(raw, dict):
                    continue
                link = {
                    "id": str(raw.get("id") or uuid4().hex),
                    "source": str(raw.get("source", "")),
                    "target": str(raw.get("target", "")),
                    "type": str(raw.get("type", "")),
                    "origin": str(raw.get("origin", "auto")),
                    "created_at": str(raw.get("created_at", "")),
                }
                if link["type"] not in LINK_TYPES:
                    continue
                if not self._link_shape_ok(link, memory_ids, topic_ids):
                    continue
                key = (link["source"], link["target"], link["type"])
                if key in seen_edges:
                    continue
                if link["type"] == "related" and (
                    link["target"],
                    link["source"],
                    "related",
                ) in seen_edges:
                    continue
                seen_edges.add(key)
                self._links.append(link)

            self._deleted_texts = [
                _norm_text(text)
                for text in data.get("deleted_texts") or []
                if isinstance(text, str) and _norm_text(text)
            ][-MAX_TOMBSTONES:]
            self._deleted_topics = [
                _name_key(name)
                for name in data.get("deleted_topics") or []
                if isinstance(name, str) and _name_key(name)
            ][-MAX_TOMBSTONES:]
        except Exception:
            logger.exception("长期记忆文件损坏，已备份并重新开始")
            try:
                self._path.replace(self._path.with_suffix(".corrupt"))
            except OSError:
                pass
            self._items = []
            self._topics = []
            self._links = []
            self._deleted_texts = []
            self._deleted_topics = []

    def _save(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "version": 2,
            "items": [
                {
                    "id": item.id,
                    "text": item.text,
                    "kind": item.kind,
                    "importance": item.importance,
                    "stability": item.stability,
                    "created_at": item.created_at,
                    "last_recalled_at": item.last_recalled_at,
                    "recall_count": item.recall_count,
                    "source": item.source,
                    "thread_id": item.thread_id,
                    "pinned": item.pinned,
                    "edited_at": item.edited_at,
                }
                for item in self._items
            ],
            "topics": [
                {
                    "id": topic.id,
                    "name": topic.name,
                    "aliases": topic.aliases,
                    "created_at": topic.created_at,
                    "source": topic.source,
                }
                for topic in self._topics
            ],
            "links": [dict(link) for link in self._links],
            "deleted_texts": self._deleted_texts,
            "deleted_topics": self._deleted_topics,
        }
        tmp = self._path.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self._path)

    @staticmethod
    def _link_shape_ok(link: dict, memory_ids: set, topic_ids: set) -> bool:
        kind = link["type"]
        source, target = link["source"], link["target"]
        if source == target:
            return False
        if kind == "about":
            return source in memory_ids and target in topic_ids
        if kind == "related":
            return source in topic_ids and target in topic_ids
        if kind == "supersedes":
            return source in memory_ids and target in memory_ids
        return False

    def _link_shape_ok_locked(self, link: dict) -> bool:
        return self._link_shape_ok(
            link,
            {item.id for item in self._items},
            {topic.id for topic in self._topics},
        )

    def _prune(self) -> None:
        if len(self._items) <= MAX_ITEMS:
            return
        now = _now()
        ranked = sorted(
            self._items,
            key=lambda item: (item.pinned, item.retention(now) * item.importance),
            reverse=True,
        )
        keep = ranked[:MAX_ITEMS]
        keep_ids = {item.id for item in keep}
        removed = [item for item in self._items if item.id not in keep_ids]
        self._items = keep
        removed_ids = {item.id for item in removed}
        if removed_ids:
            self._links = [
                link
                for link in self._links
                if link["source"] not in removed_ids and link["target"] not in removed_ids
            ]
            self._cleanup_locked()

    def _cleanup_locked(self) -> None:
        memory_ids = {item.id for item in self._items}
        topic_ids = {topic.id for topic in self._topics}
        self._links = [
            link for link in self._links if self._link_shape_ok(link, memory_ids, topic_ids)
        ]
        used = set()
        for link in self._links:
            used.add(link["source"])
            used.add(link["target"])
        self._topics = [
            topic
            for topic in self._topics
            if topic.source == "manual" or topic.id in used
        ]

    def _find_topic_locked(self, name: str) -> Optional[Topic]:
        key = _name_key(name)
        if not key:
            return None
        for topic in self._topics:
            if _name_key(topic.name) == key:
                return topic
            for alias in topic.aliases:
                if _name_key(alias) == key:
                    return topic
        return None

    def _ensure_topic_locked(self, name: str, source: str = "auto") -> Optional[Topic]:
        clean = _norm_text(name)[:40]
        if not clean:
            return None
        existing = self._find_topic_locked(clean)
        if existing is not None:
            return existing
        key = _name_key(clean)
        if key in self._deleted_topics:
            if source == "manual":
                # 手动重建视为用户改主意，撤销墓碑
                self._deleted_topics = [
                    item for item in self._deleted_topics if item != key
                ]
            else:
                return None
        if len(self._topics) >= MAX_TOPICS:
            return None
        topic = Topic(
            id=uuid4().hex,
            name=clean,
            created_at=_iso(_now()),
            source=source if source in ("auto", "manual") else "auto",
        )
        self._topics.append(topic)
        return topic

    def _add_link_locked(self, source: str, target: str, kind: str, origin: str) -> Optional[dict]:
        if kind not in LINK_TYPES:
            return None
        memory_ids = {item.id for item in self._items}
        topic_ids = {topic.id for topic in self._topics}
        link = {"source": source, "target": target, "type": kind}
        if not self._link_shape_ok(link, memory_ids, topic_ids):
            return None
        for existing in self._links:
            if existing["type"] != kind:
                continue
            if existing["source"] == source and existing["target"] == target:
                return existing
            if kind == "related" and existing["source"] == target and existing["target"] == source:
                return existing
        created = {
            "id": uuid4().hex,
            "source": source,
            "target": target,
            "type": kind,
            "origin": origin if origin in ("auto", "manual") else "auto",
            "created_at": _iso(_now()),
        }
        self._links.append(created)
        return created

    def _tombstone_text(self, text: str) -> None:
        clean = _norm_text(text)
        if not clean:
            return
        self._deleted_texts = [
            item for item in self._deleted_texts if _name_key(item) != _name_key(clean)
        ]
        self._deleted_texts.append(clean)
        self._deleted_texts = self._deleted_texts[-MAX_TOMBSTONES:]

    def _is_tombstoned(self, tokens: set, source: str) -> bool:
        for tomb in self._deleted_texts:
            if _dice(tokens, _tokens(tomb)) >= TOMBSTONE_SIMILARITY:
                if source == "auto":
                    return True
                # 手动添加视为用户改主意，撤销墓碑
                self._deleted_texts = [item for item in self._deleted_texts if item != tomb]
        return False

    def _replace_node_locked(self, old_id: str, new_id: str) -> None:
        remapped = []
        seen = set()
        for link in self._links:
            source = new_id if link["source"] == old_id else link["source"]
            target = new_id if link["target"] == old_id else link["target"]
            candidate = dict(link, source=source, target=target)
            if source == target:
                continue
            if not self._link_shape_ok_locked(candidate):
                continue
            key = (source, target, link["type"])
            if key in seen:
                continue
            if link["type"] == "related" and (target, source, "related") in seen:
                continue
            seen.add(key)
            remapped.append(candidate)
        self._links = remapped

    def snapshot(self) -> dict:
        now = _now()
        with self._lock:
            items = [item.public(now) for item in self._items]
            topics = list(self._topics)
            links = [dict(link) for link in self._links]
            deleted = len(self._deleted_texts)
            pinned_count = sum(1 for item in self._items if item.pinned)

        items.sort(key=lambda raw: (raw["forgotten"], not raw["pinned"], -raw["retention"] * raw["importance"]))
        active = [item for item in items if not item["forgotten"]]
        avg = sum(item["retention"] for item in active) / len(active) if active else 0.0
        counts: Dict[str, int] = {}
        for link in links:
            if link["type"] == "about":
                counts[link["target"]] = counts.get(link["target"], 0) + 1
        topic_payload = [topic.public(counts.get(topic.id, 0)) for topic in topics]
        topic_payload.sort(key=lambda raw: (-raw["count"], raw["name"]))
        links.sort(key=lambda raw: raw["created_at"])
        return {
            "items": items,
            "topics": topic_payload,
            "links": links,
            "stats": {
                "active": len(active),
                "forgotten": len(items) - len(active),
                "avg_retention": round(avg, 3),
                "pinned": pinned_count,
                "topics": len(topics),
                "links": len(links),
                "tombstones": deleted,
            },
        }

    def add(
        self,
        text: str,
        kind: str = "fact",
        importance: int = 3,
        source: str = "auto",
        thread_id: str = "",
    ) -> Optional[MemoryItem]:
        text = _norm_text(text)
        if not text:
            return None
        now = _now()
        with self._lock:
            new_tokens = _tokens(text)
            if self._is_tombstoned(new_tokens, source):
                return None
            for item in self._items:
                if _dice(new_tokens, _tokens(item.text)) >= MERGE_SIMILARITY:
                    if not (item.pinned or item.edited_at):
                        if len(text) > len(item.text):
                            item.text = text
                        if kind in MEMORY_KINDS and item.kind == "fact":
                            item.kind = kind
                    item.importance = max(item.importance, importance)
                    reinforce(item, now)
                    self._save()
                    return item

            item = MemoryItem(
                id=uuid4().hex,
                text=text,
                kind=kind if kind in MEMORY_KINDS else "fact",
                importance=max(1, min(5, importance)),
                stability=_initial_stability(max(1, min(5, importance)), kind),
                created_at=_iso(now),
                last_recalled_at=_iso(now),
                source=source,
                thread_id=thread_id,
            )
            self._items.append(item)
            self._prune()
            self._save()
            return item

    def update(
        self,
        memory_id: str,
        text: Optional[str] = None,
        kind: Optional[str] = None,
        importance: Optional[int] = None,
        pinned: Optional[bool] = None,
    ) -> bool:
        now = _now()
        with self._lock:
            item = next((entry for entry in self._items if entry.id == memory_id), None)
            if item is None:
                return False
            changed = False
            if text is not None:
                clean = _norm_text(text)
                if not clean or len(clean) > 300:
                    raise ValueError("记忆内容需在 1-300 字之间")
                if clean != item.text:
                    item.text = clean
                    changed = True
            if kind is not None:
                if kind not in MEMORY_KINDS:
                    raise ValueError("未知的记忆类别")
                if kind != item.kind:
                    item.kind = kind
                    changed = True
            if importance is not None:
                value = max(1, min(5, int(importance)))
                if value != item.importance:
                    item.importance = value
                    changed = True
            if pinned is not None:
                item.pinned = bool(pinned)
            if changed:
                item.edited_at = _iso(now)
            self._save()
            return True

    def delete(self, memory_id: str) -> bool:
        with self._lock:
            item = next((entry for entry in self._items if entry.id == memory_id), None)
            if item is None:
                return False
            self._tombstone_text(item.text)
            self._items = [entry for entry in self._items if entry.id != memory_id]
            self._links = [
                link
                for link in self._links
                if link["source"] != memory_id and link["target"] != memory_id
            ]
            self._cleanup_locked()
            self._save()
            return True

    def merge_memories(self, source_id: str, target_id: str) -> bool:
        if source_id == target_id:
            raise ValueError("不能合并到自身")
        with self._lock:
            source = next((entry for entry in self._items if entry.id == source_id), None)
            target = next((entry for entry in self._items if entry.id == target_id), None)
            if source is None or target is None:
                return False
            target.importance = max(target.importance, source.importance)
            target.pinned = target.pinned or source.pinned
            target.edited_at = _iso(_now())
            self._tombstone_text(source.text)
            self._replace_node_locked(source.id, target.id)
            self._items = [entry for entry in self._items if entry.id != source.id]
            self._cleanup_locked()
            self._save()
            return True

    def review(self, memory_id: str) -> bool:
        now = _now()
        with self._lock:
            for item in self._items:
                if item.id == memory_id:
                    reinforce(item, now)
                    self._save()
                    return True
            return False

    def add_topic(self, name: str, source: str = "manual") -> Optional[Topic]:
        with self._lock:
            topic = self._ensure_topic_locked(name, source)
            if topic is not None:
                self._save()
            return topic

    def rename_topic(self, topic_id: str, name: str) -> bool:
        with self._lock:
            topic = next((entry for entry in self._topics if entry.id == topic_id), None)
            if topic is None:
                return False
            clean = _norm_text(name)[:40]
            if not clean:
                raise ValueError("主题名不能为空")
            if _name_key(clean) == _name_key(topic.name):
                return True
            existing = self._find_topic_locked(clean)
            if existing is not None and existing.id != topic.id:
                raise ValueError("同名主题已存在，请使用「合并主题」")
            old_name = topic.name
            topic.name = clean
            if _name_key(old_name) != _name_key(clean):
                aliases = [_name_key(alias) for alias in topic.aliases]
                if _name_key(old_name) not in aliases:
                    topic.aliases.append(old_name)
                    topic.aliases = topic.aliases[-8:]
            self._save()
            return True

    def delete_topic(self, topic_id: str) -> bool:
        with self._lock:
            topic = next((entry for entry in self._topics if entry.id == topic_id), None)
            if topic is None:
                return False
            names = [topic.name] + list(topic.aliases)
            for name in names:
                key = _name_key(name)
                if key and key not in self._deleted_topics:
                    self._deleted_topics.append(key)
            self._deleted_topics = self._deleted_topics[-MAX_TOMBSTONES:]
            self._topics = [entry for entry in self._topics if entry.id != topic_id]
            self._links = [
                link
                for link in self._links
                if link["source"] != topic_id and link["target"] != topic_id
            ]
            self._cleanup_locked()
            self._save()
            return True

    def merge_topics(self, source_id: str, target_id: str) -> bool:
        if source_id == target_id:
            raise ValueError("不能合并到自身")
        with self._lock:
            source = next((entry for entry in self._topics if entry.id == source_id), None)
            target = next((entry for entry in self._topics if entry.id == target_id), None)
            if source is None or target is None:
                return False
            for name in [source.name] + list(source.aliases):
                if _name_key(name) == _name_key(target.name):
                    continue
                if all(_name_key(name) != _name_key(alias) for alias in target.aliases):
                    target.aliases.append(name)
            target.aliases = target.aliases[-8:]
            self._topics = [entry for entry in self._topics if entry.id != source_id]
            self._replace_node_locked(source_id, target_id)
            self._cleanup_locked()
            self._save()
            return True

    def add_link(self, source: str, target: str, kind: str, origin: str = "manual") -> dict:
        with self._lock:
            created = self._add_link_locked(source, target, kind, origin)
            if created is None:
                raise ValueError("关系不合法：请检查节点类型（属于：记忆→主题；相关：主题→主题；替代：记忆→记忆）")
            self._save()
            return dict(created)

    def remove_link(self, link_id: str) -> bool:
        with self._lock:
            before = len(self._links)
            self._links = [link for link in self._links if link["id"] != link_id]
            if len(self._links) == before:
                return False
            self._cleanup_locked()
            self._save()
            return True

    def attach_topic(self, memory_id: str, name: str, origin: str = "manual") -> bool:
        with self._lock:
            if not any(item.id == memory_id for item in self._items):
                return False
            topic = self._ensure_topic_locked(name, "manual" if origin == "manual" else "auto")
            if topic is None:
                raise ValueError("主题不可用（可能已被删除或数量已达上限）")
            created = self._add_link_locked(memory_id, topic.id, "about", origin)
            if created is None:
                raise ValueError("无法建立主题关系")
            self._save()
            return True

    def attach_topics(self, memory_id: str, names: List[str], origin: str = "auto") -> List[str]:
        applied = []
        with self._lock:
            if not any(item.id == memory_id for item in self._items):
                return applied
            for name in names[:3]:
                topic = self._ensure_topic_locked(name, "auto" if origin == "auto" else "manual")
                if topic is None:
                    continue
                created = self._add_link_locked(memory_id, topic.id, "about", origin)
                if created is not None:
                    applied.append(topic.id)
            if applied:
                self._save()
        return applied

    def add_related_topics(self, left: str, right: str, origin: str = "auto") -> bool:
        with self._lock:
            source_topic = self._ensure_topic_locked(left, "auto" if origin == "auto" else "manual")
            target_topic = self._ensure_topic_locked(right, "auto" if origin == "auto" else "manual")
            if source_topic is None or target_topic is None:
                return False
            created = self._add_link_locked(
                source_topic.id, target_topic.id, "related", origin
            )
            if created is not None:
                self._save()
            return created is not None

    def _superseded_ids(self, now: datetime, items: List[MemoryItem], links: List[dict]) -> set:
        active_ids = {
            item.id for item in items if item.retention(now) >= FORGET_THRESHOLD
        }
        return {
            link["target"]
            for link in links
            if link["type"] == "supersedes"
            and link["source"] in active_ids
            and link["target"] in active_ids
        }

    def _profile_candidates(
        self, now: datetime, items: List[MemoryItem], exclude: set
    ) -> List[MemoryItem]:
        active = [
            item
            for item in items
            if item.kind in PROFILE_KINDS
            and item.id not in exclude
            and item.retention(now) >= FORGET_THRESHOLD
        ]
        by_kind = {
            kind: sorted(
                (item for item in active if item.kind == kind),
                key=lambda item: item.retention(now) * item.importance,
                reverse=True,
            )
            for kind in PROFILE_KINDS
        }
        ordered: List[MemoryItem] = []
        # 每类先取最强的一条，保证画像层类别覆盖
        for kind in PROFILE_KINDS:
            if by_kind[kind]:
                ordered.append(by_kind[kind][0])
        rest = sorted(
            (item for item in active if item not in ordered),
            key=lambda item: item.retention(now) * item.importance,
            reverse=True,
        )
        return ordered + rest

    def _matched_topics(
        self, query: str, query_tokens: set, topics: List[Topic]
    ) -> List[Tuple[Topic, float]]:
        lowered = query.lower()
        scored: List[Tuple[Topic, float]] = []
        for topic in topics:
            key = _name_key(topic.name)
            if not key:
                continue
            if len(key) >= 3 and key in lowered:
                score = 1.0
            else:
                score = _overlap(query_tokens, _tokens(topic.name))
                if score < 0.34:
                    continue
            scored.append((topic, score))
        scored.sort(key=lambda pair: pair[1], reverse=True)
        return scored[:GRAPH_TOPIC_LIMIT]

    def _episodic_layer(
        self,
        query: str,
        now: datetime,
        items: List[MemoryItem],
        topics: List[Topic],
        links: List[dict],
        exclude: set,
    ) -> List[MemoryItem]:
        query_tokens = _tokens(query)
        if not query_tokens:
            return []
        by_id = {item.id: item for item in items}
        superseded = self._superseded_ids(now, items, links)
        candidates: Dict[str, Tuple[MemoryItem, float]] = {}

        def consider(item: MemoryItem, score: float) -> None:
            if item.id in exclude or item.id in superseded:
                return
            if item.kind not in EPISODIC_KINDS:
                return
            retention = item.retention(now)
            if retention < FORGET_THRESHOLD:
                return
            weighted = score * (0.5 + 0.1 * item.importance) * (0.4 + 0.6 * retention)
            current = candidates.get(item.id)
            if current is None or weighted > current[1]:
                candidates[item.id] = (item, weighted)

        # 文本通道：与当前问题字面重合的记忆
        for item in items:
            if item.kind not in EPISODIC_KINDS:
                continue
            relevance = _overlap(query_tokens, _tokens(item.text))
            if relevance < EPISODIC_MIN_RELEVANCE:
                continue
            consider(item, relevance)

        # 图谱通道：命中主题 → 沿「相关」扩 1 跳 → 取该主题下的记忆
        matched = self._matched_topics(query, query_tokens, topics)
        if matched:
            topic_scores: Dict[str, float] = {topic.id: score for topic, score in matched}
            topic_by_id = {topic.id: topic for topic in topics}
            for topic, score in matched:
                expanded = 0
                for link in links:
                    if link["type"] != "related":
                        continue
                    if link["source"] == topic.id:
                        neighbor = link["target"]
                    elif link["target"] == topic.id:
                        neighbor = link["source"]
                    else:
                        continue
                    if neighbor not in topic_by_id:
                        continue
                    topic_scores[neighbor] = max(
                        topic_scores.get(neighbor, 0.0), score * 0.55
                    )
                    expanded += 1
                    if expanded >= GRAPH_RELATED_TOPICS:
                        break

            for link in links:
                if link["type"] != "about":
                    continue
                topic_score = topic_scores.get(link["target"])
                if topic_score is None:
                    continue
                item = by_id.get(link["source"])
                if item is None:
                    continue
                # 比同等相关度的字面命中略低，保证直接命中优先
                consider(item, topic_score * 0.85)

        ordered = sorted(candidates.values(), key=lambda pair: pair[1], reverse=True)
        picked: List[MemoryItem] = []
        used = 0
        for item, _ in ordered:
            if len(picked) >= EPISODIC_LIMIT:
                break
            if used + len(item.text) > EPISODIC_CHARS:
                continue
            picked.append(item)
            used += len(item.text)

        # 只有命中当前问题的情景记忆才算"被回想"，常驻画像不因展示而强化
        if picked:
            with self._lock:
                for item in picked:
                    reinforce(item, now)
                self._save()
        return picked

    def context_for(self, query: str) -> dict:
        """三层注入：置顶常驻、稳定画像常驻、情景记忆按问题与图谱相关性检索。"""
        now = _now()
        with self._lock:
            items = list(self._items)
            topics = list(self._topics)
            links = [dict(link) for link in self._links]

        pinned: List[MemoryItem] = []
        used = 0
        for item in sorted(
            (entry for entry in items if entry.pinned),
            key=lambda entry: (-entry.importance, -entry.retention(now)),
        ):
            if len(pinned) >= PINNED_LIMIT:
                break
            if used + len(item.text) > PINNED_CHARS:
                continue
            pinned.append(item)
            used += len(item.text)
        exclude = {item.id for item in pinned}

        profile = self._profile_candidates(now, items, exclude)
        summary = ""
        for item in profile:
            candidate = f"{KIND_LABELS[item.kind]}：{item.text}"
            joined = f"{summary}；{candidate}" if summary else candidate
            if len(joined) > PROFILE_SUMMARY_CHARS:
                continue
            summary = joined
        if not summary and profile:
            summary = f"{KIND_LABELS[profile[0].kind]}：{profile[0].text}"[
                :PROFILE_SUMMARY_CHARS
            ]
        return {
            "summary": summary,
            "pinned": pinned,
            "episodic": self._episodic_layer(query, now, items, topics, links, exclude),
        }

    def _prompt_context(self) -> Tuple[List[str], List[str]]:
        now = _now()
        with self._lock:
            items = [
                item
                for item in self._items
                if item.retention(now) >= FORGET_THRESHOLD
            ]
            topics = list(self._topics)
        items.sort(
            key=lambda item: item.retention(now) * item.importance, reverse=True
        )
        memory_lines = [
            f"{item.id} | {item.kind} | {item.text[:40]}" for item in items[:24]
        ]
        topic_names = [topic.name for topic in topics][:60]
        return memory_lines, topic_names

    async def extract_and_remember(
        self,
        user_message: str,
        answer: str,
        thread_id: str,
        profile_text: str = "",
    ) -> List[MemoryItem]:
        if self._llm is None:
            return []

        memory_lines, topic_names = self._prompt_context()
        parts = [f"【用户消息】\n{user_message[:1500]}", f"【助手回答】\n{answer[:2000]}"]
        if profile_text:
            parts.append(f"【界面学习画像】\n{profile_text}")
        if topic_names:
            parts.append("【已有主题】\n" + "、".join(topic_names))
        if memory_lines:
            parts.append("【已有记忆】\n" + "\n".join(memory_lines))
        try:
            response = await self._llm.ainvoke(
                [
                    SystemMessage(content=EXTRACTION_PROMPT),
                    HumanMessage(content="\n\n".join(parts)),
                ]
            )
            entries, topic_links = _parse_extraction(_content_text(response.content))
        except Exception:
            logger.exception("长期记忆抽取失败（不影响本轮回答）")
            return []

        created = []
        for entry in entries:
            item = self.add(
                entry["text"],
                kind=entry["kind"],
                importance=entry["importance"],
                source="auto",
                thread_id=thread_id,
            )
            if item is None:
                continue
            if entry["topics"]:
                self.attach_topics(item.id, entry["topics"], origin="auto")
            for old_id in entry["supersedes"]:
                if old_id == item.id:
                    continue
                try:
                    self.add_link(item.id, old_id, "supersedes", origin="auto")
                except ValueError:
                    continue
            created.append(item)
        for pair in topic_links:
            self.add_related_topics(pair["from"], pair["to"], origin="auto")
        if created:
            logger.info("长期记忆更新：本轮抽取 %d 条", len(created))
        return created

    async def rebuild_graph(self, force: bool = False) -> dict:
        """用 LLM 给存量记忆补主题与主题关联；force=True 时重标已有主题的条目。"""
        if self._llm is None:
            raise RuntimeError("未配置 DeepSeek API Key，无法自动整理主题")

        now = _now()
        with self._lock:
            items = [
                item
                for item in self._items
                if item.retention(now) >= FORGET_THRESHOLD
            ]
            tagged = {
                link["source"]
                for link in self._links
                if link["type"] == "about" and link["origin"] == "auto"
            }
            topic_names = [topic.name for topic in self._topics][:60]
        if not force:
            items = [item for item in items if item.id not in tagged]
        items = items[:240]
        if not items:
            return {"tagged": 0, "batches": 0, "candidates": 0}

        batches = [items[index : index + 30] for index in range(0, len(items), 30)]
        applied = 0
        for batch in batches:
            lines = [f"{item.id} | {item.kind} | {item.text[:60]}" for item in batch]
            parts = []
            if topic_names:
                parts.append("【已有主题】\n" + "、".join(topic_names))
            parts.append("【记忆】\n" + "\n".join(lines))
            try:
                response = await self._llm.ainvoke(
                    [
                        SystemMessage(content=REBUILD_PROMPT),
                        HumanMessage(content="\n\n".join(parts)),
                    ]
                )
                entries, topic_links = _parse_rebuild(_content_text(response.content))
            except Exception:
                logger.exception("主题整理批次失败，跳过本批")
                continue

            batch_ids = {item.id for item in batch}
            for entry in entries:
                if entry["id"] not in batch_ids:
                    continue
                if not entry["topics"]:
                    continue
                if force:
                    with self._lock:
                        self._links = [
                            link
                            for link in self._links
                            if not (
                                link["type"] == "about"
                                and link["source"] == entry["id"]
                                and link["origin"] == "auto"
                            )
                        ]
                        self._cleanup_locked()
                self.attach_topics(entry["id"], entry["topics"], origin="auto")
                applied += 1
            for pair in topic_links:
                self.add_related_topics(pair["from"], pair["to"], origin="auto")
        logger.info("主题整理完成：%d 条记忆已标注，%d 批", applied, len(batches))
        return {"tagged": applied, "batches": len(batches), "candidates": len(items)}