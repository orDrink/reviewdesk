"use strict";

const icons = {
  home: '<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/>',
  library: '<path d="M4 4h4v16H4zM10 4h4v16h-4zM16 5l3-1 3 15-3 1z"/>',
  calendar: '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M16 3v4M8 3v4M3 10h18m-13 5h2m4 0h2"/>',
  settings: '<circle cx="12" cy="12" r="3"/><path d="m19.4 15 .1.1 1.4 1.1-1.5 2.6-1.7-.6-.2.1a8 8 0 0 1-1.9 1.1l-.2.1-.3 1.8h-3l-.3-1.8-.2-.1a8 8 0 0 1-1.9-1.1l-.2-.1-1.7.6-1.5-2.6 1.4-1.1.1-.2a8 8 0 0 1 0-2.2l-.1-.2-1.4-1.1 1.5-2.6 1.7.6.2-.1a8 8 0 0 1 1.9-1.1l.2-.1.3-1.8h3l.3 1.8.2.1a8 8 0 0 1 1.9 1.1l.2.1 1.7-.6 1.5 2.6-1.4 1.1-.1.2a8 8 0 0 1 0 2.2Z" transform="translate(-1 -1)"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  file: '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6M8 13h8m-8 4h6"/>',
  upload: '<path d="M12 16V3m-5 5 5-5 5 5M4 16v4h16v-4"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  check: '<path d="m5 12 4 4 10-10"/>',
  chevronLeft: '<path d="m15 6-6 6 6 6"/>',
  chevronRight: '<path d="m9 6 6 6-6 6"/>',
  chevronUp: '<path d="m6 15 6-6 6 6"/>',
  chevronDown: '<path d="m6 9 6 6 6-6"/>',
  search: '<circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 4 4"/>',
  close: '<path d="m6 6 12 12M18 6 6 18"/>',
  download: '<path d="M12 3v13m-5-5 5 5 5-5M4 17v4h16v-4"/>',
  external: '<path d="M13 5h6v6m0-6-9 9M10 5H5v14h14v-5"/>',
  edit: '<path d="m13 6 5 5M4 20l5-1L20 8a2 2 0 0 0 0-3l-1-1a2 2 0 0 0-3 0L5 15z"/>',
  spark: '<path d="m12 2 2.4 7.6L22 12l-7.6 2.4L12 22l-2.4-7.6L2 12l7.6-2.4L12 2Z"/>',
  message: '<path d="M21 11.5a8.4 8.4 0 0 1-.9 3.8 8.5 8.5 0 0 1-7.6 4.7 8.4 8.4 0 0 1-3.8-.9L3 21l1.9-5.7a8.4 8.4 0 0 1-.9-3.8 8.5 8.5 0 0 1 4.7-7.6 8.4 8.4 0 0 1 3.8-.9h.5a8.5 8.5 0 0 1 8 8z"/>',
  mail: '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="m4 7 8 6 8-6"/>',
  minus: '<path d="M5 12h14"/>',
  retry: '<path d="M3 12a9 9 0 1 1 3 6.7M3 16v-4h4"/>',
  layers: '<path d="m12 3 9 5-9 5-9-5 9-5zm-9 9 9 5 9-5m-18 4 9 5 9-5"/>',
};

const navigation = [
  ["overview", "工作台", "home"],
  ["library", "稿件库", "library"],
  ["deadlines", "截止日期", "calendar"],
  ["settings", "模型与设置", "settings"],
];
const statusNames = {inbox: "待审稿", reviewing: "审稿中", submitted: "已提交", archived: "已归档"};
const completedStatusGroup = "已完成／已提交";
const severityNames = {major: "主要问题", minor: "次要问题", info: "建议", note: "笔记", critical: "严重问题"};
const modeNames = {full: "翻译与审稿", review: "审稿", translate: "翻译"};
const kindNames = {pdf: "PDF", docx: "Word", eml: "邮件", html: "网页", text: "文本", supplement: "补充材料", attachment: "附件", zip: "压缩包"};
const reviewLinkNames = {pdf: "下载主稿 PDF", submission: "打开取稿链接", portal: "打开评审系统"};
const templateNames = {journal: "期刊审稿 · 英文", short: "简版审稿", zh: "期刊审稿 · 中文"};
const providers = {
  ollama: ["Ollama · 本机", "http://127.0.0.1:11434/v1", ""],
  lmstudio: ["LM Studio · 本机", "http://127.0.0.1:1234/v1", ""],
  local: ["其他本地模型", "http://127.0.0.1:8000/v1", ""],
  openai: ["OpenAI API", "https://api.openai.com/v1", "OPENAI_API_KEY"],
  codex: ["Codex CLI · 已登录的本机客户端", "codex://exec", "", "Codex CLI"],
  deepseek: ["DeepSeek API", "https://api.deepseek.com", "DEEPSEEK_API_KEY", "deepseek-flash"],
  compatible: ["其他兼容 API", "", ""],
};
const activeStates = new Set(["queued", "running"]);
const selectionLimit = 2000;
const translationScopeNames = {front_matter: "题目、关键词和摘要", full: "全文"};
const pdfWordLayers = new WeakMap();
const readerViews = new WeakMap();
const readerLayoutBatch = 64;
const reportLanguages = {bilingual: "中英双语", zh: "中文", en: "English"};
const reportDecisions = {undecided: "待定", accept: "接收 · Accept", minor_revision: "小修 · Minor revision", major_revision: "大修 · Major revision", reject: "拒稿 · Reject"};
const reviewSessions = new Map();
const openReportEditors = new Set();
const defaultPreferences = {
  landing: "overview", pdf_zoom: 100, show_status_bar: true, theme: "navy", appearance: "system",
  check_updates_on_start: true, download_updates_automatically: true,
};
const updateReleasePage = "https://github.com/orDrink/reviewdesk/releases";
const updateInProgress = new Set(["checking", "downloading"]);
const themeOptions = {navy: "普鲁士蓝", teal: "深青", plum: "梅紫", amber: "琥珀"};
const appearanceOptions = {system: "跟随系统", light: "浅色", dark: "深色"};
const systemAppearance = window.matchMedia?.("(prefers-color-scheme: dark)");
const landingOptions = {overview: "工作台", library: "稿件库", deadlines: "截止日期"};
const zoomOptions = Object.fromEntries(Array.from({length: 10}, (_, index) => {
  const zoom = 40 + index * 20;
  return [zoom, `${zoom}%`];
}));
const workspaceOperationHints = {
  copy: "复制当前稿件库到新目录，并保留原目录。复制完成后请重启再继续编辑，之后的改动才会存入新目录。",
  open: "打开已包含 ReviewDesk 数据库的目录。",
  create: "在新目录建立空白稿件库。",
};
const main = document.querySelector("main");
const dialog = document.querySelector("dialog");
const toast = document.querySelector("#toast");
let toastTimeout;
let pollTimeout;
let mailStatusTimeout;
let mailSettingsRevision = 0;
let routeTicket = 0;
let readerLayout = null;
let readerResize = null;
let selectionRequest = null;
let workspaceTimeout;
let workspaceRequest;
let workspaceRevision = 0;
let workspaceBusy = false;
let updateTimeout;
let updateRequest;
let updateAction = "";
let updateRevision = 0;
const state = {
  inboxSettings: null,
  mailSettings: null,
  workspace: null,
  workspaceError: "",
  updates: null,
  ocr: null,
  updateError: "",
  preferences: {...defaultPreferences},
  preferencesError: "",
  readerExpanded: false,
  pdfExplicit: false,
  focusedReportId: "",
  selectingWords: false, wordSelection: null, wordTranslation: null, selectionConsent: null, issueFilter: "all", issueScope: "all", readerReview:"", readerData:null,
  route: "overview", manuscripts: [], manuscript: null, settings: null, filter: "all", search: "", sort: "due", calendar: new Date(), selectedDate: "", tab: "pdf", fileId: "", page: 1, zoom: 100, annotationId: "", translationPage: 1, artifactId: "", artifact: null, marking: false, drafts: new Map(),
};

