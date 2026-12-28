# coding=utf-8
import psycopg2
from flask import Blueprint, jsonify, request

from ..auth import current_user, error, get_json, iso, login_required, to_float
from ..db import fetch_all, fetch_one

bp = Blueprint("works", __name__, url_prefix="/api")


def parse_non_negative_int(value, default, name, maximum=None):
    if value is None or value == "":
        return default, None
    try:
        n = int(value)
    except (TypeError, ValueError):
        return None, f"{name} 必须是整数"
    if n < 0:
        return None, f"{name} 不能为负数"
    if maximum is not None and n > maximum:
        return None, f"{name} 不能超过 {maximum}"
    return n, None


def serialize_work(row):
    tags = row.get("tags") or []
    return {
        "work_id": row["work_id"],
        "source_id": row.get("source_id"),
        "title": row["title"],
        "original_title": row.get("original_title"),
        "work_type": row["work_type"],
        "release_year": row["release_year"],
        "creator": row["creator"],
        "summary": row.get("summary", ""),
        "cover_url": row.get("cover_url"),
        "source_url": row.get("source_url"),
        "source_rating": to_float(row.get("source_rating")),
        "source_rating_count": row.get("source_rating_count", 0),
        "rating_avg": float(row["rating_avg"]) if row.get("rating_avg") is not None else 0.0,
        "rating_count": int(row.get("rating_count") or 0),
        "tags": list(tags),
        "created_at": iso(row.get("created_at")),
    }


def build_work_filters(q, tag, work_type):
    clauses = []
    params = {}
    if q:
        clauses.append(
            "(w.title ILIKE '%%' || %(q)s || '%%' OR COALESCE(w.original_title, '') ILIKE '%%' || %(q)s || '%%')"
        )
        params["q"] = q
    if tag:
        clauses.append(
            "EXISTS (SELECT 1 FROM work_tags wtf JOIN tags tf ON tf.tag_id = wtf.tag_id "
            "WHERE wtf.work_id = w.work_id AND tf.name = %(tag)s)"
        )
        params["tag"] = tag
    if work_type:
        clauses.append("w.work_type = %(work_type)s")
        params["work_type"] = work_type
    where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
    return where, params


TAGS_SUBQUERY = """
COALESCE(
    (SELECT ARRAY_AGG(t.name ORDER BY t.name)
     FROM work_tags wt JOIN tags t ON t.tag_id = wt.tag_id
     WHERE wt.work_id = w.work_id),
    ARRAY[]::VARCHAR[]
) AS tags
"""


@bp.get("/tags")
def list_tags():
    rows = fetch_all(
        """
        SELECT t.tag_id, t.name, COUNT(wt.work_id)::INTEGER AS work_count
        FROM tags t
        LEFT JOIN work_tags wt ON wt.tag_id = t.tag_id
        GROUP BY t.tag_id
        ORDER BY work_count DESC, t.name ASC
        """
    )
    return jsonify({"items": rows})


@bp.get("/works")
def list_works():
    q = request.args.get("q", "").strip()
    tag = request.args.get("tag", "").strip()
    work_type = request.args.get("type", "").strip()
    limit, err = parse_non_negative_int(request.args.get("limit"), 20, "limit", 100)
    if err:
        return error(err)
    offset, err = parse_non_negative_int(request.args.get("offset"), 0, "offset")
    if err:
        return error(err)
    if limit == 0:
        return error("limit 必须大于 0")

    where, params = build_work_filters(q, tag, work_type)
    total_row = fetch_one(f"SELECT COUNT(*) AS total FROM works w {where}", params)
    params.update({"limit": limit, "offset": offset})
    rows = fetch_all(
        f"""
        SELECT w.work_id, w.source_id, w.title, w.original_title, w.work_type,
               w.release_year, w.creator, w.summary, w.cover_url, w.source_url,
               w.source_rating, w.source_rating_count, w.rating_avg, w.rating_count,
               w.created_at, {TAGS_SUBQUERY}
        FROM works w
        {where}
        ORDER BY w.rating_avg DESC, w.rating_count DESC, w.work_id ASC
        LIMIT %(limit)s OFFSET %(offset)s
        """,
        params,
    )
    return jsonify({
        "items": [serialize_work(r) for r in rows],
        "total": total_row["total"],
        "limit": limit,
        "offset": offset,
    })


