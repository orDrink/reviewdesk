"use strict";

// External reports stay in this dialog until the reviewer confirms a new version.
function externalReviewModal(seed = null) {
  const ticket = routeTicket;
  const endpoint = `${manuscriptAPI()}/external-review`;
  const pdfs = pdfFiles();
  const defaultFile = seed?.report ? (pdfs.find(f => f.id === seed.file_id) || latestMainFile(pdfs) || pdfs[0])?.id || "" : currentPdf()?.id || "";
  const labelFile = f => [f.name, materialLabel(f), `${f.page_count} 页`].filter(Boolean).join(" · ");
  const lifetime = new AbortController();
  const {signal} = lifetime;
  let settings, snapshot, report, busy = false, edited = false, promptRequest = 0, settingsRequest = 0;

  modal("导入外部审稿", `<div id="external-review">
    <nav class="ext-steps" aria-label="导入步骤">
      <button type="button" id="ext-input-tab" aria-controls="ext-input" aria-pressed="true"><b>1</b>粘贴报告</button>
      <button type="button" id="ext-check-tab" aria-controls="ext-review" aria-pressed="false" disabled><b>2</b>核对意见</button>
      <button type="button" id="ext-prompt-tab" aria-controls="ext-template" aria-pressed="false">${icon("spark",16)}外部 AI 提示词</button>
    </nav>
    <section id="ext-input" class="ext-view" aria-labelledby="ext-input-tab">
      <div class="ext-grid">
        <label class="form-field">对应的 PDF
          <select id="ext-file">${pdfs.map(f => option(f.id, labelFile(f), defaultFile)).join("")}
            ${option("", "不关联 PDF，仅导入意见", defaultFile)}</select></label>
        <label class="form-field">报告来源（选填）
          <input type="text" id="ext-source" maxlength="80" autocomplete="off" placeholder="工具名称或模型版本"></label>
      </div>
      <label class="form-field"><span class="ext-row">审稿报告<span id="ext-count" class="control-hint"></span></span>
        <textarea id="ext-text" spellcheck="false" autocomplete="off" placeholder="在这里粘贴外部 AI 的整体评价和逐条审稿意见。支持普通文本、Markdown 和 JSON。&#10;&#10;保留 PDF 页码及原文引句，便于在本机查找和标记。"></textarea>
      </label>
      <div class="ext-method">
        <label class="form-field">识别方式
          <select id="ext-mode"><option value="local">本机解析</option><option value="ai">使用已配置的 AI 识别</option></select>
        </label>
        <p class="hint" id="ext-method-hint">适合结构化报告和有标题、编号的意见。不调用模型，复杂段落可在下一步调整。</p>
      </div>
      <div id="ext-consent" hidden>
        <label class="check"><input type="checkbox" id="ext-allow-ai">我已确认期刊允许使用该模型处理这份报告。</label>
        <label class="check" hidden><input type="checkbox" id="ext-allow-remote">允许本次发送报告文字及其中的原文引句。已识别的编辑专阅段落留在本机，未识别的保密内容也可能发出，请先检查并移除。</label>
      </div>
    </section>
    <section id="ext-review" class="ext-view" aria-labelledby="ext-check-tab" hidden></section>
    <section id="ext-template" class="ext-view" aria-labelledby="ext-prompt-tab" hidden>
      <p class="hint">将提示词复制到获准使用的外部 AI 工具，得到报告后回到「粘贴报告」。提示词只包含评审要求与返回格式，不含稿件信息。</p>
      <div class="ext-grid">
        <label class="form-field">稿件类型<select id="ext-genre">${options({research:"原创研究",review:"叙述性综述",systematic:"系统综述 / Meta 分析"},"research")}</select></label>
        <label class="form-field">报告语言<select id="ext-language">${options(reportLanguages,"bilingual")}</select></label>
      </div>
      <label class="form-field">结构化审稿提示词<textarea id="ext-prompt" spellcheck="false" readonly></textarea></label>
    </section>
    <footer class="ext-footer">
      <p id="ext-error" class="notice error" role="alert" hidden></p>
      <p id="ext-feedback" class="hint" role="status"></p>
      <div class="actions" id="ext-input-buttons">
        <button type="button" id="ext-preview" class="button primary">解析并预览</button>
      </div>
      <div class="actions" id="ext-check-buttons" hidden>
        <button type="button" class="button" id="ext-recheck">${icon("retry",15)}重新定位</button>
        <button type="button" class="button primary" id="ext-save">保存为新版本</button>
      </div>
      <div class="actions" id="ext-prompt-buttons" hidden>
        <button type="button" class="button" id="ext-return">返回粘贴</button>
        <button type="button" class="button primary" id="ext-copy" disabled>复制提示词</button>
      </div>
    </footer>
  </div>`);

  const root = dialog.querySelector("#external-review");
  const get = name => root.querySelector("#ext-" + name);
  const text = get("text"), file = get("file"), mode = get("mode"), review = get("review");
  const close = dialog.querySelector("[data-action=dialog-close]");
  const active = () => ticket === routeTicket && root.isConnected && dialog.open;
  const selectedFile = () => pdfs.find(f => f.id === file.value);
  const feedback = message => get("feedback").textContent = message;
  function showError(message = "") {
    get("error").hidden = !message;
    get("error").textContent = message;
  }
  function guardClose(event) {
    if (active() && (busy === "save" || (edited && !window.confirm("核对时修改的意见尚未保存。要放弃这些修改并关闭吗？")))) {
      event.preventDefault();
      event.stopPropagation();
    }
  }
  close.addEventListener("click", guardClose, {signal});
  dialog.addEventListener("cancel", guardClose, {signal});
  dialog.addEventListener("close", () => { lifetime.abort(); root.remove(); }, {once:true});

  const views = {input:get("input"), check:review, prompt:get("template")};
  function switchView(view) {
    if (busy) return;
    for (const [key, panel] of Object.entries(views)) {
      panel.hidden = key !== view;
      get(key+"-tab").setAttribute("aria-pressed", String(key === view));
      get(key+"-buttons").hidden = key !== view;
    }
    showError();
    if (view === "prompt") {
      if (!get("prompt").value) loadPrompt();
      else feedback("上传材料前，请核对期刊的保密规定及 AI 使用政策。");
    } else if (view === "input") updateInput();
    else updateLocations();
  }
  for (const key of Object.keys(views)) get(key+"-tab").onclick = () => switchView(key);
  get("return").onclick = () => { switchView("input"); text.focus(); };

  async function loadPrompt() {
    const seq = ++promptRequest;
    const params = new URLSearchParams({genre:get("genre").value, language:get("language").value});
    get("prompt").value = "";
    get("copy").disabled = true;
    showError();
    feedback("正在读取提示词…");
    try {
      const data = await api("/api/external-review/prompt?" + params, {signal});
      if (seq !== promptRequest || !active()) return;
      get("prompt").value = data.prompt;
      get("copy").disabled = !data.prompt;
      if (!views.prompt.hidden) feedback("上传材料前，请核对期刊的保密规定及 AI 使用政策。");
    } catch (err) {
      if (seq === promptRequest && active() && !views.prompt.hidden) {
        showError(err.message);
        feedback("切换稿件类型或语言可重试。");
      }
    }
  }
  get("genre").onchange = get("language").onchange = loadPrompt;
  get("copy").onclick = async () => {
    const value = get("prompt").value;
    if (!value) return;
    try {
      await navigator.clipboard.writeText(value);
      if (!views.prompt.hidden && get("prompt").value === value) feedback("提示词已复制。可在外部 AI 工具中粘贴。");
    } catch {
      if (views.prompt.hidden || get("prompt").value !== value) return;
      get("prompt").focus(); get("prompt").select();
      feedback("提示词已选中，请按 Ctrl+C 复制。");
    }
  };

  const allow = get("allow-ai"), remote = get("allow-remote");
  function resetConsent() { allow.checked = remote.checked = false; }
  function updateInput() {
    const length = Array.from(text.value).length;
    get("count").textContent = `${length.toLocaleString()} / 120,000 字符`;
    const current = snapshot && snapshot.text === text.value && snapshot.file === file.value;
    get("check-tab").disabled = !current;
    const ai = mode.value === "ai";
    get("preview").textContent = ai ? "AI 识别并预览" : "解析并预览";
    get("preview").disabled = !text.value.trim() || length > 120000 ||
      (ai && (!settings?.selection_target || !allow.checked || (settings.is_remote && !remote.checked)));
    if (length > 120000) feedback("报告不能超过 120,000 字符。请精简后重试。");
    else if (current) feedback("可直接回到核对意见。重新识别会替换预览。");
    else feedback(file.value ? "按 PDF 的实际页序查找原句，确认后才保存。" : "未关联 PDF，意见将保留在本稿件下。");
  }
  async function changeMode() {
    const request = ++settingsRequest;
    resetConsent();
    settings = null;
    get("consent").hidden = true;
    showError();
    const hint = get("method-hint");
    updateInput();
    if (mode.value === "local") {
      hint.textContent = "适合结构化报告和有标题、编号的意见。不调用模型，复杂段落可在下一步调整。";
      return;
    }
    hint.textContent = "正在读取模型设置…";
    try {
      const data = await api("/api/settings", {signal});
      if (!active() || request !== settingsRequest) return;
      if (!data.model || !data.selection_target) throw new Error("请先配置模型，或改用本机解析。");
      settings = data;
      hint.textContent = `${data.model} · ${data.is_remote ? "远程" : "本机"} · ${data.base_url}。只识别报告，不附加 PDF。结构化 JSON 直接在本机解析。`;
      remote.closest("label").hidden = !data.is_remote;
      get("consent").hidden = false;
      if (!views.input.hidden) updateInput();
    } catch (err) {
      if (active() && request === settingsRequest) hint.textContent = err.message;
    }
  }
  mode.onchange = changeMode;
  text.oninput = file.onchange = () => { resetConsent(); showError(); updateInput(); };
  allow.onchange = remote.onchange = updateInput;
  if (seed?.report) {
    text.value = JSON.stringify(seed.report, null, 2);
    get("source").value = seed.source_label || "";
  }
  updateInput();
  text.focus({preventScroll:true});

  const severity = {major:"主要问题", minor:"次要问题", critical:"严重问题", info:"建议"};
  const status = {exact:"已核对原句", relocated:"页码已纠正", ambiguous:"多处匹配", page_only:"仅有页码",
    unmatched:"未匹配原句", no_pdf:"无 PDF"};
  const languages = [["zh","中文"],["en","英文"]];
  function pair(row, field, title, max, rows = 2) {
    const prefix = field ? field + "_" : "";
    return `<div class="ext-grid">${languages.map(([language, label]) =>
      `<label class="form-field">${title} · ${label}
        <textarea spellcheck="false" rows="${rows}" name="${prefix}${language}" ${field === "summary" ? `id="ext-summary-${language}"` : ""} data-limit="${max}">\n${html(row[prefix+language])}</textarea></label>`
    ).join("")}</div>`;
  }
  function overviewMarkup(row = {}) {
    return `<article class="ext-overview">
      <div class="ext-grid">
        <label class="form-field">评价维度<input type="text" name="title" data-limit="100" value="${html(row.title)}" placeholder="如研究设计与证据"></label>
        <label class="form-field">页码（用逗号分隔）<input type="text" name="pages" value="${html(row.pages?.join(", "))}"></label>
      </div>
      ${pair(row, "", "分项评价", 4000)}
      <button type="button" class="text-button" data-ext-remove>移除此项</button>
    </article>`;
  }
  function issueMarkup(row = {}, open = false) {
    const located = row.verified && row.pdf_located;
    const page = row.page ? `第 ${Number(row.page)} 页 · ` : "";
    const label = row.location_status === "relocated" && !row.reported_page ? "已找到原页" : status[row.location_status];
    const correction = row.location_status === "relocated" && row.reported_page ? ` · 原标第 ${Number(row.reported_page)} 页` : "";
    const note = row.manual_check || (row.verified && !located ? "已匹配本机文字，未定位到页内坐标。" : "");
    return `<details class="ext-issue"${open ? " open" : ""}>
      <summary><span class="ext-index"></span><span class="ext-issue-title">${html(row.comment_zh || row.comment_en || "新增意见")}</span>
        <span class="status ${row.verified && !row.manual_check ? "done" : "due"}">${page}${html(label || "待定位")}${correction}</span></summary>
      <div class="ext-issue-body">
        <div class="ext-fields">
          <label class="form-field">问题等级<select name="severity">${options(severity,row.severity || "major")}</select></label>
          <label class="form-field">分类<input name="category" type="text" data-limit="100" value="${html(row.category)}" placeholder="如实验设计"></label>
          <label class="form-field">PDF 页码<input name="page" type="number" min="1" step="1" placeholder="可留空" value="${html(row.page ?? row.reported_page)}"></label>
          <button type="button" class="button" data-ext-page aria-expanded="false">查看原页</button>
        </div>
        <label class="form-field">原文引句<textarea name="quote" rows="2" data-limit="2000" spellcheck="false" placeholder="粘贴 PDF 中可直接检索的原句，可留空。">\n${html(row.quote)}</textarea></label>
        <p class="ext-issue-note hint"${note ? "" : " hidden"}>${html(note)}</p>
        <div class="ext-page" hidden></div>
        ${pair(row,"comment","审稿意见",12000,3)}
        <details class="ext-requests"${row.request_en || row.request_zh ? " open" : ""}><summary>修改建议</summary>${pair(row,"request","修改建议",12000)}</details>
        <button type="button" class="text-button" data-ext-remove>移除意见</button>
      </div>
    </details>`;
  }

  // Keep location evidence separate from editable fields. Neither coordinates nor
  // verification flags are accepted from the form as evidence for a new report.
  const evidence = new WeakMap();
  function renderReport(data) {
    report = data;
    review.innerHTML = `
      <div class="ext-row ext-totals"><strong id="ext-stats"></strong>
        <span title="${html(selectedFile()?.name)}">${html(selectedFile()?.name || "未关联 PDF")}</span></div>
      ${data.warnings?.length ? `<div class="ext-warnings">${data.warnings.map(w => `<p>${html(w)}</p>`).join("")}</div>` : ""}
      <div class="ext-row"><h3>整体评价</h3><button type="button" class="text-button" id="ext-original" aria-expanded="false">对照粘贴原文</button></div>
      <textarea id="ext-original-text" readonly hidden aria-label="粘贴的原始报告" rows="8" spellcheck="false"></textarea>
      ${pair(data,"summary","总体意见",8000,3)}
      <details id="ext-overviews"><summary>分项评价 · <span id="ext-overview-count"></span></summary>
        <div id="ext-overview-list">${data.overview.map(overviewMarkup).join("")}</div>
        <button type="button" class="text-button" id="ext-add-section">添加评价维度</button>
      </details>
      <details id="ext-private"><summary>仅给编辑 · ${data.decision_reason_zh || data.decision_reason_en || data.recommendation !== "undecided" ? "含决策或保密意见" : "未填写"}</summary>
        <label class="form-field">审稿结论<select name="recommendation">${options(reportDecisions,data.recommendation)}</select></label>
        ${pair(data,"decision_reason","保密意见",8000,3)}
      </details>
      <div class="ext-row"><h3>逐条意见</h3><button type="button" class="text-button" id="ext-add-issue">添加意见</button></div>
      <div id="ext-issues">${data.issues.map((row,i) => issueMarkup(row,i===0)).join("")}</div>
      <p class="hint" id="ext-empty">没有逐条意见。可以仅保留整体评价，或添加意见并补上原文引句。</p>`;
    get("original-text").value = snapshot.text;
    get("original").onclick = event => {
      const area = get("original-text");
      area.hidden = !area.hidden;
      event.currentTarget.setAttribute("aria-expanded", String(!area.hidden));
      event.currentTarget.textContent = area.hidden ? "对照粘贴原文" : "收起粘贴原文";
    };
    get("add-section").onclick = () => {
      get("overview-list").insertAdjacentHTML("beforeend",overviewMarkup());
      get("overview-list").lastElementChild.querySelector("input").focus();
      edited = true;
      updateLocations();
    };
    get("add-issue").onclick = () => {
      get("issues").insertAdjacentHTML("beforeend",issueMarkup({},true));
      get("issues").lastElementChild.querySelector("[name=comment_zh]").focus();
      edited = true;
      updateLocations();
    };
    review.querySelectorAll(".ext-issue").forEach((node,i) => evidence.set(node,data.issues[i]));
    review.scrollTop = 0;
  }

  function updateLocations() {
    const issues = [...review.querySelectorAll(".ext-issue")];
    const sections = review.querySelectorAll(".ext-overview").length;
    get("overview-count").textContent = sections;
    get("empty").hidden = Boolean(issues.length);
    get("add-issue").disabled = issues.length >= 100;
    get("add-section").disabled = sections >= 16;
    let pending = 0, matched = 0, marked = 0, toCheck = 0;
    issues.forEach((node,i) => {
      const row = evidence.get(node);
      node.querySelector(".ext-index").textContent = `${i+1}.`;
      const page = Number(node.querySelector("[name=page]").value);
      const toggle = node.querySelector("[data-ext-page]");
      toggle.hidden = !selectedFile();
      toggle.disabled = !Number.isInteger(page) || page <= 0 || page > Number(selectedFile()?.page_count);
      if (!row?.verified || row.manual_check) toCheck++;
      if (!row) {
        pending++;
        const chip = node.querySelector(".status");
        chip.className = "status due";
        chip.textContent = file.value ? "待重新定位" : "无 PDF";
      } else if (row.verified) {
        matched++;
        if (row.pdf_located) marked++;
      }
    });
    get("stats").textContent = file.value ?
      `共 ${issues.length} 条 · 原句匹配 ${matched} 条 · 页内标记 ${marked} 条 · 待核查 ${toCheck} 条` :
      `共 ${issues.length} 条 · 不生成 PDF 标记`;
    get("recheck").hidden = !file.value || !issues.length;
    get("save").disabled = Boolean(pending && file.value);
    feedback(get("save").disabled ? "位置已修改。请先在本机重新定位。" :
      toCheck ? "待核查意见也会写入新草稿，请逐条复核。原有版本保留。" : "保留原有版本。请核对作者意见与编辑专阅内容。");
  }

  review.addEventListener("input", event => {
    const field = event.target;
    if (field.readOnly) return;
    edited = true;
    showError();
    if (field.closest("#ext-private")) {
      const hasPrivate = [...get("private").querySelectorAll("textarea")].some(f => f.value.trim())
        || get("private").querySelector("select").value !== "undecided";
      get("private").querySelector("summary").textContent = hasPrivate ? "仅给编辑 · 含决策或保密意见" : "仅给编辑 · 未填写";
    }
    const node = field.closest(".ext-issue");
    if (!node) return;
    if (field.name === "comment_zh" || field.name === "comment_en") {
      node.querySelector(".ext-issue-title").textContent = node.querySelector("[name=comment_zh]").value ||
        node.querySelector("[name=comment_en]").value || "新增意见";
    }
    if (field.name === "page" || field.name === "quote") {
      evidence.delete(node);
      node.querySelector(".ext-issue-note").hidden = true;
      showPage(node,false);
      updateLocations();
    }
  });

  function showPage(node, show) {
    const area = node.querySelector(".ext-page"), toggle = node.querySelector("[data-ext-page]");
    area.hidden = !show;
    toggle.setAttribute("aria-expanded", String(show));
    toggle.textContent = show ? "收起原页" : "查看原页";
    area.replaceChildren();
    if (!show) return;
    const number = Number(node.querySelector("[name=page]").value);
    const image = new Image();
    image.alt = `PDF 第 ${number} 页`;
    image.onerror = () => { area.textContent = "暂时无法显示原页，请在阅读器中核对。"; };
    area.append(image);
    image.src = `${fileAPI(file.value)}/pages/${number}/image?width=1408`;
    const row = evidence.get(node);
    if (row?.pdf_located && row.page === number) {
      for (const rect of row.rects || []) {
        const mark = document.createElement("span");
        mark.style.cssText = rectStyle(rect);
        area.append(mark);
      }
    }
  }
  review.addEventListener("click", event => {
    const button = event.target.closest("button");
    if (button?.hasAttribute("data-ext-page")) {
      showPage(button.closest(".ext-issue"),button.getAttribute("aria-expanded") !== "true");
    }
    if (button?.hasAttribute("data-ext-remove") && window.confirm("从本次预览中移除此项？粘贴的原始报告仍会保留。")) {
      button.closest("article, .ext-issue").remove();
      edited = true;
      showError();
      updateLocations();
    }
  });

  function invalid(field, message) {
    for (let node = field; node && node !== review; node = node.parentElement) {
      if (node.tagName === "DETAILS") node.open = true;
    }
    field.focus();
    field.scrollIntoView({block:"center"});
    throw new Error(message);
  }
  function collect() {
    for (const field of review.querySelectorAll("[data-limit]")) {
      if (Array.from(field.value).length > Number(field.dataset.limit)) invalid(field, `本栏最多允许 ${field.dataset.limit} 个字符。`);
    }
    function fields(node) {
      return Object.fromEntries([...node.querySelectorAll("[name]")].map(f => [f.name, f.value.trim()]));
    }
    const overview = [...review.querySelectorAll(".ext-overview")].map(node => {
      const row = fields(node);
      const pages = row.pages ? row.pages.split(/[\s,，、;；]+/) : [];
      if (pages.length > 30 || pages.some(p => !/^[1-9]\d*$/.test(p) || !Number.isSafeInteger(Number(p)))) {
        invalid(node.querySelector("[name=pages]"),"页码请填写正整数，用逗号分隔，最多 30 个。");
      }
      if (!row.title) invalid(node.querySelector("[name=title]"),"请填写评价维度或移除此项。");
      if (!row.zh && !row.en) invalid(node.querySelector("[name=zh]"),"请至少填写一种语言的分项评价。");
      return {...row,pages:pages.map(Number)};
    });
    const issues = [...review.querySelectorAll(".ext-issue")].map(node => {
      const row = fields(node);
      const page = node.querySelector("[name=page]");
      if (!page.validity.valid || (row.page && !Number.isSafeInteger(Number(row.page)))) invalid(page,"请填写有效的 PDF 页码或留空。");
      if (!row.comment_zh && !row.comment_en) invalid(node.querySelector("[name=comment_zh]"),"请至少填写一种语言的审稿意见。");
      return {...row, page:row.page ? Number(row.page) : null};
    });
    return {summary_zh:get("summary-zh").value.trim(), summary_en:get("summary-en").value.trim(),
      ...fields(get("private")), overview, issues};
  }

  async function run(action) {
    if (busy || !active()) return;
    showError();
    let body;
    const ai = action === "parse" && mode.value === "ai";
    if (action === "parse") {
      if (get("preview").disabled) return;
      if (edited && !window.confirm("重新识别将替换核对页上的修改，继续吗？")) return;
      body = {file_id:file.value || null,text:text.value,use_ai:ai,allow_ai:ai && allow.checked,
        allow_remote:ai && settings.is_remote && remote.checked, target:ai ? settings.selection_target : null};
    } else {
      if (!report || file.value !== snapshot.file || snapshot.text !== text.value || (action === "save" && get("save").disabled)) return;
      try { body = {file_id:file.value || null,report:collect()}; }
      catch (err) { showError(err.message); return; }
    }
    busy = action;
    root.inert = true;
    root.setAttribute("aria-busy","true");
    close.disabled = action === "save";
    const save = action === "save";
    if (save) body.source_label = get("source").value.trim();
    feedback(save ? "正在保存新版本…" : ai ? "模型正在整理粘贴的报告…" : "正在本机整理意见并核对原文…");
    let result;
    try {
      result = await api(endpoint + (save ? "" : "/preview"), {method:"POST",body,signal});
    } catch (err) {
      if (active()) showError(err.message);
    } finally {
      busy = false;
      root.inert = false;
      root.setAttribute("aria-busy","false");
      close.disabled = false;
      if (ai) resetConsent();
      if (active()) views.input.hidden ? updateLocations() : updateInput();
    }
    if (!active() || !result) return;
    if (save) {
      edited = false;
      dialog.close();
      try { await openExternalReview(result); }
      catch (err) { toastMessage(`新版本已保存，请重新打开审稿意见。${err.message}`,true); }
      return;
    }
    if (action === "parse") {
      snapshot = {text:text.value,file:file.value};
      edited = false;
    }
    renderReport(result.report);
    get("check-tab").disabled = false;
    switchView("check");
    get("check-tab").focus({preventScroll:true});
  }
  get("preview").onclick = () => run("parse");
  get("recheck").onclick = () => run("recheck");
  get("save").onclick = () => run("save");
}

