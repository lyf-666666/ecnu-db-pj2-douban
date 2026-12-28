# coding=utf-8
import os
import sys
import uuid
from urllib.parse import urlparse

import psycopg2
import pytest

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJECT_ROOT)
sys.path.insert(0, os.path.join(PROJECT_ROOT, "scripts"))

from app import create_app  # noqa: E402
from import_data import import_clean_data  # noqa: E402

TEST_DB_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql://postgres:postgres@127.0.0.1:5432/douban_test",
)
SCHEMA_PATH = os.path.join(PROJECT_ROOT, "database", "schema.sql")
DATA_PATH = os.path.join(PROJECT_ROOT, "data", "works_clean.json")


def _ensure_database(url):
    parsed = urlparse(url)
    dbname = parsed.path.lstrip("/")
    admin_url = url.rsplit("/", 1)[0] + "/postgres"
    conn = psycopg2.connect(admin_url)
    conn.autocommit = True
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT 1 FROM pg_database WHERE datname = %s", (dbname,))
            if not cur.fetchone():
                cur.execute(f'CREATE DATABASE "{dbname}"')
    finally:
        conn.close()


@pytest.fixture(scope="session")
def database():
    _ensure_database(TEST_DB_URL)
    conn = psycopg2.connect(TEST_DB_URL)
    try:
        with conn.cursor() as cur:
            with open(SCHEMA_PATH, "r", encoding="utf-8") as f:
                cur.execute(f.read())
        conn.commit()
        import_clean_data(conn, DATA_PATH)
    finally:
        conn.close()
    return TEST_DB_URL


@pytest.fixture(scope="session")
def app(database):
    return create_app({
        "TESTING": True,
        "DATABASE_URL": database,
        "SECRET_KEY": "test-secret-key",
    })


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def make_client(app):
    return lambda: app.test_client()


def unique_name(prefix="user"):
    return f"{prefix}_{uuid.uuid4().hex[:8]}"


def register_user(client, prefix="u", nickname=None):
    username = unique_name(prefix)
    resp = client.post("/api/auth/register", json={
        "username": username,
        "password": "test123456",
        "nickname": nickname or f"用户{username[-4:]}",
    })
    assert resp.status_code == 201, resp.get_json()
    return resp.get_json()["user"], username
