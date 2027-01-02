'use strict'
const pages = ['生图工作台', null, '作品图库', '组合管理', '探索与任务', '发布管理', '预定批次']
// 页面键由各业务入口复用；显示顺序独立于业务键，避免错误跳转。
const navigationOrder = [0, 2, 6, 3, 4, 5]
// 图标按业务键索引，调整显示顺序时仍与对应页面一致。
const navigationPaths = [
  'M4 20l1-5L17 3l4 4L9 19zM14 6l4 4',
  'M4 4h16v16H4zM8 8h8M8 12h8M8 16h4',
  'M3 4h18v16H3zM3 17l6-6 5 5 3-3 4 4M16 8h2',
  'M2 7l10-5 10 5-10 5zM2 12l10 5 10-5M2 17l10 5 10-5',
  'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M16 8l-2 6-6 2 2-6z',
  'M3 12L21 3l-6 18-4-7zM11 14L21 3',
  'M4 5h16v14H4zM8 9h8M8 13h8M8 17h5',
  'M3 3h18v18H3zM12 3v18M12 12h9',
]
const names = {
  lora: 'LoRA 子组合',
  full: '完整组合',
  topic: '题材',
  draft: '修订草案',
  proposal: '探索提案',
  release: '发布记录',
  feedback: '复盘',
}
const studio = '1945/advanced_fields'
const seeds = { Anima: ['890:1864/seed'], Krea2: ['504/seed', '19/seed'] }
const seedChoices = [['random','随机'],['default','默认'],['custom','自定义']]
let seedModes = {}
const $ = (id) => document.getElementById(id)
let state,
  spec,
  values,
  topic,
  fields,
  positiveSlots = [],
  positiveSlotCollapsed = [],
  selected = 0,
  timer
const animaLibraryKind='anima_library'
const defaultAnimaLibrarySlot=()=>({kind:animaLibraryKind,name:'提示词库',text:'',enabled:true})
let animaLibrarySlot=defaultAnimaLibrarySlot(),animaLibraryCollapsed=false
const defaultCompositionBoost=()=>({enabled:false,positive:'dynamic composition, dynamic angle, perspective, depth of field, dramatic lighting,',negative:'symmetry,'})
let compositionBoost=defaultCompositionBoost(),compositionBoostCollapsed=true
let loadedCombo = null
let comboCategoryFilter = 'all'
let galleryTopicHistory = null
let generating = false, stagingSnapshot = false, queueStageRequest = null
let previousQueue = '', dockLoraExpanded=false
let overwriteUpscale = false
let assetLists = { sources: [], loras: [] }
let assetsReady = false, assetsRequest = null
let animaEditBusy = false, draggedAnimaCard = null
const animaEmptyLayout = () => ({added:[], removed:[], order:[]})
const animaGroups = ['画风 LoRA', '画风辅助 LoRA']
const kreaGroups = ['首采 LoRA', '二采 LoRA']
const layoutKey = name => name === 'Anima' ? 'anima_layout' : 'krea_layout'
const layoutVersionKey = name => name === 'Anima' ? 'anima_version' : 'krea_version'
const cardGroups = () => spec.name === 'Anima' ? animaGroups : kreaGroups
const layoutSnapshot = () => ({[layoutKey(spec.name)]:spec[layoutKey(spec.name)], [layoutVersionKey(spec.name)]:spec.version})
const aliasSetting = 'LoRA 节点命名'
const workbenchWatchKey = 'hueloom-current-batch'
let watchedJobs = (sessionStorage.getItem(workbenchWatchKey) || '').split(',').filter(Boolean)
let previousProgress = '', previousResults = ''
let resultsCollapsed = sessionStorage.getItem('hueloom-results-collapsed') === '1'
try {
  const preference = localStorage.getItem('hueloom-results-collapsed')
  if (preference !== null) resultsCollapsed = preference === '1'
} catch {}
let pending = [],
  editing = null,
  chosen = new Set()
let batchChosen = new Set(), batchSelectionId = '', presetEditing = null, presetSaving = false, presetRunRequest = null, batchPruneRequest = null, batchClearRequest = null, batchDecisionBusy = false
let presetTrialRequest = null, presetTrialInFlight = false
const defaultForm = { title: '', count: 1, scenes: '', character: '' }
const form = {...defaultForm}
const draftKey = 'hueloom-workbench-drafts-v1'
let draftStorageWarning = false