async function openExternalReview(artifact) {
  if (artifact.manuscript_id !== state.manuscript?.id || state.tab !== "report") return;
  state.artifactId = state.readerReview = artifact.id;
  state.artifact = artifact;
  state.focusedReportId = "";
  state.readerData = null;
  state.issueFilter = state.issueScope = "all";
  const file = pdfFiles().find(f=>f.id === artifact.file_id);
  if (file && state.fileId !== file.id) {
    endWordMode();
    state.fileId = file.id;
    state.pdfExplicit = true;
    state.page = readerTools.page(file);
  }
  openReportEditors.add(artifact.id);
  await refreshDetail();
  window.scrollTo(0,0);
  toastMessage("已保存独立审稿版本。请核对原文与意见，再提交给期刊。");
}

function externalPDF(id, issues) {
  return issues.some(i=>i.external && i.verified && i.rects?.length && i.decision !== "rejected")
    ? linkButton("导出本版高亮 PDF",artifactAPI(id)+"/annotated.pdf","download") : "";
}

function externalPages(pages) {
  const file = state.artifact?.file_id;
  const buttons = pages.map(n=>file ? `<button type="button" class="text-button" data-action="open-pdf" data-id="${html(file)}" data-page="${Number(n)}">第 ${Number(n)} 页</button>` : Number(n));
  return `<small class="muted">报告所列页码 · ${buttons.join("、")}</small>`;
}

