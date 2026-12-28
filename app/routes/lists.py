# coding=utf-8
import psycopg2
from flask import Blueprint, jsonify, request

from ..auth import current_user, error, get_json, iso, login_required
from ..db import fetch_all, fetch_one

bp = Blueprint("lists", __name__, url_prefix="/api/lists")


def serialize_list(row):
    return {
        "list_id": row["list_id"],
        "user_id": row["user_id"],
        "username": row.get("username"),
        "nickname": row.get("nickname"),
        "title": row["title"],
        "description": row.get("description", ""),
        "item_count": int(row.get("item_count") or 0),
        "created_at": iso(row.get("created_at")),
        "updated_at": iso(row.get("updated_at")),
    }


def check_owner(list_id):
    row = fetch_one("SELECT list_id, user_id FROM lists WHERE list_id = %s", (list_id,))
    if not row:
        return None, (error("片单不存在", 404))
    user = current_user()
    if row["user_id"] != user["user_id"]:
        return None, (error("只能操作自己创建的片单", 403))
    return row, None


@bp.get("")
def list_lists():
    user_id_raw = request.args.get("user_id", "").strip()
    params = {}
    where = ""
    if user_id_raw:
        try:
            params["user_id"] = int(user_id_raw)
        except ValueError:
            return error("user_id 必须是整数")
        where = "WHERE l.user_id = %(user_id)s"
    rows = fetch_all(
        f"""
        SELECT l.list_id, l.user_id, u.username, u.nickname, l.title, l.description,
               l.created_at, l.updated_at, COUNT(li.work_id)::INTEGER AS item_count
        FROM lists l
        JOIN users u ON u.user_id = l.user_id
        LEFT JOIN list_items li ON li.list_id = l.list_id
        {where}
        GROUP BY l.list_id, u.user_id
        ORDER BY l.created_at DESC, l.list_id DESC
        """,
        params,
    )
    return jsonify({"items": [serialize_list(r) for r in rows]})


@bp.post("")
@login_required
def create_list():
    data = get_json()
    title = data.get("title")
    description = data.get("description", "")
    if not isinstance(title, str) or not (1 <= len(title.strip()) <= 100):
        return error("片单名称不能为空，且不超过 100 个字符")
    if not isinstance(description, str) or len(description) > 1000:
        return error("片单简介不超过 1000 个字符")
    user = current_user()
    row = fetch_one(
        """
        INSERT INTO lists (user_id, title, description)
        VALUES (%s, %s, %s)
        RETURNING list_id, user_id, title, description, created_at, updated_at
        """,
        (user["user_id"], title.strip(), description.strip()),
    )
    result = serialize_list(row)
    result["username"] = user["username"]
    result["nickname"] = user["nickname"]
    result["item_count"] = 0
    return jsonify({"list": result}), 201


@bp.get("/<int:list_id>")
def list_detail(list_id):
    row = fetch_one(
        """
        SELECT l.list_id, l.user_id, u.username, u.nickname, l.title, l.description,
               l.created_at, l.updated_at, COUNT(li.work_id)::INTEGER AS item_count
        FROM lists l
        JOIN users u ON u.user_id = l.user_id
        LEFT JOIN list_items li ON li.list_id = l.list_id
        WHERE l.list_id = %s
        GROUP BY l.list_id, u.user_id
        """,
        (list_id,),
    )
    if not row:
        return error("片单不存在", 404)
    items = fetch_all(
        """
        SELECT li.work_id, li.note, li.added_at,
               w.title, w.release_year, w.creator, w.cover_url,
               w.rating_avg, w.rating_count,
               COALESCE(
                   (SELECT ARRAY_AGG(t.name ORDER BY t.name)
                    FROM work_tags wt JOIN tags t ON t.tag_id = wt.tag_id
                    WHERE wt.work_id = w.work_id),
                   ARRAY[]::VARCHAR[]
               ) AS tags
        FROM list_items li
        JOIN works w ON w.work_id = li.work_id
        WHERE li.list_id = %s
        ORDER BY li.added_at ASC, w.work_id ASC
        """,
        (list_id,),
    )
    return jsonify({
        "list": serialize_list(row),
        "items": [{
            "work_id": it["work_id"],
            "title": it["title"],
            "release_year": it["release_year"],
            "creator": it["creator"],
            "cover_url": it["cover_url"],
            "rating_avg": float(it["rating_avg"]),
            "rating_count": it["rating_count"],
            "tags": list(it["tags"] or []),
            "note": it["note"],
            "added_at": iso(it["added_at"]),
        } for it in items],
    })


