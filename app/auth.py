# coding=utf-8
from functools import wraps

from flask import g, jsonify, request, session

from .db import fetch_one


def serialize_user(row):
    if not row:
        return None
    return {
        "user_id": row["user_id"],
        "username": row["username"],
        "nickname": row["nickname"],
        "created_at": row["created_at"].isoformat() if row.get("created_at") else None,
    }


def current_user():
    """返回当前登录用户（dict），未登录或用户已被删除时返回 None。"""
    if "current_user" in g:
        return g.current_user
    uid = session.get("user_id")
    user = None
    if uid:
        row = fetch_one(
            "SELECT user_id, username, nickname, created_at FROM users WHERE user_id = %s",
            (uid,),
        )
        if row:
            user = serialize_user(row)
        else:
            session.clear()
    g.current_user = user
    return user


def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if current_user() is None:
            return jsonify({"error": "请先登录"}), 401
        return fn(*args, **kwargs)

    return wrapper


def get_json():
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


def error(message, status=400):
    return jsonify({"error": message}), status


def iso(value):
    return value.isoformat() if value is not None and hasattr(value, "isoformat") else value


def to_float(value):
    return float(value) if value is not None else None
