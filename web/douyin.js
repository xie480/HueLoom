'use strict'
// 发布管理独立维护编辑态，轮询和预览切换不重建工作台。
const photoKind = 'douyin_photo'
const prefKeys = ['title','body','tags','account','declaration','visibility']
let photoDraft
let photoFocus
let photoBusy = false
let photoDirty = false

// 切走时确认丢弃本次未保存的表单与排序，写入中保持当前页。
async function leavePhoto() {
  if (photoBusy) return false
  if (photoDirty && !await HueDialog.confirm('放弃未保存的投稿修改？')) return false
  photoDraft=undefined
  photoDirty=false
  return true
}

// 从已保留作品建立新稿，固定选图时的摘要。
function newPhotoDraft() {
  const images = [...chosen]
  const hashes = {}
  if (!images.length || images.length > 35) throw Error('请选择 1–35 张作品')
  for (const id of images) {
    const art = state.art.find(a=>a.id===id)
    if (!['保留','成片'].includes(art?.status)) throw Error('请先保留所有所选作品')
    hashes[id] = art.hash
  }
  photoDraft = {id:null,rev:0,data:{images, hashes, cover:images[0], ratio:'原图', declaration:'待核对',visibility:'公开'}}
  photoDirty = true
  photoFocus = images[0]
  window.scrollTo(0,0)
  selected = 5
  render()
}

// 按历史人工回填展示关联，不把准备当成发布。
function photoPublished(id) {
  const record = state.records.find(r=>[photoKind,'release'].includes(r.kind) &&
    r.data.state==='已发布' && r.data.images?.includes(id))
  if (!record) return ''
  const d=record.data
  return ' · 已发布记录 '+esc(d.account)+
    (record.kind===photoKind ? `<details><summary>投稿详情</summary>计划 ${esc(d.plan||'未设置')}<br>实际 ${esc(d.actual)}<br>${esc(d.link)}</details>` : '')
}

// 生成可编辑下拉框，选项均来自本地固定集合。
function photoSelect(key,label,options,value) {
  return `<label>${label}<select id="dy-${key}">${options.map(v=>`<option ${v===value?'selected':''}>${v}</option>`).join('')}</select></label>`
}

// 输出草稿列表及当前稿件，历史快照只读。
function photoPage() {
  const posts = latest(photoKind)
  photoDraft ??= structuredClone(posts[0])
  const items = posts.map(r=>`<button data-dy="pick" data-id="${r.id}" aria-pressed="${r.id===photoDraft?.id}">
    <strong>${esc(r.data.name)}</strong><small>${esc(r.data.account||'未设账号')} · ${r.data.images.length} 张</small>
    ${esc(r.data.state)}<small>${esc(r.data.plan?.replace('T',' ')||r.stamp.slice(0,16).replace('T',' '))}</small></button>`).join('')
  $('main').innerHTML = `<div class="bar"><h1>发布管理</h1>${btn('page','去图库选图','2')}</div>
    <div id="dy" class="dy-layout"><div class="dy-list">${items}</div>
    ${photoDraft ? photoEditor() : '<p>在作品图库勾选保留的图片，再点「抖音图文」。</p>'}</div>`
  $('dy').onclick = photoClick
  if (photoDraft) {
    $('dy').oninput = photoPreview
    photoPreview()
  }
}

