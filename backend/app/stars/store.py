from __future__ import annotations

import hashlib
import hmac
import logging
import secrets
import threading
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterator, List, Optional, Tuple

import pymysql
from pymysql.cursors import DictCursor

from ..config import Settings

logger = logging.getLogger("harness.stars")

FIELDS = [
    "家庭社会学",
    "生活科学",
    "食品工程",
    "时间管理",
    "动物行为学",
    "医学人文",
    "物理与时间",
    "交叉学科",
]

VERDICTS = ["建议录用", "小修后录用", "大修后重审", "建议拒稿", "看不明白"]

SCHEMA = [
    """
    CREATE TABLE IF NOT EXISTS stars_users (
        id INT UNSIGNED NOT NULL AUTO_INCREMENT,
        username VARCHAR(32) NOT NULL,
        nickname VARCHAR(40) NOT NULL,
        affiliation VARCHAR(80) NOT NULL DEFAULT '',
        password_hash VARCHAR(255) NOT NULL,
        is_member TINYINT(1) NOT NULL DEFAULT 0,
        balance_cents INT NOT NULL DEFAULT 0,
        created_at DATETIME NOT NULL,
        PRIMARY KEY (id),
        UNIQUE KEY uniq_stars_username (username)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """,
    """
    CREATE TABLE IF NOT EXISTS stars_sessions (
        id INT UNSIGNED NOT NULL AUTO_INCREMENT,
        token_hash CHAR(64) NOT NULL,
        user_id INT UNSIGNED NOT NULL,
        created_at DATETIME NOT NULL,
        expires_at DATETIME NOT NULL,
        PRIMARY KEY (id),
        UNIQUE KEY uniq_stars_token (token_hash),
        KEY idx_stars_session_expiry (expires_at),
        CONSTRAINT fk_stars_sessions_user FOREIGN KEY (user_id)
            REFERENCES stars_users (id) ON DELETE CASCADE
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """,
    """
    CREATE TABLE IF NOT EXISTS stars_papers (
        id INT UNSIGNED NOT NULL AUTO_INCREMENT,
        title VARCHAR(160) NOT NULL,
        field VARCHAR(40) NOT NULL,
        abstract TEXT NOT NULL,
        keywords VARCHAR(200) NOT NULL DEFAULT '',
        content MEDIUMTEXT NOT NULL,
        author_id INT UNSIGNED NOT NULL,
        view_count INT UNSIGNED NOT NULL DEFAULT 0,
        created_at DATETIME NOT NULL,
        PRIMARY KEY (id),
        KEY idx_stars_papers_created (created_at),
        KEY idx_stars_papers_author (author_id),
        CONSTRAINT fk_stars_papers_author FOREIGN KEY (author_id)
            REFERENCES stars_users (id)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """,
    """
    CREATE TABLE IF NOT EXISTS stars_reviews (
        id INT UNSIGNED NOT NULL AUTO_INCREMENT,
        paper_id INT UNSIGNED NOT NULL,
        user_id INT UNSIGNED NOT NULL,
        verdict VARCHAR(20) NOT NULL,
        score TINYINT UNSIGNED NOT NULL,
        content TEXT NOT NULL,
        created_at DATETIME NOT NULL,
        PRIMARY KEY (id),
        UNIQUE KEY uniq_stars_review (paper_id, user_id),
        CONSTRAINT fk_stars_reviews_paper FOREIGN KEY (paper_id)
            REFERENCES stars_papers (id) ON DELETE CASCADE,
        CONSTRAINT fk_stars_reviews_user FOREIGN KEY (user_id)
            REFERENCES stars_users (id) ON DELETE CASCADE,
        CONSTRAINT chk_stars_review_score CHECK (score BETWEEN 1 AND 5)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """,
    """
    CREATE TABLE IF NOT EXISTS stars_favorites (
        user_id INT UNSIGNED NOT NULL,
        paper_id INT UNSIGNED NOT NULL,
        created_at DATETIME NOT NULL,
        PRIMARY KEY (user_id, paper_id),
        KEY idx_stars_favorites_paper (paper_id),
        CONSTRAINT fk_stars_favorites_user FOREIGN KEY (user_id)
            REFERENCES stars_users (id) ON DELETE CASCADE,
        CONSTRAINT fk_stars_favorites_paper FOREIGN KEY (paper_id)
            REFERENCES stars_papers (id) ON DELETE CASCADE
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """,
    """
    CREATE TABLE IF NOT EXISTS stars_salon_messages (
        id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
        paper_id INT UNSIGNED NOT NULL,
        user_id INT UNSIGNED NULL,
        role VARCHAR(12) NOT NULL,
        content TEXT NOT NULL,
        created_at DATETIME NOT NULL,
        PRIMARY KEY (id),
        KEY idx_stars_salon_paper (paper_id, id),
        CONSTRAINT fk_stars_salon_paper FOREIGN KEY (paper_id)
            REFERENCES stars_papers (id) ON DELETE CASCADE,
        CONSTRAINT fk_stars_salon_user FOREIGN KEY (user_id)
            REFERENCES stars_users (id) ON DELETE SET NULL
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """,
    """
    CREATE TABLE IF NOT EXISTS stars_wallet_ledger (
        id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
        user_id INT UNSIGNED NOT NULL,
        kind VARCHAR(12) NOT NULL,
        amount_cents INT NOT NULL,
        balance_after_cents INT NOT NULL,
        paper_id INT UNSIGNED NULL,
        created_at DATETIME NOT NULL,
        PRIMARY KEY (id),
        KEY idx_stars_ledger_user (user_id, id),
        CONSTRAINT fk_stars_ledger_user FOREIGN KEY (user_id)
            REFERENCES stars_users (id) ON DELETE CASCADE,
        CONSTRAINT fk_stars_ledger_paper FOREIGN KEY (paper_id)
            REFERENCES stars_papers (id) ON DELETE SET NULL
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """,
]

