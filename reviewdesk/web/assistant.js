"use strict";

function findingTools(key, revised) {
  return `<button type="button" class="text-button" data-action="ask-review" data-key="${html(key)}">追问与改写</button>
    <button type="button" class="text-button" data-action="diagnostics" data-key="${html(key)}">反馈问题</button>
    ${revised ? '<span class="status">已改写</span>' : ""}`;
}

function focusFor(control) {
  const reader = state.tab === "pdf";
  const id = reader ? state.readerData?.artifactId : state.artifact?.id;
  const data = reader ? state.readerData : activeReviewSession()?.data;
  const key = control.dataset.key;
  const issue = key ? [...(data?.issues || []), ...(data?.excluded || [])].find(row => row.key === key) : null;
  if (key && !issue) throw new Error("意见版本已变更，请重新打开。");
  const artifact = state.manuscript.artifacts.find(row => row.id === id);
  return {artifact, issue};
}

async function askReview(control) {
  const ticket = routeTicket;
  const {artifact, issue} = focusFor(control);
  const file = state.tab === "pdf" ? currentPdf() : (files().find(f => f.id === artifact?.file_id) || latestMainFile(files()) || currentPdf());
  if (!file) throw new Error("请先选择稿件文件。");
  const editor = control.dataset.editor ? document.querySelector("#report-markdown") : null;
  const start = editor?.selectionStart, end = editor?.selectionEnd;
  const selection = editor?.value.slice(start, end) || "";
  if (editor && !selection.trim()) throw new Error("请在编辑框中先选中要改写的文字。");
  if (selection.length > 3500) throw new Error("请每次选择不超过 3500 字。");
  const config = await api("/api/settings");
  if (ticket !== routeTicket) return;
  const original = issue?.comment_zh || issue?.comment || selection;
  const history = [];
  modal("审稿助手", `<form id="review-chat">
    <div class="chat-scope"><strong>${issue ? "本条意见" : selection ? "选中草稿" : "当前文件"}</strong>
      <span>${html(file.name)}${issue?.page ? " · 第 "+Number(issue.page)+" 页" : ""}</span>
      ${original ? `<p>${html(original)}</p>` : ""}</div>
    <div class="chat-log" aria-live="polite"></div>
    <div class="chat-change" hidden></div>
    <div class="actions spaced">
      <button class="text-button" type="button" data-prompt="后文是否已回答这个问题？请引用原文，若部分回答，仅改写尚未解决的部分。">复核后文</button>
      <button class="text-button" type="button" data-prompt="请找出最有力的反证，核对样本和测试条件，区分事实与推断。">寻找反证</button>
      <button class="text-button" type="button" data-prompt="请在不改变科研含义的前提下精简这条意见，给出中英双语改写。">双语改写</button></div>
    <label class="form-field spaced">提问或说明修改要求<textarea name="question" required maxlength="1800" rows="3" placeholder="例如，第 8 页已经给出的条件，是否足以回应这条意见？"></textarea></label>
    <div class="actions"><select name="engine" aria-label="本次对话模型"><option value="configured">${html(config.model)} · 设置中的模型</option>${config.provider==="codex" ? "" : '<option value="codex">Codex CLI</option>'}</select>
    <button type="submit" class="button primary">发送</button><span role="status" class="hint chat-state"></span></div>
    <label class="check spaced"><input type="checkbox" name="permission" required><span id="chat-consent"></span></label>
    <p class="hint">每轮通读当前文件可提取的文字。可指定页码。关闭窗口后清空本次对话，模型服务仍按其自身规则处理数据。</p>
    <p role="alert" class="notice error" data-form-error hidden></p>
  </form>`);
  const form = dialog.querySelector("#review-chat"), els = form.elements;
  dialog.addEventListener("close", () => {
    history.length=0;
    if (!dialog.open && form.isConnected) dialog.replaceChildren();
  }, {once:true});
  const log = form.querySelector(".chat-log"), change = form.querySelector(".chat-change");
  const status = form.querySelector(".chat-state");
  const valid = () => ticket === routeTicket && form.isConnected && dialog.open;
  const remote = () => els.engine.value === "codex" || config.is_remote;
  const consent = () => {
    els.permission.checked = false;
    form.querySelector("#chat-consent").textContent = "已确认期刊允许使用此模型，同意本次会话将问题、最近三轮对话、当前意见或选段及论文全部可提取文字（长稿分多次调用）交给" +
      (remote() ? "远程服务 " : "本机模型 ") + (els.engine.value==="codex" ? "Codex CLI" : config.model+" ("+config.base_url+")")+"。";
  };
  consent();
  els.engine.onchange = () => {
    consent(); history.length=0; log.replaceChildren(); change.hidden=true;
  };
  for (const button of form.querySelectorAll("[data-prompt]")) button.onclick = () => {
    els.question.value=button.dataset.prompt; els.question.focus();
  };
  function revision(result) {
    change.hidden=true;
    if (!(issue || editor) || !(result.revision_zh && result.revision_en)) return;
    change.innerHTML = `<h3>建议稿 · 可编辑</h3>${textRow("中文","zh",result.revision_zh,true,'maxlength="1600"')}${textRow("English","en",result.revision_en,true,'maxlength="1600"')}
      <p class="hint">${editor ? "只替换选中内容，保存修订前不会写入。" : "只更新该版本候选，原始批注、已生成的草稿和定稿保持不变。请重新组合生成新草稿。"}</p>
      <div class="actions">${editor ? '<button type="button" class="button" data-apply="zh">替换为中文</button><button type="button" class="button" data-apply="en">替换为英文</button>' : '<button type="button" class="button" data-apply="both">确认更新这条候选</button>'}</div>`;
    change.hidden=false;
    for (const btn of change.querySelectorAll("[data-apply]")) btn.onclick = async () => {
      if (!valid() || els.engine.disabled) return;
      btn.disabled=true;
      try {
        if (editor) {
          if (!editor.isConnected || editor.value.slice(start,end)!==selection) throw new Error("草稿已变化，请重新选中原文。");
          const replacement=els[btn.dataset.apply].value.trim();
          if (!replacement) throw new Error("替换文字不能为空。");
          editor.setRangeText(replacement,start,end,"select");
          editor.dispatchEvent(new Event("input",{bubbles:true}));
          dialog.close(); editor.focus(); return;
        }
        const data=await api(artifactAPI(artifact.id)+"/revise-candidate",{method:"POST",body:{
          key:issue.key, previous_zh:issue.comment_zh||"", previous_en:issue.comment_en||"", zh:els.zh.value,en:els.en.value}});
        if (!valid()) return;
        setReviewSession(artifact.id,data);
        if (state.tab==="pdf") {
          const changed=[...data.issues,...data.excluded].find(i=>i.key===issue.key);
          Object.assign(issue,{comment_zh:changed.comment_zh,comment_en:changed.comment_en,revised:true});
          refreshReaderIssues(readerView());
        } else {
          const card=control.closest(".review-candidate");
          const changed=candidateRows(activeReviewSession()).find(i=>i.key===issue.key);
          if (card && changed) card.outerHTML=candidateCard(changed,activeReviewSession());
          else renderPane();
        }
        dialog.close(); toastMessage("已更新候选，可重新组合生成草稿。");
      } catch(e) { status.textContent=e.message; } finally {btn.disabled=false;}
    };
  }
  form.addEventListener("submit",event=>handleForm(event,async()=>{
    const question=els.question.value.trim();
    if (!question) throw new Error("请输入问题。");
    const engine=els.engine.value;
    els.engine.disabled=true; els.question.readOnly=true;
    status.textContent="正在对照原文…";
    try {
      const result=await api(fileAPI(file.id)+"/discuss",{method:"POST",body:{
        engine,question,selection,reading:"full",history:history.slice(-6),artifact_id:issue?artifact.id:"",key:issue?.key||"",
        target:engine==="codex"?config.codex_target:config.selection_target,allow_ai:els.permission.checked,allow_remote:remote() && els.permission.checked}});
      if (!valid()) return;
      history.push({role:"user",text:question},{role:"assistant",text:[result.answer,result.revision_zh,result.revision_en].filter(Boolean).join("\n").slice(0,4500)});
      const turn=document.createElement("section");
      turn.innerHTML=`<strong>你</strong><p>${html(question)}</p><strong>审稿助手</strong><p>${html(result.answer)}</p>
        ${result.citations.map(c=>`<blockquote>第 ${Number(c.page)} 页　${html(c.quote)}</blockquote>`).join("") || '<p class="review-warning">未匹配到原文引句，回答需人工核实。</p>'}
        <small class="muted">${html(result.article_label)} · 通读 ${result.pages.length}/${Number(result.total_pages)} 页文字 · ${Number(result.blocks)} 段${result.entire?"":" · 部分文字缺失或截断"}</small>`;
      log.append(turn); log.scrollTop=log.scrollHeight;
      els.question.value=""; revision(result);
      log.scrollIntoView({block:"nearest"});
    } finally {els.engine.disabled=false; els.question.readOnly=false; status.textContent="";}
  }));
  els.question.focus();
}

