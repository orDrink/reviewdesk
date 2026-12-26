"use strict";

// Home, deadlines and library use the same filter predicates and work links.
const deskFilters = {
  all: "全部稿件", open: "待处理", overdue: "已逾期", week: "7 天内到期",
  undated: "未设期限", awaiting_pdf: "待补 PDF", drafted: "已有意见",
  inbox: "待审稿", reviewing: "审稿中", submitted: "已完成／已提交", archived: "已归档", recovery: "有本机暂存",
};

function matchesDeskFilter(item, filter) {
  if (filter === "all" || filter === item.status) return true;
  if (filter === "recovery") return Boolean(item.recovery_count);
  if (!isOpen(item)) return false;
  switch (filter) {
    case "open": return true;
    case "awaiting_pdf": return item.awaiting_pdf;
    case "overdue": return nearestDeadlineDays(item) < 0;
    case "week": return nearestDeadlineDays(item) >= 0 && nearestDeadlineDays(item) <= 7;
    case "undated": return !deadlinesOf(item).length;
    case "drafted": return Boolean(item.review_updated_at);
    default: return false;
  }
}

function latestChange(item) {
  return [item.review_updated_at, item.updated_at, item.created_at].filter(Boolean).sort().at(-1) || "";
}

function compareDue(a, b) {
  return Number(isOpen(b)) - Number(isOpen(a)) ||
    (isOpen(a) && nearestDeadlineDays(a) - nearestDeadlineDays(b)) ||
    latestChange(b).localeCompare(latestChange(a));
}

function workLink(item) {
  if (item.recovery_count) return ["核对意见", "report", "edit"];
  if (item.has_final_review && !isOpen(item)) return ["查看定稿", "report", "check"];
  if (item.awaiting_pdf && isOpen(item)) return ["补传主稿", "pdf", "upload"];
  if (item.review_updated_at) return [isOpen(item) ? "核对意见" : "查看意见", "report", "message"];
  if (item.main_pages) return [item.reading_page ? "继续阅读" : "阅读原稿", "pdf", "file"];
  return ["查看材料", "materials", "layers"];
}

function recordDates(item) {
  const dates = deadlinesOf(item).sort((a, b) => a.date.localeCompare(b.date));
  if (!dates.length) return '<span class="muted small">未设期限</span>';
  return dates.map(({date, label}) => {
    const n = daysUntil(date);
    const near = isOpen(item) && n <= 7;
    const relative = n < 0 ? `逾期 ${-n} 天` : n === 0 ? "今天" : n === 1 ? "明天" : `${n} 天后`;
    const stamp = date.slice(0, 4) === localDate().slice(0, 4) ? date.slice(5) : date;
    return `<div class="record-date" data-tone="${near ? (n < 0 ? "late" : "soon") : ""}">
      <span>${label} <time datetime="${html(date)}">${html(stamp)}</time></span>${near ? `<strong>${relative}</strong>` : ""}</div>`;
  }).join("");
}

function deskRows(items) {
  return `<ul class="desk-rows">${items.map(item => {
    const [action, tab, symbol] = workLink(item);
    const title = item.title || "未命名稿件";
    const meta = [item.journal, item.manuscript_number,
      item.reading_page && `读至第 ${item.reading_page} / ${item.main_pages} 页`,
      item.annotation_count && `${item.annotation_count} 条批注`].filter(Boolean);
    return `<li class="desk-row">
      <div class="desk-record">
        <a class="desk-title" href="${manuscriptURL(item.id, item.main_pages || item.awaiting_pdf ? "pdf" : tab)}" title="${html(title)}">${html(title)}</a>
        <div class="desk-meta">${statusLabel(item.status, item.has_final_review)}${item.recovery_count ? '<span class="local-copy">有本机暂存</span>' : ""}${meta.map(value => `<span>${html(value)}</span>`).join("")}</div>
      </div>
      <div class="desk-dates">${recordDates(item)}</div>
      <a class="button work-action" href="${manuscriptURL(item.id, tab)}" aria-label="${action} · ${html(title)}">${icon(symbol, 16)}${action}</a>
    </li>`;
  }).join("")}</ul>`;
}

