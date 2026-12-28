# coding=utf-8
import psycopg2
from flask import Blueprint, jsonify, request

from ..auth import current_user, error, iso, login_required
from ..db import fetch_all, fetch_one

bp = Blueprint("social", __name__, url_prefix="/api")


def parse_limit(default=30, maximum=100):
    raw = request.args.get("limit")
    if raw is None or raw == "":
        return default, None
    try:
        value = int(raw)
    except ValueError:
        return None, "limit 必须是整数"
    if value <= 0 or value > maximum:
        return None, f"limit 必须在 1~{maximum} 之间"
    return value, None


@bp.post("/users/<int:user_id>/follow")
@login_required
def follow_user(user_id):
    me = current_user()
    if me["user_id"] == user_id:
        return error("不能关注自己")
    target = fetch_one("SELECT user_id FROM users WHERE user_id = %s", (user_id,))
    if not target:
        return error("用户不存在", 404)
    try:
        fetch_one(
            "INSERT INTO follows (follower_id, followee_id) VALUES (%s, %s) RETURNING follower_id",
            (me["user_id"], user_id),
        )
    except psycopg2.errors.UniqueViolation:
        return error("已经关注了该用户", 409)
    except psycopg2.errors.CheckViolation:
        return error("不能关注自己")
    return jsonify({"message": "关注成功", "followee_id": user_id}), 201


@bp.delete("/users/<int:user_id>/follow")
@login_required
def unfollow_user(user_id):
    me = current_user()
    row = fetch_one(
        "DELETE FROM follows WHERE follower_id = %s AND followee_id = %s RETURNING followee_id",
        (me["user_id"], user_id),
    )
    if not row:
        return error("尚未关注该用户", 404)
    return jsonify({"message": "已取消关注", "followee_id": user_id})


def check_user_exists(user_id):
    return fetch_one("SELECT user_id, username, nickname FROM users WHERE user_id = %s", (user_id,))


@bp.get("/users/<int:user_id>/followers")
def followers(user_id):
    if not check_user_exists(user_id):
        return error("用户不存在", 404)
    me = current_user()
    viewer_id = me["user_id"] if me else 0
    rows = fetch_all(
        """
        SELECT u.user_id, u.username, u.nickname, f.created_at,
               EXISTS (
                   SELECT 1 FROM follows f2
                   WHERE f2.follower_id = %s AND f2.followee_id = u.user_id
               ) AS is_followed_by_me
        FROM follows f
        JOIN users u ON u.user_id = f.follower_id
        WHERE f.followee_id = %s
        ORDER BY f.created_at DESC
        """,
        (viewer_id, user_id),
    )
    return jsonify({"items": [{
        "user_id": r["user_id"],
        "username": r["username"],
        "nickname": r["nickname"],
        "followed_at": iso(r["created_at"]),
        "is_followed_by_me": bool(r["is_followed_by_me"]),
    } for r in rows]})


@bp.get("/users/<int:user_id>/following")
def following(user_id):
    if not check_user_exists(user_id):
        return error("用户不存在", 404)
    me = current_user()
    viewer_id = me["user_id"] if me else 0
    rows = fetch_all(
        """
        SELECT u.user_id, u.username, u.nickname, f.created_at,
               EXISTS (
                   SELECT 1 FROM follows f2
                   WHERE f2.follower_id = %s AND f2.followee_id = u.user_id
               ) AS is_followed_by_me
        FROM follows f
        JOIN users u ON u.user_id = f.followee_id
        WHERE f.follower_id = %s
        ORDER BY f.created_at DESC
        """,
        (viewer_id, user_id),
    )
    return jsonify({"items": [{
        "user_id": r["user_id"],
        "username": r["username"],
        "nickname": r["nickname"],
        "followed_at": iso(r["created_at"]),
        "is_followed_by_me": bool(r["is_followed_by_me"]),
    } for r in rows]})


