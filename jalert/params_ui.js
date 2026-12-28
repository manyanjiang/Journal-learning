/* Password-gated parameter research UI. Reviews stay in this browser. */
(function(){
const paramsIndex = JSON.parse(document.getElementById('paramsData').textContent || '{}')
const gate = JSON.parse(document.getElementById('paramsGate').textContent || '{}')
const dict = JSON.parse(document.getElementById('paramsDict').textContent || '{}')
const previewFlag = JSON.parse(document.getElementById('paramsPreview')?.textContent || 'false')
const preview = previewFlag === true || location.pathname.includes('/preview/')
const STORE = preview ? 'cepe-params-research-preview-v1' : 'cepe-params-research-v1'
const UNLOCK = preview ? 'cepe-params-unlock-preview-v1' : 'cepe-params-unlock-v1'
const byUrl = Object.fromEntries((paramsIndex.policies||[]).map(p=>[p.url,p]))
const fieldName = key => (dict.fields||[]).find(f=>f.key===key)?.name || key || ''
let research = {schema:1, annotations:{}, extras:[], gold:{}, datasets:[], mappings:[], history:[], lastImport:null}
let unlocked = sessionStorage.getItem(UNLOCK)==='1'
let sub = 'lib'
let libFilter = {q:'', status:'', topic:'', pkey:''}
let currentUrl = ''
let currentCid = ''
let blind = false
try{ research = {...research, ...(JSON.parse(localStorage.getItem(STORE)||'{}')||{})} }catch{}

function saveResearch(){
  try{ localStorage.setItem(STORE, JSON.stringify(research)); return true }
  catch{ alert('研究数据未能保存。请先导出备份，并检查浏览器存储是否可用。'); return false }
}
function hex(buf){ return [...new Uint8Array(buf)].map(b=>b.toString(16).padStart(2,'0')).join('') }
function bytes(hexText){ const out=new Uint8Array(hexText.length/2); for(let i=0;i<out.length;i++) out[i]=parseInt(hexText.slice(i*2,i*2+2),16); return out }
async function checkPassword(password){
  if(!gate.configured) return false
  const key = await crypto.subtle.importKey('raw', new TextEncoder().encode(password), 'PBKDF2', false, ['deriveBits'])
  const bits = await crypto.subtle.deriveBits({name:'PBKDF2', salt:bytes(gate.salt), iterations:gate.iterations||120000, hash:'SHA-256'}, key, 256)
  return hex(bits)===gate.hash
}
function policyOf(url){ return rows.find(r=>r.url===url) }
function itemOf(url){ return byUrl[url] || {candidates:[], historical:[], status:'', source_version:''} }
function annKey(url, cid, version){ return [url, version||itemOf(url).source_version||'', cid].join('|') }
function annotation(url, cid){ return research.annotations[annKey(url,cid)] || null }
function candidates(url){
  const item = itemOf(url)
  const extras = (research.extras||[]).filter(x=>x.url===url && x.source_version===item.source_version)
  return [...(item.candidates||[]), ...extras]
}
function pendingCount(url){
  return candidates(url).filter(c=>!annotation(url,c.candidate_id)).length
}
function badge(r){
  const n = candidates(r.url).length
  const p = pendingCount(r.url)
  return n ? `参数 ${n} · 待核 ${p}` : '提取参数'
}
function counts(){
  const list = paramsIndex.policies||[]
  return {
    today: list.filter(p=>p.status==='待审核'||p.status==='需复核').length,
    pending: list.reduce((n,p)=>n+pendingCount(p.url),0),
    quota: list.filter(p=>p.status==='待额度').length,
    source: list.filter(p=>p.status==='待补原文').length,
    error: list.filter(p=>p.status==='提取异常').length,
    idle: (typeof rows!=='undefined'?rows:[]).filter(r=>needsAnalysis(r)).length
  }
}
function hasBody(r){
  return !!String(r.body|| (r.paragraphs||[]).join('\n') || '').trim()
}
function needsAnalysis(r){
  const item=byUrl[r.url]
  if(!hasBody(r)) return false
  if(!item) return true
  if(item.missing_source || item.status==='待补原文') return false
  if(item.status==='需复核' || item.status==='未分析' || item.status==='待额度' || item.status==='提取异常') return true
  return item.coverage!=='full'
}
function app(){ return document.getElementById('paramsApp') }
function showBrowse(on){
  const browse=document.getElementById('policyBrowse') || document.querySelector('.wrap'); if(browse) browse.hidden = !on
  const reading=document.getElementById('reading'); if(reading && !on) reading.hidden = true
  app().hidden = on
  const tab=document.getElementById('paramsTab')
  if(tab){ tab.className = on ? '' : 'active'; tab.setAttribute('aria-pressed', on ? 'false' : 'true') }
  const readingTab=document.getElementById('readingTab')
  if(readingTab && !on){ readingTab.classList.remove('active'); readingTab.setAttribute('aria-pressed','false') }
  if(!on){
    ;['allArea','cn','intl'].forEach(id=>{
      const b=document.getElementById(id)
      if(b){ b.classList.remove('active'); b.setAttribute('aria-pressed','false') }
    })
  }
}
function showLock(){
  showBrowse(false)
  app().innerHTML = `<section class="gatebox"><h2>参数研究</h2><p>此模块仅供本人使用。请输入个人密码后继续。政策浏览不受影响。</p>
    ${gate.configured?'<label>密码 <input id="gatePass" type="password" autocomplete="current-password"></label><p><button class="saveBtn" id="gateBtn">进入</button></p><p class="hint" id="gateHint"></p>':'<p class="hint">尚未设置个人密码。请先在本机运行 <code>python -m jalert.params.gate</code>，再重新生成页面。</p>'}
    <p><button class="saveBtn" id="gateBack">返回政策列表</button></p></section>`
  const back=document.getElementById('gateBack'); if(back) back.onclick=()=>{ location.hash=''; showBrowse(true) }
  const btn=document.getElementById('gateBtn')
  if(btn) btn.onclick=async()=>{
    const ok=await checkPassword(document.getElementById('gatePass').value)
    if(!ok){ document.getElementById('gateHint').textContent='密码不正确'; return }
    sessionStorage.setItem(UNLOCK,'1'); unlocked=true; location.hash='#params'; renderParams()
  }
}
function pct(v){ return v==null||v===''?'—':(Number(v)<=1 && Number(v)>=0 ? (Number(v)*100).toFixed(0)+'%' : String(v)) }
function renderLib(){
  const c=counts()
  const report=paramsIndex.report||{}
  const q=libFilter.q
  const status=libFilter.status
  const topic=libFilter.topic
  const pkey=libFilter.pkey
  const rowsHtml=[]
  for(const p of paramsIndex.policies||[]){
    if(status && p.status!==status) continue
    for(const rule of candidates(p.url)){
      const name=fieldName(rule.parameter_key)||rule.name||rule.parameter_key
      const blob=[p.title,name,rule.subject,rule.region,rule.raw_value,p.status].join(' ')
      if(q && !blob.toLowerCase().includes(q.toLowerCase())) continue
      if(topic && !(dict.fields||[]).find(f=>f.key===rule.parameter_key)?.topics?.includes(topic)) continue
      if(pkey && rule.parameter_key!==pkey) continue
      const ann=annotation(p.url, rule.candidate_id)
      rowsHtml.push(`<tr data-url="${esc(p.url)}" data-cid="${esc(rule.candidate_id)}"><td>${esc(p.title)}</td><td>${esc(rule.region||'')}</td><td>${esc(rule.subject||'')}</td><td>${esc(name)}</td><td>${esc(rule.operator||'')} ${esc(rule.raw_value||pct(rule.value))} ${esc(rule.unit||'')}</td><td>${esc(rule.effective_from||'')}</td><td>${esc(ann?ann.decision:'待审核')}</td><td>${esc((rule.evidence||[])[0]?.segment_id||'')}</td></tr>`)
    }
  }
  return `<div class="paramhead"><div><b>今日待审 ${c.today}</b> · 待审核 ${c.pending} · 待分析 ${c.idle} · 待额度 ${c.quota} · 待补原文 ${c.source} · 提取异常 ${c.error}</div>
    <small>更新 ${esc(paramsIndex.updated||'尚未提取')} · ${esc(paramsIndex.label||'机器候选，未经核实')} · 调用 ${esc(report.calls??0)} 次 · 额度估算 ${esc(report.neurons??0)} · 每日采集不再自动分析</small></div>
    <div class="filters"><input id="pq" placeholder="搜索参数或政策" value="${esc(q)}"><select id="pstatus"><option value="">全部状态</option>${['待审核','需复核','待额度','待补原文','提取异常','待补提','未分析'].map(s=>`<option${s===status?' selected':''}>${s}</option>`).join('')}</select>
    <select id="ptopic"><option value="">全部专题</option>${(dict.topics||[]).map(t=>`<option${t===topic?' selected':''}>${esc(t)}</option>`).join('')}</select>
    <select id="pkey"><option value="">全部参数</option>${(dict.fields||[]).map(f=>`<option value="${esc(f.key)}"${f.key===pkey?' selected':''}>${esc(f.name)}</option>`).join('')}</select>
    <button class="saveBtn" id="exportJson">导出研究备份</button><button class="saveBtn" id="importJson">恢复研究备份</button><button class="saveBtn" id="exportCsv">导出参数表</button></div>
    <p class="hint">研究数据仅保存在当前浏览器，请定期备份。公开页上的候选均为机器结果，未经核实。正式与预览分开保存，不会自动同步到其他设备。</p>
    <div class="tablewrap"><table class="params lib"><thead><tr><th>政策</th><th>地区</th><th>对象</th><th>参数</th><th>值</th><th>有效期</th><th>状态</th><th>定位</th></tr></thead><tbody>${rowsHtml.join('')||'<tr><td colspan="8">暂无候选。缺原文的文件会显示待补原文，不会记为无政策参数。</td></tr>'}</tbody></table></div>`
}
function sourceHtml(url, highlight){
  const r=policyOf(url)||{}
  const item=itemOf(url)
  const segs=(r.body|| (r.paragraphs||[]).join('\n') || '').split(/\n/).filter(Boolean)
  if(!segs.length) return '<p class="hint">缺原文。摘要不能代替原文，请打开官方来源或稍后补录。</p>'+(safe(r.url)?`<p>${link(r.url,'官方原文')}</p>`:'')
  return segs.map((t,i)=>{
    const id='P'+String(i+1).padStart(2,'0')
    return `<p class="seg${highlight===id?' on':''}" id="seg-${id}"><b>${id}</b> ${esc(t)}</p>`
  }).join('') + `<p class="hint">版本 ${esc(item.source_version||'')} · ${esc(item.status||'')}</p>`
}
function renderReview(){
  const queue=[]
  for(const p of paramsIndex.policies||[]){
    for(const rule of candidates(p.url)){
      if(!annotation(p.url, rule.candidate_id) || annotation(p.url, rule.candidate_id).decision==='暂存待查') queue.push({p,rule})
    }
  }
  if(!currentUrl && queue[0]){ currentUrl=queue[0].p.url; currentCid=queue[0].rule.candidate_id }
  const rule=candidates(currentUrl).find(c=>c.candidate_id===currentCid) || queue[0]?.rule
  const p= (paramsIndex.policies||[]).find(x=>x.url===currentUrl) || queue[0]?.p
  if(!p || !rule) return '<p class="empty">当前没有待审核候选。</p>'
  const ev=(rule.evidence||[])[0]||{}
  const draft=research.drafts?.[annKey(p.url,rule.candidate_id)] || annotation(p.url,rule.candidate_id) || {}
  return `<div class="reviewgrid"><section><h3>原文</h3>${sourceHtml(p.url, ev.segment_id)}</section>
    <section><h3>${esc(p.title)}</h3><p class="hint">${esc(rule.label||'机器候选，未经核实')} · ${esc(rule.source_type||'')} · ${esc(rule.candidate_id)}</p>
    <p>${esc(fieldName(rule.parameter_key))} · ${esc(rule.operator||'')} ${esc(rule.raw_value||'')} · 分母 ${esc(rule.denominator||'未说明')} · 例外 ${esc((rule.exceptions||[]).join('、')||'未说明')}</p>
    <p>证据：${esc(ev.segment_id||'')} ${esc(ev.quote||'')}</p>
    <label>修订值 <input id="rv" value="${esc(draft.value??rule.raw_value??'')}"></label>
    <label>理由 <input id="rr" value="${esc(draft.reason||'')}"></label>
    <label>错误类型 <select id="re"><option value="">无</option>${['数值','单位','运算符','分母','对象','时间','地域','约束性质','条件/例外','证据错位','重复','漏提','无原文依据'].map(x=>`<option>${x}</option>`).join('')}</select></label>
    <p class="actions"><button class="saveBtn" data-act="通过">通过</button><button class="saveBtn" data-act="修正后通过">修正后通过</button><button class="saveBtn" data-act="驳回">驳回</button><button class="saveBtn" data-act="暂存待查">暂存待查</button><button class="saveBtn" id="addMiss">补录漏项</button></p>
    <p><button class="saveBtn" id="prevItem">上一条</button> <button class="saveBtn" id="nextItem">下一条</button></p>
    <p class="hint">未处置不会默认通过。全文未覆盖时不能标记全文已审。</p></section></div>`
}
function scoreLocal(){
  const ds=research.datasets.find(d=>d.frozen)
  if(!ds) return {text:'暂无独立测试结果'}
  const gold=ds.rules||[]
  const pred=[]
  for(const url of ds.urls||[]) pred.push(...(itemOf(url).candidates||[]).filter(c=>c.source_type!=='人工补录'))
  const match=(a,b)=>a.parameter_key===b.parameter_key && String(a.value)===String(b.value) && (a.denominator||'')===(b.denominator||'') && (a.operator||'')===(b.operator||'')
  const used=new Set(); let tp=0
  gold.forEach(g=>{ const i=pred.findIndex((p,idx)=>!used.has(idx)&&match(g,p)); if(i>=0){used.add(i); tp++} })
  const fp=pred.length-tp, fn=gold.length-tp
  const P=tp+fp?tp/(tp+fp):null, R=tp+fn?tp/(tp+fn):null, F=P!=null&&R!=null&&(P+R)?2*P*R/(P+R):null
  const fmt=v=>v==null?'—':(v*100).toFixed(2)+'%'
  return {text:`独立测试 · 人工 ${gold.length} · 预测 ${pred.length} · TP ${tp} FP ${fp} FN ${fn} · P ${fmt(P)} · R ${fmt(R)} · F1 ${fmt(F)}`, tp,fp,fn,P,R,F}
}
function renderEval(){
  const daily=Object.values(research.annotations)
  const done=daily.filter(a=>['通过','修正后通过','驳回'].includes(a.decision))
  const rate=(name)=> done.length? ((done.filter(a=>a.decision===name).length/done.length)*100).toFixed(1)+'%' : '—'
  const scored=scoreLocal()
  return `<p>${esc(scored.text)}</p>
    <p>日常审核进度：已处置 ${done.length} / ${daily.length||0} · 直接通过 ${rate('通过')} · 修正 ${rate('修正后通过')} · 驳回 ${rate('驳回')} · 补录 ${(research.extras||[]).length}</p>
    <p class="hint">已经查看过候选的样本只计日常审核。独立标注须先冻结人工答案，再显示对比。修正后的值不回写原始评分。</p>
    <p><button class="saveBtn" id="startBlind">开始独立标注</button> <button class="saveBtn" id="freezeGold">冻结当前盲标</button> <button class="saveBtn" id="exportEval">导出评价</button></p>
    <div id="blindBox">${blind?blindHtml():''}</div>`
}
function blindHtml(){
  const url=currentUrl || (paramsIndex.policies||[])[0]?.url
  return `<div class="reviewgrid"><section><h3>独立标注原文</h3>${sourceHtml(url,'')}</section>
    <section><p class="hint">此视图不显示候选、摘要提示或历史参数。</p>
    <label>参数键 <input id="bk"></label><label>原文值 <input id="bv"></label><label>分母 <input id="bd"></label>
    <p><button class="saveBtn" id="addGold">加入标准答案草稿</button> <button class="saveBtn" id="noRule">确认该范围无规则</button></p>
    <ul>${((research.gold.draft||{}).rules||[]).map(r=>'<li>'+esc(r.parameter_key)+' '+esc(r.raw_value)+'</li>').join('')}</ul></section></div>`
}
const ANALYZE_URL='https://github.com/manyanjiang/Journal-learning/actions/workflows/params-analyze.yml'
function renderRun(){
  const list=(typeof rows!=='undefined'?rows:[])
  const items=list.map(r=>{
    const item=itemOf(r.url)
    const checked=needsAnalysis(r)?' checked':''
    const disabled=hasBody(r)?'':' disabled'
    const state=item.status || (hasBody(r)?'未分析':'待补原文')
    return `<label class="pick"><input type="checkbox" data-url="${esc(r.url)}"${checked}${disabled}> <span>${esc(r.title)}</span> <small>${esc(r.region||'')} · ${esc(state)} · ${esc(item.coverage||'未提取')}</small></label>`
  }).join('')
  return `<div class="paramhead"><div><b>运行分析</b></div>
    <p class="hint">默认勾选新增、正文有改动、以及尚未完成模型提取的文件。缺原文的文件不能分析。点按钮后会复制清单并打开 GitHub Actions，请把清单贴进 files 输入框再运行。每日政策采集不会自动调用模型。</p></div>
    <div class="filters"><button class="saveBtn" id="pickPending">勾选待分析</button><button class="saveBtn" id="pickNone">全不选</button><button class="saveBtn" id="runAnalyze">运行分析</button></div>
    <p class="hint" id="runHint"></p>
    <div class="picklist">${items||'<p class="empty">当前没有可列出的政策。</p>'}</div>`
}
function renderParams(){
  showBrowse(false)
  app().innerHTML=`<div class="hero"><div><h1>参数研究</h1><p>机器候选须经人工审核后才能用于研究</p></div></div>
    <div class="tabs subtabs"><button data-sub="lib">参数库</button><button data-sub="review">标注审核</button><button data-sub="eval">质量评价</button><button data-sub="run">运行分析</button><button class="saveBtn" id="lockAgain">锁定</button></div>
    <section id="paramBody"></section>`
  const body=document.getElementById('paramBody')
  body.innerHTML = sub==='review'?renderReview(): sub==='eval'?renderEval(): sub==='run'?renderRun(): renderLib()
  app().querySelectorAll('[data-sub]').forEach(b=>{ b.className=b.dataset.sub===sub?'active':''; b.onclick=()=>{sub=b.dataset.sub; renderParams()} })
  document.getElementById('lockAgain').onclick=()=>{sessionStorage.removeItem(UNLOCK); unlocked=false; showLock()}
  bindParamEvents()
}
function download(name, text, type){
  const a=document.createElement('a'); a.href=URL.createObjectURL(new Blob([text],{type})); a.download=name; a.click()
}
function bindParamEvents(){
  const pq=document.getElementById('pq'); if(pq) pq.oninput=()=>{libFilter.q=pq.value; renderParams()}
  const ps=document.getElementById('pstatus'); if(ps) ps.onchange=()=>{libFilter.status=ps.value; renderParams()}
  const pt=document.getElementById('ptopic'); if(pt) pt.onchange=()=>{libFilter.topic=pt.value; renderParams()}
  const pk=document.getElementById('pkey'); if(pk) pk.onchange=()=>{libFilter.pkey=pk.value; renderParams()}
  const pickPending=document.getElementById('pickPending')
  if(pickPending) pickPending.onclick=()=>{
    document.querySelectorAll('.pick input[type=checkbox]').forEach(box=>{
      const row=(typeof rows!=='undefined'?rows:[]).find(r=>r.url===box.dataset.url)
      box.checked=!!(row && needsAnalysis(row))
    })
  }
  const pickNone=document.getElementById('pickNone')
  if(pickNone) pickNone.onclick=()=>{ document.querySelectorAll('.pick input[type=checkbox]').forEach(box=>{ box.checked=false }) }
  const runAnalyze=document.getElementById('runAnalyze')
  if(runAnalyze) runAnalyze.onclick=async()=>{
    const urls=[...document.querySelectorAll('.pick input[type=checkbox]:checked')].map(box=>box.dataset.url)
    const hint=document.getElementById('runHint')
    if(!urls.length){ if(hint) hint.textContent='请先勾选要分析的文件'; return }
    const text=urls.join('\n')
    try{ await navigator.clipboard.writeText(text) }catch{ }
    window.open(ANALYZE_URL, '_blank', 'noopener')
    if(hint) hint.textContent='已复制 '+urls.length+' 个文件。请在打开的 GitHub Actions 页面点 Run workflow，把清单贴进 files 后运行。完成后刷新本页。'
  }
  document.querySelectorAll('table.lib tbody tr[data-url]').forEach(tr=>tr.onclick=()=>{currentUrl=tr.dataset.url; currentCid=tr.dataset.cid; sub='review'; renderParams()})
  const exp=document.getElementById('exportJson'); if(exp) exp.onclick=()=>download('cepe-params-backup.json', JSON.stringify({schema:1, store:STORE, research, exported:new Date().toISOString()},null,2),'application/json')
  const imp=document.getElementById('importJson'); if(imp) imp.onclick=()=>{
    const input=document.createElement('input'); input.type='file'; input.accept='application/json'
    input.onchange=async()=>{
      const data=JSON.parse(await input.files[0].text())
      if(data.store && data.store!==STORE){ if(!confirm('备份来自另一命名空间。预览与正式默认隔离，仍要导入到当前库吗？')) return }
      const incoming=data.research||data
      const before=JSON.stringify(research)
      let added=0, same=0, conflict=0
      for(const [k,v] of Object.entries(incoming.annotations||{})){
        if(!research.annotations[k]){ research.annotations[k]=v; added++ }
        else if(JSON.stringify(research.annotations[k])===JSON.stringify(v)) same++
        else conflict++
      }
      research.lastImport=before
      if(!saveResearch()) return
      alert(`导入完成：新增 ${added}，相同 ${same}，冲突保留原记录 ${conflict}`)
      renderParams()
    }
    input.click()
  }
  const csv=document.getElementById('exportCsv'); if(csv) csv.onclick=()=>{
    const lines=['policy_id,source_version,rule_id,parameter_key,value,unit,review_state']
    for(const p of paramsIndex.policies||[]) for(const c of candidates(p.url)){
      const ann=annotation(p.url,c.candidate_id)
      lines.push([p.policy_id,p.source_version,c.candidate_id,c.parameter_key,c.value,c.unit,ann?ann.decision:'待审核'].map(v=>`"${String(v??'').replaceAll('"','""')}"`).join(','))
    }
    download('parameters.csv','\ufeff'+lines.join('\n'),'text/csv')
  }
  document.querySelectorAll('[data-act]').forEach(b=>b.onclick=()=>{
    const decision=b.dataset.act
    const key=annKey(currentUrl,currentCid)
    const original=candidates(currentUrl).find(c=>c.candidate_id===currentCid)
    research.annotations[key]={decision, reason:document.getElementById('rr').value, error_type:document.getElementById('re').value, original, revised: document.getElementById('rv').value, time:new Date().toISOString(), source_version:itemOf(currentUrl).source_version}
    research.history.push({key, ...research.annotations[key]})
    if(!saveResearch()) return
    const next=(paramsIndex.policies||[]).flatMap(p=>candidates(p.url).filter(c=>!annotation(p.url,c.candidate_id)).map(c=>({url:p.url,cid:c.candidate_id})))[0]
    if(next){ currentUrl=next.url; currentCid=next.cid }
    renderParams()
  })
  const add=document.getElementById('addMiss'); if(add) add.onclick=()=>{
    const raw=prompt('补录原文值，例如 60%')
    if(!raw) return
    research.extras.push({url:currentUrl, source_version:itemOf(currentUrl).source_version, candidate_id:'manual-'+Date.now(), parameter_key:'target_share', raw_value:raw, value:null, source_type:'人工补录', review_state:'待审核', evidence:[]})
    saveResearch(); renderParams()
  }
  const start=document.getElementById('startBlind'); if(start) start.onclick=()=>{
    if(Object.keys(research.annotations).length && !confirm('若已查看过候选，该样本将失去盲标资格。仍要进入独立标注吗？')) return
    blind=true; research.gold.draft={urls:[currentUrl|| (paramsIndex.policies[0]||{}).url], rules:[], exposed:Object.keys(research.annotations).length>0}; renderParams()
  }
  const addGold=document.getElementById('addGold'); if(addGold) addGold.onclick=()=>{
    research.gold.draft=research.gold.draft||{rules:[], urls:[currentUrl]}
    research.gold.draft.rules.push({parameter_key:document.getElementById('bk').value, raw_value:document.getElementById('bv').value, denominator:document.getElementById('bd').value, value: parseFloat(document.getElementById('bv').value)/ (document.getElementById('bv').value.includes('%')?100:1)})
    saveResearch(); renderParams()
  }
  const freeze=document.getElementById('freezeGold'); if(freeze) freeze.onclick=()=>{
    const draft=research.gold.draft
    if(!draft){ alert('请先完成独立标注'); return }
    if(draft.exposed){ alert('该批已暴露候选，不能作为独立测试'); return }
    research.datasets.push({id:'ds-'+Date.now(), frozen:true, time:new Date().toISOString(), urls:draft.urls, rules:draft.rules, version:1})
    blind=false; saveResearch(); renderParams()
  }
  const ev=document.getElementById('exportEval'); if(ev) ev.onclick=()=>download('evaluation.json', JSON.stringify(scoreLocal(),null,2),'application/json')
}
function enterParams(){
  if(!unlocked){ showLock(); return }
  renderParams()
}

window.CEPEParams = {
  badge, pendingCount, enterParams, itemOf, candidates,
  enhanceCard(card, r){
    const btn=document.createElement('button')
    btn.className='saveBtn paramEntry'
    btn.textContent=badge(r)
    btn.onclick=e=>{ e.stopPropagation(); currentUrl=r.url; location.hash='#params'; if(!unlocked) showLock(); else { sub='review'; const first=candidates(r.url)[0]; currentCid=first?first.candidate_id:''; enterParams() } }
    card.querySelector('.bottom')?.append(btn)
  },
  enhanceDetail(dlg, r){
    const box=document.createElement('div')
    const hist=(r.params||[]).map(p=>`<tr><td>${esc(p.name)}</td><td>${esc(p.value)}<br><small>历史收录 · ${esc(p.source||'')}</small></td></tr>`).join('')
    const cands=candidates(r.url).map(c=>`<tr><td>${esc(fieldName(c.parameter_key)||c.parameter_key)}</td><td>${esc(c.raw_value||'')} · ${esc(c.denominator||'')} · 机器候选，未经核实</td></tr>`).join('')
    const hasOriginal=!!dlg.querySelector('table.params')
    box.innerHTML=(!hasOriginal && hist?'<h3>历史收录参数</h3><table class="params">'+hist+'</table>':'')+(unlocked && cands?'<h3>机器候选，未经核实</h3><table class="params">'+cands+'</table>':'')+
      `<p><button class="saveBtn" id="openParams"> ${unlocked?'打开参数审核':'输入密码后审核参数'}</button></p>`
    dlg.append(box)
    const old=dlg.querySelector('table.params')
    if(old && hist){ const h=old.previousElementSibling; if(h && h.textContent==='可追溯参数'){ h.textContent='历史收录参数（只读）' } }
    dlg.querySelector('#openParams').onclick=()=>{ dlg.close(); currentUrl=r.url; location.hash='#params'; enterParams() }
  }
}

const paramsTab=document.getElementById('paramsTab')
if(paramsTab) paramsTab.onclick=()=>{ location.hash='#params'; enterParams() }
;['allArea','cn','intl','readingTab'].forEach(id=>{
  const b=document.getElementById(id)
  if(!b) return
  const prev=b.onclick
  b.onclick=()=>{ showBrowse(true); if(prev) prev() }
})
if(typeof render==='function' && location.hash!=='#params') render()
if(location.hash==='#params') enterParams()
})()