function deskIntro() {
  return `<section class="home-intro first-use" aria-labelledby="home-title">
    <div class="home-intro-copy"><h1 id="home-title">开始第一篇审稿</h1>
      <p>手边只有邀请邮件也可以先建档，之后再补传原稿。</p>
      <div class="home-intro-actions">${button("导入审稿材料", "import", "upload", "primary")}
        <a class="home-link" href="#settings?section=workspace">打开已有稿件库</a></div>
    </div><figure class="home-study" aria-hidden="true"><img src="/assets/cyanotype-study.webp" alt="" fetchpriority="high"></figure>
  </section>
  <section class="first-steps" aria-label="手工审稿流程">
    <div>${icon("calendar", 22)}<h2>核对期限</h2><p>导入 PDF 或粘贴通知。分别核对邀请回复日与审稿截止日，可导出到日历。</p></div>
    <div>${icon("search", 22)}<h2>查原文，记批注</h2><p>在 PDF 中按 Ctrl + F 查找文字，框选原文记录问题。下次打开会回到上次阅读的页码。</p></div>
    <div>${icon("message", 22)}<h2>整理意见</h2><p>从模板起草，检查给作者和编辑的内容。到期刊系统提交后，再回这里记录定稿。</p></div>
  </section><p class="first-local">${icon("check", 16)} 手工审稿无需配置模型。启用 AI 前，请先确认期刊允许的使用范围。</p>`;
}

function overview() {
  const items = state.manuscripts;
  if (!items.length) return deskIntro();
  const active = items.filter(isOpen).sort(compareDue);
  const count = filter => active.filter(row => matchesDeskFilter(row, filter)).length;
  const unfinished = items.filter(item => item.recovery_count).length;
  const late = count("overdue");
  const today = active.filter(row => nearestDeadlineDays(row) === 0).length;
  const soon = count("week") - today;
  const metrics = [["open", "待处理", active.length, "layers"], ["overdue", "已逾期", late, "clock"],
    ["week", "7 天内到期", soon + today, "calendar"], ["awaiting_pdf", "待补 PDF", count("awaiting_pdf"), "upload"]];
  const summary = [late && `${late} 篇已逾期`, today && `${today} 篇今天到期`,
    soon && `${soon} 篇将在未来七天内到期`].filter(Boolean);
  const day = new Intl.DateTimeFormat("zh-CN", {year:"numeric", month:"long", day:"numeric", weekday:"long"}).format(new Date());
  const filter = state.queueFilter || "open";
  const shown = active.filter(item => matchesDeskFilter(item, filter));
  const controls = metrics.map(([key, label, n, symbol]) => `<button type="button" data-action="queue-filter" data-value="${key}"
    aria-pressed="${key === filter}" class="queue-filter">${icon(symbol, 17)}<span>${label}</span><strong>${n}</strong></button>`).join("");
  return `<section class="desk-banner" aria-labelledby="home-title">
    <div><time datetime="${localDate()}">${day}</time><h1 id="home-title">审稿工作台</h1>
      <p>${summary.length ? summary.join("，") + "。" : active.length ? "近期没有截止任务。" : "待办已清空。可在稿件库查看历史记录。"}</p>
    </div><img src="/assets/cyanotype-study.webp" alt="" fetchpriority="high" draggable="false"></section>
    <div class="home-dashboard">
      <section class="panel home-queue" aria-labelledby="queue-title">
        <header class="panel-header"><h2 id="queue-title">审稿待办</h2><a class="home-link" href="#library">全部稿件 (${items.length}) ${icon("chevronRight",14)}</a></header>
        ${unfinished ? `<a class="recovery-link" href="#library?filter=recovery">${icon("edit",16)} ${unfinished} 篇稿件有本机暂存，查看记录 ${icon("chevronRight",14)}</a>` : ""}
        <div class="queue-filters" role="group" aria-label="筛选待办">${controls}</div>
        <div id="queue-results" aria-live="polite">
        ${shown.length ? deskRows(shown.slice(0, 7)) : empty("当前分类没有待办", "", "check", filter !== "open" ? '<button type="button" data-action="queue-filter" data-value="open" class="button">全部待处理</button>' : "")}
        ${shown.length > 7 ? `<a class="queue-more" href="#library?filter=${filter}">查看全部 ${shown.length} 篇 ${icon("chevronRight",14)}</a>` : ""}
        </div></section>
      <aside class="desk-aside">${calendarPanel(active, true)}
        <div class="desk-shortcuts"><a href="#library?filter=drafted">${icon("edit",16)}已有意见 <b>${count("drafted")}</b></a>
        <a href="#library?filter=undated">${icon("clock",16)}未设期限 <b>${count("undated")}</b></a></div>
      </aside>
    </div>`;
}

