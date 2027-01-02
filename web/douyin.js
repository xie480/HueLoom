'use strict'
// 发布管理独立维护编辑态，轮询和预览切换不重建工作台。
const photoKind = 'douyin_photo'
const prefKeys = ['title','body','tags']
const PHOTO_TITLE_LIMIT = 20
let photoDraft
let photoFocus
let photoBusy = false
let photoUpscaleId = null
const PHOTO_UPSCALE_STORAGE = 'hueloom-photo-upscale'
function pendingPhotoUpscale() {
  try { return localStorage.getItem(PHOTO_UPSCALE_STORAGE) } catch { return null }
}
function storePhotoUpscale(id) {
  try { if(id)localStorage.setItem(PHOTO_UPSCALE_STORAGE,id);else localStorage.removeItem(PHOTO_UPSCALE_STORAGE) } catch {}
}

let photoDirty = false

let photoProfile = {nickname:'',avatar:''}
let photoProfileLoad = 0

async function loadPhotoProfile() {
  const key=++photoProfileLoad
  try {
    const value=await api('douyin-profile')
    if (key!==photoProfileLoad) return
    photoProfile=value
    if ($('dy-phone')) phoneUpdate()
  } catch (error) {
    if (selected===5) note(error.message,true)
  }
}

function photoAvatarURL(profile=photoProfile) {
  return profile.avatar ? '/douyin-preview-avatar?v='+encodeURIComponent(profile.avatar) : ''
}

// Preview-only settings. No draft/editor fields are changed until or after saving.
async function editPhotoProfile() {
  const current=await api('douyin-profile')
  const dialog=document.createElement('dialog')
  dialog.className='dy-profile-dialog'
  dialog.setAttribute('aria-labelledby','dy-profile-title')
  dialog.innerHTML=`<form id="dy-profile-form">
    <h2 id="dy-profile-title">预览账号</h2>
    <p class="dy-profile-hint">仅用于本地手机预览，不会修改抖音账号或投稿资料。</p>
    <div class="dy-profile-avatar-row">
      <canvas id="dy-profile-avatar" width="128" height="128" aria-label="头像预览"></canvas>
      <div><label for="dy-profile-file">头像</label><input type="file" id="dy-profile-file" accept="image/png,image/jpeg,image/webp">
        <button type="button" id="dy-profile-clear" class="quiet">使用默认头像</button></div>
    </div>
    <label>抖音昵称 <input id="dy-profile-nickname" maxlength="64" placeholder="未设置时使用默认昵称"></label>
    <p id="dy-profile-error" role="alert" hidden></p>
    <div class="dy-profile-actions"><button type="button" data-profile-cancel>取消</button><button type="submit" class="primary">保存</button></div>
  </form>`
  document.body.append(dialog)
  const form=dialog.querySelector('form'), input=dialog.querySelector('#dy-profile-file')
  const canvas=dialog.querySelector('canvas'), context=canvas.getContext('2d')
  const name=dialog.querySelector('#dy-profile-nickname'), error=dialog.querySelector('#dy-profile-error')
  const buttons=[...dialog.querySelectorAll('button')]
  let action='keep', uploaded='', busy=false, loading=false, invalid=false, version=0
  name.value=current.nickname
  function clearCanvas(){
    context.fillStyle='#e9e2d8';context.fillRect(0,0,128,128)
    context.fillStyle='#a99e8e';context.beginPath();context.arc(64,45,21,0,Math.PI*2);context.fill()
    context.beginPath();context.ellipse(64,105,40,37,0,0,Math.PI*2);context.fill()
  }
  function draw(image,w,h){
    const side=Math.min(w,h)
    context.drawImage(image,(w-side)/2,(h-side)/2,side,side,0,0,128,128)
  }
  function showError(message){
    error.textContent=message;error.hidden=!message
  }
  function defaultCanvas(){
    clearCanvas()
    if(!photoDraft?.data.cover)return
    const token=version, fallback=new Image()
    fallback.onload=()=>{
      if(token===version&&!loading&&(action==='clear'||(action==='keep'&&!current.avatar))){
        draw(fallback,fallback.naturalWidth,fallback.naturalHeight)
      }
    }
    fallback.src='/media/art/'+encodeURIComponent(photoDraft.data.cover)+'?thumb=true'
  }
  if(current.avatar)clearCanvas()
  else defaultCanvas()
  if (current.avatar){
    const old=new Image();old.onload=()=>{if(action==='keep'&&!loading)draw(old,old.naturalWidth,old.naturalHeight)}
    old.src=photoAvatarURL(current)
  }
  input.onchange=async()=>{
    const file=input.files[0]
    if(!file)return
    const token=++version
    loading=true;invalid=false;buttons.at(-1).disabled=true;showError('')
    try {
      if(file.size>3*1024*1024)throw Error('头像不能超过 3 MB')
      if(!['image/png','image/jpeg','image/webp'].includes(file.type))throw Error('请选择 PNG、JPEG 或 WebP 图片')
      const bitmap=await createImageBitmap(file)
      try {
        if(Math.max(bitmap.width,bitmap.height)>4096)throw Error('头像最长边不能超过 4096 像素')
        const bytes=new Uint8Array(await file.arrayBuffer())
        if(token!==version)return
        let binary=''
        for(let i=0;i<bytes.length;i+=16384) binary+=String.fromCharCode(...bytes.subarray(i,i+16384))
        uploaded=btoa(binary)
        draw(bitmap,bitmap.width,bitmap.height);action='replace'
      } finally {bitmap.close()}
    } catch(err){
      if(token===version){invalid=true;showError(err.message||'无法读取头像');input.value=''}
    } finally {
      if(token===version){loading=false;buttons.at(-1).disabled=invalid}
    }
  }
  dialog.querySelector('#dy-profile-clear').onclick=()=>{
    version++;loading=false;invalid=false;buttons.at(-1).disabled=false;action='clear';uploaded='';input.value='';defaultCanvas();showError('')
  }
  const close=()=>{if(!busy){version++;dialog.close();dialog.remove()}}
  dialog.querySelector('[data-profile-cancel]').onclick=close
  dialog.addEventListener('cancel',event=>{event.preventDefault();close()})
  HueDialog.bindBackdrop(dialog,close)
  form.onsubmit=async event=>{
    event.preventDefault()
    if(busy||loading||invalid)return
    busy=true;for(const button of buttons)button.disabled=true
    name.disabled=input.disabled=true;showError('')
    try {
      const payload={nickname:name.value,avatar_action:action}
      if(action==='replace')payload.avatar=uploaded
      const value=await api('douyin-profile-save',payload)
      photoProfileLoad++;photoProfile=value
      if($('dy-phone')) phoneUpdate()
      busy=false;close();note('预览账号已保存')
    } catch(err){
      showError(err.message);busy=false
      for(const button of buttons)button.disabled=false
      name.disabled=input.disabled=false
    }
  }
  dialog.showModal()
  name.focus()
}