// 编辑素材与文案，回填只作用于最近保存的已准备快照。
function photoEditor() {
  const {id,data:d} = photoDraft
  if (!d.images.includes(photoFocus)) photoFocus=d.cover
  const history = id ? state.records.filter(r=>r.id===id) : []
  const templates = latest('douyin_template')
  return `<div class="dy-edit">
    <div class="bar"><h2>抖音图文</h2><small>${d.images.length} / 35 张</small>
    <select id="dy-template" aria-label="文案模板"><option value="">选择模板</option>${templates.map(t=>`<option value="${t.id}">${esc(t.data.name)}</option>`).join('')}</select>
    <button data-dy="template">存为模板</button></div>
    <div id="dy-strip"></div>
    <div class="bar"><button data-dy="left">前移</button><button data-dy="right">后移</button>
    <button data-dy="cover">设为封面</button>
    ${photoSelect('ratio','居中裁切',['原图','3:4','1:1','4:3','9:16'],d.ratio)}</div>
    ${['标题','正文','话题'].map((label,i)=>`<div class="dy-field"><label>${label}${i===1?
      `<textarea rows="4" id="dy-body">${esc(d.body)}</textarea>`:
      `<input id="dy-${prefKeys[i]}" value="${esc(d[prefKeys[i]])}" placeholder="${i?'#话题 用空格分隔':''}">`}</label>
      <button data-dy="copy" data-id="${prefKeys[i]}">复制${label}</button></div>`).join('')}
    <div class="dy-pair"><label>本地账号别名<input id="dy-account" value="${esc(d.account)}"></label>
    <label>计划时间（人工设置）<input id="dy-plan" type="datetime-local" value="${esc(d.plan)}"></label>
    ${photoSelect('declaration','AI 声明',['待核对','含 AI 生成内容','不含 AI 生成内容'],d.declaration)}
    ${photoSelect('visibility','计划可见范围',['公开','朋友可见','仅自己'],d.visibility)}</div>
    <label class="switch"><input type="checkbox" id="dy-rights">我已核对图片与文案版权</label>
    <div class="bar"><button class="primary" data-dy="prepare">一键准备投稿</button>
    <button data-dy="save">保存草稿</button><button data-dy="copy">复制全文</button></div>
    <small>仅生成本地副本，复制全文并打开文件夹与抖音。请自行选图、设置封面、声明和时间并提交。</small>
    ${d.error?`<p role="alert">${esc(d.error)}</p>`:''}
    ${d.folder?`<div class="dy-result"><strong>${esc(d.state)}</strong> · 准备于 ${esc(d.prepared)}
      <p>${esc(d.folder)}</p>${d.requested?`<small>请求交接于 ${esc(d.requested)}</small>`:''}<button data-dy="open">打开原包与投稿页</button>
      <h3>回填本次准备结果 · ${esc(d.account)}</h3>
      ${photoSelect('state','本人确认',['已提交','审核中','已发布','失败'],d.state)}
      <label>实际时间<input id="dy-actual" type="datetime-local" value="${esc(d.actual)}"></label>
      <label>抖音作品链接<input id="dy-link" value="${esc(d.link)}"></label>
      <button data-dy="report">记录结果</button></div>`:''}
    ${history.length?`<details><summary>版本记录（${history.length}）</summary>${history.map(r=>`<details><summary>v${r.rev} · ${esc(r.data.state)} · ${esc(r.stamp)}</summary><p>${esc(r.data.account)} · ${esc(r.data.ratio)} · ${esc(r.data.declaration)} · ${esc(r.data.visibility)}</p>
      <pre>${esc(photoCaption(r.data))}</pre>
      <p>${esc(r.data.folder)} ${esc(r.data.actual)} ${esc(r.data.link)} ${esc(r.data.error)}</p>
      <details><summary>素材版本与设置</summary><pre>${esc(JSON.stringify(r.data,null,2))}</pre></details></details>`).join('')}</details>`:''}
    </div>
    <div class="dy-preview"><h2>手机近似预览</h2>
    <div class="dy-phone"><img id="dy-image" alt="图片不可用"><p id="dy-text"></p></div>
    <small>按预览比例导出白底 JPEG。单张本地上限 10 MiB，数量参考分享 SDK，网页要求以投稿页为准。</small></div>`
}

// 读取模板字段，保留用户手填的换行与话题。
function photoPrefs() {
  return Object.fromEntries(prefKeys.map(k=>[k,$('dy-'+k).value]))
}

// 组合复制与导出使用同一字段顺序。
function photoCaption(prefs) {
  return [prefs.title,prefs.body,prefs.tags].map(v=>v.trim()).filter(Boolean).join('\n')
}

// 同步选中图片与预览，避免键入时重新加载图片。
function photoPreview(event) {
  if (event) photoDirty=true
  if (event?.target.id==='dy-template' && event.target.value) {
    const t=latest('douyin_template').find(r=>r.id===event.target.value)
    for (const k of prefKeys) $('dy-'+k).value=t.data[k]
  }
  $('dy-text').textContent=photoCaption(photoPrefs())
  const image=$('dy-image')
  const ratio=$('dy-ratio').value
  image.style.aspectRatio=ratio==='原图'?'auto':ratio.replace(':','/')
  if (event) return
  const d=photoDraft.data
  image.src='/media/art/'+encodeURIComponent(photoFocus)
  $('dy-strip').innerHTML=d.images.map((id,i)=>`<button data-dy="focus" data-id="${esc(id)}" aria-pressed="${id===photoFocus}">
    <img alt="" src="/media/art/${encodeURIComponent(id)}?thumb=true">${i+1}${id===d.cover?' 封面':''}</button>`).join('')
  const strip=$('dy-strip')
  const current=strip.querySelector('[aria-pressed=true]')
  strip.scrollLeft+=current.getBoundingClientRect().left-strip.getBoundingClientRect().left-(strip.clientWidth-current.offsetWidth)/2
}

