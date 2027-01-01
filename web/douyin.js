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
    phoneBind()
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
    <div class="dy-preview"><h2>观众视角</h2>
    <small>本地预览 · 互动数据与推荐内容为示例</small>
    ${phoneMarkup()}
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

// 以两张实机图为坐标基准，互动数字仅用于判断遮挡，控件不连接平台。
function phoneMarkup() {
  const icons = [
    'M12 21C-7 9 5 -2 12 6C19 -2 31 9 12 21Z',
    'M12 2C0 2 -2 17 10 19L13 22L14 19C26 17 25 2 12 2Z',
    'M12 2L15 9L23 10L17 15L18 22L12 18L5 22L7 15L1 10L9 9Z',
    'M2 20Q2 8 14 7V2L23 11L14 20V15Q7 14 2 20Z'
  ]
  // 同一套图形在推荐页填充、详情页描边。
  const actions=icons.map((path,i)=>`<span><svg viewBox="0 0 24 24"><path d="${path}"/>${i===1?'<path d="M7 11h.1M12 11h.1M17 11h.1" stroke="var(--dots)" stroke-width="2.5"/>':''}</svg>${['1.2万','62','6500','977'][i]}</span>`).join('')
  const search='<svg viewBox="0 0 24 24"><circle cx="10" cy="10" r="8"/><path d="M16 16L23 23"/></svg>'
  return `<div class="dy-phone" id="dy-phone" tabindex="0" role="group" aria-label="图文预览，左右方向键换图">
    <div class="dy-feed" aria-hidden="true">
      <div class="dy-tabs"><svg viewBox="0 0 24 24"><path d="M2 4H22M2 11H18M2 18H13"/></svg><span>播　团购　广州　关注　商城</span><strong>推荐</strong>${search}</div>
      <div class="dy-recommend">👍︎ 共90人推荐 〉</div>
      <div class="dy-game"><svg viewBox="0 0 24 24"><path fill="white" stroke="none" d="M5 6Q12 7 19 6L21 18Q21 21 16 16H8Q3 21 3 18Z"/><path stroke="#fe2850" d="M6 11h4M8 9v4M15 12h.1M18 10h.1"/></svg> 游戏 │ 明日方舟… · 免下载立即玩</div>
      <div class="dy-nav"><span>首页⇄</span> <span>朋友</span><strong>＋</strong><span>消息<sup>4</sup></span>我</div>
    </div>
    <div class="dy-detail">
      <div class="dy-status" aria-hidden="true">16:33 <span>◉　5G ▴▴　◔ 50% ◯</span></div>
      <div class="dy-author"><button id="dy-back" aria-label="返回推荐流"><svg viewBox="0 0 24 24"><path d="M16 2L6 12L16 22"/></svg></button><img alt=""><strong></strong><span>关注</span>${search}</div>
    </div>
    <div class="dy-scroll">
      <div class="dy-stage">
        <img id="dy-image" draggable="false" alt="图片不可用">
        <span id="dy-count" aria-live="polite"></span>
        <div class="dy-tools dy-detail" aria-hidden="true"><svg viewBox="0 0 24 24"><path d="M2 20V7H7L9 4H15L17 7H22V20Z"/><circle cx="12" cy="13" r="4"/></svg><span>▶</span></div>
        <div id="dy-bars" role="slider" aria-label="当前图片" aria-valuemin="1" tabindex="0"></div>
      </div>
      <div class="dy-detail">
        <div class="dy-topic"><strong></strong><span>│ 221人参与</span>去发布 〉</div>
        <div class="dy-full"><strong></strong><p></p><span></span></div>
      </div>
    </div>
    <div class="dy-feed dy-copy"><div><strong></strong><span>▣ 图文</span></div>
      <div class="dy-excerpt"><p id="dy-text"></p><button id="dy-expand">展开</button></div>
    </div>
    <div class="dy-actions" aria-hidden="true">
      <div class="dy-feed dy-avatar"><img alt=""><i>＋</i></div>
      <div class="dy-detail">✎ 说点什么…</div>${actions}
      <div class="dy-feed dy-record"><img alt=""><span>拍同款</span></div>
    </div>
    <div class="dy-system"></div>
  </div>`
}

// 将导出比例适配到当前画框，保留完整裁切结果，空余区域由背景填充。
function phoneFit() {
  const image=$('dy-image')
  const ratio=$('dy-ratio').value
  const [w,h]=ratio==='原图'?[image.naturalWidth,image.naturalHeight]:ratio.split(':').map(Number)
  if (!w || !h) return
  const available=$('dy-phone').classList.contains('expanded')?1168:1280
  const factor=Math.min(available/w,available*1870/1280/h)
  image.style.width=w*factor/12.8+'cqw'
  image.style.height=h*factor/12.8+'cqw'
}