SEED_USERS = [
    ("seed_wang", "王二", "家里蹲大学 母亲学系"),
    ("seed_li", "李三", "家里蹲大学 睡眠科学与工程学院"),
    ("seed_zhao", "赵四", "某高校 食堂流体力学实验室"),
    ("seed_qian", "钱五", "猫科经济研究所"),
    ("seed_reviewer_a", "审稿人甲", "群星闪耀学报编辑部"),
    ("seed_reviewer_b", "审稿人乙", "群星闪耀学报编辑部"),
    ("seed_reviewer_c", "审稿人丙", "群星闪耀学报编辑部"),
]

SEED_PAPERS = [
    {
        "author": "seed_wang",
        "field": "家庭社会学",
        "views": 862,
        "title": "对母亲都是女性议题的探讨",
        "keywords": "母亲；女性；议题；探讨",
        "abstract": (
            "本文针对“母亲都是女性”这一长期被忽视的基础命题展开系统探讨。研究采用文献梳理与"
            "日常观察相结合的方法，发现母亲在绝大多数情况下确为女性。本文认为，该议题虽看似显然，"
            "但仍需学术界的持续关注与经费支持。"
        ),
        "content": """## 一、引言

母亲，作为一个在日常生活中高频出现的角色，其性别属性长期以来缺乏系统性的学术审视。已有研究多关注“母亲为什么伟大”，而较少追问“母亲为什么是女性”。本文试图填补这一空白。

## 二、研究方法

本研究采用参与式观察法。观察对象为本文作者的母亲，观察周期为 18 年，样本量 1（n=1），置信度取决于母子关系。

## 三、主要发现

1. 母亲在全部被观察时段内均表现出女性特征；
2. 母亲在家庭决策中的话语权与“母亲”这一称谓高度相关；
3. 当作者试图称呼母亲为“父亲”时，遭到明确反对，说明该边界具有稳定性。

## 四、讨论

上述发现支持“母亲都是女性”这一工作假说，但不排除个别家庭存在称谓上的特殊安排。建议后续研究扩大样本量至 2 位母亲。

## 五、结论

母亲大概率的确实是女性。本研究呼吁有关部门加大对该议题的投入，毕竟结论虽然显然，经费并不显然。

## 参考文献

[1] 作者母亲. 关于本人是母亲的若干说明[M]. 家庭出版社, 1998.

[2] 邻居阿姨. 母亲研究综述[J]. 小区论坛, 2021(3): 12-13.""",
    },
    {
        "author": "seed_zhao",
        "field": "食品工程",
        "views": 517,
        "title": "基于食堂免费汤的流体力学研究",
        "keywords": "食堂；免费汤；流体力学；挂壁",
        "abstract": (
            "为探究食堂免费汤“越搅越稀”这一广泛流传的经验规律，本文对汤的流速、黏度与挂壁行为"
            "进行了系统观测。结果表明，免费汤的雷诺数介于“能喝”与“能照镜子”之间，且其流动性随"
            "舀取次数增加而显著下降。"
        ),
        "content": """## 一、引言

食堂免费汤是高校公共餐饮体系中最后的免费资源。学生之间长期流传“汤越搅越稀”的说法，但缺乏定量证据。本文以某高校第二食堂为研究现场，对免费汤的流变性质进行系统测量。

## 二、实验装置与方法

实验装置包括：不锈钢汤勺一把（已消毒）、透明汤碗一只、排队学生若干。测量指标为挂壁厚度、舀起高度与“看起来还有没有料”的主观评分。为控制变量，所有测量均在阿姨喊“下一个”之前完成。

## 三、结果与分析

1. 免费汤的雷诺数介于 2000 与“能喝”之间，流动状态不稳定；
2. 挂壁厚度与排队长度呈显著正相关（r=0.83），说明人群焦虑会传递至汤体；
3. 连续舀取 7 次后，汤中固形物含量下降 92%，第 8 次仅剩清水的光学性质。

## 四、结论

“越搅越稀”并非错觉，而是具有统计学基础的物理现象。建议食堂在汤桶旁设置醒目的“第七勺之后请自重”提示牌。

## 参考文献

[1] 食堂窗口阿姨. 免费汤配方口述史[R]. 第二食堂, 2024.

[2] 某同学. 我舀到了一片蛋花[J]. 校园墙, 2025.""",
    },
    {
        "author": "seed_li",
        "field": "时间管理",
        "views": 1204,
        "title": "“马上到”语义模糊性的贝叶斯估计",
        "keywords": "马上到；贝叶斯；语义；迟到",
        "abstract": (
            "“马上到”作为中文语境中高频出现的时间承诺，其语义边界长期模糊。本文收集了 200 条"
            "“马上到”的实际到达时间，建立贝叶斯先验，估计其真实含义约为 25 分钟。研究建议将该词"
            "纳入弹性时间管理制度。"
        ),
        "content": """## 一、问题提出

“马上到”是当代社交中承诺强度最高、兑现率最低的时间表述之一。本文试图用贝叶斯方法估计其真实到达时间，为约会管理提供决策依据。

## 二、数据与方法

数据来自 200 次微信群聊中的“马上到”承诺，记录承诺时间与实际到达时间。先验取“出门前 5 分钟”，似然函数按距离与天气修正。对被试声称“已经在路上”的样本单独建模。

## 三、结果

后验均值约为 25.4 分钟，95% 可信区间为 [12, 58] 分钟。值得注意的是，当被试同时发送“堵车”表情包时，后验均值上升至 41 分钟。

## 四、政策建议

建议将“马上到”重新定义为“25 分钟内到达”的礼貌性表达，并纳入弹性时间管理制度。对于连续三次使用该表述的被试，建议直接改为“我出发了”。

## 参考文献

[1] 张三. 我这次真的马上到[Z]. 微信群聊记录, 2026.

[2] 李四. 等人的人的等待哲学[M]. 站台出版社, 2023.""",
    },
    {
        "author": "seed_qian",
        "field": "动物行为学",
        "views": 733,
        "title": "猫咪踩奶行为的产业经济学分析",
        "keywords": "猫；踩奶；产业经济；软垫",
        "abstract": (
            "本文从产业组织视角分析猫咪踩奶行为：踩奶是一种具有正外部性的“软垫生产”活动，其产出"
            "为猫奴的主观幸福感。研究表明，踩奶频次与猫粮单价呈倒 U 型关系，并在更换新软垫后出现"
            "短期脉冲。"
        ),
        "content": """## 一、引言

猫咪踩奶是一种高频、低产出、高情感回报的行为。既有研究多从动物本能角度解释，本文则将其纳入产业经济学框架，考察其在“猫奴经济”中的位置。

## 二、模型

本文将踩奶视为一种具有正外部性的软垫生产活动：猫提供踩踏服务，人类获得主观幸福感，软垫承受全部折旧。设猫粮价格为 p，踩奶频次为 q，建立倒 U 型效用模型。

## 三、实证结果

基于对一只橘猫为期 30 天的观察（n=1，但体积可观），发现：

1. 踩奶频次与猫粮单价呈倒 U 型关系，峰值出现在 89 元/袋；
2. 更换新软垫后踩奶频次短期上升 210%，随后回落；
3. 人类在被踩时的平均幸福指数为 8.7/10，高于涨薪带来的 7.9/10。

## 四、结论

踩奶是一项低门槛、高溢价的幸福产业。建议将软垫纳入家庭固定资产管理，并按季度计提折旧。

## 参考文献

[1] 橘猫. 关于踩奶节奏的偏好说明[R]. 沙发现场, 2025.

[2] 猫奴一号. 我为什么愿意被踩[M]. 铲屎官出版社, 2024.""",
    },
    {
        "author": "seed_li",
        "field": "物理与时间",
        "views": 968,
        "title": "再睡五分钟的时间膨胀效应实证研究",
        "keywords": "睡眠；时间膨胀；闹钟；五分钟",
        "abstract": (
            "本文对“再睡五分钟”进行高精度计时观测，发现主观五分钟平均对应客观 23.1 分钟，且在"
            "周末效应下可延长至 47.3 分钟。该现象无法用现有相对论解释，暂命名为“被窝时间膨胀”。"
        ),
        "content": """## 一、研究背景

“再睡五分钟”是早晨最常见的自我承诺。然而，该承诺的兑现率长期缺乏精确测量。本文通过高精度计时，考察其时间膨胀效应。

## 二、实验设计

被试在闹钟响起后按下贪睡键，并口头承诺“再睡五分钟”。使用手机计时器记录实际起床时间，共采集 42 个工作日样本。为排除实验者效应，计时器由被试本人设置——这可能是本研究最大的局限。

## 三、结果

主观五分钟对应客观时间均值为 23.1 分钟（SD=11.4）。周末样本均值延长至 47.3 分钟。该现象无法用狭义相对论解释，因为被试并未接近光速，仅接近枕头。

## 四、讨论

本文将该现象命名为“被窝时间膨胀”。初步机制假说包括：梦境叙事完整性需求、被子热惯性，以及“反正还早”的认知偏差。后续研究可引入脑电监测，但预计被试不会配合。

## 参考文献

[1] 被窝. 关于温暖的物理学[M]. 卧室出版社, 2022.

[2] 打工人. 迟到理由汇编[Z]. 考勤系统, 2025.""",
    },
    {
        "author": "seed_wang",
        "field": "医学人文",
        "views": 405,
        "title": "“多喝热水”跨学科疗效边界综述",
        "keywords": "多喝热水；循证；安慰剂；边界",
        "abstract": (
            "本文系统梳理“多喝热水”在医学、心理学与家庭关系学中的疗效证据。研究发现，其疗效主要"
            "来自语气与陪伴，而非水温；当语气敷衍时，疗效显著下降，甚至产生负向效应。"
        ),
        "content": """## 一、引言

“多喝热水”是中国家庭医学中应用最广的干预措施。本文系统梳理其在不同学科语境下的疗效证据，并尝试划定其有效边界。

## 二、证据梳理

1. 医学：对轻度脱水有效，对骨折无效；
2. 心理学：疗效主要来自被关心感，而非水温；
3. 家庭关系学：当语气敷衍时，疗效显著下降，甚至产生负向效应。

## 三、边界条件

研究发现，该干预的疗效与说话者的语气、眼神接触时长以及是否伴随实际行动（如买药）高度相关。单独使用“多喝热水”四字，且视线未离开手机时，疗效接近于零。

## 四、结论

“多喝热水”并非万能，但在正确使用的前提下仍是一种低成本、高可及性的关怀方式。建议临床指南将其升级为“多喝热水，我陪你去医院”。

## 参考文献

[1] 妈妈. 多喝热水的临床经验总结[J]. 家庭医学通讯, 2019(12): 1-2.

[2] 男友. 我还能说什么[Z]. 恋爱现场, 2023.""",
    },
]

