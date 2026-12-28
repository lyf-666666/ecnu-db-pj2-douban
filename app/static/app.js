/* 新豆瓣课程演示前端：原生 JS，无框架 */
(function () {
  "use strict";

  const state = {
    user: null,
    currentTab: "works",
    tags: [],
    works: [],
    worksQuery: { q: "", tag: "" },
    currentWorkId: null,
    currentWorkData: null,
    selectedScore: 0,
    currentListId: null,
    allWorks: null,
  };

  const STATUS_LABEL = { want: "想看", doing: "在看", done: "看过" };

  const $ = (id) => document.getElementById(id);

  function esc(value) {
    if (value === null || value === undefined) return "";
    return String(value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function fmtTime(iso) {
    if (!iso) return "";
    return String(iso).slice(0, 16).replace("T", " ");
  }

  function toast(message, isError) {
    const box = $("toast");
    box.textContent = message;
    box.className = "toast" + (isError ? " error" : "");
    box.classList.remove("hidden");
    clearTimeout(toast._timer);
    toast._timer = setTimeout(() => box.classList.add("hidden"), 2600);
  }

  async function api(path, options) {
    const opts = Object.assign({ credentials: "same-origin", headers: {} }, options || {});
    if (opts.body && typeof opts.body !== "string") {
      opts.headers["Content-Type"] = "application/json";
      opts.body = JSON.stringify(opts.body);
    }
    const resp = await fetch(path, opts);
    let data = {};
    try {
      data = await resp.json();
    } catch (_e) {
      data = {};
    }
    if (!resp.ok) {
      const err = new Error(data.error || "请求失败（" + resp.status + "）");
      err.status = resp.status;
      throw err;
    }
    return data;
  }

  function imageHtml(url, alt) {
    if (!url) return "";
    return '<img src="' + esc(url) + '" alt="' + esc(alt) + '" referrerpolicy="no-referrer" loading="lazy" onerror="this.style.display=\'none\'">';
  }

  function tagsHtml(tags) {
    return (tags || []).map((t) => '<span class="mini-tag">' + esc(t) + "</span>").join("");
  }

  function openAuth(tab) {
    $("authModal").classList.remove("hidden");
    setAuthTab(tab || "login");
  }

  function closeAuth() {
    $("authModal").classList.add("hidden");
  }

  function setAuthTab(tab) {
    const isLogin = tab === "login";
    $("loginTabBtn").classList.toggle("active", isLogin);
    $("registerTabBtn").classList.toggle("active", !isLogin);
    $("loginFormWrap").classList.toggle("hidden", !isLogin);
    $("registerFormWrap").classList.toggle("hidden", isLogin);
  }

  function renderAuthArea() {
    const box = $("authArea");
    if (state.user) {
      box.innerHTML =
        '<span class="user-chip">你好，<b>' + esc(state.user.nickname) + "</b></span>" +
        '<button class="btn ghost small" id="logoutBtn">退出</button>';
      $("logoutBtn").addEventListener("click", logout);
    } else {
      box.innerHTML = '<button class="btn primary small" id="openAuthBtn">登录 / 注册</button>';
      $("openAuthBtn").addEventListener("click", () => openAuth("login"));
    }
  }

  async function refreshUser() {
    try {
      const data = await api("/api/auth/me");
      state.user = data.user;
    } catch (_e) {
      state.user = null;
    }
    renderAuthArea();
  }

  async function logout() {
    try {
      await api("/api/auth/logout", { method: "POST" });
    } catch (_e) { /* 忽略 */ }
    state.user = null;
    renderAuthArea();
    toast("已退出登录");
    reloadCurrentTab();
  }

  function ensureLogin() {
    if (state.user) return true;
    toast("请先登录", true);
    openAuth("login");
    return false;
  }

  // ---------- 标签导航 ----------
  function switchTab(tab) {
    state.currentTab = tab;
    document.querySelectorAll(".nav-btn").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.tab === tab);
    });
    document.querySelectorAll(".tab-panel").forEach((panel) => {
      panel.classList.toggle("active", panel.id === "tab-" + tab);
    });
    if (tab === "works") {
      $("workDetailView").classList.add("hidden");
      $("worksListView").classList.remove("hidden");
      loadTagsAndWorks();
    } else if (tab === "rankings") {
      loadRankings();
    } else if (tab === "lists") {
      $("listDetailView").classList.add("hidden");
      $("listsListView").classList.remove("hidden");
      loadLists();
    } else if (tab === "feed") {
      loadFeed();
    } else if (tab === "me") {
      loadMe();
    }
  }

  function reloadCurrentTab() {
    if (state.currentTab === "works" && state.currentWorkId && !$("workDetailView").classList.contains("hidden")) {
      loadWorkDetail(state.currentWorkId);
    } else if (state.currentTab === "lists" && state.currentListId && !$("listDetailView").classList.contains("hidden")) {
      openList(state.currentListId);
    } else {
      switchTab(state.currentTab);
    }
  }

  // ---------- 作品列表 ----------
  async function loadTagsAndWorks() {
    try {
      const tagData = await api("/api/tags");
      state.tags = tagData.items || [];
      renderTagBar();
      await loadWorks();
    } catch (e) {
      toast(e.message, true);
    }
  }

  function renderTagBar() {
    const bar = $("tagBar");
    const current = state.worksQuery.tag;
    let html = '<button class="tag-chip ' + (!current ? "active" : "") + '" data-action="filter-tag" data-tag="">全部</button>';
    html += state.tags.map((t) =>
      '<button class="tag-chip ' + (current === t.name ? "active" : "") +
      '" data-action="filter-tag" data-tag="' + esc(t.name) + '">' +
      esc(t.name) + " (" + t.work_count + ")</button>"
    ).join("");
    bar.innerHTML = html;
  }

  async function loadWorks() {
    try {
      const params = new URLSearchParams();
      if (state.worksQuery.q) params.set("q", state.worksQuery.q);
      if (state.worksQuery.tag) params.set("tag", state.worksQuery.tag);
      params.set("limit", "100");
      const data = await api("/api/works?" + params.toString());
      state.works = data.items || [];
      renderWorks(data.total);
    } catch (e) {
      toast(e.message, true);
    }
  }

  function renderWorks(total) {
    const grid = $("worksGrid");
    const meta = $("worksMeta");
    const conditions = [];
    if (state.worksQuery.q) conditions.push("关键词“" + state.worksQuery.q + "”");
    if (state.worksQuery.tag) conditions.push("标签“" + state.worksQuery.tag + "”");
    meta.textContent = "共找到 " + total + " 部作品" + (conditions.length ? "（" + conditions.join("，") + "）" : "");
    if (!state.works.length) {
      grid.innerHTML = '<div class="empty-box" style="grid-column:1/-1">没有找到符合条件的作品</div>';
      return;
    }
    grid.innerHTML = state.works.map((w) =>
      '<div class="work-card" data-action="open-work" data-id="' + w.work_id + '">' +
        '<div class="poster-wrap"><span class="poster-title">' + esc(w.title) + "</span>" + (w.cover_url ? imageHtml(w.cover_url, w.title) : "") + "</div>" +
        '<div class="work-card-body">' +
          '<div class="work-title">' + esc(w.title) + "</div>" +
          '<div class="work-sub">' + w.release_year + " · " + esc(w.creator) + "</div>" +
          '<div class="work-tags">' + tagsHtml(w.tags) + "</div>" +
          '<div class="rating-line"><span class="rating-num">' + Number(w.rating_avg).toFixed(2) +
          '</span><span class="stars">★</span><span class="work-sub">' + w.rating_count + " 人评分</span></div>" +
        "</div>" +
      "</div>"
    ).join("");
  }

  // ---------- 作品详情 ----------
  async function loadWorkDetail(workId) {
    try {
      const data = await api("/api/works/" + workId);
      state.currentWorkId = workId;
      state.currentWorkData = data;
      state.selectedScore = data.viewer && data.viewer.rating ? data.viewer.rating.score : 0;
      $("worksListView").classList.add("hidden");
      $("workDetailView").classList.remove("hidden");
      renderWorkDetail();
      window.scrollTo({ top: 0, behavior: "smooth" });
    } catch (e) {
      toast(e.message, true);
    }
  }

  function renderWorkDetail() {
    const data = state.currentWorkData;
    if (!data) return;
    const w = data.work;
    const viewer = data.viewer || { rating: null, review: null, status: null };
    const dist = w.star_distribution || {};
    const maxCount = Math.max(1, ...["1", "2", "3", "4", "5"].map((k) => Number(dist[k] || 0)));
    const distRows = ["5", "4", "3", "2", "1"].map((s) => {
      const cnt = Number(dist[s] || 0);
      const pct = Math.round((cnt / maxCount) * 100);
      return '<div class="star-dist-row"><span class="star-dist-label">' + s + ' 星</span>' +
        '<div class="star-dist-bar"><div class="star-dist-fill" style="width:' + pct + '%"></div></div>' +
        '<span class="star-dist-num">' + cnt + "</span></div>";
    }).join("");

    let interactHtml = "";
    if (!state.user) {
      interactHtml = '<div class="panel"><div class="panel-title">参与互动</div>' +
        '<p class="muted">登录后可以标记状态、打分、发表短评和给短评点赞。</p>' +
        '<button class="btn primary" data-action="open-auth">登录 / 注册</button></div>';
    } else {
      const status = viewer.status ? viewer.status.status : "";
      const statusBtns = ["want", "doing", "done"].map((s) =>
        '<button class="btn small ' + (status === s ? "primary" : "") +
        '" data-action="set-status" data-status="' + s + '">' + STATUS_LABEL[s] + "</button>"
      ).join("");
      const myScore = viewer.rating ? viewer.rating.score : 0;
      const starBtns = [1, 2, 3, 4, 5].map((n) =>
        '<button class="star-btn ' + (n <= state.selectedScore ? "on" : "") +
        '" data-action="pick-score" data-score="' + n + '" title="' + n + ' 星">★</button>'
      ).join("");
      const reviewBtnText = viewer.review ? "更新短评" : "发表短评";
      interactHtml =
        '<div class="interact-grid">' +
          '<div class="panel">' +
            '<div class="panel-title">标记状态</div>' +
            '<p class="muted small">当前：' + (status ? STATUS_LABEL[status] : "未标记") + "</p>" +
            '<div class="status-row">' + statusBtns + "</div>" +
            '<div class="panel-title" style="margin-top:12px">我的评分</div>' +
            '<p class="muted small">' + (myScore ? "已评分：" + myScore + " 星（可修改或删除）" : "还没有评分，点击星星选择 1~5 星") + "</p>" +
            '<div class="rating-pick">' + starBtns +
              '<button class="btn primary small" data-action="submit-rating">' + (myScore ? "更新评分" : "提交评分") + "</button>" +
              (myScore ? '<button class="btn danger small" data-action="delete-rating">删除评分</button>' : "") +
            "</div>" +
          "</div>" +
          '<div class="panel">' +
            '<div class="panel-title">' + (viewer.review ? "修改我的短评" : "写短评") + "</div>" +
            '<textarea id="reviewInput" maxlength="500" placeholder="说说你对这部作品的看法（1~500 字）">' +
              esc(viewer.review ? viewer.review.content : "") + "</textarea>" +
            '<div style="margin-top:8px"><button class="btn primary small" data-action="submit-review">' + reviewBtnText + "</button></div>" +
          "</div>" +
        "</div>";
    }

    const reviewsHtml = data.reviews.length ? data.reviews.map((r) =>
      '<div class="review-item">' +
        '<div class="review-meta">' +
          '<span class="review-author">' + esc(r.nickname) + " <span class=\"muted\">@" + esc(r.username) + "</span></span>" +
          (r.user_score ? '<span class="review-score">' + r.user_score + " 星</span>" : "") +
          "<span>" + fmtTime(r.created_at) + "</span>" +
          (r.is_mine ? '<span class="mini-tag">我的短评</span>' : "") +
        "</div>" +
        '<div class="review-content">' + esc(r.content) + "</div>" +
        '<div class="review-actions">' +
          '<button class="btn small like-btn ' + (r.liked_by_me ? "liked" : "") +
            '" data-action="like-review" data-id="' + r.review_id + '">' +
            (r.liked_by_me ? "已赞" : "赞") + " (" + r.like_count + ")</button>" +
          (r.is_mine
            ? '<button class="btn small" data-action="focus-review-edit" data-id="' + r.review_id + '">编辑</button>' +
              '<button class="btn small danger" data-action="delete-review" data-id="' + r.review_id + '">删除</button>'
            : "") +
          (state.user && !r.is_mine
            ? '<button class="btn small" data-action="follow-user" data-id="' + r.user_id + '">关注作者</button>'
            : "") +
        "</div>" +
      "</div>"
    ).join("") : '<div class="empty-box">还没有短评，来写第一条吧。</div>';

    $("workDetail").innerHTML =
      '<div class="detail-card">' +
        '<div class="detail-top">' +
          '<div class="detail-cover"><span class="poster-title">' + esc(w.title) + "</span>" + (w.cover_url ? imageHtml(w.cover_url, w.title) : "") + "</div>" +
          '<div class="detail-info">' +
            '<div class="detail-title">' + esc(w.title) + "</div>" +
            (w.original_title ? '<div class="detail-sub">' + esc(w.original_title) + "</div>" : "") +
            '<div class="detail-sub">' + w.release_year + " · " + esc(w.creator) + " · " + (w.work_type === "movie" ? "电影" : esc(w.work_type)) + "</div>" +
            '<div class="work-tags">' + tagsHtml(w.tags) + "</div>" +
            '<div class="stat-row">' +
              '<div class="stat-box"><div class="num">' + Number(w.rating_avg).toFixed(2) + '</div><div class="label">站内平均分（5 分制）</div></div>' +
              '<div class="stat-box"><div class="num">' + w.rating_count + '</div><div class="label">评分总人数</div></div>' +
              (w.source_rating ? '<div class="stat-box"><div class="num">' + Number(w.source_rating).toFixed(1) + '</div><div class="label">豆瓣原始评分（10 分制，来源信息）</div></div>' : "") +
            "</div>" +
            '<div class="star-dist">' + distRows + "</div>" +
            '<div class="detail-summary">' + esc(w.summary) + "</div>" +
          "</div>" +
        "</div>" +
        interactHtml +
        '<div class="panel" style="margin-top:14px"><div class="panel-title">全部短评（' + data.reviews.length + "）</div>" +
          '<div class="review-list">' + reviewsHtml + "</div>" +
        "</div>" +
      "</div>";
  }

  async function setStatus(status) {
    if (!ensureLogin()) return;
    try {
      await api("/api/works/" + state.currentWorkId + "/status", { method: "PUT", body: { status: status } });
      toast("状态已更新为“" + STATUS_LABEL[status] + "”");
      await loadWorkDetail(state.currentWorkId);
    } catch (e) {
      toast(e.message, true);
    }
  }

  async function submitRating() {
    if (!ensureLogin()) return;
    if (!state.selectedScore) {
      toast("请先点击星星选择 1~5 星", true);
      return;
    }
    const existing = state.currentWorkData && state.currentWorkData.viewer && state.currentWorkData.viewer.rating;
    try {
      await api("/api/works/" + state.currentWorkId + "/rating", {
        method: existing ? "PUT" : "POST",
        body: { score: state.selectedScore },
      });
      toast(existing ? "评分已更新" : "评分成功");
      await loadWorkDetail(state.currentWorkId);
    } catch (e) {
      toast(e.message, true);
    }
  }

  async function deleteRating() {
    if (!ensureLogin()) return;
    if (!confirm("确定删除你对这部作品的评分吗？")) return;
    try {
      await api("/api/works/" + state.currentWorkId + "/rating", { method: "DELETE" });
      toast("评分已删除");
      await loadWorkDetail(state.currentWorkId);
    } catch (e) {
      toast(e.message, true);
    }
  }

  async function submitReview() {
    if (!ensureLogin()) return;
    const input = $("reviewInput");
    const content = input ? input.value.trim() : "";
    if (!content) {
      toast("短评内容不能为空", true);
      return;
    }
    const existing = state.currentWorkData && state.currentWorkData.viewer && state.currentWorkData.viewer.review;
    try {
      if (existing) {
        await api("/api/reviews/" + existing.review_id, { method: "PUT", body: { content: content } });
        toast("短评已更新");
      } else {
        await api("/api/works/" + state.currentWorkId + "/reviews", { method: "POST", body: { content: content } });
        toast("短评已发表");
      }
      await loadWorkDetail(state.currentWorkId);
    } catch (e) {
      toast(e.message, true);
    }
  }

  function focusReviewEdit() {
    const viewer = state.currentWorkData && state.currentWorkData.viewer;
    if (!viewer || !viewer.review) return;
    const input = $("reviewInput");
    if (input) {
      input.value = viewer.review.content;
      input.focus();
      input.scrollIntoView({ behavior: "smooth", block: "center" });
    }
  }

  async function deleteReview(reviewId) {
    if (!ensureLogin()) return;
    if (!confirm("确定删除这条短评吗？")) return;
    try {
      await api("/api/reviews/" + reviewId, { method: "DELETE" });
      toast("短评已删除");
      await loadWorkDetail(state.currentWorkId);
    } catch (e) {
      toast(e.message, true);
    }
  }

  async function toggleLike(reviewId) {
    if (!ensureLogin()) return;
    const review = state.currentWorkData.reviews.find((r) => r.review_id === Number(reviewId));
    const liked = review && review.liked_by_me;
    try {
      await api("/api/reviews/" + reviewId + "/like", { method: liked ? "DELETE" : "POST" });
      toast(liked ? "已取消点赞" : "点赞成功");
      await loadWorkDetail(state.currentWorkId);
    } catch (e) {
      toast(e.message, true);
    }
  }

  async function followUser(userId, btn) {
    if (!ensureLogin()) return;
    try {
      await api("/api/users/" + userId + "/follow", { method: "POST" });
      toast("关注成功");
      if (btn) {
        btn.textContent = "已关注";
        btn.disabled = true;
      }
    } catch (e) {
      if (e.status === 409) {
        toast("已经关注过这位用户了");
        if (btn) {
          btn.textContent = "已关注";
          btn.disabled = true;
        }
      } else {
        toast(e.message, true);
      }
    }
  }

  async function unfollowUser(userId) {
    if (!ensureLogin()) return;
    try {
      await api("/api/users/" + userId + "/follow", { method: "DELETE" });
      toast("已取消关注");
      await loadMe();
    } catch (e) {
      toast(e.message, true);
    }
  }

  // ---------- 榜单 ----------
  async function loadRankings() {
    try {
      const data = await api("/api/rankings?min_count=1&limit=50");
      const list = $("rankingsList");
      if (!data.items.length) {
        list.innerHTML = '<div class="empty-box">暂无榜单数据</div>';
        return;
      }
      list.innerHTML = data.items.map((w) =>
        '<div class="rank-row">' +
          '<div class="rank-no ' + (w.rank <= 3 ? "top" : "") + '">' + w.rank + "</div>" +
          '<div class="rank-main" data-action="open-work" data-id="' + w.work_id + '">' +
            '<div class="rank-title">' + esc(w.title) + " <span class=\"work-sub\">(" + w.release_year + ")</span></div>" +
            '<div class="rank-sub">' + esc(w.creator) + " · " + tagsHtml(w.tags) + "</div>" +
          "</div>" +
          '<div style="text-align:right"><div class="rating-num">' + Number(w.rating_avg).toFixed(2) + '</div>' +
          '<div class="work-sub">' + w.rating_count + " 人评分</div></div>" +
        "</div>"
      ).join("");
    } catch (e) {
      toast(e.message, true);
    }
  }

  // ---------- 片单 ----------
  async function loadLists() {
    try {
      const data = await api("/api/lists");
      $("createListBox").classList.toggle("hidden", !state.user);
      const grid = $("listsGrid");
      if (!data.items.length) {
        grid.innerHTML = '<div class="empty-box" style="grid-column:1/-1">还没有片单' + (state.user ? "，创建一个吧。" : "。") + "</div>";
        return;
      }
      grid.innerHTML = data.items.map((l) =>
        '<div class="list-card" data-action="open-list" data-id="' + l.list_id + '">' +
          '<div class="list-title">' + esc(l.title) + "</div>" +
          '<div class="list-desc">' + esc(l.description || "暂无简介") + "</div>" +
          '<div class="list-meta">创建者：' + esc(l.nickname) + " · " + l.item_count + " 部作品 · " + fmtTime(l.created_at) + "</div>" +
        "</div>"
      ).join("");
    } catch (e) {
      toast(e.message, true);
    }
  }

  async function createList() {
    if (!ensureLogin()) return;
    const title = $("newListTitle").value.trim();
    const description = $("newListDesc").value.trim();
    if (!title) {
      toast("请输入片单名称", true);
      return;
    }
    try {
      const data = await api("/api/lists", { method: "POST", body: { title: title, description: description } });
      $("newListTitle").value = "";
      $("newListDesc").value = "";
      toast("片单创建成功");
      await openList(data.list.list_id);
    } catch (e) {
      toast(e.message, true);
    }
  }

  async function openList(listId) {
    try {
      const data = await api("/api/lists/" + listId);
      state.currentListId = listId;
      const l = data.list;
      const isOwner = state.user && state.user.user_id === l.user_id;
      if (isOwner && !state.allWorks) {
        const all = await api("/api/works?limit=100");
        state.allWorks = all.items || [];
      }
      $("listsListView").classList.add("hidden");
      $("listDetailView").classList.remove("hidden");

      const itemsHtml = data.items.length ? data.items.map((it) =>
        '<div class="list-item-row">' +
          '<div class="list-item-cover">' + (it.cover_url ? imageHtml(it.cover_url, it.title) : "") + "</div>" +
          '<div class="list-item-main">' +
            '<div class="me-list-title" data-action="open-work" data-id="' + it.work_id + '" style="cursor:pointer;color:var(--primary)">' + esc(it.title) + "</div>" +
            '<div class="work-sub">' + it.release_year + " · " + esc(it.creator) + " · 评分 " + Number(it.rating_avg).toFixed(2) + "（" + it.rating_count + " 人）</div>" +
            '<div class="work-tags">' + tagsHtml(it.tags) + "</div>" +
            (it.note ? '<div class="list-note">推荐语：' + esc(it.note) + "</div>" : "") +
          "</div>" +
          (isOwner ? '<button class="btn small danger" data-action="remove-list-item" data-work-id="' + it.work_id + '">移除</button>' : "") +
        "</div>"
      ).join("") : '<div class="empty-box">这个片单里还没有作品。</div>';

      let addPanel = "";
      if (isOwner) {
        const options = (state.allWorks || []).map((w) =>
          '<option value="' + w.work_id + '">' + esc(w.title) + "（" + w.release_year + "）</option>"
        ).join("");
        addPanel =
          '<div class="panel" style="margin-top:14px"><div class="panel-title">添加作品</div>' +
            '<div class="form-row">' +
              '<select id="addWorkSelect" style="max-width:280px">' + options + "</select>" +
              '<input id="addNoteInput" type="text" maxlength="300" placeholder="推荐语（可选，最多 300 字）">' +
              '<button class="btn primary" data-action="add-list-item">加入片单</button>' +
            "</div>" +
          "</div>";
      }

      $("listDetail").innerHTML =
        '<div class="detail-card">' +
          '<div class="page-head">' +
            '<div>' +
              '<h1>' + esc(l.title) + "</h1>" +
              '<p class="muted">' + esc(l.description || "暂无简介") + "</p>" +
              '<p class="muted small">创建者：' + esc(l.nickname) + "（@" + esc(l.username) + "） · " + l.item_count + " 部作品 · " + fmtTime(l.created_at) + "</p>" +
            "</div>" +
            (isOwner ? '<button class="btn danger" data-action="delete-list">删除片单</button>' : "") +
          "</div>" +
          '<div>' + itemsHtml + "</div>" +
          addPanel +
        "</div>";
    } catch (e) {
      toast(e.message, true);
    }
  }

  async function addListItem() {
    if (!ensureLogin()) return;
    const select = $("addWorkSelect");
    const noteInput = $("addNoteInput");
    if (!select || !select.value) return;
    try {
      await api("/api/lists/" + state.currentListId + "/items", {
        method: "POST",
        body: { work_id: Number(select.value), note: noteInput ? noteInput.value.trim() : "" },
      });
      toast("已加入片单");
      await openList(state.currentListId);
    } catch (e) {
      toast(e.message, true);
    }
  }

  async function removeListItem(workId) {
    if (!ensureLogin()) return;
    try {
      await api("/api/lists/" + state.currentListId + "/items/" + workId, { method: "DELETE" });
      toast("已从片单移除");
      await openList(state.currentListId);
    } catch (e) {
      toast(e.message, true);
    }
  }

  async function deleteList() {
    if (!ensureLogin()) return;
    if (!confirm("确定删除整个片单吗？")) return;
    try {
      await api("/api/lists/" + state.currentListId, { method: "DELETE" });
      toast("片单已删除");
      state.currentListId = null;
      $("listDetailView").classList.add("hidden");
      $("listsListView").classList.remove("hidden");
      await loadLists();
    } catch (e) {
      toast(e.message, true);
    }
  }

  // ---------- 动态 ----------
  async function loadFeed() {
    const box = $("feedList");
    if (!state.user) {
      box.innerHTML = '<div class="empty-box">登录后查看关注动态。<br><br><button class="btn primary" data-action="open-auth">登录 / 注册</button></div>';
      return;
    }
    try {
      const data = await api("/api/feed?limit=50");
      if (!data.items.length) {
        box.innerHTML = '<div class="empty-box">还没有关注动态。可以在作品详情页的短评里关注其他用户。</div>';
        return;
      }
      box.innerHTML = '<div class="panel">' + data.items.map((it) => {
        const actionText = it.activity_type === "rating"
          ? "给《<span class=\"feed-work\" data-action=\"open-work\" data-id=\"" + it.work_id + "\">" + esc(it.work_title) + "</span>》打了 <b>" + it.score + " 星</b>"
          : "评论了《<span class=\"feed-work\" data-action=\"open-work\" data-id=\"" + it.work_id + "\">" + esc(it.work_title) + "</span>》：" + esc(it.content);
        return '<div class="feed-item">' +
          '<div class="avatar" style="width:34px;height:34px;font-size:14px">' + esc((it.nickname || "?").charAt(0)) + "</div>" +
          '<div class="feed-main"><div class="feed-text"><b>' + esc(it.nickname) + "</b> " + actionText + "</div>" +
          '<div class="feed-time">@' + esc(it.username) + " · " + fmtTime(it.created_at) + "</div></div>" +
        "</div>";
      }).join("") + "</div>";
    } catch (e) {
      toast(e.message, true);
    }
  }

  // ---------- 我的 ----------
  async function loadMe() {
    const box = $("meContent");
    if (!state.user) {
      box.innerHTML = '<div class="empty-box">登录后查看个人记录、片单和关注列表。<br><br><button class="btn primary" data-action="open-auth">登录 / 注册</button></div>';
      return;
    }
    try {
      const [data, followingData, followersData] = await Promise.all([
        api("/api/me/records"),
        api("/api/users/" + state.user.user_id + "/following"),
        api("/api/users/" + state.user.user_id + "/followers"),
      ]);
      const u = data.user;
      const marks = data.marks.length ? data.marks.map((m) =>
        '<div class="me-list-row"><div class="me-list-main"><span class="me-list-title" style="cursor:pointer;color:var(--primary)" data-action="open-work" data-id="' + m.work_id + '">' + esc(m.title) + "</span>" +
        '<span class="muted"> · ' + m.release_year + " · " + esc(m.creator) + '</span></div><span class="mini-tag">' + (STATUS_LABEL[m.status] || m.status) + "</span></div>"
      ).join("") : '<p class="muted">还没有标记过作品。</p>';

      const ratings = data.ratings.length ? data.ratings.map((r) =>
        '<div class="me-list-row"><div class="me-list-main"><span class="me-list-title" style="cursor:pointer;color:var(--primary)" data-action="open-work" data-id="' + r.work_id + '">' + esc(r.title) + "</span>" +
        '<span class="muted"> · ' + r.release_year + "</span></div><span class=\"review-score\">" + r.score + " 星</span></div>"
      ).join("") : '<p class="muted">还没有评分记录。</p>';

      const reviews = data.reviews.length ? data.reviews.map((r) =>
        '<div class="me-list-row"><div class="me-list-main"><div class="me-list-title" style="cursor:pointer;color:var(--primary)" data-action="open-work" data-id="' + r.work_id + '">' + esc(r.title) + "</div>" +
        '<div class="work-sub">' + esc(r.content) + '</div><div class="muted small">' + fmtTime(r.created_at) + " · 获赞 " + r.like_count + "</div></div></div>"
      ).join("") : '<p class="muted">还没有发表过短评。</p>';

      const lists = data.lists.length ? data.lists.map((l) =>
        '<div class="me-list-row"><div class="me-list-main"><span class="me-list-title" style="cursor:pointer;color:var(--primary)" data-action="open-list" data-id="' + l.list_id + '">' + esc(l.title) + "</span>" +
        '<span class="muted"> · ' + l.item_count + " 部作品</span></div></div>"
      ).join("") : '<p class="muted">还没有创建片单。</p>';

      const userRow = (u2, mode) => {
        const btn = mode === "following"
          ? '<button class="btn small danger" data-action="unfollow-user" data-id="' + u2.user_id + '">取消关注</button>'
          : (u2.is_followed_by_me
            ? '<button class="btn small" disabled>已关注</button>'
            : '<button class="btn small primary" data-action="follow-user" data-id="' + u2.user_id + '">回关</button>');
        return '<div class="me-list-row"><div class="me-list-main"><b>' + esc(u2.nickname) + '</b> <span class="muted">@' + esc(u2.username) + "</span></div>" + btn + "</div>";
      };
      const followingHtml = followingData.items.length ? followingData.items.map((x) => userRow(x, "following")).join("") : '<p class="muted">还没有关注别人。</p>';
      const followersHtml = followersData.items.length ? followersData.items.map((x) => userRow(x, "followers")).join("") : '<p class="muted">还没有粉丝。</p>';

      box.innerHTML =
        '<div class="me-header"><div class="avatar">' + esc(u.nickname.charAt(0)) + "</div>" +
          '<div><h1 style="margin-bottom:0">' + esc(u.nickname) + '</h1><div class="muted">@' + esc(u.username) + " · 注册于 " + fmtTime(u.created_at) + "</div></div>" +
        "</div>" +
        '<div class="panel me-section"><div class="panel-title">个人记录概览</div>' +
          '<div class="stat-row">' +
            '<div class="stat-box"><div class="num">' + data.marks.length + '</div><div class="label">标记作品</div></div>' +
            '<div class="stat-box"><div class="num">' + data.ratings.length + '</div><div class="label">评分</div></div>' +
            '<div class="stat-box"><div class="num">' + data.reviews.length + '</div><div class="label">短评</div></div>' +
            '<div class="stat-box"><div class="num">' + data.lists.length + '</div><div class="label">片单</div></div>' +
          "</div>" +
        "</div>" +
        '<div class="panel me-section"><div class="panel-title">标记过的作品</div>' + marks + "</div>" +
        '<div class="panel me-section"><div class="panel-title">我的评分</div>' + ratings + "</div>" +
        '<div class="panel me-section"><div class="panel-title">我的短评</div>' + reviews + "</div>" +
        '<div class="panel me-section"><div class="panel-title">我创建的片单</div>' + lists + "</div>" +
        '<div class="two-col me-section">' +
          '<div class="panel"><div class="panel-title">我的关注（' + followingData.items.length + "）</div>" + followingHtml + "</div>" +
          '<div class="panel"><div class="panel-title">我的粉丝（' + followersData.items.length + "）</div>" + followersHtml + "</div>" +
        "</div>";
    } catch (e) {
      toast(e.message, true);
    }
  }

  // ---------- 登录注册 ----------
  async function doLogin() {
    const username = $("loginUsername").value.trim();
    const password = $("loginPassword").value;
    if (!username || !password) {
      toast("请输入用户名和密码", true);
      return;
    }
    try {
      const data = await api("/api/auth/login", { method: "POST", body: { username: username, password: password } });
      state.user = data.user;
      renderAuthArea();
      closeAuth();
      toast("欢迎回来，" + data.user.nickname);
      reloadCurrentTab();
    } catch (e) {
      toast(e.message, true);
    }
  }

  async function doRegister() {
    const username = $("registerUsername").value.trim();
    const nickname = $("registerNickname").value.trim();
    const password = $("registerPassword").value;
    try {
      const data = await api("/api/auth/register", {
        method: "POST",
        body: { username: username, nickname: nickname, password: password },
      });
      state.user = data.user;
      renderAuthArea();
      closeAuth();
      toast("注册成功，已自动登录");
      reloadCurrentTab();
    } catch (e) {
      toast(e.message, true);
    }
  }

  // ---------- 全局点击事件 ----------
  document.addEventListener("click", async (e) => {
    const el = e.target.closest("[data-action]");
    if (!el) return;
    const action = el.dataset.action;
    try {
      if (action === "filter-tag") {
        const tag = el.dataset.tag || "";
        state.worksQuery.tag = state.worksQuery.tag === tag ? "" : tag;
        renderTagBar();
        await loadWorks();
      } else if (action === "open-work") {
        const id = Number(el.dataset.id);
        if (state.currentTab !== "works") {
          switchTab("works");
        }
        await loadWorkDetail(id);
      } else if (action === "open-list") {
        const id = Number(el.dataset.id);
        if (state.currentTab !== "lists") {
          switchTab("lists");
        }
        await openList(id);
      } else if (action === "open-auth") {
        openAuth("login");
      } else if (action === "set-status") {
        await setStatus(el.dataset.status);
      } else if (action === "pick-score") {
        state.selectedScore = Number(el.dataset.score);
        document.querySelectorAll(".star-btn").forEach((b) => {
          b.classList.toggle("on", Number(b.dataset.score) <= state.selectedScore);
        });
      } else if (action === "submit-rating") {
        await submitRating();
      } else if (action === "delete-rating") {
        await deleteRating();
      } else if (action === "submit-review") {
        await submitReview();
      } else if (action === "focus-review-edit") {
        focusReviewEdit();
      } else if (action === "delete-review") {
        await deleteReview(el.dataset.id);
      } else if (action === "like-review") {
        await toggleLike(el.dataset.id);
      } else if (action === "follow-user") {
        await followUser(el.dataset.id, el);
      } else if (action === "unfollow-user") {
        await unfollowUser(el.dataset.id);
      } else if (action === "add-list-item") {
        await addListItem();
      } else if (action === "remove-list-item") {
        await removeListItem(el.dataset.workId);
      } else if (action === "delete-list") {
        await deleteList();
      }
    } catch (err) {
      toast(err.message || "操作失败", true);
    }
  });

  // ---------- 初始化绑定 ----------
  function bindStaticEvents() {
    document.querySelectorAll(".nav-btn").forEach((btn) => {
      btn.addEventListener("click", () => switchTab(btn.dataset.tab));
    });
    $("brandBtn").addEventListener("click", () => switchTab("works"));
    $("searchBtn").addEventListener("click", async () => {
      state.worksQuery.q = $("searchInput").value.trim();
      await loadWorks();
    });
    $("searchInput").addEventListener("keydown", async (e) => {
      if (e.key === "Enter") {
        state.worksQuery.q = $("searchInput").value.trim();
        await loadWorks();
      }
    });
    $("clearSearchBtn").addEventListener("click", async () => {
      $("searchInput").value = "";
      state.worksQuery.q = "";
      state.worksQuery.tag = "";
      renderTagBar();
      await loadWorks();
    });
    $("backToWorksBtn").addEventListener("click", () => {
      state.currentWorkId = null;
      state.currentWorkData = null;
      $("workDetailView").classList.add("hidden");
      $("worksListView").classList.remove("hidden");
      loadTagsAndWorks();
    });
    $("backToListsBtn").addEventListener("click", () => {
      state.currentListId = null;
      $("listDetailView").classList.add("hidden");
      $("listsListView").classList.remove("hidden");
      loadLists();
    });
    $("createListBtn").addEventListener("click", createList);
    $("refreshFeedBtn").addEventListener("click", loadFeed);

    $("loginTabBtn").addEventListener("click", () => setAuthTab("login"));
    $("registerTabBtn").addEventListener("click", () => setAuthTab("register"));
    $("closeAuthModal").addEventListener("click", closeAuth);
    $("authModal").addEventListener("click", (e) => {
      if (e.target === $("authModal")) closeAuth();
    });
    $("loginSubmitBtn").addEventListener("click", doLogin);
    $("registerSubmitBtn").addEventListener("click", doRegister);
    $("loginPassword").addEventListener("keydown", (e) => { if (e.key === "Enter") doLogin(); });
    $("registerPassword").addEventListener("keydown", (e) => { if (e.key === "Enter") doRegister(); });
  }

  (async function init() {
    bindStaticEvents();
    await refreshUser();
    switchTab("works");
  })();
})();
