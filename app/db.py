# coding=utf-8
from contextlib import contextmanager

import psycopg2
from flask import current_app
from psycopg2.extras import RealDictCursor


@contextmanager
def db_cursor(commit=True):
    """获取一个 RealDictCursor 游标，正常退出时提交，异常时回滚并关闭连接。"""
    conn = psycopg2.connect(current_app.config["DATABASE_URL"])
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            yield cur
        if commit:
            conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def fetch_all(sql, params=None):
    with db_cursor(commit=False) as cur:
        cur.execute(sql, params or ())
        return [dict(row) for row in cur.fetchall()]


def fetch_one(sql, params=None):
    # fetch_one 既用于查询也用于 INSERT/UPDATE/DELETE ... RETURNING，因此默认提交事务
    with db_cursor() as cur:
        cur.execute(sql, params or ())
        row = cur.fetchone()
        return dict(row) if row else None


def execute(sql, params=None):
    with db_cursor() as cur:
        cur.execute(sql, params or ())
        return cur.rowcount


def execute_returning(sql, params=None):
    with db_cursor() as cur:
        cur.execute(sql, params or ())
        row = cur.fetchone()
        return dict(row) if row else None
