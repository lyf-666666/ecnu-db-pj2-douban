-- ============================================================
-- 新豆瓣系统 PostgreSQL 建表脚本
-- 说明：脚本会删除并重建所有表、视图、函数和触发器，便于课程演示时重复初始化。
-- ============================================================

CREATE EXTENSION IF NOT EXISTS pg_trgm;

DROP VIEW IF EXISTS v_review_details CASCADE;
DROP VIEW IF EXISTS v_work_star_stats CASCADE;

DROP TABLE IF EXISTS follows CASCADE;
DROP TABLE IF EXISTS list_items CASCADE;
DROP TABLE IF EXISTS lists CASCADE;
DROP TABLE IF EXISTS work_marks CASCADE;
DROP TABLE IF EXISTS review_likes CASCADE;
DROP TABLE IF EXISTS reviews CASCADE;
DROP TABLE IF EXISTS ratings CASCADE;
DROP TABLE IF EXISTS work_tags CASCADE;
DROP TABLE IF EXISTS tags CASCADE;
DROP TABLE IF EXISTS works CASCADE;
DROP TABLE IF EXISTS users CASCADE;

DROP FUNCTION IF EXISTS ratings_refresh_work_rating() CASCADE;
DROP FUNCTION IF EXISTS recalc_work_rating(BIGINT) CASCADE;
DROP FUNCTION IF EXISTS set_updated_at() CASCADE;

-- ------------------------------------------------------------
-- 1. 用户
-- ------------------------------------------------------------
CREATE TABLE users (
    user_id       BIGSERIAL PRIMARY KEY,
    username      VARCHAR(20)  NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    nickname      VARCHAR(30)  NOT NULL,
    created_at    TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_users_username UNIQUE (username),
    CONSTRAINT ck_users_username_format CHECK (username ~ '^[A-Za-z0-9_]{3,20}$'),
    CONSTRAINT ck_users_nickname_len CHECK (char_length(btrim(nickname)) BETWEEN 1 AND 30)
);

-- ------------------------------------------------------------
-- 2. 作品（示例数据为电影；work_type 预留图书/剧集扩展）
--    rating_avg / rating_count 为冗余统计字段，由 ratings 表触发器维护
-- ------------------------------------------------------------
CREATE TABLE works (
    work_id             BIGSERIAL PRIMARY KEY,
    source_id           VARCHAR(32),
    title               VARCHAR(200) NOT NULL,
    original_title      VARCHAR(200),
    work_type           VARCHAR(10)  NOT NULL DEFAULT 'movie',
    release_year        SMALLINT     NOT NULL,
    creator             VARCHAR(120) NOT NULL,
    summary             TEXT         NOT NULL DEFAULT '',
    cover_url           TEXT,
    source_url          TEXT,
    source_rating       NUMERIC(3,1),
    source_rating_count INTEGER      NOT NULL DEFAULT 0,
    rating_avg          NUMERIC(3,2) NOT NULL DEFAULT 0,
    rating_count        INTEGER      NOT NULL DEFAULT 0,
    created_at          TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_works_source_id UNIQUE (source_id),
    CONSTRAINT ck_works_type CHECK (work_type IN ('movie', 'book', 'tv')),
    CONSTRAINT ck_works_year CHECK (release_year BETWEEN 1800 AND 2100),
    CONSTRAINT ck_works_title_len CHECK (char_length(btrim(title)) BETWEEN 1 AND 200),
    CONSTRAINT ck_works_source_rating CHECK (source_rating IS NULL OR source_rating BETWEEN 0 AND 10),
    CONSTRAINT ck_works_source_count CHECK (source_rating_count >= 0),
    CONSTRAINT ck_works_rating_avg CHECK (rating_avg BETWEEN 0 AND 5),
    CONSTRAINT ck_works_rating_count CHECK (rating_count >= 0)
);

-- ------------------------------------------------------------
-- 3. 标签与作品-标签多对多关系
-- ------------------------------------------------------------
CREATE TABLE tags (
    tag_id BIGSERIAL PRIMARY KEY,
    name   VARCHAR(50) NOT NULL,
    CONSTRAINT uq_tags_name UNIQUE (name),
    CONSTRAINT ck_tags_name_len CHECK (char_length(btrim(name)) BETWEEN 1 AND 50)
);

CREATE TABLE work_tags (
    work_id BIGINT NOT NULL REFERENCES works(work_id) ON DELETE CASCADE,
    tag_id  BIGINT NOT NULL REFERENCES tags(tag_id) ON DELETE CASCADE,
    PRIMARY KEY (work_id, tag_id)
);