// 处理排序、复制和版本写入，阻止连点重复交接。
async function photoClick(event) {
  const button=event.target.closest('[data-dy]')
  if (!button || photoBusy) return
  const {dy:action,id}=button.dataset
  const d=photoDraft.data
  const version=[photoDraft.id,photoDraft.rev]
  const prefs=photoPrefs()
  const root=$('dy')
  photoBusy=true
  try {
    if (action==='pick') {
      if (photoDirty && !await HueDialog.confirm('放弃未保存的投稿修改？')) return
      photoDirty=false
      photoDraft=structuredClone(latest(photoKind).find(r=>r.id===id))
      photoFocus=photoDraft.data.cover
      return photoPage()
    }
    if (['focus','left','right','cover'].includes(action)) {
      if (action!=='focus') photoDirty=true
      const index=d.images.indexOf(photoFocus)
      const next=index+(action==='left'?-1:1)
      if (action==='focus') photoFocus=id
      else if (action==='cover') d.cover=photoFocus
      else if (d.images[next]) [d.images[index],d.images[next]]=[d.images[next],d.images[index]]
      return photoPreview()
    }
    if (action==='copy') {
      await navigator.clipboard.writeText(id?prefs[id]:photoCaption(prefs))
      return note('已复制')
    }
    if (action==='template') {
      const name=await HueDialog.prompt('模板名称')
      if (!name?.trim()) return
      const [key]=await api('douyin',{action,name,fields:prefs})
      await sync()
      $('dy-template').add(new Option(name,key))
      return note('模板已保存')
    }
    if (action==='open') {
      if (!await HueDialog.confirm('请先核对平台是否已有投稿。打开上次素材包将重新载入已保存版本。')) return
      root.inert=true
      const {warnings,version:opened}=await api('douyin',{action,version})
      await sync()
      photoDraft=structuredClone(state.records.find(r=>r.id===opened[0] && r.rev===opened[1]))
      photoDirty=false
      if (selected===5) photoPage()
      return note(warnings.join('、')||'已请求打开，请核对是否已提交',!!warnings.length)
    }
    const fields={...prefs,images:d.images,hashes:d.hashes,cover:d.cover,ratio:$('dy-ratio').value,
      rights:$('dy-rights').checked,plan:$('dy-plan').value}
    const request={action,version,fields}
    if (action==='prepare') {
      const prior=state.records.find(r=>[photoKind,'release'].includes(r.kind) &&
        (r.data.folder||r.data.state==='已发布') && r.data.images?.some(i=>d.images.includes(i)))
      const warning=prior?`已有相同素材：${prior.data.account} · ${prior.data.state}。请先检查平台作品，避免重复投稿。\n`:''
      if (!fields.rights || fields.declaration==='待核对') throw Error('请核对版权与 AI 声明')
      if (!prefs.account.trim() || !photoCaption(prefs)) throw Error('请填写账号别名与文案')
      request.confirmed=await HueDialog.confirm(warning+
        `${prefs.account} · ${fields.visibility} · ${fields.declaration}\n${fields.plan||'立即准备'} · ${d.images.length} 张 · 封面第 ${d.images.indexOf(d.cover)+1} 张 · ${fields.ratio}\n${photoCaption(prefs)}`,
        {title:'核对投稿内容',confirmLabel:'确认未重复，准备素材'})
      if (!request.confirmed) return
    }
    if (action==='report') {
      Object.assign(request,{state:$('dy-state').value,actual:$('dy-actual').value,link:$('dy-link').value.trim()})
      if (!await HueDialog.confirm(`仅回填已保存的「${d.name}」· ${d.account} 为${request.state}，未保存的编辑将丢失。`)) return
    }
    root.inert=true
    note('正在处理…')
    const result=await api('douyin',request)
    let newVersion=result.version||result
    const warnings=[]
    if (action==='prepare' && !result.error) {
      try {
        await navigator.clipboard.writeText(result.caption)
      } catch {
        warnings.push('复制失败，请手动复制')
      }
      try {
        const opened=await api('douyin',{action:'open',version:newVersion})
        newVersion=opened.version
        warnings.push(...opened.warnings)
      } catch (error) {
        warnings.push(error.message)
      }
    }
    await sync()
    photoDraft=structuredClone(state.records.find(r=>r.id===newVersion[0] && r.rev===newVersion[1]))
    if (selected===5) photoPage()
    photoDirty=false
    note(result.error||warnings.join('、')||(action==='prepare'?'已准备并复制，尚未上传':'已保存'),!!result.error||!!warnings.length)
  } catch (error) {
    note(error.message,true)
  } finally {
    root.inert=false
    photoBusy=false
  }
}
