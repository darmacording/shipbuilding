/* Daily Briefing Hub — 정적 프론트엔드 (data/*.json 렌더링) */
(() => {
  "use strict";

  const CFG = window.BRIEFING_CONFIG || {};
  const TABS = [
    { key: "hd", label: "HD현대" },
    { key: "hhiun", label: "일간조선해양" },
    { key: "economy", label: "경제뉴스" },
    { key: "editorial", label: "사설" },
  ];
  const state = { doc: null, dates: [], date: null, tab: "hd", hdFilter: "전체", ecoFilter: "전체" };
  const $ = (id) => document.getElementById(id);

  // ---------- utils ----------
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const safeUrl = (u) => (/^https?:\/\//i.test(u || "") ? u : "");
  const hm = (iso) => (iso ? iso.slice(11, 16) : "");
  const asLines = (s) => (Array.isArray(s) ? s : s ? [s] : []).filter(Boolean);

  function toast(msg, ms = 2200) {
    const t = $("toast");
    t.textContent = msg;
    t.classList.add("show");
    clearTimeout(toast._t);
    toast._t = setTimeout(() => t.classList.remove("show"), ms);
  }

  async function copy(text) {
    try {
      await navigator.clipboard.writeText(text);
    } catch {
      const ta = document.createElement("textarea");
      ta.value = text;
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      document.execCommand("copy");
      ta.remove();
    }
    toast("클립보드에 복사했습니다");
  }

  function relTime(iso) {
    if (!iso) return "";
    const d = new Date(iso);
    const diff = (Date.now() - d.getTime()) / 60000;
    if (diff < 1) return "방금";
    if (diff < 60) return `${Math.floor(diff)}분 전`;
    if (diff < 60 * 24) return `${Math.floor(diff / 60)}시간 전`;
    return `${d.getMonth() + 1}/${d.getDate()} ${hm(iso)}`;
  }

  function statusText(st) {
    switch (st.status) {
      case "COMPLETED": return `${hm(st.completed_at)} 완료`;
      case "PENDING": return st.next_retry ? `${hm(st.next_retry)} 재확인 예정` : "대기 중";
      case "ERROR": return st.next_retry ? `오류 · ${hm(st.next_retry)} 재시도` : "오류";
      case "MISSED": return "금일 미발행";
      default: return st.status;
    }
  }

  // ---------- data ----------
  async function getJSON(path) {
    const r = await fetch(`${path}?t=${Date.now()}`, { cache: "no-store" });
    if (!r.ok) throw new Error(`${path} ${r.status}`);
    return r.json();
  }

  async function loadIndex() {
    try {
      const idx = await getJSON("data/index.json");
      state.dates = idx.dates || [];
    } catch {
      state.dates = [];
    }
    const sel = $("dateSelect");
    sel.innerHTML = state.dates.map((d) => `<option value="${esc(d)}">${esc(d.slice(5).replace("-", "/"))}</option>`).join("");
    sel.hidden = state.dates.length < 2;
  }

  async function loadDoc(date) {
    try {
      state.doc = await getJSON(date ? `data/${date}.json` : "data/latest.json");
      state.date = state.doc.date;
      $("dateSelect").value = state.date;
    } catch {
      state.doc = null;
    }
    render();
  }

  // ---------- render: header ----------
  function renderHeader() {
    const doc = state.doc;
    $("dateLabel").textContent = doc ? doc.date_label : "아직 수집된 데이터가 없습니다";
    $("statusStrip").innerHTML = doc
      ? TABS.map(({ key }) => {
          const st = doc.sources[key];
          if (!st) return "";
          return `<span class="pill ${esc(st.status)}" title="${esc(st.message || "")}"><span class="dot"></span>${esc(st.label)} · ${esc(statusText(st))}</span>`;
        }).join("")
      : "";
    $("genAt").textContent = doc?.generated_at ? `마지막 수집 ${doc.generated_at.replace("T", " ").slice(0, 16)} KST` : "";
  }

  function renderTabs() {
    const doc = state.doc;
    $("tabs").innerHTML = `<div class="tabs-inner">${TABS.map(({ key, label }) => {
      const n = doc?.sources[key]?.items?.length || 0;
      return `<button class="tab" role="tab" data-tab="${key}" aria-selected="${state.tab === key}">${esc(label)}${n ? `<span class="count">${n}</span>` : ""}</button>`;
    }).join("")}</div>`;
  }

  function emptyState(st) {
    const big = {
      PENDING: "아직 오늘자 게시물이 올라오지 않았습니다",
      ERROR: "수집 중 오류가 발생했습니다",
      MISSED: "금일 미발행 또는 업데이트 대기 중",
      COMPLETED: "표시할 항목이 없습니다",
    }[st.status] || "데이터 없음";
    const sub = st.status === "PENDING" || st.status === "ERROR"
      ? (st.next_retry ? `${hm(st.next_retry)}에 자동으로 다시 확인합니다.` : "")
      : "";
    return `<div class="card empty"><div class="big">${esc(big)}</div>
      <div><span class="badge ${esc(st.status)}">${esc(statusText(st))}</span></div>
      ${sub ? `<p>${esc(sub)}</p>` : ""}
      ${st.message ? `<p style="font-size:13px">${esc(st.message)}</p>` : ""}
      <p style="font-size:12px">시도 ${st.attempts || 0}회${st.last_checked ? ` · 마지막 확인 ${hm(st.last_checked)}` : ""}</p></div>`;
  }

  function sectionHead(st, extra = "") {
    return `<div class="section-head"><span class="badge ${esc(st.status)}">${esc(statusText(st))}</span><span class="meta">${extra}</span></div>`;
  }

  function linkBtn(url, label = "원문 보기") {
    const u = safeUrl(url);
    return u ? `<a class="act primary" href="${esc(u)}" target="_blank" rel="noopener noreferrer">${esc(label)} ↗</a>` : "";
  }

  function copyBtn(i) {
    return `<button class="act" type="button" data-copy="${i}">복사</button>`;
  }

  // 복사용 텍스트를 인덱스로 보관 (HTML 속성에 긴 텍스트를 넣지 않음)
  let copyBuf = [];
  const reg = (text) => (copyBuf.push(text), copyBuf.length - 1);

  // ---------- render: tabs ----------
  function renderHD(st) {
    const items = st.items || [];
    const counts = {};
    items.forEach((it) => (it.tags || ["HD현대"]).forEach((t) => (counts[t] = (counts[t] || 0) + 1)));
    const tags = ["전체", ...Object.keys(counts).sort((a, b) => counts[b] - counts[a])];
    if (!tags.includes(state.hdFilter)) state.hdFilter = "전체";
    const shown = state.hdFilter === "전체" ? items : items.filter((it) => (it.tags || []).includes(state.hdFilter));
    const fmt = (it) => `■ ${it.title}${it.press ? ` (${it.press})` : ""}\n${asLines(it.summary).map((l) => ` - ${l}`).join("\n")}\n${it.url}`;
    const all = reg(`[HD현대 그룹 뉴스] ${state.doc.date_label}\n\n` + shown.map(fmt).join("\n\n"));
    const summ = st.meta?.summarizer ? ` · 요약: ${esc(st.meta.summarizer)}` : "";
    return sectionHead(st, `${shown.length}건${summ} <button class="act" data-copy="${all}" type="button">목록 전체 복사</button>`)
      + `<div class="chips">${tags.map((t) => `<button class="chip" data-hd="${esc(t)}" aria-pressed="${t === state.hdFilter}">${esc(t)}${t === "전체" ? ` ${items.length}` : ` ${counts[t]}`}</button>`).join("")}</div>`
      + shown.map((it) => `
        <article class="card">
          <div class="sub">${(it.tags || []).map((t) => `<span class="tag">${esc(t)}</span>`).join("")}
            <span>${esc(it.press || "")}</span><span>${esc(relTime(it.published))}</span></div>
          <h3><a href="${esc(safeUrl(it.url))}" target="_blank" rel="noopener noreferrer">${esc(it.title)}</a></h3>
          <ul class="lines">${asLines(it.summary).map((l) => `<li>${esc(l)}</li>`).join("")}</ul>
          ${it.related?.length ? `<details class="related"><summary>같은 내용 기사 ${it.related.length}건</summary><ul>${it.related.map((r) => `<li><a href="${esc(safeUrl(r.url))}" target="_blank" rel="noopener noreferrer">${esc(r.title)}</a> ${esc(r.press || "")}</li>`).join("")}</ul></details>` : ""}
          <div class="actions">${linkBtn(it.url)}${copyBtn(reg(fmt(it)))}</div>
        </article>`).join("");
  }

  function renderHHIUN(st) {
    const board = st.meta?.board_url || "https://www.hhiun.or.kr/board/SilBoard/";
    return sectionHead(st, `<a href="${esc(board)}" target="_blank" rel="noopener noreferrer">원본 게시판 바로가기 ↗</a>`)
      + (st.items || []).map((it) => `
        <article class="card">
          <h3>${esc(it.title)}</h3>
          ${it.body ? `<div class="body clamp" data-clamp>${esc(it.body)}</div><button class="act" type="button" data-expand style="margin-top:6px">전체 보기</button>` : ""}
          ${(it.images || []).map((src, n) => `<a href="${esc(safeUrl(src))}" target="_blank" rel="noopener noreferrer"><img class="figure" loading="lazy" src="${esc(safeUrl(src))}" alt="${esc(it.title)} ${n + 1}면"></a>`).join("")}
          ${it.attachments?.length ? `<div class="files">${it.attachments.map((f) => `<a href="${esc(safeUrl(f.url))}" target="_blank" rel="noopener noreferrer">📎 ${esc(f.name)}</a>`).join("")}</div>` : ""}
          <div class="actions">${linkBtn(it.url, "원문 게시글")}${copyBtn(reg(`${it.title}\n${it.url}`))}</div>
        </article>`).join("");
  }

  function renderEconomy(st) {
    const items = st.items || [];
    const cats = [...new Set(items.map((i) => i.category || "기타"))];
    if (!["전체", ...cats].includes(state.ecoFilter)) state.ecoFilter = "전체";
    const origin = st.meta?.origin;
    const head = sectionHead(st, `${items.length}건${origin ? ` · <a href="${esc(safeUrl(origin))}" target="_blank" rel="noopener noreferrer">원본 앱 ↗</a>` : ""}`)
      + (cats.length > 1 ? `<div class="chips">${["전체", ...cats].map((c) => `<button class="chip" data-eco="${esc(c)}" aria-pressed="${c === state.ecoFilter}">${esc(c)}</button>`).join("")}</div>` : "");
    return head + cats.filter((c) => state.ecoFilter === "전체" || c === state.ecoFilter).map((c) => `
      ${cats.length > 1 ? `<div class="cat-title">${esc(c)}</div>` : ""}
      ${items.filter((i) => (i.category || "기타") === c).map((it) => `
        <article class="card">
          ${it.press || it.published ? `<div class="sub"><span>${esc(it.press || "")}</span><span>${esc((it.published || "").slice(-5))}</span></div>` : ""}
          <h3>${safeUrl(it.url) ? `<a href="${esc(it.url)}" target="_blank" rel="noopener noreferrer">${esc(it.title)}</a>` : esc(it.title)}</h3>
          ${asLines(it.summary).length ? `<ul class="lines">${asLines(it.summary).map((l) => `<li>${esc(l)}</li>`).join("")}</ul>` : ""}
          <div class="actions">${linkBtn(it.url)}${copyBtn(reg(`${it.title}\n${asLines(it.summary).join("\n")}\n${it.url || ""}`.trim()))}</div>
        </article>`).join("")}`).join("");
  }

  function renderEditorial(st) {
    const blog = st.meta?.blog_url;
    return sectionHead(st, blog ? `<a href="${esc(safeUrl(blog))}" target="_blank" rel="noopener noreferrer">원문 블로그 ↗</a>` : "")
      + (st.items || []).map((it) => `
        <article class="card">
          <div class="sub"><span>${esc(relTime(it.published))}</span></div>
          <h3>${esc(it.title)}</h3>
          <div class="body clamp" data-clamp>${esc(it.body || it.summary || "")}</div>
          <button class="act" type="button" data-expand style="margin-top:6px">전체 보기</button>
          <div class="actions">${linkBtn(it.mobile_url || it.url, "원문 블로그")}${copyBtn(reg(`${it.title}\n\n${it.body || it.summary || ""}\n\n${it.url}`))}</div>
        </article>`).join("");
  }

  const RENDER = { hd: renderHD, hhiun: renderHHIUN, economy: renderEconomy, editorial: renderEditorial };

  function renderMain() {
    copyBuf = [];
    const doc = state.doc;
    if (!doc) {
      $("main").innerHTML = `<div class="card empty"><div class="big">아직 수집된 데이터가 없습니다</div><p>첫 수집은 매일 09:00(KST)에 실행됩니다. 「지금 업데이트」로 바로 실행할 수 있습니다.</p></div>`;
      return;
    }
    const st = doc.sources[state.tab];
    const hasItems = st?.items?.length;
    $("main").innerHTML = !st ? "" : hasItems ? RENDER[state.tab](st) : emptyState(st);
    // 길지 않은 본문은 '전체 보기' 숨김
    document.querySelectorAll("[data-clamp]").forEach((el) => {
      const btn = el.nextElementSibling;
      if (btn?.hasAttribute("data-expand") && el.scrollHeight <= el.clientHeight + 4) btn.remove();
    });
  }

  function render() {
    renderHeader();
    renderTabs();
    renderMain();
  }

  // ---------- events ----------
  document.addEventListener("click", (e) => {
    const t = e.target.closest("button");
    if (!t) return;
    if (t.dataset.tab) {
      state.tab = t.dataset.tab;
      history.replaceState(null, "", `#${state.tab}`);
      localStorage.setItem("briefing.tab", state.tab);
      renderTabs();
      renderMain();
      window.scrollTo({ top: 0 });
    } else if (t.dataset.hd !== undefined) {
      state.hdFilter = t.dataset.hd;
      renderMain();
    } else if (t.dataset.eco !== undefined) {
      state.ecoFilter = t.dataset.eco;
      renderMain();
    } else if (t.dataset.copy !== undefined) {
      copy(copyBuf[+t.dataset.copy] || "");
    } else if (t.hasAttribute("data-expand")) {
      const body = t.previousElementSibling;
      const open = body.classList.toggle("clamp");
      t.textContent = open ? "전체 보기" : "접기";
    }
  });

  $("dateSelect").addEventListener("change", (e) => loadDoc(e.target.value));

  $("refreshBtn").addEventListener("click", async () => {
    const btn = $("refreshBtn");
    let key = localStorage.getItem("briefing.adminKey");
    if (!key) {
      key = prompt("관리자 키를 입력하세요 (이 기기에 저장됩니다)");
      if (!key) return;
    }
    btn.disabled = true;
    try {
      const r = await fetch("api/refresh", { method: "POST", headers: { "x-admin-key": key } });
      if (r.status === 401) {
        localStorage.removeItem("briefing.adminKey");
        toast("관리자 키가 올바르지 않습니다");
      } else if (r.ok) {
        localStorage.setItem("briefing.adminKey", key);
        toast("업데이트를 요청했습니다. 2~3분 후 자동 반영됩니다.", 3500);
        setTimeout(refreshLatest, 150000);
      } else if (r.status === 404 || r.status === 405 || r.status === 500) {
        // 서버 함수가 없거나 환경변수 미설정(500) → GitHub Actions 수동 실행 페이지로
        if (CFG.actionsUrl) window.open(CFG.actionsUrl, "_blank", "noopener");
      } else {
        toast(`요청 실패 (${r.status})`);
      }
    } catch {
      if (CFG.actionsUrl) window.open(CFG.actionsUrl, "_blank", "noopener");
    } finally {
      btn.disabled = false;
    }
  });

  async function refreshLatest() {
    if (document.hidden) return;
    const viewingLatest = !state.date || state.date === state.dates[0];
    await loadIndex();
    if (viewingLatest) await loadDoc();
  }

  // ---------- boot ----------
  const hash = location.hash.slice(1);
  state.tab = TABS.some((t) => t.key === hash) ? hash : localStorage.getItem("briefing.tab") || "hd";
  if (!TABS.some((t) => t.key === state.tab)) state.tab = "hd";
  loadIndex().then(() => loadDoc());
  setInterval(refreshLatest, (CFG.pollMinutes || 5) * 60000);
  window.addEventListener("hashchange", () => {
    const h = location.hash.slice(1);
    if (TABS.some((t) => t.key === h) && h !== state.tab) {
      state.tab = h;
      renderTabs();
      renderMain();
    }
  });
  document.addEventListener("visibilitychange", () => !document.hidden && refreshLatest());
})();