-- ------------------------------------------------------------
-- 4. 评分：同一用户对同一作品只能有一条评分，分数 1~5
-- ------------------------------------------------------------
CREATE TABLE ratings (
    user_id    BIGINT      NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    work_id    BIGINT      NOT NULL REFERENCES works(work_id) ON DELETE CASCADE,
    score      SMALLINT    NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (user_id, work_id),
    CONSTRAINT ck_ratings_score CHECK (score BETWEEN 1 AND 5)
);

-- ------------------------------------------------------------
-- 5. 短评：同一用户对同一作品保留一条短评；与评分表分开，允许只评分或只评论
-- ------------------------------------------------------------
CREATE TABLE reviews (
    review_id  BIGSERIAL PRIMARY KEY,
    user_id    BIGINT      NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    work_id    BIGINT      NOT NULL REFERENCES works(work_id) ON DELETE CASCADE,
    content    TEXT        NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_reviews_user_work UNIQUE (user_id, work_id),
    CONSTRAINT ck_reviews_content_len CHECK (char_length(btrim(content)) BETWEEN 1 AND 500)
);

-- ------------------------------------------------------------
-- 6. 短评点赞：同一用户对同一短评只能点赞一次
-- ------------------------------------------------------------
CREATE TABLE review_likes (
    review_id  BIGINT      NOT NULL REFERENCES reviews(review_id) ON DELETE CASCADE,
    user_id    BIGINT      NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (review_id, user_id)
);

-- ------------------------------------------------------------
-- 7. 作品标记状态：想看 / 在看 / 看过
-- ------------------------------------------------------------
CREATE TABLE work_marks (
    user_id    BIGINT      NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    work_id    BIGINT      NOT NULL REFERENCES works(work_id) ON DELETE CASCADE,
    status     VARCHAR(10) NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (user_id, work_id),
    CONSTRAINT ck_work_marks_status CHECK (status IN ('want', 'doing', 'done'))
);

-- ------------------------------------------------------------
-- 8. 片单 / 书单与片单条目
-- ------------------------------------------------------------
CREATE TABLE lists (
    list_id     BIGSERIAL PRIMARY KEY,
    user_id     BIGINT       NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    title       VARCHAR(100) NOT NULL,
    description TEXT         NOT NULL DEFAULT '',
    created_at  TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    updated_at  TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    CONSTRAINT ck_lists_title_len CHECK (char_length(btrim(title)) BETWEEN 1 AND 100),
    CONSTRAINT ck_lists_desc_len CHECK (char_length(description) <= 1000)
);

CREATE TABLE list_items (
    list_id  BIGINT      NOT NULL REFERENCES lists(list_id) ON DELETE CASCADE,
    work_id  BIGINT      NOT NULL REFERENCES works(work_id) ON DELETE CASCADE,
    note     TEXT        NOT NULL DEFAULT '',
    added_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (list_id, work_id),
    CONSTRAINT ck_list_items_note_len CHECK (char_length(note) <= 300)
);

-- ------------------------------------------------------------
-- 9. 用户关注：不能关注自己，不能重复关注
-- ------------------------------------------------------------
CREATE TABLE follows (
    follower_id BIGINT      NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    followee_id BIGINT      NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (follower_id, followee_id),
    CONSTRAINT ck_follows_not_self CHECK (follower_id <> followee_id)
);

-- ------------------------------------------------------------
-- 10. 索引
-- ------------------------------------------------------------
-- 作品名称关键词搜索使用 pg_trgm，支持 ILIKE '%关键词%'
CREATE INDEX idx_works_title_trgm ON works USING GIN (title gin_trgm_ops);
-- 高分榜单按平均分、评分人数排序
CREATE INDEX idx_works_ranking ON works (rating_avg DESC, rating_count DESC);
CREATE INDEX idx_works_release_year ON works (release_year);

-- 标签筛选：先按 tag_id 找作品，再回表
CREATE INDEX idx_work_tags_tag ON work_tags (tag_id, work_id);

-- 评分：按作品统计星级分布、按用户查个人记录和动态
CREATE INDEX idx_ratings_work_score ON ratings (work_id, score);
CREATE INDEX idx_ratings_user_time ON ratings (user_id, created_at DESC);

