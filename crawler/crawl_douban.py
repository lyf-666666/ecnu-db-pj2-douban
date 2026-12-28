# coding=utf-8
"""
豆瓣公开数据爬虫（仅用于课程作业示例数据）

数据来源：
1. 豆瓣电影 Top250 列表页，用于获取电影 subject id；
2. 豆瓣移动端公开 JSON 接口，用于获取电影详情与热门短评。

爬取数量很少（默认 12 部电影，每部最多 8 条短评），请求之间带有延时，
不绕过验证码、不登录，仅作为课程大作业的初始示例数据使用。
"""

import argparse
import json
import os
import random
import re
import time
from datetime import datetime

import requests

DESKTOP_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
)
MOBILE_UA = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 16_0 like Mac OS X) "
    "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/16.0 "
    "Mobile/15E148 Safari/604.1"
)
TOP250_URL = "https://movie.douban.com/top250?start={start}&filter="
DETAIL_API = "https://m.douban.com/rexxar/api/v2/movie/{subject_id}"
INTERESTS_API = (
    "https://m.douban.com/rexxar/api/v2/movie/{subject_id}/interests"
    "?count={count}&start=0&order_by=hot"
)

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_OUT = os.path.join(PROJECT_ROOT, "data", "raw", "douban_raw.json")


def fetch_subject_ids(session, need):
    """从 Top250 列表页按顺序提取 subject id，最多取 need 个。"""
    ids = []
    seen = set()
    for start in range(0, 250, 25):
        resp = session.get(TOP250_URL.format(start=start), timeout=15)
        resp.raise_for_status()
        page_ids = re.findall(r"movie\.douban\.com/subject/(\d+)/", resp.text)
        for sid in page_ids:
            if sid not in seen:
                seen.add(sid)
                ids.append(sid)
                if len(ids) >= need:
                    return ids
        time.sleep(random.uniform(0.4, 0.8))
    return ids


def fetch_detail(session, subject_id):
    headers = {"User-Agent": MOBILE_UA, "Referer": f"https://m.douban.com/movie/subject/{subject_id}/"}
    resp = session.get(DETAIL_API.format(subject_id=subject_id), headers=headers, timeout=15)
    resp.raise_for_status()
    d = resp.json()
    return {
        "subject_id": subject_id,
        "title": d.get("title", ""),
        "original_title": d.get("original_title", ""),
        "year": d.get("year", ""),
        "pubdate": d.get("pubdate", []),
        "genres": d.get("genres", []),
        "countries": d.get("countries", []),
        "durations": d.get("durations", []),
        "intro": d.get("intro", ""),
        "rating": d.get("rating", {}),
        "directors": [x.get("name", "") for x in d.get("directors", []) if x.get("name")],
        "actors": [x.get("name", "") for x in d.get("actors", [])[:8] if x.get("name")],
        "cover_url": d.get("cover_url", ""),
        "card_subtitle": d.get("card_subtitle", ""),
    }


def fetch_interests(session, subject_id, count):
    headers = {"User-Agent": MOBILE_UA, "Referer": f"https://m.douban.com/movie/subject/{subject_id}/"}
    resp = session.get(INTERESTS_API.format(subject_id=subject_id, count=count),
                       headers=headers, timeout=15)
    resp.raise_for_status()
    data = resp.json()
    result = []
    for item in data.get("interests", []):
        user = item.get("user") or {}
        rating = item.get("rating") or {}
        result.append({
            "id": item.get("id", ""),
            "comment": item.get("comment", ""),
            "create_time": item.get("create_time", ""),
            "rating": rating,
            "vote_count": item.get("vote_count", 0),
            "user": {
                "id": user.get("id", ""),
                "name": user.get("name", ""),
            },
        })
    return result


def main():
    parser = argparse.ArgumentParser(description="爬取少量豆瓣电影公开数据")
    parser.add_argument("--limit", type=int, default=12, help="爬取电影数量，默认 12")
    parser.add_argument("--comments", type=int, default=10, help="每部电影请求的短评条数，默认 10")
    parser.add_argument("--delay", type=float, default=0.6, help="每次请求后的延时秒数，默认 0.6")
    parser.add_argument("--out", default=DEFAULT_OUT, help="原始数据输出路径")
    args = parser.parse_args()

    session = requests.Session()
    session.headers.update({"User-Agent": DESKTOP_UA})

    print(f"准备爬取豆瓣 Top250 前 {args.limit} 部电影...")
    subject_ids = fetch_subject_ids(session, args.limit)
    print(f"共找到 {len(subject_ids)} 个 subject id")

    records = []
    for idx, sid in enumerate(subject_ids, 1):
        try:
            detail = fetch_detail(session, sid)
            time.sleep(args.delay + random.uniform(0, 0.3))
            interests = fetch_interests(session, sid, args.comments)
            time.sleep(args.delay + random.uniform(0, 0.3))
            records.append({
                "subject_id": sid,
                "detail": detail,
                "interests": interests,
            })
            print(f"[{idx}/{len(subject_ids)}] {detail['title']} ({detail['year']}) "
                  f"评分 {detail['rating'].get('value', '-')}，短评 {len(interests)} 条")
        except Exception as exc:  # 单条失败不影响其他电影
            print(f"[{idx}/{len(subject_ids)}] subject {sid} 爬取失败: {exc}")

    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    payload = {
        "source": "douban_top250 + mobile_rexxar_api",
        "crawled_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "count": len(records),
        "records": records,
    }
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    print(f"原始数据已保存到 {args.out}（{len(records)} 条）")


if __name__ == "__main__":
    main()