@bp.get("/rankings")
def rankings():
    min_count, err = parse_non_negative_int(request.args.get("min_count"), 1, "min_count")
    if err:
        return error(err)
    limit, err = parse_non_negative_int(request.args.get("limit"), 10, "limit", 50)
    if err:
        return error(err)
    if limit == 0:
        return error("limit 必须大于 0")

    rows = fetch_all(
        f"""
        SELECT w.work_id, w.source_id, w.title, w.original_title, w.work_type,
               w.release_year, w.creator, w.summary, w.cover_url, w.source_url,
               w.source_rating, w.source_rating_count, w.rating_avg, w.rating_count,
               w.created_at, {TAGS_SUBQUERY}
        FROM works w
        WHERE w.rating_count >= %(min_count)s
        ORDER BY w.rating_avg DESC, w.rating_count DESC, w.work_id ASC
        LIMIT %(limit)s
        """,
        {"min_count": min_count, "limit": limit},
    )
    items = []
    for idx, row in enumerate(rows, 1):
        item = serialize_work(row)
        item["rank"] = idx
        items.append(item)
    return jsonify({"items": items})


@bp.get("/works/<int:work_id>")
def work_detail(work_id):
    user = current_user()
    row = fetch_one(
        f"""
        SELECT w.work_id, w.source_id, w.title, w.original_title, w.work_type,
               w.release_year, w.creator, w.summary, w.cover_url, w.source_url,
               w.source_rating, w.source_rating_count, w.rating_avg, w.rating_count,
               w.created_at,
               COALESCE(st.star1, 0)::INTEGER AS star1,
               COALESCE(st.star2, 0)::INTEGER AS star2,
               COALESCE(st.star3, 0)::INTEGER AS star3,
               COALESCE(st.star4, 0)::INTEGER AS star4,
               COALESCE(st.star5, 0)::INTEGER AS star5,
               {TAGS_SUBQUERY}
        FROM works w
        LEFT JOIN v_work_star_stats st ON st.work_id = w.work_id
        WHERE w.work_id = %s
        """,
        (work_id,),
    )
    if not row:
        return error("作品不存在", 404)

    work = serialize_work(row)
    work["star_distribution"] = {
        "1": row["star1"], "2": row["star2"], "3": row["star3"],
        "4": row["star4"], "5": row["star5"],
    }

    viewer_id = user["user_id"] if user else 0
    reviews = fetch_all(
        """
        SELECT vd.review_id, vd.work_id, vd.user_id, vd.username, vd.nickname,
               vd.content, vd.created_at, vd.updated_at, vd.like_count, vd.user_score,
               EXISTS (
                   SELECT 1 FROM review_likes rl
                   WHERE rl.review_id = vd.review_id AND rl.user_id = %s
               ) AS liked_by_me
        FROM v_review_details vd
        WHERE vd.work_id = %s
        ORDER BY vd.created_at DESC, vd.review_id DESC
        """,
        (viewer_id, work_id),
    )
    review_items = []
    for rv in reviews:
        review_items.append({
            "review_id": rv["review_id"],
            "work_id": rv["work_id"],
            "user_id": rv["user_id"],
            "username": rv["username"],
            "nickname": rv["nickname"],
            "content": rv["content"],
            "created_at": iso(rv["created_at"]),
            "updated_at": iso(rv["updated_at"]),
            "like_count": rv["like_count"],
            "user_score": rv["user_score"],
            "liked_by_me": bool(rv["liked_by_me"]),
            "is_mine": bool(user and rv["user_id"] == user["user_id"]),
        })

    viewer = {"rating": None, "review": None, "status": None}
    if user:
        uid = user["user_id"]
        my_rating = fetch_one(
            "SELECT score, created_at, updated_at FROM ratings WHERE user_id = %s AND work_id = %s",
            (uid, work_id),
        )
        if my_rating:
            viewer["rating"] = {
                "score": my_rating["score"],
                "created_at": iso(my_rating["created_at"]),
                "updated_at": iso(my_rating["updated_at"]),
            }
        my_review = fetch_one(
            "SELECT review_id, content, created_at, updated_at FROM reviews WHERE user_id = %s AND work_id = %s",
            (uid, work_id),
        )
        if my_review:
            viewer["review"] = {
                "review_id": my_review["review_id"],
                "content": my_review["content"],
                "created_at": iso(my_review["created_at"]),
                "updated_at": iso(my_review["updated_at"]),
            }
        my_mark = fetch_one(
            "SELECT status, updated_at FROM work_marks WHERE user_id = %s AND work_id = %s",
            (uid, work_id),
        )
        if my_mark:
            viewer["status"] = {
                "status": my_mark["status"],
                "updated_at": iso(my_mark["updated_at"]),
            }

    return jsonify({"work": work, "reviews": review_items, "viewer": viewer})