@bp.put("/<int:list_id>")
@login_required
def update_list(list_id):
    data = get_json()
    record, err = check_owner(list_id)
    if err:
        return err
    existing = fetch_one("SELECT title, description FROM lists WHERE list_id = %s", (list_id,))
    title = data.get("title", existing["title"])
    description = data.get("description", existing["description"])
    if not isinstance(title, str) or not (1 <= len(title.strip()) <= 100):
        return error("片单名称不能为空，且不超过 100 个字符")
    if not isinstance(description, str) or len(description) > 1000:
        return error("片单简介不超过 1000 个字符")
    row = fetch_one(
        """
        UPDATE lists SET title = %s, description = %s
        WHERE list_id = %s
        RETURNING list_id, user_id, title, description, created_at, updated_at
        """,
        (title.strip(), description.strip(), list_id),
    )
    row = fetch_one(
        """
        SELECT l.list_id, l.user_id, u.username, u.nickname, l.title, l.description,
               l.created_at, l.updated_at, COUNT(li.work_id)::INTEGER AS item_count
        FROM lists l
        JOIN users u ON u.user_id = l.user_id
        LEFT JOIN list_items li ON li.list_id = l.list_id
        WHERE l.list_id = %s
        GROUP BY l.list_id, u.user_id
        """,
        (list_id,),
    )
    return jsonify({"list": serialize_list(row)})


@bp.delete("/<int:list_id>")
@login_required
def delete_list(list_id):
    _, err = check_owner(list_id)
    if err:
        return err
    fetch_one("DELETE FROM lists WHERE list_id = %s RETURNING list_id", (list_id,))
    return jsonify({"message": "片单已删除", "list_id": list_id})


@bp.post("/<int:list_id>/items")
@login_required
def add_list_item(list_id):
    _, err = check_owner(list_id)
    if err:
        return err
    data = get_json()
    try:
        work_id = int(data.get("work_id"))
    except (TypeError, ValueError):
        return error("work_id 必须是整数")
    note = data.get("note", "")
    if not isinstance(note, str) or len(note) > 300:
        return error("推荐语不超过 300 个字符")
    try:
        row = fetch_one(
            """
            INSERT INTO list_items (list_id, work_id, note)
            VALUES (%s, %s, %s)
            RETURNING list_id, work_id, note, added_at
            """,
            (list_id, work_id, note.strip()),
        )
    except psycopg2.errors.UniqueViolation:
        return error("该作品已经在这个片单里了", 409)
    except psycopg2.errors.ForeignKeyViolation:
        return error("作品不存在", 404)
    return jsonify({"item": {
        "list_id": row["list_id"],
        "work_id": row["work_id"],
        "note": row["note"],
        "added_at": iso(row["added_at"]),
    }}), 201


@bp.delete("/<int:list_id>/items/<int:work_id>")
@login_required
def remove_list_item(list_id, work_id):
    _, err = check_owner(list_id)
    if err:
        return err
    row = fetch_one(
        "DELETE FROM list_items WHERE list_id = %s AND work_id = %s RETURNING work_id",
        (list_id, work_id),
    )
    if not row:
        return error("该作品不在这个片单里", 404)
    return jsonify({"message": "已从片单移除作品", "list_id": list_id, "work_id": work_id})
