# coding=utf-8
"""执行 schema.sql 并导入 data/works_clean.json。"""

import argparse
import os
import sys

import psycopg2
from dotenv import load_dotenv

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
load_dotenv(os.path.join(PROJECT_ROOT, ".env"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from import_data import check_consistency, import_clean_data  # noqa: E402

DEFAULT_DB = os.environ.get(
    "DATABASE_URL", "postgresql://postgres:postgres@127.0.0.1:5432/douban_db"
)
SCHEMA_PATH = os.path.join(PROJECT_ROOT, "database", "schema.sql")
DEFAULT_DATA = os.path.join(PROJECT_ROOT, "data", "works_clean.json")


def main():
    parser = argparse.ArgumentParser(description="初始化 PostgreSQL 表结构并导入示例数据")
    parser.add_argument("--database-url", default=DEFAULT_DB)
    parser.add_argument("--data", default=DEFAULT_DATA)
    parser.add_argument("--schema-only", action="store_true", help="只建表，不导入数据")
    parser.add_argument("--skip-schema", action="store_true", help="只导数据，不重建表")
    args = parser.parse_args()

    conn = psycopg2.connect(args.database_url)
    try:
        conn.autocommit = False
        if not args.skip_schema:
            with conn.cursor() as cur:
                with open(SCHEMA_PATH, "r", encoding="utf-8") as f:
                    cur.execute(f.read())
            conn.commit()
            print("表结构、索引、触发器和视图创建完成。")
        if not args.schema_only:
            stats = import_clean_data(conn, args.data)
            bad = check_consistency(conn)
            print("示例数据导入完成：", stats)
            print("评分统计一致性检查：", "通过" if bad == 0 else f"发现 {bad} 条不一致")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
