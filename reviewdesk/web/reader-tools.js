"use strict";

const readerTools = (() => {
  let find = null;
  const pending = new Map();

  function page(file) {
    return pending.get(file?.id)?.page || file?.reading_page || 1;
  }

  async function flush(fileId) {
    const entry = pending.get(fileId);
    if (!entry || entry.saving) return;
    clearTimeout(entry.timer);
    entry.saving = true;
    const number = entry.page;
    try {
      await api(`${fileAPI(fileId)}/reading-page`, {method:"PUT", body:{page:number}, keepalive:true});
      entry.file.reading_page = number;
    } catch {
      if (!document.hidden) toastMessage("未能记住当前页码。可继续阅读，翻页后会重试。", true);
    } finally {
      entry.saving = false;
      if (entry.page === number) pending.delete(fileId);
      else flush(fileId);
    }
  }

  function remember(file, number) {
    // Avoid a write just because the first page was displayed.
    if (page(file) === number) return;
    const entry = pending.get(file.id) || {};
    pending.set(file.id, entry);
    clearTimeout(entry.timer);
    entry.page = number;
    entry.file = file;
    entry.timer = setTimeout(() => flush(file.id), 650);
  }

  function flushAll() {
    for (const id of pending.keys()) flush(id);
  }
  window.addEventListener("pagehide", flushAll);
  document.addEventListener("visibilitychange", () => { if (document.hidden) flushAll(); });

  function leave() {
    flushAll();
    find = null;
  }

  function bar(file) {
    if (find?.fileId !== file.id) find = null;
    return `<form id="pdf-find" role="search" aria-label="在当前 PDF 中查找"${find ? "" : " hidden"}>
      <div class="find-controls"><input type="search" maxlength="160" autocomplete="off" spellcheck="false" aria-label="查找原文"
        placeholder="输入文字，按 Enter 查找" value="${html(find?.query)}" required>
        <button class="button primary" type="submit">查找</button>
        <span class="find-count" role="status"></span>
        ${iconButton("上一处命中页", "find-prev", "chevronUp", true)}
        ${iconButton("下一处命中页", "find-next", "chevronDown", true)}
        ${iconButton("关闭查找", "find-close", "close")}
      </div><div class="find-preview"></div></form>`;
  }

  function open() {
    const form = document.getElementById("pdf-find");
    if (!form) return;
    form.hidden = false;
    const input = form.querySelector("input");
    input.focus();
    input.select();
  }

  function paint(sheet, file, number) {
    if (!find?.rects || find.fileId !== file.id || find.pages[find.index]?.page !== number ||
        sheet.querySelector(".find-highlight")) return;
    for (const rect of find.rects) {
      const mark = document.createElement("span");
      mark.className = "find-highlight";
      mark.style.cssText = rectStyle(rect);
      mark.ariaHidden = "true";
      sheet.append(mark);
    }
  }

  function clearMarks() {
    document.querySelectorAll(".find-highlight").forEach(mark => mark.remove());
  }

  function show(form) {
    const current = find?.pages[find.index];
    const total = find?.pages.length || 0;
    const count = form.querySelector(".find-count");
    const preview = form.querySelector(".find-preview");
    form.querySelectorAll("[data-action^=find-]:not([data-action=find-close])").forEach(b => b.disabled = total < 2);
    count.textContent = !find ? "" : current ? `${find.index + 1} / ${total} 页命中` : "未找到";
    preview.innerHTML = current ? `<strong>第 ${current.page} 页</strong> ${html(current.before)}<mark>${html(current.match)}</mark>${html(current.after)}` : "";
    if (find) {
      const info = document.createElement("span");
      info.textContent = ` 已查 ${find.text_pages} / ${find.total_pages} 页的本机提取文字。${find.text_pages < find.total_pages ? "无文字或未提取的页面需人工核对。" : ""}`;
      preview.append(info);
    }
  }

  async function jump(form, step) {
    const current = find;
    if (!current?.pages.length) return;
    current.index = (current.index + step + current.pages.length) % current.pages.length;
    const number = current.pages[current.index].page;
    current.rects = null;
    clearMarks();
    show(form);
    setPage(number);
    const view = readerView();
    if (!view || view.file.id !== current.fileId) return;
    try {
      const result = await api(`${fileAPI(current.fileId)}/find`, {method:"POST", body:{query:current.query, page:number}});
      if (find !== current || current.pages[current.index].page !== number || readerView() !== view) return;
      current.rects = result.rects;
      const sheet = view.pages[number - 1];
      if (view.mounted.has(number)) paint(sheet, view.file, number);
      const rect = current.rects[0];
      if (rect && state.page === number) {
        const offset = Math.max(0, rect[1] - .3 * view.viewport.clientHeight / sheet.offsetHeight);
        setReaderPosition(view, number, offset, Math.max(0, rect[0] - .15));
      }
    } catch {
      if (current === find) toastMessage("已跳到命中页，暂时无法高亮原文。");
    }
  }

  function bind(view) {
    const form = document.getElementById("pdf-find");
    const input = form.querySelector("input");
    const fileId = view.file.id;
    let request = 0;
    function reset(close) {
      ++request;
      find = null;
      clearMarks();
      show(form);
      if (close) {
        form.hidden = true;
        document.querySelector('[data-action="find-text"]')?.focus({preventScroll:true});
      }
    }
    show(form);
    input.addEventListener("input", () => reset(false));
    form.addEventListener("keydown", event => {
      if (event.key === "Escape") {
        event.preventDefault(); event.stopPropagation(); reset(true);
      } else if (event.key === "Enter" && event.shiftKey && find) {
        event.preventDefault(); jump(form, -1);
      }
    });
    form.addEventListener("submit", async event => {
      event.preventDefault();
      const query = input.value.trim();
      if (!query) { input.focus(); return; }
      if (query === find?.query && find.pages.length) { jump(form, 1); return; }
      const ticket = ++request;
      const count = form.querySelector(".find-count");
      count.textContent = "正在查找…";
      try {
        const data = await api(`${fileAPI(fileId)}/find`, {method:"POST", body:{query}});
        if (request !== ticket || !form.isConnected || readerView() !== view) return;
        find = {...data, fileId, query, index:0};
        show(form);
        if (data.pages.length) await jump(form, 0);
      } catch (error) {
        if (request === ticket && form.isConnected) count.textContent = error.message;
      }
    });
    form.querySelector("[data-action=find-close]").onclick = () => reset(true);
    form.querySelector("[data-action=find-prev]").onclick = () => jump(form, -1);
    form.querySelector("[data-action=find-next]").onclick = () => jump(form, 1);
  }

  return {open, bar, bind, paint, page, remember, leave};
})();
