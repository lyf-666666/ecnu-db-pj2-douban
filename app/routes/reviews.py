# coding=utf-8
import psycopg2
from flask import Blueprint, jsonify

from ..auth import current_user, error, get_json, iso, login_required
from ..db import fetch_one

bp = Blueprint("reviews", __name__, url_prefix="/api")


def parse_content(data):
    content = data.get("content")
    if not isinstance(content, str):
        return None
    content = content.strip()
    if not (1 <= len(content) <= 500):
        return None
    return content


def review_like_count(review_id):
    row = fetch_one(
        "SELECT COUNT(*)::INTEGER AS like_count FROM review_likes WHERE review_id = %s",
        (review_id,),
    )
    return row["like_count"] if row else 0


def get_review_or_error(review_id):
    row = fetch_one("SELECT review_id, user_id, work_id, content FROM reviews WHERE review_id = %s", (review_id,))
    return row


@bp.post("/works/<int:work_id>/reviews")
@login_required
def create_review(work_id):
    data = get_json()
    content = parse_content(data)
    if content is None:
        return error("短评内容不能为空，且长度不能超过 500 个字符")
    user = current_user()
    try:
        row = fetch_one(
            """
            INSERT INTO reviews (user_id, work_id, content)
            VALUES (%s, %s, %s)
            RETURNING review_id, user_id, work_id, content, created_at, updated_at
            """,
            (user["user_id"], work_id, content),
        )
    except psycopg2.errors.UniqueViolation:
        return error("你已经评论过该作品，请修改原短评", 409)
    except psycopg2.errors.ForeignKeyViolation:
        return error("作品不存在", 404)
    return jsonify({
        "review": {
            "review_id": row["review_id"],
            "work_id": row["work_id"],
            "user_id": row["user_id"],
            "username": user["username"],
            "nickname": user["nickname"],
            "content": row["content"],
            "created_at": iso(row["created_at"]),
            "updated_at": iso(row["updated_at"]),
            "like_count": 0,
            "liked_by_me": False,
            "is_mine": True,
        }
    }), 201


@bp.put("/reviews/<int:review_id>")
@login_required
def update_review(review_id):
    data = get_json()
    content = parse_content(data)
    if content is None:
        return error("短评内容不能为空，且长度不能超过 500 个字符")
    user = current_user()
    existing = get_review_or_error(review_id)
    if not existing:
        return error("短评不存在", 404)
    if existing["user_id"] != user["user_id"]:
        return error("只能修改自己的短评", 403)
    row = fetch_one(
        """
        UPDATE reviews SET content = %s
        WHERE review_id = %s AND user_id = %s
        RETURNING review_id, work_id, user_id, content, created_at, updated_at
        """,
        (content, review_id, user["user_id"]),
    )
    return jsonify({
        "review": {
            "review_id": row["review_id"],
            "work_id": row["work_id"],
            "user_id": row["user_id"],
            "content": row["content"],
            "created_at": iso(row["created_at"]),
            "updated_at": iso(row["updated_at"]),
        }
    })


@bp.delete("/reviews/<int:review_id>")
@login_required
def delete_review(review_id):
    user = current_user()
    existing = get_review_or_error(review_id)
    if not existing:
        return error("短评不存在", 404)
    if existing["user_id"] != user["user_id"]:
        return error("只能删除自己的短评", 403)
    fetch_one("DELETE FROM reviews WHERE review_id = %s RETURNING review_id", (review_id,))
    return jsonify({"message": "短评已删除", "review_id": review_id})


@bp.post("/reviews/<int:review_id>/like")
@login_required
def like_review(review_id):
    user = current_user()
    try:
        row = fetch_one(
            """
            INSERT INTO review_likes (review_id, user_id)
            VALUES (%s, %s)
            RETURNING review_id, user_id, created_at
            """,
            (review_id, user["user_id"]),
        )
    except psycopg2.errors.UniqueViolation:
        return error("你已经给这条短评点过赞了", 409)
    except psycopg2.errors.ForeignKeyViolation:
        return error("短评不存在", 404)
    return jsonify({
        "review_id": row["review_id"],
        "user_id": row["user_id"],
        "like_count": review_like_count(review_id),
        "liked_by_me": True,
    }), 201


@bp.delete("/reviews/<int:review_id>/like")
@login_required
def unlike_review(review_id):
    user = current_user()
    row = fetch_one(
        "DELETE FROM review_likes WHERE review_id = %s AND user_id = %s RETURNING review_id",
        (review_id, user["user_id"]),
    )
    if not row:
        return error("你还没有给这条短评点赞，或短评不存在", 404)
    return jsonify({
        "review_id": review_id,
        "like_count": review_like_count(review_id),
        "liked_by_me": False,
    })