function html(value) {
  return String(value ?? "").replace(/[&<>"']/g, character => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[character]));
}

function icon(name, size = 18) {
  return `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${icons[name] || ""}</svg>`;
}

function option(value, label, current) {
  return `<option value="${html(value)}"${String(value) === String(current) ? " selected" : ""}>${html(label)}</option>`;
}

function options(values, current) {
  return Object.entries(values).map(([value, label]) => option(value, label, current)).join("");
}

function button(label, action, symbol, variant = "") {
  return `<button type="button" class="button ${variant}" data-action="${html(action)}">${symbol ? icon(symbol, 16) : ""}${html(label)}</button>`;
}

function iconButton(label, action, symbol, disabled = false) {
  return `<button type="button" class="icon-button" aria-label="${html(label)}" title="${html(label)}" data-action="${html(action)}"${disabled ? " disabled" : ""}>${icon(symbol, 17)}</button>`;
}

function linkButton(label, url, symbol, open = false) {
  return `<a class="button" href="${html(url)}"${open ? ' target="_blank" rel="noopener"' : ""}>${symbol ? icon(symbol, 16) : ""}${html(label)}</a>`;
}

function empty(title, description = "", symbol = "file", action = "", compact = false) {
  return `<div class="empty${compact ? " compact" : ""}"><div class="empty-icon">${icon(symbol, compact ? 21 : 26)}</div><h3>${html(title)}</h3>${description ? `<p>${html(description)}</p>` : ""}${action}</div>`;
}

function toastMessage(message, error = false) {
  clearTimeout(toastTimeout);
  toast.textContent = message;
  toast.classList.toggle("error", error);
  toast.hidden = false;
  toastTimeout = setTimeout(() => { toast.hidden = true; }, error ? 8500 : 3600);
}

async function api(path, {method = "GET", body, ...rest} = {}) {
  const fetchOptions = {method, ...rest};
  if (body instanceof FormData) fetchOptions.body = body;
  else if (body !== undefined) {
    fetchOptions.headers = {"Content-Type": "application/json"};
    fetchOptions.body = JSON.stringify(body);
  }
  const response = await fetch(path, fetchOptions);
  const result = response.headers.get("content-type")?.includes("json") ? await response.json() : null;
  if (!response.ok) {
    if (response.status === 404 && /^\/api\/(inbox|mail)\//.test(path)) throw new Error("审稿台仍在运行旧版，请关闭启动窗口后重新打开。");
    const detail = result?.detail || result?.error;
    const message = Array.isArray(detail) ? detail.map(item => item.msg).join("；") : detail;
    const error = new Error(typeof message === "string" ? message : `请求失败（${response.status}）`);
    error.status = response.status;
    throw error;
  }
  return result;
}

function workspaceNumber(value) {
  return new Intl.NumberFormat("zh-CN").format(Number(value) || 0);
}

function workspaceMode(data) {
  return data.mode === "desktop" ? "桌面版" : "源码浏览器版";
}

function paintWorkspaceStatusBar() {
  const workspace = state.workspace;
  const counts = workspace?.counts || {};
  const connected = Boolean(workspace) && !state.workspaceError;
  const bar = document.querySelector("#workspace-status-bar");
  bar.hidden = !state.preferences.show_status_bar;
  const connection = document.querySelector("#workspace-connection");
  const status = state.workspaceError ? "本机服务未响应" : connected ? "本机服务已连接" : "正在连接本机服务";
  if (connection.textContent !== status) connection.textContent = status;
  connection.dataset.state = state.workspaceError ? "offline" : connected ? "online" : "checking";
  const version = document.querySelector("#workspace-version");
  version.hidden = !workspace;
  version.textContent = workspace ? [workspaceMode(workspace), workspace.version ? `v${workspace.version}` : ""].filter(Boolean).join(" · ") : "";
  const activity = document.querySelector("#workspace-activity");
  activity.hidden = !connected;
  activity.textContent = Number(counts.active_jobs) > 0
    ? `${workspaceNumber(counts.active_jobs)} 项任务运行或排队`
    : `稿件 ${workspaceNumber(counts.manuscripts)} · 附件 ${workspaceNumber(counts.files)}`;
  document.querySelector("#workspace-status-retry").hidden = !state.workspaceError;
}

function scheduleWorkspaceStatus() {
  clearTimeout(workspaceTimeout);
  if (document.hidden || workspaceBusy) return;
  const active = Number(state.workspace?.counts?.active_jobs) > 0;
  workspaceTimeout = setTimeout(refreshWorkspace, active ? 5_000 : 25_000);
}

function paintWorkspaceSettings(rebuild = false) {
  const section = document.querySelector("#workspace-settings");
  if (!section) return;
  if (rebuild) {
    section.innerHTML = workspaceSettingsContent();
  } else {
    section.querySelector("#workspace-summary").innerHTML = workspaceSummary();
  }
  const download = section.querySelector("[data-workspace-export]");
  if (download) {
    download.hidden = !state.workspace || Boolean(state.workspaceError);
    paintWorkspaceExport(download);
  }
}

function paintWorkspaceExport(download) {
  const disabled = Number(state.workspace?.counts?.active_jobs) > 0 || workspaceBusy;
  if (disabled) download.removeAttribute("href");
  else download.href = "/api/workspace/export";
  download.setAttribute("aria-disabled", String(disabled));
}

function refreshWorkspace() {
  if (workspaceBusy) return Promise.resolve();
  if (workspaceRequest) return workspaceRequest;
  clearTimeout(workspaceTimeout);
  const revision = workspaceRevision;
  workspaceRequest = api("/api/workspace", {signal: AbortSignal.timeout?.(6_000)})
    .then(data => {
      if (revision !== workspaceRevision) return;
      const rebuild = !state.workspace || state.workspace.can_switch !== data.can_switch;
      const changed = state.workspaceError || JSON.stringify(data) !== JSON.stringify(state.workspace);
      state.workspace = data;
      state.workspaceError = "";
      if (rebuild || changed) paintWorkspaceSettings(rebuild);
    })
    .catch(error => {
      if (revision !== workspaceRevision) return;
      const message = error.status === 404
        ? "请关闭程序并重新打开，以载入稿件库管理接口。"
        : "暂时无法读取稿件库。请检查审稿台是否正在运行。";
      if (state.workspaceError !== message) {
        state.workspaceError = message;
        paintWorkspaceSettings();
      }
    })
    .finally(() => {
      workspaceRequest = null;
      paintWorkspaceStatusBar();
      scheduleWorkspaceStatus();
    });
  return workspaceRequest;
}

function updateVersion(value) {
  return typeof value === "string" && /^v?\d+\.\d+\.\d+$/.test(value) ? `v${value.replace(/^v/, "")}` : "";
}

function paintUpdates() {
  const data = state.updates;
  const enabled = data?.enabled === true;
  const version = updateVersion(data?.latest_version);
  const phase = {check: "checking", download: "downloading", install: "installing"}[updateAction] || data?.state;
  const footerLink = document.querySelector("#workspace-update-link");
  footerLink.hidden = !enabled || !version || !["available", "ready"].includes(phase);
  footerLink.textContent = phase === "ready" ? `安装 ${version}` : `可更新至 ${version}`;

  const panel = document.querySelector("#updates-settings");
  if (!panel) return;
  const messages = {
    idle: "可以检查 GitHub 上的最新版本。",
    checking: "正在检查 GitHub 上的最新版本…",
    current: "当前版本已是最新。",
    available: `发现新版 ${version}。`,
    downloading: `正在下载 ${version || "更新"}…`,
    ready: `${version} 已下载并通过校验，可以安装。`,
    installing: "正在等待安装确认…",
    error: "更新暂未完成，请重试。",
  };
  const pending = !data && !state.updateError;
  const error = state.updateError || (enabled && phase === "error" ? data.message : "");
  const message = enabled ? (updateAction ? messages[phase] : data.message || messages[phase]) : pending
    ? "正在读取更新状态…" : "已安装的 Windows 桌面版可在此处检查并下载更新。";
  const installAvailable = typeof window.pywebview?.api?.install_downloaded_update === "function";
  const busy = Boolean(updateAction) || updateInProgress.has(phase);
  const check = panel.querySelector("[data-action='updates-check']");
  const refresh = panel.querySelector("[data-action='updates-refresh']");
  const download = panel.querySelector("[data-action='updates-download']");
  const install = panel.querySelector("[data-action='updates-install']");
  check.hidden = !enabled;
  check.disabled = busy;
  refresh.hidden = enabled || !state.updateError;
  download.hidden = !enabled || !version || !["available", "error"].includes(phase);
  download.disabled = busy;
  install.hidden = !enabled || !version || phase !== "ready" && phase !== "installing";
  install.disabled = busy || !installAvailable;
  panel.querySelector("#update-install-help").hidden = install.hidden || installAvailable;
  panel.querySelector("#update-preferences-form").hidden = !enabled;

  panel.dataset.updateState = phase || (data ? "disabled" : "loading");
  panel.querySelector("#update-current-version").textContent = updateVersion(data?.current_version || state.workspace?.version) || "—";
  panel.querySelector("#update-latest-version").textContent = version || "—";
  const status = panel.querySelector("#update-status");
  const statusText = error || message || "";
  if (status.textContent !== statusText) status.textContent = statusText;
  status.classList.toggle("error", Boolean(error) || phase === "error");
  const checked = formatDateTime(data?.checked_at, true);
  panel.querySelector("#update-checked-at").textContent = checked ? `上次检查 ${checked}` : "";
  panel.querySelector("#update-release-link").href = version ? `${updateReleasePage}/tag/${version}` : `${updateReleasePage}/latest`;

  const progress = panel.querySelector("#update-progress");
  progress.hidden = phase !== "downloading";
  const meter = progress.querySelector("progress");
  const total = Number(data?.total_bytes);
  const bytes = Math.max(0, Number(data?.downloaded_bytes) || 0);
  if (Number.isFinite(total) && total > 0) {
    meter.max = total;
    meter.value = Math.min(bytes, total);
    progress.querySelector("span").textContent = `${formattedBytes(Math.min(bytes, total))} / ${formattedBytes(total)}`;
  } else {
    meter.removeAttribute("value");
    progress.querySelector("span").textContent = "正在连接下载服务…";
  }
}

function scheduleUpdateStatus() {
  clearTimeout(updateTimeout);
  if (document.hidden || updateAction || state.updates?.enabled === false) return;
  const phase = state.updates?.state;
  const interval = updateInProgress.has(phase) ? 1_000 : phase === "idle" ? 8_000 : 30_000;
  updateTimeout = setTimeout(refreshUpdateStatus, interval);
}

function refreshUpdateStatus() {
  if (updateAction || updateRequest) return updateRequest;
  const revision = updateRevision;
  updateRequest = api("/api/updates", {signal: AbortSignal.timeout?.(5_000)})
    .then(data => {
      if (revision !== updateRevision) return;
      state.updates = data;
      state.updateError = "";
    })
    .catch(error => {
      if (revision !== updateRevision) return;
      if (error.status === 404) {
        state.updates = {enabled: false};
        state.updateError = "";
      } else state.updateError = "暂时无法读取本机更新状态。";
    })
    .finally(() => {
      updateRequest = null;
      paintUpdates();
      scheduleUpdateStatus();
    });
  return updateRequest;
}

async function runUpdateAction(action) {
  if (updateAction) return;
  if (action === "install" && state.drafts.size) throw new Error("请先保存还未提交的审稿意见草稿，再安装更新。");
  updateRevision += 1;
  updateAction = action;
  clearTimeout(updateTimeout);
  state.updateError = "";
  paintUpdates();
  try {
    if (action === "install") {
      const result = await window.pywebview.api.install_downloaded_update();
      if (!result?.ok) throw new Error(result?.message || "暂时无法启动更新安装程序。");
      if (result.message) toastMessage(result.message);
    } else {
      state.updates = await api(`/api/updates/${action}`, {method: "POST"});
    }
  } catch (error) {
    state.updateError = error.message;
  } finally {
    updateAction = "";
    paintUpdates();
    scheduleUpdateStatus();
  }
}

function nativeWorkspacePicker() {
  return typeof window.pywebview?.api?.pick_workspace_directory === "function";
}

function paintNativeWorkspacePickers() {
  for (const picker of document.querySelectorAll("[data-action='workspace-pick-directory']")) picker.hidden = !nativeWorkspacePicker();
}

async function pickWorkspaceDirectory(control) {
  const field = control.form?.elements.path;
  if (!field || !nativeWorkspacePicker()) return;
  control.disabled = true;
  try {
    const selected = await window.pywebview.api.pick_workspace_directory();
    if (field.isConnected && typeof selected === "string" && selected) field.value = selected;
  } finally {
    control.disabled = false;
  }
}

async function changeWorkspace(path, body, message) {
  if (workspaceBusy) throw new Error("稿件库操作正在进行，请等待完成。");
  workspaceBusy = true;
  workspaceRevision += 1;
  clearTimeout(workspaceTimeout);
  const section = document.querySelector("#workspace-settings");
  section?.setAttribute("aria-busy", "true");
  const progress = section?.querySelector("#workspace-progress");
  if (progress) progress.hidden = false;
  const download = section?.querySelector("[data-workspace-export]");
  if (download) paintWorkspaceExport(download);
  try {
    state.workspace = await api(path, {method: "POST", body});
    state.workspaceError = "";
    paintWorkspaceStatusBar();
    paintWorkspaceSettings();
    toastMessage(message);
  } finally {
    workspaceBusy = false;
    section?.setAttribute("aria-busy", "false");
    if (progress) progress.hidden = true;
    if (download?.isConnected) paintWorkspaceExport(download);
    scheduleWorkspaceStatus();
  }
}

function localDate(date = new Date()) {
  return [date.getFullYear(), String(date.getMonth() + 1).padStart(2, "0"), String(date.getDate()).padStart(2, "0")].join("-");
}

function daysUntil(value) {
  if (!value) return Infinity;
  return Math.round((Date.parse(`${String(value).slice(0, 10)}T00:00:00Z`) - Date.parse(`${localDate()}T00:00:00Z`)) / 86400000);
}

function isOpen(item) {
  return item.status !== "submitted" && item.status !== "archived";
}

function deadlinesOf(item) {
  const deadlines = [];
  if (item.due_date) deadlines.push({item, date: item.due_date.slice(0, 10), label: "审稿截止"});
  if (item.status === "inbox" && item.reply_due_date) {
    deadlines.push({item, date: item.reply_due_date.slice(0, 10), label: "邀请回复"});
  }
  return deadlines;
}

function nearestDeadlineDays(item) {
  return Math.min(...deadlinesOf(item).map(({date}) => daysUntil(date)));
}

function dueLabel(value, open = true) {
  if (!value) return '<span class="muted">未设置</span>';
  const days = daysUntil(value);
  const date = html(String(value).slice(0, 10));
  if (open && days < 0) return `<span class="status urgent" title="${date}">逾期 ${-days} 天</span>`;
  if (open && days === 0) return `<span class="status due" title="${date}">今天截止</span>`;
  if (open && days <= 7) return `<span class="status due" title="${date}">${days} 天后</span>`;
  return `<time datetime="${date}">${date}</time>`;
}

function deadlineCell(item) {
  const dated = deadlinesOf(item);
  if (!dated.length) return dueLabel("");
  return `<div class="record-deadlines">${dated.map(({date, label}) =>
    `<div>${label === "审稿截止" && dated.length === 1 ? "" : `<small class="muted">${label}</small>`}${dueLabel(date, isOpen(item))}</div>`
  ).join("")}</div>`;
}

function statusLabel(status, hasFinalReview = false) {
  const type = status === "reviewing" ? "active" : status === "submitted" ? "done" : "";
  const label = status === "submitted" && hasFinalReview ? "已完成审稿" : statusNames[status] || status || "待审稿";
  return `<span class="status ${type}">${html(label)}</span>`;
}

function awaitingPdfLabel(item) {
  return item.awaiting_pdf ? '<span class="status due">待补 PDF</span>' : "";
}

function formatDateTime(value, includeYear = false) {
  if (!value) return "";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? String(value) : new Intl.DateTimeFormat("zh-CN", {year: includeYear ? "numeric" : undefined, month: "short", day: "numeric", hour: "2-digit", minute: "2-digit", hour12: false}).format(date);
}

function authorText(value) {
  return Array.isArray(value) ? value.join("；") : value || "";
}

function manuscriptURL(id, tab = "pdf") {
  return `#manuscript/${encodeURIComponent(id)}/${tab}`;
}

function manuscriptAPI() {
  return `/api/manuscripts/${encodeURIComponent(state.manuscript.id)}`;
}

function fileAPI(id) {
  return `/api/files/${encodeURIComponent(id)}`;
}

function artifactAPI(id) {
  return `/api/artifacts/${encodeURIComponent(id)}`;
}

function renderShell() {
  const current = state.route === "manuscript" ? "library" : state.route;
  document.body.dataset.route = state.route;
  main.dataset.route = state.route;
  document.querySelector("#nav").innerHTML = navigation.map(([key, title]) => `<a href="#${key}"${current === key ? ' aria-current="page"' : ""}>${title}</a>`).join("");
  document.querySelector("#breadcrumb").innerHTML = state.route === "manuscript" ? `<a href="#library">稿件库</a>${icon("chevronRight", 13)}<span>稿件详情</span>` : `<span>${navigation.find(([key]) => key === current)?.[1] || "工作台"}</span>`;
  document.querySelector("#workspace-ribbon").hidden = state.route === "overview";
  const date = document.querySelector("#today");
  date.dateTime = localDate();
  date.textContent = new Intl.DateTimeFormat("zh-CN", {month: "long", day: "numeric", weekday: "short"}).format(new Date());
  document.querySelector("#import-top").innerHTML = `${icon("plus", 17)}导入材料`;
  main.classList.toggle("detail-main", state.route === "manuscript");
}

function heading(title, description, action = "") {
  return `<section class="page-heading"><div><h1>${html(title)}</h1><p>${html(description)}</p></div>${action ? `<div class="actions">${action}</div>` : ""}</section>`;
}

function calendar(active) {
  const year = state.calendar.getFullYear();
  const month = state.calendar.getMonth();
  const first = new Date(year, month, 1);
  const skip = (first.getDay() + 6) % 7;
  const count = new Date(year, month + 1, 0).getDate();
  const today = localDate();
  const dated = active.flatMap(deadlinesOf);
  const deadlines = new Set(dated.map(({date}) => date));
  const labelled = ["一", "二", "三", "四", "五", "六", "日"].map(day => `<span class="calendar-label">${day}</span>`).join("");
  const cells = Array.from({length: count}, (_, index) => {
    const day = index + 1;
    const date = localDate(new Date(year, month, day));
    const dateClass = `calendar-day${date === today ? " is-today" : ""}${state.selectedDate === date ? " selected" : ""}`;
    if (deadlines.has(date)) return `<button type="button" class="${dateClass} has-due" data-action="calendar-day" data-date="${date}" aria-label="${date} 有截稿任务" aria-pressed="${state.selectedDate === date}">${day}</button>`;
    return `<span class="${dateClass}"${date === today ? ' aria-current="date"' : ""}>${day}</span>`;
  }).join("");
  const matching = state.selectedDate ? dated.filter(({date}) => date === state.selectedDate) : dated.filter(({date}) => daysUntil(date) <= 7).sort((a, b) => a.date.localeCompare(b.date)).slice(0, 4);
  const agenda = matching.length ? matching.map(({item, date, label}) => `<a href="${manuscriptURL(item.id)}"><span>${html(item.title)}</span><time datetime="${html(date)}">${label} · ${html(date.slice(5, 10))}</time></a>`).join("") : '<p class="hint">近期没有截止任务</p>';
  return `<div class="calendar"><div class="calendar-controls">${iconButton("上个月", "calendar-prev", "chevronLeft")}<strong>${year}年 ${month + 1}月</strong>${iconButton("下个月", "calendar-next", "chevronRight")}</div><div class="calendar-grid">${labelled}${'<span aria-hidden="true"></span>'.repeat(skip)}${cells}</div><div class="deadline-list">${agenda}</div></div>`;
}

function calendarPanel(active, overviewCalendar = false) {
  return `<section class="panel${overviewCalendar ? " home-calendar" : ""}" aria-labelledby="calendar-title"><header class="panel-header"><h2 id="calendar-title">截止日历</h2>${linkButton("导出日历", "/api/calendar.ics", "download")}</header><div id="calendar-view">${calendar(active)}</div></section>`;
}

function libraryTable(items, compact = false) {
  if (!items.length) {
    return state.manuscripts.length && !compact ? empty("没有符合条件的稿件", "可修改搜索词或筛选条件。", "search") : empty(compact ? "没有待审稿件" : "稿件库为空", "导入 PDF 或审稿邀请，以及相关的补充材料。", "file", button("导入材料", "import", "plus"));
  }
  return `<div class="table-wrap"><table class="library-table"><thead><tr><th scope="col">稿件</th>${compact ? "" : '<th scope="col">期刊</th>'}<th scope="col">截止日期</th><th scope="col">状态</th></tr></thead><tbody>${items.map(item => `<tr><td><a class="library-title" href="${manuscriptURL(item.id)}"><span class="file-chip">${icon("file", 17)}</span><span>${html(item.title || "未命名稿件")}${item.manuscript_number || compact && item.journal ? `<small class="table-subtitle">${html(item.manuscript_number || item.journal)}</small>` : ""}</span></a></td>${compact ? "" : `<td>${html(item.journal || "未设置")}</td>`}<td>${deadlineCell(item)}</td><td><div class="record-status">${statusLabel(item.status, item.has_final_review)}${awaitingPdfLabel(item)}</div></td></tr>`).join("")}</tbody></table></div>`;
}

function overview() {
  const items = state.manuscripts;
  const active = items.filter(isOpen);
  const urgent = active.filter(item => nearestDeadlineDays(item) <= 7);
  const queue = [...active].sort((a, b) => (nearestDeadlineDays(a) - nearestDeadlineDays(b)) || String(b.created_at || "").localeCompare(String(a.created_at || "")));
  const date = localDate();
  const weekday = new Intl.DateTimeFormat("zh-CN", {weekday: "long"}).format(new Date());
  const metrics = [
    ["全部稿件", items.length, "library"],
    ["待处理", active.length, "library?filter=open"],
    ["七天内到期或逾期", urgent.length, "deadlines"],
    [completedStatusGroup, items.filter(item => item.status === "submitted").length, "library?filter=submitted"],
  ];
  return `<section class="home-intro" aria-labelledby="home-title">
    <div class="home-intro-copy"><div class="home-date"><time datetime="${date}">${date.replaceAll("-", ".")}</time><span>${html(weekday)}</span></div>
      <h1 id="home-title">个人审稿工作台</h1><p>跟进审稿截止，从原稿批注到审稿意见。</p>
      <div class="home-intro-actions">${button("导入审稿材料", "import", "upload", "primary")}<a class="home-link" href="#library">浏览稿件库</a></div>
    </div><figure class="home-study" aria-hidden="true"><img src="/assets/cyanotype-study.webp" alt="" fetchpriority="high" draggable="false"></figure>
  </section>
  <section class="home-metrics" aria-label="审稿概况">${metrics.map(([label, count, route]) => `<a class="home-metric" href="#${route}"><span>${label}</span><strong>${count}</strong></a>`).join("")}</section>
  <div class="home-dashboard"><section class="panel home-queue" aria-labelledby="queue-title"><header class="panel-header"><h2 id="queue-title">待处理稿件</h2><a class="home-link" href="#library?filter=open">查看全部</a></header>${queue.length ? libraryTable(queue.slice(0, 5), true) : '<div class="home-empty"><h3>暂无待处理稿件</h3><p>导入审稿通知或 PDF 后，待审稿件会显示在此处。</p></div>'}</section>${calendarPanel(active, true)}</div>`;
}

function filteredManuscripts() {
  const query = state.search.trim().toLowerCase();
  const filter = state.filter;
  const matchesFilter = item => filter === "all" || filter === item.status
    || (filter === "open" && isOpen(item)) || (filter === "awaiting_pdf" && item.awaiting_pdf);
  const items = state.manuscripts.filter(item => matchesFilter(item) && (!query || [item.title, item.journal, item.manuscript_number, authorText(item.authors), item.keywords].join(" ").toLowerCase().includes(query)));
  if (state.sort === "title") return items.sort((a, b) => String(a.title).localeCompare(String(b.title), "zh-CN"));
  if (state.sort === "recent") return items.sort((a, b) => String(b.updated_at || b.created_at || "").localeCompare(String(a.updated_at || a.created_at || "")));
  return items.sort((a, b) => nearestDeadlineDays(a) - nearestDeadlineDays(b));
}

function library() {
  return `${heading("稿件库", "搜索、筛选并打开已导入的审稿材料。")}<section class="panel"><header class="panel-header"><div class="filters"><label class="field search-field">${icon("search", 17)}<input id="library-search" type="search" aria-label="搜索稿件" placeholder="标题、期刊、稿件编号、作者或关键词" value="${html(state.search)}"></label><select id="library-filter" aria-label="按状态筛选">${options({all: "全部状态", open: "待处理", awaiting_pdf: "待补 PDF", ...statusNames, submitted: completedStatusGroup}, state.filter)}</select><select id="library-sort" aria-label="稿件排序">${options({due: "按截止日期", recent: "按最近更新", title: "按稿件标题"}, state.sort)}</select></div></header><div id="library-results">${libraryTable(filteredManuscripts())}</div></section>`;
}

function deadlines() {
  const dated = state.manuscripts.filter(item => isOpen(item) && Number.isFinite(nearestDeadlineDays(item))).sort((a, b) => nearestDeadlineDays(a) - nearestDeadlineDays(b));
  return `${heading("截止日期", "查看待处理稿件的截止日期，或同步到自己的日历。", linkButton("下载 iCalendar", "/api/calendar.ics", "download"))}<div class="overview-grid"><section class="panel"><header class="panel-header"><h2>有截止日期的稿件</h2><span class="muted small">${dated.length} 项</span></header>${dated.length ? libraryTable(dated, true) : empty("暂无已设置的截止日期", "可在稿件详情的编辑信息中设置。", "calendar")}</section>${calendarPanel(dated)}</div>`;
}

function credentialStatus(config) {
  if (config.credential_source === "harness") return "已读取 DeepSeek Harness 本机配置。";
  if (config.credential_source === "direct") return "当前服务进程已载入手工填写的密钥。";
  if (config.api_key_env && typeof config.has_api_key === "boolean") {
    const variable = `<code>${html(config.api_key_env)}</code>`;
    return config.has_api_key ? `已读取环境变量 ${variable}。` : `服务进程未检测到 ${variable}。设置环境变量后请重启审稿台。`;
  }
  return config.has_api_key ? "当前服务进程已载入手工填写的密钥。" : "可填写环境变量名称。留空则使用手工填写的密钥（如有）。";
}

function settingsPage() {
  const config = state.settings || {};
  const shortcuts = [["workspace", "稿件库"], ["preferences", "使用偏好"], ["updates", "软件更新"], ["ocr", "本地 OCR"], ["provider", "模型连接"], ["inbox", "PDF 收件夹"], ["mail", "邮箱订阅"]];
  return `${heading("模型与设置", "管理稿件库、界面偏好、模型连接和邮箱订阅。")}
    <nav class="settings-shortcuts actions" aria-label="设置分区">${shortcuts.map(([section, label]) => `<button type="button" class="button" data-action="jump-settings" data-section="${section}">${label}</button>`).join("")}</nav>
    <div class="settings-stack">
    <section class="panel" id="workspace-settings" tabindex="-1" aria-labelledby="workspace-settings-title">${workspaceSettingsContent()}</section>
    ${preferencesCard()}
    ${updatesCard()}
    <section class="panel" id="ocr-settings" tabindex="-1" aria-labelledby="ocr-title">
      <header class="panel-header"><h2 id="ocr-title">本地 OCR</h2><span class="small muted" id="ocr-source"></span></header>
      <div class="panel-body settings-stack">
        <p class="hint">补读扫描页和独立图片公式。组件按用户保存，升级软件或切换稿件库后仍可使用。</p>
        <div class="settings-stack" data-ocr-controls>正在检测组件…</div>
        <p class="hint">安装和识别均不上传稿件。授权远程审稿或翻译后，所需转写文本会随正文发送。发送原页图片需另行勾选。</p>
      </div>
    </section>
    <div class="items-grid"><section class="panel" id="provider-settings" tabindex="-1"><header class="panel-header"><h2>模型连接</h2>${config.model ? `<span class="status ${config.is_remote ? "due" : "active"}">${config.is_remote ? "远程端点" : "本地端点"}</span>` : '<span class="status">未配置</span>'}</header><div class="panel-body"><form id="settings-form" class="settings-stack"><div class="form-grid">
    <label class="form-field">服务类型<select id="provider-select" name="provider">${options(Object.fromEntries(Object.entries(providers).map(([key, [label]]) => [key, label])), config.provider || "ollama")}</select></label>
    <p class="hint wide">使用 Codex CLI 请先在本机登录。已设置官方 DeepSeek 时，可在每次审稿时直接选择 DeepSeek、Codex CLI 或协同审稿，无需切换密钥。</p>
    <label class="form-field">请求超时（秒）<input name="timeout" type="number" min="5" max="600" value="${html(config.timeout || 120)}" required></label>
    <label class="form-field wide">API 基础地址<input id="base-url" name="base_url" type="url" value="${html(config.base_url || "http://127.0.0.1:11434/v1")}" required placeholder="http://127.0.0.1:11434/v1"></label>
    <label class="form-field wide">模型标识<input name="model" type="text" value="${html(config.model)}" placeholder="填写已安装或服务商提供的模型名" required></label>
    <label class="form-field wide">密钥环境变量<input id="api-key-env" name="api_key_env" type="text" value="${html(config.api_key_env)}" placeholder="例如 DEEPSEEK_API_KEY" autocomplete="off" aria-describedby="credential-status"><span id="credential-status" class="control-hint${config.api_key_env && config.has_api_key === false ? " credential-missing" : ""}" role="status">${credentialStatus(config)}</span></label>
    <label class="form-field wide">API 密钥<input name="api_key" type="password" autocomplete="new-password" placeholder="${config.has_api_key ? "已配置，留空保留" : "使用环境变量或按需要填入"}"><span class="control-hint">手工填写的密钥仅在当前服务进程中有效，长期使用可配置环境变量。</span></label>
    <label class="check wide"><input type="checkbox" name="clear_key">清除本次运行中填写的 API 密钥</label>
    </div><div class="actions"><button class="button primary" type="submit">保存设置</button>${button("测试已保存连接", "test-provider", "check")}</div><p id="settings-result" class="notice" hidden></p></form></div></section>
    <div class="settings-stack">${inboxSettingsCard()}<section class="panel"><header class="panel-header"><h2>模型与工具接入</h2></header><div class="panel-body"><ul class="resource-list"><li><strong>Ollama 与 LM Studio</strong> 启动本机服务后，填写已安装的模型，选择对应预设地址。<br><a href="https://docs.ollama.com/api/openai-compatibility" target="_blank" rel="noopener noreferrer">Ollama 接口文档</a> · <a href="https://lmstudio.ai/docs/developer/openai-compat" target="_blank" rel="noopener noreferrer">LM Studio 接口文档</a></li><li><strong>OpenAI 兼容 API</strong> 使用支持 Chat Completions 的端点，填写基础地址、模型标识和密钥。<br><a href="https://developers.openai.com/api/reference/resources/chat" target="_blank" rel="noopener noreferrer">Chat Completions 文档</a> · <a href="https://api-docs.deepseek.com/" target="_blank" rel="noopener noreferrer">DeepSeek API 文档</a></li><li><strong>Zotero</strong> 可通过稿件详情导出的 RIS 或 BibTeX 接收文献信息。<br><a href="https://www.zotero.org/support/moving_to_zotero" target="_blank" rel="noopener noreferrer">Zotero 导入文档</a></li></ul></div></section><section class="panel"><header class="panel-header"><h2>审稿保密</h2></header><div class="panel-body"><p class="hint">请按期刊规则选择可用的模型。每次运行前需要确认材料可用于 AI。远程端点还需要当次确认，处理时会向已配置端点发送稿件文本。模型草稿和标记需人工核对后使用。</p></div></section></div></div>
    ${mailSettingsCard()}</div>`;
}

function workspaceSummary() {
  const workspace = state.workspace;
  const error = state.workspaceError ? `<div class="workspace-warning"><p class="notice error">${html(state.workspaceError)}</p>${button("重试", "workspace-refresh", "retry")}</div>` : "";
  if (!workspace) return error || '<p class="hint" role="status">正在读取稿件库…</p>';
  const counts = workspace.counts || {};
  const stats = [["稿件", counts.manuscripts], ["附件", counts.files], ["定稿", counts.final_reviews], ["运行或排队的任务", counts.active_jobs]];
  const pending = workspace.pending_data_dir ? `<div class="notice workspace-pending">
    <div><strong>下次启动时切换稿件库</strong><code>${html(workspace.pending_data_dir)}</code><p>保存工作后关闭并重新打开 ReviewDesk，即可启用上述目录。</p></div>
    ${workspace.can_switch ? button("取消切换", "workspace-cancel", "close") : ""}
  </div>` : "";
  return `${error}
    <dl class="workspace-stats">${stats.map(([label, value]) => `<div><dt>${label}</dt><dd>${workspaceNumber(value)}</dd></div>`).join("")}</dl>
    <dl class="workspace-paths">
      <div><dt>当前稿件库</dt><dd><code>${html(workspace.data_dir)}</code></dd></div>
      <div><dt>PDF 收件夹</dt><dd><code>${html(workspace.inbox_dir || "默认路径")}</code></dd></div>
      <div><dt>运行方式</dt><dd>${workspaceMode(workspace)}${workspace.version ? ` · v${html(workspace.version)}` : ""}</dd></div>
      <div><dt>邮箱订阅</dt><dd>${workspace.mail_enabled ? "已启用" : "已关闭"}</dd></div>
    </dl>${pending}`;
}

function workspacePathInput(id, label) {
  return `<div class="workspace-directory-field">
    <label class="form-field">${label}<input id="${id}" name="path" type="text" required spellcheck="false" autocomplete="off" placeholder="输入本机文件夹的完整路径"></label>
    <button type="button" class="button" data-action="workspace-pick-directory"${nativeWorkspacePicker() ? "" : " hidden"}>选择文件夹</button>
  </div>`;
}

function workspaceSettingsContent() {
  const workspace = state.workspace;
  const exportDisabled = Number(workspace?.counts?.active_jobs) > 0 || workspaceBusy;
  const controls = workspace?.can_switch ? `<div class="workspace-settings-grid">
      <form id="workspace-location-form" class="workspace-settings-form">
        <h3>更改稿件库位置</h3>
        <label class="form-field">如何切换<select name="action" aria-describedby="workspace-action-hint">
          <option value="copy">复制当前稿件库</option><option value="open">打开已有稿件库</option><option value="create">新建空白稿件库</option>
        </select></label>
        <p id="workspace-action-hint" class="hint">${workspaceOperationHints.copy}</p>
        ${workspacePathInput("workspace-location-path", "目标目录")}
        <div class="actions"><button type="submit" class="button primary">保存新位置</button></div>
        <p class="notice error" data-form-error hidden></p>
      </form>
      <form id="workspace-import-form" class="workspace-settings-form">
        <h3>从备份恢复</h3>
        <label class="form-field">备份 ZIP<input name="file" type="file" accept=".zip,application/zip" required></label>
        ${workspacePathInput("workspace-import-path", "恢复目录")}
        <p class="hint">选择一个尚不存在的目录或空文件夹。恢复后可在下次启动时打开。</p>
        <div class="actions"><button type="submit" class="button">恢复备份</button></div>
        <p class="notice error" data-form-error hidden></p>
      </form>
    </div>` : workspace?.mode === "desktop"
      ? '<p class="hint">当前启动参数或环境变量已锁定稿件库目录。若需切换，请调整启动配置后重新打开 ReviewDesk。</p>'
      : workspace ? '<p class="hint">源码浏览器版可下载备份。若需打开其他稿件库，请关闭程序，并以 <code>--data-dir</code> 指定所需目录后重新启动。</p>' : "";
  return `<header class="panel-header"><h2 id="workspace-settings-title">稿件库与备份</h2>
    <a class="button" data-workspace-export aria-disabled="${exportDisabled}"${exportDisabled ? "" : ' href="/api/workspace/export"'} download${workspace && !state.workspaceError ? "" : " hidden"}>${icon("download", 16)}下载备份</a>
    </header><div class="panel-body settings-stack">
    <div id="workspace-summary" class="workspace-summary">${workspaceSummary()}</div>
    ${workspace ? '<p class="hint">备份 ZIP 包含稿件库、审稿记录和原始附件。请等后台任务和邮件检查结束后下载，并妥善保存在本机。</p>' : ""}
    ${controls}
    <p id="workspace-progress" class="hint" role="status"${workspaceBusy ? "" : " hidden"}>正在处理稿件库，请稍候…</p>
    </div>`;
}

function preferencesCard() {
  const preferences = state.preferences;
  return `<section class="panel" id="preferences-settings" tabindex="-1" aria-labelledby="preferences-title">
    <header class="panel-header"><h2 id="preferences-title">使用偏好</h2></header>
    <div class="panel-body"><form id="preferences-form" class="settings-stack">
      <div class="form-grid">
        <label class="form-field">启动时打开<select name="landing">${options(landingOptions, preferences.landing)}</select></label>
        <label class="form-field">默认 PDF 缩放<select name="pdf_zoom">${options(zoomOptions, preferences.pdf_zoom)}</select></label>
        <label class="form-field">显示模式<select name="appearance">${options(appearanceOptions, preferences.appearance)}</select></label>
      </div>
      <fieldset class="theme-field"><legend>主题颜色</legend><div class="theme-choices">${Object.entries(themeOptions).map(([theme, name]) => `<label class="theme-choice" data-theme-option="${theme}"><input type="radio" name="theme" value="${theme}"${theme === preferences.theme ? " checked" : ""}><span class="theme-swatch" aria-hidden="true"></span>${name}</label>`).join("")}</div></fieldset>
      <label class="check"><input type="checkbox" name="show_status_bar"${preferences.show_status_bar ? " checked" : ""}>显示底部状态栏</label>
      <div class="actions"><button type="submit" class="button">保存使用偏好</button></div>
      <p class="notice error" data-form-error hidden></p>
      ${state.preferencesError ? `<p class="notice error" data-preferences-read-error>${html(state.preferencesError)}</p>` : ""}
    </form></div>
  </section>`;
}

function updatesCard() {
  const preferences = state.preferences;
  return `<section class="panel" id="updates-settings" tabindex="-1" aria-labelledby="updates-title">
    <header class="panel-header"><h2 id="updates-title">软件更新</h2><span class="small muted" id="update-checked-at"></span></header>
    <div class="panel-body settings-stack">
      <div class="update-versions"><span>当前版本 <strong id="update-current-version">—</strong></span><span>GitHub 最新版本 <strong id="update-latest-version">—</strong></span></div>
      <p class="notice" id="update-status" role="status"></p>
      <div id="update-progress" class="work-progress" hidden><progress max="1" aria-label="更新下载进度"></progress><span class="small muted"></span></div>
      <div class="actions" id="update-actions">
        <button type="button" class="button" data-action="updates-check" hidden>${icon("retry", 16)}检查更新</button>
        <button type="button" class="button" data-action="updates-refresh" hidden>${icon("retry", 16)}重新读取状态</button>
        <button type="button" class="button primary" data-action="updates-download" hidden>${icon("download", 16)}下载更新</button>
        <button type="button" class="button primary" data-action="updates-install" hidden>${icon("check", 16)}退出并安装</button>
        <a class="button" id="update-release-link" href="${updateReleasePage}/latest" target="_blank" rel="noopener noreferrer">查看发行说明 ${icon("external", 15)}</a>
      </div>
      <p class="hint" id="update-install-help" hidden>请在已安装的 ReviewDesk 窗口中安装更新。</p>
      <form id="update-preferences-form" class="settings-stack" hidden>
        <label class="check"><input name="check_updates_on_start" type="checkbox"${preferences.check_updates_on_start ? " checked" : ""}>启动时检查 GitHub 更新</label>
        <label class="check"><input name="download_updates_automatically" type="checkbox"${preferences.download_updates_automatically ? " checked" : ""}>发现新版本后自动下载</label>
        <p class="hint">下载完成后，由你确认退出并安装。</p>
        <div class="actions"><button type="submit" class="button">保存更新偏好</button></div>
        <p class="notice error" data-form-error hidden></p>
      </form>
    </div>
  </section>`;
}

let ocrTimer, ocrRevision = 0;

function paintOCR() {
  const data = state.ocr;
  if (!data) return;
  const source = document.getElementById("ocr-source");
  if (source) source.textContent = ({managed: "独立运行环境", legacy: "已复用旧版组件", custom: "自定义环境"})[data.source] || "";
  const option = document.querySelector("#workflow-pdf-options");
  const input = option?.querySelector('[name="local_ocr"]');
  if (input && input.disabled === data.available) {
    input.disabled = !data.available;
    input.closest("label").hidden = !data.available;
    input.checked = data.available && !option.hidden;
    input.dispatchEvent(new Event("change", {bubbles: true}));
  }
  const failed = data.state === "error";
  const size = formattedBytes(data.total_bytes);
  const downloading = data.state === "downloading";
  const progress = downloading ? `value="${data.downloaded_bytes}" max="${data.total_bytes}"` : "";
  const controls = [];
  if (data.busy) {
    if (data.state !== "cancelling") controls.push('<button type="button" class="button" data-action="ocr-cancel">取消</button>');
  } else if (data.available || data.source === "custom") {
    controls.push('<button type="button" class="button" data-action="ocr-check">运行自检</button>');
  } else if (data.supported) {
    const label = failed ? "重新安装 OCR" : data.state === "cancelled" ? "继续安装 OCR" : "一键安装 OCR";
    controls.push(`<button type="button" class="button primary" data-action="ocr-install">${icon("download", 16)}${label}</button>`);
  }
  for (const area of document.querySelectorAll("[data-ocr-controls]")) {
    area.hidden = Boolean(area.closest("#workflow-form") && data.available);
    area.innerHTML = `<p role="status" class="notice${failed ? " error" : ""}">${html(data.message)}</p>
      ${data.busy ? `<div class="work-progress"><progress ${progress} aria-label="OCR 组件安装进度"></progress><span class="small muted">${downloading ? formattedBytes(data.downloaded_bytes) + " / " + size : ""}</span></div>` : ""}
      ${data.supported && !data.available && !data.busy ? `<p class="hint">首次从 Python 官网、PyPI 和 GitHub 下载约 ${size}，需 1 GB 可用空间。可跳过安装，仅使用 PDF 文字层。</p>` : ""}
      ${controls.length ? `<div class="actions">${controls.join("")}</div>` : ""}`;
  }
}

async function refreshOCR(action = "") {
  clearTimeout(ocrTimer);
  const revision = ++ocrRevision;
  try {
    const data = await api("/api/ocr" + (action ? "/" + action : ""), action ? {method: "POST"} : {});
    if (revision !== ocrRevision) return;
    state.ocr = data;
    paintOCR();
    if (data.busy && document.querySelector("[data-ocr-controls]")) {
      ocrTimer = setTimeout(() => refreshOCR(), 900);
    }
  } catch (error) {
    if (revision !== ocrRevision) return;
    for (const area of document.querySelectorAll("[data-ocr-controls]")) {
      area.hidden = false;
      area.innerHTML = `<p class="notice error" role="alert">${html(error.message)}</p><div class="actions"><button class="button" type="button" data-action="ocr-refresh">重新读取 OCR 状态</button></div>`;
    }
  }
}

function focusSettingsSection(section) {
  if (["workspace", "preferences", "updates", "ocr", "provider", "inbox", "mail"].includes(section)) {
    document.getElementById(`${section}-settings`)?.focus();
  }
}

function readPreferences(value) {
  return {
    landing: Object.hasOwn(landingOptions, value?.landing) ? value.landing : defaultPreferences.landing,
    pdf_zoom: Object.hasOwn(zoomOptions, value?.pdf_zoom) ? Number(value.pdf_zoom) : defaultPreferences.pdf_zoom,
    show_status_bar: typeof value?.show_status_bar === "boolean" ? value.show_status_bar : defaultPreferences.show_status_bar,
    theme: Object.hasOwn(themeOptions, value?.theme) ? value.theme : defaultPreferences.theme,
    appearance: Object.hasOwn(appearanceOptions, value?.appearance) ? value.appearance : defaultPreferences.appearance,
    check_updates_on_start: typeof value?.check_updates_on_start === "boolean" ? value.check_updates_on_start : defaultPreferences.check_updates_on_start,
    download_updates_automatically: typeof value?.download_updates_automatically === "boolean" ? value.download_updates_automatically : defaultPreferences.download_updates_automatically,
  };
}

function applyAppearance() {
  const {theme, appearance} = state.preferences;
  const scheme = appearance === "system" ? (systemAppearance?.matches ? "dark" : "light") : appearance;
  document.documentElement.dataset.theme = theme;
  document.documentElement.dataset.scheme = scheme;
  document.querySelector('meta[name="theme-color"]').content = scheme === "dark" ? "#131924" : "#f5f6f2";
}

function inboxSettingsCard() {
  const current = state.inboxSettings || {};
  const defaultPath = current.default_path ? `默认路径为 <code>${html(current.default_path)}</code>。` : "";
  return `<section class="panel" id="inbox-settings" tabindex="-1"><header class="panel-header"><h2>PDF 收件夹</h2></header><div class="panel-body"><form id="inbox-settings-form" class="settings-stack"><p class="hint">把下载的主稿 PDF 保存到这个文件夹，打开导入窗口就能直接选择。</p><label class="form-field">收件夹路径<input name="path" type="text" value="${html(current.path)}" spellcheck="false" autocomplete="off" placeholder="填写本地文件夹的完整路径" aria-describedby="inbox-path-hint"><span id="inbox-path-hint" class="control-hint inbox-path">${defaultPath}留空后保存可恢复默认路径。</span></label><div class="actions"><button class="button primary" type="submit">保存收件夹</button>${button("恢复默认", "reset-inbox", "retry")}</div><p class="notice error" data-form-error hidden></p>${current.error ? `<p class="notice error" data-inbox-read-error>${html(current.error)}</p>` : ""}</form></div></section>`;
}

function mailSettingsCard() {
  const config = state.mailSettings || {};
  if (config.error) return `<section class="panel" id="mail-settings" tabindex="-1" aria-labelledby="mail-settings-title"><header class="panel-header"><h2 id="mail-settings-title">邮箱订阅</h2></header><div class="panel-body"><p class="notice error">${html(config.error)}</p></div></section>`;
  return `<section class="panel" id="mail-settings" tabindex="-1" aria-labelledby="mail-settings-title">
    <header class="panel-header"><h2 id="mail-settings-title">邮箱订阅</h2><div class="actions"><span class="status" id="mail-enabled"></span><a class="button" href="#library?filter=awaiting_pdf">查看待补 PDF</a></div></header>
    <div class="panel-body"><form id="mail-settings-form" class="settings-stack">
      <p class="hint">审稿台运行时会通过 IMAP TLS 只读检查邮件，在本机提取稿件信息。导入后可打开记录，从 PDF 收件夹选择已下载的主稿。</p>
      <label class="check"><input type="checkbox" name="enabled"${config.enabled ? " checked" : ""}>自动检查邮箱</label>
      <div class="items-grid">
        <fieldset class="mail-fields">
          <legend>邮箱连接</legend>
          <div class="form-grid">
            ${formRow("IMAP 服务器", "host", config.host, 'placeholder="imap.example.org" autocomplete="off" spellcheck="false" maxlength="253"')}
            <label class="form-field">TLS 端口<input name="port" type="number" min="1" max="65535" value="${html(config.port ?? 993)}" required></label>
            ${formRow("邮箱账号", "username", config.username, 'placeholder="reviewer@example.org" autocomplete="off" spellcheck="false" maxlength="254"', true)}
            ${formRow("邮件文件夹", "folder", config.folder ?? "INBOX", 'autocomplete="off" spellcheck="false" maxlength="255"', true)}
            <label class="form-field wide">授权码环境变量<input name="password_env" type="text" value="${html(config.password_env ?? "REVIEWDESK_IMAP_PASSWORD")}" placeholder="REVIEWDESK_IMAP_PASSWORD" maxlength="128" autocomplete="off" spellcheck="false"><span id="mail-credential" class="control-hint"></span></label>
            <label class="form-field wide">邮箱授权码<input name="password" type="password" autocomplete="new-password" placeholder="使用环境变量或在此临时填写"><span class="control-hint">手工填写的授权码仅在当前服务进程中有效。</span></label>
            <label class="check wide"><input type="checkbox" name="clear_password">清除本次运行中填写的授权码</label>
          </div>
        </fieldset>
        <fieldset class="mail-fields">
          <legend>识别规则与检查频率</legend>
          <div class="form-grid">
            <label class="form-field wide">发件地址或域名<textarea name="sender_filters" placeholder="editorial@example.org&#10;@journals.example.org" spellcheck="false">${html((config.sender_filters || []).join("\n"))}</textarea><span class="control-hint">每行填写一个地址或以 @ 开头的域名。</span></label>
            <label class="form-field wide">主题关键词<textarea name="subject_keywords" placeholder="Invitation to Review&#10;审稿邀请">${html((config.subject_keywords || []).join("\n"))}</textarea><span class="control-hint">每行一个，命中任一即可。留空使用内置的中英文审稿通知规则。</span></label>
            <label class="form-field">检查间隔（分钟）<input name="poll_minutes" type="number" min="1" max="1440" value="${html(config.poll_minutes ?? 15)}" required></label>
            <label class="form-field">首次检查最近（天）<input name="lookback_days" type="number" min="1" max="90" value="${html(config.lookback_days ?? 7)}" required></label>
          </div>
        </fieldset>
      </div>
      <fieldset class="mail-fields">
        <legend>主稿 PDF</legend>
        <div class="settings-stack">
          <label class="check"><input type="checkbox" name="auto_download_pdf"${config.auto_download_pdf === false ? "" : " checked"}>尝试从通知中的查看投稿链接获取主稿 PDF</label>
          <p class="hint">支持 Editorial Manager，并兼容部分邮箱安全网关改写的链接。需要登录、下载超时或未取得 PDF 时，稿件会留在待补 PDF 列表。</p>
          <label class="form-field">额外信任的 HTTPS 域名<textarea name="download_hosts" placeholder="journals.example.org" spellcheck="false">${html((config.download_hosts || []).join("\n"))}</textarea><span class="control-hint">每行一个域名，只添加你认得的期刊平台。</span></label>
        </div>
      </fieldset>
      <div class="actions"><button class="button primary" type="submit">保存邮箱设置</button>${button("测试连接", "test-mail", "check")}${button("检查新邮件", "sync-mail", "retry")}</div>
      <p class="hint" id="mail-status" role="status"></p><p class="notice error" id="mail-status-error" hidden></p>
      <p class="notice" id="mail-action-result" role="status" hidden></p><p class="notice error" data-form-error role="alert" hidden></p>
    </form></div></section>`;
}

function paintMailSettings() {
  const form = document.querySelector("#mail-settings-form");
  const config = state.mailSettings;
  if (!form || !config) return;
  const {running, last_checked_at, last_success_at, last_error, last_imported, last_scanned, last_downloaded, has_more} = config.status || {};
  const badge = document.querySelector("#mail-enabled");
  badge.textContent = config.enabled ? "自动检查已开启" : "自动检查已关闭";
  badge.classList.toggle("active", Boolean(config.enabled));
  const credential = form.querySelector("#mail-credential");
  credential.textContent = config.password_configured ? "服务已读取授权码。" : "服务暂未读取授权码。设置环境变量后请重新启动审稿台。";
  form.elements.password.placeholder = config.password_configured ? "已配置，留空保留" : "使用环境变量或在此临时填写";
  const status = form.querySelector("#mail-status");
  if (running) status.textContent = "正在检查邮件…";
  else if (last_error && last_checked_at) {
    const partial = last_scanned ? `中断前已检查 ${last_scanned} 封邮件，保留了 ${last_imported ?? 0} 条录入或更新。` : "";
    status.textContent = `最近检查 ${formatDateTime(last_checked_at)}，未完成。${partial}`;
  }
  else if (last_success_at) {
    const counts = [`检查 ${last_scanned ?? 0} 封邮件`, `录入或更新 ${last_imported ?? 0} 条稿件`];
    if (config.auto_download_pdf || last_downloaded) counts.push(`获取 ${last_downloaded ?? 0} 份 PDF`);
    const queued = has_more ? (config.enabled ? "还有邮件等待下一轮检查。" : "还有邮件可继续检查。") : "";
    status.textContent = `最近同步 ${formatDateTime(last_success_at)}，${counts.join("，")}。${queued}`;
  }
  else status.textContent = "尚未检查邮件。";
  const error = form.querySelector("#mail-status-error");
  error.textContent = last_error || "";
  error.hidden = !last_error;
  const busy = form.getAttribute("aria-busy") === "true";
  form.querySelector('[type="submit"]').disabled = busy;
  for (const button of form.querySelectorAll("[data-action]")) button.disabled = busy || Boolean(running);
}

function scheduleMailStatus() {
  clearTimeout(mailStatusTimeout);
  if (state.route !== "settings") return;
  const config = state.mailSettings;
  if (config?.enabled || config?.status?.running) {
    mailStatusTimeout = setTimeout(refreshMailStatus, config.status?.running ? 1500 : 15_000);
  }
}

async function refreshMailStatus() {
  const ticket = routeTicket;
  const revision = mailSettingsRevision;
  try {
    if (document.hidden && !state.mailSettings?.status?.running) return;
    const config = await api("/api/mail/settings");
    if (ticket !== routeTicket || revision !== mailSettingsRevision) return;
    state.mailSettings = config;
    paintMailSettings();
  } catch {
    // Keep the most recent status and retry on the next refresh.
  } finally {
    if (ticket === routeTicket && revision === mailSettingsRevision) scheduleMailStatus();
  }
}

async function withMailRequest(form, request) {
  mailSettingsRevision += 1;
  clearTimeout(mailStatusTimeout);
  form.setAttribute("aria-busy", "true");
  paintMailSettings();
  try {
    await request();
  } finally {
    form.removeAttribute("aria-busy");
    paintMailSettings();
    scheduleMailStatus();
  }
}

async function saveMailSettings(form) {
  const fields = Object.fromEntries(new FormData(form));
  const rules = value => value.split(/\r?\n/).map(entry => entry.trim()).filter(Boolean);
  const body = {
    enabled: Boolean(fields.enabled),
    host: fields.host.trim(),
    port: Number(fields.port),
    username: fields.username.trim(),
    folder: fields.folder.trim(),
    password_env: fields.password_env.trim(),
    sender_filters: rules(fields.sender_filters),
    subject_keywords: rules(fields.subject_keywords),
    auto_download_pdf: Boolean(fields.auto_download_pdf),
    download_hosts: rules(fields.download_hosts),
    poll_minutes: Number(fields.poll_minutes),
    lookback_days: Number(fields.lookback_days),
    clear_password: Boolean(fields.clear_password),
  };
  if (fields.password && !body.clear_password) body.password = fields.password;
  const result = form.querySelector("#mail-action-result");
  result.hidden = true;
  await withMailRequest(form, async () => {
    const config = await api("/api/mail/settings", {method: "PUT", body});
    if (!form.isConnected) return;
    state.mailSettings = config;
    if (form.elements.password.value === fields.password) form.elements.password.value = "";
    form.elements.clear_password.checked = false;
    toastMessage("邮箱设置已保存。");
  });
}

async function runMailAction(control, action) {
  const form = control.form;
  const notice = form.querySelector("#mail-action-result");
  notice.hidden = true;
  form.querySelector("[data-form-error]").hidden = true;
  await withMailRequest(form, async () => {
    try {
      const result = await api(`/api/mail/${action}`, {method: "POST"});
      if (!form.isConnected) return;
      if (result.status) state.mailSettings.status = result.status;
      notice.classList.remove("error");
      notice.textContent = result.message || (action === "test" ? "邮箱连接成功。" : "已开始检查邮件。");
    } catch (error) {
      notice.classList.add("error");
      notice.textContent = error.message;
    }
    notice.hidden = false;
  });
}

function files() {
  return state.manuscript?.files || [];
}

const materialRoles = {auto: "自动识别", main: "主稿", supplement: "补充材料", attachment: "附件"};

function revisionLabel(revision) {
  return Number.isInteger(revision) && revision >= 0 ? `R${revision}` : "";
}

function materialLabel(file) {
  return [materialRoles[file.role], revisionLabel(file.revision)].filter(Boolean).join(" · ");
}

function pdfFiles() {
  return files().filter(file => (file.kind === "pdf" || file.mime === "application/pdf" || String(file.name).toLowerCase().endsWith(".pdf")) && Number(file.page_count) > 0);
}

function latestMainFile(candidates) {
  return candidates.filter(file => file.role === "main").sort((a, b) =>
    (b.revision ?? -1) - (a.revision ?? -1) || String(b.created_at || "").localeCompare(String(a.created_at || "")),
  )[0];
}

function currentPdf() {
  const candidates = pdfFiles();
  const selected = state.pdfExplicit && candidates.find(file => String(file.id) === String(state.fileId));
  return selected || latestMainFile(candidates) || candidates[0];
}

const decisionLabels = {accepted:"已采纳", rejected:"已否决", pending:"待决定"};
const issueScopes = {all:"全部意见",recommended:"AI 推荐",pending:"待决定",accepted:"已采纳",rejected:"已否决",check:"待核查",manual:"手工批注"};
function scopeMatch(i, filter) {
  if (filter === "all") return true;
  if (filter === "manual") return i.source === "manual";
  if (filter === "check") return Boolean(i.requires_check || i.audit_status === "uncertain" || i.ocr_quote);
  if (filter === "recommended") return Boolean(i.recommended);
  return i.source === "ai" && (i.decision || "pending") === filter;
}
function readerVersions() {
  return artifactsOf("review").filter(x=>x.kind === "review" && x.file_id === state.fileId);
}
async function loadReaderCandidates(preferred = "") {
  const ticket = routeTicket, fileId = state.fileId;
  const versions = readerVersions();
  const artifact = versions.find(x=>x.id === (preferred || state.readerReview)) || versions[0];
  state.readerData = null;
  state.readerReview = preferred === "annotations" ? preferred : artifact?.id || "";
  if (!artifact || preferred === "annotations") return;
  try {
    const data = await api(artifactAPI(artifact.id)+"/candidates?reader=true");
    if (routeTicket !== ticket || state.fileId !== fileId || state.readerReview !== artifact.id) return;
    const issues = [...data.issues, ...(data.excluded || [])].filter(i=>i.source === "ai");
    state.readerData = {fileId, artifactId:artifact.id, issues:issues.map(i=>({
      ...i, file_id:fileId, id:i.annotation_id || "candidate-"+i.key, artifactId:artifact.id,
      page:Number(i.page)>0 && i.page<=currentPdf().page_count ? Number(i.page) : null
    }))};
  } catch (error) {
    if (ticket === routeTicket) toastMessage("候选意见读取失败，当前显示已保存的批注。"+error.message, true);
  }
}
function issuesForFile(fileId) {
  const marks = (state.manuscript?.annotations || []).filter(issue => String(issue.file_id) === String(fileId));
  if (state.readerData?.fileId !== fileId || !state.readerData.issues.length) return marks;
  return [...marks.filter(x=>x.source !== "ai"), ...state.readerData.issues];
}
function voteControls(issue) {
  const stateLabel = html(decisionLabels[issue.decision] || "待决定");
  const control = (label,decision)=>`<button type="button" class="text-button" data-action="candidate-vote" data-id="${html(issue.id)}" data-decision="${decision}" aria-pressed="${decision===issue.decision}">${label}</button>`;
  return `<div class="vote-actions"><span class="status">${stateLabel}</span>${control("采纳","accepted")}${control("否决","rejected")}${control("撤销","pending")}</div>`;
}
async function voteCandidate(control) {
  const record = state.readerData;
  const issue = record?.issues.find(x=>x.id === control.dataset.id);
  if (!issue || record.fileId !== state.fileId) return;
  const decision = control.dataset.decision;
  const confirmed = decision === "accepted" && issue.requires_check;
  if (confirmed && !window.confirm("这条意见含未核实引文、反证或图表疑点。已对照原稿确认仍要采纳吗？")) return;
  const row = control.closest(".issue");
  const buttons = row.querySelectorAll("[data-decision]");
  buttons.forEach(b=>b.disabled=true);
  try {
    const result = await api(artifactAPI(record.artifactId)+"/vote", {method:"POST",body:{key:issue.key,decision,confirmed}});
    issue.decision = decision;
    const session = reviewSessions.get(record.artifactId);
    if (session) {
      if (result.selected.includes(issue.key)) session.selected.add(issue.key);
      else session.selected.delete(issue.key);
    }
    if (state.readerData !== record || !row.isConnected) return;
    if (!scopeMatch(issue,state.issueScope)) refreshReaderIssues(readerView());
    else row.querySelector(".vote-actions").outerHTML = voteControls(issue);
    refreshReaderOverlays(readerView());
    toastMessage(decisionLabels[decision]+" · 已同步到此版本的起草选择，原稿未改写。");
  } finally { buttons.forEach(b=>b.disabled=false); }
}

function issueSeverity(issue) {
  return Object.hasOwn(severityNames, issue.severity) ? issue.severity : "note";
}

function visibleIssues(fileId) {
  return issuesForFile(fileId).filter(issue => (state.issueFilter === "all" || issueSeverity(issue) === state.issueFilter) && scopeMatch(issue,state.issueScope));
}

function rectCoords(rect) {
  const [x0, y0, x1, y1] = Array.isArray(rect) ? rect : [rect?.x0 ?? rect?.x, rect?.y0 ?? rect?.y, rect?.x1 ?? Number(rect?.x) + Number(rect?.width ?? rect?.w), rect?.y1 ?? Number(rect?.y) + Number(rect?.height ?? rect?.h)];
  const coords = [x0, y0, x1, y1].map(Number);
  return coords.every(Number.isFinite) ? coords.map(value => Math.max(0, Math.min(1, value))) : null;
}

function rectStyle(rect) {
  const coords = rectCoords(rect);
  if (!coords) return "";
  const [x0, y0, x1, y1] = coords;
  if (x1 <= x0 || y1 <= y0) return "";
  return `left:${x0 * 100}%;top:${y0 * 100}%;width:${(x1 - x0) * 100}%;height:${(y1 - y0) * 100}%`;
}

function overlayMarkup(file, page) {
  return visibleIssues(file.id).filter(issue => Number(issue.page) === page).flatMap(issue => (issue.rects || []).map((rect, index) => {
    const style = rectStyle(rect);
    if (!style) return "";
    const active = String(state.annotationId) === String(issue.id);
    return `<button type="button" class="overlay ${issueSeverity(issue)}${active ? " active" : ""}" style="${style}" data-action="issue-select" data-id="${html(issue.id)}" ${index || state.marking || state.selectingWords ? 'tabindex="-1"' : ""} aria-label="${html(`定位批注 ${issue.comment_zh || issue.comment || issue.quote || ""}`.slice(0, 110))}"></button>`;
  })).join("");
}

function renderIssue(issue, includeJump = true) {
  const active = String(state.annotationId) === String(issue.id);
  const id = html(issue.id);
  const hasAnchor = Boolean(issue.rects?.length);
  const source = issue.source === "ai" ? (issue.recommended ? "AI 推荐" : "AI 候选") : "手工";
  const severity = issueSeverity(issue);
  const status = Number(issue.page) > 0 ? `第 ${Number(issue.page)} 页${hasAnchor ? "" : " · 页级批注"}` : "未定位";
  const comment = issue.comment_zh || issue.comment || issue.comment_en;
  const english = issue.comment_en && issue.comment_en !== comment ? `<details class="issue-english"><summary>英文批注</summary><p lang="en">${html(issue.comment_en)}</p></details>` : "";
  return `<article class="issue${active ? " active" : ""}" data-issue-id="${id}"><div class="issue-meta"><span class="status ${severity === "critical" ? "major" : severity}">${severityNames[severity]}</span><span class="small muted">${source} · ${status}</span></div>${issue.category ? `<h3>${html(issue.category)}</h3>` : ""}<p>${html(comment)}</p>${english}${issue.requires_check || issue.audit_status === "uncertain" ? `<p class="hint review-warning">${html(issue.manual_check || (issue.contradicted ? "存在反证，请先核对" : "证据待核实"))}</p>` : ""}${issue.quote ? `<blockquote>${html(issue.quote)}</blockquote>` : ""}<div class="issue-actions">${includeJump && Number(issue.page) > 0 ? `<button type="button" class="text-button" data-action="issue-select" data-id="${id}">定位</button>` : ""}${issue.artifactId ? voteControls(issue) : `<button type="button" class="text-button" data-action="issue-edit" data-id="${id}">编辑</button><button type="button" class="text-button" data-action="issue-delete" data-id="${id}">删除</button>`}</div></article>`;
}

function readerIssuesMarkup(file) {
  const ordered = visibleIssues(file.id).sort((a, b) => Number(a.page || Infinity) - Number(b.page || Infinity) || String(a.key || a.id).localeCompare(String(b.key || b.id), "en", {numeric:true}));
  if (ordered.length) return `<div class="issue-list" id="issue-list">${ordered.map(issue => renderIssue(issue)).join("")}</div>`;
  return state.issueFilter === "all" && state.issueScope === "all" ? empty("当前 PDF 暂无批注", "可添加页级批注，或在原页框选后标注。", "message", "", true) : empty("没有符合条件的意见", "试试切换状态或问题等级。", "message", "", true);
}

function reviewLinksMarkup(item) {
  if (!item.review_links?.length) return "";
  const links = item.review_links.map(link => {
    const label = reviewLinkNames[link.kind] || "打开期刊网站";
    const href = `/api/manuscripts/${encodeURIComponent(item.id)}/review-links/${encodeURIComponent(link.id)}/open`;
    return `<li><a class="button" href="${html(href)}" target="_blank" rel="noopener noreferrer" aria-label="${html(`${label}，${link.host}，在新标签页打开`)}">${icon("external", 16)}<span class="review-link-copy">${html(label)}<small>${html(link.host)}</small></span></a></li>`;
  }).join("");
  return `<ul class="review-links-list" aria-label="取稿与评审入口">${links}</ul>`;
}

function readerPane() {
  const file = currentPdf();
  if (!file) {
    const item = state.manuscript;
    const links = reviewLinksMarkup(item);
    const unreadable = files().some(entry => entry.kind === "pdf");
    const attachments = unreadable ? linkButton("查看已保留附件", manuscriptURL(item.id, "materials"), "file") : "";
    if (item.awaiting_pdf || links) {
      const description = unreadable ? "已保留的 PDF 暂时无法预览，可在材料页下载原件或补传可读取的版本。"
        : links ? "在期刊网站下载主稿后，补传到这条稿件记录。" : "下载主稿后，可从 PDF 收件夹选择或直接上传。";
      return `<section class="panel">${empty("等待主稿 PDF", description, "file", `<div class="review-download-actions">${links}<div class="actions centered">${attachments}${button("补传 PDF", "add-files", "upload", "primary")}</div></div>`)}</section>`;
    }
    const description = unreadable ? "已保留的 PDF 暂时无法预览，可在材料页下载原件。" : "可导入主稿 PDF，或在材料页查看已保存的其他附件。";
    return `<section class="panel">${empty("没有可阅读的 PDF", description, "file", `<div class="actions centered">${attachments}${button("添加材料", "add-files", "plus")}</div>`)}</section>`;
  }
  const controls = `${button(state.selectingWords ? "退出划词" : "划词翻译", "word-mode", "spark", state.selectingWords ? "primary" : "")}${button(state.marking ? "退出框选" : "框选批注", "mark-toggle", "edit", state.marking ? "primary" : "")}${iconButton("查看本页文本", "page-text", "file")}<button type="button" class="button reader-expand" data-action="reader-expand" aria-pressed="${state.readerExpanded}" aria-controls="reader-issue-panel">${state.readerExpanded ? "显示批注栏" : "扩展阅读"}</button>`;
  const selectionBar = state.selectingWords ? `<div class="reader-selection"><span id="selection-message" role="status">正在读取文字层…</span><div class="actions"><button type="button" class="button" id="selection-retry" data-action="translate-selection" hidden>重试翻译</button>${button("清除选区", "clear-selection")}</div><div class="reader-inline-translation" id="selection-result" aria-live="polite" hidden></div></div>` : "";
  const pages = Array.from({length: Number(file.page_count)}, (_, index) => `<div class="reader-sheet${state.marking ? " marking" : ""}${state.selectingWords ? " selecting-words" : ""}" data-page="${index + 1}" role="group" aria-label="第 ${index + 1} 页"></div>`).join("");
  return `<div class="reader-grid${state.readerExpanded ? " reader-expanded" : ""}">
    <section class="panel reader" aria-label="PDF 阅读器">
      <div class="reader-toolbar"><select id="reader-file" aria-label="选择 PDF">${pdfFiles().map(item => option(item.id, [item.name, materialLabel(item)].filter(Boolean).join(" · "), file.id)).join("")}</select>
        <div class="actions">${iconButton("上一页", "page-prev", "chevronUp", state.page <= 1)}<label class="reader-page-number"><input id="page-number" aria-label="页码" type="number" min="1" max="${Number(file.page_count)}" value="${state.page}"><span> / ${Number(file.page_count)}</span></label>${iconButton("下一页", "page-next", "chevronDown", state.page >= Number(file.page_count))}</div>
        <div class="actions">${iconButton("缩小", "zoom-out", "minus", state.zoom <= 40)}<span class="small muted" aria-label="缩放比例">${state.zoom}%</span>${iconButton("放大", "zoom-in", "plus", state.zoom >= 220)}</div>
        <div class="actions">${controls}</div>
      </div>
      ${state.marking ? '<div class="notice" role="status">在页面上拖动鼠标框选区域，松开后填写批注。</div>' : ""}
      ${selectionBar}
      <div id="reader-scroll" class="reader-scroll" tabindex="0" aria-label="连续浏览 PDF"><div class="reader-pages" style="width:${state.zoom}%">${pages}</div></div>
    </section>
    <section class="panel" id="reader-issue-panel" aria-label="PDF 批注"><header class="panel-header"><h2>批注</h2>${button("页级批注", "issue-add", "plus")}</header>
      ${readerVersions().length ? `<label class="form-field reader-version">批注来源<select id="reader-review">${readerVersions().map(x=>option(x.id,artifactVersionName(x),state.readerReview)).join("")}${option("annotations","已保存的批注（含历史标记）", state.readerReview)}</select></label>` : ""}
      <div class="reader-issue-filter"><label class="form-field">采纳状态<select id="reader-scope">${options(issueScopes,state.issueScope)}</select></label><label class="form-field">问题等级<select id="reader-issue-filter">${options({all: "全部批注", ...severityNames}, state.issueFilter)}</select></label><span class="small muted" id="reader-issue-count" role="status">${visibleIssues(file.id).length} / ${issuesForFile(file.id).length} 条</span></div>
      <div id="reader-issue-results">${readerIssuesMarkup(file)}</div>
    </section></div>`;
}

function formattedBytes(value) {
  const bytes = Number(value);
  if (!Number.isFinite(bytes) || bytes < 0) return "";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 ** 2) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / 1024 ** 2).toFixed(1)} MB`;
}

function materialsPane() {
  const item = state.manuscript;
  const links = reviewLinksMarkup(item);
  const materials = files();
  const byId = new Map(materials.map(file => [String(file.id), file]));
  const list = materials.map(file => {
    const pdf = pdfFiles().some(candidate => String(candidate.id) === String(file.id));
    const base = fileAPI(file.id);
    const previewText = file.kind === "document" && file.page_count > 0;
    const displayKind = kindNames[file.kind] || ({document: "文本稿件", invitation: "审稿邀请"}[file.kind]) || "附件";
    const previous = byId.get(String(file.previous_file_id));
    const previousLabel = previous ? [revisionLabel(previous.revision), previous.name].filter(Boolean).join(" · ") : "";
    return `<div class="file-row"><span class="file-chip">${icon("file", 16)}</span><div class="file-name"><strong>${html(file.name)}</strong><small>${html([materialLabel(file), displayKind, formattedBytes(file.size), file.page_count ? `${file.page_count} 页` : "", file.error].filter(Boolean).join(" · "))}</small>${previousLabel ? `<small>前一版 · ${html(previousLabel)}</small>` : ""}</div><div class="actions">${pdf ? `<button class="button" type="button" data-action="open-pdf" data-id="${html(file.id)}">阅读</button>${linkButton("带批注 PDF", `${base}/annotated.pdf`, "download")}` : ""}${previewText ? `<button type="button" class="button" data-action="open-text" data-id="${html(file.id)}">查看文本</button>` : ""}${linkButton("原始文件", `${base}/original`, "download", pdf)}</div></div>`;
  }).join("");
  const metadata = [
    ["期刊", item.journal], ["稿件编号", item.manuscript_number], ["作者", authorText(item.authors)],
    ["作者单位", item.affiliations], ["关键词", item.keywords], ["摘要", item.abstract],
    ["审稿截止日期", item.due_date?.slice(0, 10)], ["邀请回复期限", item.reply_due_date?.slice(0, 10)],
    ["日期要求", item.date_requirements], ["标签", item.tags], ["私人备注", item.notes],
  ];
  const actions = `<div class="actions">${pdfFiles().length ? button("从 PDF 补充信息", "extract-metadata", "file") : ""}${button("编辑", "edit-metadata", "edit")}</div>`;
  return `<div class="items-grid"><section class="panel"><header class="panel-header"><h2>审稿材料</h2>${button("添加材料", "add-files", "plus")}</header><div class="panel-body file-list">${list || empty("没有材料", "导入稿件、审稿邀请或补充文件。", "file", "", true)}</div>${links ? `<section class="panel-body review-links-section"><h3>取稿与评审入口</h3>${links}</section>` : ""}</section><section class="panel"><header class="panel-header"><h2>文献信息</h2>${actions}</header><div class="panel-body"><dl class="metadata-grid">${metadata.map(([key, value]) => `<dt>${key}</dt><dd>${html(value || "未填写")}</dd>`).join("")}</dl><div class="actions">${linkButton("导出 RIS", `${manuscriptAPI()}/bibliography?format=ris`, "download")}${linkButton("导出 BibTeX", `${manuscriptAPI()}/bibliography?format=bib`, "download")}</div></div></section></div>`;
}

function artifactsOf(kind) {
  return (state.manuscript?.artifacts || []).filter(artifact => artifact.kind === kind || kind === "review" && artifact.kind === "report");
}

function reviewVersions() {
  const current = state.manuscript?.final_review;
  const history = state.manuscript?.final_review_history || (current ? [current] : []);
  return [...history.map(entry => ({...entry, id: entry.artifact_id, kind: "final_review"})), ...artifactsOf("review")];
}

function artifactVersionName(item) {
  if (item.kind === "final_review") {
    const status = state.manuscript.final_review?.artifact_id === item.id ? "最终采用" : "历史定稿";
    return [status, formatDateTime(item.completed_at, true), item.language].filter(Boolean).join(" · ");
  }
  return [formatDateTime(item.created_at), item.model || "手工模板", item.language].filter(Boolean).join(" · ");
}

function artifactSelector(list, label) {
  if (!list.length) return "";
  return `<select id="artifact-select" class="artifact-select" aria-label="${label}">${list.map(item => option(item.id, artifactVersionName(item), state.artifactId)).join("")}</select>`;
}

function artifactExports(id, formats, includeEditor = false, draft = false) {
  return formats.map(format => {
    const label = format === "md" ? "Markdown" : format.toUpperCase();
    const url = `${artifactAPI(id)}/download?format=${format}${includeEditor ? "&include_editor=true" : ""}`;
    if (!draft) return linkButton(label, url, "download");
    const access = state.drafts.has(id) ? 'role="link" aria-disabled="true"' : `href="${html(url)}"`;
    return `<a class="button" ${access} data-draft-export="${html(url)}">${icon("download", 16)}${label}</a>`;
  }).join("");
}

function frontMatterMarkup(matter) {
  if (!matter || !Object.keys(matter).length) return "";
  const title = matter.title || {};
  const abstract = matter.abstract || {};
  const keywordList = values => Array.isArray(values) ? values : values ? [values] : [];
  const keywords = keywordList(matter.keywords?.translation);
  const originalKeywords = keywordList(matter.keywords?.source);
  const original = [title.source, originalKeywords.length, abstract.source].some(Boolean) ? `<details class="translation-original"><summary>对照原文</summary><dl>${title.source ? `<dt>题目</dt><dd>${html(title.source)}</dd>` : ""}${originalKeywords.length ? `<dt>关键词</dt><dd>${html(originalKeywords.join("；"))}</dd>` : ""}${abstract.source ? `<dt>摘要</dt><dd>${html(abstract.source)}</dd>` : ""}</dl></details>` : "";
  const untranslated = source => source ? "未生成译文" : "原文中未提取到该字段";
  return `<section class="translation-front" aria-label="题目、关键词和摘要译文">
    <div class="translation-title"><p class="translation-label">题目</p><h3>${html(title.translation || untranslated(title.source))}</h3></div>
    <div class="translation-field"><h3>关键词</h3>${keywords.length ? `<ul class="translation-keywords">${keywords.map(keyword => `<li>${html(keyword)}</li>`).join("")}</ul>` : `<p class="muted">${untranslated(originalKeywords.length)}</p>`}</div>
    <div class="translation-field"><h3>摘要</h3><p class="translation-copy${abstract.translation ? "" : " muted"}">${html(abstract.translation || untranslated(abstract.source))}</p></div>
    ${original}
  </section>`;
}

function translationPane() {
  const versions = artifactsOf("translation");
  const artifact = state.artifact;
  const startFront = button("翻译题目、关键词和摘要", "start-translate", "spark", "primary");
  const startFull = button("翻译全文", "start-translate-full", "file");
  if (!versions.length) return `<section class="panel translation">${empty("暂无译文", "可先生成中文题目、关键词和摘要，也可按原稿页码翻译全文。", "layers", `<div class="actions centered">${startFront}${startFull}</div>`)}</section>`;
  if (!artifact || String(artifact.id) !== String(state.artifactId)) return `<section class="panel"><div class="panel-body loading">正在读取译文…</div></section>`;
  const pages = Array.isArray(artifact.data?.pages) ? artifact.data.pages : [];
  const page = pages.find(item => Number(item.page) === state.translationPage) || pages[0];
  const coverage = artifact.data?.coverage || {};
  const total = Number(coverage.total_pages || pages.length);
  const translated = Number(coverage.translated_pages ?? pages.filter(item => item.text).length);
  const source = files().find(item => String(item.id) === String(artifact.file_id));
  const scope = artifact.data?.scope || (pages.length ? "full" : "front_matter");
  const summary = frontMatterMarkup(artifact.data?.front_matter);
  const unindexed = Number(coverage.unindexed_pages || 0);
  const limitNotice = scope === "full" && unindexed > 0 ? `<p class="notice spaced">${unindexed} 页超出了本次正文提取范围，需查阅原始 PDF。</p>` : "";
  const body = page ? `<section class="translation-full" aria-label="全文逐页译文"><div class="translation-page-tools"><div><h3>全文译文</h3><p class="hint">已翻译 ${translated} / ${total} 页</p></div><div class="actions"><label class="form-field translation-page">原稿页码<select id="translation-page">${pages.map(item => option(item.page, `第 ${item.page} 页`, page.page)).join("")}</select></label>${source ? `<button type="button" class="button" data-action="open-text" data-id="${html(source.id)}" data-page="${Number(page.page)}">查看本页原文</button>` : ""}</div></div><p class="translation-copy">${html(page.text || "本页未生成译文，请查阅原始文件。")}</p></section>` : "";
  return `<section class="panel translation"><header class="panel-header"><div><h2>译文</h2><p class="hint translation-version-label">${html([translationScopeNames[scope], artifact.language].filter(Boolean).join(" · "))}</p></div><div class="actions translation-controls">${artifactSelector(versions, "选择翻译版本")}${startFront}${startFull}</div></header><div class="panel-body"><div class="actions translation-exports">${artifactExports(artifact.id, ["md", "pdf", "docx"])}</div>${limitNotice}${summary}${body}${summary || body ? "" : '<p class="notice">该版本没有可显示的译文。</p>'}</div></section>`;
}

const reviewDepthNames = {quick: "快速审稿", standard: "标准审稿", deep: "深度审稿"};
const depthNotes = {
  quick: "通读和汇总，适合初筛",
  standard: "逐条查证，按需核对计算",
  deep: "三项独立审读，再复核决策"
};
function depthPicker() {
  return `<fieldset class="depth-picker wide"><legend>审稿深度</legend><div>${Object.entries(reviewDepthNames).map(([key,label]) =>
    `<label><input type="radio" name="review_depth" value="${key}"${key === "standard" ? " checked" : ""}><strong>${label}</strong><small>${depthNotes[key]}</small></label>`).join("")}</div>
    <p class="hint" id="depth-hint" aria-live="polite">标准模式通常需要 4–6 次模型请求。长稿、补充材料、翻译及重试会增加用量。</p></fieldset>`;
}

function reviewProcess(artifact) {
  const c = artifact?.data?.coverage;
  if (!c?.review_depth) return "";
  const plan = c.study_map, counts = c.audit_counts || {}, u = c.api_usage || {};
  const fmt = n => Number(n || 0).toLocaleString("zh-CN");
  const total = u.reported ? `${fmt(u.total)} tokens${u.reported < u.requests ? "（部分请求）" : ""}` : "未返回 token 用量";
  const phases = {study_map:"研究结构", review_block:"正文审读", challenge_findings:"反证复核", synthesize_review:"汇总与决策", editor_check:"独立复核", summarize_support:"补充材料", summarize_revision:"版本对照", compress_review:"证据汇总", translate:"全文翻译", translate_front_matter:"摘要翻译"};
  const labels = {keep:"保留", narrow:"收窄表述", duplicate:"重复", refuted:"反证排除", uncertain:"待人工判断", unassessed:"超出复核范围"};
  const breakdown = Object.entries(labels).filter(([k]) => counts[k]).map(([k,label]) => `${label} ${fmt(counts[k])}`).join("　");
  const adjust = c.decision_adjustment;
  return `<div class="review-process">
    <div class="review-process-line"><strong>${html(reviewDepthNames[c.review_depth])}</strong><span>${fmt(u.requests)} 次请求</span><span>${total}</span><span>工作流 ${fmt(c.workflow_seconds)} 秒</span>${c.read_cache_hit ? "<span>已复用本地解析</span>" : ""}</div>
    ${breakdown ? `<p class="hint">候选意见复核　${breakdown}</p>` : ""}
    ${c.figure_ocr_pages?.length ? `<p class="hint">本地补读图表 · PDF 第 ${c.figure_ocr_pages.map(Number).join("、")} 页</p>` : ""}
    ${c.table_checks?.length ? `<details><summary>本地跨表与数值核查（${c.table_checks.length}）</summary><p class="hint">以下为程序按印刷行计算的线索，请核对列名、单位与样本范围。</p>${c.table_checks.map(check=>`<p class="hint">${html(check.type === "join" ? check.id+" · "+check.rows.map(row=>"p."+row.page+"　"+row.row).join(" ／ ") : "p."+check.page+" · "+(check.row_prefix || check.prefix)+" · 第 "+check.column+" 列，n="+check.n+"，均值 "+check.mean+(check.sample_sd?"，样本标准差 "+check.sample_sd:"，合计 "+check.sum))}</p>`).join("")}</details>` : ""}
    ${c.corrected_pages ? `<p class="hint">根据唯一匹配的原文校正了 ${fmt(c.corrected_pages)} 条引文的页码。</p>` : ""}
    ${adjust ? `<p class="notice">决策核对　${html(reportDecisions[adjust.from])} → ${html(reportDecisions[adjust.to])}。${html(adjust.reason)}</p>` : ""}
    ${c.editor_check?.reason_zh ? `<p class="hint">独立复核　${html(c.editor_check.reason_zh)}</p>` : ""}
    ${plan ? `<details><summary>研究结构和主要假设</summary><dl>${[["objective","研究问题"],["design","方法设计"],["main_claim","核心结论"],["assumptions","前提假设"]].filter(([k])=>plan[k]).map(([k,l])=>`<dt>${l}</dt><dd>${html(plan[k])}</dd>`).join("")}</dl></details>` : ""}
    <details><summary>API 用量与处理时间</summary>
      <p class="hint">本文解析 ${fmt(c.read_seconds)} 秒。工作流单独计时，包含请求等待，并行请求的耗时会重叠。</p>
      ${u.reported ? `<p class="hint">输入 ${fmt(u.input)}　输出 ${fmt(u.output)}　缓存命中 ${fmt(u.cached)}　返回用量 ${fmt(u.reported)} / ${fmt(u.requests)} 次</p>` : ""}
      <div class="usage-table"><table><thead><tr><th>阶段</th><th>请求</th><th>输入</th><th>输出</th><th>累计秒</th></tr></thead><tbody>${Object.entries(u.stages || {}).map(([key,x])=>`<tr><td>${html(phases[key] || key)}</td><td>${fmt(x.requests)}</td><td>${x.reported ? fmt(x.input) : "—"}</td><td>${x.reported ? fmt(x.output) : "—"}</td><td>${(Number(x.request_ms)/1000).toFixed(1)}</td></tr>`).join("")}</tbody></table></div>
      ${Object.entries(u.providers || {}).map(([name,v])=>`<p class="hint">${html(providers[name]?.[0] || name)}　${fmt(v.requests)} 次 · 输入 ${fmt(v.input)} · 输出 ${fmt(v.output)} · 合计 ${fmt(v.total)} tokens</p>`).join("")}
      <p class="hint">仅统计服务商返回的 token 数，CLI 包含会话开销，结算以服务商账单为准。</p>
    </details></div>`;
}

function auditDetails(issue) {
  if (!issue.audit_status) return "";
  const status = issue.editor_hold ? "定稿核查存疑，需人工确认" : ({keep:"复核保留",narrow:"已收窄表述",duplicate:"与其他意见重复",uncertain:"需人工判断",unassessed:"未单独复核"})[issue.audit_status] || "核查依据";
  const jump = issue.audit_page && files().some(f=>f.kind === "pdf" && f.id === state.artifact?.file_id);
  return `<details class="review-quote"><summary>${status}</summary><p class="hint">${html(issue.audit_basis || "未获得独立核查依据，请对照原文。")}</p>
    ${issue.reported_page ? `<p class="hint">原报第 ${Number(issue.reported_page)} 页，依据原句校正为第 ${Number(issue.page)} 页。</p>` : ""}
    ${issue.audit_quote ? `<blockquote>${html(issue.audit_quote)}</blockquote>` : ""}
    ${jump ? `<button class="text-button" type="button" data-action="open-pdf" data-id="${html(state.artifact.file_id)}" data-page="${Number(issue.audit_page)}">核对第 ${Number(issue.audit_page)} 页</button>` : ""}</details>`;
}

function readingDetails(artifact) {
  const c = artifact?.data?.coverage;
  if (!c?.review_blocks) return "";
  const link = n => `<button type="button" class="text-button" data-action="open-pdf" data-id="${html(artifact.file_id)}" data-page="${Number(n)}">第 ${Number(n)} 页</button>`;
  const list = (label, numbers) => numbers?.length ? `<p>${label}　${numbers.map(link).join("、")}</p>` : "";
  const formulaList = c.formula_ocr || [];
  const arithmetic = c.arithmetic_checks || [];
  const contradicted = (artifact.data.issues || []).filter(item => item.contradicted);
  const blocked = formulaList.filter(item => item.conflict).length;
  const caution = arithmetic.length || c.ocr_failed_pages?.length || c.ocr_unavailable || c.low_text_pages?.length ||
    c.unseen_figure_pages?.length || c.attachment_link_pages?.length || c.legacy_math_pages?.length ||
    c.formula_image_pages?.some(n => !formulaList.some(item => item.page === n));
  const mode = c.full_text_check ? "全文交叉核对" : c.review_blocks === 1 ? "所选正文一次审读" : `分 ${Number(c.review_blocks)} 段审读后汇总`;
  const group = (label, numbers) => numbers?.length ? `<details class="spaced"><summary>${label}（${numbers.length} 页）</summary><p>${numbers.map(link).join("、")}</p></details>` : "";
  const images = c.vision_pages?.length ? `已附 ${c.vision_pages.length} 页原图` : "未发送页图";
  return `<details class="reading-check spaced" ${caution ? "open" : ""}><summary class="small">${mode} · ${images}${caution ? " · 有页面待核读" : ""}</summary>
    <div class="hint spaced">匹配仅表明引文出现在提取文本中。公式上下标、矩阵、图表曲线和 OCR 数值仍需对照原页。
    ${c.ocr_unavailable ? "<p>本地 OCR 暂不可用，已保留原有文字层。</p>" : ""}
    ${arithmetic.length ? `<details open><summary>数量与均值复算（${arithmetic.length} 处待核对）</summary>
      <p>按表格首列为数量、第二列为总数试算。请核对列名、样本范围、单位和舍入方式。这里只列线索，不会自动写入意见。</p>
      ${arithmetic.map(a=>`<p>${link(a.page)}　<strong>${html(a.if_same_units_and_population)}</strong></p><blockquote>${html(a.passage)}</blockquote>`).join("")}</details>` : ""}
    ${c.excluded_review_pages?.length ? "<p>保留 PDF 原页码。封面、投稿系统附页、重复标记稿及作者回复等未计入正文审读页数。</p>" : ""}
    ${contradicted.length ? `<details class="spaced"><summary>模型复核时排除的意见（${contradicted.length} 条）</summary><p>这些意见可能与原文冲突，未列入可选意见。请对照原文自行判断。</p>${contradicted.map(item => `<p>${link(item.page)}　${html(item.comment_zh || item.comment_en || item.comment)}</p>`).join("")}</details>` : ""}
    ${list("仅有附件下载提示，需另行提供原件", c.attachment_link_pages)}
    ${group("未发送原图的独立图页，请人工核读", c.unseen_figure_pages)}
    ${group("旧版公式字体，分式和矩阵需对照原页", c.legacy_math_pages)}
    ${group("已优先审读清稿，以下为重复标记稿", c.duplicate_marked_pages)}
    ${group("已识别的作者回复，未作为当前正文", c.response_pages)}
    ${group("已用于复核的作者回复摘录", c.response_excerpt_pages)}
    ${group("PDF 内的补充材料", c.embedded_supplement_pages)}
    ${group("已提供给模型核对的相关段落", c.cross_check_pages)}
    ${group("未计入正文审读的全部页码", c.excluded_review_pages)}
    ${list("疑似公式或数学表达式", c.math_pages)}
    ${list("疑似图片公式", c.formula_image_pages)}
    ${list("已用本地 OCR 补读", c.ocr_pages)}
    ${list("文字较少或存在乱码", c.low_text_pages)}
    ${list("OCR 失败、结果不一致或超出限制", c.ocr_failed_pages)}
    ${list("已发送给模型的主稿页图", c.vision_pages)}
    ${formulaList.length ? `<details class="spaced"><summary>公式识别记录（${formulaList.length} 条，${blocked} 条有分歧）</summary>
      ${formulaList.map(item => `<p>${link(item.page)} ${html(item.label)} · ${item.conflict ? "识别有分歧，未采用此转写" : "已提供给模型，需复核"}<br><code style="overflow-wrap:anywhere">${html(item.latex)}</code></p>`).join("")}</details>` : ""}
    </div></details>`;
}

function reviewEvidence(artifact) {
  const coverage = artifact?.data?.coverage;
  const unindexed = Number(coverage?.unindexed_pages || 0);
  const extracted = Number(coverage?.extracted_chars || 0);
  const truncated = Array.isArray(coverage?.truncated_pages) ? coverage.truncated_pages : [];
  const unverified = (artifact?.data?.issues || []).filter(issue => issue.verified === false);
  const details = coverage?.total_pages ? `<p class="notice spaced">已审读 ${Number(coverage.reviewed_pages || 0)} / ${Number(coverage.total_pages)} 页，${Number(coverage.verified_issues || 0)} 条引文已匹配到提取文本，${Number(coverage.pdf_located_issues || 0)} 条已定位到 PDF。${extracted > 0 ? `主稿共提取 ${extracted.toLocaleString("zh-CN")} 字符。` : ""}${coverage.missing_pages?.length ? `缺少文字层的页码为 ${html(coverage.missing_pages.join("、"))}。` : ""}${truncated.length ? `第 ${html(truncated.join("、"))} 页仅提取部分正文，请对照原稿核读。` : ""}${unindexed > 0 ? `${unindexed} 页超出了本次正文提取范围，需查阅原始 PDF。` : ""}</p>` : "";
  const list = unverified.length ? `<details class="spaced"><summary class="small">待核验问题（${unverified.length}）</summary><p class="hint spaced">以下条目未匹配到可核验的原文，需对照原稿确认。</p><div class="issue-list">${unverified.map(issue => `<article class="issue"><div class="issue-meta"><span class="status minor">待核验</span>${issue.page ? `<span class="small muted">第 ${html(issue.page)} 页</span>` : ""}</div>${issue.category ? `<h3>${html(issue.category)}</h3>` : ""}<p>${html(issue.comment)}</p>${issue.quote ? `<blockquote>${html(issue.quote)}</blockquote>` : ""}${issue.request ? `<p>${html(issue.request)}</p>` : ""}</article>`).join("")}</div></details>` : "";
  return `${reviewProcess(artifact)}${details}${readingDetails(artifact)}${list}`;
}

function reportPane() {
  const versions = reviewVersions();
  const artifact = state.artifact;
  const controls = `<div class="actions">${button("从模板生成", "create-report", "plus")}${button("运行 AI 审稿", "start-review", "spark")}${button(state.manuscript.final_review ? "记录新定稿" : "完成审稿", "complete-review", "check", "primary")}</div>`;
  if (!versions.length) return `<section class="panel"><div class="empty"><div class="empty-icon">${icon("message", 26)}</div><h3>暂无审稿意见</h3><p>从固定模板起草，也可由 AI 汇总问题，再人工修订。</p><div class="actions centered">${controls}</div></div></section>`;
  if (!artifact || String(artifact.id) !== String(state.artifactId)) return `<section class="panel"><div class="panel-body loading">正在读取审稿意见…</div></section>`;
  const edit = artifact.kind === "final_review" ? "" : button("编辑当前意见", "report-open-editor", "edit");
  const heading = `<header class="panel-header"><div class="actions"><h2>审稿意见</h2>${artifactSelector(versions, "选择审稿意见版本")}${edit}</div>${controls}</header>`;
  if (artifact.kind === "final_review") return `<section class="panel">${heading}${finalReviewPane(artifact, versions.find(item => item.id === artifact.id))}</section>`;
  const session = reviewSessions.get(artifact.id);
  return `<div class="report-workbench${state.focusedReportId === artifact.id ? " report-focus" : ""}"><section class="panel">${heading}<div class="panel-body report-overview">${reviewEvidence(artifact)}${session?.error ? `<div class="notice error report-session-error">${html(session.error)} ${button("重试读取候选", "review-candidates-retry", "retry")}</div>` : ""}</div></section>${session?.data ? reviewWorkbench(session) : ""}${reportEditor(artifact, !session?.data?.issues?.length)}</div>`;
}

function finalReviewPane(artifact, record) {
  const current = artifact.id === state.manuscript.final_review?.artifact_id;
  const stamp = record?.completed_at || artifact.created_at;
  const recommendation = reportDecisions[record?.recommendation || artifact.data?.recommendation];
  return `<section class="panel-body final-review" aria-labelledby="final-review-title">
    <div class="final-review-title"><h3 id="final-review-title">${current ? "最终采用的审稿意见" : "历史定稿"}</h3><span class="status done">只读</span></div>
    <p class="hint">完成记录 <time datetime="${html(stamp)}">${html(formatDateTime(stamp, true))}</time>${recommendation ? ` · 源版本建议 ${html(recommendation)}` : ""}</p>
    <pre class="final-review-text">${html(artifact.data?.markdown || artifact.markdown || "")}</pre>
    <div class="actions spaced">${artifactExports(artifact.id, ["md", "docx", "pdf"])}</div>
    <details class="spaced"><summary class="small">含编辑保密意见 · 私下使用</summary><div class="actions spaced">${artifactExports(artifact.id, ["md", "docx", "pdf"], true)}</div></details>
  </section>`;
}

function reportEditor(artifact, openByDefault) {
  const dirty = state.drafts.has(artifact.id);
  const markdown = state.drafts.get(artifact.id) ?? (artifact.data?.markdown || artifact.markdown || "");
  const focused = state.focusedReportId === artifact.id;
  return `<section class="panel report-editor" id="report-editor">
    <details id="report-editor-toggle"${openByDefault || openReportEditors.has(artifact.id) || dirty || focused ? " open" : ""}>
      <summary>编辑与导出当前版本</summary>
      <div class="panel-body">
        <form id="report-form" data-artifact-id="${html(artifact.id)}">
          <div class="report-edit-bar"><div class="report-edit-label"><label for="report-markdown">审稿意见</label><span class="control-hint">Markdown</span></div><div class="actions"><button type="button" class="button" data-action="report-focus" aria-pressed="${focused}">${focused ? "退出专注编辑" : "专注编辑"}</button><button class="button primary" type="submit" title="保存修订（Ctrl+S）">保存修订</button></div></div>
          <textarea id="report-markdown" name="markdown" class="report-area" spellcheck="false" required>${html(markdown)}</textarea>
          <p class="hint report-edit-status" id="report-draft-status" data-dirty="${dirty}" role="status">${dirty ? "有未保存的修订，请先保存再导出。" : "当前版本已保存"}</p>
          <p class="hint report-export-hint">作者版导出只包含给作者的内容，编辑保密意见可另行导出。</p>
          <div class="actions report-export-actions">${artifactExports(artifact.id, ["md", "docx", "pdf"], false, true)}</div>
        </form>
        <details class="spaced"><summary class="small">含编辑保密意见 · 私下使用</summary><div class="actions spaced">${artifactExports(artifact.id, ["md", "docx", "pdf"], true, true)}</div></details>
      </div>
    </details>
  </section>`;
}

function toggleReportFocus(control) {
  const editor = control.closest(".report-workbench");
  if (!editor || !state.artifact) return;
  const focused = state.focusedReportId !== state.artifact.id;
  state.focusedReportId = focused ? state.artifact.id : "";
  editor.classList.toggle("report-focus", focused);
  control.setAttribute("aria-pressed", String(focused));
  control.textContent = focused ? "退出专注编辑" : "专注编辑";
  if (focused) editor.querySelector("#report-markdown")?.focus();
}

function warnBeforeUnload(event) {
  event.preventDefault();
  event.returnValue = true;
}

function setReportDraft(id, markdown, savedMarkdown) {
  const dirty = markdown !== savedMarkdown;
  if (dirty) state.drafts.set(id, markdown);
  else state.drafts.delete(id);
  if (state.drafts.size) window.addEventListener("beforeunload", warnBeforeUnload);
  else window.removeEventListener("beforeunload", warnBeforeUnload);

  const form = document.querySelector("#report-form");
  if (form?.dataset.artifactId !== String(id)) return;
  const status = form.querySelector("#report-draft-status");
  if (status.dataset.dirty !== String(dirty)) {
    status.dataset.dirty = String(dirty);
    status.textContent = dirty ? "有未保存的修订，请先保存再导出。" : "当前版本已保存";
  }
  for (const link of form.closest("#report-editor").querySelectorAll("[data-draft-export]")) {
    if (dirty) {
      link.removeAttribute("href");
      link.setAttribute("role", "link");
      link.setAttribute("aria-disabled", "true");
    } else {
      link.href = link.dataset.draftExport;
      link.removeAttribute("role");
      link.removeAttribute("aria-disabled");
    }
  }
}

function issueLanguage(issue, language) {
  const requested = issue[`comment_${language}`];
  if (requested) return requested;
  if (!issue.comment_zh && !issue.comment_en && issue.comment) {
    const sourceLanguage = /[\u3400-\u9fff]/.test(issue.comment) ? "zh" : "en";
    if (sourceLanguage === language) return issue.comment;
  }
  return "";
}

function candidateCard(issue, session) {
  const style = issue.severity === "critical" ? "major" : ["major", "minor", "info"].includes(issue.severity) ? issue.severity : "";
  const where = issue.page ? `第 ${Number(issue.page)} 页` : "";
  const languages = session.display_language === "bilingual" ? ["zh", "en"] : [session.display_language];
  const comment = languages.map(language => {
    const message = issueLanguage(issue, language);
    if (!message) return "";
    const revision = issue[`request_${language}`] || (languages.length === 1 ? issue.request : "");
    return `<div${session.display_language === "bilingual" ? ` lang="${language === "zh" ? "zh-CN" : "en"}"` : ""}>${session.display_language === "bilingual" ? `<span class="review-lang-label">${language === "zh" ? "中文" : "English"}</span>` : ""}<p>${html(message)}</p>${revision ? `<p class="review-request"${session.include_requests ? "" : " hidden"}><strong>${language === "zh" ? "建议修改 " : "Suggested revision "}</strong>${html(revision)}</p>` : ""}</div>`;
  }).join("");
  const index = html(issue.key);
  return `<article class="review-candidate"><div class="review-candidate-meta"><label class="check review-candidate-check"><input type="checkbox" form="review-compose" name="review_issue" value="${index}"${issue.excluded ? " disabled" : ""}${session.selected.has(issue.key) ? " checked" : ""}><span class="status ${style}">${html(severityNames[issue.severity] || "意见")}</span><span class="review-candidate-category">${html(issue.category || (issue.source === "manual" ? "手工批注" : "审稿意见"))}</span></label><small class="muted">${html([issue.source === "manual" ? "手工" : issue.ocr_quote ? "AI · OCR 待核对" : "AI", where].filter(Boolean).join(" · "))}</small></div>
    <div class="candidate-flags">${issue.source === "ai" ? `<span class="status">${issue.recommended ? "AI 推荐" : "候选"}</span><small>${html(decisionLabels[issue.decision] || "待决定")}</small>` : ""}
    ${where && state.artifact.file_id && pdfFiles().some(x=>x.id===state.artifact.file_id) ? `<button type="button" class="text-button" data-action="open-pdf" data-id="${html(state.artifact.file_id)}" data-page="${Number(issue.page)}" data-key="${index}">定位原页</button>` : ""}</div>
    ${issue.excluded || issue.manual_check ? `<p class="hint review-warning">${html(issue.manual_check || (issue.contradicted ? "存在反证" : "原文引句未能唯一匹配"))} · 请先到 PDF 核实后采纳</p>` : ""}
    <div class="review-candidate-text${session.display_language === "bilingual" ? " paired" : ""}">${comment || '<p class="hint">该语言版本待补齐。</p>'}</div>${auditDetails(issue)}${issue.quote ? `<details class="review-quote"><summary>${issue.ocr_quote ? "OCR 引文，需对照原页" : "原文证据"}</summary><blockquote>${html(issue.quote)}</blockquote>${where && files().some(file => file.id === state.artifact?.file_id && file.kind === "pdf") ? `<button type="button" class="text-button" data-action="open-pdf" data-id="${html(state.artifact.file_id)}" data-page="${Number(issue.page)}">对照 PDF 第 ${Number(issue.page)} 页</button>` : ""}</details>` : ""}</article>`;
}

function assessmentMarkup(session) {
  const sections = session.data.overview || [];
  if (!sections.length) return '<p class="hint">此版本未生成整体评审建议。新版审稿会分项评价贡献、设计、推论与修改优先级。</p>';
  return `<details open class="panel overview-review"><summary>整体结构化评审建议</summary><div class="assessment-grid">${sections.map(x=>
    `<article><h3>${html(x.title)}</h3>${x.zh && session.display_language !== "en" ? `<p>${html(x.zh)}</p>` : ""}
    ${x.en && session.display_language !== "zh" ? `<p lang="en">${html(x.en)}</p>` : ""}
    ${x.pages?.length ? `<small class="muted">PDF 第 ${x.pages.map(Number).join("、")} 页</small>` : ""}</article>`).join("")}</div></details>`;
}
function candidateRows(session) {
  return [...(session.data.issues || []), ...(session.data.excluded || []).map(i=>({...i,excluded:true}))];
}
function candidateListMarkup(session) {
  const matches = candidateRows(session).filter(i=>
    (session.scope === "selected" ? session.selected.has(i.key) : scopeMatch(i, session.scope)) &&
    (session.severity === "all" || issueSeverity(i) === session.severity));
  return matches.length ? matches.map(i=>candidateCard(i, session)).join("") : '<p class="hint">没有符合筛选条件的意见。</p>';
}
function reviewWorkbench(session) {
  const candidates = candidateRows(session);
  const hasSelection = session.selected.size > 0;
  const showZh = session.display_language !== "en";
  const showEn = session.display_language !== "zh";
  return assessmentMarkup(session) + `<div class="review-board">
    <section class="panel review-candidates"><header class="panel-header">
      <div><h2>候选意见</h2><p id="review-selection" class="hint" aria-live="polite">已选 ${session.selected.size} / ${candidates.length}</p></div>
      <div class="actions">${candidates.length ? `${button("恢复建议选择", "review-reset-selection")}${button("清空选择", "review-clear-selection")}` : ""}</div>
    </header>
    <div class="reader-issue-filter"><label class="form-field">意见范围<select id="review-scope">${options({...issueScopes,selected:"已勾选"},session.scope)}</select></label><label class="form-field">问题等级<select id="review-severity">${options({all:"全部等级",...severityNames},session.severity)}</select></label></div>
    <div class="panel-body review-card-stack">${candidateListMarkup(session)}</div></section>
    <section class="panel review-config"><header class="panel-header"><h2>起草设置</h2></header><div class="panel-body">
      <form id="review-compose" class="settings-stack">
        <div class="form-grid">
          <label class="form-field">意见语言<select name="display_language" id="review-language">${options(reportLanguages, session.display_language)}</select></label>
          <label class="form-field">审稿结论<select name="recommendation">${options(reportDecisions, session.recommendation)}</select></label>
        </div>
        ${session.data.overview?.length ? `<label class="check"><input type="checkbox" name="include_overview"${session.include_overview ? " checked" : ""}>把整体评审建议写入草稿</label>` : ""}
        <label class="check"><input type="checkbox" name="include_requests"${session.include_requests ? " checked" : ""}>附带逐条修改建议</label>
        <div class="actions">
          <button type="submit" class="button primary"${hasSelection ? "" : " disabled"}>${icon("file", 16)}生成选中意见草稿</button>
          <button type="button" class="button" data-action="review-bilingual"${candidates.length ? "" : " disabled"}>${icon("spark", 16)}精简并生成双语</button>
        </div>
        <p class="notice error" data-form-error hidden></p>
        <label class="form-field"${showZh ? "" : " hidden"}>中文短摘要<textarea name="summary_zh" rows="2" spellcheck="false">${html(session.summary_zh)}</textarea></label>
        <label class="form-field"${showEn ? "" : " hidden"}>英文短摘要<textarea name="summary_en" rows="2" spellcheck="false">${html(session.summary_en)}</textarea></label>
      </form></div></section>
  </div>`;
}

function jobsMarkup() {
  const jobs = state.manuscript?.jobs || [];
  if (!jobs.length) return "";
  const job = jobs.find(item => activeStates.has(item.state)) || jobs[0];
  const active = activeStates.has(job.state);
  const status = {queued: "已排队", running: "处理中", completed: "已完成", failed: "失败", cancelled: "已取消"}[job.state] || job.state;
  const progress = Math.max(0, Math.min(1, Number(job.progress) || 0));
  const detail = job.error || job.message || "";
  return `<div class="notice job-banner${job.state === "failed" ? " error" : ""}" role="status"><div class="work-progress"><strong>${html(modeNames[job.mode] || "自动化任务")} · ${html(status)}</strong>${active ? `<progress value="${progress}" max="1" aria-label="任务进度"></progress><span>${Math.round(progress * 100)}%</span>` : ""}${detail && detail !== status ? `<span>${html(detail)}</span>` : ""}</div>${active ? `<button class="button" type="button" data-action="cancel-job" data-id="${html(job.id)}">取消任务</button>` : ""}</div>`;
}

function manuscriptPage() {
  const item = state.manuscript;
  const tabs = [["pdf", "PDF 与批注"], ["materials", "材料与文献信息"], ["translation", "翻译"], ["report", "审稿意见"]];
  const content = state.tab === "materials" ? materialsPane() : state.tab === "translation" ? translationPane() : state.tab === "report" ? reportPane() : readerPane();
  const mainAction = item.awaiting_pdf ? button("补传 PDF", "add-files", "upload", "primary") : button("自动化处理", "start-full", "spark", "primary");
  const completion = state.tab === "report" ? "" : item.final_review ? button("查看定稿", "view-final-review", "check") : button("完成审稿", "complete-review", "check");
  const status = statusLabel(item.status, Boolean(item.final_review));
  return `<section class="page-heading detail-heading"><div><h1>${html(item.title || "未命名稿件")}</h1><div class="detail-meta">${item.journal ? `<span>${html(item.journal)}</span>` : ""}${item.manuscript_number ? `<span>${html(item.manuscript_number)}</span>` : ""}${status}${awaitingPdfLabel(item)}<span>${icon("calendar", 16)} ${dueLabel(item.due_date, isOpen(item))}</span></div></div><div class="actions">${button("编辑信息", "edit-metadata", "edit")}${completion}${mainAction}</div></section><div id="job-banner">${jobsMarkup()}</div><nav class="tabs" aria-label="稿件工作区">${tabs.map(([key, name]) => `<a href="${manuscriptURL(item.id, key)}" class="tab"${state.tab === key ? ' aria-current="page"' : ""}>${name}</a>`).join("")}</nav><div id="manuscript-pane">${content}</div>`;
}

function displayError(error) {
  main.innerHTML = `<section class="panel">${empty("读取失败", error.message, "retry", button("重试", "retry", "retry"))}</section>`;
}

function renderMain() {
  const position = readerPosition();
  renderShell();
  main.setAttribute("aria-busy", "false");
  main.innerHTML = state.route === "library" ? library() : state.route === "deadlines" ? deadlines() : state.route === "settings" ? settingsPage() : state.route === "manuscript" ? manuscriptPage() : overview();
  wireReader(position);
  if (state.route === "settings") {
    paintMailSettings();
    paintUpdates();
    refreshOCR();
  }
}

function readerView() {
  return readerViews.get(document.querySelector("#reader-scroll"));
}

function readerPosition(view = readerView()) {
  const page = view?.pages[view.readingPage - 1];
  if (!page || String(view.file.id) !== String(state.fileId)) return null;
  return {fileId: view.file.id, page: view.readingPage,
    offset: (view.viewport.scrollTop - page.offsetTop) / Math.max(1, page.offsetHeight),
    horizontal: view.viewport.scrollLeft / Math.max(1, page.offsetWidth)};
}

function setReaderPosition(view, page, offset = 0, horizontal = null) {
  const sheet = view.pages[page - 1];
  if (!sheet) return;
  view.viewport.scrollTop = sheet.offsetTop + offset * sheet.offsetHeight;
  if (horizontal !== null) view.viewport.scrollLeft = horizontal * sheet.offsetWidth;
  view.pin = {page, scrollTop: view.viewport.scrollTop};
}

function pageAtOffset(view, offset) {
  let low = 0;
  let high = view.pages.length - 1;
  while (low < high) {
    const mid = Math.floor((low + high) / 2);
    const sheet = view.pages[mid];
    if (sheet.offsetTop + sheet.offsetHeight <= offset) low = mid + 1;
    else high = mid;
  }
  return low + 1;
}

function applyReaderLayout(view, dimensions) {
  const position = readerPosition(view);
  for (const {page, width, height} of dimensions) {
    const sheet = view.pages[page - 1];
    if (sheet && Number.isFinite(width) && Number.isFinite(height) && width > 0 && height > 0) {
      sheet.style.aspectRatio = `${width} / ${height}`;
    }
  }
  if (position) setReaderPosition(view, position.page, position.offset, position.horizontal);
  queueReaderFrame(view);
}

function requestReaderLayout(view, page) {
  const start = Math.floor((page - 1) / readerLayoutBatch) * readerLayoutBatch + 1;
  const {layout} = view;
  if (layout.requested.has(start)) return;
  layout.requested.add(start);
  api(`${fileAPI(view.file.id)}/page-layout?start=${start}&limit=${readerLayoutBatch}`).then(data => {
    const dimensions = Array.isArray(data?.pages) ? data.pages : [];
    for (const item of dimensions) layout.sizes.set(item.page, item);
    const current = readerView();
    if (current?.layout === layout) applyReaderLayout(current, dimensions);
  }).catch(() => {
    // Loaded images still supply their page aspect ratio if layout data is unavailable.
  });
}

function mountReaderPage(view, page) {
  const sheet = view.pages[page - 1];
  if (!view.mounted.has(page)) {
    view.mounted.add(page);
    sheet.innerHTML = `<img class="reader-image" alt="${html(view.file.name)}第 ${page} 页" decoding="async" draggable="false"><div class="reader-layer reader-annotations">${overlayMarkup(view.file, page)}</div><div class="reader-layer reader-word-highlights" aria-hidden="true"></div><p class="notice error reader-page-error" hidden>本页加载失败。可在材料页打开原始文件。</p>`;
    const image = sheet.querySelector("img");
    const error = sheet.querySelector(".reader-page-error");
    image.addEventListener("error", () => { error.hidden = false; });
    image.addEventListener("load", () => {
      error.hidden = true;
      if (image.isConnected && !view.layout.sizes.has(page) && image.naturalWidth && image.naturalHeight) {
        const dimensions = {page, width: image.naturalWidth, height: image.naturalHeight};
        view.layout.sizes.set(page, dimensions);
        applyReaderLayout(view, [dimensions]);
      }
    });
  }
  const image = sheet.querySelector("img");
  const width = Math.min(4096, Math.max(256, Math.ceil(sheet.clientWidth * Math.max(1.5, window.devicePixelRatio || 1) / 128) * 128));
  if (Number(image.dataset.width || 0) < width) {
    image.dataset.width = width;
    image.fetchPriority = page === state.page ? "high" : "auto";
    image.src = `${fileAPI(view.file.id)}/pages/${page}/image?width=${width}`;
  }
  if (state.selectingWords) prepareWordSelection(sheet, view.file, page);
}

function updateReaderPageControls(view) {
  const input = document.querySelector("#page-number");
  if (input) {
    if (document.activeElement !== input || input.value === input.defaultValue) input.value = state.page;
    input.defaultValue = state.page;
  }
  const previous = document.querySelector('[data-action="page-prev"]');
  const next = document.querySelector('[data-action="page-next"]');
  if (previous) previous.disabled = state.page <= 1;
  if (next) next.disabled = state.page >= view.pages.length;
}

function queueReaderFrame(view) {
  if (!view.frame) view.frame = requestAnimationFrame(() => {
    view.frame = 0;
    paintReader(view);
  });
}

function paintReader(view) {
  const {viewport, pages} = view;
  if (!viewport.isConnected || state.route !== "manuscript" || state.tab !== "pdf" || state.fileId !== view.file.id) return;
  const top = viewport.scrollTop;
  if (view.pin && Math.abs(view.pin.scrollTop - top) > 1) view.pin = null;
  const reading = view.pin?.page || pageAtOffset(view, top + Math.min(110, viewport.clientHeight * .2));
  view.readingPage = reading;
  if (state.page !== reading) {
    state.page = reading;
    clearWordSelection();
    updateReaderPageControls(view);
  }
  const first = Math.max(1, Math.min(reading, pageAtOffset(view, top)) - 1);
  const last = Math.min(pages.length, Math.max(reading, pageAtOffset(view, top + viewport.clientHeight)) + 1);
  for (const page of view.mounted) {
    if (page >= first && page <= last) continue;
    const sheet = pages[page - 1];
    pdfWordLayers.delete(sheet);
    sheet.replaceChildren();
    view.mounted.delete(page);
  }
  const nearby = Array.from({length: last - first + 1}, (_, index) => first + index);
  nearby.sort((a, b) => Math.abs(a - reading) - Math.abs(b - reading));
  for (const page of nearby) {
    requestReaderLayout(view, page);
    mountReaderPage(view, page);
  }
  paintReaderSelection(view);
}

function wireReader(position) {
  readerResize?.disconnect();
  const session = activeReviewSession();
  const cards = document.querySelector(".review-card-stack");
  if (session && cards) {
    cards.scrollTop = session.scroll || 0;
    if (session.windowScroll != null) {
      window.scrollTo(0,session.windowScroll);
      session.windowScroll=null;
    }
  }
  const viewport = document.querySelector("#reader-scroll");
  const file = viewport && currentPdf();
  if (!file) return;
  if (readerLayout?.id !== file.id) readerLayout = {id: file.id, sizes: new Map(), requested: new Set()};
  const view = {viewport, file, pages: [...viewport.querySelectorAll(".reader-sheet")],
    layout: readerLayout, mounted: new Set(), pin: null, frame: 0, readingPage: state.page};
  readerViews.set(viewport, view);
  for (const {page, width, height} of readerLayout.sizes.values()) {
    const sheet = view.pages[page - 1];
    if (sheet) sheet.style.aspectRatio = `${width} / ${height}`;
  }
  const samePosition = position?.fileId === file.id && position.page === state.page;
  setReaderPosition(view, state.page, samePosition ? position.offset : 0, samePosition ? position.horizontal : 0);
  paintReader(view);
  viewport.addEventListener("scroll", () => queueReaderFrame(view), {passive: true});
  readerResize = new ResizeObserver(() => queueReaderFrame(view));
  readerResize.observe(viewport);
  if (state.pendingIssue) {
    const target = state.readerData?.issues.find(i=>i.key===state.pendingIssue);
    state.pendingIssue = "";
    if (target) {
      selectIssue(target, false);
      const card = document.querySelector("#issue-list .issue.active");
      if (card) card.parentElement.scrollTop += card.getBoundingClientRect().top - card.parentElement.getBoundingClientRect().top;
    }
  }
}

function setManuscript(data) {
  state.manuscript = data;
  if (state.pdfExplicit && !pdfFiles().some(file => String(file.id) === String(state.fileId))) state.pdfExplicit = false;
  const file = currentPdf();
  if (file) {
    if (String(state.fileId) !== String(file.id)) { state.page = 1; endWordMode(); }
    state.fileId = String(file.id);
    if (!Number.isFinite(state.page) || state.page < 1 || state.tab === "pdf" && state.page > Number(file.page_count)) state.page = 1;
  } else {
    state.fileId = "";
    state.page = 1;
    endWordMode();
  }
}

async function loadArtifact(preferredId = "") {
  if (state.tab === "pdf" && state.manuscript) {
    await loadReaderCandidates(state.readerReview);
    return;
  }
  if (!state.manuscript || !["report", "translation"].includes(state.tab)) return;
  const ticket = routeTicket;
  const versions = state.tab === "report" ? reviewVersions() : artifactsOf("translation");
  const preferred = versions.find(item => String(item.id) === String(preferredId || state.artifactId));
  const id = preferred?.id ?? versions[0]?.id;
  if (id === undefined) {
    state.artifactId = "";
    state.artifact = null;
    return;
  }
  const manuscriptId = state.manuscript.id;
  const tab = state.tab;
  state.artifactId = id;
  if (tab === "report" && preferred?.kind !== "final_review") state.readerReview = id;
  const data = String(state.artifact?.id) === String(id) ? state.artifact : await api(artifactAPI(id));
  if (ticket === routeTicket && tab === state.tab && manuscriptId === state.manuscript?.id && id === state.artifactId) {
    state.artifact = data;
    if (tab === "report" && data.kind !== "final_review") await loadReviewCandidates(data.id);
  }
}

function setReviewSession(id, data) {
  const current = reviewSessions.get(id);
  const valid = new Set((data.issues || []).map(issue => issue.key));
  const defaultSelection = data.selected || (data.issues || []).filter(issue => issue.recommended).map(issue => issue.key);
  const dirty = current?.dirty || new Set();
  const selected = [...(dirty.has("selected") ? current.selected : defaultSelection)].filter(key => valid.has(key));
  const read = (key, value) => dirty.has(key) ? current[key] : value;
  const sourceSummary = data.summary || "";
  const legacyIsZh = /[\u3400-\u9fff]/.test(sourceSummary);
  reviewSessions.set(id, {
    data, selected: new Set(selected), dirty, scroll:current?.scroll, windowScroll:current?.windowScroll, scope:current?.scope || "all", severity:current?.severity || "all",
    include_overview:read("include_overview",data.include_overview === true),
    display_language: read("display_language", Object.hasOwn(reportLanguages, data.display_language) ? data.display_language : "bilingual"),
    include_requests: read("include_requests", data.include_requests === true),
    summary_zh: read("summary_zh", data.summary_zh || (legacyIsZh ? sourceSummary : "")),
    summary_en: read("summary_en", data.summary_en || (!legacyIsZh ? sourceSummary : "")),
    recommendation: read("recommendation", Object.hasOwn(reportDecisions, data.recommendation) ? data.recommendation : "undecided"),
  });
}

async function loadReviewCandidates(id) {
  try { setReviewSession(id, await api(`${artifactAPI(id)}/candidates`)); }
  catch (error) { reviewSessions.set(id, {...reviewSessions.get(id), error: error.message}); }
}

function activeReviewSession() {
  return state.tab === "report" ? reviewSessions.get(state.artifact?.id) : null;
}

function updateReviewSelection(session) {
  document.querySelector("#review-selection").textContent = `已选 ${session.selected.size} / ${candidateRows(session).length}`;
  document.querySelector('#review-compose button[type="submit"]').disabled = session.selected.size === 0;
}

function resetReviewSelection(restore) {
  const session = activeReviewSession();
  if (!session?.data) return;
  session.selected = new Set(restore ? session.data.issues.filter(issue => issue.decision === "accepted" || (issue.recommended && issue.decision !== "rejected")).map(issue => issue.key) : []);
  session.dirty.add("selected");
  for (const field of document.querySelectorAll('[name="review_issue"]')) field.checked = session.selected.has(field.value);
  updateReviewSelection(session);
}

async function composeReview() {
  const session = activeReviewSession();
  if (!session?.selected.size) throw new Error("请至少选择一条审稿意见。");
  const id = state.artifact.id;
  const ticket = routeTicket;
  const body = {
    selected: [...session.selected], display_language: session.display_language, include_requests: session.include_requests, include_overview: session.include_overview,
    summary_zh: session.summary_zh.trim(), summary_en: session.summary_en.trim(), recommendation: session.recommendation,
  };
  const draft = await api(`${artifactAPI(id)}/compose`, {method: "POST", body});
  if (ticket !== routeTicket || state.artifact?.id !== id) return;
  if (!draft?.id) throw new Error("未收到新草稿的版本编号。");
  openReportEditors.add(draft.id);
  state.artifactId = draft.id;
  state.artifact = draft;
  await refreshDetail();
  if (ticket === routeTicket) document.querySelector("#report-editor")?.scrollIntoView({block: "start"});
  toastMessage("审稿意见已生成，可继续编辑新草稿。");
}

async function bilingualReview() {
  const session = activeReviewSession();
  const id = state.artifact?.id;
  if (!session?.selected.size) throw new Error("请先选择要精简并生成双语的意见。");
  const ticket = routeTicket;
  const config = await api("/api/settings");
  if (ticket !== routeTicket || state.artifact?.id !== id) return;
  if (!config?.model || !config.base_url) {
    modal("先配置模型", `<p class="hint">保存模型设置后可补齐所选意见和摘要的双语文本。</p><div class="actions spaced"><a class="button primary" href="#settings" id="review-open-settings">打开模型设置</a>${button("关闭", "dialog-close")}</div>`);
    dialog.querySelector("#review-open-settings").addEventListener("click", () => dialog.close());
    return;
  }
  const provider = providers[config.provider]?.[0] || "所选模型";
  modal("精简所选意见和摘要", `<form id="review-bilingual-form"><p class="hint">${html(config.model)} · 已选 ${session.selected.size} 条</p><label class="check spaced"><input type="checkbox" required>我已确认期刊允许对该稿件使用所选 AI 服务。</label>${config.is_remote ? `<label class="check spaced"><input type="checkbox" required>我同意将本次选中的意见和摘要文本发送至 ${html(provider)}。</label>` : ""}<p class="hint spaced" id="review-bilingual-progress" role="status" hidden>正在精简并生成中英文文本…</p>${submitRow("精简并生成双语")}</form>`);
  const form = dialog.querySelector("form");
  form.addEventListener("submit", event => handleForm(event, async () => {
    const progress = form.querySelector("#review-bilingual-progress");
    progress.hidden = false;
    try {
      const data = await api(`${artifactAPI(id)}/bilingual`, {method: "POST", body: {selected: [...session.selected], allow_ai: true, allow_remote: config.is_remote === true}});
      setReviewSession(id, data);
      if (ticket === routeTicket && state.artifact?.id === id) renderPane();
      if (form.isConnected) dialog.close();
      toastMessage("精简后的双语文本已更新。");
    } finally {
      progress.hidden = true;
    }
  }));
}

async function route() {
  clearTimeout(pollTimeout);
  clearTimeout(mailStatusTimeout);
  const ticket = ++routeTicket;
  if (dialog.open) dialog.close();
  const hash = location.hash.slice(1) || "overview";
  const [path, rawQuery = ""] = hash.split("?");
  const [routeName, rawId, tab] = path.split("/");
  const previousRoute = state.route;
  state.route = ["library", "deadlines", "settings"].includes(routeName) ? routeName : routeName === "manuscript" && rawId ? "manuscript" : "overview";
  let id;
  if (state.route === "manuscript") {
    try { id = decodeURIComponent(rawId); }
    catch { state.route = "library"; }
  }
  if (state.route === "library") state.filter = new URLSearchParams(rawQuery).get("filter") || "all";
  if (state.route !== "manuscript") endWordMode();
  if (state.route === "manuscript") {
    if (previousRoute !== "manuscript" || String(state.manuscript?.id) !== id) {
      state.fileId = "";
      state.pdfExplicit = false;
      state.page = 1;
      state.zoom = state.preferences.pdf_zoom;
      state.annotationId = "";
      state.issueFilter = "all";
      state.issueScope = "all"; state.readerReview = ""; state.readerData = null;
      endWordMode();
      state.artifact = null;
      state.artifactId = "";
      state.translationPage = 1;
      state.manuscript = null;
    }
    const nextTab = ["materials", "translation", "report"].includes(tab) ? tab : "pdf";
    if (state.tab !== nextTab) {
      state.marking = false;
      endWordMode();
    }
    state.tab = nextTab;
  }
  renderShell();
  main.setAttribute("aria-busy", "true");
  main.inert = true;
  try {
    const request = state.route === "manuscript" ? api(`/api/manuscripts/${encodeURIComponent(id)}`)
      : state.route === "settings" ? Promise.all([
        api("/api/settings"),
        api("/api/inbox/settings").catch(error => ({error: error.message})),
        api("/api/mail/settings").catch(error => ({error: error.message})),
      ]) : api("/api/manuscripts");
    const data = await request;
    if (ticket !== routeTicket) return;
    if (state.route === "manuscript") {
      setManuscript(data);
      await loadArtifact();
    } else if (state.route === "settings") [state.settings, state.inboxSettings, state.mailSettings] = data;
    else state.manuscripts = Array.isArray(data) ? data : data?.items || [];
    if (ticket === routeTicket) {
      renderMain();
      if (state.route === "settings") {
        main.inert = false;
        focusSettingsSection(new URLSearchParams(rawQuery).get("section"));
        refreshWorkspace();
        refreshUpdateStatus();
        scheduleMailStatus();
      }
      schedulePoll();
    }
  } catch (error) {
    if (ticket === routeTicket) displayError(error);
  } finally {
    if (ticket === routeTicket) {
      main.setAttribute("aria-busy", "false");
      main.inert = false;
    }
  }
}

function renderPane() {
  const pane = document.querySelector("#manuscript-pane");
  if (!pane || state.route !== "manuscript") return;
  const position = readerPosition();
  pane.innerHTML = state.tab === "materials" ? materialsPane() : state.tab === "translation" ? translationPane() : state.tab === "report" ? reportPane() : readerPane();
  wireReader(position);
}

function updateIssueFilter(value) {
  state.issueFilter = value;
  const view = readerView();
  if (!view) return;
  const visible = visibleIssues(view.file.id);
  if (!visible.some(issue => String(issue.id) === String(state.annotationId))) state.annotationId = "";
  refreshReaderOverlays(view);
  refreshReaderIssues(view);
}

function refreshReaderOverlays(view) {
  for (const page of view.mounted) {
    view.pages[page - 1].querySelector(".reader-annotations").innerHTML = overlayMarkup(view.file, page);
  }
}

function refreshReaderIssues(view) {
  const panel = document.querySelector("#reader-issue-results");
  if (!panel) return;
  const offset = panel.querySelector(".issue-list")?.scrollTop || 0;
  panel.innerHTML = readerIssuesMarkup(view.file);
  const list = panel.querySelector(".issue-list");
  if (list) list.scrollTop = offset;
  document.querySelector("#reader-issue-count").textContent = `${visibleIssues(view.file.id).length} / ${issuesForFile(view.file.id).length} 条`;
}

function updateLibrary() {
  const results = document.querySelector("#library-results");
  if (results) results.innerHTML = libraryTable(filteredManuscripts());
}

function updateCalendar() {
  const target = document.querySelector("#calendar-view");
  if (target) target.innerHTML = calendar(state.manuscripts.filter(isOpen));
}

function renderJobs() {
  const jobs = document.querySelector("#job-banner");
  if (jobs) jobs.innerHTML = jobsMarkup();
}

function schedulePoll() {
  clearTimeout(pollTimeout);
  if (["library", "overview", "deadlines"].includes(state.route)) {
    pollTimeout = setTimeout(pollLibrary, 30_000);
    return;
  }
  if (state.route !== "manuscript" || !state.manuscript) return;
  const job = state.manuscript.jobs?.find(item => activeStates.has(item.state));
  if (job) pollTimeout = setTimeout(() => pollJob(job.id), 1350);
}

async function pollLibrary() {
  const ticket = routeTicket;
  try {
    if (document.hidden) return;
    const data = await api("/api/manuscripts");
    if (ticket !== routeTicket) return;
    const items = Array.isArray(data) ? data : data?.items || [];
    if (JSON.stringify(items) === JSON.stringify(state.manuscripts)) return;
    state.manuscripts = items;
    if (state.route === "library") updateLibrary();
    else renderMain();
  } catch {
    // The list remains usable and will be retried at the next interval.
  } finally {
    if (ticket === routeTicket) schedulePoll();
  }
}

async function pollJob(jobId) {
  const ticket = routeTicket;
  try {
    const job = await api(`/api/jobs/${encodeURIComponent(jobId)}`);
    if (ticket !== routeTicket || state.route !== "manuscript") return;
    if (!activeStates.has(job.state)) {
      void refreshWorkspace();
      await refreshDetail();
      if (job.state === "completed") toastMessage("自动化任务已完成，可以打开翻译或审稿意见。");
    } else {
      state.manuscript.jobs = state.manuscript.jobs.map(item => String(item.id) === String(job.id) ? {...item, ...job} : item);
      renderJobs();
    }
  } catch (error) {
    if (ticket === routeTicket) toastMessage(error.message, true);
  } finally {
    if (ticket === routeTicket) schedulePoll();
  }
}

async function refreshDetail() {
  const ticket = routeTicket;
  const data = await api(manuscriptAPI());
  if (ticket !== routeTicket || state.route !== "manuscript") return;
  setManuscript(data);
  await loadArtifact();
  if (ticket === routeTicket) {
    const editor = document.activeElement;
    const editingReport = editor?.id === "report-markdown" && editor.form?.dataset.artifactId === String(state.artifactId);
    renderMain();
    if (editingReport) {
      const replacement = document.querySelector("#report-markdown");
      replacement?.focus({preventScroll: true});
      replacement?.setSelectionRange(editor.selectionStart, editor.selectionEnd);
      if (replacement) replacement.scrollTop = editor.scrollTop;
    }
  }
}

function modal(title, content) {
  dialog.innerHTML = `<header class="panel-header"><h2 id="dialog-title">${html(title)}</h2>${iconButton("关闭", "dialog-close", "close")}</header><div class="panel-body">${content}</div>`;
  dialog.setAttribute("aria-labelledby", "dialog-title");
  if (!dialog.open) dialog.showModal();
}

function formRow(label, name, value = "", attributes = "", wide = false) {
  return `<label class="form-field${wide ? " wide" : ""}">${html(label)}<input type="text" name="${name}" value="${html(value)}" ${attributes}></label>`;
}

function textRow(label, name, value, wide = true, attributes = "") {
  return `<label class="form-field${wide ? " wide" : ""}">${html(label)}<textarea name="${name}" ${attributes}>${html(value)}</textarea></label>`;
}

function manuscriptAuthorFields(item = {}) {
  return `
    ${formRow("作者", "authors", authorText(item.authors), 'maxlength="2000" placeholder="多位作者可用分号分隔"', true)}
    ${textRow("作者单位", "affiliations", item.affiliations, true, 'maxlength="8000" rows="2"')}
    ${formRow("关键词", "keywords", item.keywords, 'maxlength="2000" placeholder="多个关键词可用分号分隔"', true)}
    ${textRow("摘要", "abstract", item.abstract, true, 'maxlength="30000" rows="4"')}`;
}

function submitRow(label) {
  return `<div class="form-actions"><button type="submit" class="button primary">${html(label)}</button>${button("取消", "dialog-close")}</div><p class="notice error spaced" data-form-error hidden></p>`;
}

function importModal(append = false) {
  const sourceRoute = routeTicket;
  const manuscriptId = append ? String(state.manuscript.id) : "";
  const endpoint = append ? `${manuscriptAPI()}/files` : "/api/manuscripts";
  const importLabel = append ? "添加到当前稿件" : "导入到稿件库";
  modal(append ? "添加审稿材料" : "导入审稿材料", `<form id="import-form">
    <section class="inbox-picker" aria-labelledby="inbox-title"><div class="inbox-picker-head"><div><h3 id="inbox-title">从 PDF 收件夹选择</h3><p id="inbox-picker-path" class="hint inbox-path"></p></div><div class="actions"><button id="inbox-refresh" type="button" class="button">${icon("retry", 16)}刷新列表</button><a id="inbox-setup-link" class="text-button" href="#settings?section=inbox">设置路径</a></div></div><label id="inbox-search-field" class="field search-field" hidden>${icon("search", 17)}<input id="inbox-search" type="search" maxlength="150" aria-label="按文件名搜索 PDF" placeholder="按文件名搜索 PDF"></label><p id="inbox-picker-status" class="hint" role="status"></p><div id="inbox-picker-list" class="inbox-file-list" hidden></div><div class="inbox-selected" id="inbox-selected" hidden><span class="hint" id="inbox-selected-count" role="status"></span><button id="inbox-clear" type="button" class="text-button">清除所选</button></div></section>
    <label class="dropzone import-dropzone" id="dropzone">${icon("upload", 20)}<span><strong>拖放或选择其他文件</strong><span class="hint">PDF、Word、ZIP、EML、HTML、TXT 和补充材料</span></span><input id="upload-input" type="file" multiple aria-label="选择审稿材料"></label>
    <div id="import-candidates" hidden><p class="hint spaced">勾选要导入的文件。可为每个文件指定主稿、补充材料或附件。</p><ul class="upload-list" id="upload-list"></ul></div>
    <label class="form-field spaced">粘贴审稿通知（可选）<textarea name="notification_text" rows="4" placeholder="粘贴期刊邮件或系统通知。可保留邮件主题、稿件编号及截止日期。" aria-describedby="notification-hint"></textarea><span class="control-hint" id="notification-hint">可随 PDF 一并导入，也可只导入通知，稍后补充稿件。</span></label>
    ${append ? "" : `<details class="spaced small"><summary>手动填写稿件信息（可选）</summary><div class="form-grid spaced">${formRow("稿件标题", "title", "", 'maxlength="500"', true)}${formRow("期刊", "journal", "", 'maxlength="250"')}${formRow("稿件编号", "manuscript_number", "", 'maxlength="120"')}<label class="form-field">截止日期<input type="date" name="due_date"></label>${manuscriptAuthorFields()}</div></details>`}
    <p id="notification-analysis-hint" class="hint spaced" role="status" hidden></p>
    <section id="import-preview" class="inbox-picker spaced" aria-labelledby="import-preview-title" hidden><h3 id="import-preview-title" tabindex="-1">确认材料与版本</h3><div id="import-preview-content" class="settings-stack"></div></section>
    <div class="form-actions"><button type="submit" id="import-local" class="button primary">${importLabel}</button><button type="submit" id="import-ai" class="button primary" aria-describedby="notification-analysis-hint" hidden>${icon("spark", 16)}AI 识别并导入</button>${button("取消", "dialog-close")}</div>
    <p id="import-progress" class="notice spaced" role="status" hidden></p><p class="notice error spaced" data-form-error hidden></p></form>`);
  const form = document.querySelector("#import-form");
  const input = document.querySelector("#upload-input");
  const drop = document.querySelector("#dropzone");
  const inbox = form.querySelector("#inbox-picker-list");
  const inboxStatus = form.querySelector("#inbox-picker-status");
  const selectedStatus = form.querySelector("#inbox-selected");
  const refresh = form.querySelector("#inbox-refresh");
  const search = form.querySelector("#inbox-search");
  const setup = form.querySelector("#inbox-setup-link");
  const localImport = form.querySelector("#import-local");
  const aiImport = form.querySelector("#import-ai");
  const analysisHint = form.querySelector("#notification-analysis-hint");
  const importProgress = form.querySelector("#import-progress");
  const previewPanel = form.querySelector("#import-preview");
  const uploadList = form.querySelector("#upload-list");
  const closeButtons = [...dialog.querySelectorAll('[data-action="dialog-close"]')];
  const inboxPicked = new Map();
  const uploads = new Map();
  let listedFiles = new Map();
  let notificationModel;
  let inboxRequest = 0;
  let searchTimer;
  let nextUpload = 0;
  let initialPreview;
  let checkedPreview;
  let previewTarget = "";

  function updateNotificationActions() {
    const hasNotice = Boolean(form.elements.notification_text.value.trim());
    const canAnalyze = Boolean(hasNotice && notificationModel?.supports_notification_analysis && notificationModel.model && notificationModel.base_url);
    aiImport.hidden = !canAnalyze;
    localImport.classList.toggle("primary", !canAnalyze);
    localImport.textContent = initialPreview ? (append ? "确认添加材料" : "确认导入") : canAnalyze ? "本地解析并导入" : importLabel;
    analysisHint.hidden = !hasNotice || notificationModel === undefined;
    if (!hasNotice) return;
    if (!canAnalyze) {
      analysisHint.textContent = notificationModel && !notificationModel.supports_notification_analysis
        ? "重启审稿台后可用 AI 识别。"
        : "可直接本地识别。保存模型设置后可使用 AI 提取通知信息和日期要求。";
      return;
    }
    const provider = providers[notificationModel.provider]?.[0] || "所选模型";
    analysisHint.textContent = notificationModel.is_remote
      ? `AI 识别只发送粘贴的通知文本给 ${provider}。`
      : `AI 使用本机模型 ${notificationModel.model} 识别通知文本。`;
  }

  form.elements.notification_text.addEventListener("input", updateNotificationActions);
  function invalidatePreview() {
    if (!initialPreview) return;
    initialPreview = checkedPreview = undefined;
    previewTarget = "";
    previewPanel.hidden = true;
    updateNotificationActions();
  }

  form.addEventListener("input", event => {
    if (event.target.name && !previewPanel.contains(event.target)) invalidatePreview();
  });
  api("/api/settings").then(result => {
    notificationModel = result;
    updateNotificationActions();
  }).catch(() => {
    notificationModel = null;
    updateNotificationActions();
  });
  const dialogLifetime = new AbortController();
  dialog.addEventListener("close", () => dialogLifetime.abort(), {once: true});
  dialog.addEventListener("cancel", event => {
    if (form.isConnected && form.getAttribute("aria-busy") === "true") event.preventDefault();
  }, {signal: dialogLifetime.signal});

  async function loadInbox() {
    const sequence = ++inboxRequest;
    const query = search.value.trim();
    refresh.disabled = true;
    inboxStatus.textContent = "正在读取收件夹…";
    try {
      const data = await api(`/api/inbox/files${query ? `?q=${encodeURIComponent(query)}` : ""}`);
      if (sequence !== inboxRequest || !form.isConnected || !dialog.open) return;
      const files = data.files || [];
      form.querySelector("#inbox-picker-path").textContent = data.path || "";
      form.querySelector("#inbox-search-field").hidden = !query && !files.length;
      inbox.hidden = files.length === 0;
      inboxStatus.textContent = files.length
        ? (data.truncated ? `显示最新的 ${files.length} 个 PDF，可按文件名搜索。` : `${files.length} 个 PDF，可勾选同一稿件的相关文件。`)
        : query ? "没有符合搜索条件的 PDF。" : "收件夹里暂无 PDF。可将下载的 PDF 放入后刷新。";
      listedFiles = new Map(files.map(file => [String(file.token), file]));
      if (!query && !data.truncated && form.getAttribute("aria-busy") !== "true") {
        const available = new Set(files.map(file => file.token));
        for (const token of inboxPicked.keys()) {
          if (available.has(token)) continue;
          inboxPicked.delete(token);
          invalidatePreview();
        }
        drawCandidates();
      }
      const busy = form.getAttribute("aria-busy") === "true";
      inbox.innerHTML = files.map(file => `<label class="inbox-file"><input type="checkbox" value="${html(file.token)}"${inboxPicked.has(file.token) ? " checked" : ""}${busy ? ' data-import-disabled disabled' : ""}><span><strong>${html(file.name)}</strong><small>${html([formattedBytes(file.size), formatDateTime(file.modified_at)].filter(Boolean).join(" · "))}</small></span></label>`).join("");
    } catch (error) {
      if (sequence !== inboxRequest) return;
      inbox.hidden = true;
      inbox.textContent = "";
      inboxStatus.textContent = `读取收件夹失败。${error.message}`;
    } finally {
      if (sequence === inboxRequest) {
        const busy = form.getAttribute("aria-busy") === "true";
        refresh.disabled = busy;
        if (busy) refresh.setAttribute("data-import-disabled", "");
      }
    }
  }

  inbox.addEventListener("change", event => {
    const token = event.target.value;
    if (event.target.checked && listedFiles.has(token)) inboxPicked.set(token, {file: listedFiles.get(token), role: "auto"});
    else inboxPicked.delete(token);
    invalidatePreview();
    drawCandidates();
  });
  form.querySelector("#inbox-clear").addEventListener("click", () => {
    inboxPicked.clear();
    for (const checkbox of inbox.querySelectorAll("input:checked")) checkbox.checked = false;
    invalidatePreview();
    drawCandidates();
  });
  refresh.addEventListener("click", () => { clearTimeout(searchTimer); loadInbox(); });
  search.addEventListener("input", () => { clearTimeout(searchTimer); searchTimer = setTimeout(loadInbox, 230); });
  search.addEventListener("keydown", event => { if (event.key === "Enter") { event.preventDefault(); clearTimeout(searchTimer); loadInbox(); } });
  setup.addEventListener("click", event => {
    if (form.getAttribute("aria-busy") === "true") { event.preventDefault(); return; }
    dialog.close();
    if (location.hash === setup.getAttribute("href")) {
      event.preventDefault();
      document.querySelector("#inbox-settings")?.focus();
    }
  });
  loadInbox();

  function drawCandidates() {
    selectedStatus.hidden = inboxPicked.size === 0;
    selectedStatus.querySelector("#inbox-selected-count").textContent = `已选 ${inboxPicked.size} 个收件夹 PDF`;
    form.querySelector("#import-candidates").hidden = !inboxPicked.size && !uploads.size;
    const row = (key, candidate, source) => {
      const {file, role, included} = candidate;
      const picked = source === "inbox" || included;
      const name = `<span><strong>${html(file.name)}</strong> <small class="muted">${html(source === "inbox" ? "收件夹" : formattedBytes(file.size))}</small></span>`;
      const pick = source === "upload" ? `<label class="check"><input type="checkbox" data-upload-check="${key}"${picked ? " checked" : ""}>${name}</label>` : name;
      const remove = source === "upload" ? `<button type="button" data-remove="${key}" class="icon-button" aria-label="${html(`移除 ${file.name}`)}">${icon("close", 15)}</button>` : "";
      return `<li class="file-row">${pick}<div class="actions"><select aria-label="${html(`${file.name} 的材料用途`)}" data-role-source="${source}" data-role-key="${html(key)}"${picked ? "" : " disabled"}>${options(materialRoles, role)}</select>${remove}</div></li>`;
    };
    uploadList.innerHTML = [...uploads].map(([key, candidate]) => row(key, candidate, "upload")).concat(
      [...inboxPicked].map(([key, candidate]) => row(key, candidate, "inbox")),
    ).join("");
  }

  const add = extra => {
    let changed = false;
    for (const file of extra) {
      if ([...uploads.values()].some(item => item.file.name === file.name && item.file.size === file.size && item.file.lastModified === file.lastModified)) continue;
      uploads.set(String(nextUpload++), {file, role: "auto", included: true});
      changed = true;
    }
    if (changed) { invalidatePreview(); drawCandidates(); }
  };
  input.addEventListener("change", () => { add(input.files); input.value = ""; });
  drop.addEventListener("dragover", event => { event.preventDefault(); drop.classList.add("dragover"); });
  drop.addEventListener("dragleave", () => drop.classList.remove("dragover"));
  drop.addEventListener("drop", event => {
    event.preventDefault();
    drop.classList.remove("dragover");
    if (form.getAttribute("aria-busy") !== "true") add(event.dataTransfer.files);
  });
  uploadList.addEventListener("click", event => {
    const remove = event.target.closest("[data-remove]");
    if (!remove) return;
    uploads.delete(remove.dataset.remove);
    invalidatePreview();
    drawCandidates();
  });
  uploadList.addEventListener("change", event => {
    const control = event.target;
    if (control.hasAttribute("data-upload-check")) {
      const candidate = uploads.get(control.dataset.uploadCheck);
      candidate.included = control.checked;
      control.closest("li").querySelector("select").disabled = !control.checked;
    } else {
      const choices = control.dataset.roleSource === "upload" ? uploads : inboxPicked;
      choices.get(control.dataset.roleKey).role = control.value;
    }
    invalidatePreview();
  });
  function importBody(fields) {
    const body = new FormData();
    const roles = {};
    const selected = [...uploads.values()].filter(candidate => candidate.included);
    selected.forEach(({file, role}, index) => {
      body.append("files", file, file.name);
      if (role !== "auto") roles[`upload:${index}`] = role;
    });
    if (inboxPicked.size) {
      body.append("inbox_selection", JSON.stringify([...inboxPicked.keys()]));
      for (const [token, {role}] of inboxPicked) if (role !== "auto") roles[`inbox:${token}`] = role;
    }
    if (Object.keys(roles).length) body.append("attachment_roles", JSON.stringify(roles));
    const notification = String(fields.get("notification_text") || "");
    if (notification.trim()) body.append("notification_text", notification);
    if (!append) {
      fields.delete("notification_text");
      const metadata = Object.fromEntries([...fields].filter(([, value]) => String(value).trim()));
      body.append("metadata", JSON.stringify(metadata));
    }
    return body;
  }

  const matchOptions = result => result?.matches?.length ? result.matches : result?.match ? [result.match] : [];
  const hasLineage = result => (result.files || []).some(file => file.previous_file_id || file.previous_files?.length);

  function showPreview(chosen) {
    const matches = append ? [] : matchOptions(initialPreview);
    const label = item => [item.title || "未命名稿件", item.manuscript_number, item.journal].filter(Boolean).join(" · ");
    const association = matches.length ? `<label class="form-field">导入到<select id="import-target" required>${option("", "请选择关联方式", chosen)}${matches.map(item => option(item.id, label(item), chosen)).join("")}${option("__new__", "新建独立稿件", chosen)}</select><span class="control-hint">请选择已有记录来保留审稿历史，或建立独立记录。</span></label>` : "";
    const files = checkedPreview.files || [];
    const rows = files.map(file => {
      const role = materialLabel(file);
      const prior = file.previous_files || [];
      const previous = file.previous_file_name ? `<small class="muted">前一版 · ${html(file.previous_file_name)}</small>` : "";
      const choices = !file.previous_file_id && prior.length
        ? `<label class="form-field">关联前一版<select data-previous-key="${html(file.key)}">${option("", "暂不指定", "")}${prior.map(item => option(item.id, [revisionLabel(item.revision), item.name].filter(Boolean).join(" · "), "")).join("")}</select></label>`
        : "";
      return `<li><span><strong>${html(file.name)}</strong>${role ? ` <small class="muted">${html(role)}</small>` : ""}</span><div class="actions" data-preview-history${chosen === "__new__" ? " hidden" : ""}>${previous}${choices}</div></li>`;
    }).join("");
    const warnings = (checkedPreview.warnings || []).map(warning => typeof warning === "string" ? warning : warning.message).filter(Boolean);
    previewPanel.querySelector("#import-preview-content").innerHTML = `${association}${rows ? `<ul class="upload-list">${rows}</ul>` : ""}${warnings.map(warning => `<p class="hint">${html(warning)}</p>`).join("")}`;
    previewPanel.hidden = false;
    previewPanel.querySelector("h3").focus();
    updateNotificationActions();
  }

  previewPanel.addEventListener("change", event => {
    if (event.target.id !== "import-target") return;
    const independent = event.target.value === "__new__";
    for (const details of previewPanel.querySelectorAll("[data-preview-history]")) details.hidden = independent;
  });

  function setBusy(busy) {
    form.setAttribute("aria-busy", String(busy));
    importProgress.hidden = !busy;
    const controls = [...form.querySelectorAll("input, select, textarea, button"), ...closeButtons];
    for (const control of controls) {
      if (busy && !control.disabled) {
        control.setAttribute("data-import-disabled", "");
        control.disabled = true;
      } else if (!busy && control.hasAttribute("data-import-disabled")) {
        control.removeAttribute("data-import-disabled");
        control.disabled = false;
      }
    }
  }

  form.addEventListener("submit", event => handleForm(event, async () => {
    const fields = new FormData(form);
    const body = importBody(fields);
    const analyze = body.has("notification_text") && event.submitter === aiImport && !aiImport.hidden;
    if (!body.has("files") && !body.has("notification_text") && !inboxPicked.size && !String(fields.get("title") || "").trim()) {
      throw new Error(append ? "请选择文件，或粘贴审稿通知。" : "请选择文件、粘贴审稿通知，或填写稿件标题。");
    }
    const choice = previewPanel.querySelector("#import-target")?.value || "";
    if (initialPreview && !append && matchOptions(initialPreview).length && !choice) {
      throw new Error("请选择关联到已有稿件，或新建独立稿件。");
    }
    const target = append ? manuscriptId : choice === "__new__" ? "" : choice;
    setBusy(true);
    let result;
    try {
      const first = !initialPreview;
      if (first || target && target !== previewTarget) {
        importProgress.textContent = "正在识别材料用途和修订版本…";
        if (target) body.set("manuscript_id", target);
        const result = await api("/api/import/preview", {method: "POST", body});
        body.delete("manuscript_id");
        if (!form.isConnected) return;
        checkedPreview = result;
        previewTarget = target || String(result.match?.id || "");
        if (first) initialPreview = result;
        const reviewPreview = first && ((result.warnings || []).length || matchOptions(result).length ||
          (result.files || []).some(file => file.revision > 0 || file.role === "supplement"));
        if (reviewPreview || hasLineage(result) || !first) {
          showPreview(choice);
          return;
        }
      }
      if (target && !append) body.set("confirmed_match_id", target);
      if (target) {
        const selected = [...previewPanel.querySelectorAll("[data-previous-key]")].filter(select => select.value);
        if (selected.length) body.set("previous_file_ids", JSON.stringify(Object.fromEntries(
          selected.map(select => [select.dataset.previousKey, select.value]),
        )));
      }
      if (analyze) {
        body.set("analyze_notification", "true");
        if (notificationModel.is_remote) body.set("allow_notification_remote", "true");
      }
      importProgress.textContent = analyze ? "正在识别审稿通知并导入材料…" : "正在导入材料…";
      result = await api(endpoint, {method: "POST", body});
    } finally {
      setBusy(false);
    }
    if (form.isConnected) dialog.close();
    const warnings = result?.warnings || result?.import_warnings || [];
    if (sourceRoute === routeTicket && append) await refreshDetail();
    else if (sourceRoute === routeTicket) {
      const id = result?.id ?? result?.manuscript?.id;
      location.hash = id != null ? manuscriptURL(id, "materials") : "#library";
    }
    const status = result?.notification_analysis;
    const analysisMessage = analyze ? status?.message || ({
      completed: "AI 已识别审稿通知，可核对自动填写的信息。",
      unavailable: "模型当前不可用，已按本地解析结果导入。",
      failed: "AI 识别失败，已按本地解析结果导入。",
      skipped: "本次已按本地解析结果导入。",
    })[status?.status] : "";
    const warningMessages = warnings.map(item => typeof item === "string" ? item : item.message || item.file || "请查看材料列表");
    toastMessage([append ? "材料已添加。" : "稿件已导入。", analysisMessage, ...warningMessages].filter(Boolean).join(" "));
  }));
}

async function handleForm(event, action) {
  event.preventDefault();
  const form = event.target;
  const submit = event.submitter || form.querySelector('button[type="submit"]');
  const errorNode = form.querySelector("[data-form-error]");
  if (submit?.disabled) return;
  if (submit) submit.disabled = true;
  if (errorNode) errorNode.hidden = true;
  try { await action(); }
  catch (error) {
    if (errorNode) {
      errorNode.textContent = error.message;
      errorNode.hidden = false;
    } else toastMessage(error.message, true);
  } finally {
    if (submit) submit.disabled = false;
  }
}

function metadataModal(extract = false) {
  const item = state.manuscript;
  const endpoint = manuscriptAPI();
  const ticket = routeTicket;
  const pdfs = pdfFiles();
  const preferred = currentPdf()?.id;
  const extraction = pdfs.length ? `<section class="metadata-extract" aria-label="PDF 信息识别">
    <div class="actions">${pdfs.length > 1 ? `<select id="metadata-pdf" aria-label="提取信息的 PDF">${pdfs.map(pdf => option(pdf.id, pdf.name, preferred)).join("")}</select>` : ""}
    <button id="metadata-extract" type="button" class="button">${icon("file", 16)}从 PDF 补充信息</button></div>
    <p class="hint" id="metadata-extract-status" role="status" hidden></p>
    <div id="metadata-suggestions" hidden></div>
  </section>` : "";
  modal("编辑稿件信息", `<form id="metadata-form">${extraction}<div class="form-grid">
    ${formRow("稿件标题", "title", item.title, 'required maxlength="500"', true)}${formRow("期刊", "journal", item.journal)}${formRow("稿件编号", "manuscript_number", item.manuscript_number)}
    ${manuscriptAuthorFields(item)}
    <label class="form-field">审稿截止日期<input type="date" name="due_date" value="${html(item.due_date?.slice(0, 10))}"></label><label class="form-field">邀请回复期限<input type="date" name="reply_due_date" value="${html(item.reply_due_date?.slice(0, 10))}"></label>
    ${textRow("日期要求", "date_requirements", item.date_requirements)}<label class="form-field">进度<select name="status">${options(statusNames, item.status)}</select></label>${formRow("标签", "tags", item.tags, 'placeholder="例如 电池；固态"')}${textRow("私人备注", "notes", item.notes)}
    </div>${submitRow("保存信息")}</form>`);
  const form = document.querySelector("#metadata-form");
  const initial = Object.fromEntries(new FormData(form));
  form.addEventListener("submit", event => handleForm(event, async () => {
    const body = Object.fromEntries([...new FormData(form)].filter(([name, value]) => value !== initial[name]));
    if (!Object.keys(body).length) { dialog.close(); return; }
    await api(endpoint, {method: "PATCH", body});
    if (ticket === routeTicket) await refreshDetail();
    if (form.isConnected) dialog.close();
    toastMessage("稿件信息已保存。");
  }));
  if (!pdfs.length) return;
  const read = form.querySelector("#metadata-extract");
  const source = form.querySelector("#metadata-pdf");
  const status = form.querySelector("#metadata-extract-status");
  const preview = form.querySelector("#metadata-suggestions");
  const names = {authors: "作者", affiliations: "作者单位", keywords: "关键词", abstract: "摘要"};
  source?.addEventListener("change", () => { preview.hidden = true; status.hidden = true; });
  read.addEventListener("click", async () => {
    read.disabled = true;
    if (source) source.disabled = true;
    preview.hidden = true;
    status.hidden = false;
    status.textContent = "正在本地读取 PDF 中的稿件信息…";
    try {
      const result = await api(`${endpoint}/metadata/extract`, {method: "POST", body: {file_id: source?.value || preferred}});
      if (!form.isConnected || !dialog.open) return;
      const candidates = Object.keys(names).filter(name => {
        const value = result.fields?.[name];
        return typeof value === "string" && value.trim() && value.trim() !== form.elements[name].value.trim();
      });
      status.textContent = candidates.length ? "勾选要填入的建议，核对编辑后保存。" : "未找到与当前表单不同的作者、作者单位、关键词或摘要。";
      if (!candidates.length) return;
      preview.innerHTML = `${candidates.map(name => `<div class="metadata-suggestion"><label class="check"><input type="checkbox" value="${name}"${form.elements[name].value.trim() ? "" : " checked"}><span>${names[name]}${typeof result.sources?.[name] === "string" ? `<small class="muted"> · ${html(result.sources[name])}</small>` : ""}</span></label><p>${html(result.fields[name])}</p></div>`).join("")}<button class="button" type="button">填入选中建议</button>`;
      preview.hidden = false;
      preview.querySelector("button").addEventListener("click", () => {
        const selected = [...preview.querySelectorAll("input:checked")];
        if (!selected.length) { status.textContent = "请先勾选需要填入的字段。"; return; }
        for (const choice of selected) form.elements[choice.value].value = result.fields[choice.value];
        preview.hidden = true;
        status.textContent = "选中的建议已填入表单。核对后点击「保存信息」。";
      });
    } catch (error) {
      if (form.isConnected) status.textContent = error.message;
    } finally {
      read.disabled = false;
      if (source) source.disabled = false;
    }
  });
  if (extract) read.click();
}

function issueModal(issue = null, rects = [], quote = "", context = null) {
  const file = context?.file || currentPdf();
  const page = Number(issue?.page || context?.page || state.page);
  if (!file && !issue) return;
  const ticket = routeTicket;
  const path = `${manuscriptAPI()}/annotations${issue ? `/${encodeURIComponent(issue.id)}` : ""}`;
  const annotations = issue ? issue.rects || [] : rects;
  modal(issue ? "编辑批注" : "添加批注", `<form id="issue-form"><p class="hint">第 ${page} 页 · ${annotations.length ? "区域标记" : "页级批注"}</p><div class="form-grid spaced"><label class="form-field">类型<select name="severity">${options(severityNames, issue?.severity || "note")}</select></label>${formRow("分类", "category", issue?.category, 'maxlength="100" placeholder="例如 方法与可复现性"')}<label class="form-field wide">原文引用（可选）<textarea name="quote" maxlength="2000">${html(issue?.quote ?? quote.slice(0, 2000))}</textarea></label><label class="form-field wide">批注内容<textarea name="comment" maxlength="12000" required>${html(issue?.comment)}</textarea></label></div>${submitRow("保存批注")}</form>`);
  const form = document.querySelector("#issue-form");
  form.addEventListener("submit", event => handleForm(event, async () => {
    const body = {...Object.fromEntries(new FormData(form)), file_id: issue?.file_id ?? file.id, page, rects: annotations};
    if (!body.comment.trim()) throw new Error("请填写批注内容。");
    const result = await api(path, {method: issue ? "PATCH" : "POST", body});
    if (ticket === routeTicket) {
      state.annotationId = result?.id || "";
      state.marking = false;
      await refreshDetail();
    }
    if (form.isConnected) dialog.close();
    toastMessage("批注已保存。");
  }));
}

function confirmDeleteIssue(issue) {
  const ticket = routeTicket;
  const path = `${manuscriptAPI()}/annotations/${encodeURIComponent(issue.id)}`;
  modal("删除批注", `<form id="delete-issue-form"><p>${html(issue.comment || "所选批注")}</p><p class="hint">删除后会移除对应的页面标记。</p><div class="form-actions"><button type="submit" class="button danger">删除批注</button>${button("取消", "dialog-close")}</div><p class="notice error spaced" data-form-error hidden></p></form>`);
  const form = dialog.querySelector("form");
  form.addEventListener("submit", event => handleForm(event, async () => {
    await api(path, {method: "DELETE"});
    if (ticket === routeTicket) {
      if (String(state.annotationId) === String(issue.id)) state.annotationId = "";
      await refreshDetail();
    }
    if (form.isConnected) dialog.close();
    toastMessage("批注已删除。");
  }));
}

async function textModal(file, page = 1) {
  const ticket = routeTicket;
  const dialogContent = dialog.open ? dialog.firstElementChild : null;
  const textPage = dialogContent && dialog.querySelector("#text-preview-page");
  const text = await api(`${fileAPI(file.id)}/pages/${page}/text`);
  if (ticket !== routeTicket || (dialog.open ? dialog.firstElementChild : null) !== dialogContent ||
      (textPage && Number(textPage.value) !== page)) return;
  const issues = file.kind === "document" ? issuesForFile(file.id).filter(issue => Number(issue.page) === page) : [];
  const content = (typeof text === "string" ? text : text?.text) || "";
  const translate = file.kind === "pdf" && content ? '<button type="button" id="text-translate" class="button">翻译选中文字</button>' : "";
  modal(`提取文本 · 第 ${page} 页`, `<div class="actions">${file.page_count > 1 ? `<label class="form-field">页码<input id="text-preview-page" type="number" min="1" max="${Number(file.page_count)}" value="${page}"></label>` : ""}${file.kind === "document" ? '<button type="button" id="text-note" class="button">添加页级批注</button>' : ""}${translate}</div><div class="text-preview spaced" id="page-text-content">${html(content || "这一页没有可提取的文本。")}</div>${issues.length ? `<div class="spaced">${issues.map(issue => renderIssue(issue, false)).join("")}</div>` : ""}`);
  dialog.querySelector("#text-preview-page")?.addEventListener("change", event => {
    const number = Math.max(1, Math.min(Number(file.page_count), Number(event.target.value) || 1));
    event.target.value = number;
    textModal(file, number).catch(error => toastMessage(error.message, true));
  });
  dialog.querySelector("#text-note")?.addEventListener("click", () => issueModal(null, [], "", {file, page}));
  const translateButton = dialog.querySelector("#text-translate");
  translateButton?.addEventListener("pointerdown", event => event.preventDefault());
  translateButton?.addEventListener("click", () => {
    const preview = dialog.querySelector("#page-text-content");
    const selection = document.getSelection();
    const source = preview.contains(selection?.anchorNode) && preview.contains(selection?.focusNode) ? selection.toString() : "";
    openSelectionTranslation(file, page, source).catch(error => toastMessage(error.message, true));
  });
}

function numericPage(value) {
  return Math.max(1, Math.min(Number(currentPdf()?.page_count || 1), Math.round(Number(value) || 1)));
}

function setPage(page) {
  const view = readerView();
  const wasMarking = state.marking;
  state.page = numericPage(page);
  state.annotationId = "";
  state.marking = false;
  clearWordSelection();
  if (!view || view.file.id !== currentPdf()?.id || wasMarking) { renderPane(); return; }
  setReaderPosition(view, state.page);
  updateReaderPageControls(view);
  paintReader(view);
  refreshReaderOverlays(view);
  refreshReaderIssues(view);
}

function selectIssue(issue, fromOverlay) {
  state.annotationId = issue.id;
  if (Number(issue.page) && currentPdf()) state.page = numericPage(issue.page);
  const changingMode = state.marking || state.selectingWords;
  state.marking = false;
  endWordMode();
  if (changingMode) renderPane();
  const view = readerView();
  if (view) {
    if (!fromOverlay && Number(issue.page)) setReaderPosition(view, state.page);
    else if (fromOverlay) view.pin = {page: state.page, scrollTop: view.viewport.scrollTop};
    updateReaderPageControls(view);
    paintReader(view);
    refreshReaderOverlays(view);
    for (const el of document.querySelectorAll(".issue[data-issue-id]")) {
      el.classList.toggle("active", el.dataset.issueId === String(issue.id));
    }
  }
  const targetAttribute = fromOverlay ? "data-issue-id" : "data-id";
  const target = [...document.querySelectorAll(fromOverlay ? ".issue.active" : ".overlay.active")].find(element => element.getAttribute(targetAttribute) === String(issue.id));
  if (target && fromOverlay) {
    const list = target.closest(".issue-list");
    if (list) {
      const bounds = list.getBoundingClientRect(), item = target.getBoundingClientRect();
      if (item.top < bounds.top) list.scrollTop += item.top - bounds.top;
      else if (item.bottom > bounds.bottom) list.scrollTop += Math.min(item.top - bounds.top, item.bottom - bounds.bottom);
    }
  }
  else if (target && view) {
    const sheet = view.pages[state.page - 1];
    view.viewport.scrollTop = sheet.offsetTop + target.offsetTop - view.viewport.clientHeight * .3;
    view.pin = {page: state.page, scrollTop: view.viewport.scrollTop};
  }
}

async function workflowModal(mode, translationScope = "front_matter") {
  const ticket = routeTicket;
  const path = `${manuscriptAPI()}/jobs`;
  const config = await api("/api/settings");
  if (ticket !== routeTicket || dialog.open) return;
  const eligible = files().filter(file => ["pdf", "document"].includes(file.kind) && Number(file.page_count) > 0);
  if (mode === "translate" && (!config.model || !config.base_url)) {
    modal("设置模型后继续", `<p class="hint">先填写模型名称和 API 地址，再发起翻译或审稿。</p><div class="actions spaced"><a class="button primary" href="#settings" id="open-settings">打开模型设置</a>${button("关闭", "dialog-close")}</div>`);
    dialog.querySelector("#open-settings").addEventListener("click", () => dialog.close());
    return;
  }
  if (!eligible.length) {
    modal("没有可处理的材料", `<p class="hint">请添加带文字层的 PDF 或可提取正文的文档。</p><div class="actions spaced">${button("添加材料", "add-files", "plus", "primary")}${button("关闭", "dialog-close")}</div>`);
    return;
  }
  const translate = mode === "translate" || mode === "full";
  const review = mode === "review" || mode === "full";
  const name = modeNames[mode];
  const eligibleById = new Map(eligible.map(file => [String(file.id), file]));
  const active = eligibleById.get(String(state.fileId));
  const explicitMain = state.pdfExplicit && active && !["supplement", "attachment"].includes(active.role);
  const defaultFile = explicitMain ? active : latestMainFile(eligible) || active || eligible[0];
  const fileLabel = file => [file.name, materialLabel(file), `${file.page_count} 页`].filter(Boolean).join(" · ");
  const translationFields = translate ? `<label class="form-field">翻译范围<select name="translation_scope">${options(translationScopeNames, translationScope)}</select></label>${formRow("译文语言", "language", "简体中文", 'required maxlength="40"')}` : "";
  const engines = {};
  if (config.model && config.base_url && config.provider !== "codex") engines.configured = config.can_hybrid ? "DeepSeek 单独审稿 · " + config.model : "当前模型 · " + config.model;
  engines.codex = "Codex CLI 单独审稿";
  if (config.can_hybrid) engines.hybrid = "协同审稿 · DeepSeek 初审 + Codex CLI 复核定稿";
  const enginePicker = review ? `<label class="form-field wide">审稿引擎<select name="review_engine">${options(engines, Object.keys(engines)[0])}</select>
    <span class="hint" id="engine-explanation"></span></label>
    <label class="form-field wide" id="cli-timeout" hidden>Codex CLI 单次超时（秒）<input type="number" name="cli_timeout" min="5" max="600" value="480"></label>` : "";
  const pdfOptions = `<div class="settings-stack wide" id="workflow-pdf-options">
    ${review ? '<p class="hint">合并文件会优先审读清稿。识别出的作者回复仅供核对，任务完成后可在阅读详情中查看实际页码。</p>' : ""}
    <label class="check"${config.local_ocr_available ? "" : " hidden"}><input type="checkbox" name="local_ocr"${config.local_ocr_available ? " checked" : " disabled"}><span>本地 OCR 补读扫描页、图片公式与争议图表<br><small>识别在本机完成。识别有分歧的公式不作为正文发送。</small></span></label>
    <div class="settings-stack" data-ocr-controls${config.local_ocr_available ? " hidden" : ""}>正在检测本地 OCR…</div>
    ${review && config.supports_page_vision ? '<label class="check"><input type="checkbox" name="page_vision"><span>原页看图复核<br><small>额外发送最多 12 张主稿整页图给 DeepSeek，优先核对公式、图表和扫描页。可能含作者信息，并增加用量。</small></span></label>' : ""}
  </div>`;
  modal(`运行${name}`, `<form id="workflow-form"><p class="hint">${review ? "本次任务单独选择审稿引擎" : html(config.model)}</p><div class="form-grid spaced">${enginePicker}<label class="form-field wide">处理文件<select name="file_id">${eligible.map(file => option(file.id, fileLabel(file), defaultFile.id)).join("")}</select></label>${translationFields}${review ? `${depthPicker()}<label class="form-field">审稿模板<select id="job-template" name="template">${options(templateNames, "journal")}</select></label>${formRow("审稿意见语言", "review_language", "English", 'required maxlength="40"', !translate)}<div class="settings-stack wide" id="workflow-materials" hidden></div>` : ""}${pdfOptions}<label class="check wide"><input type="checkbox" name="allow_ai" required>我已确认期刊允许对该稿件使用所选 AI 服务。</label>${config.is_remote || review ? '<label class="check wide"><input type="checkbox" name="allow_remote" required><span id="workflow-remote-consent"></span></label>' : ""}</div>${submitRow(`开始${name}`)}</form>`);
  const form = dialog.querySelector("form");
  const choice = form.elements.file_id;
  const materials = form.querySelector("#workflow-materials");
  const remoteConsent = form.querySelector("#workflow-remote-consent");

  function updateConsent() {
    if (!remoteConsent) return;
    const input = form.elements.allow_remote;
    const engine = form.elements.review_engine?.value || "configured";
    const remote = engine !== "configured" || config.is_remote;
    input.closest("label").hidden = !remote;
    input.disabled = !remote;
    input.required = remote;
    if (review) {
      form.querySelector("#cli-timeout").hidden = engine === "configured";
      form.querySelector("#engine-explanation").textContent = ({
        configured: "本次仅使用已配置的模型。",
        codex: "使用本机已登录的 Codex CLI，将文本发送至 Codex。无需 DeepSeek 密钥。",
        hybrid: "DeepSeek 负责规划和初审，Codex CLI 负责反证核查与定稿。两者均接收稿件文本。"
      })[engine] + (translate ? " 翻译使用" + (engine === "codex" ? " Codex CLI。" : "当前配置的模型。") : "");
      if (form.elements.page_vision) {
        form.elements.page_vision.closest("label").hidden = engine === "codex";
        if (engine === "codex") form.elements.page_vision.checked = false;
      }
    }
    const primary = eligibleById.get(choice.value);
    const previous = form.elements.compare_previous?.checked ? eligibleById.get(String(primary.previous_file_id)) : null;
    const support = [...form.querySelectorAll('[name="context_file_id"]:checked')].map(control => eligibleById.get(control.value));
    const names = [primary, previous, ...support].filter(Boolean).map(file => file.name).join("、");
    const extra = form.elements.page_vision?.checked ? "，并将最多 12 张主稿整页图发送至官方 DeepSeek" : "";
    const scope = form.elements.local_ocr?.checked ? "和本地 OCR 转写" : "";
    const service = engine === "hybrid" ? "官方 DeepSeek 和 Codex CLI" : engine === "codex" ? "Codex CLI" : config.model;
    remoteConsent.textContent = `我同意将 ${names} 的本次处理所需文本${scope}发送到 ${service}${extra}。`;
    input.checked = false;
  }

  function updateReviewMaterials() {
    const pdf = eligibleById.get(choice.value)?.kind === "pdf";
    form.querySelector("#workflow-pdf-options").hidden = !pdf;
    if (form.elements.page_vision) form.elements.page_vision.checked = false;
    form.elements.local_ocr.checked = Boolean(pdf && !form.elements.local_ocr.disabled);
    if (materials) {
      const primary = eligibleById.get(choice.value);
      const previous = eligibleById.get(String(primary.previous_file_id));
      const comparable = previous && previous.id !== primary.id;
      const context = eligible.filter(file => file.id !== primary.id && file.id !== previous?.id && file.role !== "main");
      const compare = comparable ? `<div class="notice"><label class="check"><input type="checkbox" name="compare_previous" checked><span>同时与前一版比较<br><small>${html(fileLabel(previous))} · 仅对比稿件正文，不读取历史定稿意见</small></span></label></div>` : "";
      const supporting = context.length ? `<details class="small"><summary>选择审稿辅助材料（可选）</summary><div class="settings-stack spaced"><p class="hint">最多选 8 份，例如回复信或补充材料。</p>${context.map(file => `<label class="check"><input type="checkbox" name="context_file_id" value="${html(file.id)}">${html(fileLabel(file))}</label>`).join("")}</div></details>` : "";
      materials.innerHTML = compare + supporting;
      materials.hidden = !compare && !supporting;
    }
    updateConsent();
  }

  for (const input of form.querySelectorAll('[name="review_depth"]')) {
    input.addEventListener("change", () => {
      form.querySelector("#depth-hint").textContent = ({quick:"快速模式通常需要 2–3 次请求，复核并入汇总。", standard:"标准模式通常需要 4–6 次请求，先核查候选意见再推荐。", deep:"深度模式通常需要 7–12 次请求，分别核查研究设计、数学和结果。"}[input.value]) + "长稿、补充材料、翻译及重试会增加用量。";
      updateConsent();
    });
  }
  form.elements.review_engine?.addEventListener("change", updateConsent);
  choice.addEventListener("change", updateReviewMaterials);
  materials?.addEventListener("change", updateConsent);
  form.querySelector("#workflow-pdf-options").addEventListener("change", updateConsent);
  updateReviewMaterials();
  refreshOCR();
  form.querySelector("#job-template")?.addEventListener("change", event => {
    form.elements.review_language.value = event.target.value === "zh" ? "简体中文" : "English";
  });
  form.addEventListener("submit", event => handleForm(event, async () => {
    const selected = new FormData(form);
    const context = selected.getAll("context_file_id");
    if (context.length > 8) throw new Error("最多选择 8 份审稿辅助材料。");
    selected.delete("context_file_id");
    const fields = Object.fromEntries(selected);
    const body = {...fields, mode, allow_ai: Boolean(fields.allow_ai), allow_remote: Boolean(fields.allow_remote),
      local_ocr: Boolean(fields.local_ocr), page_vision: Boolean(fields.page_vision)};
    if (review) {
      body.compare_previous = Boolean(fields.compare_previous);
      body.context_file_ids = context;
    }
    if (review && !translate) body.language = body.review_language;
    const job = await api(path, {method: "POST", body});
    void refreshWorkspace();
    if (ticket === routeTicket) {
      state.manuscript.jobs = [job, ...(state.manuscript.jobs || [])];
      renderJobs();
      schedulePoll();
    }
    if (form.isConnected) dialog.close();
    toastMessage("任务已进入队列。可继续查看稿件。");
  }));
}

function createReportModal() {
  const ticket = routeTicket;
  const path = `${manuscriptAPI()}/report`;
  modal("从模板生成审稿意见", `<form id="create-report-form"><div class="form-grid"><label class="form-field">审稿模板<select name="template">${options(templateNames, "journal")}</select></label>${formRow("意见语言", "language", "English", 'required maxlength="40"')}<label class="check wide"><input type="checkbox" name="include_annotations" checked>带入当前稿件的已保存批注，请整理后再导出。</label></div>${submitRow("生成可编辑草稿")}</form>`);
  const form = dialog.querySelector("form");
  form.elements.template.addEventListener("change", event => { form.elements.language.value = event.target.value === "zh" ? "简体中文" : "English"; });
  form.addEventListener("submit", event => handleForm(event, async () => {
    const fields = Object.fromEntries(new FormData(form));
    const body = {...fields, include_annotations: Boolean(fields.include_annotations)};
    const artifact = await api(path, {method: "POST", body});
    if (form.isConnected) dialog.close();
    if (ticket !== routeTicket) return;
    state.artifactId = artifact.id;
    state.artifact = artifact;
    if (state.tab === "report") await refreshDetail();
    else location.hash = manuscriptURL(state.manuscript.id, "report");
    toastMessage("模板草稿已生成。");
  }));
}

async function completeReviewModal() {
  const manuscript = state.manuscript;
  const previousId = manuscript.final_review?.artifact_id;
  const drafts = artifactsOf("review");
  const selectedId = drafts.find(item => item.id === state.artifactId)?.id || drafts[0]?.id || "";
  const title = previousId ? "记录新定稿" : "完成审稿";
  const source = drafts.length ? `<label class="form-field spaced">采用的审稿意见<select name="artifact_id">${drafts.map(item => option(item.id, artifactVersionName(item), selectedId)).join("")}${option("", "手动填写最终意见", selectedId)}</select></label>` : "";
  modal(title, `<form id="complete-review-form">
    <p class="hint">在本机记录完成时间和采用的正文。期刊系统中的提交由你操作。${previousId ? " 本次定稿将成为当前采用的版本。" : ""}</p>
    ${source}
    <label class="form-field spaced" id="complete-review-manual">最终审稿意见<textarea name="markdown" rows="8" maxlength="1000000" placeholder="粘贴提交给期刊的最终意见，支持 Markdown。" spellcheck="false"></textarea></label>
    <div class="spaced" id="complete-review-preview" hidden><p class="hint" id="complete-review-preview-status" role="status"></p><pre class="final-review-text"></pre></div>
    ${submitRow(previousId ? "保存为当前定稿" : "确认完成审稿")}
  </form>`);
  const form = dialog.querySelector("#complete-review-form");
  const select = form.elements.artifact_id;
  const manual = form.querySelector("#complete-review-manual");
  const preview = form.querySelector("#complete-review-preview");
  const previewStatus = preview.querySelector("[role=status]");
  const previewText = preview.querySelector("pre");
  const submit = form.querySelector('button[type="submit"]');
  const endpoint = `${manuscriptAPI()}/complete-review`;
  const ticket = routeTicket;
  let previewRequest = 0;
  let chosen = null;

  async function showChosenVersion() {
    const request = ++previewRequest;
    const id = select?.value || "";
    chosen = null;
    manual.hidden = Boolean(id);
    form.elements.markdown.required = !id;
    preview.hidden = !id;
    submit.disabled = Boolean(id);
    if (!id) return;
    previewStatus.textContent = "正在读取所选版本…";
    previewText.hidden = true;
    try {
      const artifact = state.artifact?.id === id ? state.artifact : await api(artifactAPI(id));
      if (!form.isConnected || request !== previewRequest) return;
      const savedMarkdown = artifact.data?.markdown || artifact.markdown || "";
      const markdown = state.drafts.get(id) ?? savedMarkdown;
      chosen = {id, markdown};
      previewStatus.textContent = markdown.trim() ? (markdown !== savedMarkdown ? "预览 · 含当前编辑框里的未保存修订" : "所选版本预览") : "所选版本没有正文，请选择其他版本或手动填写。";
      previewText.textContent = markdown;
      previewText.hidden = !markdown.trim();
      submit.disabled = !markdown.trim();
    } catch (error) {
      if (form.isConnected && request === previewRequest) previewStatus.textContent = error.message;
    }
  }

  select?.addEventListener("change", showChosenVersion);
  form.addEventListener("submit", event => handleForm(event, async () => {
    const body = {};
    if (select?.value) {
      if (!chosen || chosen.id !== select.value || !chosen.markdown.trim()) throw new Error("请选择有正文的审稿意见版本。");
      body.artifact_id = chosen.id;
      body.markdown = chosen.markdown;
    } else {
      const markdown = form.elements.markdown.value;
      if (!markdown.trim()) throw new Error("请填写最终审稿意见。");
      body.markdown = markdown;
    }
    if (previousId) body.previous_final_artifact_id = previousId;
    const completed = await api(endpoint, {method: "POST", body});
    if (form.isConnected) dialog.close();
    if (ticket !== routeTicket || state.manuscript?.id !== manuscript.id) return;
    setManuscript(completed);
    await viewFinalReview();
    toastMessage(previousId ? "已记录新的最终审稿意见。" : "审稿已完成，最终意见已保存。");
  }));
  await showChosenVersion();
}

async function viewFinalReview() {
  const item = state.manuscript;
  const id = item?.final_review?.artifact_id;
  if (!id) return;
  state.artifactId = id;
  if (state.tab !== "report") {
    location.hash = manuscriptURL(item.id, "report");
    return;
  }
  const ticket = routeTicket;
  await loadArtifact(id);
  if (ticket === routeTicket) renderMain();
}

async function testProvider() {
  const config = await api("/api/settings");
  const run = async allow => {
    const result = await api("/api/settings/test", {method: "POST", body: {allow_remote: allow}});
    const notice = document.querySelector("#settings-result");
    if (notice) {
      notice.textContent = `连接成功，模型 ${result.model || config.model} 已响应短测试。自动审稿会分段处理稿件，耗时可能更长。`;
      notice.hidden = false;
    }
    toastMessage("模型短请求测试通过。");
  };
  if (!config.is_remote) return run(false);
  modal("测试远程模型连接", `<form id="test-provider-form"><p class="hint">将发送一条测试提示词和服务认证信息。</p><label class="check spaced"><input type="checkbox" required>我同意向已配置的端点发出测试请求。</label>${submitRow("运行连接测试")}</form>`);
  dialog.querySelector("form").addEventListener("submit", event => handleForm(event, async () => { await run(true); dialog.close(); }));
}

const actionHandlers = {
  import: () => importModal(),
  "jump-settings": control => focusSettingsSection(control.dataset.section),
  "ocr-refresh": () => refreshOCR(),
  "ocr-install": () => refreshOCR("install"),
  "ocr-check": () => refreshOCR("check"),
  "ocr-cancel": () => refreshOCR("cancel"),
  "workspace-refresh": () => refreshWorkspace(),
  "updates-check": () => runUpdateAction("check"),
  "updates-refresh": () => refreshUpdateStatus(),
  "updates-download": () => runUpdateAction("download"),
  "updates-install": () => runUpdateAction("install"),
  "workspace-pick-directory": pickWorkspaceDirectory,
  "workspace-cancel": async control => {
    control.disabled = true;
    try {
      await changeWorkspace("/api/workspace/cancel", undefined, "已取消待生效的稿件库切换。");
    } finally {
      control.disabled = false;
    }
  },
  "dialog-close": () => dialog.close(),
  "calendar-prev": () => { state.calendar = new Date(state.calendar.getFullYear(), state.calendar.getMonth() - 1, 1); state.selectedDate = ""; updateCalendar(); },
  "calendar-next": () => { state.calendar = new Date(state.calendar.getFullYear(), state.calendar.getMonth() + 1, 1); state.selectedDate = ""; updateCalendar(); },
  "calendar-day": control => { state.selectedDate = state.selectedDate === control.dataset.date ? "" : control.dataset.date; updateCalendar(); },
  retry: route,
  "edit-metadata": () => metadataModal(),
  "extract-metadata": () => metadataModal(true),
  "add-files": () => importModal(true),
  "candidate-vote": voteCandidate,
  "open-pdf": control => {
    state.fileId = control.dataset.id; state.pdfExplicit = true; state.page = Number(control.dataset.page) || 1;
    state.annotationId = ""; state.pendingIssue = control.dataset.key || "";
    if (state.pendingIssue) { state.issueScope = "all"; state.issueFilter = "all"; }
    const session = activeReviewSession();
    if (session) {
      session.scroll = document.querySelector(".review-card-stack")?.scrollTop || 0;
      session.windowScroll = window.scrollY;
      state.readerReview = state.artifact.id;
    }
    location.hash = manuscriptURL(state.manuscript.id);
  },
  "open-text": control => textModal(files().find(file => String(file.id) === control.dataset.id), Number(control.dataset.page) || 1),
  "page-prev": () => setPage(state.page - 1),
  "page-next": () => setPage(state.page + 1),
  "page-text": () => textModal(currentPdf(), state.page),
  "zoom-out": () => { state.zoom = Math.max(40, state.zoom - 20); renderPane(); },
  "zoom-in": () => { state.zoom = Math.min(220, state.zoom + 20); renderPane(); },
  "reader-expand": () => { state.readerExpanded = !state.readerExpanded; renderPane(); document.querySelector(".reader-expand")?.focus({preventScroll: true}); },
  "mark-toggle": () => { state.marking = !state.marking; endWordMode(); renderPane(); },
  "word-mode": toggleWordMode,
  "clear-selection": clearWordSelection,
  "translate-selection": () => translateReaderSelection(state.wordSelection),
  "issue-add": () => issueModal(),
  "start-full": () => workflowModal("full"),
  "start-translate": () => workflowModal("translate"),
  "start-translate-full": () => workflowModal("translate", "full"),
  "start-review": () => workflowModal("review"),
  "create-report": createReportModal,
  "report-focus": toggleReportFocus,
  "report-open-editor": () => {
    const details = document.querySelector("#report-editor-toggle");
    if (!details) return;
    details.open = true;
    toggleReportFocus(details.querySelector('[data-action="report-focus"]'));
  },
  "complete-review": completeReviewModal,
  "view-final-review": viewFinalReview,
  "review-candidates-retry": async () => { if (state.artifact) { await loadReviewCandidates(state.artifact.id); renderPane(); } },
  "review-reset-selection": () => resetReviewSelection(true),
  "review-clear-selection": () => resetReviewSelection(false),
  "review-bilingual": bilingualReview,
  "test-provider": testProvider,
  "test-mail": control => runMailAction(control, "test"),
  "sync-mail": control => runMailAction(control, "sync"),
  "reset-inbox": control => {
    const form = control.form;
    if (form.querySelector('button[type="submit"]').disabled) return;
    form.elements.path.value = "";
    form.requestSubmit();
  },
  "cancel-job": async control => {
    const ticket = routeTicket;
    control.disabled = true;
    try {
      const job = await api(`/api/jobs/${encodeURIComponent(control.dataset.id)}/cancel`, {method: "POST"});
      void refreshWorkspace();
      if (ticket !== routeTicket) return;
      state.manuscript.jobs = state.manuscript.jobs.map(item => String(item.id) === String(job.id) ? job : item);
      renderJobs();
      schedulePoll();
    } finally {
      control.disabled = false;
    }
  },
};

document.addEventListener("click", async event => {
  const control = event.target.closest("[data-action]");
  if (!control || control.disabled) return;
  const action = control.dataset.action;
  if (action === "workspace-settings-link" && state.route === "settings" && document.querySelector("#workspace-settings")) {
    event.preventDefault();
    focusSettingsSection("workspace");
    return;
  }
  if (action === "updates-settings-link" && state.route === "settings" && document.querySelector("#updates-settings")) {
    event.preventDefault();
    focusSettingsSection("updates");
    return;
  }
  try {
    if (["issue-select", "issue-edit", "issue-delete"].includes(action)) {
      const issue = issuesForFile(state.fileId).find(item => String(item.id) === control.dataset.id);
      if (!issue) return;
      if (action === "issue-select") selectIssue(issue, control.classList.contains("overlay"));
      else if (action === "issue-edit") issueModal(issue);
      else confirmDeleteIssue(issue);
    } else if (actionHandlers[action]) await actionHandlers[action](control);
  } catch (error) { toastMessage(error.message, true); }
});

document.addEventListener("input", event => {
  const field = event.target;
  if (field.id === "library-search") { state.search = field.value; updateLibrary(); }
  if (field.id === "report-markdown" && state.artifact) {
    setReportDraft(state.artifact.id, field.value, state.artifact.data?.markdown || state.artifact.markdown || "");
  }
  if (field.form?.id === "review-compose" && ["summary_zh", "summary_en"].includes(field.name)) {
    const session = activeReviewSession();
    if (session?.data) { session[field.name] = field.value; session.dirty.add(field.name); }
  }
  if (field.id === "api-key-env") markCredentialChanged();
});

function markCredentialChanged() {
  const status = document.querySelector("#credential-status");
  status.textContent = "保存设置后检测密钥状态。";
  status.classList.remove("credential-missing");
}

document.addEventListener("change", async event => {
  const field = event.target;
  try {
    if (field.id === "library-filter") { state.filter = field.value; updateLibrary(); }
    if (field.id === "library-sort") { state.sort = field.value; updateLibrary(); }
    if (field.form?.id === "workspace-location-form" && field.name === "action") {
      field.form.querySelector("#workspace-action-hint").textContent = workspaceOperationHints[field.value] || "";
    }
    if (field.id === "reader-file") {
      state.issueScope = "all"; state.annotationId = "";
      endWordMode();
      state.fileId = field.value;
      state.pdfExplicit = true;
      await loadReaderCandidates();
      setPage(1);
      document.getElementById(field.id)?.focus({preventScroll: true});
    }
    if (field.id === "review-scope" || field.id === "review-severity") {
      const session = activeReviewSession();
      session[field.id === "review-scope" ? "scope" : "severity"] = field.value;
      document.querySelector(".review-card-stack").innerHTML = candidateListMarkup(session);
    }
    if (field.id === "reader-review") {
      await loadReaderCandidates(field.value);
      if (state.tab === "pdf") {
        if (state.readerData) state.artifactId = state.readerData.artifactId;
        updateIssueFilter(state.issueFilter);
      }
    }
    if (field.id === "reader-scope") {
      state.issueScope = field.value;
      updateIssueFilter(state.issueFilter);
    }
    if (field.id === "reader-issue-filter") updateIssueFilter(field.value);
    if (field.id === "page-number") setPage(field.value);
    if (field.id === "artifact-select") {
      const routeBefore = routeTicket;
      await loadArtifact(field.value);
      if (routeBefore === routeTicket) {
        renderPane();
        document.getElementById(field.id)?.focus({preventScroll: true});
      }
    }
    if (field.form?.id === "review-compose") updateReviewForm(field);
    if (field.id === "translation-page") {
      state.translationPage = Number(field.value);
      renderPane();
      document.getElementById(field.id)?.focus({preventScroll: true});
    }
    if (field.id === "provider-select") {
      const [, baseURL, keyEnv, model] = providers[field.value];
      field.form.elements.base_url.value = baseURL;
      field.form.elements.api_key_env.value = keyEnv;
      if (model || field.form.elements.model.value === providers.deepseek[3]) field.form.elements.model.value = model || "";
      markCredentialChanged();
    }
  } catch (error) { toastMessage(error.message, true); }
});

function updateReviewForm(field) {
  const session = activeReviewSession();
  if (!session?.data) return;
  const key = field.name;
  if (key === "review_issue") {
    if (field.checked) session.selected.add(field.value);
    else session.selected.delete(field.value);
    session.dirty.add("selected");
    updateReviewSelection(session);
    if (session.scope === "selected") document.querySelector(".review-card-stack").innerHTML = candidateListMarkup(session);
  } else if (key === "include_overview") {
    session.include_overview = field.checked;
    session.dirty.add(key);
  } else if (key === "display_language" || key === "recommendation" || key === "include_requests") {
    session[key] = key === "include_requests" ? field.checked : field.value;
    session.dirty.add(key);
    if (key === "display_language") {
      renderPane();
      document.querySelector("#review-language")?.focus({preventScroll: true});
    } else if (key === "include_requests") {
      for (const request of document.querySelectorAll(".review-request")) request.hidden = !field.checked;
    }
  }
}

document.addEventListener("submit", event => {
  const form = event.target;
  if (form.id === "review-compose") handleForm(event, composeReview);
  if (form.id === "mail-settings-form") handleForm(event, () => saveMailSettings(form));
  if (form.id === "workspace-location-form") handleForm(event, async () => {
    const path = form.elements.path.value.trim();
    if (!path) throw new Error("请输入目标稿件库的完整路径。");
    await changeWorkspace("/api/workspace/location", {path, action: form.elements.action.value}, "新位置已保存。关闭并重新打开 ReviewDesk 后生效。");
  });
  if (form.id === "workspace-import-form") handleForm(event, async () => {
    const path = form.elements.path.value.trim();
    if (!path) throw new Error("请输入恢复目录的完整路径。");
    const data = new FormData(form);
    data.set("path", path);
    await changeWorkspace("/api/workspace/import", data, "备份已恢复。关闭并重新打开 ReviewDesk 后使用恢复的稿件库。");
    form.reset();
  });
  if (form.id === "preferences-form") handleForm(event, async () => {
    const fields = form.elements;
    const preferences = await api("/api/preferences", {method: "PUT", body: {
      landing: fields.landing.value,
      pdf_zoom: Number(fields.pdf_zoom.value),
      show_status_bar: fields.show_status_bar.checked,
      theme: fields.theme.value,
      appearance: fields.appearance.value,
    }});
    state.preferences = readPreferences(preferences);
    applyAppearance();
    state.preferencesError = "";
    form.querySelector("[data-preferences-read-error]")?.remove();
    paintWorkspaceStatusBar();
    toastMessage("使用偏好已保存。");
  });
  if (form.id === "update-preferences-form") handleForm(event, async () => {
    const fields = form.elements;
    const preferences = await api("/api/preferences", {method: "PUT", body: {
      check_updates_on_start: fields.check_updates_on_start.checked,
      download_updates_automatically: fields.download_updates_automatically.checked,
    }});
    state.preferences = readPreferences(preferences);
    fields.check_updates_on_start.checked = state.preferences.check_updates_on_start;
    fields.download_updates_automatically.checked = state.preferences.download_updates_automatically;
    toastMessage("更新偏好已保存。");
  });
  if (form.id === "inbox-settings-form") handleForm(event, async () => {
    const path = form.elements.path.value.trim();
    state.inboxSettings = await api("/api/inbox/settings", {method: "PUT", body: {path}});
    form.elements.path.value = state.inboxSettings.path;
    form.querySelector("[data-inbox-read-error]")?.remove();
    toastMessage(path ? "PDF 收件夹已保存。" : "已恢复默认 PDF 收件夹。");
  });
  if (form.id === "report-form") handleForm(event, async () => {
    const markdown = String(new FormData(form).get("markdown"));
    if (!markdown.trim()) throw new Error("请填写审稿意见。");
    const id = form.dataset.artifactId;
    const saved = await api(artifactAPI(id), {method: "PATCH", body: {markdown}});
    if (String(state.artifact?.id) === id) state.artifact = saved;
    const activeForm = document.querySelector("#report-form");
    const currentText = activeForm?.dataset.artifactId === id ? activeForm.elements.markdown.value : state.drafts.get(id) ?? markdown;
    setReportDraft(id, currentText, saved.data?.markdown ?? markdown);
    toastMessage(state.drafts.has(id) ? "已保存提交时的修订，后续改动仍待保存。" : "审稿意见已保存。");
  });
  if (form.id === "settings-form") handleForm(event, async () => {
    const fields = Object.fromEntries(new FormData(form));
    const body = {provider: fields.provider, base_url: fields.base_url.trim(), model: fields.model.trim(), api_key_env: fields.api_key_env.trim(), timeout: Number(fields.timeout), clear_api_key: Boolean(fields.clear_key)};
    if (fields.api_key.trim() && !body.clear_api_key) body.api_key = fields.api_key.trim();
    state.settings = await api("/api/settings", {method: "PUT", body});
    renderMain();
    toastMessage("模型设置已保存。");
  });
});

document.addEventListener("toggle", event => {
  if (event.target.id !== "report-editor-toggle" || !event.target.isConnected || !state.artifact) return;
  if (event.target.open) openReportEditors.add(state.artifact.id);
  else openReportEditors.delete(state.artifact.id);
}, true);

document.addEventListener("keydown", event => {
  if (dialog.open || state.route !== "manuscript") return;
  if (state.tab === "report" && (event.ctrlKey || event.metaKey) && !event.altKey && !event.shiftKey && event.key.toLowerCase() === "s") {
    const form = document.querySelector("#report-editor-toggle[open] #report-form");
    if (form) { event.preventDefault(); form.requestSubmit(); }
    return;
  }
  if (state.tab !== "pdf") return;
  if (event.target.id === "page-number" && event.key === "Enter") { event.preventDefault(); setPage(event.target.value); return; }
  if (event.target.closest("input, textarea, select") || event.altKey || event.ctrlKey || event.metaKey) return;
  if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
    event.preventDefault();
    setPage(state.page + (event.key === "ArrowLeft" ? -1 : 1));
  }
  if (event.key === "ArrowUp" || event.key === "ArrowDown") {
    const viewport = readerView()?.viewport;
    if (viewport) {
      event.preventDefault();
      viewport.scrollBy(0, event.key === "ArrowUp" ? -90 : 90);
    }
  }
  if (event.key === "Escape" && (state.marking || state.selectingWords)) {
    state.marking = false;
    endWordMode();
    renderPane();
  }
});

function relativePoint(event, sheet) {
  const bounds = sheet.getBoundingClientRect();
  return [Math.max(0, Math.min(1, (event.clientX - bounds.left) / bounds.width)), Math.max(0, Math.min(1, (event.clientY - bounds.top) / bounds.height))];
}

function selectionRect([x0, y0], [x1, y1]) {
  return [Math.min(x0, x1), Math.min(y0, y1), Math.max(x0, x1), Math.max(y0, y1)];
}

async function prepareWordSelection(sheet, file, page) {
  if (pdfWordLayers.has(sheet)) return;
  const layer = {words: [], loading: true, error: ""};
  pdfWordLayers.set(sheet, layer);
  try {
    const {words} = await api(`${fileAPI(file.id)}/pages/${page}/words`);
    if (!sheet.isConnected || pdfWordLayers.get(sheet) !== layer) return;
    layer.words = (words || []).map(word => ({...word, rect: rectCoords(word.rect)})).filter(word => word.text && word.rect);
  } catch (error) {
    layer.error = error.message;
  } finally {
    layer.loading = false;
    if (sheet.isConnected && pdfWordLayers.get(sheet) === layer) {
      updateWordSelection(sheet);
      paintReaderSelection();
    }
  }
}

function updateWordSelection(sheet) {
  if (!sheet) return;
  const words = pdfWordLayers.get(sheet)?.words;
  const marks = sheet.querySelector(".reader-word-highlights");
  if (!words || !marks) return;
  const selected = state.wordSelection;
  if (selected?.page !== Number(sheet.dataset.page)) {
    marks.replaceChildren();
    return;
  }
  const lineRects = new Map();
  for (const word of words.slice(selected.first, selected.last + 1)) {
    const key = `${word.block}-${word.line}`;
    const [x0, y0, x1, y1] = word.rect;
    const current = lineRects.get(key);
    lineRects.set(key, current ? [Math.min(x0, current[0]), Math.min(y0, current[1]), Math.max(x1, current[2]), Math.max(y1, current[3])] : word.rect);
  }
  marks.innerHTML = [...lineRects.values()].map(rect => `<span class="reader-word-range" style="${rectStyle(rect)}"></span>`).join("");
}

function paintReaderSelection(view = readerView()) {
  const message = document.querySelector("#selection-message");
  if (!view || !message) return;
  const result = document.querySelector("#selection-result");
  const retry = document.querySelector("#selection-retry");
  const layer = pdfWordLayers.get(view.pages[state.page - 1]);
  const selected = state.wordSelection;
  const translation = state.wordTranslation;
  retry.hidden = !translation?.error;
  result.hidden = !translation?.text && !translation?.error;
  result.classList.toggle("error", Boolean(translation?.error));
  result.textContent = translation?.text || translation?.error || "";
  if (selected) {
    message.textContent = selected.text.length > selectionLimit ? `一次最多翻译 ${selectionLimit} 个字符，请缩小选区。`
      : translation?.pending ? `正在翻译第 ${selected.page} 页所选文字…`
      : translation?.text ? `第 ${selected.page} 页 · 简体中文译文`
      : `第 ${selected.page} 页 · 已选 ${selected.text.length} 个字符`;
  } else {
    message.textContent = layer?.error ? `无法读取本页文字层。${layer.error}`
      : !layer || layer.loading ? "正在读取文字层…"
      : layer.words.length ? "单击词语或拖选文字，松开后自动翻译。"
      : "本页没有可用的文字层，可先对扫描版 PDF 做 OCR。";
  }
}

function clearWordSelection() {
  selectionRequest?.abort();
  selectionRequest = null;
  const view = readerView();
  const previous = state.wordSelection;
  state.wordSelection = null;
  state.wordTranslation = null;
  if (previous) updateWordSelection(view?.pages[previous.page - 1]);
  paintReaderSelection(view);
}

function endWordMode() {
  state.selectingWords = false;
  state.selectionConsent = null;
  clearWordSelection();
}

function showSelectionSettings() {
  modal("先配置模型", `<p class="hint">保存模型设置后可翻译所选文字。</p><div class="actions spaced"><a class="button primary" id="selection-settings" href="#settings">打开模型设置</a>${button("关闭", "dialog-close")}</div>`);
  dialog.querySelector("#selection-settings").addEventListener("click", () => dialog.close());
}

async function toggleWordMode() {
  if (state.selectingWords) { endWordMode(); renderPane(); return; }
  const file = currentPdf();
  if (!file) return;
  const ticket = routeTicket;
  const config = await api("/api/settings");
  if (ticket !== routeTicket || currentPdf()?.id !== file.id) return;
  if (!config?.model || !config.base_url) { showSelectionSettings(); return; }
  if (!config.selection_target) throw new Error("请重启审稿台后开启连续划词翻译。");
  const provider = providers[config.provider]?.[0] || "所选模型";
  const remote = config.is_remote === true;
  modal("启用划词翻译", `<form id="selection-consent-form"><p class="hint">在当前 PDF 上单击词语或拖选片段即可翻译为简体中文。退出划词或切换 PDF 时结束本次授权。</p><p class="hint spaced">${html(provider)} · ${html(config.model)}</p><label class="check spaced"><input type="checkbox" name="allow_ai" required>我已确认期刊允许对该稿件使用所选 AI 服务。</label>${remote ? '<label class="check spaced"><input type="checkbox" name="allow_remote" required>我同意将这份 PDF 中主动划选的文字发送至上述远程模型。</label>' : ""}${submitRow("开启划词翻译")}</form>`);
  dialog.querySelector("#selection-consent-form").addEventListener("submit", event => handleForm(event, async () => {
    if (ticket !== routeTicket || currentPdf()?.id !== file.id) return;
    state.marking = false;
    state.selectingWords = true;
    state.selectionConsent = {fileId: file.id, target: config.selection_target, remote};
    dialog.close();
    renderPane();
  }));
}

async function translateReaderSelection(selected) {
  const consent = state.selectionConsent;
  if (!state.selectingWords || !consent || !selected?.text || selected.text.length > selectionLimit ||
    consent.fileId !== currentPdf()?.id || state.wordTranslation?.pending || state.wordTranslation?.text) return;
  selectionRequest?.abort();
  const request = new AbortController();
  selectionRequest = request;
  state.wordTranslation = {pending: true};
  paintReaderSelection();
  const current = () => !request.signal.aborted && selected === state.wordSelection && consent === state.selectionConsent;
  try {
    const result = await api(`${fileAPI(consent.fileId)}/translate-selection`, {method: "POST", signal: request.signal,
      body: {page: selected.page, text: selected.text, language: "简体中文", allow_ai: true, allow_remote: consent.remote, target: consent.target}});
    if (current()) state.wordTranslation = {text: result?.translation || "模型未返回译文。"};
  } catch (error) {
    if (!current()) return;
    if (error.status === 409) {
      endWordMode();
      renderPane();
      toastMessage("模型设置已变更，请重新开启划词翻译。", true);
      return;
    }
    state.wordTranslation = {error: error.message};
  } finally {
    if (selectionRequest === request) selectionRequest = null;
    if (current()) paintReaderSelection();
  }
}

function nearestWordIndex(words, event, sheet, maximumDistance) {
  const [x, y] = relativePoint(event, sheet);
  const {width, height} = sheet.getBoundingClientRect();
  let nearest = -1;
  let distance = maximumDistance * maximumDistance;
  for (let index = 0; index < words.length; index += 1) {
    const [x0, y0, x1, y1] = words[index].rect;
    const dx = Math.max(x0 - x, x - x1, 0) * width;
    const dy = Math.max(y0 - y, y - y1, 0) * height;
    const candidate = dx * dx + dy * dy;
    if (candidate < distance) {
      nearest = index;
      distance = candidate;
      if (!candidate) break;
    }
  }
  return nearest;
}

async function openSelectionTranslation(file, page, text) {
  const source = text?.trim();
  if (!file || !source) throw new Error("请先在本页选择要翻译的文字。");
  if (source.length > selectionLimit) throw new Error(`一次最多翻译 ${selectionLimit} 个字符。`);
  const ticket = routeTicket;
  const config = await api("/api/settings");
  if (ticket !== routeTicket) return;
  if (!config?.model || !config.base_url) {
    showSelectionSettings();
    return;
  }
  const provider = providers[config.provider]?.[0] || "所选远程模型";
  const remote = config.is_remote === true;
  modal("划词翻译", `<form id="selection-form"><p class="hint">第 ${page} 页 · ${html(config.model)}</p><div class="text-preview selection-source spaced" aria-label="所选原文">${html(source)}</div><label class="check spaced"><input type="checkbox" name="allow_ai" required>我已确认期刊允许对该稿件使用所选 AI 服务。</label>${remote ? `<label class="check spaced"><input type="checkbox" name="allow_remote" required>我同意将上面的选中文字发送至 ${html(provider)}。</label>` : ""}<p class="hint spaced" id="selection-progress" role="status" hidden>正在翻译所选文字…</p><section class="selection-result spaced" aria-live="polite" hidden><h3>简体中文译文</h3><p class="translation-copy"></p></section>${submitRow("翻译为简体中文")}</form>`);
  const form = dialog.querySelector("#selection-form");
  form.addEventListener("submit", event => handleForm(event, async () => {
    const fields = form.elements;
    const progress = form.querySelector("#selection-progress");
    progress.hidden = false;
    try {
      const result = await api(`${fileAPI(file.id)}/translate-selection`, {method: "POST", body: {page, text: source, language: "简体中文", allow_ai: fields.allow_ai.checked, allow_remote: remote && fields.allow_remote.checked}});
      const output = form.querySelector(".selection-result");
      output.querySelector("p").textContent = result?.translation || "模型未返回译文。";
      output.hidden = false;
      if (form.isConnected && dialog.open) output.scrollIntoView({block: "nearest"});
    } finally { progress.hidden = true; }
  }));
}

function focusReaderSheet(sheet) {
  const view = readerView();
  const page = Number(sheet.dataset.page);
  if (page !== state.page) {
    clearWordSelection();
    state.page = page;
    view.readingPage = page;
    view.pin = {page, scrollTop: view.viewport.scrollTop};
    updateReaderPageControls(view);
    refreshReaderIssues(view);
  }
}

document.addEventListener("pointerdown", event => {
  const sheet = event.target.closest(".reader-sheet.selecting-words");
  if (!sheet || event.button !== 0 || !sheet.querySelector("img")?.naturalWidth) return;
  const words = pdfWordLayers.get(sheet)?.words;
  if (!words?.length) return;
  const anchor = nearestWordIndex(words, event, sheet, 14);
  if (anchor < 0) return;
  if (event.pointerType !== "touch") event.preventDefault();
  focusReaderSheet(sheet);
  const page = Number(sheet.dataset.page);
  const selectTo = focus => {
    const first = Math.min(anchor, focus);
    const last = Math.max(anchor, focus);
    if (state.wordSelection?.page === page && state.wordSelection.first === first && state.wordSelection.last === last) return;
    clearWordSelection();
    state.wordSelection = {page, first, last, text: words.slice(first, last + 1).map(word => word.text).join(" ")};
    updateWordSelection(sheet);
    paintReaderSelection();
  };
  selectTo(anchor);
  const pointer = event.pointerId;
  sheet.setPointerCapture(pointer);
  const move = current => {
    if (current.pointerId !== pointer) return;
    const focus = nearestWordIndex(words, current, sheet, 60);
    if (focus >= 0) selectTo(focus);
  };
  const finish = current => {
    if (current.pointerId !== pointer) return;
    if (current.type === "pointerup") move(current);
    sheet.removeEventListener("pointermove", move);
    sheet.removeEventListener("pointerup", finish);
    sheet.removeEventListener("pointercancel", finish);
    sheet.removeEventListener("lostpointercapture", finish);
    if (current.type === "pointerup" && state.wordSelection?.page === page) translateReaderSelection(state.wordSelection);
    else if (current.type !== "pointerup" && state.wordSelection?.page === page) clearWordSelection();
  };
  sheet.addEventListener("pointermove", move);
  sheet.addEventListener("pointerup", finish);
  sheet.addEventListener("pointercancel", finish);
  sheet.addEventListener("lostpointercapture", finish);
});

async function quoteInRect(file, page, rect) {
  try {
    const {words} = await api(`${fileAPI(file.id)}/pages/${page}/words`);
    return (words || []).filter(word => {
      const box = rectCoords(word.rect);
      return box && (box[0] + box[2]) / 2 >= rect[0] && (box[0] + box[2]) / 2 <= rect[2] && (box[1] + box[3]) / 2 >= rect[1] && (box[1] + box[3]) / 2 <= rect[3];
    }).map(word => word.text).join(" ");
  } catch { return ""; }
}

document.addEventListener("pointerdown", event => {
  const sheet = event.target.closest(".reader-sheet.marking");
  if (!sheet || event.button !== 0 || !sheet.querySelector("img")?.naturalWidth) return;
  event.preventDefault();
  focusReaderSheet(sheet);
  const begin = relativePoint(event, sheet);
  const box = document.createElement("span");
  box.className = "overlay mark-box";
  sheet.append(box);
  const pointer = event.pointerId;
  sheet.setPointerCapture(pointer);
  const move = current => {
    if (current.pointerId !== pointer) return;
    box.style.cssText = rectStyle(selectionRect(begin, relativePoint(current, sheet)));
  };
  const end = async current => {
    if (current.pointerId !== pointer) return;
    sheet.removeEventListener("pointermove", move);
    sheet.removeEventListener("pointerup", end);
    sheet.removeEventListener("pointercancel", end);
    sheet.removeEventListener("lostpointercapture", end);
    box.remove();
    if (current.type !== "pointerup") return;
    const rect = selectionRect(begin, relativePoint(current, sheet));
    if (rect[2] - rect[0] < .005 || rect[3] - rect[1] < .005) return;
    const file = currentPdf();
    const page = Number(sheet.dataset.page);
    const ticket = routeTicket;
    const quote = await quoteInRect(file, page, rect);
    if (ticket === routeTicket && currentPdf()?.id === file.id) issueModal(null, [rect], quote, {file, page});
  };
  sheet.addEventListener("pointermove", move);
  sheet.addEventListener("pointerup", end);
  sheet.addEventListener("pointercancel", end);
  sheet.addEventListener("lostpointercapture", end);
});

document.querySelector("#import-top").addEventListener("click", () => importModal());
document.querySelector(".skip-link").addEventListener("click", event => {
  event.preventDefault();
  main.focus();
});
window.addEventListener("pywebviewready", paintNativeWorkspacePickers);
window.addEventListener("pywebviewready", paintUpdates);
document.addEventListener("visibilitychange", () => {
  if (!document.hidden) {
    refreshWorkspace();
    refreshUpdateStatus();
  }
});

async function initialize() {
  applyAppearance();
  systemAppearance?.addEventListener("change", applyAppearance);
  refreshWorkspace();
  refreshUpdateStatus();
  try {
    state.preferences = readPreferences(await api("/api/preferences", {signal: AbortSignal.timeout?.(3_000)}));
  } catch {
    state.preferencesError = "暂时无法读取使用偏好，已采用默认设置。";
  }
  if (!location.hash && state.preferences.landing !== "overview") {
    history.replaceState(history.state, "", `#${state.preferences.landing}`);
  }
  state.zoom = state.preferences.pdf_zoom;
  applyAppearance();
  paintWorkspaceStatusBar();
  window.addEventListener("hashchange", route);
  route();
}

initialize();
