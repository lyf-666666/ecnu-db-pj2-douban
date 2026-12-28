# coding=utf-8
"""把 data/works_clean.json 导入 PostgreSQL。

说明：
- 种子用户来自豆瓣公开短评的发布者，只用于给初始短评提供作者；
  用户名统一为 douban_<source_user_id>，密码为随机不可登录口令；
- 每部作品的初始评分与短评来自爬取并清洗后的公开数据；
- 另外创建两个方便手动演示的账号 demo1 / demo2（密码 demo123456）。
"""

import argparse
import json
import os
import secrets
from datetime import datetime

import psycopg2
from dotenv import load_dotenv
from psycopg2.extras import RealDictCursor
from werkzeug.security import generate_password_hash

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
load_dotenv(os.path.join(PROJECT_ROOT, ".env"))
DEFAULT_DATA = os.path.join(PROJECT_ROOT, "data", "works_clean.json")
DEFAULT_DB = os.environ.get(
    "DATABASE_URL", "postgresql://postgres:postgres@127.0.0.1:5432/douban_db"
)


def parse_dt(value):
    if not value:
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.strptime(value.strip(), fmt)
        except ValueError:
            continue
    return None


def get_or_create_seed_user(cur, source_uid, nickname, disabled_hash):
    username = f"douban_{source_uid}"[:20]
    if len(username) < 3:
        username = "douban_" + username
    cur.execute(
        """
        INSERT INTO users (username, password_hash, nickname)
        VALUES (%s, %s, %s)
        ON CONFLICT (username) DO UPDATE SET nickname = EXCLUDED.nickname
        RETURNING user_id
        """,
        (username, disabled_hash, nickname[:30]),
    )
    return cur.fetchone()["user_id"]


