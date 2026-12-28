# coding=utf-8
import re

import psycopg2
from flask import Blueprint, current_app, jsonify, session
from werkzeug.security import check_password_hash, generate_password_hash

from ..auth import current_user, error, get_json, serialize_user
from ..db import db_cursor, fetch_one

bp = Blueprint("auth", __name__, url_prefix="/api/auth")

USERNAME_RE = re.compile(r"^[A-Za-z0-9_]{3,20}$")


@bp.post("/register")
def register():
    data = get_json()
    username = str(data.get("username", "")).strip()
    password = str(data.get("password", ""))
    nickname = str(data.get("nickname", "")).strip()

    if not USERNAME_RE.match(username):
        return error("用户名需为 3~20 位字母、数字或下划线")
    if not (6 <= len(password) <= 64):
        return error("密码长度需为 6~64 位")
    if not (1 <= len(nickname) <= 30):
        return error("昵称长度需为 1~30 个字符")

    password_hash = generate_password_hash(password)
    try:
        row = fetch_one(
            """
            INSERT INTO users (username, password_hash, nickname)
            VALUES (%s, %s, %s)
            RETURNING user_id, username, nickname, created_at
            """,
            (username, password_hash, nickname),
        )
    except psycopg2.errors.UniqueViolation:
        return error("用户名已被注册", 409)

    user = serialize_user(row)
    session.clear()
    session["user_id"] = user["user_id"]
    return jsonify({"user": user}), 201


@bp.post("/login")
def login():
    data = get_json()
    username = str(data.get("username", "")).strip()
    password = str(data.get("password", ""))
    if not username or not password:
        return error("请输入用户名和密码")

    row = fetch_one(
        "SELECT user_id, username, nickname, password_hash, created_at FROM users WHERE username = %s",
        (username,),
    )
    if not row or not check_password_hash(row["password_hash"], password):
        return error("用户名或密码错误", 401)

    session.clear()
    session["user_id"] = row["user_id"]
    return jsonify({"user": serialize_user(row)})


@bp.post("/logout")
def logout():
    session.clear()
    return jsonify({"message": "已退出登录"})


@bp.get("/me")
def me():
    user = current_user()
    if not user:
        return error("请先登录", 401)
    return jsonify({"user": user})