SEED_REVIEWS = [
    (0, "seed_reviewer_a", "建议录用", 5, "选题扎实，结论稳健。唯一建议：补充一位母亲的样本以增强说服力。"),
    (0, "seed_reviewer_b", "小修后录用", 4, "全文无明显错误。建议在标题中加上“初探”二字，以符合本刊风格。"),
    (3, "seed_reviewer_a", "大修后重审", 3, "踩奶数据的采集过程存在人为诱导，建议补充空白猫粮对照组。"),
    (4, "seed_reviewer_c", "看不明白", 2, "时间膨胀部分公式无法复现，作者似乎是在被窝里写完了全文。"),
    (2, "seed_reviewer_b", "建议录用", 5, "贝叶斯建模严谨，建议把“马上到”收录进国家标准时间术语。"),
]

SEED_FAVORITES = [
    ("seed_wang", 1),
    ("seed_wang", 3),
    ("seed_li", 0),
    ("seed_li", 4),
    ("seed_zhao", 0),
    ("seed_qian", 2),
]

SALON_SELECT = """
    SELECT m.id, m.paper_id, m.role, m.content, m.created_at,
           m.user_id, u.nickname, u.affiliation, u.is_member
    FROM stars_salon_messages m
    LEFT JOIN stars_users u ON u.id = m.user_id
"""

