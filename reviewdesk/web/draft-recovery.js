"use strict";

// Uncommitted review text lives in the selected workspace, never in browser storage.
// Each page owns one replaceable checkpoint per edited version.
const reportRecovery = (() => {
  const session = Array.from(crypto.getRandomValues(new Uint8Array(16)), n => n.toString(16).padStart(2, "0")).join("");
  const edits = new Map();

  function status(id) {
    const edit = edits.get(id);
    if (edit?.saving) return "正在保存修订…";
    if (!state.drafts.has(id)) return "当前版本已保存";
    if (edit?.error) return "本机暂存失败，请立即按 Ctrl+S 保存修订。";
    if (edit?.conflict) return "其他窗口已更新正文。请另存为新版本，以保留两份修订。";
    if (edit?.stored) return "已在本机暂存，按 Ctrl+S 保存后可导出。";
    return "等待本机暂存…";
  }

  function paint(id) {
    const form = document.querySelector("#report-form");
    if (form?.dataset.artifactId !== id) return;
    const label = form.querySelector("#report-draft-status");
    const message = status(id);
    if (label.textContent !== message) label.textContent = message;
    label.dataset.dirty = String(state.drafts.has(id));
    label.classList.toggle("error", Boolean(edits.get(id)?.error));
  }

  function checkpoint(id) {
    const edit = edits.get(id);
    if (!edit || edit.saving || edit.stored || edit.writing) return;
    clearTimeout(edit.timer);
    const revision = edit.revision;
    const body = {session_id: session, markdown: state.drafts.get(id) ?? null};
    edit.writing = api(`${artifactAPI(id)}/recovery`, {method: "PUT", body}).then(() => {
      if (revision !== edit.revision) return;
      edit.stored = true;
      edit.error = false;
      if (!edit.saving && body.markdown === null) edits.delete(id);
    }).catch(() => {
      edit.error = true;
      if (revision === edit.revision && !edit.saving) toastMessage("暂存失败，请保存修订后再关闭审稿台。", true);
    }).finally(() => {
      edit.writing = null;
      if (revision !== edit.revision && !edit.saving) schedule(id, edit);
      paint(id);
    });
  }

  function schedule(id, edit) {
    clearTimeout(edit.timer);
    edit.timer = setTimeout(() => checkpoint(id), 700);
  }

  function track(id, text, base) {
    // The baseline belongs to the first edit, even if the user leaves and reopens this paper.
    const edit = edits.get(id) || {base, revision: 0};
    edit.text = text;
    edit.revision++;
    edit.stored = false;
    edits.set(id, edit);
    if (!edit.saving) schedule(id, edit);
    paint(id);
  }

  async function openCopy(copy) {
    state.artifactId = copy.id;
    state.artifact = copy;
    openReportEditors.add(copy.id);
    await refreshDetail();
    if (state.artifact?.id === copy.id) {
      const area = document.querySelector("#report-markdown");
      area?.scrollIntoView({block: "center"});
      area?.focus({preventScroll: true});
    }
  }

  async function save(form, asCopy) {
    const id = form.dataset.artifactId;
    const markdown = form.elements.markdown.value;
    if (!markdown.trim()) throw new Error("请填写审稿意见。");
    if (id !== state.artifact?.id || id !== state.artifactId) throw new Error("正在切换版本，请稍后再试。");
    const edit = edits.get(id) || {base: state.artifact.data?.markdown ?? "", revision: 0, text: markdown};
    if (edit.saving) return;
    edits.set(id, edit);
    edit.saving = true;
    clearTimeout(edit.timer);
    paint(id);
    const ticket = routeTicket;
    let saved;
    try {
      // Serialize any in-flight checkpoint before consuming this window's copy in the transaction.
      await edit.writing;
      saved = await api(artifactAPI(id), {method: "PATCH", body: {
        markdown, expected_markdown: edit.base, recovery_session: session, as_copy: asCopy,
      }});
    } catch (error) {
      edit.conflict = error.status === 409 && error.message.includes("未覆盖");
      throw error;
    } finally {
      edit.saving = false;
      if (!saved) {
        if (!state.drafts.has(id)) edits.delete(id);
        else checkpoint(id);
        paint(id);
      }
    }

    const continued = edit.text !== markdown;
    const active = ticket === routeTicket && state.artifactId === id && state.artifact?.id === id;
    if (!asCopy && state.artifact?.id === id) state.artifact = saved;
    edits.delete(id);
    const base = asCopy ? edit.base : saved.data.markdown;
    setReportDraft(id, continued ? edit.text : base, base, true);
    if (continued) {
      toastMessage(asCopy ? "已另存为新版本。后续改动仍在原编辑框中。" : "已保存提交时的修订，后续改动仍待保存。");
    } else if (asCopy) {
      if (active) await openCopy(saved);
      toastMessage("已另存为新版本，原版本保留。");
    } else toastMessage("审稿意见已保存。");
  }

  function copies(versions) {
    return versions.flatMap(v => v.recoveries || []).filter(r => r.session_id !== session)
      .sort((a,b) => b.updated_at.localeCompare(a.updated_at));
  }

  function notice(versions) {
    const count = copies(versions).length;
    return count ? `<div class="recovery-notice"><span>此稿件有 ${count} 份本机暂存，尚未写入已保存的版本。</span>${button("查看暂存", "report-recover", "clock")}</div>` : "";
  }

  async function show() {
    const ticket = routeTicket;
    const paper = await api(manuscriptAPI());
    if (ticket !== routeTicket) return;
    const entries = copies(paper.artifacts);
    if (!entries.length) {
      await refreshDetail();
      toastMessage("暂存已由其他窗口处理。");
      return;
    }
    modal("恢复审稿意见", `<form id="recovery-form">
      <label class="form-field">本机暂存<select name="copy">${entries.map((r,i) =>
        option(r.token, `${i+1} · ${formatDateTime(r.updated_at, true)} · ${r.chars} 字符`, entries[0].token)).join("")}</select></label>
      <p class="hint spaced">恢复后将创建独立版本，原版本及其他窗口的修订均保留。</p>
      <div class="recovery-comparison">
        <div><strong>对应版本已保存的正文</strong><pre data-saved></pre></div>
        <div><strong>本机暂存</strong><pre data-copy></pre></div>
      </div>
      <p class="notice error" role="alert" data-form-error hidden></p>
      <div class="actions spaced"><button type="submit" class="button primary" disabled>恢复为新版本</button>
        <button type="button" class="button" data-discard disabled>清除这份暂存</button></div>
      <label class="check spaced" hidden data-confirm><input type="checkbox" name="confirm">确认永久清除这份暂存，包括在其他窗口中建立的副本。</label>
    </form>`);
    const form = dialog.querySelector("#recovery-form");
    const select = form.elements.copy;
    const restore = form.querySelector('[type="submit"]');
    const discard = form.querySelector("[data-discard]");
    const error = form.querySelector("[data-form-error]");
    const confirm = form.querySelector("[data-confirm]");
    const savedBox = form.querySelector("[data-saved]");
    const copyBox = form.querySelector("[data-copy]");
    let chosen;
    const active = () => form.isConnected && dialog.open && routeTicket === ticket;
    async function preview() {
      const item = entries.find(r => r.token === select.value);
      chosen = null;
      confirm.hidden = error.hidden = true;
      form.elements.confirm.checked = false;
      discard.disabled = restore.disabled = true;
      savedBox.textContent = "读取中…";
      copyBox.textContent = "";
      try {
        const result = await api(`${artifactAPI(item.artifact_id)}/recovery/${item.token}`);
        if (!active() || select.value !== item.token) return;
        savedBox.textContent = result.saved_markdown;
        copyBox.textContent = result.markdown || "（空白）";
        chosen = {...item, markdown: result.markdown};
        restore.disabled = !chosen.markdown.trim();
        discard.disabled = false;
      } catch (e) {
        if (!active() || select.value !== item.token) return;
        savedBox.textContent = "";
        error.hidden = false;
        error.textContent = e.message;
      }
    }
    async function apply(remove) {
      if (!active() || !chosen || chosen.token !== select.value || select.disabled) return;
      select.disabled = discard.disabled = restore.disabled = true;
      const path = artifactAPI(chosen.artifact_id);
      try {
        if (remove) {
          await api(`${path}/recovery/${chosen.token}`, {method: "DELETE"});
          if (!active()) return;
          dialog.close();
          await refreshDetail();
          toastMessage("已清除所选暂存。");
        } else {
          const body = {markdown: chosen.markdown, as_copy: true, recovery_token: chosen.token};
          const copy = await api(path, {method: "PATCH", body});
          if (!active()) return;
          dialog.close();
          await openCopy(copy);
          toastMessage("暂存已恢复为新版本。");
        }
      } catch (e) {
        if (!active()) return toastMessage(e.message, true);
        error.hidden = false;
        error.textContent = e.message;
        select.disabled = discard.disabled = false;
        restore.disabled = !chosen.markdown.trim();
      }
    }
    select.addEventListener("change", preview);
    discard.addEventListener("click", () => {
      if (form.elements.confirm.checked) return apply(true);
      confirm.hidden = false;
      form.elements.confirm.focus();
    });
    form.addEventListener("submit", e => { e.preventDefault(); if (!restore.disabled) apply(false); });
    await preview();
  }

  document.addEventListener("visibilitychange", () => {
    if (document.hidden) for (const id of edits.keys()) checkpoint(id);
  });
  return {status, track, paint, save, notice, show};
})();
