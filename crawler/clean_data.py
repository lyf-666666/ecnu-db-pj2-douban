# coding=utf-8
"""
把 crawler/crawl_douban.py 得到的原始 JSON 清洗成可直接入库的示例数据。

清洗规则：
- 去掉标题、简介、短评中的多余空白和换行；
- 年份统一转为整数，过滤非法年份；
- 标签使用电影类型，去重并去掉空字符串；
- 短评只保留有实际文字、评分在 1~5 之间、同一用户只保留一条的记录；
- 每部电影最多保留 6 条示例短评/评分，作为系统里的初始评分数据；
- 保留豆瓣原始评分与评分人数作为来源信息（与站内用户评分统计分开）。
"""

import argparse
import hashlib
import json
import os
import re
from collections import Counter
from datetime import datetime

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_IN = os.path.join(PROJECT_ROOT, "data", "raw", "douban_raw.json")
DEFAULT_OUT = os.path.join(PROJECT_ROOT, "data", "works_clean.json")


def clean_text(s):
    if not isinstance(s, str):
        return ""
    s = s.replace("\r", " ").replace("\n", " ")
    s = re.sub(r"\s+", " ", s)
    return s.strip()


def clean_summary(s, max_len=900):
    s = clean_text(s)
    if len(s) > max_len:
        s = s[:max_len].rstrip("，。；;, ") + "……"
    return s


def clean_work(record):
    detail = record.get("detail") or {}
    subject_id = str(record.get("subject_id", "")).strip()
    title = clean_text(detail.get("title", ""))
    if not subject_id or not title:
        return None

    year_raw = str(detail.get("year", "")).strip()
    m = re.search(r"(18|19|20)\d{2}", year_raw)
    year = int(m.group(0)) if m else None
    if year is None or not (1888 <= year <= 2100):
        return None

    directors = [clean_text(x) for x in detail.get("directors", []) if clean_text(x)]
    creator = " / ".join(directors[:2]) if directors else "未知"
    tags = []
    for g in detail.get("genres", []) or []:
        g = clean_text(g)
        if g and g not in tags:
            tags.append(g)
    if not tags:
        tags = ["电影"]

    rating = detail.get("rating") or {}
    try:
        source_rating = float(rating.get("value")) if rating.get("value") is not None else None
    except (TypeError, ValueError):
        source_rating = None
    try:
        source_count = int(rating.get("count") or 0)
    except (TypeError, ValueError):
        source_count = 0

    summary = clean_summary(detail.get("intro", "")) or clean_text(detail.get("card_subtitle", ""))

    # 短评清洗：同一用户只保留第一条，评分必须为 1~5 的整数
    interactions = []
    seen_users = set()
    for item in record.get("interests", []) or []:
        user = item.get("user") or {}
        comment = clean_text(item.get("comment", ""))
        uid = str(user.get("id", "")).strip()
        nickname = clean_text(user.get("name", "")) or "豆瓣用户"
        if not uid or uid in seen_users or len(comment) < 4:
            continue
        r = item.get("rating") or {}
        try:
            score = int(r.get("value"))
        except (TypeError, ValueError):
            continue
        if not (1 <= score <= 5):
            continue
        seen_users.add(uid)
        interactions.append({
            "source_user_id": uid,
            "nickname": nickname[:30],
            "score": score,
            "comment": comment[:500],
            "created_at": clean_text(item.get("create_time", "")) or None,
        })
        if len(interactions) >= 6:
            break

    # 如果评论数量不足，保留作品但初始评分数据会少一些；正常爬取都有 4 条以上
    return {
        "source_id": subject_id,
        "title": title,
        "original_title": clean_text(detail.get("original_title", "")),
        "work_type": "movie",
        "release_year": year,
        "creator": creator[:120],
        "summary": summary,
        "cover_url": clean_text(detail.get("cover_url", "")),
        "source_url": f"https://movie.douban.com/subject/{subject_id}/",
        "source_rating": round(source_rating, 1) if source_rating is not None else None,
        "source_rating_count": source_count,
        "tags": tags[:8],
        "seed_interactions": interactions,
    }


def main():
    parser = argparse.ArgumentParser(description="清洗豆瓣电影原始数据")
    parser.add_argument("--in", dest="input_path", default=DEFAULT_IN)
    parser.add_argument("--out", dest="output_path", default=DEFAULT_OUT)
    args = parser.parse_args()

    with open(args.input_path, "r", encoding="utf-8") as f:
        raw = json.load(f)

    works = []
    seen_subject = set()
    for record in raw.get("records", []):
        work = clean_work(record)
        if work and work["source_id"] not in seen_subject:
            seen_subject.add(work["source_id"])
            works.append(work)

    # 统计清洗后的种子用户与互动数量
    all_users = {}
    interaction_count = 0
    for w in works:
        for it in w["seed_interactions"]:
            all_users.setdefault(it["source_user_id"], it["nickname"])
            interaction_count += 1

    payload = {
        "source": raw.get("source", "douban"),
        "crawled_at": raw.get("crawled_at", ""),
        "cleaned_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "work_count": len(works),
        "seed_user_count": len(all_users),
        "seed_interaction_count": interaction_count,
        "works": works,
    }
    os.makedirs(os.path.dirname(args.output_path), exist_ok=True)
    with open(args.output_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)

    print(f"清洗完成：{len(works)} 部作品，{len(all_users)} 个种子用户，"
          f"{interaction_count} 条初始评分/短评")
    print("标签分布：", Counter(t for w in works for t in w["tags"]).most_common())
    print(f"输出文件：{args.output_path}")


if __name__ == "__main__":
    main()