def import_clean_data(conn, data_path):
    with open(data_path, "r", encoding="utf-8") as f:
        payload = json.load(f)
    works = payload.get("works", [])

    stats = {"works": 0, "tags": 0, "work_tags": 0, "seed_users": 0,
             "ratings": 0, "reviews": 0, "demo_users": 0, "lists": 0, "follows": 0}
    # 种子用户只用于展示初始短评作者，不提供登录；共用一个不可登录的随机口令哈希
    disabled_hash = generate_password_hash(secrets.token_urlsafe(24))

    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        for work in works:
            cur.execute(
                """
                INSERT INTO works (
                    source_id, title, original_title, work_type, release_year,
                    creator, summary, cover_url, source_url,
                    source_rating, source_rating_count
                )
                VALUES (%(source_id)s, %(title)s, %(original_title)s, %(work_type)s,
                        %(release_year)s, %(creator)s, %(summary)s, %(cover_url)s,
                        %(source_url)s, %(source_rating)s, %(source_rating_count)s)
                ON CONFLICT (source_id) DO UPDATE SET
                    title = EXCLUDED.title,
                    original_title = EXCLUDED.original_title,
                    work_type = EXCLUDED.work_type,
                    release_year = EXCLUDED.release_year,
                    creator = EXCLUDED.creator,
                    summary = EXCLUDED.summary,
                    cover_url = EXCLUDED.cover_url,
                    source_url = EXCLUDED.source_url,
                    source_rating = EXCLUDED.source_rating,
                    source_rating_count = EXCLUDED.source_rating_count
                RETURNING work_id
                """,
                {
                    "source_id": work["source_id"],
                    "title": work["title"],
                    "original_title": work.get("original_title") or None,
                    "work_type": work.get("work_type", "movie"),
                    "release_year": work["release_year"],
                    "creator": work["creator"],
                    "summary": work.get("summary", ""),
                    "cover_url": work.get("cover_url") or None,
                    "source_url": work.get("source_url") or None,
                    "source_rating": work.get("source_rating"),
                    "source_rating_count": work.get("source_rating_count") or 0,
                },
            )
            work_id = cur.fetchone()["work_id"]
            stats["works"] += 1

            for tag_name in work.get("tags", []):
                cur.execute(
                    """
                    INSERT INTO tags (name) VALUES (%s)
                    ON CONFLICT (name) DO UPDATE SET name = EXCLUDED.name
                    RETURNING tag_id
                    """,
                    (tag_name,),
                )
                tag_id = cur.fetchone()["tag_id"]
                cur.execute(
                    """
                    INSERT INTO work_tags (work_id, tag_id)
                    VALUES (%s, %s)
                    ON CONFLICT (work_id, tag_id) DO NOTHING
                    """,
                    (work_id, tag_id),
                )
                stats["work_tags"] += cur.rowcount

            for interaction in work.get("seed_interactions", []):
                uid = str(interaction.get("source_user_id", "")).strip()
                if not uid:
                    continue
                user_id = get_or_create_seed_user(
                    cur, uid, interaction.get("nickname") or "豆瓣用户", disabled_hash
                )
                stats["seed_users"] += 1
                ts = parse_dt(interaction.get("created_at"))
                cur.execute(
                    """
                    INSERT INTO ratings (user_id, work_id, score, created_at, updated_at)
                    VALUES (%s, %s, %s, COALESCE(%s, NOW()), COALESCE(%s, NOW()))
                    ON CONFLICT (user_id, work_id) DO UPDATE SET score = EXCLUDED.score
                    """,
                    (user_id, work_id, interaction["score"], ts, ts),
                )
                stats["ratings"] += 1

                cur.execute(
                    """
                    INSERT INTO reviews (user_id, work_id, content, created_at, updated_at)
                    VALUES (%s, %s, %s, COALESCE(%s, NOW()), COALESCE(%s, NOW()))
                    ON CONFLICT (user_id, work_id) DO UPDATE SET content = EXCLUDED.content
                    """,
                    (user_id, work_id, interaction["comment"], ts, ts),
                )
                stats["reviews"] += 1

        # 创建两个演示用账号，方便老师或同学打开页面直接登录体验
        demo_ids = {}
        for username, nickname in (("demo1", "演示用户一"), ("demo2", "演示用户二")):
            cur.execute(
                """
                INSERT INTO users (username, password_hash, nickname)
                VALUES (%s, %s, %s)
                ON CONFLICT (username) DO UPDATE SET nickname = EXCLUDED.nickname
                RETURNING user_id
                """,
                (username, generate_password_hash("demo123456"), nickname),
            )
            demo_ids[username] = cur.fetchone()["user_id"]
            stats["demo_users"] += 1

        # 一条演示片单：demo1 创建，包含前 3 部作品
        cur.execute(
            "SELECT list_id FROM lists WHERE user_id = %s AND title = %s",
            (demo_ids["demo1"], "高分电影入门清单"),
        )
        row = cur.fetchone()
        if row:
            list_id = row["list_id"]
        else:
            cur.execute(
                """
                INSERT INTO lists (user_id, title, description)
                VALUES (%s, %s, %s)
                RETURNING list_id
                """,
                (demo_ids["demo1"], "高分电影入门清单", "课程演示用片单：几部适合反复回看的经典电影。"),
            )
            list_id = cur.fetchone()["list_id"]
            stats["lists"] += 1

        for idx, work in enumerate(works[:3]):
            cur.execute("SELECT work_id FROM works WHERE source_id = %s", (work["source_id"],))
            wid = cur.fetchone()["work_id"]
            cur.execute(
                """
                INSERT INTO list_items (list_id, work_id, note)
                VALUES (%s, %s, %s)
                ON CONFLICT (list_id, work_id) DO NOTHING
                """,
                (list_id, wid, "经典必看，值得至少看一遍。"),
            )

        # demo1 关注 demo2，方便演示关注列表和动态
        cur.execute(
            """
            INSERT INTO follows (follower_id, followee_id)
            VALUES (%s, %s)
            ON CONFLICT (follower_id, followee_id) DO NOTHING
            """,
            (demo_ids["demo1"], demo_ids["demo2"]),
        )
        stats["follows"] += cur.rowcount

        # 触发器中已经同步了评分统计，这里再主动校正一次，避免任何顺序问题
        cur.execute("SELECT work_id FROM works")
        for wr in cur.fetchall():
            cur.execute("SELECT recalc_work_rating(%s)", (wr["work_id"],))

        # 用数据库实际行数覆盖统计值，避免受 ON CONFLICT 影响
        cur.execute("""
            SELECT
                (SELECT COUNT(*) FROM works) AS works,
                (SELECT COUNT(*) FROM tags) AS tags,
                (SELECT COUNT(*) FROM work_tags) AS work_tags,
                (SELECT COUNT(*) FROM users WHERE username LIKE 'douban_%%') AS seed_users,
                (SELECT COUNT(*) FROM ratings) AS ratings,
                (SELECT COUNT(*) FROM reviews) AS reviews,
                (SELECT COUNT(*) FROM users WHERE username IN ('demo1', 'demo2')) AS demo_users,
                (SELECT COUNT(*) FROM lists) AS lists,
                (SELECT COUNT(*) FROM follows) AS follows
        """)
        stats.update(dict(cur.fetchone()))

    conn.commit()
    return stats


def check_consistency(conn):
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(
            """
            SELECT COUNT(*) AS bad
            FROM works w
            JOIN v_work_star_stats s ON s.work_id = w.work_id
            WHERE w.rating_avg <> s.calc_avg OR w.rating_count <> s.calc_count
            """
        )
        return cur.fetchone()["bad"]


def main():
    parser = argparse.ArgumentParser(description="导入清洗后的豆瓣示例数据")
    parser.add_argument("--data", default=DEFAULT_DATA)
    parser.add_argument("--database-url", default=DEFAULT_DB)
    args = parser.parse_args()

    conn = psycopg2.connect(args.database_url)
    try:
        stats = import_clean_data(conn, args.data)
        bad = check_consistency(conn)
    finally:
        conn.close()
    print("导入完成：", stats)
    print("评分统计一致性检查：", "通过" if bad == 0 else f"发现 {bad} 条不一致")


if __name__ == "__main__":
    main()