function openDiagnostics(control) {
  const {artifact,issue}=focusFor(control);
  const jobs=state.manuscript.jobs||[];
  const specific=issue && artifact?.job_id;
  const jobId=specific || control.dataset.id || jobs.find(j=>j.file_id===artifact?.file_id)?.id;
  if (!jobId) throw new Error("没有关联的运行记录。");
  const categories={context:"后文已解释，仍被质疑",extraction:"正文、图表或公式读取",translation:"翻译",location:"原文定位",model:"模型连接或任务失败",selection:"筛选或排序",other:"其他"};
  modal("运行报告与问题反馈",`<p>报告在本机生成。只包含问题分类、运行状态和分段统计，不附带 PDF、原文、意见、对话、文件名、时间、标识符、服务地址、密钥或原始日志。</p>
    ${issue && !specific ? '<p class="review-warning">当前为派生草稿。请选择原始任务，此处仅导出该任务的统计。</p>' : ""}
    <div class="form-grid spaced"><label class="form-field">运行记录<select id="diag-job">${jobs.map((j,i)=>option(j.id,`第 ${i+1} 条 · ${modeNames[j.mode]||"任务"} · ${formatDateTime(j.created_at,true)}`,jobId)).join("")}</select></label>
    <label class="form-field">反馈类型<select id="diag-kind">${options(categories,issue?"context":"other")}</select></label></div>
    <div class="form-grid" id="diag-extra">
      <label class="form-field">你在哪找到解释<select id="diag-where">${options({unknown:"未指定",same:"同页下文",later:"后续正文",appendix:"附录",supplement:"补充材料",earlier:"前文"},"unknown")}</select></label>
      <label class="form-field">你认为原文<select id="diag-result">${options({unknown:"未判断",answered:"已经完整回答",partial:"只回答了一部分",open:"仍需追问"},"unknown")}</select></label>
    </div>
    <p class="hint">以下是完整导出内容。记录下拉框的日期仅用于本机选择。请核对期刊保密要求，确认可以分享后再发送。不要附加原稿、邀请邮件或含稿件内容的截图。</p>
    <pre class="diag-preview" aria-live="polite"></pre>
    <div class="actions"><a id="diag-save" class="button primary" hidden>下载报告</a><button type="button" class="button" id="diag-copy" disabled>复制报告</button>
    <button type="button" class="text-button" data-action="dialog-close">关闭</button></div>
    <p class="hint diag-note">不会自动上传。可将允许分享的报告交给维护者，必要时附自编的虚构示例。</p>`);
  const job=dialog.querySelector("#diag-job"), kind=dialog.querySelector("#diag-kind"), pre=dialog.querySelector("pre");
  const save=dialog.querySelector("#diag-save"), copy=dialog.querySelector("#diag-copy");
  let seq=0;
  async function preview(){
    const serial=++seq;
    save.hidden=true;copy.disabled=true;pre.textContent="正在生成…";
    const context=kind.value==="context";
    dialog.querySelector("#diag-extra").hidden=!context;
    copy.textContent="复制报告";
    const url="/api/jobs/"+encodeURIComponent(job.value)+"/diagnostics?"+new URLSearchParams({category:kind.value,key:job.value===specific?issue.key:"",
      where:context?dialog.querySelector("#diag-where").value:"unknown",expected:context?dialog.querySelector("#diag-result").value:"unknown"});
    try{
      const data=await api(url);
      if(serial!==seq)return;
      pre.textContent=JSON.stringify(data,null,2);
      save.href=url+"&download=true";save.hidden=false;copy.disabled=false;
    } catch(e){if(serial===seq)pre.textContent=e.message;}
  }
  job.onchange=kind.onchange=dialog.querySelector("#diag-where").onchange=dialog.querySelector("#diag-result").onchange=preview;
  copy.onclick=async()=>{
    try {await navigator.clipboard.writeText(pre.textContent);copy.textContent="已复制";}
    catch {copy.textContent="请手动选择复制";}
  };
  void preview();
}
