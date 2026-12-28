# coding=utf-8
import uuid

import psycopg2
import pytest

from conftest import TEST_DB_URL, register_user, unique_name


def get_work_id(client, title="肖申克的救赎"):
    data = client.get("/api/works?q=" + title).get_json()
    assert data["total"] >= 1
    return data["items"][0]["work_id"]


# ------------------------------------------------------------
# 1. 示例数据与作品浏览
# ------------------------------------------------------------
def test_01_health_and_seed_data(client):
    resp = client.get("/api/health")
    assert resp.status_code == 200
    assert resp.get_json() == {"status": "ok", "database": True}

    works = client.get("/api/works?limit=100").get_json()
    assert works["total"] == 12
    assert len(works["items"]) == 12
    sample = works["items"][0]
    for key in ("work_id", "title", "release_year", "creator", "rating_avg",
                "rating_count", "tags", "summary"):
        assert key in sample
    assert all(w["rating_count"] == 6 for w in works["items"])
    assert all(len(w["tags"]) >= 1 for w in works["items"])

    tags = client.get("/api/tags").get_json()["items"]
    tag_map = {t["name"]: t["work_count"] for t in tags}
    assert tag_map["剧情"] == 12
    assert tag_map["科幻"] == 3


def test_02_work_detail_and_ranking(client):
    wid = get_work_id(client)
    resp = client.get(f"/api/works/{wid}")
    assert resp.status_code == 200
    data = resp.get_json()
    work = data["work"]
    assert work["title"] == "肖申克的救赎"
    assert work["rating_count"] == 6
    assert abs(work["rating_avg"] - 4.83) < 1e-9
    assert "剧情" in work["tags"] and "犯罪" in work["tags"]
    assert sum(work["star_distribution"].values()) == work["rating_count"]
    assert len(data["reviews"]) == 6
    assert data["viewer"] == {"rating": None, "review": None, "status": None}
    rv = data["reviews"][0]
    for key in ("review_id", "username", "nickname", "content", "like_count",
                "liked_by_me", "is_mine", "user_score"):
        assert key in rv

    ranking = client.get("/api/rankings?limit=20").get_json()["items"]
    assert len(ranking) == 12
    assert [x["rank"] for x in ranking] == list(range(1, 13))
    for a, b in zip(ranking, ranking[1:]):
        assert (a["rating_avg"], a["rating_count"]) >= (b["rating_avg"], b["rating_count"])

    assert client.get("/api/works/999999").status_code == 404


def test_03_search_and_tag_filter(client):
    data = client.get("/api/works?q=肖申克").get_json()
    assert data["total"] == 1
    assert data["items"][0]["title"] == "肖申克的救赎"

    data = client.get("/api/works?q=shawshank").get_json()
    assert data["total"] == 1

    data = client.get("/api/works?tag=科幻").get_json()
    assert data["total"] == 3
    assert all("科幻" in w["tags"] for w in data["items"])

    data = client.get("/api/works?tag=科幻&q=星际").get_json()
    assert data["total"] == 1
    assert data["items"][0]["title"] == "星际穿越"

    assert client.get("/api/works?q=不存在的作品").get_json()["total"] == 0
    assert client.get("/api/works?limit=abc").status_code == 400