function stripAtTriggerTags(prompt, removeLoraTags = false) {
  // Pasting also discards complete inline LoRA references; copying history
  // keeps its existing @-only behavior. Remove them before splitting so
  // parentheses or commas inside the LoRA name do not affect parsing.
  const original = prompt
  if (removeLoraTags) {
    prompt = prompt.replace(/<\s*lora\s*:\s*[^<>:\r\n]+?\s*:\s*[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?\s*>/gi, '')
  }
  // Split at top-level delimiters so commas inside weighted tags stay intact.
  const parts = []
  let start = 0, depth = 0, escaped = false
  for (let i = 0; i < prompt.length; i++) {
    const ch = prompt[i]
    if (escaped) { escaped = false; continue }
    if (ch === '\\') { escaped = true; continue }
    if (ch === '(') depth++
    else if (ch === ')' && depth > 0) depth--
    else if (!depth && (ch === ',' || ch === '\n')) {
      parts.push(prompt.slice(start, i))
      start = i + 1
    }
  }
  parts.push(prompt.slice(start))
  const isTrigger = (tag) => /^\s*(?:\(\s*)*@/.test(tag)
  if (prompt === original && !parts.some(isTrigger)) return prompt
  return parts.filter(tag => !isTrigger(tag)).map(tag => tag.trim()).filter(Boolean).join(', ')
}

const promptParams = new Set([
  '537/value', '539/value', '18/text',
  '2151:2/value', '2151:3/value', '2151:4/value',
  '2177:2178/value', '2177:2179/value', '2177:2182/value',
  '2129/value', '890:2101/value',
])
const isPromptParam = key => promptParams.has(key) || Boolean(key?.endsWith('/trigger_words'))

function withTrailingComma(text) {
  const value = text.trimEnd()
  if (!value) return ''
  if (value.endsWith(',')) return value
  if (value.endsWith('，')) return value.slice(0,-1) + ','
  return value + ','
}

function normalizeScenes(text) {
  return text.split('\n').map(line => withTrailingComma(line)).join('\n')
}

function normalizedPromptInput(el) {
  if (!(el instanceof HTMLTextAreaElement || el instanceof HTMLInputElement && el.type === 'text')
    || el.disabled || el.readOnly) return el.value
  const {param,field,positiveSlot,librarySlot,compositionPrompt,form:formKey} = el.dataset
  if (formKey === 'scenes') return normalizeScenes(el.value)
  if (isPromptParam(param) || field !== undefined || positiveSlot !== undefined || librarySlot !== undefined || compositionPrompt !== undefined)
    return withTrailingComma(el.value)
  return el.value
}

function finishPromptInput(el, keepSelection = false) {
  const normalized = normalizedPromptInput(el)
  if (normalized === el.value) return false
  const start = el.selectionStart, end = el.selectionEnd
  const atEnd = end === el.value.length && start === end
  el.value = normalized
  if (keepSelection) {
    if (atEnd) el.setSelectionRange(normalized.length,normalized.length)
    else el.setSelectionRange(Math.min(start,normalized.length),Math.min(end,normalized.length))
  }
  return true
}

function normalizedValues(source) {
  const next = {...source}
  for (const key of Object.keys(next)) {
    if (isPromptParam(key) && typeof next[key] === 'string') next[key] = withTrailingComma(next[key])
  }
  return next
}

function onPositivePaste(event) {
  const el = event.target
  if (!(el instanceof HTMLTextAreaElement || el instanceof HTMLInputElement && el.type === 'text')) return
  const { param, field, positiveSlot, librarySlot, compositionPrompt } = el.dataset
  const isPositive = ['537/value', '18/text', '2151:2/value', '2177:2178/value'].includes(param)
    || (field !== undefined && fields?.[field]?.pane === 'positive') || positiveSlot !== undefined || librarySlot !== undefined || compositionPrompt !== undefined
  if (!isPositive || !event.clipboardData || el.readOnly || el.disabled) return
  const text = event.clipboardData.getData('text/plain')
  const cleaned = stripAtTriggerTags(text, true)
  if (cleaned === text) return // Keep the browser's normal paste behavior.
  event.preventDefault()
  if (!cleaned) return // Pasting only triggers must not erase existing text.
  el.setRangeText(cleaned, el.selectionStart, el.selectionEnd, 'end')
  el.dispatchEvent(new InputEvent('input', {
    bubbles: true, inputType: 'insertFromPaste', data: cleaned,
  }))
}

// Synchronous local storage keeps the final edit even on immediate reload.
function readDrafts() {
  try {
    const saved = JSON.parse(localStorage.getItem(draftKey) || '{}')
    return saved && typeof saved === 'object' && !Array.isArray(saved) ? saved : {}
  } catch {return {}}
}
function saveWorkbench() {
  if (!spec || !values || !fields) return
  try {
    const saved = readDrafts()
    const snapshot = {
      config: config(),
      positiveSlotCollapsed: [...positiveSlotCollapsed],
      animaLibraryCollapsed,
      compositionBoostCollapsed,
      form: {...form, scenes:normalizeScenes(form.scenes)},
      topic: topic ? ref(topic) : null,
      combo: loadedCombo ? ref(loadedCombo) : null,
    }
    const next = JSON.stringify({...saved, active:spec.name, [spec.name]:snapshot})
    if (localStorage.getItem(draftKey) !== next) localStorage.setItem(draftKey,next)
  } catch {
    if (!draftStorageWarning) {
      draftStorageWarning = true
      note('\u6d4f\u89c8\u5668\u5b58\u50a8\u4e0d\u53ef\u7528\uff0c\u914d\u7f6e\u53ef\u80fd\u65e0\u6cd5\u5728\u91cd\u542f\u540e\u6062\u590d\u3002')
    }
  }
}

// Never restore stale node IDs after a workflow definition changes.
function upgradeKreaTriggers(config, catalog) {
  if (catalog.name !== 'Krea2' || !config?.values || typeof config.values !== 'object') return config
  const values = {...config.values}
  for (const card of catalog.cards) {
    const key=card.id+'/trigger_words'
    if (!Object.hasOwn(values,key)) values[key]=''
  }
  return {...config,values}
}

function validPositiveSlots(slots,name) {
  if(slots===undefined)return true
  return Array.isArray(slots)&&slots.every((slot,i)=>
    typeof slot==='string'||(slot&&typeof slot==='object'&&!Array.isArray(slot)&&
    typeof slot.name==='string'&&typeof slot.text==='string'&&typeof slot.enabled==='boolean'&&
    (slot.kind!==animaLibraryKind||(i===0&&name==='Anima'))))
}
function normalizePositiveSlots(slots = []) {
  // A matching user-defined name alone never identifies the fixed library.
  return slots.filter(slot=>slot?.kind!==animaLibraryKind).map(slot=>typeof slot==='string'
    ? {name:'',text:slot,enabled:true}
    : {name:slot.name,text:slot.text,enabled:slot.enabled})
}
function configPositiveSlots() {
  const slots=positiveSlots.map(slot=>({...slot,text:withTrailingComma(slot.text)}))
  if(spec.name==='Anima')slots.unshift({...animaLibrarySlot,text:withTrailingComma(animaLibrarySlot.text)})
  return slots
}

function validCompositionBoost(boost,name) {
  return boost===undefined||(name==='Anima'&&boost&&typeof boost==='object'&&!Array.isArray(boost)&&
    typeof boost.enabled==='boolean'&&typeof boost.positive==='string'&&typeof boost.negative==='string')
}
function validSeedModes(modes, name) {
  return modes === undefined || (modes && typeof modes === 'object' && !Array.isArray(modes)
    && Object.keys(modes).length === seeds[name].length
    && seeds[name].every(key=>seedChoices.some(([mode])=>modes[key]===mode)))
}

function restoreSeedModes(config, catalog) {
  if (!validSeedModes(config?.seed_modes,catalog.name)) throw Error('种子模式无效')
  return Object.fromEntries(seeds[catalog.name].map(key=>[
    key,config?.seed_modes?.[key] || (config?.values[key] == null?'random':'custom'),
  ]))
}

function effectiveSeed(key) {
  return seedModes[key] === 'random' ? null : seedModes[key] === 'default' ? spec.values[key] : values[key]
}

function validSeed(value) {
  return Number.isSafeInteger(value) && value>=0
}

function assertSeedInputs() {
  for (const [i,key] of seeds[spec.name].entries()) {
    if (seedModes[key] === 'custom' && !validSeed(values[key])) {
      const label=i?'二采种子':'种子'
      throw Error(label+'请输入 0 至 '+Number.MAX_SAFE_INTEGER+' 的整数')
    }
  }
}

function validDraft(draft, catalog) {
  if (!draft || draft.config?.name !== catalog.name ||
      draft.config.version !== catalog.version ||
      !draft.config.values || typeof draft.config.values !== 'object' ||
      !validPositiveSlots(draft.config.positive_slots,catalog.name) || !validCompositionBoost(draft.config.composition_boost,catalog.name) || !validSeedModes(draft.config.seed_modes,catalog.name)) return false
  const saved = draft.config.values
  const defaults = catalog.values
  if (Object.keys(saved).length !== Object.keys(defaults).length) return false
  if (!Object.entries(defaults).every(([key,value]) =>
    Object.hasOwn(saved,key) &&
    (typeof value === 'number' || value === null
      ? saved[key] === null || (typeof saved[key] === 'number' && Number.isFinite(saved[key]))
      : typeof saved[key] === typeof value))) return false
  if (saved[studio]) {
    try {
      const parsed = JSON.parse(saved[studio])
      if (!Array.isArray(parsed) || parsed.some(f=>!f || typeof f.text !== 'string' || typeof f.enabled !== 'boolean')) return false
    } catch {return false}
  }
  return true
}
async function restoreBinding(key, kinds) {
  if (typeof key !== 'string' || !key.includes('@')) return null
  try {
    const record = await read(key)
    return kinds.includes(record.kind) ? record : null
  } catch {return null}
}


// 对本机元数据和用户输入统一编码，避免作为 HTML 执行。
function esc(value) {
  return String(value ?? '')
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
}

// 发送共享命令，失败保留原有输入。
async function api(op, data = {}) {
  const response = await fetch('/api/' + op, {
    method: 'POST',
    headers: { 'X-HueLoom': 'local', 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  })
  const result = await response.json()
  if (!response.ok) throw Error(result.error || JSON.stringify(result))
  return result
}

// 将错误和结果送到当前可见层。
function note(message, failed = false) {
  if ($('modal').open) return HueDialog.alert(message)
  $('toast').dataset.failed = String(failed)
  $('toast').textContent = message
  $('toast').hidden = false
  clearTimeout(timer)
  timer = setTimeout(() => ($('toast').hidden = true), 5500)
}

// 生成事件代理按钮。
function btn(op, label, key = '', cls = '') {
  return `<button class="${cls}" data-op="${op}" data-key="${esc(key)}">${esc(label)}</button>`
}

// Page headers share one hierarchy; action groups wrap intact where space permits.
function toolbarGroup(label, content) {
  return `<div class="toolbar-group" role="group" aria-label="${esc(label)}">${content}</div>`
}
function pageToolbar(title, filters, actions, context = '', extraClass = '') {
  return `<div class="bar page-toolbar ${extraClass}"><div class="toolbar-title"><h1>${esc(title)}</h1>${context}</div>${filters?'<div class="toolbar-filters">'+filters+'</div>':''}<div class="toolbar-actions">${actions}</div></div>`
}

// 打开原生对话框并把焦点移入。
let sheetRevision=0, sheetBaseline=null, dismissingSheet=false, comboGalleryReturn=null
function sheetFields() {
  return JSON.stringify([...$('sheet').querySelectorAll('input:not([type="file"]),textarea,select')]
    .filter(el=>!el.disabled&&!el.readOnly).map(el=>el.type==='checkbox'||el.type==='radio'?el.checked:el.value))
}
function sheetHasEdits() {
  return sheetBaseline!==null&&sheetFields()!==sheetBaseline
}
async function dismissSheet() {
  const modal=$('modal')
  if(!modal.open||dismissingSheet||modal.querySelector('[aria-busy="true"]:not([data-op="close"])'))return
  if(comboGalleryReturn) return returnComboGallery()
  const revision=sheetRevision
  dismissingSheet=true
  try{
    if(sheetHasEdits()&&!await HueDialog.confirm('还有未保存的修改，确定放弃吗？',{title:'放弃修改',confirmLabel:'放弃',danger:true}))return
    if(modal.open&&revision===sheetRevision)modal.close()
  }finally{dismissingSheet=false}
}
function sheet(title, body, wide = false, mode = '') {
  const modal=$('modal')
  $('modalTitle').textContent = title
  $('sheet').innerHTML = body
  modal.classList.toggle('wide', wide)
  modal.classList.toggle('comparison-dialog',mode==='comparison')
  sheetRevision++
  sheetBaseline=$('sheet').querySelector('[data-op="save"],[data-op="saveAlias"],[data-op="confirmMoveComboCategory"]')?sheetFields():null
  if (!modal.open) modal.showModal()
  $('sheet').scrollTop = 0
}

const aspectOptions = [
  ['', '自定义'], ['1', '1 : 1'], ['1.5', '2 : 3'],
  ['0.66666667', '3 : 2'], ['1.77777778', '9 : 16'], ['0.5625', '16 : 9'],
]
function dimensionKeys() {
  return spec.name === 'Anima'
    ? ['1945/resolution_custom_width', '1945/resolution_custom_height']
    : ['508/width', '508/height']
}

// 画幅从当前分辨率推导；非方形预设的宽高按 8 像素取整，允许相应误差。
function currentAspect() {
  const [width, height] = dimensionKeys().map(key => Number(values[key]))
  if (!Number.isFinite(width) || !Number.isFinite(height) || width <= 0 || height <= 0) return ''
  if (width === height) return '1'
  return aspectOptions.slice(2).find(([key]) => {
    const ratio = Number(key)
    const difference = Math.abs(height - width * ratio)
    return difference < 0.0001 ||
      (width % 8 === 0 && height % 8 === 0 && difference <= 4 * (1 + ratio) + 0.0001)
  })?.[0] || ''
}

// 手动编辑时同步可见文字、原生值和无障碍勾选状态，不重新渲染输入框。
function updateAspectSelector() {
  const field = $('aspect')
  if (!field) return
  field.value = currentAspect()
  const box = field.closest('[data-selectbox]')
  box.querySelector('.select-trigger span').textContent = field.selectedOptions[0].textContent
  box.querySelectorAll('[data-choice]').forEach(choice =>
    choice.setAttribute('aria-selected', String(choice.dataset.choice === field.value)))
}

// 构造下拉框，键值保持版本信息。
function select(id, options, current = '') {
  const value = options.find(([k]) => String(k) === String(current)) || options[0]
  return `<div class="selectbox" data-selectbox>
    <select hidden id="${esc(id)}" aria-label="${esc(id)}">${options.map(([k,v]) => `<option value="${esc(k)}" ${String(k)===String(value?.[0])?'selected':''}>${esc(v)}</option>`).join('')}</select>
    <button type="button" class="select-trigger" aria-label="${esc(id)}" aria-haspopup="listbox" aria-expanded="false" aria-controls="${esc(id)}-menu"><span>${esc(value?.[1])}</span><svg aria-hidden="true" viewBox="0 0 16 16"><path d="m4 6 4 4 4-4"/></svg></button>
    <div class="select-menu" role="listbox" id="${esc(id)}-menu" hidden>${options.map(([k,v]) => `<button type="button" role="option" aria-selected="${String(k)===String(value?.[0])}" data-choice="${esc(k)}" tabindex="-1">${esc(v)}<span aria-hidden="true">✓</span></button>`).join('')}</div></div>`
}

// 自定义选择器保留表单值与原输入处理器；支持键盘、焦点及 Escape。
function closeMenus(except = null) {
  document.querySelectorAll('[data-selectbox]').forEach(box => {
    if (box === except) return
    box.querySelector('.select-menu').hidden = true
    box.querySelector('.select-trigger').setAttribute('aria-expanded','false')
  })
}
function toggleMenu(box, open) {
  closeMenus(box)
  const trigger = box.querySelector('.select-trigger')
  const menu = box.querySelector('.select-menu')
  menu.hidden = !open
  trigger.setAttribute('aria-expanded', String(open))
  if (open) (menu.querySelector('[aria-selected="true"]') || menu.querySelector('button'))?.focus()
  else trigger.focus()
}
function chooseOption(box, choice) {
  const el = box.querySelector('select')
  const trigger = box.querySelector('.select-trigger')
  el.value = choice.dataset.choice
  trigger.querySelector('span').textContent = el.selectedOptions[0].textContent
  box.querySelectorAll('[data-choice]').forEach(x => x.setAttribute('aria-selected', String(x === choice)))
  toggleMenu(box, false)
  el.dispatchEvent(new Event('input', { bubbles: true }))
}
function dropdownClick(event) {
  const box = event.target.closest('[data-selectbox]')
  if (!box) return closeMenus()
  const choice = event.target.closest('[data-choice]')
  if (choice) { event.preventDefault(); return chooseOption(box, choice) }
  if (event.target.closest('.select-trigger')) toggleMenu(box, box.querySelector('.select-menu').hidden)
}
function dropdownKey(event) {
  const box = event.target.closest('[data-selectbox]')
  if (!box) return
  const menu = box.querySelector('.select-menu')
  if (event.key === 'Escape' && !menu.hidden) {
    event.preventDefault()
    event.stopPropagation()
    toggleMenu(box, false)
  } else if (event.key === 'Tab') closeMenus()
  else if (['ArrowDown','ArrowUp','Home','End'].includes(event.key)) {
    event.preventDefault()
    if (menu.hidden) return toggleMenu(box, true)
    const options = [...menu.querySelectorAll('button')]
    const i = options.indexOf(document.activeElement)
    const next = event.key === 'Home' ? 0 : event.key === 'End' ? options.length-1 : Math.max(0, Math.min(options.length-1, i+(event.key==='ArrowDown'?1:-1)))
    options[next]?.focus()
  }
}

// 文件选择本身仍允许输入；搜索建议采用相同的非原生菜单。
function assetInput(key, value, list, attr) {
  const id = 'asset-' + key.replaceAll(/[^a-zA-Z0-9_-]/g,'-')
  return `<div class="asset-picker" data-asset-picker="${list}">
    <input id="${id}" ${attr} value="${esc(value)}" type="text" autocomplete="off" aria-autocomplete="list" aria-controls="${id}-options" aria-expanded="false">
    <button type="button" class="asset-toggle" aria-label="浏览可用文件">⌄</button>
    <div role="listbox" class="asset-menu" id="${id}-options" hidden></div>
  </div>`
}
function closeAssets(except = null) {
  document.querySelectorAll('[data-asset-picker]').forEach(box => {
    if (box === except) return
    box.querySelector('.asset-menu').hidden = true
    box.querySelector('input').setAttribute('aria-expanded','false')
  })
}
function openAssets(box, all = false) {
  closeAssets(box)
  closeMenus()
  const field = box.querySelector('input')
  const menu = box.querySelector('.asset-menu')
  const matches = (assetLists[box.dataset.assetPicker] || []).filter(x => all || x.toLowerCase().includes(field.value.toLowerCase())).slice(0,100)
  menu.innerHTML = matches.length ? matches.map(x => `<button type="button" data-asset-value="${esc(x)}" role="option">${esc(x)}</button>`).join('') : '<small>没有匹配文件，请输入名称搜索</small>'
  menu.hidden = false
  field.setAttribute('aria-expanded','true')
}
function assetClick(event) {
  const box = event.target.closest('[data-asset-picker]')
  if (!box) return closeAssets()
  const choice = event.target.closest('[data-asset-value]')
  const field = box.querySelector('input')
  if (choice) {
    field.value = choice.dataset.assetValue
    closeAssets()
    field.dispatchEvent(new Event('input', { bubbles: true }))
    closeAssets()
    if (field.dataset.param.endsWith('/lora_name') || field.dataset.param.endsWith('/lora')) render()
    else field.focus()
  } else if (event.target.closest('.asset-toggle')) openAssets(box,true)
}
function assetKey(event) {
  const box = event.target.closest('[data-asset-picker]')
  if (!box) return
  const field = box.querySelector('input')
  const menu = box.querySelector('.asset-menu')
  if (event.key === 'Escape' && !menu.hidden) {
    event.preventDefault();event.stopPropagation();closeAssets();field.focus()
  } else if (event.key === 'Tab') closeAssets()
  else if (['ArrowDown','ArrowUp'].includes(event.key)) {
    event.preventDefault()
    if (menu.hidden) openAssets(box,true)
    const opts = [...menu.querySelectorAll('button')]
    const i = opts.indexOf(document.activeElement)
    opts[Math.max(0, Math.min(opts.length-1,i+(event.key==='ArrowDown'?1:-1)))]?.focus()
  }
}

// 按编号与版本定位单一记录。
function ref(r) {
  return r.id + '@' + r.rev
}

// 列出每项当前有效版本。
function latest(kind) {
  return state.records.filter(
    (r, i, a) =>
      r.kind === kind &&
      a.findIndex((x) => x.id === r.id) === i &&
      !r.data.archived,
  )
}

// 拉取指定版本的完整元数据。
async function read(key) {
  const [id, rev] = key.split('@')
  return api('record', { id, rev: Number(rev) })
}

// ComfyUI health is independent of workflow validation and result polling.
let comfyStatus = null, comfyChecking = false
function paintComfy(status) {
  const prior=comfyStatus
  comfyStatus=status
  const badge=$('comfyConnection').querySelector('.connection-badge')
  if(prior && badge && prior.state===status.state && prior.version===status.version && prior.can_restart===status.can_restart) {
    badge.title=status.checked || ''
    return
  }
  const labels={connected:'已连接',starting:'启动中',unresponsive:'接口无响应',offline:'已断开',unknown:'检测失败'}
  $('comfyConnection').innerHTML=`<span class="connection-badge" data-connection-state="${esc(status.state)}" title="${esc(status.checked || '')}">ComfyUI · ${esc(labels[status.state] || '检测中')}${status.version?' '+esc(status.version):''}</span>${btn('checkComfy','重新检测','','quiet')}${status.can_restart?btn('recoverComfy','启动 / 重启','','quiet'):''}`
}
// LoRA/reference lists are unavailable during a cold start. Retry once the
// connection is healthy, without exposing transport errors as startup toasts.
async function refreshAssets(force = false) {
  if (!force && (assetsReady || assetsRequest || comfyStatus?.state !== 'connected')) return
  // A manual refresh must start after any in-flight poll so it cannot reuse an
  // older response, e.g. after the user copied a new file to ComfyUI/models/loras.
  while (assetsRequest) {
    try { await assetsRequest } catch {}
    if (!force) return
  }
  const request = api('assets')
  assetsRequest = request
  try {
    const lists = await request
    if (!Array.isArray(lists.loras) || !Array.isArray(lists.images)) throw Error('模型列表返回格式异常')
    if (force || comfyStatus?.state === 'connected') {
      assetLists = {sources: lists.images, loras: lists.loras}
      assetsReady = true
    }
    return lists
  } catch (error) {
    if (force) throw error
    // The next health poll retries; manually entered reference paths still work.
  } finally {if(assetsRequest===request)assetsRequest=null}
}
async function refreshComfy() {
  if(comfyChecking) return
  comfyChecking=true
  try {
    const status = await api('comfy-status')
    if (status.state !== 'connected') assetsReady = false
    paintComfy(status)
    if (status.state === 'connected') refreshAssets()
  }
  catch(error) {
    assetsReady = false
    paintComfy({state:'unknown',can_restart:false})
  }
  finally {comfyChecking=false}
}
// 刷新本机索引，不覆盖编辑中的配置。
let previousJobs
async function sync(light = false) {
  const incoming=await api(light?'progress':'state')
  state={...state,...incoming}
  const size = state.art
    .filter((a) => a.status !== '已删除')
    .reduce((s, a) => s + a.size, 0)
  $('meter').textContent =
    `作品 ${state.art.filter((a) => a.status !== '已删除').length} 张　·　${(size / 1048576).toFixed(2)} MB　·　队列 ${state.jobs.filter((j) => ['运行', '排队'].includes(j.state)).length}`
  if (light && $('jobs')) {
    const markup = jobs()
    if (markup !== previousJobs) {
      $('jobs').innerHTML = markup
      previousJobs = markup
    }
  }
  if (light) {refreshWorkbenchResults(); refreshSnapshotQueue(); if(selected===4) refreshCandidates()}
}

// 读取原图配置或固定的历史快照。
async function load(name, config = null, binding = null, restore = !config, preservePromptFold = false) {
  // A saved full combination or draft keeps the topology it was created with.
  const draft = restore ? readDrafts()[name] : null
  const prior = config || draft?.config
  let next
  if (prior) {
    try { next = await api('catalog', {name, [layoutKey(name)]:prior[layoutKey(name)] || animaEmptyLayout()}) }
    catch (error) { if (config) throw error; next = await api('catalog', {name}) }
  } else next = await api('catalog', {name})
  if (draft?.config) draft.config=upgradeKreaTriggers(draft.config,next)
  config=upgradeKreaTriggers(config,next)
  const restored = validDraft(draft,next)
  if (!config && draft && !restored) next=await api('catalog',{name})
  const [restoredTopic,restoredCombo] = restored
    ? await Promise.all([restoreBinding(draft.topic,['topic']),restoreBinding(draft.combo,['full','lora'])])
    : [null,null]
  if (restored) config = draft.config
  if (
    config &&
    name === 'Anima' &&
    !Object.hasOwn(config.values, 'reference/enabled')
  ) {
    config.values = {
      ...next.values,
      ...config.values,
      'reference/enabled': false,
    }
  }
  if (config && config.version !== next.version)
    throw Error('旧版配置与当前工作流不一致')
  if (!validCompositionBoost(config?.composition_boost,name)) throw Error('构图强化配置格式无效')
  if (!validPositiveSlots(config?.positive_slots,name)) throw Error('正向提示词槽位格式无效')
  const keepFold=preservePromptFold&&spec?.name===name
  const priorCollapse=keepFold?[...positiveSlotCollapsed]:[]
  const priorLibraryFold=animaLibraryCollapsed, priorBoostFold=compositionBoostCollapsed
  spec = next
  values = structuredClone(config?.values || spec.values)
  positiveSlots = normalizePositiveSlots(config?.positive_slots)
  const library=config?.positive_slots?.find(slot=>slot?.kind===animaLibraryKind)
  animaLibrarySlot=defaultAnimaLibrarySlot()
  if(name==='Anima'&&library)Object.assign(animaLibrarySlot,{text:library.text,enabled:library.enabled})
  animaLibraryCollapsed=name==='Anima'&&(keepFold?priorLibraryFold:restored&&draft.animaLibraryCollapsed===true)
  compositionBoost=defaultCompositionBoost()
  if(name==='Anima'&&config?.composition_boost)Object.assign(compositionBoost,config.composition_boost)
  compositionBoostCollapsed=keepFold?priorBoostFold:!(name==='Anima'&&restored&&draft.compositionBoostCollapsed===false)
  // 折叠只属于工作台草稿，不改变组合内容或生成快照。
  const savedCollapse = keepFold ? priorCollapse : restored && Array.isArray(draft.positiveSlotCollapsed) ? draft.positiveSlotCollapsed : []
  positiveSlotCollapsed = positiveSlots.map((_,i)=>savedCollapse[i] === true)
  seedModes = restoreSeedModes(config,spec)
  for (const key of seeds[name]) values[key] = effectiveSeed(key)
  overwriteUpscale = name === "Anima" && Boolean(values["2189/switch"]) && restored && config?.overwrite_upscale === true
  fields = values[studio] ? JSON.parse(values[studio]) : []
  topic = restored ? restoredTopic : binding
  loadedCombo = restored ? restoredCombo : null
  if (restore) {
    Object.assign(form, defaultForm)
    if (restored && draft.form && typeof draft.form === 'object') {
      for (const key of Object.keys(defaultForm)) {
        const value = draft.form[key]
        if (typeof value === 'string' || (key === 'count' && typeof value === 'number')) form[key] = value
      }
    }
  }
  selected = 0
  render()
  if (draft && !restored) note('\u5de5\u4f5c\u6d41\u5df2\u53d8\u66f4\u6216\u8349\u7a3f\u4e0d\u517c\u5bb9\uff0c\u5df2\u52a0\u8f7d\u539f\u59cb\u914d\u7f6e\u3002')
}

// 生成可保存的完整配置，保留未显示字段。
function config() {
  if (fields.length) values[studio] = JSON.stringify(fields)
  const snapshotValues = normalizedValues(values)
  for (const key of seeds[spec.name]) snapshotValues[key] = effectiveSeed(key)
  if (fields.length) snapshotValues[studio] = JSON.stringify(fields.map(f=>({...f,text:withTrailingComma(f.text)})))
  return { name: spec.name, version: spec.version, values:snapshotValues, seed_modes:{...seedModes}, positive_slots: configPositiveSlots(), ...(spec.name==='Anima'?{composition_boost:{enabled:compositionBoost.enabled,positive:withTrailingComma(compositionBoost.positive),negative:withTrailingComma(compositionBoost.negative)}}:{}), [layoutKey(spec.name)]:spec[layoutKey(spec.name)], overwrite_upscale: spec.name === "Anima" && Boolean(values["2189/switch"]) && overwriteUpscale }
}

// 将原节点值映射为可编辑控件。
function input(key, label, large = false) {
  const v = values[key]
  const disabled =
    spec.name === 'Anima' &&
    !values['2140/value'] &&
    ['2131/use_refine', '2141/value', '2142/value', '2143/value'].includes(key)
  const list = key.endsWith('/image')
    ? 'sources'
    : key.endsWith('/lora_name') || key.endsWith('/lora')
      ? 'loras'
      : ''
  const attr = `data-param="${esc(key)}" ${disabled ? 'disabled' : ''}`
  if (key === '1744/image' || key === '2117/image')
    return `<label>${esc(label)}${assetInput(key,v,'sources',attr)}<input type="file" data-upload="${esc(key)}" accept="image/png,image/jpeg,image/webp"></label>`
  if (list) return `<label>${esc(label)}${assetInput(key,v,list,attr)}</label>`
  if (typeof v === 'boolean')
    return `<label class="switch">${esc(label)}<input ${attr} type="checkbox" ${v ? 'checked' : ''}></label>`
  const num = typeof v === 'number' || v === null
  return `<label>${esc(label)}${large ? `<textarea class="hero" ${attr}>${esc(v)}</textarea>` : `<input ${attr} type="${num ? 'number' : 'text'}" step="any" value="${esc(v)}" placeholder="${num ? '随机' : ''}">`}</label>`
}

function customSeedInput(key, i) {
  if (seedModes[key]!=='custom') return ''
  const label=i?'二采种子':'种子'
  return `<input data-param="${esc(key)}" type="number" min="0" max="${Number.MAX_SAFE_INTEGER}" step="1" aria-label="${label}数值" value="${esc(values[key])}" placeholder="输入种子">`
}
function seedControl(key,i) {
  const label=i?'二采种子':spec.name==='Krea2'?'首采种子':'种子'
  return `<div class="seed-control"><label>${label}${select('seedMode'+i,seedChoices,seedModes[key])}</label><div id="seedValue${i}">${customSeedInput(key,i)}</div></div>`
}
function setSeedMode(i,mode) {
  const key=seeds[spec.name][i]
  if (!key || !seedChoices.some(([choice])=>choice===mode)) return
  seedModes[key]=mode
  values[key]=effectiveSeed(key)
  $('seedValue'+i).innerHTML=customSeedInput(key,i)
  saveWorkbench()
}

// 生成 Studio 原始字段，保留文本和启停状态。
function field(f, i) {
  return `<div><label class="switch"><span>${esc(f.label)} · ${f.pane === 'negative' ? '负向' : '正向'} ${i + 1}</span><input type="checkbox" data-enable="${i}" ${f.enabled ? 'checked' : ''}></label>
  <textarea class="${f.pane === 'positive' ? 'hero' : ''}" aria-label="${esc(f.label)}" data-field="${i}">${esc(f.text)}</textarea></div>`
}

// 槽位独立命名和启停，不改变原生提示词字段。
function positiveSlotLabel(slot, i) {
  return slot.name.trim() || '正向槽位 '+(i+1)
}
function positiveSlotFoldLabel(i, collapsed) {
  return (collapsed?'展开':'收起') + '正向槽位 ' + (i+1)
}
function splitAnimaPickerTags(value) {
  const tags=[];let start=0,depth=0,escaped=false
  for(let i=0;i<value.length;i++){
    const ch=value[i]
    if(escaped){escaped=false;continue}
    if(ch==='\\'){escaped=true;continue}
    if(ch==='(')depth++
    else if(ch===')'&&depth>0)depth--
    else if(!depth&&(',\n，'.includes(ch))){tags.push(value.slice(start,i).trim());start=i+1}
  }
  tags.push(value.slice(start).trim())
  return tags.filter(Boolean)
}

function openAnimaPicker() {
  const target=$('animaLibraryText')
  if(spec.name!=='Anima'||!target||target.disabled||target.readOnly)return
  const nonce=Array.from(crypto.getRandomValues(new Uint8Array(16)),n=>n.toString(16).padStart(2,'0')).join('')
  const dialog=document.createElement('dialog')
  dialog.className='anima-picker-dialog'
  dialog.setAttribute('aria-label','Anima 提示词库')
  const close=document.createElement('button')
  close.type='button';close.textContent='返回'
  const notice=document.createElement('span')
  notice.textContent='本机 Anima-Tools · 收藏与我的 Tag 仅读，部分预览可能不可用'
  const toolbar=document.createElement('div')
  toolbar.className='anima-picker-toolbar';toolbar.append(notice,close)
  const frame=document.createElement('iframe')
  frame.title='Anima-Tools';frame.sandbox='allow-scripts allow-same-origin allow-modals'
  frame.src='/anima-picker.html#'+nonce
  dialog.append(toolbar,frame);document.body.append(dialog)
  const receive=event=>{
    const message=event.data
    if(event.origin!==location.origin||event.source!==frame.contentWindow||message?.source!=='hueloom-anima-picker'||message.nonce!==nonce)return
    if(message.type==='apply'&&typeof message.text==='string'&&message.text.length<=100000&&target.isConnected&&spec.name==='Anima'){
      const tokens=splitAnimaPickerTags(stripAtTriggerTags(message.text,true))
      const present=new Set(splitAnimaPickerTags(target.value).map(tag=>tag.toLowerCase()))
      const additions=tokens.filter(tag=>{const n=tag.toLowerCase();if(present.has(n))return false;present.add(n);return true})
      if(additions.length){
        target.value=withTrailingComma([withTrailingComma(target.value),additions.join(', ')].filter(Boolean).join(' '))
        target.dispatchEvent(new InputEvent('input',{bubbles:true,inputType:'insertText'}))
      }
    }
    if(message.type==='apply'||message.type==='cancel')dialog.close()
  }
  window.addEventListener('message',receive)
  dialog.addEventListener('close',()=>{window.removeEventListener('message',receive);dialog.remove();if(target.isConnected)(target.hidden?document.querySelector('[data-op="animaPicker"]'):target)?.focus({preventScroll:true})},{once:true})
  close.onclick=()=>dialog.close()
  HueDialog.bindBackdrop(dialog)
  dialog.showModal()
}

function animaLibraryMarkup() {
  const slot=animaLibrarySlot,collapsed=animaLibraryCollapsed
  return `<div class="prompt-slot anima-library-slot" data-enabled="${slot.enabled}">
    <div class="prompt-slot-head">
      <button type="button" class="quiet prompt-slot-fold" data-op="toggleAnimaLibrary" aria-controls="animaLibraryText" aria-expanded="${!collapsed}" aria-label="${collapsed?'展开':'收起'}提示词库">${collapsed?'▶':'▼'}</button>
      <b class="anima-library-name">提示词库</b>
      <label class="prompt-slot-toggle">启用<input type="checkbox" data-library-enabled aria-label="启用提示词库" ${slot.enabled?'checked':''}></label>
      <button type="button" class="quiet" data-op="clearAnimaLibrary">清空</button>
      ${btn('animaPicker','选词','','quiet')}
    </div><textarea id="animaLibraryText" aria-label="提示词库" data-library-slot ${collapsed?'hidden':''}>${esc(slot.text)}</textarea>
  </div>`
}
function toggleAnimaLibrary() {
  animaLibraryCollapsed=!animaLibraryCollapsed
  const folded=animaLibraryCollapsed,button=document.querySelector('[data-op="toggleAnimaLibrary"]')
  $('animaLibraryText').hidden=folded
  button.setAttribute('aria-expanded',String(!folded))
  button.setAttribute('aria-label',(folded?'展开':'收起')+'提示词库')
  button.textContent=folded?'▶':'▼'
  saveWorkbench()
}
function clearAnimaLibrary() {
  const textarea=$('animaLibraryText')
  if(!textarea)return
  textarea.value=''
  textarea.dispatchEvent(new InputEvent('input',{bubbles:true,inputType:'insertText'}))
}

function compositionBoostMarkup() {
  const boost=compositionBoost,folded=compositionBoostCollapsed
  return `<div class="prompt-slot composition-boost-slot" data-enabled="${boost.enabled}">
    <div class="prompt-slot-head">
      <button type="button" class="quiet prompt-slot-fold" data-op="toggleCompositionBoost" aria-controls="compositionBoostFields" aria-expanded="${!folded}" aria-label="${folded?'展开':'收起'}构图强化">${folded?'▶':'▼'}</button>
      <b class="anima-library-name">构图强化</b>
      <label class="prompt-slot-toggle">启用<input type="checkbox" data-composition-enabled aria-label="启用构图强化" ${boost.enabled?'checked':''}></label>
    </div>
    <div id="compositionBoostFields" ${folded?'hidden':''}>
      <label>正向<textarea data-composition-prompt="positive" aria-label="构图强化正向">${esc(boost.positive)}</textarea></label>
      <label>负向<textarea data-composition-prompt="negative" aria-label="构图强化负向">${esc(boost.negative)}</textarea></label>
    </div>
  </div>`
}
function toggleCompositionBoost() {
  compositionBoostCollapsed=!compositionBoostCollapsed
  const folded=compositionBoostCollapsed,button=document.querySelector('[data-op="toggleCompositionBoost"]')
  $('compositionBoostFields').hidden=folded
  button.setAttribute('aria-expanded',String(!folded))
  button.setAttribute('aria-label',(folded?'展开':'收起')+'构图强化')
  button.textContent=folded?'▶':'▼'
  saveWorkbench()
}

function positiveSlotsMarkup() {
  return positiveSlots.map((slot,i) => {
    const collapsed = positiveSlotCollapsed[i]
    return `<div class="prompt-slot" data-enabled="${slot.enabled}">
    <div class="prompt-slot-head"><button type="button" class="quiet prompt-slot-fold" data-op="togglePositiveSlot" data-key="${i}" aria-controls="positiveSlot${i}" aria-expanded="${!collapsed}" aria-label="${positiveSlotFoldLabel(i,collapsed)}" title="${positiveSlotFoldLabel(i,collapsed)}">${collapsed?'▸':'▾'}</button><input class="prompt-slot-name" type="text" data-positive-slot-name="${i}" aria-label="槽位 ${i+1} 名称" placeholder="正向槽位 ${i+1}" value="${esc(slot.name)}">
      <label class="prompt-slot-toggle">启用<input type="checkbox" data-positive-slot-enabled="${i}" aria-label="启用槽位 ${i+1}" ${slot.enabled?'checked':''}></label>
      <button type="button" class="quiet" data-op="removePositiveSlot" data-key="${i}" aria-label="移除正向槽位 ${i+1}">移除</button>
    </div><textarea id="positiveSlot${i}" aria-label="${esc(positiveSlotLabel(slot,i))}" data-positive-slot="${i}" ${collapsed?'hidden':''}>${esc(slot.text)}</textarea></div>`
  }).join('')
    + btn('addPositiveSlot','＋ 新增正向槽位','','quiet')
}
function positiveSlotsPanel() {
  return (spec.name==='Anima'?animaLibraryMarkup():'')+'<div id="positiveSlots" class="positive-slots">'+positiveSlotsMarkup()+'</div>'
}
function togglePositiveSlot(index) {
  if (!Number.isInteger(index) || index < 0 || index >= positiveSlots.length) return
  const collapsed = positiveSlotCollapsed[index] = !positiveSlotCollapsed[index]
  const textarea = $('positiveSlot'+index)
  const button = $('positiveSlots').querySelector('[data-op="togglePositiveSlot"][data-key="'+index+'"]')
  textarea.hidden = collapsed
  button.setAttribute('aria-expanded',String(!collapsed))
  button.setAttribute('aria-label',positiveSlotFoldLabel(index,collapsed))
  button.title = positiveSlotFoldLabel(index,collapsed)
  button.textContent = collapsed?'▸':'▾'
  saveWorkbench()
}
function changePositiveSlots(index) {
  if (index === null) {
    positiveSlots.push({name:'',text:'',enabled:true})
    positiveSlotCollapsed.push(false)
  }
  else {
    if (!Number.isInteger(index) || index < 0 || index >= positiveSlots.length) return
    positiveSlots.splice(index,1)
    positiveSlotCollapsed.splice(index,1)
  }
  saveWorkbench()
  $('positiveSlots').innerHTML = positiveSlotsMarkup()
  const focusIndex = index === null ? positiveSlots.length - 1 : Math.min(index,positiveSlots.length - 1)
  if (focusIndex >= 0) {
    const target = positiveSlotCollapsed[focusIndex]
      ? $('positiveSlots').querySelector('[data-op="togglePositiveSlot"][data-key="'+focusIndex+'"]')
      : $('positiveSlot'+focusIndex)
    target.focus({preventScroll:true})
  }
  else $('positiveSlots').querySelector('[data-op="addPositiveSlot"]').focus({preventScroll:true})
}

// 区分两套卡片的数据契约。
function keys(card) {
  return (
    spec.name === 'Anima'
      ? ['enabled', 'lora_name', 'strength', 'trigger_words']
      : ['on', 'lora', 'strength', 'trigger_words']
  ).map((k) => card.id + '/' + k)
}

// 参考图始终来自真实节点元数据；缩略图按需加载，点击查看原图。
function references(files, kind, label='参考图') {
  const unique = [...new Set(files || [])]
  if (!unique.length) return '<small class="empty-ref">暂无参考图</small>'
  return `<div class="ref-gallery"><small>${esc(label)} · ${unique.length} 张</small><div class="ref-strip">${unique.map((file,i) => {
    const url = '/media/' + kind + '/' + encodeURIComponent(file)
    return `<a href="${url}" data-image-preview aria-haspopup="dialog" title="查看第 ${i+1} 张原图"><img loading="lazy" decoding="async" alt="${esc(label)} ${i+1}" src="${url}?thumb=true"></a>`
  }).join('')}</div></div>`
}
function cardName(c) {
  return latest('setting').find(r=>r.data.name===aliasSetting)?.data.aliases?.[spec.name+':'+c.id] || String(values[keys(c)[1]] || '').split('\\').pop().replace(/\.safetensors$/i,'')
}
function refsFor(c, file) {
  return c.ref_profiles?.[file] || (file===spec.values[keys(c)[1]]?c.refs:[])
}

function managedReferenceStrip(refs, kind, keyFor, ops) {
  return refs.length ? `<div class="ref-gallery"><small>参考图 · ${refs.length} 张（首张封面）</small><div class="ref-strip">${refs.map((image,index)=>{
    const url='/media/'+kind+'/'+encodeURIComponent(image)
    return `<div class="managed-reference"><a href="${url}" data-image-preview aria-haspopup="dialog" title="查看参考图 ${index+1}"><img loading="lazy" decoding="async" alt="参考图 ${index+1}" src="${url}?thumb=true"></a><div class="ref-actions">${index===0?'<small class="ref-cover">封面</small>':btn(ops.cover,'设封面',keyFor(image),'quiet')}${btn(ops.replace,'替换',keyFor(image),'quiet')}${btn(ops.remove,'移除',keyFor(image),'quiet')}</div></div>`
  }).join('')}</div></div>`:'<small class="empty-ref">暂无参考图</small>'
}
function managedCardReferences(c) {
  const file=values[keys(c)[1]]
  const refs=[...new Set(refsFor(c,file)||[])]
  const strip=managedReferenceStrip(refs,'anima_cards',image=>JSON.stringify([c.id,file,image]),
    {cover:'coverAnimaRef',replace:'replaceAnimaRef',remove:'removeAnimaRef'})
  return `<div class="card-ref-management">${strip}
  <div class="ref-upload-row">${btn('uploadAnimaRefs','＋ 上传参考图',c.id,'quiet')}${btn('galleryAnimaRefs','从作品图库选择',c.id,'quiet')}<small>支持多选</small><input type="file" hidden data-anima-ref-upload="${esc(c.id)}" accept="image/jpeg,image/png,image/webp" multiple></div></div>`
}
function managedComboReferences(r) {
  const key=ref(r)
  const refs=[...new Set(r.refs||[])]
  const strip=refs.length || r.refs_custom ? managedReferenceStrip(refs,'anima_combo_examples',image=>JSON.stringify([key,image]),
    {cover:'coverComboRef',replace:'replaceComboRef',remove:'removeComboRef'}) : comboReferences(r)
  return `<div class="card-ref-management combo-ref-management" data-combo-ref-key="${esc(key)}">${strip}
  <div class="ref-upload-row">${btn('uploadComboRefs','＋ 上传参考图',key,'quiet')}${btn('galleryComboRefs','从作品图库选择',key,'quiet')}<small>支持多选，仅影响预览</small><input type="file" hidden data-combo-ref-upload="${esc(key)}" accept="image/jpeg,image/png,image/webp" multiple></div></div>`
}

function filterAnimaModels() {
  const select=$('animaModel'), search=$('animaModelSearch')
  if(!select || !search)return
  const q=search.value.toLowerCase()
  for(const option of select.options)option.hidden=!option.value.toLowerCase().includes(q)
  const first=[...select.options].find(option=>!option.hidden)
  if(!select.selectedOptions.length || select.selectedOptions[0]?.hidden) select.value=first?.value || ''
  const confirm=$('modal').querySelector('[data-op="confirmAddAnimaCard"]')
  if(confirm)confirm.disabled=!select.value
  const list=$('animaModelList')
  if(list){
    list.innerHTML=[...select.options].filter(option=>!option.hidden).map(option=>
      '<button type="button" role="option" aria-selected="'+(option.value===select.value)+'" tabindex="'+(option.value===select.value?'0':'-1')+'" data-op="chooseAnimaModel" data-key="'+esc(option.value)+'">'+esc(option.value)+'</button>'
    ).join('')||'<small class="sub">暂无匹配模型</small>'
    list.onkeydown=event=>{
      const options=[...list.querySelectorAll('[role="option"]')],i=options.indexOf(document.activeElement)
      if(!['ArrowDown','ArrowUp','Home','End'].includes(event.key)||!options.length)return
      event.preventDefault()
      const next=event.key==='Home'?0:event.key==='End'?options.length-1:Math.max(0,Math.min(options.length-1,i+(event.key==='ArrowDown'?1:-1)))
      options.forEach((o,index)=>o.tabIndex=index===next?0:-1)
      options[next].focus()
    }
  }
}

async function refreshLoras() {
  const modalSelect=$('animaModel')
  const message=$('animaModelStatus')
  if(message)message.textContent='正在从 ComfyUI 服务读取模型列表…'
  const old=modalSelect?.value
  try {
    const lists=await refreshAssets(true)
    if(!lists)return
    if(modalSelect && modalSelect.isConnected){
      modalSelect.innerHTML=assetLists.loras.map(file=>`<option value="${esc(file)}">${esc(file)}</option>`).join('')
      if(old && assetLists.loras.includes(old))modalSelect.value=old
      filterAnimaModels()
      message.textContent=`已从 ComfyUI 刷新 · ${assetLists.loras.length} 个 LoRA`
    }else note(`已从 ComfyUI 刷新 ${assetLists.loras.length} 个 LoRA`)
    return lists
  }catch(error){
    if(message?.isConnected)message.textContent='刷新失败，保留上次列表：'+error.message
    else note('刷新 LoRA 失败：'+error.message)
  }
}

async function importAnimaLoras() {
  const button=$('modal').querySelector('[data-op="importAnimaLoras"]')
  const status=$('animaModelStatus')
  const select=$('animaModel')
  if(!button)return
  try {
    status.textContent='请在 Windows 文件选择器中选择 LoRA（可多选）…'
    const plan=await api('lora-import-select')
    if(plan.cancelled){status.textContent='已取消选择';return}
    const summary=plan.files.map(item=>item.source).join('\n')
    const accepted=select.isConnected && $('modal').open &&
      await HueDialog.confirm('将以下 '+plan.files.length+' 个模型剪切移动到：\n'+plan.target+'\n\n'+summary+'\n\n移动后原路径不保留副本；同名文件不会覆盖。',
      {title:'确认移动 LoRA 模型',confirmLabel:'剪切移动',danger:true})
    const result=await api('lora-import-confirm',{token:plan.token,confirmed:!!accepted})
    if(result.cancelled){if(status.isConnected)status.textContent='已取消移动';return}
    const lists=await refreshLoras()
    if(select.isConnected && $('modal').open){
      const first=result.moved.find(name=>assetLists.loras.includes(name))
      if(first){$('animaModelSearch').value='';filterAnimaModels();select.value=first;filterAnimaModels()}
      status.textContent='已移动 '+result.moved.length+' 个 LoRA'+(lists?'，模型列表已刷新':'，模型列表刷新失败，请重试')+
        (result.failed.length?'；'+result.failed.length+' 个失败，详见提示':'')
    }
    if(result.failed.length) await HueDialog.alert(result.failed.map(item=>item.name+'：'+item.error).join('\n'),{title:'部分文件未完成移动'})
  }catch(error){
    if(status?.isConnected)status.textContent='导入失败：'+error.message
    else note('导入失败：'+error.message)
  }finally{if(button.isConnected)button.disabled=false}
}

async function addAnimaCard(group) {
  sheet('新增 '+group,`<p class="sub">从本机模型库选择。默认关闭，不改变已有卡片加载顺序或采样链。</p>
    <div class="bar">${btn('refreshLoras','刷新 LoRA 列表','','quiet')}<small id="animaModelStatus" role="status">正在读取模型列表…</small></div>
    <div class="lora-import"><div><strong>从本机导入 LoRA</strong><small>选择 .safetensors / .sft 模型，确认后剪切到 ComfyUI 的 loras 目录。</small></div>${btn('importAnimaLoras','打开文件资源管理器','','quiet')}</div>
    <label>搜索模型<input id="animaModelSearch" placeholder="输入文件名筛选"></label>
    <label>LoRA 模型<select hidden id="animaModel">${assetLists.loras.map(file=>`<option value="${esc(file)}">${esc(file)}</option>`).join('')}</select></label><div id="animaModelList" class="model-option-list" role="listbox" aria-label="LoRA 模型"></div>
    ${btn('confirmAddAnimaCard','新增卡片',group,'primary')}`)
  filterAnimaModels()
  await refreshLoras()
}

async function mutateAnimaLayout(action, details) {
  if (!spec || animaEditBusy || generating) throw Error('当前有操作正在执行，请稍后')
  if (JSON.stringify(spec[layoutKey(spec.name)])!==JSON.stringify(spec.default_layout) && !await HueDialog.confirm('当前打开的是历史组合布局。新增、移除或排序将把当前布局保存为新的默认布局；其他组合快照保持不变。',{title:'更新默认 LoRA 布局',confirmLabel:'继续'}))return
  const original = spec
  animaEditBusy = true
  try {
    const result = await api('anima-card-edit',{action,...details,config:config(),default_layout:spec.default_layout})
    if (spec!==original) { note('布局已保存，下次载入对应工作流时生效'); return }
    spec = result.catalog
    values = result.config.values
    fields = values[studio] ? JSON.parse(values[studio]) : []
    if (action!=='move') loadedCombo=null
    if ($('modal').open) $('modal').close()
    render()
    saveWorkbench()
    note(action==='add'?'LoRA 卡片已新增，默认关闭':action==='delete'?'已移除节点，模型文件未删除':'显示顺序已保存，执行接线未变')
  } finally { animaEditBusy=false }
}

function readReferenceFile(file) {
  return new Promise((resolve,reject)=>{
    const reader = new FileReader()
    reader.onerror = ()=>reject(Error('读取参考图失败'))
    reader.onload = ()=>resolve(String(reader.result).split(',')[1])
    reader.readAsDataURL(file)
  })
}

async function updateAnimaRefs(action,id,file,target,files=[],galleryIds=[]) {
  if (!spec || animaEditBusy || generating) throw Error('当前有操作正在执行，请稍后')
  const c=spec.cards.find(card=>card.id===id)
  if (!c || values[keys(c)[1]]!==file) throw Error('LoRA 已切换，请重新操作')
  if (files.length>20 || files.some(f=>f.size>10*1024*1024) || files.reduce((n,f)=>n+f.size,0)>40*1024*1024)
    throw Error('最多20张，单张10 MB、总计40 MB')
  const original=spec
  animaEditBusy=true
  try {
    const gallerySheet=galleryIds.length?$('refGalleryGrid'):null
    const source=galleryIds.length?{gallery_ids:galleryIds}:{images:await Promise.all(files.map(readReferenceFile))}
    const result=await api('anima-card-refs',{action,id,target,...source,config:config(),expected:refsFor(c,file)||[]})
    if(gallerySheet?.isConnected && $('modal').open)$('modal').close()
    if (spec!==original) {note('参考图已保存');return}
    spec=result.catalog
    render()
    saveWorkbench()
    note('参考图已保存')
  } finally {animaEditBusy=false}
}

let comboRefBusy=false
function currentComboForPreview(key) {
  const r=state.records.find(x=>ref(x)===key && ['full','lora'].includes(x.kind))
  if (!r || !latest(r.kind).some(x=>ref(x)===key)) throw Error('组合已变化，请刷新')
  return r
}
function chooseComboRefs(key,target=null) {
  currentComboForPreview(key)
  const input=document.querySelector('[data-combo-ref-upload="'+CSS.escape(key)+'"]')
  if(!input)throw Error('组合不存在')
  input.multiple=!target
  input.dataset.replace=target||''
  input.click()
}
async function updateComboRefs(action,key,target,files=[],galleryIds=[]) {
  if(comboRefBusy)throw Error('当前正在保存组合参考图')
  const r=currentComboForPreview(key)
  if(files.length>20 || files.some(f=>f.size>10*1024*1024) || files.reduce((n,f)=>n+f.size,0)>40*1024*1024)
    throw Error('最多20张，单张10 MB、总计40 MB')
  comboRefBusy=true
  try{
    const gallerySheet=galleryIds.length?$('refGalleryGrid'):null
    const source=galleryIds.length?{gallery_ids:galleryIds}:{images:await Promise.all(files.map(readReferenceFile))}
    await api('combo-refs',{id:r.id,rev:r.rev,action,target,...source,expected:r.refs||[]})
    if(gallerySheet?.isConnected && $('modal').open)$('modal').close()
    await sync()
    if(selected===3)render()
    note('组合参考图已保存')
  }finally{comboRefBusy=false}
}

function refreshRefGallerySelection() {
  const grid=$('refGalleryGrid')
  if(!grid)return
  const q=$('refGallerySearch').value.trim().toLowerCase()
  grid.querySelectorAll('[data-ref-gallery-card]').forEach(card=>{
    card.hidden=!card.dataset.refGalleryCard.includes(q)
  })
  const count=grid.querySelectorAll('input[data-ref-gallery-id]:checked').length
  $('refGalleryCount').textContent='已选 '+count+' / 20 张'+(count>20?'，请减少选择':'')
  const confirm=$('sheet').querySelector('[data-op="confirmGalleryRefs"], [data-op="confirmComboGalleryRefs"], [data-op="confirmEditorGalleryRefs"]')
  confirm.disabled=!count || count>20
}

async function pickAnimaRefGallery(id) {
  const card=spec?.cards?.find(c=>c.id===id)
  if(!card || (spec.name==='Anima' && card.refine))throw Error('LoRA 卡片不存在')
  const file=values[keys(card)[1]]
  return pickReferenceGallery('confirmGalleryRefs',JSON.stringify([id,file]))
}

async function pickReferenceGallery(confirmOp, confirmKey, draft=false) {
  await sync(true)
  const list=state.art.filter(a=>a.status!=='已删除')
  if(draft){
    comboGalleryReturn={title:$('modalTitle').textContent, nodes:[...$('sheet').childNodes], wide:$('modal').classList.contains('wide'), baseline:sheetBaseline, scroll:$('sheet').scrollTop}
  }
  const rows=list.map(a=>{
    const plan=state.jobs.find(j=>j.id===a.job)?.plan
    const title=a.info?.title || plan?.title || a.id
    const url='/media/art/'+encodeURIComponent(a.id)
    const terms=[title,plan?.character,plan?.date,a.status].join(' ').toLowerCase()
    return `<article class="ref-gallery-card" data-select-card data-ref-gallery-card="${esc(terms)}">
      <a href="${url}" data-image-preview aria-haspopup="dialog" title="预览原图"><img loading="lazy" src="${url}?thumb=true" alt="${esc(title)}"></a>
      <label><input type="checkbox" data-ref-gallery-id="${esc(a.id)}" ${draft && editing.previewDraft.ids.includes(a.id)?'checked':''} aria-label="${esc('选择 '+title)}"><span>${esc(title)}<small>${esc(a.status)}</small></span></label></article>`
  }).join('')
  sheet('从作品图库选择参考图',`<p class="sub">原图不会移动或删除。最多 20 张，单张 10 MB、合计 40 MB；点击图片可放大预览。</p>
    <div class="bar ref-gallery-filter"><input id="refGallerySearch" placeholder="搜索作品名、角色、日期或状态"><small id="refGalleryCount" role="status">已选 0 / 20 张</small></div>
    <div id="refGalleryGrid" class="ref-gallery-grid">${rows||'<p class="sub">暂无可选作品</p>'}</div>
    <div class="ref-gallery-footer">${btn(confirmOp,draft?'选定参考图':'导入所选参考图',confirmKey,'primary')}</div>`,true)
  refreshRefGallerySelection()
}


// Reuse the gallery picker without losing the unsaved editor's DOM and field values.
function returnComboGallery(ids=null) {
  const previous=comboGalleryReturn
  if(!previous)return
  comboGalleryReturn=null
  $('modalTitle').textContent=previous.title
  $('sheet').replaceChildren(...previous.nodes)
  $('modal').classList.toggle('wide',previous.wide)
  sheetRevision++
  sheetBaseline=previous.baseline
  $('sheet').scrollTop=previous.scroll
  if(ids!==null){editing.previewDraft.ids=ids;renderComboDraftRefs()}
  $('sheet').querySelector('[data-op="editorGalleryRefs"]')?.focus({preventScroll:true})
}
function comboDraftRefs() {
  const draft=editing.previewDraft
  const strip=(files,kind,op)=>files.length?'<div class="ref-strip">'+files.map(file=>{
    const url='/media/'+kind+'/'+encodeURIComponent(file)
    return '<div class="managed-reference"><a href="'+url+'" data-image-preview aria-haspopup="dialog"><img loading="lazy" alt="组合参考图" src="'+url+'?thumb=true"></a><div class="ref-actions">'+btn(op,'移除',file,'quiet')+'</div></div>'
  }).join('')+'</div>':''
  return '<small>组合参考图 · 仅用于展示</small>'+strip(draft.keep,'anima_combo_examples','removeEditorSavedRef')+
    strip(draft.ids,'art','removeEditorGalleryRef')+
    '<div class="ref-upload-row">'+btn('editorGalleryRefs','从作品图库选择','','quiet')+
    (draft.keep.length||draft.ids.length?btn('clearEditorRefs','清空参考图','','quiet'):'')+'</div>'+
    '<input type="hidden" id="editorRefsSignature" value="'+esc(JSON.stringify([draft.keep,draft.ids]))+'">'
}
function renderComboDraftRefs() {
  $('editorComboRefs').innerHTML=comboDraftRefs()
}

function chooseAnimaRefs(id, replaceFile=null) {
  const input=document.querySelector('[data-anima-ref-upload="'+CSS.escape(id)+'"]')
  if (!input) throw Error('LoRA 卡片不存在')
  input.multiple=!replaceFile
  input.dataset.replace=replaceFile || ''
  input.click()
}

function installAnimaDrag() {
  document.addEventListener('dragstart',event=>{
    const handle=event.target.closest('[data-drag-card]')
    if(!handle || animaEditBusy || !spec)return
    draggedAnimaCard=handle.dataset.dragCard
    event.dataTransfer.effectAllowed='move'
    event.dataTransfer.setData('text/plain',draggedAnimaCard)
  })
  document.addEventListener('dragend',()=>{draggedAnimaCard=null;document.querySelectorAll('.lora-drop-target').forEach(el=>el.classList.remove('lora-drop-target'))})
  document.addEventListener('dragover',event=>{
    const card=event.target.closest('[data-card-id]')
    const from=spec?.cards?.find(c=>c.id===draggedAnimaCard)
    const to=spec?.cards?.find(c=>c.id===card?.dataset.cardId)
    if(!from || !to || from.id===to.id || from.group!==to.group)return
    event.preventDefault()
    event.dataTransfer.dropEffect='move'
    document.querySelectorAll('.lora-drop-target').forEach(el=>el.classList.remove('lora-drop-target'))
    card.classList.add('lora-drop-target')
  })
  document.addEventListener('drop',event=>{
    const card=event.target.closest('[data-card-id]')
    const from=spec?.cards?.find(c=>c.id===draggedAnimaCard)
    const to=spec?.cards?.find(c=>c.id===card?.dataset.cardId)
    if(!from || !to || from.id===to.id || from.group!==to.group)return
    event.preventDefault()
    draggedAnimaCard=null
    document.querySelectorAll('.lora-drop-target').forEach(el=>el.classList.remove('lora-drop-target'))
    const after=event.clientY > card.getBoundingClientRect().top + card.getBoundingClientRect().height/2
    mutateAnimaLayout('move',{id:from.id,target:to.id,after}).catch(e=>note(e.message))
  })
}

function category(c) {
  return spec.name==='Anima' ? c.refine?'精修 LoRA':c.group==='画风辅助'?'画风辅助 LoRA':'画风 LoRA' : c.group+' LoRA'
}
// Only the Anima refinement rail is hidden; the source configuration stays intact.
function visibleCards() {
  // Group placement stays fixed; node ID only determines order inside each group.
  const rank = c => cardGroups().indexOf(category(c))
  const display = new Map((spec.display_order || []).map((id,index)=>[id,index]))
  return spec.cards.filter(c => spec.name !== 'Anima' || !c.refine)
    .sort((a,b)=>rank(a)-rank(b)||(display.get(a.id) ?? Infinity)-(display.get(b.id) ?? Infinity)||a.id.localeCompare(b.id,'en',{numeric:true}))
}
// 返回组内启用数与总数，空组单独说明，避免把未添加误读为全部关闭。
function groupCount(enabled, total) {
  return total ? `已启用 ${enabled} / ${total}` : '未添加'
}

function cards() {
  const groups = cardGroups()
  return groups.map(group => {
    const list = visibleCards().filter(c => category(c) === group)
    const enabled = list.filter(c => values[keys(c)[0]]).length
    return `<section class="lora-section" data-lora-section="${esc(group)}" aria-label="${esc(group)}">
      <div class="group-heading">
        <div class="group-summary">
          <h3>${esc(group)}</h3>
          <small aria-live="polite" data-active="${enabled > 0}">${groupCount(enabled, list.length)}</small>
        </div>
        <div class="group-actions">
          ${list.length ? `<button data-op="offGroup" data-key="${esc(group)}" aria-label="关闭全部${esc(group)}" ${enabled ? '' : 'disabled'}>关闭本组</button>` : ''}
          <button data-op="addAnimaCard" data-key="${esc(group)}" aria-label="新增${esc(group)}">＋ 新增</button>
        </div>
      </div>
      <div class="grid">${list.map(c => {
      const [on,file,w,t] = keys(c)
      const name = cardName(c)
      const text = String(values[file] || '')
      return `<div class="card" data-select-card data-group="${esc(group)}" data-card-id="${esc(c.id)}" data-text="${esc((name+' '+text).toLowerCase())}">
        <div class="card-main"><div class="card-title"><b>${esc(name)}</b>${btn('renameCard','命名',c.id,'quiet')}${`<button type="button" class="quiet lora-drag" draggable="true" data-drag-card="${esc(c.id)}" title="拖动调整卡片位置，不改变加载顺序" aria-label="拖动调整 LoRA 卡片位置">↕</button>${btn('deleteAnimaCard','移除',c.id,'quiet')}`}</div><small class="card-identifier">#${esc(c.id)} · ${esc(text.split('\\').pop())}</small>${input(on,'启用') + input(w,'权重')}</div>
        ${managedCardReferences(c)}
        ${`<div class="lora-order-controls">${btn('moveAnimaUp','↑ 上移',c.id,'quiet')}${btn('moveAnimaDown','↓ 下移',c.id,'quiet')}</div>`}
        <details><summary>模型与触发词</summary>${input(file,'LoRA 文件')+(t?input(t,'触发词',true):'')}</details>
      </div>`
    }).join('')}</div></section>`
  }).join('')
}

// 工作台按提示词、卡片、参数检查器排列，保留子图高级参数。
function desk() {
  const anima = spec.name === 'Anima'
  const main = fields.findIndex(
    (f) => f.pane === 'positive' && f.label === 'General Tags' && f.enabled,
  )
  const prompts = anima
    ? `${input('2151:1/value', '测试提示词模式')}
    ${values['2151:1/value'] ? input('2151:2/value', '测试正向', true) : main >= 0 ? field(fields[main], main) : '请选择有效 General Tags'}
    ${positiveSlotsPanel()}
    ${compositionBoostMarkup()}
    ${values['2151:1/value'] ? input('2151:3/value', '测试负向', true) : ''}
    <details><summary>负向提示词 · 三个独立字段</summary>${fields.map((f, i) => (f.pane === 'negative' ? field(f, i) : '')).join('')}</details>
    <details><summary>其余 Studio 字段</summary>${fields.map((f, i) => (f.pane === 'positive' && i !== main ? field(f, i) : '')).join('')}</details>`
    : input('537/value', '正向提示词', true) + positiveSlotsPanel() +
      input('539/value', '负向提示词', true) + '<details><summary>二采提示词（可选）</summary>' + input('18/text','二采独立正向',true) + '</details>'
  const switches = anima
    ? {
        '2140/value': '质量档 · 关闭为快速',
        '2131/use_refine': '精修 LoRA',
        '2141/value': 'HighRez',
        '2142/value': '脸部修复',
        '2143/value': '眼部修复',
        '2189/switch': '最终放大',
        '1736:1737/value': '图生图',
        '1744/image': '图生图输入',
        'reference/enabled': '角色参考适配器',
        '2117/image': '角色参考图',
      }
    : {}
  const dims = dimensionKeys()
  const used = new Set([
    studio,
    ...Object.keys(switches),
    ...dims,
    // The visible candidate count controls independent seeded jobs.
    ...(anima ? ['1736:1987/batch_size'] : ['508/batch_size']),
    ...seeds[spec.name],
    ...spec.cards.flatMap(keys),
    '537/value',
    '539/value',
    '18/text',
    '2151:1/value',
    '2151:2/value',
    '2151:3/value',
  ])
  const advanced = Object.entries(spec.groups)
    .map(([id, name]) => {
      const list = Object.keys(values).filter(
        (k) => k.startsWith(id + '/') && !used.has(k),
      )
      return list.length
        ? `<details><summary>${esc(name)} · ${id}</summary>${list.map((k) => input(k, k.split('/').pop())).join('')}</details>`
        : ''
    })
    .join('')
  const preset = anima
    ? select(
        'preset',
        spec.presets.map((p) => [p.model, p.model]),
        values[spec.profile.model],
      )
    : `<p>${esc(values['497:494/unet_name'])}</p>`
  const active = spec.presets.find(p => p.model === values[spec.profile.model])
  const presetGallery = anima ? references(active?.refs, 'anima_checkpoint_examples', '模型参考图') : '<small class="empty-ref">当前 Krea 2 工作流没有模型预设参考图</small>'
  const loaded = loadedCombo ? `<div class="loaded-combo"><span>已载入 <b>${esc(loadedCombo.data.name)}</b> · v${loadedCombo.rev}</span>${btn('edit','重命名已载入组合',ref(loadedCombo),'quiet')}</div>` : ''
  return `${pageToolbar('生图工作台',select(
    'workflow',
    [
      ['Anima', 'Anima · V2'],
      ['Krea2', 'Krea 2 · FP8'],
    ],
    spec.name,
  ),toolbarGroup('生成设置',btn('params','生成参数','','jump')+btn('pickCombo','载入组合')+btn('new','保存完整组合','full')))}${loaded}
  ${topic ? `<article><b>${esc(topic.data.name)} · v${topic.rev}</b><p>${esc(topic.data.rules)} ${esc(topic.data.standard)}</p>${btn('detach', '解除本次关联')}</article>` : ''}
  <div class="split"><section><div class="bar"><h2>提示词</h2><small>本机工作流 · ${spec.version.slice(0, 10)}</small></div>${prompts}
  ${workbenchResults()}
  <div class="bar" id="loraHeading"><h2>LoRA</h2>${btn('refreshLoras','刷新 LoRA 列表','','quiet')}${btn('new', '保存已选 LoRA', 'lora')}</div>
  <div class="bar"><input id="search" placeholder="搜索 LoRA">${select('category', [['', '全部分类'], ...(cardGroups()).map((x) => [x, x])])}${btn('off', '全部关闭')}</div>
  <div class="lora-groups" data-workflow="${esc(spec.name)}">${cards()}</div></section>
  <aside><h2>生成参数</h2><label>模型预设${preset}</label>${presetGallery}
  <label>画幅${select('aspect', aspectOptions, currentAspect())}</label>
  <div class="dimension-heading"><small>分辨率</small>${btn('swapDimensions','⇄ 横竖互换','','quiet')}</div>
  <div class="pair">${input(dims[0], '宽度')}${input(dims[1], '高度')}</div>
  ${seeds[spec.name].map(seedControl).join('')}
  ${Object.entries(switches)
    .map(([k, v]) => input(k, v))
    .join('')}
  ${anima && values['2189/switch'] ? `<label class="switch">覆盖放大前图片<input data-overwrite-upscale type="checkbox" ${overwriteUpscale?'checked':''}></label><small>默认保留放大前后两张；勾选时仅在放大成功且验证无误后清除原图。</small>` : ''}
  ${anima ? '<small>快速档跳过二采、HighRez、脸部和眼部修复。</small>' : ''}
  <details><summary>高级参数 · 原生节点</summary>${advanced}</details>
  ${Object.entries({
    title: '作品标题 · 可选',
    character: '角色 · 可选',
    scenes: '分镜 · 可选，每行覆盖一次正向',
  })
    .map(
      ([id, label]) =>
        `<label>${label}${id === 'scenes' ? `<textarea data-form="scenes" placeholder="留空使用当前正向提示词">${esc(form.scenes)}</textarea>` : `<input data-form="${id}" value="${esc(form[id])}" type="${id === 'count' ? 'number' : 'text'}" placeholder="${id === 'title' ? '留空随机名称' : id === 'count' ? '默认 1' : '可选'}" ${id === 'count' ? 'min="1" max="100" step="1"' : ''}>`}</label>`,
    )
    .join('')}
  <div class="sticky generation-dock" role="region" aria-label="生成与批次操作">${batchDockControls()}<label><span id="batchCountLabel">${batchCountLabel()}</span><input data-form="count" value="${esc(form.count)}" type="number" min="1" max="100" step="1" placeholder="1"></label><small id="batchCountTotal">${batchCountTotal()}</small><div class="bar">${btn('queueStage', '加入批次', '', 'quiet')}${btn('generate', generationButtonLabel(), '', 'primary')}<span id="stickyCancel">${batchCancelButton()}</span></div></div></aside></div>`
}

// 手动载入组合仅替换 LoRA；历史题材及启动默认完整配置必须显式走完整恢复。
async function apply(key, binding = null, onlyLora = true) {
  const original = await read(key)
  let r=original
  if (r.kind === 'full' && !onlyLora) {
    await load(r.data.config.name, r.data.config, binding, false, true)
    loadedCombo = r
    render()
    return
  }
  if(!spec||!values)throw Error('请先在生图工作台加载兼容工作流')
  if(r.kind==='full'){
    const saved=r.data.config
    if(saved.name!==spec.name)throw Error('组合与工作流不一致')
    const layout=layoutKey(spec.name)
    const catalog=await api('catalog',{name:spec.name,[layout]:saved[layout]||animaEmptyLayout()})
    if(saved.version!==catalog.version)throw Error('旧版配置与当前工作流不一致')
    const cards=catalog.cards.map(c=>{
      const [on,file,w,t]=keys(c)
      return {id:c.id,file:saved.values[file]??catalog.values[file],strength:saved.values[w]??catalog.values[w],trigger:saved.values[t]||'',enabled:saved.values[on]===true}
    })
    r={...original,data:{name:original.data.name,workflow:saved.name,cards,[layout]:saved[layout], [layoutVersionKey(spec.name)]:saved.version}}
  }
  if(r.kind!=='lora'&&r.kind!=='full')throw Error('不是有效的 LoRA 组合')
  if (
    (r.data.workflow && r.data.workflow !== spec.name) ||
    (!r.data.workflow && spec.name !== 'Anima')
  )
    throw Error('组合与工作流不一致')
  let targetSpec=spec
  if(r.data.cards.some(member=>member.id ? !spec.cards.some(c=>c.id===member.id) : !spec.cards.some(c=>spec.values[keys(c)[1]]===member.file))) {
    if(r.data[layoutVersionKey(spec.name)] && r.data[layoutVersionKey(spec.name)]!==spec.version) throw Error('保存的 LoRA 布局与源工作流版本不同')
    const historical=await api('catalog',{name:spec.name,[layoutKey(spec.name)]:r.data[layoutKey(spec.name)] || animaEmptyLayout()})
    if (!await HueDialog.confirm('该组合包含当前已移除的 LoRA 节点。是否在当前工作台恢复其保存时的布局？默认布局和其他组合不会被修改。',{title:'恢复历史组合布局',confirmLabel:'恢复并载入'}))return
    targetSpec=historical
  }
  // 子组合只拥有 LoRA 卡字段；历史布局如同时改变其他参数契约则拒绝，绝不回落为旧默认提示词。
  const previousKeys=new Set(spec.cards.flatMap(keys))
  const targetKeys=new Set(targetSpec.cards.flatMap(keys))
  const currentOther=Object.keys(values).filter(k=>!previousKeys.has(k))
  const targetOther=Object.keys(targetSpec.values).filter(k=>!targetKeys.has(k))
  if(currentOther.length!==targetOther.length||targetOther.some(k=>!currentOther.includes(k)))throw Error('历史 LoRA 布局改变了非 LoRA 参数，未载入')
  const next={...values}
  for(const k of previousKeys)if(!targetKeys.has(k))delete next[k]
  for (const card of targetSpec.cards) {
    for (const k of keys(card)) next[k] = targetSpec.values[k]
    next[keys(card)[0]] = false
  }
  const assigned = new Set()
  for (const member of r.data.cards) {
    const card = targetSpec.cards.find(
      (c) =>
        !assigned.has(c.id) &&
        (member.id ? c.id === member.id : next[keys(c)[1]] === member.file),
    )
    if (!card) {
      const available = assetLists.loras
      const problem = available.length && !available.includes(member.file) ? '本机缺少 LoRA ' : '未找到兼容卡位 '
      throw Error(problem + member.file + '，当前组合未改变')
    }
    assigned.add(card.id)
    const [on, file, w, t] = keys(card)
    next[on] = member.enabled!==false
    next[file] = member.file
    next[w] = member.strength
    if (t) next[t] = member.trigger || ''
  }
  spec=targetSpec
  values = next
  loadedCombo = original
  selected = 0
  render()
  if ($('modal').open) $('modal').close()
  note('已载入 LoRA 搭配 · '+targetSpec.cards.filter(c=>next[keys(c)[0]]).length+' 张已启用')
}

// 记录当前启用卡片的完整覆盖参数。
function members() {
  return spec.cards
    .filter((c) => values[keys(c)[0]])
    .map((c) => {
      const [on, file, w, t] = keys(c)
      return {
        id: c.id,
        file: values[file],
        strength: values[w],
        trigger: withTrailingComma(values[t] || ''),
        enabled: true,
      }
    })
}

// 共用组合卡片浏览原始参考；自建组合无成图时明确标注成员参考。
function loraMembers(r) {
  return r.kind==='full' ? (r.preview_cards||[]) : (r.preview_cards?.length ? r.preview_cards : (r.data.cards||[]))
}
function loraDisplayName(workflow,member) {
  const alias=member.id && latest('setting').find(r=>r.data.name===aliasSetting)?.data.aliases?.[workflow+':'+member.id]
  return alias || String(member.file||'').split(/[\\/]/).pop().replace(/\.(safetensors|sft)$/i,'')
}
function loraSearch(workflow,members) {
  return (members||[]).map(m=>loraDisplayName(workflow,m)+' '+m.file).join(' ')
}
function usedLoras(workflow,members,label) {
  if(!Array.isArray(members)) return `<section class="used-loras"><strong>${esc(label)}</strong><small>旧记录未保存 LoRA 信息</small></section>`
  if(!members.length)return `<small class="used-loras">未使用 LoRA</small>`
  return `<section class="used-loras" aria-label="${esc(label)}"><strong>${esc(label)} · ${members.length}</strong><ul>${members.map(m=>`<li><span title="${esc(loraDisplayName(workflow,m))}">${esc(loraDisplayName(workflow,m))}${!m.id?' <small class="lora-name-fallback">文件名回退</small>':''}</span><code title="${esc(m.file)}">${esc(m.file)}</code></li>`).join('')}</ul></section>`
}
function comboLoras(r) {
  return usedLoras(r.data.workflow||'Anima',loraMembers(r),'已启用 LoRA')
}
function artworkLoras(job) {
  const seen=new Set()
  let source=job
  while(source && !seen.has(source.id)) {
    seen.add(source.id)
    if(Array.isArray(source.preview_loras))return {workflow:source.workflow||'',members:source.preview_loras,inherited:source!==job}
    if(!source.plan.upscale)break
    const origin=source.plan.origin
    const sourceId=state.art.find(a=>a.id===origin)?.job || (/^[a-f0-9]{32}-[0-9]+-[0-9]+$/.test(origin||'')?origin.split('-')[0]:null)
    source=sourceId?state.jobs.find(j=>j.id===sourceId):null
  }
  return {workflow:'',members:null,inherited:!!job?.plan?.upscale}
}
function comboReferences(r) {
  if (r.refs_custom || r.refs?.length) return references(r.refs,'anima_combo_examples','组合参考图')
  if (r.data.workflow && r.data.workflow !== spec?.name) return '<small class="empty-ref">暂无本组合参考图</small>'
  const files = (r.data.cards || r.preview_cards || []).flatMap(m => {
    const c = spec?.cards?.find(c => c.id===m.id)
    return c ? refsFor(c,m.file) : []
  })
  return references(files,'anima_cards','成员参考 · 非组合出图')
}
// The API sends newest records first for version resolution. Order only views
// by the first stored version of each combo, so edits never move an old combo.
function oldestCombos(entries) {
  const creationOrder = new Map()
  for (const record of [...state.records].reverse()) {
    if (!creationOrder.has(record.id)) creationOrder.set(record.id, creationOrder.size)
  }
  return [...entries].sort((a,b)=>creationOrder.get(a.id)-creationOrder.get(b.id)||a.rev-b.rev)
}
// 分类只影响组合库展示和选择，不改变保存的生成配置。
function comboCategoryOptions(withAll = false) {
  return [...(withAll ? [['all','全部分类']] : []), ['', '未分类'],
    ...(state.combo_categories || []).map(item=>[item.id,item.name])]
}
function comboCategoryLabel(id) {
  return (state.combo_categories || []).find(item=>item.id===id)?.name || '未分类'
}
function manageComboCategories() {
  const rows = (state.combo_categories || []).map(item=>
    `<article class="bar"><b>${esc(item.name)}</b>${btn('renameComboCategory','重命名',item.id)}${btn('deleteComboCategory','删除',item.id)}</article>`).join('')
  sheet('组合分类',`<div class="bar">${btn('addComboCategory','新增分类','','primary')}</div><div>${rows || '<p class="sub">暂无自定义分类</p>'}</div>`)
}
function filterComboPicker() {
  const query = $('combo-search')?.value.toLowerCase() || ''
  const category = $('comboPickCategory')?.value || ''
  document.querySelectorAll('[data-combo-search]').forEach(item=>{
    item.hidden = !item.dataset.comboSearch.includes(query) ||
      (category !== 'all' && item.dataset.comboCategory !== category)
  })
}
function pickCombo() {
  const data = oldestCombos(['full','lora'].flatMap(kind=>latest(kind)))
  sheet('选择组合',`<p class="sub">载入已保存组合的 LoRA 搭配，保留当前提示词、模型及其他生成参数。载入前可查看所有本机参考图。</p><div class="bar"><input id="combo-search" placeholder="搜索组合名称、模型或成员">${select('comboPickCategory',comboCategoryOptions(true),'all')}</div><div class="combo-picker grid">${data.map(r => {
    const members = loraMembers(r)
    return `<article data-combo-category="${esc(r.category_id || '')}" data-combo-search="${esc((r.data.name+' '+loraSearch(r.data.workflow||'Anima',members)).toLowerCase())}"><small>${esc(names[r.kind])} · ${esc(comboCategoryLabel(r.category_id))} · v${r.rev} · ${members.length} 张卡</small><h3>${esc(r.data.name)}</h3>${comboReferences(r)}${comboLoras(r)}${btn('pickApply','载入',ref(r),'primary')}</article>`
  }).join('') || '<p>尚未保存组合。</p>'}</div>`,true)
}
function renameCard(key) {
  const card = spec.cards.find(c=>c.id===key)
  if (!card) throw Error('卡片不存在')
  sheet('命名 LoRA 节点',`<p class="sub">仅修改绘序中 #${esc(key)} 的显示名称，原节点、模型文件与连线不变。</p><label>显示名称<input id="cardAlias" maxlength="120" value="${esc(cardName(card))}"></label>${btn('saveAlias','保存名称',key,'primary')}${btn('clearAlias','恢复文件名',key)}`)
}
async function saveAlias(key, clear = false) {
  const name = $('cardAlias').value.trim()
  if (!clear && !name) throw Error('请输入名称')
  const previous = latest('setting').find(r=>r.data.name===aliasSetting)
  const aliases = {...previous?.data.aliases}
  if (clear) delete aliases[spec.name+':'+key]
  else aliases[spec.name+':'+key] = name
  await api('save',{kind:'setting',key:previous?.id,rev:previous?.rev||0,data:{name:aliasSetting,aliases}})
  $('modal').close()
  await sync()
  render()
}

// 版本列表既可回看旧版，也能从旧版恢复到工作台。
function library(kinds) {
  const records = state.records.filter((r) => kinds.includes(r.kind))
  const entries = kinds.every(kind => ['full','lora'].includes(kind)) ? oldestCombos(records) : records
  return (
    entries
      .map((r) => {
        const key = ref(r)
        const current = latest(r.kind).some((x) => ref(x) === key)
        const combo = ['full', 'lora'].includes(r.kind)
        const deletable = combo && state.records.find(x=>x.id===r.id)?.rev===r.rev
        const defaultCombo = r.kind === 'full' && latest('setting').some(x=>x.data.name==='默认组合' && x.data.binding?.[0]===r.id)
        return `<article ${combo ? 'data-combo-category="'+esc(r.category_id || '')+'"' : ''} data-text="${esc((JSON.stringify(r.data)+(combo?loraSearch(r.data.workflow||'Anima',loraMembers(r)):'')).toLowerCase())}">
    <small>${esc(names[r.kind])} · v${r.rev} · ${r.stamp.slice(0, 10)} ${current ? '当前' : r.data.archived ? '已归档' : '历史'}${combo ? ' · '+esc(comboCategoryLabel(r.category_id)) : ''}</small>
    <h3>${esc(r.data.name)}</h3><p>${esc(r.data.summary || r.data.rules || r.data.state || '')}</p>
    ${combo ? (current ? managedComboReferences(r) : comboReferences(r)) + comboLoras(r) : ''}
    <div class="bar">${btn('detail', '详情', key)}
    ${combo ? btn('apply', '载入', key, 'primary') + btn('copy', '复制', key) : ''}
    ${current ? btn('edit', '编辑', key) + btn('archive', '归档', key) : ''}
    ${deletable ? btn('moveComboCategory','修改分类',key) + btn(r.kind==='lora'?'deleteLoraCombo':'deleteFullCombo', '删除组合', key) : ''}
    ${deletable && defaultCombo ? btn('clearComboDefault','取消默认',key) : current && r.kind === 'full' ? btn('default', '设为默认', key) : ''}
    ${current && r.kind === 'proposal' ? btn('proposalCreate', '带入工作台', key) : ''}
    ${current && r.kind === 'release' && r.data.state === '草稿' ? btn('handoff', '核对投稿', key) : ''}</div></article>`
      })
      .join('') || '<p class="sub">暂无记录</p>'
  )
}

// 显示全部未删除的作品和历史记录。
// Legacy topic versions remain accessible without a management page.
function legacyTopicArchive() {
  const records=state.records.filter(r=>['topic','draft'].includes(r.kind))
  if(!records.length)return ''
  return '<details id="legacyTopicArchive" class="legacy-topic-archive"><summary>历史题材记录 · '+records.length+'</summary><div class="grid">'+records.map(r=>
    '<article><small>'+esc(names[r.kind])+' · v'+r.rev+' · '+esc(r.stamp.slice(0,10))+'</small><h3>'+esc(r.data.name)+'</h3><div class="bar">'+
    btn('detail','详情',ref(r))+(r.kind==='topic'?btn('history','历史作品',ref(r))+btn('enter','继续创作',ref(r)):'')+'</div></article>'
  ).join('')+'</div></details>'
}
function galleryHistoryItems() {
  if(!galleryTopicHistory)return state.art
  const refKey=galleryTopicHistory.id+'@'+galleryTopicHistory.rev
  const ids=new Set(state.jobs.filter(job=>Array.isArray(job.plan.topic)&&job.plan.topic.join('@')===refKey).map(job=>job.id))
  return state.art.filter(art=>ids.has(art.job))
}
async function importGallery(button) {
  button.disabled=true
  try {
    const plan=await api('gallery-import-select')
    if(plan.cancelled)return
    const accepted=await HueDialog.confirm('将 '+plan.files.length+' 张图片移动至：\n'+plan.target+'\n\n'+plan.files.map(item=>item.source).join('\n')+'\n\n导入成功后移除原路径文件，不覆盖已有作品。',{title:'确认移动作品',confirmLabel:'确认移动',danger:true})
    const result=await api('gallery-import-confirm',{token:plan.token,confirmed:!!accepted})
    if(result.cancelled)return
    galleryTopicHistory=null
    await sync()
    render()
    note('已移动 '+result.moved.length+' 张作品')
    if(result.retained.length||result.failed.length)
      await HueDialog.alert([...result.retained.map(x=>x.name+'：已归档，但原文件保留。'+x.warning),...result.failed.map(x=>x.name+'：'+x.error)].join('\n'),{title:'部分作品未完成移动'})
  }finally{if(button.isConnected)button.disabled=false}
}
function gallery(items = state.art, compact = false) {
  return (
    items.filter(a=>a.status!=='已删除')
      .map((a) => {
        const j = state.jobs.find((j) => j.id === a.job)
        const p = j.plan
        const loras = artworkLoras(j)
        const id = a.id
        const imported = p.external_import === true
        const publicationUpscale = !!p.publication_upscale
        const upscaleLabel = p.upscale ? ' · 放大后' : p.summary?.final_upscale ? (id.includes('-900105-') ? ' · 放大前' : ' · 放大后') : ''
        const text = [
          p.group,
          p.title,
          p.date,
          p.character,
          a.info.rating,
          a.info.note,
          loraSearch(loras.workflow,loras.members),
        ].join(' ')
        return `<article class="art-card" data-select-card data-text="${esc(text.toLowerCase())}"><div class="art-card-header"><small>${esc(p.group)} / ${p.date}${upscaleLabel}${compact?'':photoPublished(id)}</small>
    <label class="art-select" title="${compact?'保留此成果':'选择对比或批处理'}"><input type="checkbox" ${compact?'data-batch-art':'data-art'}="${esc(id)}" aria-label="${esc('选择作品：' + (a.info.title || p.title))}" ${(compact?batchChosen:chosen).has(id) ? 'checked' : ''}></label></div>
    <h3>${esc(a.info.title || p.title)}</h3>
    ${
      a.status === '已删除'
        ? '已清理'
        : `<a href="/media/art/${id}" data-image-preview aria-haspopup="dialog"><img class="pic" loading="lazy" alt="本机预览" src="/media/art/${id}?thumb=true&v=${esc(a.hash)}"></a>
    <div class="bar">${btn('删除', '删除', id)}${btn('folder', '目录', id)}
    ${btn('comic', '漫画编辑', id)}${!publicationUpscale&&(j.workflow||p.config?.name)==='Anima'?btn('upscale', '独立放大', id):''}${btn('feedback', '评分与备注', id)}${btn('image2', 'Image2 编辑', id)}</div>`
    }
    ${imported?'<small class="used-loras">外部导入 · 无生成参数</small>':publicationUpscale?'<small class="used-loras">投稿原图 · 2× 放大</small>':usedLoras(loras.workflow,loras.members,loras.inherited?'原图使用的 LoRA':'生成时使用的 LoRA')}
    <p>${esc(a.info.note)}</p><div class="bar">${imported?'':publicationUpscale?btn('trace','参数',j.id):btn('trace', '参数', j.id)+btn('copyPositive', '复制正向提示词', id)+btn('reuse', '继续创作', j.id)+btn('retry', '固定种子', j.id)}</div></article>`
      })
      .join('') || '还没有作品'
  )
}

// 形状与文字同时表达任务状态，低饱和或灰度显示时仍能区分。
const jobStatePaths = new Map([
  ['排队', 'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 6v6l4 2'],
  ['运行', 'M3 12h4l3-9 4 18 3-9h4'],
  ['暂停', 'M6 5h4v14H6zM14 5h4v14h-4z'],
  ['提交中', 'M12 16V3m-6 6 6-6 6 6M4 16v5h16v-5'],
  ['待确认', 'M8 5H4v16h16V5h-4M8 3h8v4H8zM8 14l3 3 5-6'],
  ['取消中', 'M20 8a9 9 0 1 1-5-5M9 9l6 6m0-6-6 6'],
  ['取消', 'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M6 6l12 12'],
  ['完成', 'M4 12l5 5L20 6'],
  ['失败', 'M12 3 2 21h20zM12 10v4m0 3v.2'],
])

// 根据服务端状态返回图标及原始名称，不以进度推断完成状态。
function jobStateLabel(state) {
  const path = jobStatePaths.get(state)
  const icon = path ? `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${path}"/></svg>` : ''
  return `<span class="job-state">${icon}${esc(state)}</span>`
}

// 只展示当前状态允许的操作。
function jobs(entries = state.jobs) {
  return (
    entries.filter(j=>!j.plan.external_import)
      .map(
        (
          j,
        ) => `<article data-state="${esc(j.state)}"><div class="job-heading"><b>${esc(j.plan.title)}</b>${jobStateLabel(j.state)}</div>
    <small>${esc(j.stamp)} · ${esc(j.id.slice(0, 8))}${j.plan.preset_combo?' · '+esc(j.plan.preset_combo.name):''}</small>
    <p>${esc(j.plan.summary.model)} ${esc(j.progress?.stage)} ${j.progress?.max ? esc(j.progress.value) + '/' + esc(j.progress.max) : ''} ${esc(j.detail)}</p>${jobProgress(j)}<div class="bar">${btn('trace', '详情', j.id)}
    ${j.state === '排队' ? btn('暂停', '暂停', j.id) : ''}${j.state === '暂停' ? btn('恢复', '恢复', j.id) : ''}
    ${['暂停', '排队', '待确认', '运行', '提交中'].includes(j.state) ? btn('取消', '取消', j.id) : ''}
    ${j.state === '待确认' ? btn('review', '核对', j.id) : ''}${j.state === '失败' && !j.plan.publication_upscale ? btn('retry', '核对后重试', j.id) : ''}</div></article>`,
      )
      .join('') || '<p>队列为空</p>'
  )
}

// Current node progress is not overall task progress.
function jobProgress(j) {
  if (j.state === '完成') return '<progress class="job-progress" max="1" value="1" aria-label="已完成"></progress>'
  if (j.state !== '运行') return ''
  const max = Number(j.progress?.max)
  const val = Number(j.progress?.value)
  if (Number.isFinite(max) && max > 0 && Number.isFinite(val))
    return `<progress class="job-progress" max="${max}" value="${Math.min(max, Math.max(0,val))}" aria-label="当前节点执行进度"></progress>`
  return '<progress class="job-progress" aria-label="当前节点处理中"></progress>'
}

// Retain confirmed jobs across refreshes, independently of the current form.
const batchTerminal = ['完成','失败','取消']
function batchKey(job) { return job?.plan.batch || job?.id || '' }
function currentBatchJobs() {
  const latest = watchedJobs.length ? state.jobs.find(j=>watchedJobs.includes(j.id)&&!j.plan.publication_upscale) : state.jobs.find(j=>j.confirmed&&!j.plan.publication_upscale)
  if (!latest || (state.hidden_batches || []).includes(batchKey(latest))) return []
  return state.jobs.filter(j=>batchKey(j)===batchKey(latest)).reverse()
}
function currentBatchItems() {
  const ids=new Set(currentBatchJobs().map(j=>j.id))
  return state.art.filter(a=>ids.has(a.job) && a.status!=='已删除').reverse()
}
function currentBatchTerminal() {
  const list=currentBatchJobs()
  return list.length && list.every(j=>batchTerminal.includes(j.state))
}
function syncBatchSelection() {
  const key=batchKey(currentBatchJobs()[0])
  const ids=new Set(currentBatchItems().map(a=>a.id))
  if (key!==batchSelectionId) {batchSelectionId=key;batchChosen.clear()}
  for (const id of batchChosen) if (!ids.has(id)) batchChosen.delete(id)
}
function selectedPreset() { return state?.batch_presets?.[spec?.name] || {rev:0,enabled:false,refs:[]} }
// 按工作流配置混合预定队列；旧组合引用只在明确保存时升级。
function defaultPresetModel() {
  return spec.name==='Anima'?spec.presets.find(p=>/turbo/i.test(p.model)&&!p.disable_turbo_lora)?.model||spec.presets[0]?.model:null
}
function presetName(ref) {
  if(!Array.isArray(ref)){
    if(ref.kind==='lora')return ref.label
    if(ref.kind==='checkpoint')return ref.model
    ref=ref.ref
  }
  const r=state.records.find(r=>r.id===ref[0] && r.rev===ref[1])
  return r ? r.data.name+' · v'+r.rev : '组合不存在 · '+ref[0].slice(0,8)+'@'+ref[1]
}
function presetCatalog() { return state?.batch_preset_catalog?.[spec?.name] || {items:[],active:null} }
function presetRevision(d) {return JSON.stringify([d.name,d.refs])}
function presetDirty() {return presetEditing&&presetRevision(presetEditing)!==presetEditing.baseline}
async function leavePresetPage() {
  if(presetSaving){note('正在保存预定队列，请稍候');return false}
  if(!presetDirty())return true
  return HueDialog.confirm('预定队列还有未保存的修改，确定放弃吗？',{title:'放弃修改',confirmLabel:'放弃',danger:true})
}
function showBatchPreset() {
  if(!spec)return note('请先加载工作流',true)
  if(selected===6)return
  presetEditing=null
  selected=6
  window.scrollTo(0,0)
  render()
}
function editPreset(id) {
  const saved=id?presetCatalog().items.find(x=>x.id===id):null
  if(id&&!saved)throw Error('预定队列已变化，请刷新')
  presetEditing={id:saved?.id||null, workflow:spec.name,rev:saved?.rev||0,name:saved?.name||'',
    refs:(saved?.refs||[]).map(ref=>Array.isArray(ref)?{kind:'combo',ref:[...ref],model:defaultPresetModel()}:structuredClone(ref))}
  presetEditing.baseline=presetRevision(presetEditing)
  redrawBatchPreset()
  window.scrollTo(0,0)
}
function presetLoraChoices() {
  const cards=visibleCards(),choices=cards.map(c=>{
    const [,file,w,t]=keys(c)
    return {id:c.id,file:values[file],strength:values[w],trigger:values[t]||'',label:cardName(c)}
  }).filter(c=>c.file)
  const known=new Set(choices.map(c=>c.file))
  const carrier=cards.find(c=>!c.refine)||cards[0]
  if(carrier)for(const file of assetLists.loras||[])if(!known.has(file))
    choices.push({id:carrier.id,file,strength:1,trigger:'',label:file})
  return choices
}
function presetModelSelect(index,value) {
  if(spec.name!=='Anima')return '<small>当前 Krea2 模型</small>'
  return select('preset-model-'+index,spec.presets.map(p=>[p.model,p.model]),value)
}
function presetKindName(kind) { return {combo:'LoRA 组合',lora:'单 LoRA',checkpoint:'Checkpoint'}[kind]||'LoRA 组合' }
function presetPreview(item) {
  const entry=Array.isArray(item)?{kind:'combo',ref:item}:item
  let files=[],kind='',label=''
  if(entry.kind==='combo'){
    const record=state.records.find(r=>r.id===entry.ref[0]&&r.rev===entry.ref[1])
    if(record){
      files=record.refs||[];kind='anima_combo_examples';label='组合参考图'
      if(!files.length&&!record.refs_custom){
        files=(record.data.cards||record.preview_cards||[]).flatMap(m=>{const c=spec.cards.find(c=>c.id===m.id);return c?refsFor(c,m.file)||[]:[]})
        kind='anima_cards';label='成员参考图'
      }
    }
  }else if(entry.kind==='lora'){
    const c=spec.cards.find(c=>c.id===entry.id)
    files=c?refsFor(c,entry.file)||[]:[];kind='anima_cards';label='LoRA 参考图'
  }else if(entry.kind==='checkpoint'){
    files=spec.presets.find(p=>p.model===entry.model)?.refs||[];kind='anima_checkpoint_examples';label='模型参考图'
  }
  return files.length?'<img loading="lazy" decoding="async" src="/media/'+kind+'/'+encodeURIComponent(files[0])+'?thumb=true" alt="'+label+'" title="'+label+'">':'<span class="preset-no-preview">暂无预览</span>'
}
function renderBatchPreset() {
  const d=presetEditing,cat=presetCatalog()
  if(!d){
    return pageToolbar('预定队列','',toolbarGroup('队列操作',btn('page','返回工作台','0')+btn('presetNew','新增预定队列','','primary')),'<small>'+esc(spec.name)+'</small>')+
      '<div class="preset-list">'+(cat.items.map(x=>'<article class="preset-list-card"><div class="preset-list-summary"><h2>'+esc(x.name)+'</h2><small>'+x.refs.length+' 项'+(x.id===cat.active?' · 当前启用':'')+'</small></div>'+
        '<div class="preset-list-preview">'+x.refs.slice(0,4).map((r,i)=>'<div class="preset-list-member">'+presetPreview(r)+'<small>'+String(i+1)+'. '+esc(presetName(r))+'</small></div>').join('')+'</div>'+
        '<div class="bar">'+btn('presetEdit','查看 / 编辑',x.id)+
        (x.id===cat.active?btn('presetDisable','取消启用',x.id,'quiet'):x.refs.length?btn('presetSelect','启用',x.id,'primary'):'')+btn('presetDelete','删除',x.id,'quiet')+'</div></article>').join('')||'<p class="sub">暂无预定队列</p>')+'</div>'
  }
  const rows=d.refs.map((r,i)=>{
    return '<article class="preset-entry"><div class="preset-entry-head"><div class="preset-entry-title"><div class="preset-entry-preview">'+presetPreview(r)+'</div><div><small>'+esc(presetKindName(r.kind))+' · '+(i+1)+'</small><h3>'+esc(presetName(r))+'</h3></div></div><div class="bar">'+
      (i?btn('presetUp','↑ 上移',String(i),'quiet'):'')+(i+1<d.refs.length?btn('presetDown','↓ 下移',String(i),'quiet'):'')+
      btn('presetRemove','移除',String(i),'quiet')+'</div></div>'+
      '<label>模型'+presetModelSelect(i,r.model)+'</label>'+
      (r.kind==='lora'?'<small class="preset-file">'+esc(r.file)+'</small><div class="preset-lora-fields"><label>权重<input type="number" step="0.05" data-preset-strength="'+i+'" value="'+esc(r.strength)+'"></label><label>触发词<input data-preset-trigger="'+i+'" value="'+esc(r.trigger)+'"></label></div>':'')+
      (r.kind==='checkpoint'?'<small>不加载 LoRA</small>':'')+'</article>'
  }).join('')
  return pageToolbar('预定队列','',toolbarGroup('队列操作',btn('presetList','返回列表')+btn('presetSave','保存队列','','primary')))+'<section class="preset-editor">'+
    '<div class="bar"><label class="preset-name"><span>队列名称</span><input id="presetName" maxlength="80" value="'+esc(d.name)+'" placeholder="输入队列名称"></label>'+btn('presetPick','＋ 添加条目')+'</div>'+
    '<h2>队列 · '+d.refs.length+' 项</h2><div id="presetRows">'+(rows||'<p class="sub">尚未添加条目</p>')+'</div></section>'
}
let presetPicker=null
function presetPickerOptions(kind){
  if(kind==='combo')return oldestCombos([...latest('full'),...latest('lora')].filter(r=>(r.data.workflow||'Anima')===spec.name&&!r.data.archived&&!r.data.deleted))
    .map(r=>({kind:'combo',ref:[r.id,r.rev],model:defaultPresetModel()}))
  if(kind==='lora')return presetLoraChoices().map(item=>({kind:'lora',...item,model:defaultPresetModel()}))
  return spec.name==='Anima'?spec.presets.map(p=>({kind:'checkpoint',model:p.model})):[]
}
function renderPresetPicker(){
  const p=presetPicker, kinds=['combo','lora',...(spec.name==='Anima'?['checkpoint']:[])]
  const items=p.options[p.kind]
  sheet('添加队列条目','<div class="bar preset-pick-tabs">'+kinds.map(k=>btn('presetPickKind',presetKindName(k),k,k===p.kind?'primary':'')).join('')+'</div>'+
    '<div class="preset-pick-grid">'+items.map((r,i)=>{const key=p.kind+':'+i;return '<article class="preset-pick-card" data-select-card="whole"><label class="art-select"><input type="checkbox" data-preset-choice="'+key+'" '+(p.chosen.has(key)?'checked':'')+' aria-label="'+esc(presetName(r))+'"></label>'+presetPreview(r)+'<strong>'+esc(presetName(r))+'</strong>'+(r.kind==='lora'?'<small>'+esc(r.file)+'</small>':'')+'</article>'}).join('')+
    (items.length?'':'<p class="sub">暂无可选条目</p>')+'</div><div class="bar"><small id="presetPickCount">已选择 '+p.chosen.size+' 项</small>'+btn('presetPickConfirm','加入队列','','primary')+'</div>',true)
}
function openPresetPicker(){
  presetPicker={kind:'combo',chosen:new Map(),options:Object.fromEntries(['combo','lora','checkpoint'].map(k=>[k,presetPickerOptions(k)]))}
  renderPresetPicker()
}
function redrawBatchPreset(){if(selected===6)$('main').innerHTML=renderBatchPreset()}
function queuedSnapshots() {
  return state?.generation_queue || []
}
function queueTotal() {
  return queuedSnapshots().reduce((count,snapshot)=>count+snapshot.count,0)
}
function generationButtonLabel() {
  return queueTotal()?'生成队列 · '+queueTotal()+' 项':selectedPreset().enabled?'生成预定批次 · '+selectedPreset().refs.length+' 组':'生成'
}
// Legacy snapshots may lack frozen display names. Resolve only exact full paths
// in the appropriate workflow, never names from a node reused for another file.
let queueLoraSources=new Map()
async function prepareQueueLoraSources(items) {
  const workflows=[...new Set(items.filter(item=>item.workflow!==spec?.name &&
    item.loras.some(l=>typeof l.display_name!=='string'||!l.display_name.trim())).map(item=>item.workflow))]
  const sources=new Map()
  for(const name of workflows) {
    if(!['Anima','Krea2'].includes(name))continue
    try{
      const draft=readDrafts()[name],prior=draft?.config
      const catalog=await api('catalog',prior?{name,[layoutKey(name)]:prior[layoutKey(name)]||animaEmptyLayout()}:{name})
      sources.set(name,{cards:catalog.cards,values:validDraft(draft,catalog)?prior.values:catalog.values})
    }catch{ /* A missing legacy catalog must not hide the frozen request. */ }
  }
  queueLoraSources=sources
}
function queueLoraName(workflow,member) {
  if(typeof member.display_name==='string'&&member.display_name.trim())return member.display_name
  const source=workflow===spec?.name?{cards:spec.cards,values}:queueLoraSources.get(workflow)
  const aliases=latest('setting').find(r=>r.data.name===aliasSetting)?.data.aliases||{}
  const suffix=workflow==='Anima'?'/lora_name':'/lora'
  const exact=(source?.cards||[]).filter(c=>source.values[c.id+suffix]===member.file)
  const alias=card=>{const name=aliases[workflow+':'+card.id];return typeof name==='string'&&name.trim()?name.trim():null}
  const byId=exact.find(c=>c.id===member.id)
  if(byId&&alias(byId))return alias(byId)
  const names=[...new Set(exact.map(alias))]
  return names.length===1&&names[0]?names[0]:member.file
}
// 按需展开具体冻结请求，不在高频进度轮询中传递完整生成图。
async function showQueueRequests(detail) {
  await prepareQueueLoraSources(detail.requests)
  const modeLabels={random:'随机',default:'默认',custom:'自定义',unknown:'旧版未记录'}
  const cards=detail.requests.map(r=>{
    const seeds=r.seeds.map((seed,index)=>(r.workflow==='Krea2'?(index===0?'首采':'二采'):'种子')+
      ' · '+(modeLabels[seed.mode] || '旧版未记录')+' · '+esc(seed.value)).join('；')
    const loras=r.loras.map(l=>esc(queueLoraName(r.workflow,l))+' · '+esc(l.strength)+(l.trigger?' · '+esc(l.trigger):'')).join('<br>') || '无启用 LoRA'
    const prompts='<p><b>正向</b><br>'+esc(r.prompts.positive)+'</p><p><b>负向</b><br>'+esc(r.prompts.negative)+'</p>'+
      (r.prompts.second?'<p><b>二采</b><br>'+esc(r.prompts.second)+'</p>':'')
    return '<article class="snapshot-row"><div class="snapshot-header"><b>请求 '+r.order+' · '+esc(r.title)+'</b>'+
      btn('queueRemoveRequest','移除此请求',JSON.stringify([detail.id,detail.token,r.id]),'quiet')+'</div>'+
      '<small>已冻结 · '+r.count+' 张 · '+esc(r.workflow)+' · '+esc(r.size.join(' × '))+'</small>'+
      '<small>模型：'+esc(r.model)+'</small><small>'+seeds+'</small><small>'+
      (r.final_upscale?(r.overwrite_upscale?'最终放大 · 覆盖原图':'最终放大 · 保留两张'):'未启用最终放大')+'</small>'+
      '<details><summary>LoRA 与提示词（'+r.loras.length+' 个）</summary><p>'+loras+'</p>'+prompts+'</details></article>'
  }).join('')
  sheet('批次请求 · '+detail.title,`<div data-queue-detail="${esc(detail.id)}"><div class="bar">${btn('queueBack','返回待生成快照','','quiet')}</div><p class="sub">${detail.requests.length} 项独立请求 · 按冻结顺序执行</p>${cards}</div>`,true)
}

function snapshotQueueContent() {
  const queue=queuedSnapshots()
  if (!queue.length) return '<p class="sub">暂无待生成快照</p>'
  return '<p class="sub">'+queue.length+' 组 · '+queueTotal()+' 项（最多100项），按加入顺序串行生成。</p>'+
    queue.map((item,index)=>{
      const loras=item.loras.map(l=>esc(queueLoraName(item.workflow,l))+' · '+esc(l.strength)).join('<br>') || '无启用 LoRA'
      const prompts=item.prompts.map((p,i)=>'<p><b>画面 '+(i+1)+' · 正向</b><br>'+esc(p.positive)+
        '<br><b>负向</b><br>'+esc(p.negative)+(p.second?'<br><b>二采</b><br>'+esc(p.second):'')+'</p>').join('')
      return '<article class="snapshot-row"><div class="snapshot-header"><b>'+(index+1)+'. '+esc(item.title)+'</b>'+
        '<div class="bar">'+btn('queueDetail','查看请求',item.id,'quiet')+btn('queueRemove','移除整组',item.id,'quiet')+'</div></div><small>'+esc(item.workflow)+' · '+item.count+' 项 · '+esc(item.size.join(' × '))+' · '+item.loras.length+' 个 LoRA'+(item.final_upscale ? ' · '+(item.overwrite_upscale?'放大覆盖原图':'放大保留两张'):'')+'</small>'+
        '<details><summary>查看锁定的 LoRA 与提示词</summary><p>'+loras+'</p>'+prompts+'</details></article>'
    }).join('')
}
// Mirror the generation plan's active-card gates; this is display only.
function dockActiveLoras(enabled) {
  const preset=spec.name==='Anima'&&spec.presets.find(p=>p.model===values[spec.profile.model])
  return enabled.filter(member=>{
    const card=spec.cards.find(c=>c.id===member.id)
    if(!card||!member.file)return false
    if(spec.name==='Krea2')return member.strength!==0
    if(card.refine&&!(values['2140/value']&&values['2131/use_refine']))return false
    return !preset?.disable_turbo_lora||!/(^|[_-])turbo([._-]|$)/i.test(String(member.file).split(/[\\/]/).pop())
  })
}
function comboMemberMatches(current, saved) {
  const trigger=value=>String(value||'').split(/[,\n]/).map(t=>t.trim()).filter(Boolean).join(',')
  return (!saved.id||saved.id===current.id)&&current.file===saved.file&&
    typeof current.strength==='number'&&current.strength===saved.strength&&trigger(current.trigger)===trigger(saved.trigger)
}
function dockSelectedCombo(enabled) {
  if(!loadedCombo||!['lora','full'].includes(loadedCombo.kind))return null
  const record=latest(loadedCombo.kind).find(r=>r.id===loadedCombo.id&&r.rev===loadedCombo.rev)
  if(!record)return null
  if(loadedCombo.kind==='lora'){
    const saved=loadedCombo.data.cards||[]
    if((loadedCombo.data.workflow||'Anima')!==spec.name||saved.length!==enabled.length||
      !saved.every((member,i)=>comboMemberMatches(enabled[i],member)))return null
  }else{
    const saved=loadedCombo.data.config
    if(saved?.name!==spec.name||!saved.values)return null
    const suffix=spec.name==='Anima'?'/enabled':'/on'
    const fileSuffix=spec.name==='Anima'?'/lora_name':'/lora'
    const list=Object.keys(saved.values).filter(key=>key.endsWith(suffix)&&saved.values[key]===true&&
      Object.hasOwn(saved.values,key.slice(0,-suffix.length)+fileSuffix)).map(key=>{
      const id=key.slice(0,-suffix.length)
      return {id,file:saved.values[id+fileSuffix],strength:saved.values[id+'/strength'],trigger:saved.values[id+'/trigger_words']}
    })
    const byId=new Map(list.map(member=>[member.id,member]))
    if(list.length!==enabled.length||!enabled.every(member=>byId.has(member.id)&&comboMemberMatches(member,byId.get(member.id))))return null
    if(spec.name==='Anima'&&JSON.stringify(saved.anima_layout?.order||[])!==JSON.stringify(spec.anima_layout?.order||[]))return null
  }
  return record.data.name||null
}
function dockQueuePresentation() {
  const count=dockQueueLabel()
  if(queueTotal()||selectedPreset().enabled){
    dockLoraExpanded=false
    return {label:count,title:count,aria:count,drawer:false,items:[]}
  }
  const enabled=members(),active=dockActiveLoras(enabled),name=dockSelectedCombo(enabled)
  const items=active.map(member=>({name:loraDisplayName(spec.name,member),file:member.file,strength:member.strength}))
  const chain=items.length?items.length+' 个 LoRA':'未启用 LoRA'
  const selected=name?(name+(active.length!==enabled.length?' · 部分生效':'')):
    (active.length?'自定义':'')
  const label=[selected,chain].filter(Boolean).join(' · ')
  const details=items.map(member=>member.name+' · '+member.file+' × '+member.strength).join('\n')
  if(!items.length)dockLoraExpanded=false
  return {label,title:[count,label,details].filter(Boolean).join('\n'),aria:count+' · '+label,
    drawer:items.length>0,items}
}
function dockLoraRows(items) {
  return items.map(member=>'<li title="'+esc(member.file+' × '+member.strength)+'">'+esc(member.name)+'</li>').join('')
}
function dockLoraDrawer(info) {
  const open=info.drawer&&dockLoraExpanded
  return '<div id="dockLoraDrawer" class="dock-lora-drawer" role="region" aria-label="当前 LoRA" '+(open?'':'hidden')+'><ul id="dockLoraRows" data-items="'+esc(JSON.stringify(info.items))+'">'+dockLoraRows(info.items)+'</ul></div>'
}
function refreshDockQueueIdentity() {
  const button=$('dockQueueButton')
  if(!button)return
  const info=dockQueuePresentation(),open=info.drawer&&dockLoraExpanded
  if(button.textContent!==info.label)button.textContent=info.label
  if(button.title!==info.title)button.title=info.title
  if(button.getAttribute('aria-label')!==info.aria)button.setAttribute('aria-label',info.aria)
  if(info.drawer){
    button.setAttribute('aria-expanded',String(open))
    button.setAttribute('aria-controls','dockLoraDrawer')
  }else{
    button.removeAttribute('aria-expanded')
    button.removeAttribute('aria-controls')
  }
  const drawer=$('dockLoraDrawer'),rows=$('dockLoraRows'),key=JSON.stringify(info.items)
  if(rows&&rows.dataset.items!==key){
    rows.innerHTML=dockLoraRows(info.items)
    rows.dataset.items=key
  }
  if(drawer)drawer.hidden=!open
}
function dockQueueLabel() {
  return '待生成快照 · '+queuedSnapshots().length+' 组 / '+queueTotal()+' 项'
}
function dockPresetStatus() {
  const p=selectedPreset()
  return p.enabled?'预定 · '+(p.name||'原有预定队列')+' · '+p.refs.length+' 组'+(queueTotal()?' · 本次优先已有快照，处理后可试生成':''):''
}
function batchDockControls() {
  const status=dockPresetStatus(),info=dockQueuePresentation()
  return '<div class="batch-dock-controls" aria-label="批次配置">'+
    '<button type="button" id="dockQueueButton" data-op="queueManage" class="batch-dock-queue" title="'+esc(info.title)+'" aria-label="'+esc(info.aria)+'" '+(info.drawer?'aria-controls="dockLoraDrawer" aria-expanded="'+dockLoraExpanded+'"':'')+'>'+esc(info.label)+'</button>'+
    dockLoraDrawer(info)+
    '<button type="button" id="dockQueueClear" data-op="queueClear" aria-label="清空待生成请求" '+(queueTotal()?'':'hidden')+'>清空</button>'+
    btn('batchPreset','预定批次')+btn('queueStageOne','追加当前 1 张')+
    '<small id="dockPresetStatus" role="status" '+(status?'':'hidden')+'>'+esc(status)+'</small>'+
    '<button type="button" id="presetTrialButton" data-op="presetTrial" hidden>试生成</button></div>'
}
async function showQueueManager() {
  await prepareQueueLoraSources(queuedSnapshots())
  previousQueue=JSON.stringify(queuedSnapshots())
  sheet('待生成快照','<div id="snapshotQueueContent">'+snapshotQueueContent()+'</div>',true)
  updateQueueControls()
}
function updatePresetTrialControl() {
  const button=$('presetTrialButton')
  if(!button)return
  const p=selectedPreset(),available=p.enabled&&p.refs.length>0
  button.hidden=!available
  button.disabled=!available||generating||stagingSnapshot||queueTotal()>0
  button.textContent=presetTrialInFlight?'试生成中…':'试生成'
  button.title=queueTotal()?'已有待生成快照，请先处理':available?'仅使用首项：'+presetName(p.refs[0]):''
  if(presetTrialInFlight)button.setAttribute('aria-busy','true')
  else button.removeAttribute('aria-busy')
}

// 提交期间禁用冲突操作；弹窗及浮动栏遵守同一状态。
function updateQueueControls() {
  const busy = generating || stagingSnapshot
  for (const button of document.querySelectorAll('[data-op="generate"], [data-op="queueStage"], [data-op="queueStageOne"], [data-op="queueRemove"], [data-op="queueRemoveRequest"], [data-op="queueClear"], [data-op="queueDetail"], [data-op="queueManage"], [data-op="queueBack"], [data-op="batchPreset"], [data-op="presetSave"], [data-op="presetAdd"], [data-op="presetUp"], [data-op="presetDown"], [data-op="presetRemove"]')) {
    button.disabled = busy
  }
  updatePresetTrialControl()
}

function refreshSnapshotQueue() {
  const panel=$('snapshotQueueContent')
  const next=JSON.stringify(queuedSnapshots())
  if (panel && next!==previousQueue) {
    panel.innerHTML=snapshotQueueContent()
    previousQueue=next
    updateQueueControls()
  }
  refreshDockQueueIdentity()
  if($('dockQueueClear')) $('dockQueueClear').hidden=!queueTotal()
  const status=$('dockPresetStatus'),label=dockPresetStatus()
  if(status){status.hidden=!label;if(status.textContent!==label)status.textContent=label}
  updatePresetTrialControl()
  const generate=document.querySelector('.generation-dock [data-op="generate"]')
  if(generate) generate.textContent=generationButtonLabel()
  if ($('batchCountLabel')) $('batchCountLabel').textContent=batchCountLabel()
  if ($('batchCountTotal')) $('batchCountTotal').textContent=batchCountTotal()
}
function currentGenerationPayload(single = false) {
  assertSeedInputs()
  // 单张追加只冻结当前主提示词，不消耗或修改表单中的分镜、张数。
  const scenes=single?[]:normalizeScenes(form.scenes).split('\n').filter(line=>line.trim())
  const count=single?1:Number(form.count || 1)
  if(!Number.isInteger(count)||count<1||count*Math.max(1,scenes.length)>100)
    throw Error('每批请输入 1–100 张')
  return {...form,count,config:structuredClone(config()),topic:topic?[topic.id,topic.rev]:null,scenes}
}
function batchCountLabel() {
  const group=selectedPreset().enabled&&!queueTotal()?'每组':'本批'
  return form.scenes.split('\n').some(line=>line.trim()) ? group+'每个分镜生成张数' : group+'生成张数'
}
function batchCountTotal() {
  const scenes = Math.max(1, form.scenes.split('\n').filter(line=>line.trim()).length)
  const count = Number(form.count || 1)
  const groups=selectedPreset().enabled&&!queueTotal()?selectedPreset().refs.length:1
  const total=count*scenes*groups
  return Number.isInteger(count) && count >= 1 && total <= 100
    ? '本批共'+total+(spec.name==='Krea2'?' 个候选（每个保存两阶段图片）':' 张')
    : '每批请输入 1–100 张'
}
function batchCancelButton() {
  const list = currentBatchJobs()
  const pending = list.filter(j=>['排队','运行','暂停','提交中'].includes(j.state))
  return pending.length && pending[0].plan.batch ? btn('cancelBatch','取消本批',pending[0].plan.batch,'quiet') : ''
}
function currentBatchProgress() {
  const list = currentBatchJobs()
  if (!list.length) return '<p class="sub">暂无生成任务</p>'
  const counts = ['完成','运行','提交中','排队','暂停','取消中','失败','取消'].map(name=>[name,list.filter(j=>j.state===name).length])
  const snapshots = new Set(list.map(j=>j.plan.queue_snapshot).filter(Boolean))
  const title = snapshots.size ? '批次队列 · '+snapshots.size+' 组' : list[0].plan.title
  return `<div class="batch-summary"><b>${esc(title)}</b><small>${list.length} 项任务</small><div class="batch-status">${counts.filter(([,count])=>count>0).map(([name,count])=>`<span data-state="${esc(name)}">${esc(name)} ${count}</span>`).join('')}</div></div><div class="grid batch-jobs">${jobs(list)}</div>`
}
function currentBatchArt() {
  const list=currentBatchJobs()
  if(!list.length) return ''
  syncBatchSelection()
  const items=currentBatchItems()
  return '<div class="bar batch-art-heading"><h3>当前批次候选图</h3><small>'+items.length+' 张</small>'+
   (items.length && currentBatchTerminal()?'<small id="batchSelectionCount">已选 '+batchChosen.size+' / '+items.length+' 张</small>'+btn('batchPrune','选择成果','','primary'):'')+'</div>'+
   (items.length?'<div class="grid batch-art">'+gallery(items,true)+'</div>':'<p class="sub">生成结果保存后，可直接在这里预览和验收。</p>')
}
function workbenchResults() {
  previousProgress=currentBatchProgress()
  previousResults=currentBatchArt()
  return `<section class="workbench-results" id="workspaceResults"><div class="bar workbench-results-head"><h2>生成进度与图片</h2>${btn('page','作品图库','2','quiet')}<button type="button" id="batchCleanup" class="batch-cleanup-button" data-op="batchHide" ${currentBatchTerminal()?'':'hidden'} ${batchDecisionBusy?'disabled':''}>一键清理批次</button><span id="progressCancel">${batchCancelButton()}</span><button type="button" class="quiet" id="resultsToggle" data-op="toggleResults" aria-controls="workspaceResultsBody" aria-expanded="${!resultsCollapsed}">${resultsCollapsed?'▾ 展开':'▴ 收起'}</button></div><div id="workspaceResultsBody" ${resultsCollapsed?'hidden':''}><div id="workspaceProgress" aria-live="polite">${previousProgress}</div><div id="workspaceArt">${previousResults}</div></div></section>`
}
function setResultsCollapsed(collapsed) {
  resultsCollapsed=collapsed
  sessionStorage.setItem('hueloom-results-collapsed',collapsed?'1':'0')
  try {localStorage.setItem('hueloom-results-collapsed',collapsed?'1':'0')} catch {}
  if (!$('workspaceResultsBody')) return
  $('workspaceResultsBody').hidden=collapsed
  $('resultsToggle').setAttribute('aria-expanded',String(!collapsed))
  $('resultsToggle').textContent=collapsed?'▾ 展开':'▴ 收起'
}
function updateBatchCleanupControl() {
  const button=$('batchCleanup')
  if (button) {
    button.hidden=!currentBatchTerminal()
    button.disabled=batchDecisionBusy
  }
}
function refreshWorkbenchResults() {
  if (!$('workspaceProgress')) return
  updateBatchCleanupControl()
  const cancel = batchCancelButton()
  for (const id of ['stickyCancel','progressCancel']) {
    const el = $(id)
    if (el && el.innerHTML !== cancel) el.innerHTML = cancel
  }
  const progress=currentBatchProgress()
  const art=currentBatchArt()
  if(progress!==previousProgress) {
    $('workspaceProgress').innerHTML=progress
    previousProgress=progress
  }
  if(art!==previousResults && !$('imagePreview').open) {
    $('workspaceArt').innerHTML=art
    previousResults=art
  }
}


const candidateLabels = { pending: '待筛选', confirmed: '已采用', ignored: '已忽略', all: '全部状态' }
const candidateDisplayStatus = row => row.status === 'deleted' ? 'ignored' : row.status
const candidateFilters = { date: '', group: '', category: '', status: 'pending' }
let candidateData = null, candidateSequence = 0, candidateControlsKey = '', candidateViewKey = ''
let candidateFlight = false
function candidateFilterControls(data) {
  const filters = [
    ['date', '探索日期', [['', '最新探索日'], ['all', '全部日期'], ...(data?.dates || []).map(x=>[x,x])]],
    ['group', '题材群', [['', '全部题材群'], ...(data?.groups || []).map(x=>[x,x])]],
    ['category', '创作类型', [['', '小剧场 / 精美插画'], ...(data?.categories || ['小剧场','精美插画']).map(x=>[x,x])]],
    ['status', '筛选状态', Object.entries(candidateLabels)],
  ]
  return filters.map(([key,label,options])=>
    '<div class="candidate-filter"><label for="candidate-'+key+'">'+label+'</label>'+
    select('candidate-'+key,options,candidateFilters[key])+'</div>'
  ).join('')
}
// Metadata lives in direction for V1/V2 compatibility; never mutate the stored candidate.
function candidateDirection(row) {
  const original=String(row.data.direction||'')
  let direction=original, orientation='', tracks=[], bgmStatus=''
  const marker=/【\s*BGM\s*(?:备选|推荐|候选)?[^】]*】|(?:^|\n)\s*(?:BGM\s*(?:备选|推荐|候选)|推荐\s*BGM)\s*[:：]/i.exec(direction)
  if(marker){
    let tail=direction.slice(marker.index+marker[0].length).trim()
    direction=direction.slice(0,marker.index).trim()
    const status=/(?:抖音(?:投稿)?(?:实际)?可用性|可用性)\s*[:：]?\s*([^。；;\n]+)/.exec(tail)
    if(status) bgmStatus=status[1].trim()
    tail=tail.split(/(?:^|[。；;\n]\s*)(?:曲目信息|曲目来源|来源链接|来源)\s*[:：]|(?:^|[。；;\n]\s*)(?:抖音(?:投稿)?(?:实际)?可用性|可用性)\s*[:：]?|https?:\/\//i)[0]
    const rows=tail.replace(/\r/g,'').split(/[；;\n]+/).map(x=>x.trim()).filter(Boolean)
    tracks=rows.map(item=>{
      let text=item.replace(/^\s*(?:\d+[.、．)）]|[-•])\s*/,'').replace(/[。；;]+$/,'').trim()
      if(!text||/^未(?:核实|确认)|^不足/.test(text))return {title:text,meta:'',copy:false}
      let title=text,meta=''
      // Fullwidth parentheses in current records are credits/evidence; ASCII
      // parentheses within a title (e.g. a pure-music edition) remain intact.
      const credit=/^(.*?)\s*（([^（）]+)）$/.exec(title)
      if(credit&&!/^(?:纯音(?:乐)?版?|钢琴版|伴奏版|纯享版|现场版|Live|Instrumental|Piano Version|Acoustic)$/i.test(credit[2].trim())){title=credit[1].trim();meta=credit[2].trim()}
      else{
        const separated=/^(.*?)\s+[—–－-]\s+(.+)$/.exec(title)
        if(separated){title=separated[1].trim();meta=separated[2].trim()}
      }
      title=title.replace(/^《([^》]+)》$/,'$1').trim()
      return {title,meta,copy:!!title&&!/https?:\/\//i.test(title)}
    }).filter(t=>t.title).slice(0,3)
  }
  const shape=/(?:^|[\n。；;])\s*(?:推荐画幅|画幅建议|建议画幅)\s*[:：]\s*(横图|竖图|横版|竖版|横板|竖板)\s*(?:[（(]\s*(\d{1,3}\s*[:：]\s*\d{1,3})\s*[）)]|(\d{1,3}\s*[:：]\s*\d{1,3}))?\s*[。；;]?/.exec(direction)
  if(shape){
    orientation=(shape[1].startsWith('横')?'横图':'竖图')
    const ratio=(shape[2]||shape[3]||'').replace(/\s/g,'').replace('：',':')
    if(ratio)orientation+='（'+ratio+'）'
    direction=(direction.slice(0,shape.index)+(shape.index>0&&/^[。；;]/.test(shape[0])?shape[0][0]:'')+direction.slice(shape.index+shape[0].length)).trim()
  }
  return {direction,orientation,tracks,bgmStatus}
}
function candidateMetadataMarkup(row,info=candidateDirection(row)){
  return (info.orientation?'<p class="candidate-orientation"><strong>推荐画幅</strong><span>'+esc(info.orientation)+'</span></p>':'')+
    (info.tracks.length?'<div class="candidate-bgm"><strong>推荐 BGM</strong><ul>'+info.tracks.map((track,index)=>
      '<li>'+(track.copy?'<button type="button" class="candidate-track" data-op="copyCandidateBgm" data-key="'+esc(JSON.stringify([row.id,index]))+'" title="复制曲名">'+esc(track.title)+'</button>':'<span>'+esc(track.title)+'</span>')+
      (track.meta?'<small>'+esc(track.meta)+'</small>':'')+'</li>').join('')+'</ul>'+
      (info.bgmStatus?'<small class="candidate-bgm-status">投稿可用性：'+esc(info.bgmStatus)+'</small>':'')+'<small role="status" class="candidate-bgm-copy-status"></small></div>':'')
}
function candidateDecisionButtons(row) {
  if(row.status==='pending') return btn('candidateAdopt','已采用',row.id,'primary')+btn('candidateIgnore','忽略',row.id,'quiet')
  if(row.status==='confirmed') return btn('candidateCreate','带入工作台',row.id)+
    (row.feedback_revision?btn('candidateIgnore','改为忽略',row.id,'quiet'):'')
  if(row.status==='ignored'&&row.feedback_revision) return btn('candidateAdopt','改为已采用',row.id,'quiet')
  return ''
}
function candidateCard(row) {
  const c = row.data, info=candidateDirection(row)
  const title = c.title || '历史忽略记录'
  const metadata = [row.group,c.ip,row.category,row.date,c.title,c.summary,c.direction,c.persona,c.format,c.relationships,c.conflict,c.popularity,...(c.characters||[]),c.source?.author].join(' ').toLowerCase()
  const controls = row.status === 'deleted' ? '' : btn('candidateDetail','详情',row.id)+candidateDecisionButtons(row)
  const copy = row.status!=='deleted' && (c.schema_version===2 || c.panels?.length)
    ? btn('candidateQuickCopy','复制提示词',row.id).replace('<button ','<button aria-expanded="false" aria-haspopup="dialog" ') : ''
  return '<article class="candidate-card" data-candidate-id="'+esc(row.id)+'" data-text="'+esc(metadata)+'">'+
    '<div class="candidate-card-meta"><small>'+esc(row.date)+' · '+esc(row.group)+'</small><span class="candidate-state" data-candidate-status="'+esc(candidateDisplayStatus(row))+'">'+esc(candidateLabels[candidateDisplayStatus(row)])+'</span></div>'+
    '<h3>'+esc(title)+'</h3>'+
    (c.summary ? '<p class="candidate-summary">'+esc(c.summary)+'</p>' : '<p class="sub">历史正文已移除，仅保留去重记录。</p>')+
    (c.ip||c.persona||c.characters?.length ? '<p class="candidate-characters"><small>'+esc([c.ip!==row.group?c.ip:'',c.persona?'代入 '+c.persona:'', ...(c.characters||[])].filter(Boolean).join(' · '))+'</small></p>':'')+
    (info.direction ? '<p class="candidate-direction"><span>原创方向</span> '+esc(info.direction)+'</p>':'')+
    candidateMetadataMarkup(row,info)+
    (c.source ? '<small class="candidate-source">'+esc(c.source.author)+' · '+esc(c.source.type)+'</small>':'')+
    (c.schema_version===2 ? '<small class="candidate-prompt-count">'+esc(c.format || '精美插画')+' · '+(c.format?'Gemini 创作委托':'Anima / Krea2 创作指令')+'</small>' : '')+
    (c.panels?.length ? '<small class="candidate-prompt-count">Anima / Krea2 · '+c.panels.length+' 张独立画面</small>':'')+
    '<div class="bar candidate-actions">'+copy+controls+'</div></article>'
}
function candidateResults(data) {
  if (!data) return '<p class="sub">正在读取本机候选收件箱…</p>'
  if (!data.candidates.length) {
    const text = data.runs.length ? '当前日期与筛选条件下没有 '+candidateLabels[candidateFilters.status]+' 候选。可切换日期或状态查看记录。'
      : '尚未收到结构化探索包。Dots 离线补传或手动导入 JSON 后，才会显示候选；Page 报告本身不会自动入库。'
    return '<div class="candidate-empty"><h3>暂无候选</h3><p>'+esc(text)+'</p></div>'
  }
  return data.categories.map(category=>{
    const rows=data.candidates.filter(r=>r.category===category)
    if(!rows.length) return ''
    return '<section class="candidate-category"><header class="candidate-category-heading"><h3>'+esc(category)+'</h3><small>'+rows.length+' 项</small></header>'+
      data.groups.map(group=>{
        const groupRows=rows.filter(r=>r.group===group)
        return groupRows.length?'<div class="candidate-group"><h4>'+esc(group)+' <small>'+groupRows.length+' 项</small></h4><div class="candidate-grid">'+groupRows.map(candidateCard).join('')+'</div></div>':''
      }).join('')+'</section>'
  }).join('')
}
function candidateSummary(data){
  if(!data) return '<span class="sub">读取中</span>'
  const c=data.counts
  return '<strong>'+c.pending+'<small> 待筛选</small></strong><span>'+c.confirmed+' 已采用</span><span>'+(c.ignored+c.deleted)+' 已忽略</span>'+
    '<span class="candidate-date-label">'+esc(data.date==='all'?'全部日期':data.date || '尚无探索日')+'</span>'
}
function candidateWorkspace() {
  candidateControlsKey = ''; candidateViewKey = ''
  return '<section id="candidateInbox" class="candidate-inbox" aria-label="每日探索候选">'+
    '<div class="bar candidate-inbox-title"><div><h2>每日探索候选</h2><p class="sub">12 个题材群 · 每群目标 3 项 · 只收集可靠来源，按实际数量交付</p></div>'+
    toolbarGroup('收件箱操作',btn('candidateRefresh','刷新收件箱')+btn('candidateFile','导入 JSON'))+
    '<input type="file" id="candidateFileInput" accept=".json,application/json" hidden></div>'+
    '<div id="candidateControls" class="candidate-filters">'+candidateFilterControls(candidateData)+'</div>'+
    '<div id="candidateSummary" class="candidate-summary-line" aria-live="polite">'+candidateSummary(candidateData)+'</div>'+
    '<div id="candidateFeedback" class="candidate-feedback" role="status"></div>'+
    '<div id="candidateContent">'+candidateResults(candidateData)+'</div></section>'
}
function drawCandidateData(data) {
  const controls = JSON.stringify([data.dates,data.groups,data.categories])
  if(controls!==candidateControlsKey) {
    $('candidateControls').innerHTML=candidateFilterControls(data)
    candidateControlsKey=controls
  }
  const view=JSON.stringify([data,candidateFilters])
  if(view===candidateViewKey) return
  $('candidateSummary').innerHTML=candidateSummary(data)
  $('candidateContent').innerHTML=candidateResults(data)
  candidateViewKey=view
  narrow()
}
async function refreshCandidates(force=false) {
  if(selected!==4 || !$('candidateContent') || (candidateFlight&&!force)) return
  const sequence=++candidateSequence
  candidateFlight=true
  if(force) $('candidateFeedback').textContent='正在读取本机收件箱…'
  try {
    const data=await api('candidate-list',{...candidateFilters})
    if(sequence!==candidateSequence || selected!==4 || !$('candidateContent')) return
    candidateData=data
    drawCandidateData(data)
    $('candidateFeedback').textContent=''
  } catch(error) {
    if(sequence===candidateSequence && selected===4 && $('candidateFeedback'))
      $('candidateFeedback').textContent='收件箱读取失败：'+error.message
  } finally {if(sequence===candidateSequence) candidateFlight=false}
}
function candidateRow(id) {
  const row=candidateData?.candidates.find(item=>item.id===id)
  if(!row || row.status==='deleted') throw Error('候选已变化，请刷新收件箱')
  return row
}
function candidateLink(url) {
  try {
    const u=new URL(url)
    if(u.protocol==='https:'&&!u.username&&!u.password)
      return '<a href="'+esc(u.href)+'" target="_blank" rel="noopener noreferrer">打开原作品 ↗</a>'
  }catch{}
  return '<span class="sub">来源链接不可用</span>'
}
// 从不可变候选原始分镜派生请求，不修改 JSON、去重指纹或已导入历史。
const CANDIDATE_PROMPT_MODELS = ['Anima','Krea2']
// V2 只提供创作框架，故事分镜数量由 Gemini 后续创作决定。
function candidateBriefPrompt(row, model) {
  const c=row.data, story=row.category==='小剧场', isAnima=model==='Anima', info=candidateDirection(row)
  const storyFormats = {
    '单图情境':'只设计一张完整、可独立理解的画面，在其中体现核心冲突。',
    '多人反应集':'共用同一故事前提，每个角色分开呈现，不要求连续剧情或相同反应；各角色的回应必须与其人设、关系匹配。避免无关角色同框。画面数由创作需要合理决定。',
    '连续小剧场':'设计连贯小剧场，按剧情需要决定画面数和叙述节奏，不强制固定数量。',
  }
  if (story && !Object.hasOwn(storyFormats,c.format)) throw Error('未知小剧场形式')
  const formatInstruction = story ? storyFormats[c.format] :
    '输出一份完整画面设计，可补充独立构图变体建议但不要拼成一张图。'
  const lines=[
    story?'请 Gemini 担任二次元小剧场编剧、分镜与生图提示词设计师。以下是选题框架，不是已定稿剧情或分镜。':
      '请根据下列原创插画情境设计独立画面，并输出 ComfyUI 生图提示词。',
    '作品：'+c.ip,
    '题材：'+c.title,
    '角色：'+c.characters.join('、'),
    story?'小剧场形式：'+c.format:'类型：精美插画',
    story?'第一人称代入身份：'+c.persona:'',
    (story?'故事前提：':'插画情境：')+c.summary,
    (story?'情绪/框架方向：':'构图方向：')+info.direction,
    info.orientation?'推荐画幅：'+info.orientation:'',
    story?'人物关系：'+c.relationships:'',
    story?'核心情绪冲突：'+c.conflict:'',
    '原作设定依据：',
    ...c.canon.map(item=>item.title+'：'+item.evidence+'（'+item.url+'）'),
    '',
    '创作要求：核对原作的人设、外观、背景、经历及关系；不确定的设定说明不确定，不擅自编造成原作事实；保留角色间的性格差异，不 OOC，不照搬原作台词或情节。',
    story?'用户始终第一人称代入，可描述其动作、处境与镜头视角，但禁止为用户编写任何直接或间接台词。只为角色写台词。请由你完善剧情、角色台词与分镜；明确区分每张独立画面及其角色台词。':'允许日常、季节、节日、经典场景的原创诠释和幻想构图；不强求宏大场景，也不要复刻原作构图。突出角色识别度及自然的表情、动作与气氛。构图遵照 Anima 稳定生成能力，优先单角色、主体明确、自然动作、可控背景，避免复杂多人交互、极端透视、繁琐道具与过度堆叠；复杂创意简化呈现，不能稳定生成则标明限制并调整。',
    formatInstruction,
    '对每张最终独立画面分别写明出场角色、动作表情、视角、环境与光色；台词和图像提示词分开，图像不嵌入文字（后期另加）。每张提示词均须自包含，不引用上一张。',
    isAnima?'每张图片输出 Anima 正向和负向英文逗号分隔标签列表，优先使用可核实的 Danbooru/Anima 标签；不编造 LoRA 或独有标签。':
      '每张图片输出 Krea2 正向英文自然语言画面描述、独立简洁英文负向排除项；不用 Danbooru 标签堆叠，不编造 LoRA。',
    '不要输出其他模型的提示词、@触发词或 <lora:...>。不要实际生成图片。'+(story?'输出原创剧情/框架、按图列出的角色台词与独立正负向提示词。':'输出画面构图及独立正负向提示词。'),
  ]
  return lines.filter(Boolean).join('\n')
}
function candidateBriefMarkup(row) {
  const story=row.category==='小剧场'
  const models=CANDIDATE_PROMPT_MODELS.map(model=>{
    const key=JSON.stringify([row.id,0,model])
    return '<div class="candidate-model-prompt" data-model="'+model+'"><div class="candidate-ai-head">'+
      btn('copyCandidateAi','复制'+model+'提示词',key,'quiet')+
      '<small class="candidate-copy-status" role="status" data-prompt-index="0" data-prompt-model="'+model+'"></small></div>'+
      '<details><summary>查看 '+model+(story?' Gemini 创作委托':' 创作指令')+'</summary><pre class="candidate-prompt-text">'+
      esc(candidateBriefPrompt(row,model))+'</pre></details></div>'
  }).join('')
  return '<section><h3>'+(story?'Gemini 创作委托':'插画创作指令')+'</h3><p class="sub">'+
    (story?'复制按钮复制的是完整选题委托，不是最终生图提示词。交给 Gemini 完善剧情、角色台词和分镜，并生成每张图独立的对应模型提示词。':
     '复制下方创作指令交给 AI 获取对应模型的英文正负向提示词。')+
    '</p><div class="candidate-models">'+models+'</div></section>'
}
function candidateBriefDetail(row) {
  const c=row.data, story=row.category==='小剧场', info=candidateDirection(row)
  return '<section><h3>'+(story?'故事框架':'插画情境')+'</h3>'+
    '<p>作品：'+esc(c.ip)+' · 角色：'+esc(c.characters.join('、'))+'</p>'+
    (story?'<p><b>形式</b> '+esc(c.format)+'</p><p><b>第一人称代入</b> '+esc(c.persona)+'</p>':'')+
    '<p class="candidate-body"><b>'+(story?'故事前提':'原创情境')+'</b>'+esc(c.summary)+'</p>'+
    (story?'<p><b>人物关系</b> '+esc(c.relationships)+'</p><p><b>核心冲突</b> '+esc(c.conflict)+'</p><p><b>情绪方向</b> '+esc(info.direction)+'</p>':
     '<p><b>构图方向</b> '+esc(info.direction)+'</p><p><b>人气依据</b> '+esc(c.popularity)+'</p>')+candidateMetadataMarkup(row,info)+'</section>'+
    '<section><h3>原作设定依据</h3>'+c.canon.map(item=>'<p><b><a href="'+esc(item.url)+'" target="_blank" rel="noopener noreferrer">'+esc(item.title)+'</a></b></p><p class="candidate-body">'+esc(item.evidence)+'</p>').join('')+'</section>'+
    candidateBriefMarkup(row)
}

function candidateAiPrompt(row, index, model) {
  const c = row.data
  if (c.schema_version===2) {
    if (index!==0 || !CANDIDATE_PROMPT_MODELS.includes(model)) throw Error('未知创作指令')
    return candidateBriefPrompt(row,model)
  }
  const p = c.panels?.[index]
  if (!Number.isInteger(index) || !p) throw Error('分镜已经变化，请重新打开候选详情')
  if (!CANDIDATE_PROMPT_MODELS.includes(model)) throw Error('未知提示词模型')
  const story = row.category === '小剧场'
  const isAnima = model === 'Anima', info=candidateDirection(row)
  const lines = [
    isAnima?'请作为 ComfyUI Anima 二次元生图提示词专家，将下方这一张画面的创作需求转换为 Anima 可用的英文标签提示词。不要生成图片，也不要返回剧情、分析或其他分镜。':
      '请作为 ComfyUI Krea2 二次元生图提示词专家，将下方这一张画面的创作需求转换为 Krea2 可用的英文自然语言提示词。不要生成图片，也不要返回剧情、分析或其他分镜。',
    '',
    '作品：'+(c.ip || row.group),
    '题材：'+c.title,
    '类型：'+row.category,
    '当前画面：第 '+(index+1)+' / '+c.panels.length+' 张（仅生成这一张）',
    c.characters?.length?'候选角色（仅按本张实际出镜选择）：'+c.characters.join('、'):'',
    c.persona?'用户代入身份：'+c.persona:'',
    '原创方向（仅作理解，不添加其他画面的内容）：'+info.direction,
    info.orientation?'推荐画幅：'+info.orientation:'',
    '本张画面：'+p.visual,
    p.caption?'本张文案（仅用于理解情绪，不要求画中文字）：'+p.caption:'',
    '',
    '请遵守：',
    isAnima?'1. 根据 IP 和本张实际出现的人物核对官方角色外观与身份。优先使用已知的 Danbooru/Anima 英文标签，准确区分人物数量、角色名、发色发型、瞳色、服饰和道具；不确定的专用标签不要编造，以可验证的通用视觉标签表达。':
      '1. 根据 IP 和本张实际出现的人物核对官方角色外观与身份，用清晰英文自然语言描述人物数量、角色名以及可辨认的发色发型、瞳色、衣着和道具。多人物明确各自动作、位置与视线，不要求 Danbooru 标签、不编造模型专用词。',
    '2. 仅描述可在本张画面中看到的动作、表情、人物关系、环境、构图、镜位、距离、光影与色彩。不把故事摘要、台词或抽象情绪直接作为提示词，也不让未出镜角色凭空出现。',
    story?'3. 保持第一人称沉浸与系列人物外观、服饰、场景的连续性；按本张明确镜头决定是否呈现代入者的手部或身体，不默认将代入者完整画入画面；不要拼接其他分镜。':'3. 强调精美插画的视觉构图、光色层次与主体，不默认添加漫画分格或额外人物。',
    isAnima?'4. 正向为英文、逗号分隔的标签列表（非自然语言叙述），优先主体与数量、动作表情、镜头构图、环境、光照和必要质量标签。负向为独立的英文逗号分隔标签列表，避免误增人物、错误肢体、文字、水印等实际问题；不排斥本张原本需要的内容。':
      '4. 正向为一段完整、具体、连贯的英文自然语言画面描述，从主体与空间关系到姿势表情、视角构图、环境、光色、材质和二次元视觉风格。明确真正想看到的内容，避免泛化质量词堆砌、标签列表、冗长剧情或强制摄影风格。负向为当前 HueLoom Krea2 工作流独立使用的简洁英文排除项，仅排除与本张不符的实际问题，不否定所需主体。',
    '5. 不添加 @ 触发词、LoRA 名称或 <lora:...> 语法，不编造模型专用词或采样参数；这些由 HueLoom 工作流单独配置。除非本张明确要求，避免对白气泡、字幕和水印，文案留给后期。',
    isAnima?'6. 只输出下面两个区块，每个区块一行标签，不要添加 Markdown 代码围栏或说明：':
      '6. 只输出下面两个区块，正向一段英文自然语言，负向独立一行简洁英文排除项，不要添加 Markdown 代码围栏或说明：',
    '正向提示词：',
    '负向提示词：',
  ]
  return lines.filter((line,i)=>line!=='' || i===1).join('\n')
}
function candidatePromptMarkup(row, panel, index) {
  const label = row.category==='小剧场'?'分镜 '+(index+1):'画面 '+(index+1)
  const models = CANDIDATE_PROMPT_MODELS.map(model=>{
    const key = JSON.stringify([row.id,index,model])
    return '<div class="candidate-model-prompt" data-model="'+model+'"><div class="candidate-ai-head">'+
      btn('copyCandidateAi','复制'+model+'提示词',key,'quiet')+
      '<small class="candidate-copy-status" role="status" data-prompt-index="'+index+'" data-prompt-model="'+model+'"></small></div>'+
      '<details><summary>查看 '+model+' 完整指令</summary><pre class="candidate-prompt-text">'+
      esc(candidateAiPrompt(row,index,model))+'</pre></details></div>'
  }).join('')
  return '<li><p class="candidate-body">'+esc(panel.visual)+'</p>'+
    (panel.caption?'<p class="candidate-caption">'+esc(panel.caption)+'</p>':'')+
    '<div class="candidate-ai"><p class="candidate-model-label">'+label+' · 发给 AI 的提示词生成指令</p>'+
    '<div class="candidate-models">'+models+'</div></div></li>'
}
let candidateCopyPopover=null, candidateCopyAnchor=null
function closeCandidateCopy() {
  const pop=candidateCopyPopover, anchor=candidateCopyAnchor
  if(!pop)return
  candidateCopyPopover=null
  candidateCopyAnchor=null
  anchor?.setAttribute('aria-expanded','false')
  if(pop.matches(':popover-open'))pop.hidePopover()
  pop.remove()
  window.removeEventListener('resize',placeCandidateCopy)
  document.removeEventListener('scroll',placeCandidateCopy,true)
  document.removeEventListener('pointerdown',candidateCopyOutside,true)
  document.removeEventListener('keydown',candidateCopyEscape,true)
}
function candidateCopyOutside(event) {
  if(!candidateCopyPopover?.contains(event.target)&&!candidateCopyAnchor?.contains(event.target))closeCandidateCopy()
}
function candidateCopyEscape(event) {
  if(event.key!=='Escape')return
  const anchor=candidateCopyAnchor
  closeCandidateCopy()
  anchor?.focus({preventScroll:true})
  event.preventDefault()
  event.stopPropagation()
}
function placeCandidateCopy() {
  const pop=candidateCopyPopover, anchor=candidateCopyAnchor
  if(!pop?.matches(':popover-open')) return
  if(!anchor?.isConnected) {closeCandidateCopy();return}
  const r=anchor.getBoundingClientRect(), gap=6, edge=8
  if(r.bottom<edge||r.top>innerHeight-edge) {closeCandidateCopy();return}
  pop.style.maxHeight=Math.max(1,innerHeight-2*edge)+'px'
  const above=r.top-edge-gap, below=innerHeight-r.bottom-edge-gap
  const upward=above>=pop.scrollHeight+2 || above>=below
  pop.style.maxHeight=Math.max(1,upward?above:below)+'px'
  const x=Math.max(edge,Math.min(r.left,innerWidth-edge-pop.offsetWidth))
  const y=upward?r.top-gap-pop.offsetHeight:r.bottom+gap
  pop.style.left=x+'px'
  pop.style.top=Math.max(edge,y)+'px'
}
function candidateQuickCopy(id, anchor) {
  if(candidateCopyPopover) {
    const same=anchor===candidateCopyAnchor
    closeCandidateCopy()
    if(same)return
  }
  const row=candidateRow(id), c=row.data
  const brief=c.schema_version===2
  const panels=brief?[null]:(c.panels||[])
  if(!panels.length||!anchor) return
  const pop=document.createElement('div')
  pop.className='candidate-copy-popover'
  pop.setAttribute('popover','manual')
  pop.setAttribute('aria-label','复制提示词')
  pop.setAttribute('role','dialog')
  pop.innerHTML=panels.map((panel,index)=>{
    const title=brief?'':(row.category==='小剧场'?'分镜 ':'画面 ')+(index+1)
    return '<div class="candidate-copy-options">'+(title?'<small>'+title+'</small>':'')+
      CANDIDATE_PROMPT_MODELS.map(model=>
        btn('copyCandidateQuick','复制'+model+'提示词',JSON.stringify([id,index,model]))
      ).join('')+'</div>'
  }).join('')
  document.body.append(pop)
  candidateCopyPopover=pop
  candidateCopyAnchor=anchor
  anchor.setAttribute('aria-expanded','true')
  pop.showPopover()
  placeCandidateCopy()
  window.addEventListener('resize',placeCandidateCopy)
  document.addEventListener('scroll',placeCandidateCopy,true)
  document.addEventListener('pointerdown',candidateCopyOutside,true)
  document.addEventListener('keydown',candidateCopyEscape,true)
  pop.querySelector('button')?.focus({preventScroll:true})
}
function showCandidate(id) {
  const row=candidateRow(id), c=row.data
  sheet(c.title,
    '<p class="sub">'+esc(row.date)+' · '+esc(row.group)+' / '+esc(row.category)+' · '+esc(candidateLabels[candidateDisplayStatus(row)])+'</p>'+
    '<div class="candidate-detail"><section><h3>来源与实际证据</h3><p>'+esc(c.source.title||'未填写原作标题')+' · '+esc(c.source.author)+' · '+esc(c.source.type)+' · '+esc(c.source.published_at||'发布时间未核实')+'</p>'+
    candidateLink(c.source.url)+'<p class="candidate-body">'+esc(c.source.evidence)+'</p></section>'+
    (c.schema_version===2?candidateBriefDetail(row):
    '<section><h3>原创方向</h3><p class="candidate-body">'+esc(c.summary)+'</p><p>'+esc(candidateDirection(row).direction)+'</p>'+candidateMetadataMarkup(row)+
    (c.persona?'<p><b>第一人称代入</b> '+esc(c.persona)+'</p>':'')+
    '<p>IP：'+esc(c.ip||row.group)+' · 角色：'+esc(c.characters.join('、')||'未指定')+'</p></section>'+
    '<section><h3>分镜 / 画面建议与原创文案</h3><p class="sub">每张画面提供 Anima（英文标签）与 Krea2（英文自然语言）两份独立指令。复制后粘贴给任意 AI 获取对应正负向提示词，不会自动调用 AI 或生成图片。</p><ol class="candidate-panels">'+
    c.panels.map((p,i)=>candidatePromptMarkup(row,p,i)).join('')+'</ol></section>')+'</div>'+
    (row.topic?'<p class="sub">历史题材 · v'+row.topic[1]+' · '+esc(row.topic[0])+'</p>'+btn('history','历史作品',row.topic.join('@')):'')+
    '<div class="bar">'+candidateDecisionButtons(row)+'</div>',true)
}
async function openIndependentCreation(title, character) {
  if(!spec||!values||!fields)throw Error('请先在生图工作台加载工作流')
  const replaces=Boolean((form.title.trim()&&form.title!==title)||(character!==undefined&&form.character.trim()&&form.character!==character))
  if((replaces||topic)&&!await HueDialog.confirm(
    (replaces?'将更换当前工作台的作品标题或角色。':'')+
    (topic?'将取消当前题材关联。':'')+
    '保留提示词、LoRA、分镜和其他参数。',
    {title:'带入工作台',confirmLabel:'确认带入'}))return
  form.title=title
  if(character!==undefined)form.character=character
  topic=null
  if($('modal').open)$('modal').close()
  selected=0
  render()
  window.scrollTo(0,0)
  note('已带入工作台')
}
async function createFromCandidate(id) {
  const row=candidateRow(id)
  if(row.status!=='confirmed')throw Error('请先采用该候选')
  const c=row.data
  return openIndependentCreation(c.title,c.characters.length?c.characters.join('、'):undefined)
}
async function decideCandidate(id, action){
  const row=candidateRow(id)
  if(row.status!=='pending'&&!row.feedback_revision) throw Error('历史候选不可修改')
  const adopted=action==='adopt'
  // 采用本身是可纠正的明确选择，不依赖工作流，也不带入或生成。
  if(!adopted&&!await HueDialog.confirm('忽略「'+row.data.title+'」？此候选不会在待筛选列表或后续同步中重新出现；保留候选记录与作品，不删除文件。此选择用于后续题材推荐。', {title:'忽略候选', confirmLabel:'忽略'})) return
  await api('candidate-action',{id,action,confirmed:true})
  if($('modal').open) $('modal').close()
  await refreshCandidates(true)
  note(adopted?'已采用候选':'已忽略候选')
}
async function importCandidateFile(file){
  if(!file) return
  if(file.size>1024*1024) throw Error('探索包不得超过 1 MB')
  const payload=JSON.parse((await file.text()).replace(/^\uFEFF/,''))
  if(![1,2].includes(payload?.schema_version) || !Array.isArray(payload?.candidates)) throw Error('请选择结构化探索 JSON（不是 Markdown 报告）')
  if(!await HueDialog.confirm('确认导入 '+String(payload.run_id)+' 的 '+payload.candidates.length+' 项候选？只写入待筛选收件箱，不创建题材或生图任务。', {title:'导入探索候选', confirmLabel:'导入'}))return
  const result=await api('candidate-import',payload)
  if(candidateFilters.date!=='all') candidateFilters.date=result.date
  candidateControlsKey=""
  await refreshCandidates(true)
  note(result.replay?'此运行包已导入，本次无新增；原回执 '+result.imported+' 项':'导入 '+result.imported+' 项 · 去重 '+result.duplicates+' 项')
}

// 按页面组织操作，保留工作台内存状态。
// 仅计算右栏与生成栏之间的可用高度，避免标题换行或滚动后操作被挡住。
function fitInspector(dock) {
  const inspector = dock.closest('aside')
  const available = dock.getBoundingClientRect().top - inspector.getBoundingClientRect().top
  inspector.style.setProperty('--available-height', Math.floor(available) + 'px')
}

// 用生成栏实际高度为参数和键盘焦点留出空间，批次数量换行后同步更新。
const dockSize = new ResizeObserver(([entry]) => {
  fitInspector(entry.target)
  document.documentElement.style.setProperty('--dock-height', entry.borderBoxSize[0].blockSize + 'px')
})

function render() {
  if(selected===1)selected=4 // Legacy page ID opens discovery.
  const inspector = document.querySelector('main aside')
  const sameWorkflow = selected === 0 && spec && document.querySelector('.lora-groups')?.dataset.workflow === spec.name
  const inspectorTop = sameWorkflow ? inspector.scrollTop : 0
  dockSize.disconnect()
  // No typing cursor is affected: render replaces the workbench controls.
  if (spec && values && fields) {
    values = normalizedValues(values)
    fields = fields.map(f=>({...f,text:withTrailingComma(f.text)}))
    positiveSlots = positiveSlots.map(slot=>({...slot,text:withTrailingComma(slot.text)}))
    animaLibrarySlot={...animaLibrarySlot,text:withTrailingComma(animaLibrarySlot.text)}
    compositionBoost={...compositionBoost,positive:withTrailingComma(compositionBoost.positive),negative:withTrailingComma(compositionBoost.negative)}
    form.scenes = normalizeScenes(form.scenes)
  }
  saveWorkbench()
  $('nav').innerHTML = [...navigationOrder, pages.length].map(index => {
    const comic = index === pages.length
    const active = index === selected
    return `<button data-op="${comic ? 'comic' : 'page'}" data-key="${comic ? '' : index}" class="${active ? 'active' : ''}" ${active ? 'aria-current="page"' : ''}><svg aria-hidden="true" viewBox="0 0 24 24"><path d="${navigationPaths[index]}"/></svg>${comic ? '漫画编辑' : pages[index]}</button>`
  }).join('')
  const search = '<input id="search" aria-label="搜索" placeholder="搜索名称、日期、角色或状态">'
  if (selected === 0) $('main').innerHTML = spec ? desk() : pageToolbar('生图工作台','',toolbarGroup('工作流',btn('scan','扫描兼容工作流','', 'primary')))+'<p class="sub">尚未加载兼容工作流。可以先使用探索与任务和漫画编辑，不会自动启动或生成图片。</p>'
  if (selected === 2)
    $('main').innerHTML =
      pageToolbar(pages[selected],search,
        toolbarGroup('作品操作',btn('importGallery','导入作品','','primary')+btn('compare','对比')+btn('删除','删除所选','','toolbar-danger'))+
        toolbarGroup('发布操作',btn('photo','抖音图文')+btn('new','发布草稿','release')))+(galleryTopicHistory?'<div class="bar topic-history-filter"><strong>'+esc(galleryTopicHistory.data.name)+' · v'+galleryTopicHistory.rev+'</strong>'+btn('clearTopicHistory','全部作品')+'</div>':'')+'<div class="grid" id="artGrid">' +
      gallery(galleryHistoryItems()) +
      '</div><h2>发布与复盘</h2>' +
      library(['release', 'feedback'])
  if (selected === 3 && !comboCategoryOptions(true).some(x=>x[0]===comboCategoryFilter)) comboCategoryFilter = 'all'
  if (selected === 3)
    $('main').innerHTML =
      pageToolbar(pages[selected],search+select('comboCategoryFilter',comboCategoryOptions(true),comboCategoryFilter),
        toolbarGroup('分类操作',btn('manageComboCategories','管理分类'))+
        toolbarGroup('保存组合',btn('new','保存当前 LoRA','lora')+btn('new','保存当前完整组合','full','primary')))+
      '<div class="grid">' +
      library(['full', 'lora']) +
      '</div>'
  if (selected === 5) photoPage()
  if (selected === 6) $('main').innerHTML = renderBatchPreset()
  if (selected === 4) previousJobs = jobs()
  if (selected === 4)
    $('main').innerHTML =
      pageToolbar(pages[selected],search,
        toolbarGroup('探索操作',btn('cloud','云端探索')+btn('explore','手动探索指令'))+
        toolbarGroup('提案操作',btn('new','新增提案','proposal','primary')))+candidateWorkspace() +
      '<div class="split"><section><h2>执行队列与历史</h2><div id="jobs">' +
      previousJobs +
      '</div></section><section><h2>手动探索提案</h2>' +
      library(['proposal']) +
      '</section></div>' + legacyTopicArchive()
  const dock = document.querySelector('.generation-dock')
  if (dock) {
    fitInspector(dock)
    dockSize.observe(dock)
    updateQueueControls()
    document.querySelector('main aside').scrollTop = inspectorTop
  }
  if(selected===3) narrow()
  if(selected===4) refreshCandidates(true)
}

// 按类型编辑业务字段，明确显示绑定版本和发布素材顺序。
function editor(kind, existing = null, copy = false) {
  const data = structuredClone(existing?.data || { name: '' })
  const labels = { name: '名称 / 标题' }
  if (copy) data.name += ' · 副本'
  if (kind === 'full' && !existing) {assertSeedInputs();data.config = config()}
  if (kind === 'lora' && !existing) {
    data.cards = members()
    data.workflow = spec.name
    Object.assign(data,layoutSnapshot())
    if (!data.cards.length) throw Error('请先启用 LoRA')
  }
  if (kind === 'proposal')
    Object.assign(labels, {
      summary: '题材总结',
      rules: '创作规范',
      standard: '质量标准',
      series: '系列设定',
      history: '历史选题',
      preference: '平台、账号、合集',
      source: '来源链接',
    })
  if (kind === 'release') {
    data.images ||= [...chosen]
    data.state ||= '草稿'
    Object.assign(labels, {
      account: '目标账号别名',
      video: '抖音 MP4 文件名 · videos 目录',
      tags: '话题标签',
      schedule: '定时 · YYYY-MM-DD HH:mm',
      collection: '已有合集',
      description: '描述与话题',
      declaration: '原生 AI 声明',
      link: '实际作品链接',
      metrics: '授权获取的互动数据',
    })
  }
  editing = {
    kind,
    data,
    ...(existing && !copy ? { key: existing.id, rev: existing.rev, ...(['full','lora'].includes(kind)?{expected_category:existing.category_id || ''}:{}) } : {}),
  }
  let extra = ''
  if (kind === 'full') {
    const summary=existing&&!copy?state.records.find(r=>ref(r)===ref(existing)):null
    const expected=summary?.refs||(!copy?existing?.data?.refs?.map(r=>r.file):null)||[]
    editing.previewDraft={expected:[...expected],keep:[...expected],ids:[]}
  }
  if (kind === 'release')
    extra =
      select(
        'platform',
        [
          ['douyin', '抖音'],
          ['xiaohongshu', '小红书'],
          ['bilibili', 'B 站'],
        ],
        data.platform,
      ) +
      select(
        'releaseState',
        ['草稿', '待平台确认', '审核中', '已发布', '失败'].map((x) => [x, x]),
        data.state,
      ) +
      `<label>素材 ID · 依次排列<textarea id="order">${esc(data.images.join('\n'))}</textarea></label><label class="switch">已核对素材权利与授权<input type="checkbox" id="rights"></label>` +
      btn('check', '检查账号登录')
  if (['lora', 'full'].includes(kind))
    extra =
      '<label>分类'+select('saveComboCategory',comboCategoryOptions(),existing?.category_id ?? (comboCategoryFilter==='all'?'':comboCategoryFilter))+'</label>' +
      (kind==='full'?'<div id="editorComboRefs" class="card-ref-management">'+comboDraftRefs()+'</div>':'')+
      `<details><summary>核对参数与成员</summary><pre>${esc(JSON.stringify(data.cards || data.config, null, 2))}</pre></details>` +
      (existing && !copy
        ? '<label class="switch">使用工作台当前参数更新<input type="checkbox" id="overwrite"></label>'
        : '')
  sheet(
    names[kind],
    Object.entries(labels)
      .map(
        ([k, label]) =>
          kind==='full'&&k==='name'?`<label>${label}<input type="text" data-keyfield="${k}" value="${esc(data[k])}"></label>`:`<label>${label}<textarea data-keyfield="${k}">${esc(data[k])}</textarea></label>`,
      )
      .join('') +
      extra +
      btn('save', '确认保存版本', '', 'primary'),
  )
}

// 只提交显式核对的配置和发布字段。
async function persist() {
  const { kind, data } = editing
  document
    .querySelectorAll('[data-keyfield]')
    .forEach((el) => (data[el.dataset.keyfield] = el.value))
  if ($('overwrite')?.checked) {
    if (kind === 'full') {assertSeedInputs();data.config = config()}
    else
      Object.assign(data, { cards: members(), workflow: spec.name, refs: [], ...layoutSnapshot() })
  }
  if (kind === 'release') {
    Object.assign(data, {
      platform: $('platform').value,
      rights: $('rights').checked,
      state: $('releaseState').value,
      images: $('order').value.split('\n').filter(Boolean),
    })
    if (data.state === '已发布' && !data.link.startsWith('https://'))
      throw Error('请先核实真实作品链接')
  }
  if (['full','lora'].includes(kind)) editing.category_id = $('saveComboCategory').value
  const {previewDraft,...payload}=editing
  if(previewDraft&&(previewDraft.ids.length||JSON.stringify(previewDraft.keep)!==JSON.stringify(previewDraft.expected))) {
    payload.preview={expected:previewDraft.expected,keep:previewDraft.keep,gallery_ids:previewDraft.ids}
  }
  const saved = await api('save', payload)
  if (['full','lora'].includes(kind) && (selected === 0 || loadedCombo?.id === editing.key)) loadedCombo = {id:saved[0],rev:saved[1],kind,data}
  $('modal').close()
  await sync()
  render()
  note('已保存 · ' + data.name)
}

// 跟踪已提交的任务 ID，保留正在编辑的工作台。
async function showSubmittedBatch(ids) {
  watchedJobs = [...ids]
  setResultsCollapsed(false)
  sessionStorage.setItem(workbenchWatchKey, watchedJobs.join(','))
  await sync()
  // 提交期间用户仍可能编辑、切页，仅更新仍在显示的批次，保留光标与输入法状态。
  if (selected !== 0 || !$('workspaceProgress')) return
  const scroll = window.scrollY
  refreshWorkbenchResults()
  refreshSnapshotQueue()
  window.scrollTo({top: scroll, behavior: 'instant'})
}
function review(plans) {
  pending = plans.map((p) => p.id)
  sheet(
    '核对生成计划',
    plans
      .map((p) => `<pre>${esc(JSON.stringify(p.title ? { title: p.title, group: p.group, ...p.summary } : p.summary, null, 2))}</pre>`)
      .join('') +
      btn('confirm', '确认生成 ' + plans.length + ' 项', '', 'primary'),
  )
}

// 根据搜索词或卡片分类过滤。
function narrow() {
  const q = $('search')?.value.toLowerCase() || ''
  $('main').querySelectorAll(selected===0 ? '.lora-groups [data-text]' : '[data-text]').forEach((el) => {
    el.hidden =
      !el.dataset.text.includes(q) ||
      !!($('category')?.value && $('category').value !== el.dataset.group) ||
      (selected===3 && comboCategoryFilter!=='all' && el.dataset.comboCategory!==comboCategoryFilter)
  })
  document.querySelectorAll('[data-lora-section]').forEach(section => {
    const matches = !$('category')?.value || $('category').value===section.dataset.loraSection
    section.hidden = !section.querySelector('.card:not([hidden])') && !(spec?.name==='Anima' && !q && matches)
  })
}

// 统一处理导航和显式确认，破坏性操作逐次列出对象。
async function action(op, key, button) {
  if(op==='importGallery')return importGallery(button)
  if (selected === 5 && op === 'page' && !await leavePhoto()) return
  if (selected===6&&(op==='page'&&key!=='6'||op==='comic')) {
    if(!await leavePresetPage())return
    presetEditing=null
  }
  if (op === 'photo') return newPhotoDraft()
  if (op === 'close') return dismissSheet()
  if (op === 'candidateRefresh') return refreshCandidates(true)
  if (op === 'candidateFile') return $('candidateFileInput').click()
  if (op === 'candidateDetail') return showCandidate(key)
  if (op === 'candidateQuickCopy') return candidateQuickCopy(key,button)
  if (op === 'copyCandidateBgm') {
    const [id,index]=JSON.parse(key), track=candidateDirection(candidateRow(id)).tracks[index]
    if(!track?.copy)throw Error('曲目已变化，请刷新候选')
    await navigator.clipboard.writeText(track.title)
    const status=button.closest('.candidate-bgm')?.querySelector('.candidate-bgm-copy-status')
    if(status){status.textContent='已复制';setTimeout(()=>{status.textContent=''},1800)}
    return
  }
  if (op === 'copyCandidateQuick') {
    const [id,index,model]=JSON.parse(key)
    await navigator.clipboard.writeText(candidateAiPrompt(candidateRow(id),index,model))
    const anchor=candidateCopyAnchor
    closeCandidateCopy()
    note('已复制'+model+'提示词')
    anchor?.focus({preventScroll:true})
    return
  }
  if (op === 'copyCandidateAi') {
    const [id,index,model] = JSON.parse(key)
    await navigator.clipboard.writeText(candidateAiPrompt(candidateRow(id),index,model))
    const status=$('sheet').querySelector('[data-prompt-index="'+index+'"][data-prompt-model="'+model+'"]')
    if(status) status.textContent='已复制'
    return
  }
  if (op === 'candidateCreate') return createFromCandidate(key)
  if (op === 'proposalCreate') {const r=await read(key);return openIndependentCreation(r.data.name,undefined)}
  if (op === 'candidateAdopt' || op === 'candidateIgnore') return decideCandidate(key,op==='candidateAdopt'?'adopt':'ignore')
  // 单独打开编辑器，保留工作台未提交的参数和当前批次。
  if (op === 'comic') {
    const art = state.art.find((item) => item.id === key)
    const plan = art && state.jobs.find((job) => job.id === art.job)?.plan
    const query = art ? new URLSearchParams({ art: key, title: plan?.title || '自由创作' }) : ''
    return window.open('/comic.html#' + query, 'HueLoomComic')
  }
  if (op === 'checkComfy') return refreshComfy()
  if (op === 'recoverComfy') {
    if (!comfyStatus?.can_restart) return refreshComfy()
    if (!await HueDialog.confirm('ComfyUI 已断开或无响应。确认启动/重启已识别的本机 ComfyUI？若有其他工作流正在生成，请先等待完成。绘序有运行或排队任务时不会重启。', {title:'恢复 ComfyUI 连接', confirmLabel:'确认恢复', danger:true})) return
    const status=await api('comfy-recover',{confirmed:true})
    paintComfy(status)
    return
  }
  if (op === 'manageComboCategories') return manageComboCategories()
  if (['addComboCategory','renameComboCategory','deleteComboCategory'].includes(op)) {
    const creating=op==='addComboCategory'
    const item=creating ? null : (state.combo_categories || []).find(x=>x.id===key)
    if (!creating && !item) throw Error('分类已变化，请刷新')
    if (creating || op==='renameComboCategory') {
      const name=await HueDialog.prompt('输入分类名称（1 至 60 字）',{
        title:creating?'新增分类':'重命名分类',value:item?.name || '',
        placeholder:'分类名称',confirmLabel:creating?'创建':'保存',
        onSubmit:async value=>{
          const name=value.trim()
          if (!name || [...name].length>60 || /[\x00-\x1f\x7f]/.test(value)) throw Error('请输入 1 至 60 字的分类名称')
          await api('combo-category',creating?{action:'create',name}:{action:'rename',id:key,expected_name:item.name,name})
        },
      })
      if (name===null) return
    } else {
      if (!await HueDialog.confirm('删除「'+item.name+'」分类？其中的组合将变成未分类，不会删除组合。',{title:'删除分类',confirmLabel:'删除分类',danger:true})) return
      await api('combo-category',{action:'delete',id:key,expected_name:item.name,confirmed:true})
      if (comboCategoryFilter===key) comboCategoryFilter='all'
    }
    await sync()
    render()
    return manageComboCategories()
  }
  if (op === 'moveComboCategory') {
    const r=await read(key)
    return sheet('修改分类',`<p>${esc(r.data.name)}</p><label>分类${select('moveComboCategorySelect',comboCategoryOptions(),r.category_id || '')}</label>`+
      btn('confirmMoveComboCategory','保存分类',JSON.stringify([key,r.category_id || '']),'primary'))
  }
  if (op === 'confirmMoveComboCategory') {
    const [refkey,expected]=JSON.parse(key)
    const [id,rev]=refkey.split('@')
    await api('combo-category-move',{id,rev:Number(rev),category_id:$('moveComboCategorySelect').value,expected_category:expected})
    $('modal').close()
    await sync()
    render()
    return note('已更新分类')
  }
  if (op === 'clearComboDefault') {
    const r=await read(key)
    const last=latest('setting').find(x=>x.data.name==='默认组合' && x.data.binding?.[0]===r.id)
    if (!last) throw Error('默认组合已变化，请刷新')
    if (!await HueDialog.confirm('取消「'+r.data.name+'」的默认组合设置？',{title:'取消默认组合',confirmLabel:'取消默认'})) return
    await api('save',{kind:'setting',key:last.id,rev:last.rev,data:{...last.data,archived:true}})
    await sync()
    render()
    return note('已取消默认组合')
  }
  if (op === 'deleteLoraCombo' || op === 'deleteFullCombo') {
    const r = await read(key)
    if (!['lora','full'].includes(r.kind)) throw Error('只能删除组合')
    if (!await HueDialog.confirm('删除「' + r.data.name + '」及其所有可选版本？不影响模型文件、参考图片、当前工作台配置、其他组合及历史作品或批次快照。',{title:'删除'+names[r.kind],confirmLabel:'确认删除',danger:true})) return
    await api('delete-combo',{id:r.id,rev:r.rev,confirmed:true})
    if (loadedCombo?.id === r.id) loadedCombo = null
    await sync()
    render()
    note(r.kind==='lora'?'已删除 LoRA 组合':'已删除完整组合')
    return
  }
  if (op === 'pickCombo') return pickCombo()
  if (op === 'pickApply') { await apply(key); $('modal').close(); return }

  if (op==='chooseAnimaModel') {
    const select=$('animaModel')
    if(!select||![...select.options].some(o=>o.value===key&&!o.hidden))return
    select.value=key
    filterAnimaModels()
    $('animaModelList')?.querySelector('[aria-selected="true"]')?.focus({preventScroll:true})
    return
  }
  if (op === 'refreshLoras') return refreshLoras()
  if (op === 'importAnimaLoras') return importAnimaLoras()
  if (op === 'addAnimaCard') return addAnimaCard(key)
  if (op === 'confirmAddAnimaCard') {
    const file=$('animaModel').value
    if (!file) throw Error('请选择 LoRA 模型')
    return mutateAnimaLayout('add',{group:key.replace(/ LoRA$/,''),file})
  }
  if (op==='moveAnimaUp' || op==='moveAnimaDown') {
    const card=spec.cards.find(c=>c.id===key)
    if(!card)throw Error('LoRA 卡片不存在')
    const group=visibleCards().filter(c=>category(c)===category(card))
    const target=group[group.findIndex(c=>c.id===key)+(op==='moveAnimaUp'?-1:1)]
    if(!target)return
    return mutateAnimaLayout('move',{id:key,target:target.id,after:op==='moveAnimaDown'})
  }
  if (op === 'deleteAnimaCard') {
    const card=spec.cards.find(c=>c.id===key)
    if (!card) throw Error('LoRA 卡片不存在')
    if (!await HueDialog.confirm('移除这张卡片及当前生成图中的对应节点，自动修复链路。不删除磁盘模型，旧完整组合仍保留原快照。',{title:'移除 LoRA 节点',confirmLabel:'移除节点',danger:true})) return
    return mutateAnimaLayout('delete',{id:key})
  }
  if (op === 'editorGalleryRefs') return pickReferenceGallery('confirmEditorGalleryRefs','',true)
  if (op === 'confirmEditorGalleryRefs') {
    const ids=[...$('refGalleryGrid').querySelectorAll('input[data-ref-gallery-id]:checked')].map(el=>el.dataset.refGalleryId)
    if(!ids.length||ids.length>20)throw Error('请选择 1–20 张作品')
    return returnComboGallery(ids)
  }
  if (op === 'removeEditorSavedRef' || op === 'removeEditorGalleryRef') {
    const field=op==='removeEditorSavedRef'?'keep':'ids'
    editing.previewDraft[field]=editing.previewDraft[field].filter(file=>file!==key)
    return renderComboDraftRefs()
  }
  if (op === 'clearEditorRefs') {editing.previewDraft.keep=[];editing.previewDraft.ids=[];return renderComboDraftRefs()}
  if (op === 'uploadComboRefs') return chooseComboRefs(key)
  if (op === 'galleryComboRefs') {currentComboForPreview(key);return pickReferenceGallery('confirmComboGalleryRefs',key)}
  if (op === 'confirmComboGalleryRefs') {
    const ids=[...$('refGalleryGrid').querySelectorAll('input[data-ref-gallery-id]:checked')].map(el=>el.dataset.refGalleryId)
    if(!ids.length||ids.length>20)throw Error('请选择 1–20 张作品')
    return updateComboRefs('upload',key,null,[],ids)
  }
  if (['removeComboRef','coverComboRef','replaceComboRef'].includes(op)) {
    const [combo,target]=JSON.parse(key)
    if(op==='replaceComboRef')return chooseComboRefs(combo,target)
    if(op==='removeComboRef' && !await HueDialog.confirm('仅解除此组合与参考图的关联，不删除磁盘图片。',
      {title:'移除参考图',confirmLabel:'移除'}))return
    return updateComboRefs(op==='coverComboRef'?'cover':'remove',combo,target)
  }
  if (op === 'uploadAnimaRefs') return chooseAnimaRefs(key)
  if (op === 'galleryAnimaRefs') return pickAnimaRefGallery(key)
  if (op === 'confirmGalleryRefs') {
    const [id,file]=JSON.parse(key)
    const ids=[...$('refGalleryGrid').querySelectorAll('input[data-ref-gallery-id]:checked')].map(el=>el.dataset.refGalleryId)
    if(!ids.length||ids.length>20)throw Error('请选择 1–20 张作品')
    return updateAnimaRefs('upload',id,file,null,[],ids)
  }
  if (['removeAnimaRef','coverAnimaRef','replaceAnimaRef'].includes(op)) {
    const [id,file,target]=JSON.parse(key)
    if (op==='replaceAnimaRef') return chooseAnimaRefs(id,target)
    if (op==='removeAnimaRef' && !await HueDialog.confirm('仅解除此卡片与参考图的关联，不删除磁盘图片。',{title:'移除参考图',confirmLabel:'移除'})) return
    return updateAnimaRefs(op==='coverAnimaRef'?'cover':'remove',id,file,target)
  }
  if (op === 'renameCard') return renameCard(key)
  if (op === 'saveAlias' || op === 'clearAlias') return saveAlias(key,op==='clearAlias')
  if (op === 'page') {
    if(key==='6')return showBatchPreset()
    if (selected === 0 && spec && fields) config()
    galleryTopicHistory=null
    selected = key==='1'?4:Number(key)
    window.scrollTo(0, 0)
  }
  if (op === 'scan') {
    if (!await HueDialog.confirm('重扫后将重新读取源文件，未保存的工作台修改会被替换。', {title:'重新扫描工作流', confirmLabel:'重新扫描', danger:true})) return
    note('正在重新展开工作流…')
    await api('scan')
    await sync()
    return load(spec?.name || 'Anima', null, null, false)
  }
  if (op === 'backup') return note(await api('backup'))
  if (op === 'animaPicker') return openAnimaPicker()
  if (op === 'toggleAnimaLibrary') return toggleAnimaLibrary()
  if (op === 'clearAnimaLibrary') return clearAnimaLibrary()
  if (op === 'toggleCompositionBoost') return toggleCompositionBoost()
  if (op === 'togglePositiveSlot') return togglePositiveSlot(Number(key))
  if (op === 'addPositiveSlot') return changePositiveSlots(null)
  if (op === 'removePositiveSlot') return changePositiveSlots(Number(key))
  if (op === 'off') for (const c of spec.cards) values[keys(c)[0]] = false
  if (op === 'offGroup') {
    if (!cardGroups().includes(key)) throw Error('未知 LoRA 分组')
    for (const c of visibleCards().filter(c=>category(c)===key)) values[keys(c)[0]]=false
    saveWorkbench()
    const keep=window.scrollY
    render()
    window.scrollTo({top:keep,behavior:'instant'})
    return
  }
  if (op === 'detach') topic = null
  if (['off','detach'].includes(op)) saveWorkbench()
  if (op === 'copyPositive') {
    const result = await api('positive-prompt', { id: key })
    await navigator.clipboard.writeText(stripAtTriggerTags(result.positive))
    return note('已复制正向提示词')
  }
  if (op === 'image2') {
    const a = state.art.find((x) => x.id === key)
    if (!a || a.status === '已删除') throw Error('该作品不存在或已删除')
    const instruction = await HueDialog.prompt(
      '输入编辑要求。复制指令后，在 Codex 中明确授权本次 Image2 编辑。', {title:'Image2 编辑要求',confirmLabel:'复制指令'},
    )
    if (!instruction) return
    const message =
      '使用 hueloom Skill，仅对指定作品 ' +
      key +
      ' 进行 Image2 编辑并另存新版本。编辑要求为 ' +
      instruction
    await navigator.clipboard.writeText(message)
    return note('已复制编辑请求，粘贴到 Codex 后确认')
  }
  if (op === 'params') return document.querySelector('aside').scrollIntoView()
  if (op === 'toggleResults') return setResultsCollapsed(!resultsCollapsed)
  if (op === 'swapDimensions') {
    const [w,h]=dimensionKeys()
    ;[values[w],values[h]]=[values[h],values[w]]
    return render()
  }
  if (op === 'new') return editor(key)
  if (op === 'save') return persist()
  if (op === 'apply') return apply(key)
  if (op === 'enter') {
    const r = await read(key)
    return apply(r.data.binding.join('@'), r, false)
  }
  if (op === 'history') {
    galleryTopicHistory=await read(key)
    if($('modal').open)$('modal').close()
    selected = 2
    render()
    window.scrollTo(0,0)
    return
  }
  if(op==='clearTopicHistory'){galleryTopicHistory=null;return render()}
  if (
    [
      'edit',
      'copy',
      'archive',
      'detail',
      'default',
      'handoff',
    ].includes(op)
  ) {
    const r = await read(key)
    if (op === 'detail' && r.kind === 'lora') return showCombo(r)
    if (op === 'detail')
      return sheet(
        r.data.name,
        `<pre>${esc(JSON.stringify(r.data, null, 2))}</pre>`,
      )
    if (op === 'edit' || op === 'copy') return editor(r.kind, r, op === 'copy')
    if (
      op === 'archive' &&
      await HueDialog.confirm('归档 ' + r.data.name + '？历史版本仍可查询。', {title:'归档记录',confirmLabel:'归档'})
    )
      await api('save', {
        kind: r.kind,
        key: r.id,
        rev: r.rev,
        data: { ...r.data, archived: true },
      })
    if (
      op === 'default' &&
      await HueDialog.confirm('指定 ' + r.data.name + ' v' + r.rev + ' 为全局默认？', {title:'设为全局默认',confirmLabel:'设为默认'})
    ) {
      const last = latest('setting').find((x) => x.data.name === '默认组合')
      await api('save', {
        kind: 'setting',
        key: last?.id,
        rev: last?.rev || 0,
        data: { name: '默认组合', binding: [r.id, r.rev] },
      })
    }
    if (op === 'handoff' && r.data.video)
      return sheet(
        '视频发布确认',
        '<p>请在本机项目终端核对并执行</p><pre>&amp; "$env:HUE_HOME\\runtime\\Scripts\\python.exe" publish.py ' +
          esc(r.id) +
          ' ' +
          r.rev +
          '</pre>',
      )
    if (
      op === 'handoff' &&
      await HueDialog.confirm(
        '核对平台和内容后前往创作中心，投稿仍需手动确认。\n' +
          JSON.stringify(r.data, null, 2),
        {title:'核对发布资料',confirmLabel:'继续'},
      )
    ) {
      const pack = await api('handoff', { key: r.id, rev: r.rev })
      await sync()
      render()
      return sheet(
        '待平台确认',
        `<pre>${esc(pack.files.join('\n'))}</pre><a href="${esc(pack.url)}" target="_blank">打开创作中心，完成原生声明并核对投稿</a>`,
      )
    }
  }
  if (op === 'check')
    return note(
      '账号校验退出码 ' +
        (
          await api('check', {
            platform: $('platform').value,
            account: document.querySelector('[data-keyfield="account"]').value,
          })
        ).exit,
    )
  if (op === 'batchPreset') {if (!generating && !stagingSnapshot) return showBatchPreset();return}
  if (op === 'queueManage' || op === 'queueBack') {
    if(generating||stagingSnapshot)return
    if(op==='queueManage'&&dockQueuePresentation().drawer){
      dockLoraExpanded=!dockLoraExpanded
      refreshDockQueueIdentity()
      return
    }
    return showQueueManager()
  }
  if(op==='presetNew'||op==='presetEdit'){editPreset(op==='presetEdit'?key:null);return}
  if(op==='presetList'){if(await leavePresetPage()){presetEditing=null;redrawBatchPreset()}return}
  if(['presetSelect','presetDisable','presetDelete'].includes(op)){
    const item=presetCatalog().items.find(x=>x.id===key)
    if(!item)throw Error('队列已变化')
    if(op==='presetDelete'&&!await HueDialog.confirm('删除「'+item.name+'」的预定配置？不会删除生成任务或作品。',{title:'删除预定队列',confirmLabel:'删除',danger:true}))return
    await api('batch-preset-manage',{workflow:spec.name,action:op==='presetDelete'?'delete':'select',id:op==='presetDisable'?null:key,expected_rev:item.rev,confirmed:true})
    await sync();redrawBatchPreset();return
  }
  if(op==='presetPick'){openPresetPicker();return}
  if(op==='presetPickKind'){if(presetPicker?.options[key]){presetPicker.kind=key;renderPresetPicker()}return}
  if(op==='presetPickConfirm'){
    if(!presetEditing||!presetPicker)throw Error('队列已变化')
    if(!presetPicker.chosen.size)throw Error('请选择条目')
    if(presetEditing.refs.length+presetPicker.chosen.size>100)throw Error('最多预定100项')
    presetEditing.refs.push(...[...presetPicker.chosen.values()].map(r=>structuredClone(r)))
    presetPicker=null
    $('modal').close();redrawBatchPreset();return
  }
  if (['presetUp','presetDown','presetRemove','presetSave'].includes(op)) {
    const d=presetEditing
    if(!d||d.workflow!==spec.name)throw Error('工作流已变化')
    if(op==='presetSave'){
      if(presetSaving)return
      if(!d.name.trim())throw Error('请输入队列名称')
      presetSaving=true
      try{
        const saved=await api('batch-preset-manage',{workflow:d.workflow,action:'save',id:d.id,expected_rev:d.rev,name:d.name,refs:structuredClone(d.refs)})
        d.id=saved.id;d.rev=saved.rev;d.name=saved.name;d.baseline=presetRevision(d)
        await sync()
        presetEditing=null
        redrawBatchPreset()
        note('已保存预定队列')
      }finally{presetSaving=false}
      return
    }
    const i=Number(key)
    if(!Number.isInteger(i)||i<0||i>=d.refs.length)throw Error('条目顺序已变化')
    if(op==='presetRemove')d.refs.splice(i,1)
    else{
      const target=i+(op==='presetUp'?-1:1)
      if(target<0||target>=d.refs.length)return
      ;[d.refs[i],d.refs[target]]=[d.refs[target],d.refs[i]]
    }
    redrawBatchPreset()
    return
  }
  if (op==='batchHide' || op==='batchPrune') {
    if (batchDecisionBusy || !currentBatchTerminal()) return
    syncBatchSelection()
    const list=currentBatchJobs()
    const batch=batchKey(list[0]), items=currentBatchItems(), keep=[...batchChosen]
    if(op==='batchPrune' && !keep.length) throw Error('请至少勾选一张要保留的成果')
    batchDecisionBusy=true
    updateBatchCleanupControl()
    try {
      const preview=await api('batch-preview',{batch})
      const same=(a,b)=>JSON.stringify([...a].sort())===JSON.stringify([...b].sort())
      if(!same(preview.job_ids,list.map(j=>j.id)) || !same(preview.arts.map(a=>a.id),items.map(a=>a.id))) throw Error('批次内容已变化，请刷新后确认')
      if(op==='batchHide') {
        const images=preview.arts.length
        const impact=images?'将永久删除本批全部 '+images+' 张作品及图库记录，无法恢复。其他批次不受影响。\n'+preview.arts.map(a=>a.path).join('\n'):'本批没有作品，只清理记录。'
        if(!await HueDialog.confirm('清理当前 '+preview.job_ids.length+' 项已结束任务及其全部成果？\n'+impact,{title:'一键清理批次',confirmLabel:images?'永久清理':'清理记录',danger:!!images}))return
        const payload={batch,token:preview.token,confirmed:true}
        const fingerprint=JSON.stringify(payload)
        if(batchClearRequest?.fingerprint!==fingerprint) batchClearRequest={fingerprint,id:crypto.randomUUID().replaceAll('-','')}
        const result=await api('batch-clear',{...payload,request_id:batchClearRequest.id})
        batchClearRequest=null
        if (result.cleared) batchChosen.clear()
        await sync(true)
        note(result.cleared?'已清理批次，删除 '+result.deleted.length+' 张作品':
          '已删除 '+result.deleted.length+' 张；剩余 '+result.remaining.length+' 张，批次未清理'+(result.error?'：'+result.error:''),!result.cleared)
      } else {
        const remove=preview.arts.filter(a=>!keep.includes(a.id))
        if(!remove.length) return note('已勾选全部成果，无需删除')
        if(!await HueDialog.confirm('保留当前批次 '+keep.length+' 张所选作品，永久删除其余 '+remove.length+' 张？其他批次不受影响。\n'+remove.map(a=>a.path).join('\n'),{title:'选择成果',confirmLabel:'保留所选并删除其他',danger:true}))return
        const payload={batch,token:preview.token,keep,confirmed:true}
        const fingerprint=JSON.stringify(payload)
        if(batchPruneRequest?.fingerprint!==fingerprint) batchPruneRequest={fingerprint,id:crypto.randomUUID().replaceAll('-','')}
        const result=await api('batch-prune',{...payload,request_id:batchPruneRequest.id})
        batchPruneRequest=null
        await sync(true)
        note('已保留 '+result.kept.length+' 张；已删除 '+result.deleted.length+' 张'+(result.error?'；剩余 '+result.remaining.length+' 张未删除：'+result.error:''),!!result.error)
      }
    } finally {batchDecisionBusy=false;updateBatchCleanupControl()}
    return
  }
  if (op === 'queueStage' || op === 'queueStageOne') {
    if (generating || stagingSnapshot) return
    const payload=currentGenerationPayload(op==='queueStageOne')
    const fingerprint=JSON.stringify(payload)
    if (queueStageRequest?.fingerprint!==fingerprint)
      queueStageRequest={fingerprint,id:crypto.randomUUID().replaceAll('-','')}
    stagingSnapshot = true
    updateQueueControls()
    try {
      const staged=await api('queue-stage',{...payload,request_id:queueStageRequest.id})
      queueStageRequest=null
      await sync(true)
      note(staged.state==='draft'?'已加入待生成快照，可继续修改当前配置':'该请求已处理，请重新加入')
    } finally {
      stagingSnapshot = false
      updateQueueControls()
    }
    return
  }
  if (op === 'queueDetail') {
    if (generating || stagingSnapshot) return
    return showQueueRequests(await api('queue-detail',{id:key}))
  }
  if (op === 'queueRemoveRequest') {
    if (generating || stagingSnapshot) return
    const [id,token,request_id]=JSON.parse(key)
    const marker=$('sheet').querySelector('[data-queue-detail]')
    if (!await HueDialog.confirm('只移除这 1 项待生成请求，其他请求与已提交任务不变。',{title:'移除单项请求',confirmLabel:'移除'})) return
    stagingSnapshot = true
    updateQueueControls()
    try {
      const result=await api('queue-remove-request',{id,token,request_id,confirmed:true})
      await sync(true)
      if (marker?.isConnected && $('modal').open) {
        if (!result.count) await showQueueManager()
        else {
          const detail=await api('queue-detail',{id})
          if (marker.isConnected && $('modal').open) await showQueueRequests(detail)
        }
      }
      // 详情仍打开时由更新后的请求数量反馈，避免每次移除再弹一个提示框。
      if (!$('modal').open) note('已移除 1 项待生成请求')
    } finally {
      stagingSnapshot = false
      updateQueueControls()
    }
    return
  }
  if (op === 'queueClear') {
    if (generating || stagingSnapshot) return
    const snapshots=queuedSnapshots()
    if (!snapshots.length) return
    const ids=snapshots.map(s=>s.id), tokens=snapshots.map(s=>s.token)
    const total=snapshots.reduce((sum,s)=>sum+s.count,0)
    if (!await HueDialog.confirm('清空当前 '+total+' 项待生成请求？已提交、排队或运行中的任务不受影响。',{title:'清空待生成请求',confirmLabel:'确认清空',danger:true})) return
    stagingSnapshot = true
    updateQueueControls()
    try {
      await api('queue-clear',{ids,tokens,confirmed:true})
      await sync(true)
      note('已清空待生成请求')
    } finally {
      stagingSnapshot = false
      updateQueueControls()
    }
    return
  }
  if (op === 'queueRemove') {
    if (generating || stagingSnapshot) return
    const item=queuedSnapshots().find(s=>s.id===key)
    if (!item) throw Error('快照已变化，请刷新队列')
    if (!await HueDialog.confirm('只移除这组 '+item.count+' 项尚未生成的请求，不影响已提交任务。',{title:'移除批次快照',confirmLabel:'移除'})) return
    stagingSnapshot = true
    updateQueueControls()
    try {
      await api('queue-remove',{id:key,token:item.token,confirmed:true})
      await sync(true)
    } finally {
      stagingSnapshot = false
      updateQueueControls()
    }
    return
  }
  if (op === 'presetTrial') {
    if (generating || stagingSnapshot) return
    const saved=selectedPreset()
    if (!saved.enabled || !saved.refs.length) throw Error('请先启用非空预定批次')
    if (queueTotal()) throw Error('已有待生成快照，请先处理后再试生成')
    const request={rev:saved.rev,queue_id:presetCatalog().active,payload:currentGenerationPayload(true),confirmed:true}
    const fingerprint=JSON.stringify(request)
    if(presetTrialRequest?.fingerprint!==fingerprint) presetTrialRequest={fingerprint,id:crypto.randomUUID().replaceAll('-','')}
    generating=true
    presetTrialInFlight=true
    updateQueueControls()
    try {
      const plans=await api('batch-preset-trial',{...request,request_id:presetTrialRequest.id})
      presetTrialRequest=null
      await showSubmittedBatch(plans.map(p=>p.id))
      note('已提交试生成 · 1 项')
    } finally {
      generating=false
      presetTrialInFlight=false
      updateQueueControls()
    }
    return
  }
  if (op === 'generate') {
    if (generating || stagingSnapshot) return
    const snapshots=queuedSnapshots()
    generating = true
    updateQueueControls()
    try {
      let plans
      if (snapshots.length) plans=await api('queue-start',{ids:snapshots.map(s=>s.id),tokens:snapshots.map(s=>s.token),confirmed:true})
      else if (selectedPreset().enabled) {
        const saved=selectedPreset(), payload=currentGenerationPayload()
        const count=payload.count*Math.max(1,payload.scenes.length)*saved.refs.length
        if(count>100) throw Error('预定批次最多100项任务')
        if(!await HueDialog.confirm('使用当前工作台配置，按已保存的 '+saved.refs.length+' 组预定条目顺序生成 '+count+' 项独立请求？',{title:'生成预定批次',confirmLabel:'确认生成'}))return
        const request={rev:saved.rev,queue_id:presetCatalog().active,payload,confirmed:true}
        const fingerprint=JSON.stringify(request)
        if(presetRunRequest?.fingerprint!==fingerprint) presetRunRequest={fingerprint,id:crypto.randomUUID().replaceAll('-','')}
        plans=await api('batch-preset-generate',{...request,request_id:presetRunRequest.id})
        presetRunRequest=null
      } else plans=await api('generate',{...currentGenerationPayload(),confirmed:true})
      await showSubmittedBatch(plans.map(p=>p.id))
    } finally {
      generating = false
      updateQueueControls()
    }
    return
  }
  if (op === 'confirm') {
    await api('task', { ids: pending, action: '确认生成' })
    $('modal').close()
    // 图库放大与历史任务确认仍按原流程返回工作台。
    if (selected !== 0) {
      selected = 0
      render()
    }
    return showSubmittedBatch(pending)
  }
  if (op === 'cancelBatch') {
    await api('cancel-batch',{batch:key})
    await sync()
    render()
    return
  }
  if (['暂停', '取消', '恢复'].includes(op))
    await api('task', { ids: [key], action: op })
  if (op === 'upscale') {
    const choice = await HueDialog.choose('只有放大成功且核验通过后才允许清除原图；失败或取消将保留原图。', {
      title:'独立放大 · 保留方式', confirmLabel:'覆盖原图', alternativeLabel:'保留两张', danger:true,
    })
    if (choice === null) return
    return review(await api('upscale', { id: key, overwrite:choice==='confirm' }))
  }
  if (op === 'folder') return api('folder', { id: key })
  if (op === 'compare')
    return sheet(
      '原图对比',
      '<div class="pair comparison-pair">' +
        [...chosen]
          .map((id) => `<a href="/media/art/${id}" data-image-preview aria-haspopup="dialog"><img class="pic" src="/media/art/${id}" alt="候选"></a>`)
          .join('') +
        '</div>', true, 'comparison',
    )
  if (['删除', 'feedback'].includes(op)) {
    let ids = key ? [key] : [...chosen]
    if (!ids.length) throw Error('请先选图')
    if (
      op === '删除' &&
      !await HueDialog.confirm(
        '永久删除下列受管文件？\n' +
          ids.map((id) => state.art.find((a) => a.id === id).path).join('\n'),
        {title:'永久删除作品',confirmLabel:'永久删除',danger:true},
      )
    )
      return
    let info = {}
    if (op === 'feedback') {
      const initial = state.art.find((a) => a.id === key).info
      for (const [k, label] of Object.entries({
        title: '作品标题',
        rating: '评分',
        note: '备注',
        failure: '失败原因',
      })) {
        info[k] = await HueDialog.prompt(label, {title:label,value:initial[k] || ''})
        if (info[k] === null) return
      }
    }
    const bytes = await api('decide', {
      ids,
      action: op === 'feedback' ? '备注' : op,
      info,
    })
    if (bytes.bytes) note('已删除 ' + bytes.bytes + ' 字节，卷可用空间变化 ' + bytes.freeDelta + ' 字节')
    chosen.clear()
  }
  if (['trace', 'retry', 'reuse', 'review'].includes(op)) {
    const plan = await api('job', { id: key })
    if(plan.external_import) return note('外部导入作品没有生成参数')
    if(plan.publication_upscale && op!=='trace')return note('请在发布管理中再次放大')
    if (op === 'review') return review([{ id: key, summary: plan.summary }])
    if (op === 'trace')
      return sheet(
        plan.title,
        `<pre>${esc(JSON.stringify(plan, null, 2))}</pre>`,
      )
    // Historical jobs keep concrete seeds. Continue creation resets both stages
    // to random; fixed-seed replay exposes the original number as custom when
    // its recorded mode was random. A source-default seed remains default.
    const historyModes=plan.config.seed_modes || {}
    plan.config.seed_modes={}
    for (const k of seeds[plan.config.name]) {
      if (op==='reuse') {
        plan.config.values[k]=null
        plan.config.seed_modes[k]='random'
      } else plan.config.seed_modes[k]=historyModes[k]==='default'?'default':'custom'
    }
    delete plan.config.seed_modes_resolved
    Object.assign(form, {
      title: plan.title,
      character: plan.character,
      scenes: '',
      count: 1,
    })
    return load(
      plan.config.name,
      plan.config,
      plan.topic ? await read(plan.topic.join('@')) : null,
    )
  }
  if (op === 'explore') {
    await navigator.clipboard.writeText(
      '请 Dots 自身立即按 HueLoom 的 references/discovery-task.md 完整执行题材探索：使用 Dots 自有云端浏览器实际检索、打开原作品并截图核验剧情和文案，按已配置题材群逐群检索，每群目标 3 项（证据不足按实际数量），按当前 V2 契约输出可验证的结构化候选 JSON 和覆盖回执（插图核实人气与原作设定，小剧场只提供第一人称创作框架，不写角色台词、走向、分镜或最终生图提示词），在 Page 追加并核验运行报告（即使 0 候选或阻塞）。在明确授权且可读时，依据当前用户候选反馈只读画像优先排序，单次选择不推断永久喜恶，不把历史删除或清空视为反馈；不改变当前要求与证据门槛。不调用 Codex、Windows 或本机浏览器执行检索；仅授权只读反馈与本机同步由独立流程完成。不得生成或发布。',
    )
    return note('已复制探索请求，粘贴到 Dots 对话执行')
  }
  if (op === 'time') {
    const time = await HueDialog.prompt('输入北京时间 HH:mm', {title:'修改探索时间',confirmLabel:'复制指令'})
    if (!time) return
    if (!/^([01]\d|2[0-3]):[0-5]\d$/.test(time)) throw Error('请输入有效时间')
    await navigator.clipboard.writeText(
      '请 Dots 将自己拥有的绘序云端每日题材探索任务改为北京时间 ' +
        time +
        '，用 automations.update 修改 Dots 自有任务并核验，不启动 Codex 或本机浏览器。仅在独立授权的本机同步时用 hueloom save 保存 setting，名称为探索时间，time 字段为 ' +
        time,
    )
    return note('已复制调整指令，在 Dots 对话中确认执行')
  }
  if (op === 'cloud')
    return sheet(
      '每日 ' +
        (latest('setting').find((x) => x.data.name === '探索时间')?.data.time ||
          '07:00') +
        ' · 北京时间',
      btn('time', '修改探索时间') +
        '<p>探索由 Dots 自有任务和云端浏览器执行，与本机生图独立；复制指令到 Dots 对话可修改时间或立即探索。</p><p>请在 Skill 中配置你自己的探索记录页面。</p>',
    )
  await sync()
  render()
}

// 输入时只改内存，避免重新挂载造成焦点跳动。
function onInput({ target: el, inputType, isComposing }) {
  if (inputType === 'insertFromPaste' && !isComposing) finishPromptInput(el,true)
  const d = el.dataset
  if(presetEditing&&selected===6){
    if(el.id==='presetName'){presetEditing.name=el.value;return}
    if(d.presetChoice!==undefined&&presetPicker){
      const [kind,index]=d.presetChoice.split(':')
      const item=presetPicker.options[kind]?.[Number(index)]
      if(item){if(el.checked)presetPicker.chosen.set(d.presetChoice,item);else presetPicker.chosen.delete(d.presetChoice);$('presetPickCount').textContent='已选择 '+presetPicker.chosen.size+' 项'}
      return
    }
    if(el.id.startsWith('preset-model-')){const item=presetEditing.refs[Number(el.id.slice(13))];item.model=el.value;if(item.kind==='checkpoint')el.closest('.preset-entry').querySelector('h3').textContent=el.value;return}
    if(d.presetStrength!==undefined){presetEditing.refs[Number(d.presetStrength)].strength=el.value===''?null:Number(el.value);return}
    if(d.presetTrigger!==undefined){presetEditing.refs[Number(d.presetTrigger)].trigger=el.value;return}
  }
  const seedModeMatch = /^seedMode(\d+)$/.exec(el.id)
  if (seedModeMatch) return setSeedMode(Number(seedModeMatch[1]),el.value)
  if (el.id==='candidateFileInput') {
    const file=el.files?.[0]
    el.value=''
    return importCandidateFile(file).catch(e=>note(e.message))
  }
  if (el.id?.startsWith('candidate-')) {
    const key=el.id.slice('candidate-'.length)
    if(Object.hasOwn(candidateFilters,key)){
      candidateFilters[key]=el.value
      candidateViewKey=''
      $('candidateContent').innerHTML='<p class="sub">正在筛选…</p>'
      return refreshCandidates(true)
    }
  }

  if (el.id==='animaModelSearch'||el.id==='animaModel') return filterAnimaModels()
  if (el.id==='refGallerySearch' || d.refGalleryId) return refreshRefGallerySelection()
  if (d.comboRefUpload && el.files?.length) {
    const key=d.comboRefUpload,target=d.replace||null,files=[...el.files]
    el.value=''
    return updateComboRefs(target?'replace':'upload',key,target,files).catch(e=>note(e.message))
  }
  if (d.animaRefUpload && el.files?.length) {
    const id=d.animaRefUpload
    const file=values[id+(spec.name==='Anima'?'/lora_name':'/lora')]
    const target=d.replace || null
    const files=[...el.files]
    el.value=''
    return updateAnimaRefs(target?'replace':'upload',id,file,target,files).catch(e=>note(e.message))
  }
  if (d.upload && el.files[0]) {
    fetch('/reference', {
      method: 'POST',
      headers: { 'X-HueLoom': 'local' },
      body: el.files[0],
    })
      .then((res) => res.json())
      .then((data) => {
        if (data.error) throw Error(data.error)
        values[d.upload] = data.image
        render()
      })
      .catch((e) => note(e.message))
  }
  if (d.param)
    values[d.param] =
      el.type === 'checkbox'
        ? el.checked
        : el.type === 'number'
          ? el.value === ''
            ? null
            : Number(el.value)
          : el.value
  if (d.param && el.type === 'checkbox') {
    const section = el.closest('[data-lora-section]')
    if (section) {
      const group = section.dataset.loraSection
      const cards = spec.cards.filter(c => category(c) === group)
      const enabled = cards.filter(c => values[keys(c)[0]]).length
      const count = section.querySelector('.group-summary small')
      count.textContent = groupCount(enabled, cards.length)
      count.dataset.active = String(enabled > 0)
      section.querySelector('[data-op="offGroup"]').disabled = !enabled
    }
  }
  if (d.param === '2189/switch' && !el.checked) overwriteUpscale = false
  if (d.overwriteUpscale !== undefined) overwriteUpscale = el.checked
  if (['2151:1/value', '2140/value', '2189/switch'].includes(d.param)) render()
  if (d.param && spec && dimensionKeys().includes(d.param)) updateAspectSelector()
  if (el.id === 'aspect' && el.value) {
    const [w,h] = dimensionKeys()
    const area = Number(values[w]) * Number(values[h])
    if (!Number.isFinite(area) || values[w] <= 0 || values[h] <= 0) {
      updateAspectSelector()
      return note('请先填写有效宽高', true)
    }
    const ratio = Number(el.value)
    values[w] = Math.max(8, Math.round(Math.sqrt(area / ratio) / 8) * 8)
    values[h] = Math.max(8, Math.round(Math.sqrt(area * ratio) / 8) * 8)
    render()
  }
  if (d.form) {
    form[d.form] = el.value
    if ($('batchCountLabel')) $('batchCountLabel').textContent=batchCountLabel()
    if ($('batchCountTotal')) $('batchCountTotal').textContent=batchCountTotal()
  }
  if (d.field !== undefined) fields[d.field].text = el.value
  if (d.positiveSlot !== undefined) positiveSlots[Number(d.positiveSlot)].text = el.value
  if (d.librarySlot !== undefined) animaLibrarySlot.text=el.value
  if (['positive','negative'].includes(d.compositionPrompt)) compositionBoost[d.compositionPrompt]=el.value
  if (d.compositionEnabled !== undefined) {
    compositionBoost.enabled=el.checked
    el.closest('.prompt-slot').dataset.enabled=String(el.checked)
  }
  if (d.libraryEnabled !== undefined) {
    animaLibrarySlot.enabled=el.checked
    el.closest('.prompt-slot').dataset.enabled=String(el.checked)
  }
  if (d.positiveSlotName !== undefined) {
    const index = Number(d.positiveSlotName)
    positiveSlots[index].name = el.value
    $('positiveSlot'+index).setAttribute('aria-label',positiveSlotLabel(positiveSlots[index],index))
  }
  if (d.positiveSlotEnabled !== undefined) {
    positiveSlots[Number(d.positiveSlotEnabled)].enabled = el.checked
    el.closest('.prompt-slot').dataset.enabled = String(el.checked)
  }
  if (d.enable !== undefined) fields[d.enable].enabled = el.checked
  if (d.art) el.checked ? chosen.add(d.art) : chosen.delete(d.art)
  if (d.batchArt) {
    el.checked?batchChosen.add(d.batchArt):batchChosen.delete(d.batchArt)
    if ($('batchSelectionCount')) $('batchSelectionCount').textContent='已选 '+batchChosen.size+' / '+currentBatchItems().length+' 张'
  }
  if (el.id === 'comboCategoryFilter') {comboCategoryFilter=el.value; narrow()}
  if (['search', 'category', 'status'].includes(el.id)) narrow()
  if (el.id === 'workflow') return load(el.value).catch((e) => note(e.message))
  if (['combo-search','comboPickCategory'].includes(el.id)) filterComboPicker()
  if (d.param && el.closest('[data-asset-picker]')) {
    openAssets(el.closest('[data-asset-picker]'))
    if (d.param.endsWith('/lora_name') || d.param.endsWith('/lora')) {
      const holder=el.closest('[data-card-id]')
      const card=spec.cards.find(c=>c.id===holder?.dataset.cardId)
      if(card) {
        const old=holder.querySelector('.card-ref-management')
        if (old) old.outerHTML=managedCardReferences(card)
        holder.querySelector('.card-title b').textContent=cardName(card)
        holder.querySelector('.card-identifier').textContent='#'+card.id+' · '+el.value.split('\\').pop()
      }
    }
  }
  if (el.id === 'preset') {
    const preset = spec.presets.find((p) => p.model === el.value)
    for (const [field, k] of Object.entries(spec.profile))
      values[k] = preset[field]
    values['2177:2180/value'] = !!preset.positive.trim()
    render()
  }
  if (d.param&&(['enabled','on','lora_name','lora','strength','trigger_words'].includes(d.param.split('/').pop())||d.param==='2131/use_refine'||d.param===spec?.profile?.model)) refreshDockQueueIdentity()
  if (d.param || d.form || d.field !== undefined || d.positiveSlot !== undefined || d.positiveSlotName !== undefined || d.positiveSlotEnabled !== undefined || d.librarySlot !== undefined || d.libraryEnabled !== undefined || d.compositionEnabled !== undefined || d.compositionPrompt !== undefined || d.enable !== undefined || el.id === 'aspect') saveWorkbench()
}

// 异步处理期间锁定当前按钮，避免双击重复操作。
async function onClick(event) {
  const button = event.target.closest('button[data-op]')
  if (!button) return
  button.disabled = true
  button.setAttribute('aria-busy', 'true')
  try {
    await action(button.dataset.op, button.dataset.key, button)
  } catch (error) {
    note(error.message, true)
  } finally {
    button.removeAttribute('aria-busy')
    button.disabled = false
    if(button.dataset.op==='presetTrial')updatePresetTrialControl()
  }
}

// Keep the original image on the loopback service and the underlying dialog open.
let previewItems = [], previewIndex = 0, previewOpener = null
let previewScale = 1, previewFitScale = 1, previewFitMode = true
let previewDrag = null
const zoomControls = ['previewMinus','previewPlus','previewZoom','previewActual']

// Measure the viewer itself, not the viewport or the intrinsic image box.
function fitPreview() {
  const image = $('previewImage')
  const stage = $('previewStage')
  if (!image.naturalWidth || !image.naturalHeight || !stage.clientWidth) return
  image.style.width = '0px'
  image.style.height = '0px'
  previewFitScale = Math.min(stage.clientWidth / image.naturalWidth, stage.clientHeight / image.naturalHeight)
  previewFitMode = true
  resizePreview(previewFitScale)
  stage.scrollLeft = 0
  stage.scrollTop = 0
}
function resizePreview(scale, position = null) {
  const image = $('previewImage')
  const stage = $('previewStage')
  if (!image.naturalWidth || !image.naturalHeight) return
  const stageBox = stage.getBoundingClientRect()
  const anchor = position || {clientX:stageBox.left + stage.clientWidth/2,clientY:stageBox.top + stage.clientHeight/2}
  const before = image.getBoundingClientRect()
  const clamp = val => Math.min(1,Math.max(0,val))
  const x = before.width ? clamp((anchor.clientX-before.left)/before.width) : .5
  const y = before.height ? clamp((anchor.clientY-before.top)/before.height) : .5
  previewScale = Math.max(previewFitScale/4,Math.min(Math.max(4,previewFitScale),scale))
  image.style.width = Math.max(1,Math.floor(image.naturalWidth*previewScale))+'px'
  image.style.height = Math.max(1,Math.floor(image.naturalHeight*previewScale))+'px'
  if (!previewFitMode) {
    const after = image.getBoundingClientRect()
    stage.scrollLeft += after.left + after.width*x - anchor.clientX
    stage.scrollTop += after.top + after.height*y - anchor.clientY
  }
  $('previewScale').textContent = Math.round(previewScale*100)+'%'
  stage.classList.toggle('can-pan',stage.scrollWidth>stage.clientWidth+1 || stage.scrollHeight>stage.clientHeight+1)
}
function zoomPreview(factor, position = null) {
  previewFitMode = false
  resizePreview(previewScale*factor, position)
}

function renderPreview() {
  const item = previewItems[previewIndex]
  const image = $('previewImage')
  $('previewTitle').textContent = item.label || '图片预览'
  $('previewCount').textContent = (previewIndex + 1) + ' / ' + previewItems.length
  $('previewNavigation').hidden = previewItems.length < 2
  $('previewPrevious').disabled = previewIndex === 0
  $('previewNext').disabled = previewIndex === previewItems.length - 1
  $('previewStage').classList.remove('can-pan')
  $('previewStage').scrollTop = 0
  $('previewStage').scrollLeft = 0
  previewFitMode = true
  $('previewScale').textContent = '--%'
  zoomControls.forEach(id=>$(id).disabled=true)
  image.hidden = true
  image.style.width = '0px'
  image.style.height = '0px'
  image.alt = item.label || '图片'
  $('previewStatus').hidden = false
  $('previewStatus').textContent = '正在读取原图...'
  image.src = item.url
}
function movePreview(delta) {
  const next = previewIndex + delta
  if (next < 0 || next >= previewItems.length) return
  previewIndex = next
  renderPreview()
}
function openPreview(event) {
  const anchor = event.target.closest('a[data-image-preview]')
  if (!anchor) return
  const group = anchor.closest('.ref-strip, .pair, .grid')
  const anchors = group ? [...group.querySelectorAll('a[data-image-preview]')] : [anchor]
  const allowed = anchors.filter(a => {
    const url = new URL(a.href, location.href)
    const [,root,kind] = url.pathname.split('/')
    return url.origin === location.origin && root === 'media'
      && ['art','anima_cards','anima_checkpoint_examples','anima_combo_examples'].includes(kind)
      && !a.closest('[hidden]')
  })
  const index = allowed.indexOf(anchor)
  if (index < 0) return
  event.preventDefault()
  previewOpener = anchor
  previewItems = allowed.map(a => ({url:a.href, label:a.querySelector('img')?.alt || ''}))
  previewIndex = index
  renderPreview()
  $('imagePreview').showModal()
  $('previewClose').focus()
}
function initPreview() {
  const dialog = $('imagePreview')
  const image = $('previewImage')
  document.addEventListener('click',openPreview)
  $('previewClose').addEventListener('click',()=>dialog.close())
  $('previewPrevious').addEventListener('click',()=>movePreview(-1))
  $('previewNext').addEventListener('click',()=>movePreview(1))
  const stage = $('previewStage')
  $('previewZoom').addEventListener('click',fitPreview)
  $('previewActual').addEventListener('click',()=>{previewFitMode=false;resizePreview(1)})
  $('previewMinus').addEventListener('click',()=>zoomPreview(1/1.25))
  $('previewPlus').addEventListener('click',()=>zoomPreview(1.25))
  stage.addEventListener('wheel',event=>{
    if (image.hidden || !image.naturalWidth) return
    event.preventDefault()
    zoomPreview(event.deltaY < 0 ? 1.12 : 1/1.12,event)
  },{passive:false})
  stage.addEventListener('pointerdown',event=>{
    if (event.pointerType !== 'mouse' || event.button !== 0 || !stage.classList.contains('can-pan')) return
    if (event.target !== image) return
    event.preventDefault()
    previewDrag = {x:event.clientX,y:event.clientY,left:stage.scrollLeft,top:stage.scrollTop}
    stage.setPointerCapture(event.pointerId)
    stage.classList.add('dragging')
  })
  stage.addEventListener('pointermove',event=>{
    if (!previewDrag) return
    stage.scrollLeft = previewDrag.left + previewDrag.x - event.clientX
    stage.scrollTop = previewDrag.top + previewDrag.y - event.clientY
  })
  for (const name of ['pointerup','pointercancel','lostpointercapture']) stage.addEventListener(name,()=>{
    previewDrag=null
    stage.classList.remove('dragging')
  })
  window.addEventListener('resize',()=>{if(dialog.open && previewFitMode && !image.hidden) fitPreview()})
  image.addEventListener('load',()=>{
    if (!dialog.open) return
    image.hidden = false
    $('previewStatus').hidden = true
    fitPreview()
    zoomControls.forEach(id=>$(id).disabled=false)
  })
  image.addEventListener('error',()=>{
    image.hidden = true
    $('previewStatus').hidden = false
    $('previewStatus').textContent = '无法读取此图，可能已被移动或删除。'
  })
  dialog.addEventListener('keydown',event=>{
    if (!image.hidden && ['+','=','-','0'].includes(event.key)) {
      event.preventDefault()
      if(event.key==='0') fitPreview()
      else zoomPreview(event.key==='-'?1/1.25:1.25)
    } else if (event.key === 'ArrowLeft' || event.key === 'ArrowRight') {
      event.preventDefault()
      movePreview(event.key === 'ArrowLeft' ? -1 : 1)
    }
  })
  HueDialog.bindBackdrop(dialog)
  dialog.addEventListener('close',()=>{
    image.removeAttribute('src')
    previewItems = []
    previewDrag = null
    if (previewOpener?.isConnected) previewOpener.focus()
    previewOpener = null
  })
}

// 首屏按需加载配置，轮询仅在页面可见时执行。
// Global page jump: labelled destination at either edge, two arrows in between.
function installPageJump() {
  const group=$('pageJump')
  const up=group.querySelector('[data-direction="up"]')
  const down=group.querySelector('[data-direction="down"]')
  let queued=false
  function update() {
    queued=false
    const root=document.scrollingElement || document.documentElement
    const max=Math.max(0,root.scrollHeight-innerHeight)
    const edge=Math.min(12,max/3)
    const position=scrollY<=edge?'top':max-scrollY<=edge?'bottom':'middle'
    const focused=document.activeElement
    group.hidden=max<=4
    group.dataset.position=position
    up.hidden=position==='top'
    down.hidden=position==='bottom'
    for(const button of [up,down]){
      button.querySelector('span').hidden=position==='middle'
    }
    if(!group.hidden && focused===up && up.hidden) down.focus({preventScroll:true})
    if(!group.hidden && focused===down && down.hidden) up.focus({preventScroll:true})
    // Measure the actual dock rather than assuming its width/height, including
    // mobile layouts and the optional cancel control.
    const dock=document.querySelector('.generation-dock')
    if(dock){
      fitInspector(dock)
      const rect=dock.getBoundingClientRect()
      if(innerWidth<=730){
        group.style.right='12px'
        group.style.bottom=(Math.max(0,innerHeight-rect.top)+10)+'px'
      }else{
        group.style.right=(Math.max(0,innerWidth-rect.left)+12)+'px'
        group.style.bottom='16px'
      }
    }else{
      group.style.right=''
      group.style.bottom=''
    }
  }
  function schedule() {
    if(!queued){queued=true;requestAnimationFrame(update)}
  }
  for(const button of [up,down]){
    button.addEventListener('click',()=>{
      const root=document.scrollingElement || document.documentElement
      const target=button.dataset.direction==='up'?0:root.scrollHeight
      window.scrollTo({top:target,behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth'})
    })
  }
  window.addEventListener('scroll',schedule,{passive:true})
  window.addEventListener('resize',schedule,{passive:true})
  const observer=new ResizeObserver(schedule)
  observer.observe($('main'))
  observer.observe(document.body)
  schedule()
}


// Selection cards opt in; ordinary parameter controls and action-only cards do not.
function installCardSelection() {
  const interactive='a,button,label,input,textarea,select,summary,video,canvas,[role="button"],[role="checkbox"],[contenteditable],[draggable="true"]'
  const exclusions=interactive+',img,picture,svg'
  const threshold=8
  let press=null, released=null
  function targetCard(event) {
    const target=event.target
    if(!(target instanceof Element))return null
    const card=target.closest('[data-select-card]')
    const wholeCard=card?.dataset.selectCard==='whole'
    if(!card||target.closest(wholeCard?interactive:exclusions)||card.closest('[inert],[aria-disabled="true"]'))return null
    const checkboxes=card.querySelectorAll('input[type="checkbox"]')
    if(checkboxes.length!==1||checkboxes[0].matches(':disabled')||checkboxes[0].readOnly)return null
    // A full-width title or metadata row may still have real blank space. Hit-test
    // rendered text instead of treating its entire parent rectangle as text.
    if(!wholeCard)for(const node of target.childNodes) {
      if(node.nodeType!==Node.TEXT_NODE||!node.textContent.trim())continue
      const range=document.createRange()
      range.selectNodeContents(node)
      if([...range.getClientRects()].some(r=>event.clientX>=r.left&&event.clientX<=r.right&&event.clientY>=r.top&&event.clientY<=r.bottom))return null
    }
    return {card,checkbox:checkboxes[0]}
  }
  const moved=event=>Math.hypot(event.clientX-press.x,event.clientY-press.y)>threshold
  document.addEventListener('pointerdown',event=>{
    press=released=null
    if(!event.isPrimary||event.button!==0||event.altKey||event.ctrlKey||event.metaKey||event.shiftKey)return
    const selection=targetCard(event)
    if(selection)press={...selection,id:event.pointerId,x:event.clientX,y:event.clientY}
  },true)
  document.addEventListener('pointermove',event=>{
    if(press&&press.id===event.pointerId&&moved(event))press=null
  },true)
  document.addEventListener('pointerup',event=>{
    const selection=targetCard(event)
    released=press&&press.id===event.pointerId&&!moved(event)&&selection?.card===press.card&&selection.checkbox===press.checkbox?press:null
    press=null
  },true)
  const cancel=()=>{press=released=null}
  document.addEventListener('pointercancel',cancel,true)
  document.addEventListener('dragstart',cancel,true)
  document.addEventListener('click',event=>{
    const prior=released
    released=null
    if(!prior||event.detail===0||event.defaultPrevented||!window.getSelection()?.isCollapsed)return
    const selection=targetCard(event)
    if(selection?.card!==prior.card||selection.checkbox!==prior.checkbox)return
    event.preventDefault()
    // Use the checkbox's native click/input/change path, not a parallel state toggle.
    if(prior.card.dataset.selectCard==='whole')prior.checkbox.focus({preventScroll:true})
    prior.checkbox.click()
  },true)
}

async function start() {
  installPageJump()
  HueDialog.bindBackdrop($('modal'),dismissSheet)
  $('modal').addEventListener('cancel',event=>{event.preventDefault();dismissSheet()})
  initPreview()
  installAnimaDrag()
  installCardSelection()
  document.addEventListener('input', onInput)
  document.addEventListener('paste', onPositivePaste)
  document.addEventListener('focusout', event=>{
    if (finishPromptInput(event.target)) onInput(event)
  })
  document.addEventListener('click', dropdownClick)
  document.addEventListener('click', assetClick)
  document.addEventListener('keydown', dropdownKey, true)
  document.addEventListener('keydown', assetKey, true)
  document.addEventListener('click', onClick)
  await sync()
  refreshComfy()
  const preset = latest('setting').find((x) => x.data.name === '默认组合')
  const drafts = readDrafts()
  try {
    if (Object.hasOwn(seeds,drafts.active) && drafts[drafts.active]) await load(drafts.active)
    else if (preset) await apply(preset.data.binding.join('@'), null, false)
    else await load('Anima')
  } catch(error) {
    // 无兼容 ComfyUI 时仍可筛选研究候选，工作台保持无生成状态。
    render()
    note('未加载兼容工作流：'+error.message)
  }
  setInterval(() => {
    if (!document.hidden) {
      sync(true).catch((e) => note(e.message))
      refreshComfy()
    }
  }, 4000)
}
start().catch((e) => ($('main').textContent = e.message))

// 将卡片快照与参考图实际参数分开，避免把参考词误当作当前配置。
function showCombo(r) {
  const sources = (r.data.refs || []).map((item) => {
    const nodes = Object.values(item.evidence)
    const studioNode = nodes.find((n) => n.advanced_fields)
    const used = nodes.filter((n) => n.lora_name && n.enabled)
    const mismatch =
      used.length !== r.data.cards.filter((m) => m.enabled).length ||
      used.some(
        (n) =>
          !r.data.cards.some(
            (m) =>
              m.enabled &&
              m.file === n.lora_name &&
              m.strength === n.strength &&
              withTrailingComma(m.trigger || '') === withTrailingComma(n.trigger_words || ''),
          ),
      )
    const text = studioNode
      ? JSON.parse(studioNode.advanced_fields)
          .filter((f) => f.enabled)
          .map((f) => f.pane + ' · ' + f.label + '\n' + f.text)
          .join('\n')
      : '未找到可核实的 Studio 字段'
    return `<details><summary>${esc(item.file)} · ${mismatch ? '参考卡片与锁定配置不同' : '核对参考图字段'}</summary><pre>${esc(text)}</pre><pre>${esc(JSON.stringify(used, null, 2))}</pre></details>`
  })
  sheet(
    r.data.name,
    `<p>应用时启用全部成员。下方保留导入时的独立开关。</p><pre>${esc(JSON.stringify(r.data.cards, null, 2))}</pre>${sources.join('')}`,
  )
}

// 漫画标签页保存后只更新作品区域，保留筛选条件和正在填写的表单。
const comicChanges = new BroadcastChannel('hueloom-comic-art')
comicChanges.onmessage = async () => {
  try {
    await sync(true)
    if ($('artGrid')) {
      $('artGrid').innerHTML = gallery(galleryHistoryItems())
      narrow()
    }
  } catch (error) {
    note(error.message)
  }
}