// 切走时确认丢弃本次未保存的表单与排序，写入中保持当前页。
async function leavePhoto() {
  if (photoBusy) return false
  if (photoDirty && !await HueDialog.confirm('放弃未保存的投稿修改？')) return false
  photoDraft=undefined
  photoDirty=false
  return true
}

// 从未删除作品建立新稿，固定选图时的摘要。
function newPhotoDraft() {
  const images = [...chosen]
  const hashes = {}
  if (!images.length || images.length > 35) throw Error('请选择 1–35 张作品')
  for (const id of images) {
    const art = state.art.find(a=>a.id===id)
    if (!art || art.status === '已删除') throw Error('所选作品不存在或已删除')
    hashes[id] = art.hash
  }
  photoDraft = {id:null,rev:0,data:{images, hashes, cover:images[0], ratio:'原图'}}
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

// 图标按钮保留可读名称，鼠标悬停和辅助技术均可辨认操作。
function photoTool(action,label,id='') {
  const paths={
    left:'M19 12H5m6-6-6 6 6 6',
    right:'M5 12h14m-6-6 6 6-6 6',
    copy:'M9 8h11v13H9zM15 5V3H4v13h2',
    template:'M15 3H5v18l7-5 7 5v-8M19 3v7m-3.5-3.5h7',
    cover:'M3 5h18v14H3zM3 16l6-6 5 5 3-3 4 4M15 9h.1'
  }
  return `<button class="dy-tool" data-dy="${action}" data-id="${id}" title="${label}" aria-label="${label}">
    <svg aria-hidden="true" viewBox="0 0 24 24"><path d="${paths[action]}"/></svg></button>`
}

// 复用工作台选择器，沿用隐藏表单值和键盘操作。
function photoSelect(key,label,options,value) {
  return `<div class="dy-choice"><span>${label}</span>${select('dy-'+key,options.map(v=>[v,v]),value)}</div>`
}

// 模板保存后单独刷新菜单，保留正在输入的字段。
function photoTemplates() {
  const options=latest('douyin_template').map(t=>[t.id,t.data.name])
  return select('dy-template',[['','文案模板'],...options])
}

// 为复用的菜单补充表单名称，展开时仍能读到所选值。
function labelPhotoMenus() {
  for (const trigger of $('dy').querySelectorAll('.select-trigger')) {
    const label=trigger.parentElement.parentElement.querySelector(':scope > span')
    const name=label?.textContent||'文案模板'
    trigger.setAttribute('aria-label',name)
    trigger.title=name
  }
}

// 输出草稿列表及当前稿件，历史快照只读。
function photoPage() {
  const posts = latest(photoKind)
  photoDraft ??= structuredClone(posts[0])
  const items = posts.map(r=>`<button data-dy="pick" data-id="${r.id}" aria-pressed="${r.id===photoDraft?.id}">
    <img loading="lazy" alt="" src="/media/art/${encodeURIComponent(r.data.cover)}?thumb=true">
    <strong>${esc(r.data.name)}</strong><small>${r.data.account?esc(r.data.account)+' · ':''}${photoFrames(r.data).images.length} 张</small>
    <span>${esc(r.data.state)}</span><small>${esc(r.data.plan?.replace('T',' ')||r.stamp.slice(0,16).replace('T',' '))}</small></button>`).join('')
  $('main').innerHTML = `${pageToolbar('发布管理','',
    toolbarGroup('发布配置',btn('page','去图库选图','2')+'<button data-dy="profile">预览账号</button>')+
    (photoDraft?toolbarGroup('稿件操作','<button data-dy="upscale" title="投稿原图 2× 放大；保留原图与切分规则，已嵌入文字可能因模型产生变化">一键放大</button><button data-dy="save">保存草稿</button><button class="primary" data-dy="prepare">一键准备投稿</button>'):''),'','dy-head')}
    <div id="dy-upscale-progress" class="dy-upscale-progress" hidden>
      <progress max="1" value="0" aria-label="投稿原图放大进度"></progress><span role="status"></span>
      <button data-dy="upscale-cancel">取消放大</button>
    </div>
    <div id="dy" class="dy-layout"><div class="dy-list">${items}</div>
    ${photoDraft ? photoEditor() : '<p>在作品图库勾选图片，再点「抖音图文」。</p>'}</div>`
  $('dy').onclick = photoClick
  document.querySelector('.dy-head').onclick=photoClick
  $('dy-upscale-progress').onclick=photoClick
  labelPhotoMenus()
  loadPhotoProfile()
  if (photoDraft) {
    $('dy').oninput = photoPreview
    bindPhotoTitle()
    phoneBind()
    photoPreview()
  }
  const pending=pendingPhotoUpscale()
  if(pending&&!photoBusy&&!photoUpscaleId)void resumePhotoUpscale(pending)
}

// 草稿保留原始作品关系，预览及排序只处理最终投稿帧。
function photoFrames(data=photoDraft.data) {
  return data.cuts||data
}

// 分切模板只绑定比例与分区顺序，切换作品不继承版权确认。
function cutOptions() {
  const options=[['','不分切'],['horizontal','左、右、全图'],['vertical','上、下、全图']]
  for (const item of latest('douyin_cut')) options.push([item.id,item.data.name])
  return options
}

// 单图模式共用图库未删除的作品，换图后仍须服务端复核版本。
function cutControls(d) {
  if (d.images.length!==1) return ''
  const titles=new Map(state.jobs.map(job=>[job.id,job.plan.title]))
  const sources=state.art.filter(a=>a.status!=='已删除').map(a=>{
    return [a.id,(a.info.title||titles.get(a.job)||'作品')+' · '+a.id.slice(-8)]
  })
  if (!sources.some(([id])=>id===d.images[0])) sources.unshift([d.images[0],'原图不可用'])
  return `<div class="dy-cuts">
    <div class="dy-choice"><span>原图</span>${select('dy-source',sources,d.images[0])}</div>
    <div class="dy-choice" id="dy-cut-menu"><span>分切模板</span>${cutMenu(d)}</div>
    <div id="dy-cut-tools" hidden>
      <label>分界 <input type="range" min="1" max="99" id="dy-split"><output id="dy-percent"></output></label>
      <label class="switch"><input type="checkbox" id="dy-full">全图</label>
      <button data-dy="cut-template">保存分切模板</button>
      <small id="dy-cut-error" role="alert" hidden></small>
    </div></div>`
}

// 已编辑的设置与内置模式区分显示，重载后按快照恢复。
function cutMenu(d) {
  const options=cutOptions()
  if (d.cuts) options.push(['current','当前分切'])
  return select('dy-cut',options,d.cuts?'current':'')
}

// 更新编辑控件，不重新挂载文案输入框。
function syncCuts() {
  const {cuts}=photoDraft.data
  if (!$('dy-cut-tools')) return
  $('dy-cut-tools').hidden=!cuts
  if (!cuts) $('dy-cut-error').hidden=true
  $('dy-ratio').closest('.dy-choice').hidden=!!cuts
  if (!cuts) return
  $('dy-split').value=cuts.split
  $('dy-percent').textContent=cuts.split+'%'
  $('dy-full').checked=cuts.images.includes('全图')
}

// 按选项更新单图方案并重新计算预览，原图编号不作为分区编号。
function editCuts(field) {
  const d=photoDraft.data
  const value=field.value
  if (field.id==='dy-source') {
    const art=state.art.find(a=>a.id===value)
    d.images=[value]
    d.cover=value
    d.hashes={[value]:art.hash}
    if (!d.cuts) photoFocus=value
  } else if (field.id==='dy-cut') {
    if (!value) delete d.cuts
    else if (value==='horizontal'||value==='vertical') {
      const images=value==='horizontal'?['左','右','全图']:['上','下','全图']
      d.cuts={images,cover:images[0],split:50}
    } else if (value!=='current') {
      d.cuts=structuredClone(latest('douyin_cut').find(r=>r.id===value).data.cuts)
    }
    photoFocus=photoFrames().images[0]
  } else if (field.id==='dy-split') {
    d.cuts.split=field.valueAsNumber
  } else if (field.id==='dy-full') {
    const cuts=d.cuts
    if (field.checked) cuts.images.push('全图')
    else {
      cuts.images=cuts.images.filter(v=>v!=='全图')
      if (cuts.cover==='全图') cuts.cover=cuts.images[0]
      if (photoFocus==='全图') photoFocus=cuts.cover
    }
  }
  photoPreview()
}

// 缩略图只显示所选分区，依据相对比例放大后对齐对应边缘。
function cutThumb(img,part,split) {
  const horizontal=part==='左'||part==='右'
  const start=part==='左'||part==='上'
  const scale=10000/(start?split:100-split)
  img.style[horizontal?'width':'height']=scale+'%'
  img.style[horizontal?'left':'top']='auto'
  img.style[horizontal?(start?'left':'right'):(start?'top':'bottom')]='0'
}

// 编辑素材与文案，回填只作用于最近保存的已准备快照。
function photoEditor() {
  const {id,data:d} = photoDraft
  const frames=photoFrames(d)
  if (!frames.images.includes(photoFocus)) photoFocus=frames.cover
  const history = id ? state.records.filter(r=>r.id===id) : []
  return `<div class="dy-edit">
    <div class="dy-row"><h2>抖音图文 <small id="dy-total"></small></h2>
      ${photoTool('left','前移')}${photoTool('right','后移')}${photoTool('cover','设为封面')}
      ${photoSelect('ratio','居中裁切',['原图','3:4','1:1','4:3','9:16'],d.ratio)}</div>
    <div id="dy-strip"></div>
    ${cutControls(d)}
    <div class="dy-row dy-writing"><div id="dy-templates">${photoTemplates()}</div>
      ${photoTool('template','存为模板')}<button class="quiet" data-dy="copy">复制全文</button></div>
    ${['标题','正文','话题'].map((label,i)=>`<div class="dy-field"><label>${label}${i===0?'<small class="dy-title-count" id="dy-title-count"></small>':''}${i===1?
      `<textarea rows="3" id="dy-body">${esc(d.body)}</textarea>`:
      `<input id="dy-${prefKeys[i]}" ${i===0?'aria-describedby="dy-title-count"':''} value="${esc(d[prefKeys[i]])}" placeholder="${i?'#话题':''}">`}</label>
      ${photoTool('copy','复制'+label,prefKeys[i])}</div>`).join('')}
    <p class="dy-preparation-hint">仅本地准备，须由你在抖音提交。</p>
    ${d.error?`<p role="alert">${esc(d.error)}</p>`:''}
    ${d.folder?`<div class="dy-result"><div class="dy-row"><strong>${esc(d.state)}</strong>
      <button data-dy="open">打开原包与投稿页</button></div>
      <details><summary>素材包 · ${d.account?esc(d.account)+' · ':''}${esc(d.prepared.slice(0,16).replace('T',' '))}</summary>
      <p>${esc(d.folder)}</p>${d.requested?`<small>请求交接于 ${esc(d.requested)}</small>`:''}</details>
      <div class="dy-pair">${photoSelect('state','本人确认',['已提交','审核中','已发布','失败'],d.state)}
      <label>实际时间<input id="dy-actual" type="datetime-local" value="${esc(d.actual)}"></label></div>
      <label>抖音作品链接<input id="dy-link" value="${esc(d.link)}"></label>
      <button data-dy="report">记录结果</button></div>`:''}
    ${history.length?`<details><summary>版本记录（${history.length}）</summary>${history.map(r=>`<details><summary>v${r.rev} · ${esc(r.data.state)} · ${esc(r.stamp)}</summary><p>${esc(r.data.account)} · ${esc(r.data.ratio)} · ${esc(r.data.declaration)} · ${esc(r.data.visibility)}</p>
      <pre>${esc(photoCaption(r.data))}</pre>
      <p>${esc(r.data.folder)} ${esc(r.data.actual)} ${esc(r.data.link)} ${esc(r.data.error)}</p>
      <details><summary>素材版本与设置</summary><pre>${esc(JSON.stringify(r.data,null,2))}</pre></details></details>`).join('')}</details>`:''}
    </div>
    <div class="dy-preview"><div class="dy-row"><h2>观众视角</h2><small>互动数据为示例</small></div>
    ${phoneMarkup()}
    <details><summary>导出说明</summary>按预览比例生成白底 JPEG，单张限 10 MiB。数量参考分享 SDK。正式投稿时请在抖音完成所需核对和声明。</details></div>`
}

// 读取模板字段，保留用户手填的换行与话题。
function bindPhotoTitle() {
  const field=$('dy-title')
  field.dataset.lastValue=field.value
  field.addEventListener('compositionstart',()=>{field.dataset.composing='true'})
  field.addEventListener('compositionend',event=>{
    delete field.dataset.composing
    photoPreview(event)
  })
  updatePhotoTitleCount()
}

// Count Unicode code points, matching Python len (astral emoji are one,
// a joined sequence consists of its individual code points).
function normalizePhotoTitle(force=false) {
  const field=$('dy-title')
  if (!force && field.value===field.dataset.lastValue) return
  field.dataset.edited='true'
  const chars=Array.from(field.value)
  if(chars.length>PHOTO_TITLE_LIMIT){
    const cursor=field.selectionStart
    field.value=chars.slice(0,PHOTO_TITLE_LIMIT).join('')
    const position=Math.min(cursor,field.value.length)
    field.setSelectionRange(position,position)
  }
  field.dataset.lastValue=field.value
}

function photoPrefs() {
  const prefs=Object.fromEntries(prefKeys.map(k=>[k,$('dy-'+k).value]))
  if($('dy-title').dataset.edited!=='true' && typeof photoDraft.data.title==='string'){
    prefs.title=photoDraft.data.title
  }
  return prefs
}

function updatePhotoTitleCount() {
  const count=Array.from(photoPrefs().title).length
  $('dy-title-count').textContent=count+' / '+PHOTO_TITLE_LIMIT+(count>PHOTO_TITLE_LIMIT?' （历史标题）':'')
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
  const cuts=photoDraft.data.cuts
  let [w,h]=cuts||ratio==='原图'?[image.naturalWidth,image.naturalHeight]:ratio.split(':').map(Number)
  image.style.objectPosition='center'
  // 与 Pillow 共用向下取整的边界，按对应边缘对齐保留完整分区。
  if (cuts && w && h) {
    const x=Math.floor(w*cuts.split/100)
    const y=Math.floor(h*cuts.split/100)
    const sizes={左:[x,h],右:[w-x,h],上:[w,y],下:[w,h-y],全图:[w,h]}
    // 分切后的每一张都要满足导出限制，换图套用模板时尤其容易超限。
    const invalid=cuts.images.filter(part=>{
      const [width,height]=sizes[part]
      return Math.max(width,height)>2.2*Math.min(width,height)
    })
    const error=$('dy-cut-error')
    error.hidden=!invalid.length
    error.textContent=invalid.length?invalid.join('、')+'长短边比超过 2.2，请调整分界或方向':''
    w=sizes[photoFocus][0]
    h=sizes[photoFocus][1]
  }
  if (cuts && photoFocus!=='全图') {
    image.style.objectPosition=({左:'left',右:'right',上:'top',下:'bottom'})[photoFocus]
  }
  if (!w || !h) return
  const available=$('dy-phone').classList.contains('expanded')?1168:1280
  const factor=Math.min(available/w,available*1870/1280/h)
  image.style.width=w*factor/12.8+'cqw'
  image.style.height=h*factor/12.8+'cqw'
}

// 更新草稿字段和页码，避免编辑时重取原图或重置展开状态。
function phoneUpdate() {
  const phone=$('dy-phone')
  const {title,body,tags}=photoPrefs()
  const name=photoProfile.nickname||(photoDraft.data.account||'').trim().replace(/^@/,'')||'预览账号'
  phone.querySelector('.dy-author strong').textContent=name
  phone.querySelector('.dy-copy strong').textContent='@'+name
  $('dy-text').textContent=photoCaption({title,body,tags})
  phone.querySelector('.dy-full strong').textContent=title
  phone.querySelector('.dy-full p').textContent=body
  phone.querySelector('.dy-full span').textContent=tags
  const topic=phone.querySelector('.dy-topic')
  topic.hidden=!tags.trim()
  topic.querySelector('strong').textContent='# '+tags.trim().split(/\s/)[0].replace(/^#/,'')
  const {images}=photoFrames()
  const index=images.indexOf(photoFocus)
  const image=$('dy-image')
  const source=photoDraft.data.cuts?photoDraft.data.images[0]:photoFocus
  if (image.dataset.id!==source) {
    image.dataset.id=source
    image.src='/media/art/'+encodeURIComponent(source)
    phone.style.setProperty('--art',`url("${image.src}")`)
  }
  // The author uses the configured profile; the music-disc cover remains the draft cover.
  const cover=photoDraft.data.cover
  const coverURL='/media/art/'+encodeURIComponent(cover)+'?thumb=true'
  const avatarURL=photoAvatarURL()||coverURL
  for(const avatar of phone.querySelectorAll('.dy-author img,.dy-avatar img')){
    if(avatar.getAttribute('src')!==avatarURL)avatar.src=avatarURL
  }
  const record=phone.querySelector('.dy-record img')
  if(record.getAttribute('src')!==coverURL)record.src=coverURL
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
  const id=photoFrames().images[index]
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
    phoneSeek(photoFrames().images.indexOf(photoFocus)+(e.key==='ArrowLeft'?-1:1))
  }
  // 轨道命中范围包含横杠间隙，边缘按首尾图片处理。
  function scrub(x) {
    const rect=bars.getBoundingClientRect()
    const count=photoFrames().images.length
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
    else if (Math.abs(dx)>threshold) phoneSeek(photoFrames().images.indexOf(photoFocus)-Math.sign(dx))
    start=null
  }
  stage.onpointercancel=()=>{start=null}
}

// 同步选中图片与预览，避免键入时重新加载图片。
function photoPreview(event) {
  if (event) photoDirty=true
  if (event?.target.closest('.dy-cuts')) return editCuts(event.target)
  if(event?.target.id==='dy-title'){
    if(event.isComposing||event.target.dataset.composing==='true')return
    normalizePhotoTitle()
  }
  if (event?.target.id==='dy-template' && event.target.value) {
    const t=latest('douyin_template').find(r=>r.id===event.target.value)
    for (const k of prefKeys) {
      const field=$('dy-'+k)
      field.value=t.data[k]??''
      if(k==='title')normalizePhotoTitle(true)
      // 模板写入也要同步可见选项和菜单勾选状态。
      if (field.tagName==='SELECT') {
        const box=field.closest('[data-selectbox]')
        box.querySelector('.select-trigger span').textContent=field.value
        for (const option of box.querySelectorAll('[data-choice]')) {
          option.setAttribute('aria-selected',String(option.dataset.choice===field.value))
        }
      }
    }
  }
  updatePhotoTitleCount()
  phoneUpdate()
  if (event) return
  const d=photoFrames()
  const source=photoDraft.data
  syncCuts()
  $('dy-total').textContent=d.images.length+' / 35'
  const stripKey=JSON.stringify([source.images,d.images,d.cover])
  if ($('dy-strip').dataset.key!==stripKey) {
    $('dy-strip').dataset.key=stripKey
    $('dy-strip').innerHTML=d.images.map((id,i)=>`<button data-dy="focus" data-id="${esc(id)}">
      <span><img alt="" src="/media/art/${encodeURIComponent(source.cuts?source.images[0]:id)}?thumb=true"></span>
      ${i+1}${source.cuts?' '+esc(id):''}${id===d.cover?' 封面':''}</button>`).join('')
  }
  for (const button of $('dy-strip').children) {
    const part=button.dataset.id
    button.setAttribute('aria-pressed',String(part===photoFocus))
    if (source.cuts && part!=='全图') cutThumb(button.querySelector('img'),part,d.split)
  }
  const index=d.images.indexOf(photoFocus)
  $('dy').querySelector('[data-dy="left"]').disabled=index===0
  $('dy').querySelector('[data-dy="right"]').disabled=index===d.images.length-1
  const coverButton=$('dy').querySelector('[data-dy="cover"]')
  coverButton.classList.toggle('is-cover',photoFocus===d.cover)
  coverButton.setAttribute('aria-disabled',String(photoFocus===d.cover))
  const strip=$('dy-strip')
  const current=strip.querySelector('[aria-pressed=true]')
  strip.scrollLeft+=current.getBoundingClientRect().left-strip.getBoundingClientRect().left-(strip.clientWidth-current.offsetWidth)/2
}

// 处理排序、复制和版本写入，阻止连点重复交接。
function paintPhotoUpscale(result) {
  const box=$('dy-upscale-progress')
  if(!box)return
  box.hidden=false
  const progress=box.querySelector('progress')
  progress.max=result.total||1
  progress.value=result.done||0
  const detail=result.jobs?.find(j=>['运行','提交中','暂停'].includes(j.state)||j.detail)||result.jobs?.find(j=>j.state==='排队')
  box.querySelector('[role="status"]').textContent='原图 2× 放大 '+(result.done||0)+' / '+(result.total||1)+
    (detail?' · '+detail.state+(detail.detail?' · '+detail.detail:''):'')
}
function lockPhotoUpscale(active) {
  const body=$('dy')
  if(body)body.inert=active
  for(const button of document.querySelectorAll('.dy-head button'))button.disabled=active
  const box=$('dy-upscale-progress')
  if(box)box.hidden=!active
}
async function followPhotoUpscale(id, result, recover=false) {
  photoUpscaleId=id
  lockPhotoUpscale(true)
  try {
    for(;;) {
      paintPhotoUpscale(result)
      if(result.state==='完成'){
        const oldFocus=photoFocus
        const sourceIndex=result.fields.images.indexOf(oldFocus)
        await sync()
        photoDraft=structuredClone(state.records.find(r=>r.id===result.version[0]&&r.rev===result.version[1]))
        if(!photoDraft)throw Error('放大结果已保存，请刷新稿件')
        photoFocus=photoDraft.data.cuts?oldFocus:photoDraft.data.images[Math.max(0,sourceIndex)]
        photoDirty=false
        storePhotoUpscale(null)
        photoPage()
        return note('放大完成 · 切分已使用放大原图')
      }
      if(['失败','取消'].includes(result.state)){
        storePhotoUpscale(null)
        if(recover){
          const [key,rev]=result.source_version
          const old=state.records.find(r=>r.id===key&&r.rev===rev)
          photoDraft={id:key,rev,data:{...old?.data,...result.fields}}
          photoDirty=true
          photoFocus=photoFrames().cover
          photoPage()
        }
        return note(result.error||'放大未完成，原稿保留',true)
      }
      await new Promise(resolve=>setTimeout(resolve,1500))
      result=await api('douyin',{action:'upscale-status',request_id:id})
    }
  } finally {
    photoUpscaleId=null
    lockPhotoUpscale(false)
  }
}
async function resumePhotoUpscale(id) {
  photoBusy=true
  try {
    const result=await api('douyin',{action:'upscale-status',request_id:id})
    await followPhotoUpscale(id,result,true)
  }catch(error){
    if(error.message.includes('未找到放大操作'))storePhotoUpscale(null)
    note(error.message,true)
  }finally{photoBusy=false;lockPhotoUpscale(false)}
}
async function startPhotoUpscale(request) {
  const pending=pendingPhotoUpscale()
  if(pending){
    try {
      const status=await api('douyin',{action:'upscale-status',request_id:pending})
      return followPhotoUpscale(pending,status,true)
    } catch(error) {
      if(!error.message.includes('未找到放大操作'))throw error
      storePhotoUpscale(null)
    }
  }
  const id=crypto.randomUUID().replaceAll('-','')
  storePhotoUpscale(id)
  lockPhotoUpscale(true)
  try {
    const result=await api('douyin',{...request,action:'upscale-start',request_id:id})
    return await followPhotoUpscale(id,result)
  }catch(error){
    try { await api('douyin',{action:'upscale-status',request_id:id}) }
    catch(check) { if(check.message.includes('未找到放大操作'))storePhotoUpscale(null) }
    throw error
  }finally{lockPhotoUpscale(false)}
}

async function photoClick(event) {
  const button=event.target.closest('[data-dy]')
  if (!button || button.getAttribute('aria-disabled')==='true') return
  const {dy:action,id}=button.dataset
  if(action==='upscale-cancel'&&photoUpscaleId){
    button.disabled=true
    try{await api('douyin',{action:'upscale-cancel',request_id:photoUpscaleId})}
    catch(error){note(error.message,true)}
    finally{button.disabled=false}
    return
  }
  if(photoBusy)return
  if(action==='profile'){
    button.disabled=true
    try{await editPhotoProfile()}catch(error){note(error.message,true)}
    finally{button.disabled=false}
    return
  }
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
      photoFocus=photoFrames().cover
      return photoPage()
    }
    if (['focus','left','right','cover'].includes(action)) {
      const frames=photoFrames()
      if (action!=='focus') photoDirty=true
      const index=frames.images.indexOf(photoFocus)
      const next=index+(action==='left'?-1:1)
      if (action==='focus') photoFocus=id
      else if (action==='cover') frames.cover=photoFocus
      else if (frames.images[next]) [frames.images[index],frames.images[next]]=[frames.images[next],frames.images[index]]
      return photoPreview()
    }
    if (action==='copy') {
      await navigator.clipboard.writeText(id?prefs[id]:photoCaption(prefs))
      return note('已复制')
    }
    if (action==='cut-template') {
      const name=await HueDialog.prompt('分切模板名称')
      if (!name?.trim()) return
      await api('douyin',{action,name,fields:d.cuts})
      await sync()
      $('dy-cut').closest('.selectbox').outerHTML=cutMenu(d)
      labelPhotoMenus()
      return note('分切模板已保存')
    }
    if (action==='template') {
      const name=await HueDialog.prompt('模板名称')
      if (!name?.trim()) return
      await api('douyin',{action,name,fields:prefs})
      await sync()
      $('dy-templates').innerHTML=photoTemplates()
      labelPhotoMenus()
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
    const fields={...prefs,images:d.images,hashes:d.hashes,cover:d.cover,cuts:d.cuts,ratio:d.cuts?'原图':$('dy-ratio').value}
    const request={action,version,fields}
    if(action==='upscale')return await startPhotoUpscale(request)
    if (action==='prepare' && d.cuts && !$('dy-cut-error').hidden) throw Error($('dy-cut-error').textContent)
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
        if(result.caption) await navigator.clipboard.writeText(result.caption)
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
    note(result.error||warnings.join('、')||(action==='prepare'?(result.caption?'已准备并复制，尚未上传':'已准备素材，尚未上传'):'已保存'),!!result.error||!!warnings.length)
  } catch (error) {
    note(error.message,true)
  } finally {
    root.inert=false
    photoBusy=false
  }
}