// 更新草稿字段和页码，避免编辑时重取原图或重置展开状态。
function phoneUpdate() {
  const phone=$('dy-phone')
  const {title,body,tags,account}=photoPrefs()
  const name=account.trim().replace(/^@/,'')||'账号别名'
  phone.querySelector('.dy-author strong').textContent=name
  phone.querySelector('.dy-copy strong').textContent='@'+name
  $('dy-text').textContent=photoCaption({title,body,tags})
  phone.querySelector('.dy-full strong').textContent=title
  phone.querySelector('.dy-full p').textContent=body
  phone.querySelector('.dy-full span').textContent=tags
  const topic=phone.querySelector('.dy-topic')
  topic.hidden=!tags.trim()
  topic.querySelector('strong').textContent='# '+tags.trim().split(/\s/)[0].replace(/^#/,'')
  const {images}=photoDraft.data
  const index=images.indexOf(photoFocus)
  const image=$('dy-image')
  if (image.dataset.id!==photoFocus) {
    image.dataset.id=photoFocus
    image.src='/media/art/'+encodeURIComponent(photoFocus)
    phone.style.setProperty('--art',`url("${image.src}")`)
  }
  // 没有登录头像，固定使用封面缩略图，翻页时账号视觉保持不变。
  const cover=photoDraft.data.cover
  if (phone.dataset.cover!==cover) {
    phone.dataset.cover=cover
    for (const avatar of phone.querySelectorAll('img:not(#dy-image)')) {
      avatar.src='/media/art/'+encodeURIComponent(cover)+'?thumb=true'
    }
  }
  phoneFit()
  const bars=$('dy-bars')
  bars.hidden=$('dy-count').hidden=images.length===1
  if (bars.childElementCount!==images.length) bars.innerHTML='<i></i>'.repeat(images.length)
  bars.setAttribute('aria-valuemax',images.length)
  bars.setAttribute('aria-valuenow',index+1)
  for (const bar of bars.children) bar.classList.toggle('current',bar===bars.children[index])
  $('dy-count').textContent=(index+1)+'/'+images.length
}

// 同步预览与编排焦点，换图不改动封面、顺序或草稿脏状态。
function phoneSeek(index) {
  const id=photoDraft.data.images[index]
  if (!id || id===photoFocus) return
  photoFocus=id
  photoPreview()
}

// 绑定当前预览实例，纵向手势交给浏览器，分段轨道支持连续拖动。
function phoneBind() {
  const phone=$('dy-phone')
  const stage=phone.querySelector('.dy-stage')
  const bars=$('dy-bars')
  $('dy-image').onload=phoneFit
  // 切换详情时保持当前图片并将正文滚动位置归零。
  function expand(open) {
    phone.classList.toggle('expanded',open)
    phone.querySelector('.dy-scroll').scrollTop=0
    phoneFit()
    $(open?'dy-back':'dy-expand').focus({preventScroll:true})
  }
  $('dy-expand').onclick=()=>expand(true)
  $('dy-back').onclick=()=>expand(false)
  phone.onkeydown=e=>{
    if (e.key==='Escape') expand(false)
    if (!['ArrowLeft','ArrowRight'].includes(e.key)) return
    e.preventDefault()
    phoneSeek(photoDraft.data.images.indexOf(photoFocus)+(e.key==='ArrowLeft'?-1:1))
  }
  // 轨道命中范围包含横杠间隙，边缘按首尾图片处理。
  function scrub(x) {
    const rect=bars.getBoundingClientRect()
    const count=photoDraft.data.images.length
    phoneSeek(Math.max(0,Math.min(count-1,Math.floor((x-rect.left)*count/rect.width))))
  }
  let start
  stage.onpointerdown=e=>{
    if (!e.isPrimary || e.button!==0) return
    start={x:e.clientX,y:e.clientY,track:bars.contains(e.target)}
    stage.setPointerCapture(e.pointerId)
    if (start.track) scrub(e.clientX)
  }
  stage.onpointermove=e=>{
    if (start?.track && stage.hasPointerCapture(e.pointerId)) scrub(e.clientX)
  }
  stage.onpointerup=e=>{
    if (!start || !stage.hasPointerCapture(e.pointerId)) return
    const dx=e.clientX-start.x
    const threshold=Math.max(stage.clientWidth*.09,Math.abs(e.clientY-start.y))
    if (start.track) scrub(e.clientX)
    else if (Math.abs(dx)>threshold) phoneSeek(photoDraft.data.images.indexOf(photoFocus)-Math.sign(dx))
    start=null
  }
  stage.onpointercancel=()=>{start=null}
}

// 同步选中图片与预览，避免键入时重新加载图片。
function photoPreview(event) {
  if (event) photoDirty=true
  if (event?.target.id==='dy-template' && event.target.value) {
    const t=latest('douyin_template').find(r=>r.id===event.target.value)
    for (const k of prefKeys) $('dy-'+k).value=t.data[k]
  }
  phoneUpdate()
  if (event) return
  const d=photoDraft.data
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