@bp.put("/works/<int:work_id>/status")
@login_required
def set_work_status(work_id):
    data = get_json()
    status = str(data.get("status", "")).strip()
    if status not in ("want", "doing", "done"):
        return error("状态只能是 want、doing 或 done")
    user = current_user()
    try:
        row = fetch_one(
            """
            INSERT INTO work_marks (user_id, work_id, status)
            VALUES (%s, %s, %s)
            ON CONFLICT (user_id, work_id)
            DO UPDATE SET status = EXCLUDED.status
            RETURNING work_id, status, updated_at
            """,
            (user["user_id"], work_id, status),
        )
    except psycopg2.errors.ForeignKeyViolation:
        return error("作品不存在", 404)
    return jsonify({
        "work_id": row["work_id"],
        "status": row["status"],
        "updated_at": iso(row["updated_at"]),
    })


@bp.delete("/works/<int:work_id>/status")
@login_required
def remove_work_status(work_id):
    user = current_user()
    with_status = fetch_one(
        "DELETE FROM work_marks WHERE user_id = %s AND work_id = %s RETURNING work_id",
        (user["user_id"], work_id),
    )
    if not with_status:
        return error("尚未标记该作品", 404)
    return jsonify({"message": "已取消标记", "work_id": work_id})


def parse_score(data):
    raw = data.get("score")
    if isinstance(raw, bool) or raw is None:
        return None
    try:
        score = int(raw)
    except (TypeError, ValueError):
        return None
    if score != raw and str(raw).strip() != str(score):
        return None
    return score if 1 <= score <= 5 else None


def work_stats(work_id):
    row = fetch_one("SELECT rating_avg, rating_count FROM works WHERE work_id = %s", (work_id,))
    return {
        "rating_avg": float(row["rating_avg"]) if row else None,
        "rating_count": row["rating_count"] if row else None,
    }


@bp.post("/works/<int:work_id>/rating")
@login_required
def create_rating(work_id):
    data = get_json()
    score = parse_score(data)
    if score is None:
        return error("评分必须是 1~5 的整数")
    user = current_user()
    try:
        row = fetch_one(
            """
            INSERT INTO ratings (user_id, work_id, score)
            VALUES (%s, %s, %s)
            RETURNING user_id, work_id, score, created_at, updated_at
            """,
            (user["user_id"], work_id, score),
        )
    except psycopg2.errors.UniqueViolation:
        return error("你已经为该作品打过分，不能重复打分", 409)
    except psycopg2.errors.ForeignKeyViolation:
        return error("作品不存在", 404)
    return jsonify({
        "rating": {
            "user_id": row["user_id"],
            "work_id": row["work_id"],
            "score": row["score"],
            "created_at": iso(row["created_at"]),
            "updated_at": iso(row["updated_at"]),
        },
        **work_stats(work_id),
    }), 201


@bp.put("/works/<int:work_id>/rating")
@login_required
def update_rating(work_id):
    data = get_json()
    score = parse_score(data)
    if score is None:
        return error("评分必须是 1~5 的整数")
    user = current_user()
    row = fetch_one(
        """
        UPDATE ratings
        SET score = %s
        WHERE user_id = %s AND work_id = %s
        RETURNING user_id, work_id, score, created_at, updated_at
        """,
        (score, user["user_id"], work_id),
    )
    if not row:
        return error("你还没有为该作品打过分", 404)
    return jsonify({
        "rating": {
            "user_id": row["user_id"],
            "work_id": row["work_id"],
            "score": row["score"],
            "created_at": iso(row["created_at"]),
            "updated_at": iso(row["updated_at"]),
        },
        **work_stats(work_id),
    })


@bp.delete("/works/<int:work_id>/rating")
@login_required
def delete_rating(work_id):
    user = current_user()
    row = fetch_one(
        "DELETE FROM ratings WHERE user_id = %s AND work_id = %s RETURNING work_id",
        (user["user_id"], work_id),
    )
    if not row:
        return error("你还没有为该作品打过分", 404)
    return jsonify({"message": "评分已删除", **work_stats(work_id)})
