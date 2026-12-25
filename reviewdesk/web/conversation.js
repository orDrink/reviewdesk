"use strict";

// A single, memory-only conversation pinned to one document and review version.
const paperChat = (() => {
  let active = null, generation = 0;
  function visible(open) {
    document.body.classList.toggle("chat-open", open);
    document.querySelector("#paper-chat").hidden = !open;
    const toggle = document.querySelector("#chat-resume");
    toggle.hidden = !active || open;
    if (open) active.form.elements.prompt.focus({preventScroll:true});
  }
  function clear() {
    generation++;
    active?.request?.abort();
    active = null;
    visible(false);
    document.querySelector("#paper-chat").replaceChildren();
  }
  function sync() {
    if (!active) return;
    if (state.route!=="manuscript" || state.manuscript?.id!==active.mid ||
        (state.tab==="pdf" && state.fileId!==active.file.id)) clear();
  }
  function jump(page) {
    const file=active.file;
    if (file.kind!=="pdf") return textModal(file,page);
    if (innerWidth < 960) visible(false);
    if (state.tab==="pdf" && state.fileId===file.id) {
      setPage(page);
      document.querySelector("#reader-scroll")?.scrollIntoView({block:"nearest"});
    } else {
      state.fileId=file.id;
      state.pdfExplicit=true;
      state.page=page;
      state.annotationId="";
      state.evidenceTarget=null;
      state.pendingIssue="";
      location.hash=manuscriptURL(active.mid,"pdf");
    }
  }
  function appendAnswer(log, result) {
    const turn=document.createElement("article");
    turn.className="pc-answer";
    const citations=result.citations.map(c=>`<details><summary>原文 · 第 ${Number(c.page)} 页</summary><blockquote>${html(c.quote)}</blockquote></details>
      <button type="button" class="text-button" data-cite="${Number(c.page)}">查看第 ${Number(c.page)} 页 ↗</button>`).join("");
    const riskPages=[...new Set(Object.values(result.risks||{}).filter(Array.isArray).flat().filter(Number.isInteger))].sort((a,b)=>a-b);
    const warning=riskPages.length?"请核对原页文字、图表或公式，涉及第 "+riskPages.slice(0,8).join("、")+(riskPages.length>8?" 等":"")+" 页。":"";
    turn.innerHTML=`<strong>审稿助手</strong><p>${html(result.answer)}</p>
      ${[result.revision_zh,result.revision_en].filter(Boolean).map(t=>`<p>${html(t)}</p>`).join("")}
      <div class="pc-citations">${citations || "未匹配到原句，请人工核实。"}</div>
      <div class="pc-row"><small>${html(result.article_label||"")+" · "+(result.reading==="focused"?"快速检索":result.blocks>1?"全文分段通读 · "+Number(result.blocks)+" 段":"全文直读")+" · "+result.pages.length+"/"+Number(result.total_pages)+(result.reading==="focused"?" 页涉及片段":" 页有文字")}</small>
      <button type="button" class="text-button" data-copy>复制回答</button></div>
      <small class="pc-warning">${result.reading==="full"&&!result.entire?"有缺页、截断或识别失败，仅依据已提取文字。":""}${warning}</small>`;
    for (const b of turn.querySelectorAll("[data-cite]")) b.onclick=()=>jump(Number(b.dataset.cite));
    turn.querySelector("[data-copy]").onclick=async e=>{
      const b=e.currentTarget;
      try {await navigator.clipboard.writeText([...turn.querySelectorAll("p")].map(p=>p.textContent).join("\n\n"));b.textContent="已复制";}
      catch {b.textContent="请选中文字复制";}
    };
    log.append(turn);
    log.scrollTop=Math.min(turn.offsetTop-log.offsetTop,log.scrollHeight);
  }
  async function open(control) {
    if (control.id==="chat-resume" && active) return visible(true);
    const mid=state.manuscript.id, ticket=++generation;
    const current=state.tab==="report" || state.tab==="translation" ? state.artifact?.file_id : state.fileId;
    const choices=files().filter(f=>["pdf","document"].includes(f.kind) && f.page_count);
    const file=choices.find(f=>f.id===current)||latestMainFile(choices)||choices[0];
    if (!file) throw new Error("请先导入带正文的 PDF 或文档。");
    const versions=state.manuscript.artifacts.filter(a=>a.file_id===file.id && a.kind==="review");
    const preferred=state.tab==="report" ? state.artifactId : state.readerReview;
    const version=versions.find(a=>a.id===preferred)||versions[0];
    if (active?.file.id===file.id && active.mid===mid && active.version===version?.id) return visible(true);
    const config=await api("/api/settings");
    if (generation!==ticket || state.manuscript?.id!==mid || state.route!=="manuscript") return;
    clear();
    const panel=document.querySelector("#paper-chat");
    panel.innerHTML=`<header class="pc-row"><h2>${icon("message",19)} 论文对话</h2><div class="actions">
        <button type="button" class="text-button" data-reset>清空</button>
        <button type="button" class="text-button" data-fold>收起 ›</button></div></header>
      <form id="pc-form">
        <div class="pc-source"><div class="pc-file" title="${html(file.name)}">${html(file.name)}</div>
          <div class="pc-options"><select name="reading" aria-label="阅读范围"><option value="full">全文通读</option><option value="focused">快速检索</option></select><select name="article_type" aria-label="稿件类型"><option value="auto">自动识别类型</option><option value="research">原创研究</option><option value="review">叙述性综述</option><option value="systematic">系统综述 / Meta</option></select></div>
          <div class="pc-tabs"><button type="button" data-scope="paper" aria-pressed="true">论文原文</button>
          <button type="button" data-scope="review" aria-pressed="false">审稿意见</button></div>
          <div id="pc-findings" hidden></div>
        </div>
        <div class="pc-log" aria-live="polite" role="log"></div>
        <div class="pc-compose">
          <div class="pc-row"><select name="engine" aria-label="对话模型"><option value="configured">${html(config.model)}</option>${config.provider==="codex"?"":'<option value="codex">Codex CLI</option>'}</select>
          <small class="pc-status" role="status"></small></div>
          <label class="pc-auth"><input type="checkbox" name="permission" required><span></span></label>
          <textarea name="prompt" aria-label="向论文提问" maxlength="1800" required rows="3" placeholder="输入问题，可指定第 8 页或意见编号…"></textarea>
          <div role="alert" data-form-error class="notice error" hidden></div>
          <div class="pc-row"><small>Ctrl + Enter 发送 · 退出稿件后清空</small><button type="submit" class="button primary">发送</button></div>
        </div>
      </form>`;
    const form=panel.querySelector("form"), els=form.elements, log=form.querySelector(".pc-log");
    const ctx=active={mid,file,version:version?.id,form,scope:"paper",history:[],keys:[],request:null};
    const reviewBox=form.querySelector("#pc-findings"), status=form.querySelector(".pc-status");
    const remote=()=>els.engine.value==="codex"||config.is_remote;
    const submit=form.querySelector("[type=submit]");
    const modes=[...form.querySelectorAll("[data-scope]")];
    function permission() {
      els.permission.checked=false;
      const provider=els.engine.value==="codex"?"Codex CLI":config.model;
      const line=form.querySelector(".pc-auth span");
      line.textContent=`已确认允许将${els.reading.value==="full"?"全文可提取文字（长稿分多次调用）":"相关原文片段"}、问题、最近三轮对话${ctx.scope==="review"?"和所选 AI 意见":""}交给${remote()?"远程服务":"本机模型"} ${provider}。`;
      line.title=els.engine.value==="codex"?"Codex CLI":config.base_url;
    }
    function welcome() {
      const review=ctx.scope==="review";
      const prompts=review?["哪些意见最影响结论？请按编号排序。","哪些问题后文已经回答？请列出页码。","找出重复或证据不足的意见。"]:
        ["选题前沿性如何？与已有工作相比，真正的新意在哪里？",
         ["review","systematic"].includes(els.article_type.value)?"这篇综述是否解释了不同文献的分歧？":"核心论点有何证据和反例？",
         "哪些结论需要收窄适用范围？请标出原文。"];
      log.innerHTML=`<div class="pc-welcome"><h3>${review?"一起核对审稿意见":"从哪里开始读？"}</h3>
        <p>${review?"把候选意见与论文原文对照，核查事实和优先级。":"按所选范围阅读论文文字，点击引文可回原页。对话不联网查新。"}</p>
        ${prompts.map(t=>`<button type="button">${html(t)}</button>`).join("")}</div>`;
      for(const b of log.querySelectorAll("button")) b.onclick=()=>{els.prompt.value=b.textContent;els.prompt.focus();};
    }
    function reset(){
      ctx.history=[]; els.prompt.value=""; form.querySelector("[data-form-error]").hidden=true;
      permission(); welcome();
    }
    panel.querySelector("[data-fold]").onclick=()=>visible(false);
    panel.querySelector("[data-reset]").onclick=()=>{if(!ctx.history.length||confirm("清空当前对话和授权？")) reset();};
    async function setScope(scope) {
      if(ctx.scope===scope) return;
      if(ctx.history.length && !confirm("切换范围将清空当前对话和授权，继续吗？"))return;
      ctx.scope=scope;ctx.keys=[];reset();
      for(const b of modes)b.setAttribute("aria-pressed",String(b.dataset.scope===scope));
      reviewBox.hidden=scope==="paper";
      submit.disabled=scope==="review";
      if(scope==="paper")return;
      if(!version){reviewBox.textContent="该文件还没有 AI 审稿意见。请先运行审稿，或切回论文原文。";return;}
      reviewBox.textContent="读取意见…";
      try {
        const data=await api(artifactAPI(version.id)+"/candidates");
        if(ctx!==active||ctx.scope!=="review")return;
        const rows=[...data.issues,...data.excluded].filter(i=>i.source==="ai");
        if(!rows.length){reviewBox.textContent="该版本没有 AI 意见。";return;}
        let defaults=rows.filter(i=>data.selected.includes(i.key));
        if(!defaults.length)defaults=rows;
        reviewBox.innerHTML=`<details><summary></summary><div class="pc-list">
          <button type="button" class="text-button" data-none>取消全选</button> · <button type="button" class="text-button" data-all>全选前 32 条</button>
          ${rows.map(i=>`<label><input type="checkbox" value="${html(i.key)}" ${defaults.slice(0,32).includes(i)?"checked":""}><span>#${Number(i.key.split(":")[1])+1}　${html(i.comment_zh||i.comment)}${i.contradicted?"（存在反证）":""}</span></label>`).join("")}
          </div></details>`;
        const boxes=[...reviewBox.querySelectorAll("input")];
        function update() {
          ctx.keys=boxes.filter(b=>b.checked).map(b=>b.value);
          submit.disabled=!ctx.keys.length;
          reviewBox.querySelector("summary").textContent=`${formatDateTime(version.created_at)} · 已选 ${ctx.keys.length} / ${rows.length} 条`;
          for(const b of boxes)b.disabled=!b.checked && ctx.keys.length>=32;
          reset();
        }
        reviewBox.querySelector("[data-none]").onclick=()=>{boxes.forEach(b=>b.checked=false);update();};
        reviewBox.querySelector("[data-all]").onclick=()=>{boxes.forEach((b,i)=>b.checked=i<32);update();};
        for(const b of boxes)b.onchange=update;
        update();
      } catch(e) {reviewBox.textContent=e.message;}
    }
    for(const b of modes)b.onclick=()=>setScope(b.dataset.scope);
    els.engine.onchange=els.article_type.onchange=els.reading.onchange=reset;
    els.prompt.onkeydown=e=>{if(e.key==="Enter" && (e.ctrlKey||e.metaKey) && !e.isComposing && !submit.disabled){e.preventDefault();form.requestSubmit(submit);}};
    form.onsubmit=e=>handleForm(e,async()=>{
      const question=els.prompt.value.trim(),engine=els.engine.value;
      if(!question) throw new Error("请输入问题。");
      if(ctx.scope==="review"&&!ctx.keys.length)throw new Error("请先选择意见。");
      const request=ctx.request=new AbortController();
      reviewBox.inert=true;
      const controls=[els.reading,els.article_type,els.engine,els.permission,els.prompt,panel.querySelector("[data-reset]"),...modes];
      controls.forEach(b=>b.disabled=true);
      status.textContent=els.reading.value==="full"?"正在通读，长稿将分段核对…":"正在检索原文…";
      const bubble=document.createElement("p");
      bubble.className="pc-user";bubble.textContent=question;
      log.querySelector(".pc-welcome")?.remove();log.append(bubble);log.scrollTop=log.scrollHeight;
      try {
        const result=await api(fileAPI(file.id)+"/discuss",{method:"POST",signal:request.signal,body:{
          engine,question,reading:els.reading.value,article_type:els.article_type.value,history:ctx.history.slice(-6),artifact_id:ctx.keys.length?version.id:"",review_keys:ctx.keys,
          target:engine==="codex"?config.codex_target:config.selection_target,allow_ai:els.permission.checked,allow_remote:remote()&&els.permission.checked}});
        if(active!==ctx)return;
        ctx.history.push({role:"user",text:question},{role:"assistant",text:[result.answer,result.revision_zh,result.revision_en].filter(Boolean).join("\n").slice(0,4500)});
        appendAnswer(log,result);els.prompt.value="";
      } catch(e) {bubble.remove();if(!request.signal.aborted)throw e;}
      finally {
        controls.forEach(b=>b.disabled=false);reviewBox.inert=false;status.textContent="";ctx.request=null;
      }
    });
    reset(); visible(true);
  }
  return {open,clear,sync};
})();