# ------------------------------------------------------------
# 2. 用户注册、登录与权限
# ------------------------------------------------------------
def test_04_auth_register_login_logout(app):
    client = app.test_client()
    assert client.get("/api/auth/me").status_code == 401

    username = unique_name("auth")
    assert client.post("/api/auth/register", json={
        "username": "ab", "password": "123456", "nickname": "短用户名"
    }).status_code == 400
    assert client.post("/api/auth/register", json={
        "username": username, "password": "123", "nickname": "短密码"
    }).status_code == 400

    resp = client.post("/api/auth/register", json={
        "username": username, "password": "test123456", "nickname": "测试昵称"
    })
    assert resp.status_code == 201
    user = resp.get_json()["user"]
    assert client.get("/api/auth/me").get_json()["user"]["username"] == username

    assert client.post("/api/auth/register", json={
        "username": username, "password": "test123456", "nickname": "重复"
    }).status_code == 409

    assert client.post("/api/auth/logout").status_code == 200
    assert client.get("/api/auth/me").status_code == 401
    assert client.post("/api/auth/login", json={
        "username": username, "password": "wrongpass"
    }).status_code == 401
    assert client.post("/api/auth/login", json={
        "username": username, "password": "test123456"
    }).status_code == 200
    me = client.get("/api/auth/me").get_json()["user"]
    assert me["user_id"] == user["user_id"]
    assert "password_hash" not in me and "password" not in me

    conn = psycopg2.connect(TEST_DB_URL)
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT password_hash FROM users WHERE username = %s", (username,))
            password_hash = cur.fetchone()[0]
        assert password_hash != "test123456"
        assert password_hash.startswith(("scrypt:", "pbkdf2:"))
    finally:
        conn.close()


def test_05_auth_required_endpoints(client):
    assert client.post("/api/works/1/rating", json={"score": 5}).status_code == 401
    assert client.put("/api/works/1/status", json={"status": "done"}).status_code == 401
    assert client.post("/api/works/1/reviews", json={"content": "abc"}).status_code == 401
    assert client.post("/api/reviews/1/like").status_code == 401
    assert client.post("/api/lists", json={"title": "x"}).status_code == 401
    assert client.post("/api/users/1/follow").status_code == 401
    assert client.get("/api/feed").status_code == 401
    assert client.get("/api/me/records").status_code == 401


# ------------------------------------------------------------
# 3. 评分 CRUD、约束与统计同步
# ------------------------------------------------------------
def test_06_rating_crud_and_stats(client, database):
    wid = get_work_id(client)
    before = client.get(f"/api/works/{wid}").get_json()["work"]
    old_avg, old_count, old_stars = before["rating_avg"], before["rating_count"], before["star_distribution"]
    old_sum = round(old_avg * old_count)

    register_user(client, "rater")
    for bad in (0, 6, 2.5, "abc", None, True):
        assert client.post(f"/api/works/{wid}/rating", json={"score": bad}).status_code == 400

    resp = client.post(f"/api/works/{wid}/rating", json={"score": 5})
    assert resp.status_code == 201
    body = resp.get_json()
    assert body["rating"]["score"] == 5
    assert body["rating_count"] == old_count + 1
    assert body["rating_avg"] == round((old_sum + 5) / (old_count + 1) + 1e-12, 2)

    detail = client.get(f"/api/works/{wid}").get_json()
    assert detail["work"]["rating_count"] == old_count + 1
    assert detail["work"]["star_distribution"]["5"] == old_stars["5"] + 1
    assert detail["viewer"]["rating"]["score"] == 5

    # 重复打分被唯一约束拦截
    dup = client.post(f"/api/works/{wid}/rating", json={"score": 4})
    assert dup.status_code == 409
    assert "重复" in dup.get_json()["error"]

    # 修改评分：统计同步变化
    resp = client.put(f"/api/works/{wid}/rating", json={"score": 2})
    assert resp.status_code == 200
    assert resp.get_json()["rating"]["score"] == 2
    detail = client.get(f"/api/works/{wid}").get_json()
    assert detail["work"]["star_distribution"]["5"] == old_stars["5"]
    assert detail["work"]["star_distribution"]["2"] == old_stars["2"] + 1
    assert detail["work"]["rating_count"] == old_count + 1
    assert detail["work"]["rating_avg"] == round((old_sum + 2) / (old_count + 1) + 1e-12, 2)

    # 删除评分：统计恢复原值
    resp = client.delete(f"/api/works/{wid}/rating")
    assert resp.status_code == 200
    assert resp.get_json()["rating_count"] == old_count
    assert resp.get_json()["rating_avg"] == old_avg
    after = client.get(f"/api/works/{wid}").get_json()["work"]
    assert after["rating_avg"] == old_avg
    assert after["rating_count"] == old_count
    assert after["star_distribution"] == old_stars
    assert client.delete(f"/api/works/{wid}/rating").status_code == 404
    assert client.put(f"/api/works/{wid}/rating", json={"score": 3}).status_code == 404


