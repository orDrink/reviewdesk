"use strict";

// Inspect the actual text of this version, including live edits. Selection settings
// and model fields may belong to a different draft and are never merged here.
async function reviewHandoff() {
  const artifact = state.artifact;
  if (!artifact || artifact.id !== state.artifactId || state.tab !== "report") return;
  const final = artifact.kind === "final_review";
  const saved = artifact.data?.markdown ?? artifact.markdown ?? "";
  const markdown = state.drafts.get(artifact.id) ?? saved;
  if (!markdown.trim()) throw new Error("请先填写审稿意见。");
  const changed = activeReviewSession()?.dirty?.size;
  const version = document.querySelector("#artifact-select")?.selectedOptions[0]?.textContent || "";
  const snapshot = final ? "只读定稿" : markdown !== saved ? "含未保存修订" : "已保存草稿";
  modal("提交前检查", '<div id="review-handoff" role="region" aria-label="提交前检查"><p role="status">正在本机检查正文…</p></div>');
  const root = dialog.querySelector("#review-handoff");
  dialog.addEventListener("close", () => root.remove(), {once: true});
  const current = () => root.isConnected && dialog.open && state.artifact?.id === artifact.id;
  let result;
  try {
    result = await api("/api/review-handoff", {method: "POST", body: {markdown}});
  } catch (error) {
    if (current()) root.querySelector("p").textContent = `无法检查正文。${error.message}`;
    return;
  }
  if (!current()) return;
  const checks = result.checks.map(item => {
    const count = item.count > 1 ? `（${item.count} 处）` : "";
    const position = item.line && !final
      ? `<button type="button" class="text-button" data-handoff-line="${Number(item.line)}">定位第 ${Number(item.line)} 行</button>`
      : item.line ? `第 ${Number(item.line)} 行` : "";
    return `<li>${html(item.label)}${count} ${position}</li>`;
  });
  if (changed) checks.unshift("<li>候选勾选或起草设置已更改。如需采用这些改动，请先生成新草稿。</li>");
  root.innerHTML = `
    <p class="hint handoff-source"><strong>${snapshot}</strong> ${html(version)}</p>
    ${checks.length ? `<ul class="handoff-checks">${checks.join("")}</ul>` : ""}
    <div class="handoff-grid">
      <section aria-labelledby="handoff-author-title">
        <header><h3 id="handoff-author-title">给作者</h3>
          <select id="handoff-format" aria-label="作者意见复制格式"><option value="author">纯文本</option><option value="author_markdown">Markdown</option></select>
          <button type="button" class="button primary" id="handoff-copy-author">复制作者意见</button>
        </header>
        <textarea id="handoff-author" readonly spellcheck="false" aria-labelledby="handoff-author-title" placeholder="未识别到作者意见"></textarea>
        <div class="hint handoff-feedback"><span id="handoff-size"></span><span role="status" id="handoff-author-status"></span></div>
      </section>
      <section aria-labelledby="handoff-editor-title">
        <header><h3 id="handoff-editor-title">仅给编辑</h3>
          ${result.editor ? '<button type="button" class="text-button" id="handoff-reveal" aria-expanded="false" aria-controls="handoff-private">显示保密内容</button>' : ""}
        </header>
        <div id="handoff-shield">${result.editor
          ? "已从作者版移除标明的保密内容。请展开核对分段，再粘贴到期刊的编辑专阅栏。"
          : "未识别到保密段落。如需单独给编辑留言，请在正文中另起一行写“## 给编辑的保密意见”，再填写内容。"}</div>
        <div id="handoff-private" hidden>
          <textarea id="handoff-editor" readonly spellcheck="false" aria-labelledby="handoff-editor-title"></textarea>
          <div class="handoff-feedback"><button type="button" class="button" id="handoff-copy-editor">复制编辑专阅内容</button>
            <span class="hint" id="handoff-editor-status" role="status"></span>
          </div>
        </div>
      </section>
    </div>
    <div class="handoff-footer">
      <p class="hint">仅在本机按标题和文字标记检查。未标明的保密内容可能留在作者版，请逐段核对。</p>
      <button type="button" class="button" id="handoff-return">${final ? "返回定稿" : "返回编辑"}</button>
    </div>`;

  const get = id => root.querySelector("#handoff-" + id);
  function showAuthor() {
    const value = result[get("format").value];
    get("author").value = value.trim() ? value : "";
    get("author-status").textContent = "";
    get("size").textContent = `${Array.from(value.trim()).length.toLocaleString("zh-CN")} 字符`;
    get("copy-author").disabled = !value.trim();
  }
  showAuthor();
  get("format").addEventListener("change", showAuthor);
  get("reveal")?.addEventListener("click", () => {
    const reveal = get("private").hidden;
    get("shield").hidden = reveal;
    get("private").hidden = !reveal;
    get("reveal").setAttribute("aria-expanded", String(reveal));
    get("reveal").textContent = reveal ? "收起保密内容" : "显示保密内容";
    get("editor").value = reveal ? result.editor : "";
    get("editor-status").textContent = "";
  });

  for (const target of ["author", "editor"]) {
    get("copy-" + target).addEventListener("click", async () => {
      const field = get(target);
      const value = field.value;
      if (!current() || !value.trim()) return;
      const status = get(target + "-status");
      get("editor-status").textContent = get("author-status").textContent = "";
      try {
        await navigator.clipboard.writeText(value);
        if (current() && field.value === value) {
          status.textContent = target === "author" ? "已复制作者意见" : "已复制，仅供编辑";
        }
      } catch {
        if (!current() || field.value !== value) return;
        field.focus();
        field.select();
        status.textContent = "已选中，请按 Ctrl+C 复制";
      }
    });
  }

  function returnToReview(line) {
    dialog.close();
    if (final || state.artifact?.id !== artifact.id) return;
    const details = document.querySelector("#report-editor-toggle");
    const field = details?.querySelector("#report-markdown");
    if (!field) return;
    details.open = true;
    if (line && field.value === markdown.replace(/\r\n?/g, "\n")) {
      const lines = field.value.split("\n");
      const start = lines.slice(0, line - 1).join("\n").length + (line > 1 ? 1 : 0);
      field.setSelectionRange(start, start + (lines[line - 1]?.length || 0));
    }
    field.focus({preventScroll: true});
    field.scrollIntoView({block: "center"});
  }
  get("return").addEventListener("click", () => returnToReview());
  for (const control of root.querySelectorAll("[data-handoff-line]")) {
    control.addEventListener("click", () => returnToReview(Number(control.dataset.handoffLine)));
  }
}