function externalEvidence(artifact, session) {
  const data = artifact.data;
  const issues = session?.data ? candidateRows(session).filter(i=>i.external) : [];
  const located = issues.filter(i=>i.verified && i.rects?.length);
  const first = located.find(i=>i.decision !== "rejected") || located[0];
  const file = pdfFiles().find(f=>f.id === artifact.file_id);
  const summary = [data.summary_zh,data.summary_en].filter(Boolean).map(t=>`<p>${html(t)}</p>`).join("");
  return `<section class="external-evidence">
    <div class="actions"><strong>${html(artifact.model || "外部审稿报告")}</strong>
    <span class="status">${file ? `已定位 ${located.length} / ${data.issues.length} 条` : "暂未关联 PDF"}</span>
    ${first && file ? `<button class="text-button" type="button" data-action="open-pdf" data-key="${html(first.key)}" data-id="${html(file.id)}" data-page="${Number(first.page)}">查看原文高亮</button>` : ""}
    ${file ? externalPDF(artifact.id,issues) : ""}
    ${button("重新定位并另存","external-relink")}</div>
    ${summary}
    <small class="muted">原文匹配只核对引句。高亮 PDF 包含本版已定位且未否决的意见。重新定位使用本版结构化内容，不含正文手改和采纳记录。</small>
  </section>`;
}

function relinkExternalReview() {
  const {data, file_id} = state.artifact;
  const pick = (object,keys) => Object.fromEntries(keys.map(k=>[k,object[k]]));
  const report = pick(data,["summary_zh","summary_en","recommendation","decision_reason_zh","decision_reason_en"]);
  report.overview = data.overview.map(x=>pick(x,["title","zh","en","pages"]));
  report.issues = data.issues.map(x=>({
    ...pick(x,["severity","category","quote","comment_zh","comment_en","request_zh","request_en"]),
    page:x.page || x.reported_page || null
  }));
  externalReviewModal({report, file_id, source_label:data.source_label});
}

async function acceptExternalIssue(control) {
  const session = activeReviewSession();
  const id = state.artifact.id;
  const key = control.dataset.key;
  if (!session?.data.external_review || !window.confirm("请确认已人工对照原稿。采纳后可选入草稿，不会自动添加未经定位的高亮。")) return;
  await api(artifactAPI(id)+"/vote", {method:"POST", body:{key,decision:"accepted", confirmed:true}});
  session.selected.add(key);
  await loadReviewCandidates(id);
  if (state.tab === "report" && state.artifact?.id === id) renderPane();
}