PAPER_COLUMNS = """
    p.id, p.title, p.field, p.abstract, p.keywords, p.author_id, p.view_count, p.created_at,
    u.nickname AS author_nickname, u.affiliation AS author_affiliation,
    (SELECT COUNT(*) FROM stars_favorites f WHERE f.paper_id = p.id) AS favorite_count,
    (SELECT COUNT(*) FROM stars_reviews r WHERE r.paper_id = p.id) AS review_count,
    (SELECT ROUND(AVG(r.score), 1) FROM stars_reviews r WHERE r.paper_id = p.id) AS avg_score,
    EXISTS(
        SELECT 1 FROM stars_favorites f WHERE f.paper_id = p.id AND f.user_id = %s
    ) AS favorited,
    EXISTS(
        SELECT 1 FROM stars_reviews r WHERE r.paper_id = p.id AND r.user_id = %s
    ) AS reviewed
"""


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _iso(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat(timespec="seconds").replace(
        "+00:00", "Z"
    )


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(
        password.encode("utf-8"), salt=salt, n=16384, r=8, p=1, dklen=32
    )
    return "scrypt$16384$8$1${}${}".format(salt.hex(), digest.hex())


def verify_password(stored: str, password: str) -> bool:
    try:
        scheme, n, r, p, salt_hex, digest_hex = stored.split("$")
        if scheme != "scrypt":
            return False
        expected = bytes.fromhex(digest_hex)
        actual = hashlib.scrypt(
            password.encode("utf-8"),
            salt=bytes.fromhex(salt_hex),
            n=int(n),
            r=int(r),
            p=int(p),
            dklen=len(expected),
        )
    except (TypeError, ValueError):
        return False
    return hmac.compare_digest(actual, expected)


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class StarsError(Exception):
    pass


class UsernameTaken(StarsError):
    pass


class PaperNotFound(StarsError):
    pass


class AlreadyReviewed(StarsError):
    pass


class SelfReview(StarsError):
    pass


class UserNotFound(StarsError):
    pass


class NotMember(StarsError):
    pass


class InsufficientBalance(StarsError):
    pass


class StarsStore:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._lock = threading.Lock()
        self._ready = False

    def _connect(self, autocommit: bool = True) -> pymysql.connections.Connection:
        return pymysql.connect(
            host=self.settings.mysql_host,
            port=self.settings.mysql_port,
            user=self.settings.mysql_user,
            password=self.settings.mysql_password,
            database=self.settings.mysql_database,
            charset="utf8mb4",
            cursorclass=DictCursor,
            autocommit=autocommit,
            ssl_disabled=not self.settings.mysql_ssl,
            connect_timeout=4,
            read_timeout=10,
            write_timeout=10,
        )

    @contextmanager
    def _connection(
        self, autocommit: bool = True
    ) -> Iterator[pymysql.connections.Connection]:
        conn = self._connect(autocommit=autocommit)
        try:
            yield conn
        finally:
            conn.close()

    def ensure_ready(self) -> None:
        if self._ready:
            return
        with self._lock:
            if self._ready:
                return
            with self._connection() as conn:
                with conn.cursor() as cur:
                    for statement in SCHEMA:
                        cur.execute(statement)
                    self._ensure_column(
                        cur, "stars_users", "is_member", "TINYINT(1) NOT NULL DEFAULT 0"
                    )
                    self._ensure_column(
                        cur, "stars_users", "balance_cents", "INT NOT NULL DEFAULT 0"
                    )
                    self._seed(cur)
                    self._seed_salon(cur)
            self._ready = True
            logger.info(
                "stars journal ready on %s:%s/%s",
                self.settings.mysql_host,
                self.settings.mysql_port,
                self.settings.mysql_database,
            )

    def _seed(self, cur) -> None:
        cur.execute("SELECT COUNT(*) AS n FROM stars_papers")
        if cur.fetchone()["n"]:
            return

        now = _utcnow()
        user_ids: Dict[str, int] = {}
        for username, nickname, affiliation in SEED_USERS:
            cur.execute(
                "INSERT INTO stars_users"
                " (username, nickname, affiliation, password_hash, created_at)"
                " VALUES (%s, %s, %s, %s, %s)",
                (username, nickname, affiliation, "!", now),
            )
            user_ids[username] = int(cur.lastrowid)

        paper_ids: List[int] = []
        for index, paper in enumerate(SEED_PAPERS):
            created = now - timedelta(days=len(SEED_PAPERS) - index, hours=index)
            cur.execute(
                "INSERT INTO stars_papers"
                " (title, field, abstract, keywords, content, author_id, view_count, created_at)"
                " VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                (
                    paper["title"],
                    paper["field"],
                    paper["abstract"],
                    paper["keywords"],
                    paper["content"],
                    user_ids[paper["author"]],
                    paper["views"],
                    created,
                ),
            )
            paper_ids.append(int(cur.lastrowid))

        for offset, (paper_index, reviewer, verdict, score, content) in enumerate(
            SEED_REVIEWS
        ):
            cur.execute(
                "INSERT INTO stars_reviews"
                " (paper_id, user_id, verdict, score, content, created_at)"
                " VALUES (%s, %s, %s, %s, %s, %s)",
                (
                    paper_ids[paper_index],
                    user_ids[reviewer],
                    verdict,
                    score,
                    content,
                    now - timedelta(days=3, hours=offset),
                ),
            )

        for username, paper_index in SEED_FAVORITES:
            cur.execute(
                "INSERT INTO stars_favorites (user_id, paper_id, created_at)"
                " VALUES (%s, %s, %s)",
                (user_ids[username], paper_ids[paper_index], now),
            )

        logger.info("seeded stars journal with %s papers", len(paper_ids))

    @staticmethod
    def _ensure_column(cur, table: str, column: str, definition: str) -> None:
        cur.execute(
            "SELECT COUNT(*) AS n FROM information_schema.COLUMNS"
            " WHERE TABLE_SCHEMA = DATABASE()"
            " AND TABLE_NAME = %s AND COLUMN_NAME = %s",
            (table, column),
        )
        if not cur.fetchone()["n"]:
            cur.execute(
                "ALTER TABLE {} ADD COLUMN {} {}".format(table, column, definition)
            )

    def _seed_salon(self, cur) -> None:
        cur.execute("SELECT COUNT(*) AS n FROM stars_salon_messages")
        if cur.fetchone()["n"]:
            return
        cur.execute("SELECT id FROM stars_papers ORDER BY id ASC LIMIT 1")
        paper = cur.fetchone()
        if paper is None:
            return
        cur.execute(
            "SELECT id FROM stars_users WHERE username = %s", ("seed_reviewer_b",)
        )
        reviewer = cur.fetchone()
        if reviewer is None:
            return
        now = _utcnow()
        cur.execute(
            "INSERT INTO stars_salon_messages"
            " (paper_id, user_id, role, content, created_at)"
            " VALUES (%s, %s, 'user', %s, %s)",
            (
                paper["id"],
                reviewer["id"],
                "样本量仅为一位母亲，是否会影响结论的普遍性？作者是否考虑过增加对照样本？",
                now - timedelta(minutes=6),
            ),
        )
        cur.execute(
            "INSERT INTO stars_salon_messages"
            " (paper_id, user_id, role, content, created_at)"
            " VALUES (%s, NULL, 'assistant', %s, %s)",
            (
                paper["id"],
                (
                    "感谢提问。本文采用参与式观察（n=1）构建了一个高度不可复制的家庭样本，"
                    "其内部效度尚可，外部效度则取决于读者家中是否有母亲。建议作者在讨论部分"
                    "明确样本边界，并补充父亲作为对照条件；若条件允许，可增加一位邻居阿姨作为"
                    "独立验证。总体而言，选题的显然性并不构成缺陷，但结论的可推广范围可能仅限"
                    "于本文作者的家庭。建议小修后重审。"
                ),
                now - timedelta(minutes=5),
            ),
        )
        logger.info("seeded stars salon example thread")

    def register(
        self, username: str, password: str, nickname: str, affiliation: str
    ) -> Dict[str, Any]:
        self.ensure_ready()
        try:
            with self._connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        "INSERT INTO stars_users"
                        " (username, nickname, affiliation, password_hash, created_at)"
                        " VALUES (%s, %s, %s, %s, %s)",
                        (
                            username,
                            nickname,
                            affiliation,
                            hash_password(password),
                            _utcnow(),
                        ),
                    )
                    user_id = int(cur.lastrowid)
                    cur.execute(
                        "SELECT id, username, nickname, affiliation"
                        " FROM stars_users WHERE id = %s",
                        (user_id,),
                    )
                    row = cur.fetchone()
        except pymysql.err.IntegrityError as exc:
            raise UsernameTaken(username) from exc
        return self._public_user(row)

    def authenticate(self, username: str, password: str) -> Optional[Dict[str, Any]]:
        self.ensure_ready()
        with self._connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT id, username, nickname, affiliation, password_hash"
                    " FROM stars_users WHERE username = %s",
                    (username,),
                )
                row = cur.fetchone()
        if not row or not verify_password(row["password_hash"], password):
            return None
        return self._public_user(row)

    def create_session(self, user_id: int) -> str:
        self.ensure_ready()
        token = secrets.token_urlsafe(32)
        expires_at = _utcnow() + timedelta(days=self.settings.stars_session_days)
        with self._connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO stars_sessions"
                    " (token_hash, user_id, created_at, expires_at)"
                    " VALUES (%s, %s, %s, %s)",
                    (_hash_token(token), user_id, _utcnow(), expires_at),
                )
        return token

    def user_for_token(self, token: str) -> Optional[Dict[str, Any]]:
        self.ensure_ready()
        if not token:
            return None
        with self._connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT u.id, u.username, u.nickname, u.affiliation"
                    " FROM stars_sessions s"
                    " JOIN stars_users u ON u.id = s.user_id"
                    " WHERE s.token_hash = %s AND s.expires_at > UTC_TIMESTAMP()",
                    (_hash_token(token),),
                )
                row = cur.fetchone()
        return self._public_user(row) if row else None

    def delete_session(self, token: str) -> None:
        if not token:
            return
        self.ensure_ready()
        with self._connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "DELETE FROM stars_sessions WHERE token_hash = %s",
                    (_hash_token(token),),
                )

    def user_stats(self, user_id: int) -> Dict[str, Any]:
        self.ensure_ready()
        with self._connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT u.is_member, u.balance_cents,"
                    " (SELECT COUNT(*) FROM stars_favorites WHERE user_id = %s) AS favorites,"
                    " (SELECT COUNT(*) FROM stars_papers WHERE author_id = %s) AS submissions,"
                    " (SELECT COUNT(*) FROM stars_reviews WHERE user_id = %s) AS reviews"
                    " FROM stars_users u WHERE u.id = %s",
                    (user_id, user_id, user_id, user_id),
                )
                row = cur.fetchone()
        if row is None:
            raise UserNotFound(user_id)
        return {
            "favorites": int(row["favorites"]),
            "submissions": int(row["submissions"]),
            "reviews": int(row["reviews"]),
            "is_member": bool(row["is_member"]),
            "balance_cents": int(row["balance_cents"]),
        }

    def recharge(self, user_id: int, amount_cents: int) -> Dict[str, Any]:
        self.ensure_ready()
        with self._connection(autocommit=False) as conn:
            try:
                with conn.cursor() as cur:
                    cur.execute(
                        "UPDATE stars_users"
                        " SET balance_cents = balance_cents + %s, is_member = 1"
                        " WHERE id = %s",
                        (amount_cents, user_id),
                    )
                    if cur.rowcount != 1:
                        raise UserNotFound(user_id)
                    cur.execute(
                        "SELECT balance_cents FROM stars_users WHERE id = %s",
                        (user_id,),
                    )
                    balance_after = int(cur.fetchone()["balance_cents"])
                    cur.execute(
                        "INSERT INTO stars_wallet_ledger"
                        " (user_id, kind, amount_cents, balance_after_cents, paper_id, created_at)"
                        " VALUES (%s, 'recharge', %s, %s, NULL, %s)",
                        (user_id, amount_cents, balance_after, _utcnow()),
                    )
                conn.commit()
            except Exception:
                conn.rollback()
                raise
        return self.user_stats(user_id)

    def reserve_salon_turn(
        self, paper_id: int, user_id: int, content: str, price_cents: int
    ) -> Tuple[Dict[str, Any], int]:
        self.ensure_ready()
        with self._connection(autocommit=False) as conn:
            try:
                with conn.cursor() as cur:
                    cur.execute(
                        "SELECT id FROM stars_papers WHERE id = %s", (paper_id,)
                    )
                    if cur.fetchone() is None:
                        raise PaperNotFound(paper_id)
                    cur.execute(
                        "UPDATE stars_users SET balance_cents = balance_cents - %s"
                        " WHERE id = %s AND is_member = 1 AND balance_cents >= %s",
                        (price_cents, user_id, price_cents),
                    )
                    if cur.rowcount != 1:
                        cur.execute(
                            "SELECT is_member, balance_cents FROM stars_users"
                            " WHERE id = %s",
                            (user_id,),
                        )
                        row = cur.fetchone()
                        if row is None:
                            raise UserNotFound(user_id)
                        if not row["is_member"]:
                            raise NotMember(user_id)
                        raise InsufficientBalance(user_id)
                    cur.execute(
                        "SELECT balance_cents FROM stars_users WHERE id = %s",
                        (user_id,),
                    )
                    balance_after = int(cur.fetchone()["balance_cents"])
                    now = _utcnow()
                    cur.execute(
                        "INSERT INTO stars_salon_messages"
                        " (paper_id, user_id, role, content, created_at)"
                        " VALUES (%s, %s, 'user', %s, %s)",
                        (paper_id, user_id, content, now),
                    )
                    message_id = int(cur.lastrowid)
                    cur.execute(
                        "INSERT INTO stars_wallet_ledger"
                        " (user_id, kind, amount_cents, balance_after_cents, paper_id, created_at)"
                        " VALUES (%s, 'spend', %s, %s, %s, %s)",
                        (user_id, price_cents, balance_after, paper_id, now),
                    )
                    cur.execute(
                        SALON_SELECT + " WHERE m.id = %s", (message_id,)
                    )
                    message_row = cur.fetchone()
                conn.commit()
            except Exception:
                conn.rollback()
                raise
        return self._salon_message(message_row), balance_after

    def refund_salon_turn(
        self, paper_id: int, user_id: int, price_cents: int
    ) -> int:
        self.ensure_ready()
        with self._connection(autocommit=False) as conn:
            try:
                with conn.cursor() as cur:
                    cur.execute(
                        "UPDATE stars_users SET balance_cents = balance_cents + %s"
                        " WHERE id = %s",
                        (price_cents, user_id),
                    )
                    if cur.rowcount != 1:
                        raise UserNotFound(user_id)
                    cur.execute(
                        "SELECT balance_cents FROM stars_users WHERE id = %s",
                        (user_id,),
                    )
                    balance_after = int(cur.fetchone()["balance_cents"])
                    cur.execute(
                        "INSERT INTO stars_wallet_ledger"
                        " (user_id, kind, amount_cents, balance_after_cents, paper_id, created_at)"
                        " VALUES (%s, 'refund', %s, %s, %s, %s)",
                        (user_id, price_cents, balance_after, paper_id, _utcnow()),
                    )
                conn.commit()
            except Exception:
                conn.rollback()
                raise
        return balance_after

    def add_salon_reply(self, paper_id: int, content: str) -> Dict[str, Any]:
        self.ensure_ready()
        with self._connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO stars_salon_messages"
                    " (paper_id, user_id, role, content, created_at)"
                    " VALUES (%s, NULL, 'assistant', %s, %s)",
                    (paper_id, content, _utcnow()),
                )
                message_id = int(cur.lastrowid)
                cur.execute(SALON_SELECT + " WHERE m.id = %s", (message_id,))
                row = cur.fetchone()
        return self._salon_message(row)

    def salon_messages(self, paper_id: int, limit: int = 300) -> List[Dict[str, Any]]:
        self.ensure_ready()
        with self._connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    SALON_SELECT
                    + " WHERE m.paper_id = %s ORDER BY m.id ASC LIMIT %s",
                    (paper_id, limit),
                )
                rows = cur.fetchall()
        return [self._salon_message(row) for row in rows]

    def salon_context(self, paper_id: int, limit: int = 24) -> List[Dict[str, Any]]:
        self.ensure_ready()
        with self._connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT m.role, m.content, u.nickname, u.affiliation"
                    " FROM stars_salon_messages m"
                    " LEFT JOIN stars_users u ON u.id = m.user_id"
                    " WHERE m.paper_id = %s ORDER BY m.id DESC LIMIT %s",
                    (paper_id, limit),
                )
                rows = list(reversed(cur.fetchall()))
        return [
            {
                "role": row["role"],
                "content": row["content"],
                "nickname": row["nickname"] or "",
                "affiliation": row["affiliation"] or "",
            }
            for row in rows
        ]

    def paper_context(self, paper_id: int) -> Optional[Dict[str, Any]]:
        self.ensure_ready()
        with self._connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT p.title, p.field, p.abstract, p.keywords, p.content,"
                    " u.nickname, u.affiliation"
                    " FROM stars_papers p JOIN stars_users u ON u.id = p.author_id"
                    " WHERE p.id = %s",
                    (paper_id,),
                )
                row = cur.fetchone()
        return dict(row) if row else None

    def overview(self) -> Dict[str, Any]:
        self.ensure_ready()
        with self._connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT"
                    " (SELECT COUNT(*) FROM stars_papers) AS papers,"
                    " (SELECT COUNT(*) FROM stars_users) AS scholars,"
                    " (SELECT COUNT(*) FROM stars_reviews) AS reviews,"
                    " (SELECT COUNT(*) FROM stars_favorites) AS favorites"
                )
                row = cur.fetchone()
        return {
            "papers": int(row["papers"]),
            "scholars": int(row["scholars"]),
            "reviews": int(row["reviews"]),
            "favorites": int(row["favorites"]),
            "founded": "2026",
        }

    def list_papers(
        self,
        q: str = "",
        field: str = "",
        sort: str = "latest",
        scope: str = "all",
        user_id: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        self.ensure_ready()
        uid = user_id or 0
        params: List[Any] = [uid, uid]
        joins = ""
        where: List[str] = []

        if scope == "favorites":
            joins = " JOIN stars_favorites own ON own.paper_id = p.id AND own.user_id = %s"
            params.append(uid)
        elif scope == "mine":
            where.append("p.author_id = %s")
            params.append(uid)

        if q:
            like = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
            where.append("(p.title LIKE %s OR p.abstract LIKE %s OR p.keywords LIKE %s)")
            params.extend([like, like, like])
        if field:
            where.append("p.field = %s")
            params.append(field)

        clause = (" WHERE " + " AND ".join(where)) if where else ""
        if sort == "hot":
            order = (
                " ORDER BY (favorite_count * 3 + review_count * 2 + p.view_count)"
                " DESC, p.id DESC"
            )
        else:
            order = " ORDER BY p.created_at DESC, p.id DESC"

        sql = (
            "SELECT " + PAPER_COLUMNS
            + " FROM stars_papers p JOIN stars_users u ON u.id = p.author_id"
            + joins + clause + order + " LIMIT 200"
        )
        with self._connection() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, params)
                rows = cur.fetchall()
        return [self._summary(row) for row in rows]

    def get_paper(
        self,
        paper_id: int,
        user_id: Optional[int] = None,
        count_view: bool = True,
    ) -> Optional[Dict[str, Any]]:
        self.ensure_ready()
        uid = user_id or 0
        with self._connection() as conn:
            with conn.cursor() as cur:
                if count_view:
                    cur.execute(
                        "UPDATE stars_papers SET view_count = view_count + 1"
                        " WHERE id = %s",
                        (paper_id,),
                    )
                cur.execute(
                    "SELECT " + PAPER_COLUMNS + ", p.content"
                    " FROM stars_papers p JOIN stars_users u ON u.id = p.author_id"
                    " WHERE p.id = %s",
                    [uid, uid, paper_id],
                )
                row = cur.fetchone()
                if row is None:
                    return None
                cur.execute(
                    "SELECT r.id, r.verdict, r.score, r.content, r.created_at,"
                    " u.nickname, u.affiliation"
                    " FROM stars_reviews r JOIN stars_users u ON u.id = r.user_id"
                    " WHERE r.paper_id = %s ORDER BY r.id ASC",
                    (paper_id,),
                )
                reviews = [self._review(review) for review in cur.fetchall()]
        paper = self._summary(row)
        paper["content"] = row["content"]
        paper["reviews"] = reviews
        return paper

    def create_paper(self, user_id: int, payload: Dict[str, Any]) -> Dict[str, Any]:
        self.ensure_ready()
        with self._connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO stars_papers"
                    " (title, field, abstract, keywords, content, author_id, view_count, created_at)"
                    " VALUES (%s, %s, %s, %s, %s, %s, 0, %s)",
                    (
                        payload["title"],
                        payload["field"],
                        payload["abstract"],
                        payload["keywords"],
                        payload["content"],
                        user_id,
                        _utcnow(),
                    ),
                )
                paper_id = int(cur.lastrowid)
        paper = self.get_paper(paper_id, user_id, count_view=False)
        if paper is None:
            raise PaperNotFound(paper_id)
        return paper

    def toggle_favorite(self, paper_id: int, user_id: int) -> Optional[Dict[str, Any]]:
        self.ensure_ready()
        with self._connection() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT id FROM stars_papers WHERE id = %s", (paper_id,))
                if cur.fetchone() is None:
                    return None
                cur.execute(
                    "SELECT 1 FROM stars_favorites WHERE user_id = %s AND paper_id = %s",
                    (user_id, paper_id),
                )
                favorited = cur.fetchone() is None
                if favorited:
                    cur.execute(
                        "INSERT INTO stars_favorites (user_id, paper_id, created_at)"
                        " VALUES (%s, %s, %s)",
                        (user_id, paper_id, _utcnow()),
                    )
                else:
                    cur.execute(
                        "DELETE FROM stars_favorites WHERE user_id = %s AND paper_id = %s",
                        (user_id, paper_id),
                    )
                cur.execute(
                    "SELECT COUNT(*) AS n FROM stars_favorites WHERE paper_id = %s",
                    (paper_id,),
                )
                count = int(cur.fetchone()["n"])
        return {"favorited": favorited, "favorites": count}

    def add_review(
        self,
        paper_id: int,
        user_id: int,
        verdict: str,
        score: int,
        content: str,
    ) -> Dict[str, Any]:
        self.ensure_ready()
        with self._connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT author_id FROM stars_papers WHERE id = %s", (paper_id,)
                )
                paper_row = cur.fetchone()
                if paper_row is None:
                    raise PaperNotFound(paper_id)
                if int(paper_row["author_id"]) == user_id:
                    raise SelfReview(paper_id)
                try:
                    cur.execute(
                        "INSERT INTO stars_reviews"
                        " (paper_id, user_id, verdict, score, content, created_at)"
                        " VALUES (%s, %s, %s, %s, %s, %s)",
                        (paper_id, user_id, verdict, score, content, _utcnow()),
                    )
                except pymysql.err.IntegrityError as exc:
                    raise AlreadyReviewed(paper_id) from exc
        paper = self.get_paper(paper_id, user_id, count_view=False)
        if paper is None:
            raise PaperNotFound(paper_id)
        return paper

    @staticmethod
    def _public_user(row) -> Dict[str, Any]:
        return {
            "id": int(row["id"]),
            "username": row["username"],
            "nickname": row["nickname"],
            "affiliation": row["affiliation"],
        }

    @staticmethod
    def _summary(row) -> Dict[str, Any]:
        created = row["created_at"]
        avg_score = row["avg_score"]
        return {
            "id": int(row["id"]),
            "manuscript_no": "QXXY-{}-{:04d}".format(created.year, int(row["id"])),
            "title": row["title"],
            "field": row["field"],
            "abstract": row["abstract"],
            "keywords": row["keywords"],
            "created_at": _iso(created),
            "author": {
                "id": int(row["author_id"]),
                "nickname": row["author_nickname"],
                "affiliation": row["author_affiliation"],
            },
            "stats": {
                "views": int(row["view_count"]),
                "favorites": int(row["favorite_count"]),
                "reviews": int(row["review_count"]),
                "avg_score": float(avg_score) if avg_score is not None else None,
            },
            "favorited": bool(row["favorited"]),
            "reviewed": bool(row["reviewed"]),
        }

    @staticmethod
    def _salon_message(row) -> Dict[str, Any]:
        if row["role"] == "assistant" or row["user_id"] is None:
            author = {
                "id": None,
                "nickname": "值班编辑",
                "affiliation": "群星闪耀学报 · 学术沙龙",
                "is_member": True,
            }
        else:
            author = {
                "id": int(row["user_id"]),
                "nickname": row["nickname"] or "已注销学者",
                "affiliation": row["affiliation"] or "",
                "is_member": bool(row["is_member"]),
            }
        return {
            "id": int(row["id"]),
            "paper_id": int(row["paper_id"]),
            "role": row["role"],
            "content": row["content"],
            "created_at": _iso(row["created_at"]),
            "author": author,
        }

    @staticmethod
    def _review(row) -> Dict[str, Any]:
        return {
            "id": int(row["id"]),
            "verdict": row["verdict"],
            "score": int(row["score"]),
            "content": row["content"],
            "created_at": _iso(row["created_at"]),
            "reviewer": {
                "nickname": row["nickname"],
                "affiliation": row["affiliation"],
            },
        }