@bp.get("/feed")
@login_required
def feed():
    me = current_user()
    limit, err = parse_limit(30, 100)
    if err:
        return error(err)
    rows = fetch_all(
        """
        SELECT *
        FROM (
            SELECT 'rating' AS activity_type, r.user_id, u.username, u.nickname,
                   r.work_id, w.title AS work_title, w.release_year,
                   r.score::INTEGER AS score, NULL::TEXT AS content,
                   NULL::BIGINT AS review_id, r.created_at
            FROM ratings r
            JOIN follows f ON f.followee_id = r.user_id AND f.follower_id = %(uid)s
            JOIN users u ON u.user_id = r.user_id
            JOIN works w ON w.work_id = r.work_id

            UNION ALL

            SELECT 'review' AS activity_type, rv.user_id, u.username, u.nickname,
                   rv.work_id, w.title AS work_title, w.release_year,
                   NULL::INTEGER AS score, rv.content,
                   rv.review_id, rv.created_at
            FROM reviews rv
            JOIN follows f ON f.followee_id = rv.user_id AND f.follower_id = %(uid)s
            JOIN users u ON u.user_id = rv.user_id
            JOIN works w ON w.work_id = rv.work_id
        ) t
        ORDER BY t.created_at DESC, t.activity_type ASC
        LIMIT %(limit)s
        """,
        {"uid": me["user_id"], "limit": limit},
    )
    items = []
    for r in rows:
        items.append({
            "activity_type": r["activity_type"],
            "user_id": r["user_id"],
            "username": r["username"],
            "nickname": r["nickname"],
            "work_id": r["work_id"],
            "work_title": r["work_title"],
            "release_year": r["release_year"],
            "score": r["score"],
            "content": r["content"],
            "review_id": r["review_id"],
            "created_at": iso(r["created_at"]),
        })
    return jsonify({"items": items})


@bp.get("/me/records")
@login_required
def my_records():
    me = current_user()
    uid = me["user_id"]
    marks = fetch_all(
        """
        SELECT m.status, m.updated_at, w.work_id, w.title, w.release_year,
               w.creator, w.cover_url, w.rating_avg, w.rating_count
        FROM work_marks m
        JOIN works w ON w.work_id = m.work_id
        WHERE m.user_id = %s
        ORDER BY m.updated_at DESC, w.work_id ASC
        """,
        (uid,),
    )
    ratings = fetch_all(
        """
        SELECT r.score, r.created_at, r.updated_at, w.work_id, w.title,
               w.release_year, w.creator, w.cover_url, w.rating_avg, w.rating_count
        FROM ratings r
        JOIN works w ON w.work_id = r.work_id
        WHERE r.user_id = %s
        ORDER BY r.updated_at DESC, r.work_id ASC
        """,
        (uid,),
    )
    reviews = fetch_all(
        """
        SELECT rv.review_id, rv.work_id, rv.content, rv.created_at, rv.updated_at,
               w.title, w.release_year, w.creator, w.cover_url,
               w.rating_avg, w.rating_count,
               (SELECT COUNT(*) FROM review_likes rl WHERE rl.review_id = rv.review_id)::INTEGER AS like_count,
               (SELECT score FROM ratings rt WHERE rt.user_id = rv.user_id AND rt.work_id = rv.work_id) AS user_score
        FROM reviews rv
        JOIN works w ON w.work_id = rv.work_id
        WHERE rv.user_id = %s
        ORDER BY rv.created_at DESC, rv.review_id DESC
        """,
        (uid,),
    )
    lists = fetch_all(
        """
        SELECT l.list_id, l.title, l.description, l.created_at, l.updated_at,
               COUNT(li.work_id)::INTEGER AS item_count
        FROM lists l
        LEFT JOIN list_items li ON li.list_id = l.list_id
        WHERE l.user_id = %s
        GROUP BY l.list_id
        ORDER BY l.created_at DESC, l.list_id DESC
        """,
        (uid,),
    )
    return jsonify({
        "user": me,
        "marks": [{
            "status": m["status"],
            "updated_at": iso(m["updated_at"]),
            "work_id": m["work_id"],
            "title": m["title"],
            "release_year": m["release_year"],
            "creator": m["creator"],
            "cover_url": m["cover_url"],
            "rating_avg": float(m["rating_avg"]),
            "rating_count": m["rating_count"],
        } for m in marks],
        "ratings": [{
            "score": r["score"],
            "created_at": iso(r["created_at"]),
            "updated_at": iso(r["updated_at"]),
            "work_id": r["work_id"],
            "title": r["title"],
            "release_year": r["release_year"],
            "creator": r["creator"],
            "cover_url": r["cover_url"],
            "rating_avg": float(r["rating_avg"]),
            "rating_count": r["rating_count"],
        } for r in ratings],
        "reviews": [{
            "review_id": r["review_id"],
            "work_id": r["work_id"],
            "content": r["content"],
            "created_at": iso(r["created_at"]),
            "updated_at": iso(r["updated_at"]),
            "title": r["title"],
            "release_year": r["release_year"],
            "creator": r["creator"],
            "cover_url": r["cover_url"],
            "rating_avg": float(r["rating_avg"]),
            "rating_count": r["rating_count"],
            "like_count": r["like_count"],
            "user_score": r["user_score"],
        } for r in reviews],
        "lists": [{
            "list_id": l["list_id"],
            "title": l["title"],
            "description": l["description"],
            "created_at": iso(l["created_at"]),
            "updated_at": iso(l["updated_at"]),
            "item_count": l["item_count"],
        } for l in lists],
    })
