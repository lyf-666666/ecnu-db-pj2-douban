# coding=utf-8
import psycopg2
from flask import Flask, jsonify, render_template, request

from .config import Config
from .db import fetch_one
from .routes.auth import bp as auth_bp
from .routes.lists import bp as lists_bp
from .routes.reviews import bp as reviews_bp
from .routes.social import bp as social_bp
from .routes.works import bp as works_bp


def create_app(test_config=None):
    app = Flask(__name__, static_folder="static", template_folder="templates")
    app.config.from_object(Config)
    if test_config:
        app.config.update(test_config)
    app.json.ensure_ascii = False

    app.register_blueprint(auth_bp)
    app.register_blueprint(works_bp)
    app.register_blueprint(reviews_bp)
    app.register_blueprint(lists_bp)
    app.register_blueprint(social_bp)

    @app.get("/")
    def index():
        return render_template("index.html")

    @app.get("/api/health")
    def health():
        row = fetch_one("SELECT 1 AS ok")
        return jsonify({"status": "ok", "database": bool(row and row["ok"] == 1)})

    @app.errorhandler(404)
    def not_found(_err):
        if request.path.startswith("/api/"):
            return jsonify({"error": "接口不存在"}), 404
        return "Not Found", 404

    @app.errorhandler(405)
    def method_not_allowed(_err):
        if request.path.startswith("/api/"):
            return jsonify({"error": "请求方法不允许"}), 405
        return "Method Not Allowed", 405

    @app.errorhandler(psycopg2.OperationalError)
    def db_error(_err):
        return jsonify({"error": "数据库连接失败，请检查 PostgreSQL 是否启动及 .env 配置"}), 503

    return app