def test_07_rating_stats_trigger_consistency(client, database):
    conn = psycopg2.connect(database)
    try:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT COUNT(*) FROM works w
                JOIN v_work_star_stats s ON s.work_id = w.work_id
                WHERE w.rating_avg <> s.calc_avg OR w.rating_count <> s.calc_count
            """)
            assert cur.fetchone()[0] == 0
    finally:
        conn.close()


# ------------------------------------------------------------
# 4. 短评 CRUD、权限与点赞
# ------------------------------------------------------------
def test_08_review_crud_and_ownership(app, client):
    wid = get_work_id(client)
    owner, _ = register_user(client, "rv")
    assert client.post(f"/api/works/{wid}/reviews", json={"content": "   "}).status_code == 400
    assert client.post(f"/api/works/{wid}/reviews", json={"content": "x" * 501}).status_code == 400

    resp = client.post(f"/api/works/{wid}/reviews", json={"content": "第一次看很震撼，值得反复回味。"})
    assert resp.status_code == 201
    review = resp.get_json()["review"]
    rid = review["review_id"]
    assert review["content"] == "第一次看很震撼，值得反复回味。"
    assert review["like_count"] == 0 and review["is_mine"] is True

    dup = client.post(f"/api/works/{wid}/reviews", json={"content": "再评一次"})
    assert dup.status_code == 409

    detail = client.get(f"/api/works/{wid}").get_json()
    mine = [r for r in detail["reviews"] if r["review_id"] == rid]
    assert len(mine) == 1 and mine[0]["nickname"] == owner["nickname"]

    # 另一个用户不能修改或删除别人的短评
    other = app.test_client()
    register_user(other, "other")
    assert other.put(f"/api/reviews/{rid}", json={"content": "改别人的"}).status_code == 403
    assert other.delete(f"/api/reviews/{rid}").status_code == 403

    # 作者修改短评
    resp = client.put(f"/api/reviews/{rid}", json={"content": "修改后的短评内容"})
    assert resp.status_code == 200
    assert resp.get_json()["review"]["content"] == "修改后的短评内容"

    # 作者删除短评
    assert client.delete(f"/api/reviews/{rid}").status_code == 200
    detail = client.get(f"/api/works/{wid}").get_json()
    assert all(r["review_id"] != rid for r in detail["reviews"])
    assert client.delete(f"/api/reviews/{rid}").status_code == 404


def test_09_review_likes_constraints(app, client):
    wid = get_work_id(client)
    author, _ = register_user(client, "author")
    rid = client.post(f"/api/works/{wid}/reviews", json={"content": "作者写的短评"}).get_json()["review"]["review_id"]

    liker1 = app.test_client()
    register_user(liker1, "liker1")
    liker2 = app.test_client()
    register_user(liker2, "liker2")

    resp = liker1.post(f"/api/reviews/{rid}/like")
    assert resp.status_code == 201
    assert resp.get_json()["like_count"] == 1
    assert liker1.post(f"/api/reviews/{rid}/like").status_code == 409

    resp = liker2.post(f"/api/reviews/{rid}/like")
    assert resp.status_code == 201
    assert resp.get_json()["like_count"] == 2

    detail = liker1.get(f"/api/works/{wid}").get_json()
    target = next(r for r in detail["reviews"] if r["review_id"] == rid)
    assert target["like_count"] == 2
    assert target["liked_by_me"] is True
    assert target["is_mine"] is False

    resp = liker1.delete(f"/api/reviews/{rid}/like")
    assert resp.status_code == 200
    assert resp.get_json()["like_count"] == 1
    assert liker1.delete(f"/api/reviews/{rid}/like").status_code == 404
    assert liker1.post("/api/reviews/999999/like").status_code == 404


# ------------------------------------------------------------
# 5. 状态标记、个人记录与片单
# ------------------------------------------------------------
def test_10_work_status_and_records(client):
    wid = get_work_id(client)
    user, _ = register_user(client, "mark")
    assert client.put(f"/api/works/{wid}/status", json={"status": "bad"}).status_code == 400
    assert client.put(f"/api/works/{wid}/status", json={"status": "want"}).status_code == 200
    assert client.put(f"/api/works/{wid}/status", json={"status": "doing"}).status_code == 200
    resp = client.put(f"/api/works/{wid}/status", json={"status": "done"})
    assert resp.status_code == 200 and resp.get_json()["status"] == "done"

    detail = client.get(f"/api/works/{wid}").get_json()
    assert detail["viewer"]["status"]["status"] == "done"
    records = client.get("/api/me/records").get_json()
    assert records["user"]["username"] == user["username"]
    assert len(records["marks"]) == 1
    assert records["marks"][0]["status"] == "done"

    assert client.delete(f"/api/works/{wid}/status").status_code == 200
    assert client.delete(f"/api/works/{wid}/status").status_code == 404
    assert client.get("/api/me/records").get_json()["marks"] == []


def test_11_lists_crud_and_permissions(app, client):
    wid1 = get_work_id(client, "肖申克")
    wid2 = get_work_id(client, "霸王别姬")
    register_user(client, "listowner")

    assert client.post("/api/lists", json={"title": "   "}).status_code == 400
    resp = client.post("/api/lists", json={"title": "我心中的经典", "description": "测试片单"})
    assert resp.status_code == 201
    lid = resp.get_json()["list"]["list_id"]

    other = app.test_client()
    register_user(other, "listother")
    assert other.post(f"/api/lists/{lid}/items", json={"work_id": wid1}).status_code == 403
    assert other.delete(f"/api/lists/{lid}").status_code == 403

    resp = client.post(f"/api/lists/{lid}/items", json={"work_id": wid1, "note": "必看"})
    assert resp.status_code == 201
    assert client.post(f"/api/lists/{lid}/items", json={"work_id": wid1, "note": "重复"}).status_code == 409
    assert client.post(f"/api/lists/{lid}/items", json={"work_id": 999999}).status_code == 404
    assert client.post(f"/api/lists/{lid}/items", json={"work_id": wid2, "note": "也很好"}).status_code == 201

    detail = other.get(f"/api/lists/{lid}").get_json()
    assert detail["list"]["title"] == "我心中的经典"
    assert detail["list"]["item_count"] == 2
    assert [i["work_id"] for i in detail["items"]] == [wid1, wid2]
    assert detail["items"][0]["note"] == "必看"

    assert client.put(f"/api/lists/{lid}", json={"title": "改名后的片单"}).status_code == 200
    assert client.delete(f"/api/lists/{lid}/items/{wid1}").status_code == 200
    assert client.delete(f"/api/lists/{lid}/items/{wid1}").status_code == 404
    assert other.get(f"/api/lists/{lid}").get_json()["list"]["item_count"] == 1

    assert other.delete(f"/api/lists/{lid}").status_code == 403
    assert client.delete(f"/api/lists/{lid}").status_code == 200
    assert other.get(f"/api/lists/{lid}").status_code == 404


# ------------------------------------------------------------
# 6. 关注、粉丝与动态
# ------------------------------------------------------------
def test_12_follow_and_feed(app, client):
    a, _ = register_user(client, "follower")
    b = app.test_client()
    user_b, _ = register_user(b, "followee")
    c = app.test_client()
    register_user(c, "stranger")

    assert client.post(f"/api/users/{user_b['user_id']}/follow").status_code == 201
    assert client.post(f"/api/users/{user_b['user_id']}/follow").status_code == 409
    me = client.get("/api/auth/me").get_json()["user"]
    assert client.post(f"/api/users/{me['user_id']}/follow").status_code == 400
    assert client.post("/api/users/999999/follow").status_code == 404

    following = client.get(f"/api/users/{me['user_id']}/following").get_json()["items"]
    assert [x["user_id"] for x in following] == [user_b["user_id"]]
    followers = b.get(f"/api/users/{user_b['user_id']}/followers").get_json()["items"]
    assert any(x["user_id"] == me["user_id"] for x in followers)

    wid = get_work_id(client, "星际穿越")
    b.post(f"/api/works/{wid}/rating", json={"score": 5})
    b.post(f"/api/works/{wid}/reviews", json={"content": "b 的新短评"})
    feed = client.get("/api/feed?limit=20").get_json()["items"]
    assert len(feed) == 2
    types = {item["activity_type"] for item in feed}
    assert types == {"rating", "review"}
    assert all(item["user_id"] == user_b["user_id"] for item in feed)
    assert all(item["work_id"] == wid for item in feed)

    assert c.get("/api/feed").get_json()["items"] == []
    assert client.delete(f"/api/users/{user_b['user_id']}/follow").status_code == 200
    assert client.delete(f"/api/users/{user_b['user_id']}/follow").status_code == 404
    assert client.get("/api/feed").get_json()["items"] == []


def test_13_database_constraints_direct_sql(client, database):
    wid = get_work_id(client)
    conn = psycopg2.connect(database)
    conn.autocommit = False
    try:
        with conn.cursor() as cur:
            # 需要一个尚未给该作品打分的用户
            cur.execute("SELECT user_id FROM users WHERE username = 'demo1'")
            demo1 = cur.fetchone()[0]
            cur.execute("SELECT user_id FROM users WHERE username = 'demo2'")
            demo2 = cur.fetchone()[0]

            with pytest.raises(psycopg2.errors.ForeignKeyViolation):
                cur.execute("INSERT INTO ratings (user_id, work_id, score) VALUES (%s, 999999, 5)", (demo1,))
            conn.rollback()

            with pytest.raises(psycopg2.errors.CheckViolation):
                cur.execute("INSERT INTO ratings (user_id, work_id, score) VALUES (%s, %s, 6)", (demo1, wid))
            conn.rollback()

            with pytest.raises(psycopg2.errors.CheckViolation):
                cur.execute(
                    "INSERT INTO follows (follower_id, followee_id) VALUES (%s, %s)", (demo1, demo1)
                )
            conn.rollback()

            cur.execute("SELECT follower_id, followee_id FROM follows LIMIT 1")
            pair = cur.fetchone()
            with pytest.raises(psycopg2.errors.UniqueViolation):
                cur.execute(
                    "INSERT INTO follows (follower_id, followee_id) VALUES (%s, %s)", pair
                )
            conn.rollback()

            cur.execute("SELECT review_id FROM reviews LIMIT 1")
            rid = cur.fetchone()[0]
            cur.execute("SELECT user_id FROM review_likes WHERE review_id = %s LIMIT 1", (rid,))
            liked_user = cur.fetchone()
            if liked_user is None:
                cur.execute("INSERT INTO review_likes (review_id, user_id) VALUES (%s, %s)", (rid, demo1))
                conn.commit()
                liked_user = (demo1,)
            with pytest.raises(psycopg2.errors.UniqueViolation):
                cur.execute(
                    "INSERT INTO review_likes (review_id, user_id) VALUES (%s, %s)", (rid, liked_user[0])
                )
            conn.rollback()
    finally:
        conn.close()


def test_14_unknown_routes_and_invalid_inputs(client):
    resp = client.get("/api/not-exist")
    assert resp.status_code == 404 and "error" in resp.get_json()
    assert client.get("/api/works?limit=0").status_code == 400
    assert client.get("/api/works?limit=101").status_code == 400
    assert client.get("/api/works?offset=-1").status_code == 400
    assert client.get("/api/rankings?min_count=-1").status_code == 400
    assert client.post("/api/auth/login", json={}).status_code == 400