-- 短评：作品详情页按时间展示、关注动态按用户和时间查询
CREATE INDEX idx_reviews_work_time ON reviews (work_id, created_at DESC);
CREATE INDEX idx_reviews_user_time ON reviews (user_id, created_at DESC);

-- 短评点赞：主键已经覆盖 (review_id, user_id)，这里补充按用户查记录
CREATE INDEX idx_review_likes_user ON review_likes (user_id);

-- 状态标记、片单和关注关系
CREATE INDEX idx_work_marks_user_status ON work_marks (user_id, status);
CREATE INDEX idx_work_marks_work ON work_marks (work_id);
CREATE INDEX idx_lists_user_time ON lists (user_id, created_at DESC);
CREATE INDEX idx_list_items_work ON list_items (work_id);
CREATE INDEX idx_follows_follower_time ON follows (follower_id, created_at DESC);
CREATE INDEX idx_follows_followee_time ON follows (followee_id, created_at DESC);

-- ------------------------------------------------------------
-- 11. 触发器：评分增删改后同步维护 works.rating_avg / rating_count
-- ------------------------------------------------------------
CREATE OR REPLACE FUNCTION recalc_work_rating(p_work_id BIGINT)
RETURNS VOID AS $$
BEGIN
    UPDATE works w
    SET rating_avg = COALESCE(s.avg_score, 0),
        rating_count = COALESCE(s.cnt, 0)
    FROM (
        SELECT ROUND(AVG(score)::NUMERIC, 2) AS avg_score, COUNT(*) AS cnt
        FROM ratings
        WHERE work_id = p_work_id
    ) s
    WHERE w.work_id = p_work_id;
END;
$$ LANGUAGE plpgsql;

CREATE OR REPLACE FUNCTION ratings_refresh_work_rating()
RETURNS TRIGGER AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        PERFORM recalc_work_rating(OLD.work_id);
        RETURN NULL;
    END IF;

    PERFORM recalc_work_rating(NEW.work_id);
    IF TG_OP = 'UPDATE' AND OLD.work_id IS DISTINCT FROM NEW.work_id THEN
        PERFORM recalc_work_rating(OLD.work_id);
    END IF;
    RETURN NULL;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_ratings_refresh_work_rating
AFTER INSERT OR UPDATE OR DELETE ON ratings
FOR EACH ROW EXECUTE FUNCTION ratings_refresh_work_rating();

-- ------------------------------------------------------------
-- 12. 通用 updated_at 自动更新时间触发器
-- ------------------------------------------------------------
CREATE OR REPLACE FUNCTION set_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_ratings_set_updated_at
BEFORE UPDATE ON ratings
FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TRIGGER trg_reviews_set_updated_at
BEFORE UPDATE ON reviews
FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TRIGGER trg_work_marks_set_updated_at
BEFORE UPDATE ON work_marks
FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TRIGGER trg_lists_set_updated_at
BEFORE UPDATE ON lists
FOR EACH ROW EXECUTE FUNCTION set_updated_at();

-- ------------------------------------------------------------
-- 13. 统计视图：用于校验冗余字段和查询星级分布
-- ------------------------------------------------------------
CREATE OR REPLACE VIEW v_work_star_stats AS
SELECT
    w.work_id,
    COALESCE(ROUND(AVG(r.score)::NUMERIC, 2), 0) AS calc_avg,
    COUNT(r.user_id) AS calc_count,
    COUNT(*) FILTER (WHERE r.score = 1) AS star1,
    COUNT(*) FILTER (WHERE r.score = 2) AS star2,
    COUNT(*) FILTER (WHERE r.score = 3) AS star3,
    COUNT(*) FILTER (WHERE r.score = 4) AS star4,
    COUNT(*) FILTER (WHERE r.score = 5) AS star5
FROM works w
LEFT JOIN ratings r ON r.work_id = w.work_id
GROUP BY w.work_id;

CREATE OR REPLACE VIEW v_review_details AS
SELECT
    rv.review_id,
    rv.work_id,
    rv.user_id,
    u.username,
    u.nickname,
    rv.content,
    rv.created_at,
    rv.updated_at,
    COALESCE(lk.like_count, 0)::INTEGER AS like_count,
    rt.score AS user_score
FROM reviews rv
JOIN users u ON u.user_id = rv.user_id
LEFT JOIN (
    SELECT review_id, COUNT(*) AS like_count
    FROM review_likes
    GROUP BY review_id
) lk ON lk.review_id = rv.review_id
LEFT JOIN ratings rt ON rt.user_id = rv.user_id AND rt.work_id = rv.work_id;