function filteredManuscripts() {
  const terms = state.search.trim().toLowerCase().split(/\s+/);
  const items = state.manuscripts.filter(item => {
    if (!matchesDeskFilter(item, state.filter)) return false;
    const data = [item.title, item.journal, item.manuscript_number, authorText(item.authors),
      item.keywords, item.affiliations, item.doi, item.tags].join(" ").toLowerCase();
    return terms.every(word => data.includes(word));
  });
  if (state.sort === "title") return items.sort((a, b) => String(a.title).localeCompare(String(b.title), "zh-CN"));
  if (state.sort === "recent") return items.sort((a, b) => latestChange(b).localeCompare(latestChange(a)));
  return items.sort(compareDue);
}

function libraryResults() {
  const items = filteredManuscripts();
  const reset = state.search || state.filter !== "all" || state.sort !== "due";
  return `<div class="result-count"><span role="status">显示 ${items.length} / ${state.manuscripts.length} 篇</span>
    ${reset ? '<button type="button" class="text-button" data-action="reset-library">重置筛选</button>' : ""}</div>
    ${items.length ? deskRows(items) : state.manuscripts.length ? empty("没有符合条件的稿件", "可减少关键词或重置筛选。", "search")
    : empty("稿件库为空", "导入原稿或邀请邮件后，可在这里按期刊、稿号和状态查找。", "library", button("导入材料", "import", "plus"))}`;
}

function library() {
  return `${heading("稿件库", "输入多个关键词，用空格分隔。")}<section class="panel desk-library">
    <header class="panel-header"><div class="filters"><label class="field search-field">${icon("search", 17)}
    <input id="library-search" type="search" aria-label="搜索稿件" placeholder="标题、期刊、稿号、作者、关键词、标签或 DOI" value="${html(state.search)}"></label>
    <select id="library-filter" aria-label="按状态筛选">${options(deskFilters, state.filter)}</select>
    <select id="library-sort" aria-label="稿件排序">${options({due:"按截止日期",recent:"按最近更新",title:"按稿件标题"},state.sort)}</select></div></header>
    <div id="library-results">${libraryResults()}</div></section>`;
}

function deadlines() {
  const open = state.manuscripts.filter(isOpen).sort(compareDue);
  const dated = open.filter(item => deadlinesOf(item).length);
  const missing = open.length - dated.length;
  const groups = [["overdue", "已逾期"], ["week", "7 天内到期"], ["later", "后续安排"]].map(([key, label]) => {
    const rows = dated.filter(item => key === "later" ? nearestDeadlineDays(item) > 7 : matchesDeskFilter(item, key));
    return rows.length ? `<section class="panel"><header class="panel-header"><h2>${label}</h2><span class="muted small">${rows.length} 篇</span></header>${deskRows(rows)}</section>` : "";
  });
  return `${heading("截止日期", "按每篇稿件最近的期限分组，待答复邀请同时显示回复日和审稿截止日。")}
    <div class="home-dashboard"><div class="desk-aside">
      ${missing ? `<a class="undated-link" href="#library?filter=undated">${icon("clock",16)} 还有 ${missing} 篇未设期限，前往核对 ${icon("chevronRight",16)}</a>` : ""}
      ${dated.length ? groups.join("") : empty("暂无已设置的期限", "在稿件详情的编辑信息中设置日期。", "calendar")}
    </div>${calendarPanel(dated)}</div>`;
}
