import { library, groups, fonts, effects, draw, preset, thumbnail, sample, shapeControls } from './comic-art.js'
import { openBook, save, read, prepare, png, uid } from './comic-store.js'
// 按编辑器控件 ID 取得 DOM 节点。
const $ = (id) => document.getElementById(id)
const canvas = $('view'),
  ctx = canvas.getContext('2d')
const historyLimit = 50,
  margin = 24
let book,
  project,
  frame,
  selection = [],
  category = groups[0],
  favorites = false
let zoom = 1,
  dx = 0,
  dy = 0,
  drag,
  space = false,
  pan = false,
  toastTimer
let pending = 0,
  queue = Promise.resolve(),
  failed = false,
  loading = 0,
  busy = false
const past = [],
  future = [],
  images = new Map()
const clone = structuredClone
// 创建独立剧本与分镜序列。
function blank() {
  return { name: '未命名小剧场', script: '', frames: [], current: null }
}
// 显示可读反馈，保存失败另在顶部常驻。
function tell(message) {
  $('notice').textContent = message
  $('notice').hidden = false
  clearTimeout(toastTimer)
  toastTimer = setTimeout(() => ($('notice').hidden = true), 4200)
}
// 串行提交快照，阻止关闭时静默丢失未写入的图片。
function persist(blobs = []) {
  if (failed) return
  pending++
  $('saved').dataset.state = 'pending'
  $('saved').textContent = '保存中…'
  const snapshot = clone(book)
  queue = queue
    .then(async () => {
      if (!failed) await save(snapshot, blobs)
    })
    .catch((error) => {
      failed = true
      tell(error.message)
    })
    .finally(() => {
      pending--
      $('saved').dataset.state = failed ? 'error' : pending ? 'pending' : 'saved'
      $('saved').textContent = failed
        ? '保存失败，请勿关闭'
        : pending
          ? '保存中…'
          : '✓ 已保存'
    })
  return queue
}
window.onbeforeunload = (e) => {
  if (pending || failed || drag?.changed) {
    e.preventDefault()
    e.returnValue = true
  }
}
// 生成文本按钮，用户内容统一经 textContent 写入。
function button(parent, text, action, active = false) {
  const el = document.createElement('button')
  el.textContent = text
  el.classList.toggle('chosen', active)
  el.onclick = action
  parent.append(el)
  return el
}
// 返回当前选中图层，编辑时跳过锁定层。
function selected() {
  return frame?.layers.filter((l) => selection.includes(l.id)) ?? []
}
function editable() {
  return selected().filter((l) => !l.locked)
}
// 只记录工程结构，位图始终由内部 ID 引用。
function record(before = clone(project)) {
  past.push(before)
  if (past.length > historyLimit) past.shift()
  future.length = 0
}
// 提交一次可撤销编辑，必要时重新加载底图。
function change(action, reload = false, blobs = []) {
  record()
  action()
  persist(blobs)
  if (reload) activate()
  else refresh()
}
// 用历史快照替换当前工程，不改动收藏和其他工程。
function travel(from, to) {
  if (!from.length) return
  to.push(clone(project))
  project = book.projects[book.active] = from.pop()
  persist()
  const restored = project.frames.find((f) => f.id === project.current)
  if (
    restored &&
    restored.id === frame?.id &&
    restored.layers.every((l) => !l.asset || images.has(l.asset))
  ) {
    frame = restored
    selection = selection.filter((id) => frame.layers.some((l) => l.id === id))
    $('title').value = project.name
    refresh()
    return
  }
  activate()
}
// 仅解码当前分镜的素材，切换后释放旧位图。
async function activate() {
  const ticket = ++loading
  frame = project.frames.find((f) => f.id === project.current)
  selection = []
  drag = null
  zoom = 1
  dx = dy = 0
  for (const bitmap of images.values()) bitmap.close()
  images.clear()
  $('title').value = project.name
  refresh()
  if (!frame) return
  const keys = new Set([
    frame.id,
    ...frame.layers.map((l) => l.asset).filter(Boolean),
  ])
  await queue
  for (const id of keys) {
    if (ticket !== loading) return
    const bitmap = await createImageBitmap(await read(id))
    if (ticket !== loading) {
      bitmap.close()
      return
    }
    images.set(id, bitmap)
    paint()
  }
}
// 映射原图到当前 CSS 视口，设备像素比仅用于预览清晰度。
function viewport() {
  const w = canvas.clientWidth,
    h = canvas.clientHeight
  const k = frame
    ? Math.max(
        0.001,
        Math.min((w - 2 * margin) / frame.w, (h - 2 * margin) / frame.h),
      ) * zoom
    : 1
  return {
    w,
    h,
    k,
    x: w / 2 + dx - ((frame?.w || 0) * k) / 2,
    y: h / 2 + dy - ((frame?.h || 0) * k) / 2,
  }
}
// 计算四角、旋转手柄与尾巴的原图位置。
function handles(l, k) {
  const t = (l.angle * Math.PI) / 180
  const points = [
    [-0.5, -0.5],
    [0.5, -0.5],
    [0.5, 0.5],
    [-0.5, 0.5],
    [0, -0.5 - 25 / k / l.h],
  ]
  if (l.tail) points.push([l.tx, l.ty])
  return points.map(([a, b]) => ({
    x: l.x + a * l.w * Math.cos(t) - b * l.h * Math.sin(t),
    y: l.y + a * l.w * Math.sin(t) + b * l.h * Math.cos(t),
  }))
}
// 重绘分镜和操作控件，选框不进入 PNG。
function paint() {
  const { w, h, k, x, y } = viewport()
  const ratio = Math.min(devicePixelRatio, 2)
  if (
    canvas.width !== Math.round(w * ratio) ||
    canvas.height !== Math.round(h * ratio)
  ) {
    canvas.width = Math.round(w * ratio)
    canvas.height = Math.round(h * ratio)
  }
  ctx.setTransform(ratio, 0, 0, ratio, 0, 0)
  ctx.clearRect(0, 0, w, h)
  $('zoom').textContent = Math.round(zoom * 100) + '%'
  if (!frame || !images.has(frame.id)) return
  ctx.translate(x, y)
  ctx.scale(k, k)
  ctx.save()
  ctx.beginPath()
  ctx.rect(0, 0, frame.w, frame.h)
  ctx.clip()
  ctx.drawImage(images.get(frame.id), 0, 0)
  for (const l of frame.layers) draw(ctx, l, images.get(l.asset))
  ctx.restore()
  ctx.lineWidth = 1.5 / k
  ctx.strokeStyle = '#b52919'
  for (const l of selected()) {
    if (l.hidden) continue
    const pts = handles(l, k)
    ctx.beginPath()
    for (const p of pts.slice(0, 4)) ctx.lineTo(p.x, p.y)
    ctx.closePath()
    ctx.stroke()
    if (l.locked || selection.length !== 1) continue
    for (const [i, p] of pts.entries()) {
      ctx.fillStyle = i === 5 ? '#1678bc' : '#fffdf8'
      ctx.beginPath()
      ctx.arc(p.x, p.y, (i === 5 ? 7 : 5) / k, 0, Math.PI * 2)
      ctx.fill()
      ctx.stroke()
    }
  }
  if (drag?.guides) {
    ctx.strokeStyle = '#25b3c5'
    ctx.beginPath()
    for (const [axis, value] of drag.guides) {
      if (axis === 'x') {
        ctx.moveTo(value, 0)
        ctx.lineTo(value, frame.h)
      } else {
        ctx.moveTo(0, value)
        ctx.lineTo(frame.w, value)
      }
    }
    ctx.stroke()
  }
}
// 画布指针转原图坐标。
function point(e) {
  const { x, y, k } = viewport(),
    box = canvas.getBoundingClientRect()
  return { x: (e.clientX - box.left - x) / k, y: (e.clientY - box.top - y) / k }
}
// 逆旋转到图层局部坐标，用于命中检测与尾部定位。
function local(l, p) {
  const t = (l.angle * Math.PI) / 180,
    x = p.x - l.x,
    y = p.y - l.y
  return {
    x: x * Math.cos(t) + y * Math.sin(t),
    y: y * Math.cos(t) - x * Math.sin(t),
  }
}
// Shift 切换多选，普通点击保留已选组以便整体拖动。
function choose(id, multi, keep = false) {
  if (multi)
    selection = selection.includes(id)
      ? selection.filter((x) => x !== id)
      : [...selection, id]
  else if (!keep || !selection.includes(id)) selection = id ? [id] : []
  inspect()
  paint()
}
canvas.onpointerdown = (e) => {
  if (!frame || drag || e.button === 2) return
  canvas.setPointerCapture(e.pointerId)
  const p = point(e),
    k = viewport().k
  if (space || pan || e.button === 1) {
    drag = { pan: true, x: e.clientX - dx, y: e.clientY - dy }
    return
  }
  const one = editable()[0]
  let handle =
    selection.length === 1 && one && !one.hidden
      ? handles(one, k).findIndex(
          (q) => Math.hypot(q.x - p.x, q.y - p.y) * k < 11,
        )
      : -1
  if (handle < 0) {
    const hit = frame.layers.findLast((l) => {
      const q = local(l, p)
      return (
        !l.hidden &&
        !l.locked &&
        Math.abs(q.x) <= l.w / 2 &&
        Math.abs(q.y) <= l.h / 2
      )
    })
    choose(hit?.id, e.shiftKey && !!hit, true)
  }
  if (editable().length)
    drag = { p, handle, old: clone(editable()), before: clone(project) }
}
// 在邻层中心、画布中心或边界对齐，按 Alt 暂停吸附。
function align(l, axis) {
  const size = axis === 'x' ? frame.w : frame.h
  const half = (axis === 'x' ? l.w : l.h) / 2
  const targets = [
    size / 2,
    half,
    size - half,
    ...frame.layers
      .filter((a) => !a.hidden && !selection.includes(a.id))
      .map((a) => a[axis]),
  ]
  const target = targets.find((t) => Math.abs(t - l[axis]) * viewport().k < 5)
  if (target === undefined) return 0
  drag.guides.push([
    axis,
    target === half ? 0 : target === size - half ? size : target,
  ])
  return target - l[axis]
}
canvas.onpointermove = (e) => {
  if (!drag) return
  if (drag.pan) {
    dx = e.clientX - drag.x
    dy = e.clientY - drag.y
    paint()
    return
  }
  const p = point(e),
    { handle, old } = drag,
    l = editable()[0],
    o = old[0]
  if (!l) return
  drag.changed = true
  drag.guides = []
  const q = local(o, p)
  if (handle === 5) {
    l.tx = q.x / l.w
    l.ty = q.y / l.h
  } else if (handle === 4)
    l.angle = Math.round(
      (Math.atan2(p.y - l.y, p.x - l.x) * 180) / Math.PI + 90,
    )
  else if (handle >= 0) {
    l.w = Math.max(8, Math.abs(q.x) * 2)
    l.h = e.shiftKey ? (l.w * o.h) / o.w : Math.max(8, Math.abs(q.y) * 2)
  } else {
    const mx = p.x - drag.p.x,
      my = p.y - drag.p.y
    l.x = o.x + mx
    l.y = o.y + my
    const sx = e.altKey ? 0 : align(l, 'x'),
      sy = e.altKey ? 0 : align(l, 'y')
    editable().forEach((layer, i) => {
      layer.x = old[i].x + mx + sx
      layer.y = old[i].y + my + sy
    })
  }
  paint()
}
// 整次拖动只生成一条撤销记录。
canvas.onlostpointercapture = () => {
  if (drag?.changed) {
    record(drag.before)
    persist()
    inspect()
  }
  drag = null
  paint()
}
// 围绕鼠标所在点缩放。
function scaleBy(factor, e) {
  const { w, h } = viewport(),
    prev = zoom
  zoom = Math.max(0.1, Math.min(8, zoom * factor))
  dx += (dx + w / 2 - (e?.offsetX ?? w / 2)) * (zoom / prev - 1)
  dy += (dy + h / 2 - (e?.offsetY ?? h / 2)) * (zoom / prev - 1)
  paint()
}
canvas.onwheel = (e) => {
  e.preventDefault()
  scaleBy(e.deltaY < 0 ? 1.15 : 1 / 1.15, e)
}
$('plus').onclick = () => scaleBy(1.25)
$('minus').onclick = () => scaleBy(0.8)
$('fit').onclick = () => {
  zoom = 1
  dx = dy = 0
  paint()
}
$('pan').onclick = () => {
  $('pan').classList.toggle('chosen', (pan = !pan))
}
new ResizeObserver(paint).observe(canvas)
// 按原图短边等比放置素材，后续属性以原始像素计量。
function makeLayer(item, p, target = frame) {
  const k = Math.min(target.w, target.h) / 900
  const l = {
    ...item,
    id: uid(),
    x: p?.x ?? target.w / 2,
    y: p?.y ?? target.h / 2,
  }
  for (const key of ['w', 'h', 'line', 'size', 'gap', 'textLine'])
    l[key] = Math.round(l[key] * k * 10) / 10
  if (item.group === '特效' && !item.custom) {
    l.w = target.w
    l.h = target.h
  }
  return l
}
// 插入可编辑副本，位图素材首次使用时单独解码。
async function insert(item, p) {
  if (!frame) return tell('请先导入分镜')
  const layer = makeLayer(item, p)
  if (item.asset && !images.has(item.asset)) {
    const ticket = loading
    const image = await createImageBitmap(await read(item.asset))
    if (ticket !== loading) {
      image.close()
      return
    }
    images.set(item.asset, image)
  }
  change(() => {
    frame.layers.push(layer)
    selection = [layer.id]
  })
  $('left').classList.remove('open')
}
// 渲染可搜索的真实缩略图，拖放数据只传内部索引。
function catalog() {
  const items = [...library, ...book.custom]
  const query = $('search').value.trim().toLowerCase()
  $('tabs').replaceChildren()
  for (const group of [...groups, '自定'])
    button(
      $('tabs'),
      group,
      () => {
        category = group
        favorites = false
        $('search').value = ''
        catalog()
      },
      !query && !favorites && category === group,
    )
  $('favorite').classList.toggle('chosen', favorites)
  $('library').replaceChildren()
  let count = 0
  items.forEach((item, index) => {
    const key = item.key || item.group + item.name
    if (favorites && !book.stars.includes(key)) return
    if (
      query
        ? ![item.group, item.name, item.label, item.text]
            .join(' ')
            .toLowerCase()
            .includes(query)
        : !favorites && (item.custom ? '自定' : item.group) !== category
    )
      return
    count++
    const tile = document.createElement('div')
    tile.className = 'tile'
    const add = button(tile, item.label || item.name, () => insert(item))
    add.draggable = true
    add.ondragstart = (e) =>
      e.dataTransfer.setData('application/x-hueloom', String(index))
    if (item.asset) {
      const img = new Image(54, 48)
      img.src = item.thumb
      add.prepend(img)
    } else {
      const icon = thumbnail(item)
      if (item.group === '特效' && item.stroke === '#ffffff') icon.className = 'lightArt'
      add.prepend(icon)
    }
    const marked = book.stars.includes(key)
    const star = button(tile, marked ? '★' : '☆', () => {
      book.stars = marked
        ? book.stars.filter((x) => x !== key)
        : [...book.stars, key]
      persist()
      catalog()
    })
    star.className = 'star'
    star.title = '收藏 ' + (item.label || item.name)
    $('library').append(tile)
  })
  $('total').textContent = count + ' / ' + items.length
  if (!count) $('library').innerHTML = '<p>没有匹配的素材</p>'
}
$('search').oninput = catalog
$('favorite').onclick = () => {
  favorites = !favorites
  catalog()
}
canvas.ondragover = (e) => e.preventDefault()
canvas.ondrop = (e) => {
  e.preventDefault()
  const index = e.dataTransfer.getData('application/x-hueloom')
  if (!/^\d+$/.test(index)) return
  const item = [...library, ...book.custom][Number(index)]
  if (item?.group) insert(item, point(e))
}

// 属性输入实时预览，一次连续输入合并为一个撤销步骤。
const sliderLimits = {
  size: 240, gap: 48, textLine: 40, line: 48, opacity: 100, angle: 180,
  count: 90, shadow: 60,
}

// 同步右栏所有已展开的试样，保持文本输入焦点和撤销粒度。
function previewText() {
  for (const canvas of $('props').querySelectorAll('canvas'))
    canvas.redraw()
}

// 创建图层属性输入，常用值用滑块，精确值仍允许直接输入。
function field(layer, key, label, type = 'number', min = -99999, max = 99999) {
  const wrap = document.createElement('label')
  wrap.textContent = label
  const input = document.createElement(
    type === 'textarea' ? 'textarea' : 'input',
  )
  if (type === 'textarea') {
    wrap.className = 'wide'
    input.maxLength = 2000
  } else input.type = type
  input.setAttribute('aria-label', label)
  input.value = key === 'shadow' ? layer.shadow ?? 15 : layer[key]
  if (type === 'number') {
    input.min = min
    input.max = max
    input.step = key === 'count' ? '1' : 'any'
  }
  let slider
  if (key in sliderLimits) {
    slider = document.createElement('input')
    slider.type = 'range'
    slider.min = key === 'angle' ? Math.min(-180, layer.angle) : min
    slider.max = Math.max(sliderLimits[key], input.valueAsNumber)
    slider.step = key === 'count' ? 1 : 0.1
    slider.value = input.value
    slider.setAttribute('aria-label', label + '滑块')
    wrap.className = 'wide adjust'
    wrap.append(slider)
    slider.oninput = () => {
      input.value = slider.value
      input.oninput()
    }
    slider.onchange = () => input.onchange()
  }
  let started = false
  input.oninput = () => {
    if (type === 'number' && (!input.value || !input.validity.valid)) return
    if (!started) record()
    started = true
    layer[key] = type === 'number' ? input.valueAsNumber : input.value
    if (slider) {
      slider.min = Math.min(Number(slider.min), layer[key])
      slider.max = Math.max(Number(slider.max), layer[key])
      slider.value = layer[key]
    }
    previewText()
    persist()
    paint()
    renderLayers()
  }
  input.onchange = () => {
    input.value = layer[key]
    started = false
  }
  wrap.append(input)
  $('props').append(wrap)
}
// 选项试样和实际应用共用同一组字效联动规则。
function applyStyle(l, key, value) {
  l[key] = value
  if (key !== 'effect') return
  if (value === '竖排') l.vertical = true
  if (value === '手写') l.font = 'KaiTi'
  if (['空心', '双描边', '描边'].includes(value)) {
    const border = ['气泡', '旁白'].includes(l.group) ? 'textLine' : 'line'
    l[border] = Math.max(l[border], l.size * 0.09)
    if (border === 'textLine' && l.textStroke === l.fill) l.textStroke = l.color
  }
}

// 生成可折叠的字体、字重或效果选择器，仅在展开时绘制候选项。
function options(l, key, label, values) {
  const section = document.createElement('details')
  const title = document.createElement('summary')
  const current = l[key] ?? (l.effect === '手写' ? 500 : 900)
  title.textContent = label + '　' + current
  const row = document.createElement('div')
  row.className = 'choices samples'
  for (const value of values) {
    const option = button(row, String(value), () => change(() => applyStyle(l, key, value)), current === value)
    const canvas = document.createElement('canvas')
    canvas.redraw = () => {
      if (!section.open) return
      const example = { ...l }
      applyStyle(example, key, value)
      sample(canvas, example)
    }
    option.append(canvas)
  }
  section.ontoggle = previewText
  section.append(title, row)
  $('props').append(section)
}

// 将同组字段移入原生折叠控件，切换图层后默认收起。
function advanced(label, build) {
  const parent = $('props')
  const start = parent.children.length
  build()
  const section = document.createElement('details')
  const title = document.createElement('summary')
  title.textContent = label
  const fields = document.createElement('div')
  fields.className = 'advanced'
  fields.append(...Array.from(parent.children).slice(start))
  section.append(title, fields)
  parent.append(section)
}

// 选择单层时显示其适用参数，锁定层只允许解锁或切换可见性。
function inspect() {
  const parent = $('props')
  parent.replaceChildren()
  const l = selected()[0]
  $('saveStyle').disabled = !l || selection.length !== 1 || !!l.asset
  for (const id of ['up', 'down', 'copy', 'delete'])
    $(id).disabled = !editable().length
  if (selection.length !== 1 || !l || l.locked) {
    const hint = document.createElement('p')
    hint.textContent = l?.locked
      ? '此层已锁定'
      : selection.length
        ? '已选择 ' + selection.length + ' 层'
        : '选择素材，或点选画布中的图层'
    parent.append(hint)
  } else {
    if ('text' in l) {
      field(l, 'text', '台词', 'textarea')
      const live = document.createElement('canvas')
      live.className = 'wide specimen'
      live.setAttribute('aria-label', '文字效果预览')
      live.redraw = () => sample(live, l)
      parent.append(live)
      live.redraw()
      const row = document.createElement('div')
      row.className = 'wide choices'
      button(
        row,
        l.vertical ? '竖排' : '横排',
        () =>
          change(() => {
            l.vertical = !l.vertical
          }),
        l.vertical,
      )
      for (const [key, name] of Object.entries({
        left: '左',
        center: '中',
        right: '右',
      }))
        button(
          row,
          name,
          () =>
            change(() => {
              l.align = key
            }),
          l.align === key,
        )
      parent.append(row)
      if (l.vertical) {
        const order = document.createElement('div')
        order.className = 'wide choices'
        order.setAttribute('role', 'group')
        order.setAttribute('aria-label', '竖排阅读顺序')
        const current = l.verticalOrder === 'ltr' ? 'ltr' : 'rtl'
        for (const [value, name] of [['rtl', '从右往左'], ['ltr', '从左往右']]) {
          const active = current === value
          const control = button(order, name, () => {
            if (!active) change(() => { l.verticalOrder = value })
          }, active)
          control.setAttribute('aria-pressed', String(active))
        }
        parent.append(order)
      }
      field(l, 'size', '字号', 'number', 1, 2048)
      options(l, 'font', '字体', fonts)
      options(l, 'weight', '字重', [300, 400, 500, 700, 900])
      options(l, 'effect', '字效', effects)
      field(l, 'color', '字色', 'color')
      const boxed = ['气泡', '旁白'].includes(l.group)
      if (boxed || l.effect === '渐变') field(l, 'fill', '填充', 'color')
      if (['阴影', '发光'].includes(l.effect)) {
        field(l, 'shadow', '模糊 %', 'number', 0, 60)
      }
      advanced('字距与描边', () => {
        field(l, 'gap', '字距', 'number', 0, 512)
        field(l, boxed ? 'textLine' : 'line', '字描边', 'number', 0, 256)
        field(l, boxed ? 'textStroke' : 'stroke', '描边色', 'color')
      })
    }
    if (!l.asset && (!('text' in l) || ['气泡', '旁白'].includes(l.group))) {
      const controls = shapeControls(l)
      if (controls.fill) field(l, 'fill', '填充', 'color')
      field(l, 'stroke', controls.line ? '线色' : '颜色', 'color')
      if (controls.line) field(l, 'line', '线宽', 'number', 0, 512)
    }
    if (l.count && !['取景框', '漫画边框', '边缘暗角'].includes(l.name))
      field(l, 'count', '密度', 'number', 2, 90)
    if (l.group === '气泡') {
      const tail = button(parent, l.tail ? '隐藏尾巴' : '显示尾巴', () =>
        change(() => {
          l.tail = !l.tail
        }),
      )
      tail.className = 'wide'
      if (l.tail) {
        field(l, 'tx', '尾 X')
        field(l, 'ty', '尾 Y')
      }
    }
    field(l, 'opacity', '透明度 %', 'number', 0, 100)
    advanced('位置、尺寸与旋转', () => {
      field(l, 'angle', '旋转 °')
      field(l, 'w', '宽', 'number', 1)
      field(l, 'h', '高', 'number', 1)
      field(l, 'x', 'X')
      field(l, 'y', 'Y')
    })
  }
  renderLayers()
}
// 图层面板倒序排列，原图不参与排序、删除和选择。
function renderLayers() {
  $('layers').replaceChildren()
  for (const l of [...(frame?.layers || [])].reverse()) {
    const row = document.createElement('div')
    row.className = 'layer' + (selection.includes(l.id) ? ' active' : '')
    button(row, l.text || l.label || l.name, (e) => choose(l.id, e.shiftKey))
    button(
      row,
      l.hidden ? '显示' : '隐藏',
      () =>
        change(() => {
          l.hidden = !l.hidden
        }),
      l.hidden,
    )
    button(
      row,
      l.locked ? '解锁' : '锁定',
      () =>
        change(() => {
          l.locked = !l.locked
        }),
      l.locked,
    )
    $('layers').append(row)
  }
  if (frame) {
    const base = document.createElement('small')
    base.textContent = '原图 · ' + frame.name
    $('layers').append(base)
  }
  $('undo').disabled = !past.length
  $('redo').disabled = !future.length
}
// 刷新结构变化，拖动过程中仅绘制画布。
function refresh() {
  $('empty').hidden = !!frame
  $('dimensions').textContent = frame ? frame.w + ' × ' + frame.h : ''
  $('frames').replaceChildren()
  project.frames.forEach((f, i) => {
    const el = button(
      $('frames'),
      '',
      () => {
        project.current = f.id
        persist()
        activate()
      },
      f === frame,
    )
    el.title = f.name
    const img = new Image()
    img.src = f.thumb
    img.alt = f.name
    const number = document.createElement('span')
    number.textContent = i + 1
    el.append(img, number)
  })
  $('frames')
    .querySelector('.chosen')
    ?.scrollIntoView({ block: 'nearest', inline: 'nearest' })
  $('earlier').disabled = !frame || frame === project.frames[0]
  $('later').disabled = !frame || frame === project.frames.at(-1)
  for (const id of ['remove', 'batch', 'export'])
    $(id).disabled = !frame || busy
  inspect()
  paint()
}
// 所选图层整体上移或下移一层，保持组内顺序。
function reorder(step) {
  const set = new Set(editable())
  if (!set.size) return
  change(() => {
    const list = frame.layers
    for (const l of step > 0 ? [...list].reverse() : [...list]) {
      const i = list.indexOf(l)
      if (set.has(l) && list[i + step] && !set.has(list[i + step])) {
        list.splice(i, 1)
        list.splice(i + step, 0, l)
      }
    }
  })
}
$('up').onclick = () => reorder(1)
$('down').onclick = () => reorder(-1)
$('delete').onclick = () => {
  const set = new Set(editable())
  if (set.size)
    change(() => {
      frame.layers = frame.layers.filter((l) => !set.has(l))
      selection = []
    })
}
$('copy').onclick = () => {
  const copies = editable().map((l) => ({
    ...l,
    id: uid(),
    x: l.x + 20,
    y: l.y + 20,
  }))
  if (copies.length)
    change(() => {
      frame.layers.push(...copies)
      selection = copies.map((l) => l.id)
    })
}
$('undo').onclick = () => travel(past, future)
$('redo').onclick = () => travel(future, past)
$('saveStyle').onclick = async () => {
  const l = selected()[0]
  const name = await HueDialog.prompt('为自定素材命名', {title:'保存为自定素材',value:l.name,confirmLabel:'保存'})
  if (!name) return
  const item = {
    ...l,
    custom: true,
    key: uid(),
    // name 用于查找原始几何路径，改名只影响展示。
    label: name.slice(0, 12),
    hidden: false,
    locked: false,
  }
  for (const key of ['w', 'h', 'size', 'line', 'gap', 'textLine'])
    item[key] *= 900 / Math.min(frame.w, frame.h)
  book.custom.push(item)
  persist()
  showCustom()
}
// 让新保存的自定素材可见。
function showCustom() {
  category = '自定'
  favorites = false
  $('search').value = ''
  catalog()
}
// 分镜重排不改变编辑层引用。
function moveFrame(step) {
  change(() => {
    const i = project.frames.indexOf(frame)
    project.frames.splice(i, 1)
    project.frames.splice(i + step, 0, frame)
  })
}
$('earlier').onclick = () => moveFrame(-1)
$('later').onclick = () => moveFrame(1)
$('remove').onclick = () =>
  change(() => {
    const i = project.frames.indexOf(frame)
    project.frames.splice(i, 1)
    project.current = project.frames[Math.min(i, project.frames.length - 1)]?.id
  }, true)
$('title').onchange = () =>
  change(() => {
    project.name = $('title').value
  })
// 打开应用内部对话框。
HueDialog.bindBackdrop($('panel'),()=>{if(!busy)$('panel').close()})
function panel(title) {
  const content = $('content')
  $('panelTitle').textContent = title
  content.replaceChildren()
  $('panel').showModal()
  content.scrollTop = 0
  return content
}
$('projects').onclick = () => {
  const content = panel('本机工程')
  const name = document.createElement('input')
  name.value = project.name
  name.onchange = () => {
    $('title').value = name.value
    $('title').onchange()
  }
  content.append(name)
  for (const [i, p] of [...book.projects, null].entries()) {
    button(
      content,
      p ? p.name + ' · ' + p.frames.length + ' 张' : '＋ 新建工程',
      () => {
        if (!p) book.projects.push(blank())
        book.active = i
        project = book.projects[i]
        past.length = future.length = 0
        persist()
        activate()
        $('panel').close()
      },
      p === project,
    )
  }
}
// 按阅读顺序优先选择和已有文字框不相交的位置，空间不足时选重叠面积最小处。
function placeDialogue(target, layer) {
  const occupied = target.layers.filter((l) => !l.hidden && l.text)
  let best = Infinity
  for (const v of [0.2, 0.46, 0.72, 0.86]) {
    for (const u of [0.72, 0.28, 0.5]) {
      const x = target.w * u
      const y = Math.min(target.h - layer.h / 2, target.h * v)
      let area = 0
      for (const other of occupied) {
        const w = (layer.w + other.w) / 2 - Math.abs(other.x - x)
        const h = (layer.h + other.h) / 2 - Math.abs(other.y - y)
        area += Math.max(0, w) * Math.max(0, h)
      }
      if (area < best) {
        layer.x = x
        layer.y = y
        best = area
      }
      if (!area) return
    }
  }
}
$('script').onclick = () => {
  const content = panel('小剧场剧本')
  const help = document.createElement('p')
  help.textContent =
    '每行写「分镜号 | 素材名 | 台词」，例如 1 | 云朵 | 下雨了！也可写 2 | 旁白 | 次日。普通文本按行分镜。分配会追加可编辑图层。'
  const input = document.createElement('textarea')
  input.value = project.script
  input.oninput = () => {
    project.script = input.value
    persist()
  }
  content.append(help, input)
  const error = document.createElement('p')
  content.append(error)
  button(
    content,
    '分配到分镜',
    () => {
      const entries = []
      for (const [i, line] of input.value.split('\n').entries()) {
        if (!line.trim()) continue
        const parts = line.split('|').map((s) => s.trim())
        const [index, name, ...rest] =
          parts.length === 1 ? [i + 1, '椭圆', line] : parts
        const target = project.frames[Number(index) - 1]
        const item = library.find((l) => l.text && l.name === name)
        if (
          !target ||
          !item ||
          !rest.join('') ||
          rest.join('|').length > 2000
        ) {
          error.textContent = '第 ' + (i + 1) + ' 行请检查分镜号、素材名和台词'
          return
        }
        entries.push({ target, item, text: rest.join('|') })
      }
      if (!entries.length) return
      change(() => {
        for (const { target, item, text } of entries) {
          const l = makeLayer({ ...item, text }, undefined, target)
          placeDialogue(target, l)
          target.layers.push(l)
        }
      })
      $('panel').close()
    },
    true,
  )
}
for (const [trigger, id, other] of [
  ['showLeft', 'left', 'right'],
  ['showRight', 'right', 'left'],
])
  $(trigger).onclick = () => {
    $(other).classList.remove('open')
    $(id).classList.toggle('open')
  }
window.onkeydown = (e) => {
  if (e.target.matches('input,textarea') || $('panel').open || HueDialog.isOpen() || drag) return
  const cmd = e.ctrlKey || e.metaKey,
    key = e.key.toLowerCase()
  if (key === ' ') {
    space = true
    e.preventDefault()
    return
  }
  const op = cmd
    ? { z: e.shiftKey ? 'redo' : 'undo', y: 'redo', d: 'copy', s: 'export' }[
        key
      ]
    : { delete: 'delete', backspace: 'delete', '[': 'down', ']': 'up' }[key]
  if (op) {
    e.preventDefault()
    $(op).click()
  }
  if (key === 'escape') {
    choose(null, false)
    $('left').classList.remove('open')
    $('right').classList.remove('open')
  }
  const dir = {
    arrowup: [0, -1],
    arrowdown: [0, 1],
    arrowleft: [-1, 0],
    arrowright: [1, 0],
  }[key]
  if (dir && editable().length) {
    e.preventDefault()
    change(() => {
      for (const l of editable()) {
        l.x += dir[0] * (e.shiftKey ? 10 : 1)
        l.y += dir[1] * (e.shiftKey ? 10 : 1)
      }
    })
  }
}
window.onkeyup = window.onblur = () => {
  space = false
}

// 按文件顺序导入，每次只解码一张。成功写入后再从库读取。
async function importFiles(files, sticker = false, title, source) {
  const target = project
  for (const file of files) {
    try {
      const { blob, w, h, thumb } = await prepare(file, sticker)
      if (target !== project) throw Error('工程已切换，请重新导入')
      const id = uid(),
        name = title || file.name
      if (sticker) {
        const k = 260 / Math.max(w, h)
        book.custom.push(
          preset('自定', name.slice(0, 9), {
            custom: true,
            key: id,
            asset: id,
            thumb,
            w: w * k,
            h: h * k,
          }),
        )
        persist([[id, blob]])
        showCustom()
      } else {
        change(
          () => {
            project.frames.push({ id, name, w, h, thumb, source, layers: [] })
            project.current = id
          },
          true,
          [[id, blob]],
        )
      }
      await queue
      if (failed) throw Error("工程保存失败")
    } catch (error) {
      if (source) throw error
      tell(error.message)
      return
    }
  }
}
$('begin').onclick = $('import').onclick = () => $('files').click()
$('sticker').onclick = () => $('assets').click()
for (const id of ['files', 'assets'])
  $(id).onchange = (e) => {
    importFiles([...e.target.files], id === 'assets')
    e.target.value = ''
  }
// 只允许工作台传入受管作品 ID，不从任意 URL 取图。
async function fromGallery() {
  const query = new URLSearchParams(location.hash.slice(1)),
    id = query.get('art')
  if (!id) return
  history.replaceState(null, '', location.pathname)
  if (
    !/^[\w:-]+$/.test(id) ||
    !document.referrer.startsWith(location.origin + '/')
  )
    return tell('请从绘序图库选择作品')
  await importArt(id, query.get('title') || id)
}

// 对实际导入的字节计算版本，避免列表刷新和下载之间的改动被忽略。
async function fingerprint(blob) {
  const bytes = await crypto.subtle.digest('SHA-256', await blob.arrayBuffer())
  return Array.from(new Uint8Array(bytes), (b) => b.toString(16).padStart(2, '0')).join('')
}

// 仅保存图库身份和版本，工程仍从 IndexedDB 读取独立副本。
async function importArt(id, title) {
  const response = await fetch('/media/art/' + encodeURIComponent(id))
  if (!response.ok) throw Error('作品不可用，请检查图库状态')
  const blob = await response.blob()
  await importFiles([blob], false, title, { id, hash: await fingerprint(blob) })
}

// 顺序由点击次序决定，取消后重新编号。成功项逐一移出，失败可继续。
async function pickGallery() {
  const content = panel('作品图库 · 按点击顺序追加分镜')
  const grid = document.createElement('div')
  grid.id = 'artPicker'
  grid.textContent = '正在读取图库…'
  content.append(grid)
  const response = await fetch('/comic/gallery')
  if (!grid.isConnected) return
  if (!response.ok) {
    grid.textContent = '图库读取失败，请重新打开'
    return
  }
  const items = await response.json()
  if (!grid.isConnected) return
  grid.textContent = items.length ? '' : '暂无作品，可从本地导入'
  const order = []
  const status = document.createElement('small')
  status.id = 'frameOrder'
  status.setAttribute('role', 'status')
  content.append(status)
  const submit = button(content, '导入分镜', async () => {
    submit.disabled = grid.inert = true
    const dialog = $('panel')
    dialog.querySelector('.close').disabled = true
    dialog.oncancel = (event) => event.preventDefault()
    try {
      while (order.length) {
        const { id, title } = order[0]
        await importArt(id, title || id)
        order.shift()
        update()
      }
      dialog.close()
    } catch (error) {
      status.textContent = error.message + ' · 已导入项已从选择中移除'
    } finally {
      dialog.oncancel = null
      dialog.querySelector('.close').disabled = grid.inert = false
      submit.disabled = !order.length
    }
  })
  submit.className = 'primary'
  // 同步选中角标、无障碍状态和分镜顺序。
  function update() {
    for (const [i, tile] of Array.from(grid.children).entries()) {
      const number = order.indexOf(items[i]) + 1
      tile.setAttribute('aria-pressed', String(!!number))
      tile.lastChild.textContent = number || ''
    }
    submit.disabled = grid.inert || !order.length
    status.textContent = order.length ? '分镜顺序' : '点击图片选择，再次点击取消'
    for (const [i, item] of order.entries()) {
      const image = item.preview.cloneNode()
      image.alt = item.title || item.id
      image.title = item.id
      status.append(String(i + 1), image)
    }
    status.scrollLeft = status.scrollWidth
  }
  for (const item of items) {
    const tile = button(grid, item.title || item.id, () => {
      const index = order.indexOf(item)
      if (index < 0) order.push(item)
      else order.splice(index, 1)
      update()
    })
    tile.title = item.id + ' · ' + item.status
    const image = new Image()
    image.loading = 'lazy'
    image.alt = ''
    image.src = '/media/art/' + encodeURIComponent(item.id) + '?thumb=true'
    item.preview = image
    tile.prepend(image)
    tile.append(document.createElement('span'))
  }
  update()
}
$('gallery').onclick = $('pickGallery').onclick = pickGallery

// 逐层解码原始副本，导出不复用低分辨率视口，也不保留整批画布。
async function renderPNG(f) {
  const out = document.createElement('canvas')
  out.width = f.w
  out.height = f.h
  const c = out.getContext('2d')
  const image = await createImageBitmap(await read(f.id))
  c.drawImage(image, 0, 0)
  image.close()
  for (const l of f.layers) {
    if (l.hidden) continue
    const sticker = l.asset
      ? await createImageBitmap(await read(l.asset))
      : null
    draw(c, l, sticker)
    sticker?.close()
  }
  const blob = await png(out)
  out.width = out.height = 1
  return blob
}
// 批量输出使用新建随机子目录，不接收用户输入的文件路径。
async function output(batch) {
  if (busy || !frame) return
  busy = true
  const frames = clone(batch ? project.frames : [frame])
  const start = batch ? 1 : project.frames.indexOf(frame) + 1
  const run = 'HueLoom-' + uid()
  try {
    const root =
      batch && window.showDirectoryPicker
        ? await window.showDirectoryPicker({ mode: 'readwrite' })
        : null
    const dir = root
      ? await root.getDirectoryHandle(run, { create: true })
      : null
    refresh()
    await queue
    await document.fonts.ready
    for (const [i, f] of frames.entries()) {
      tell('正在导出 ' + (i + 1) + ' / ' + frames.length)
      const blob = await renderPNG(f)
      const name = String(i + start).padStart(3, '0') + '.png'
      if (dir) {
        const file = await dir.getFileHandle(name, { create: true })
        await writeFile(file, blob)
      } else {
        const link = document.createElement('a')
        link.href = URL.createObjectURL(blob)
        link.download = run + '-' + name
        link.click()
        setTimeout(() => URL.revokeObjectURL(link.href), 60000)
      }
    }
    tell(
      dir
        ? '已导出 ' + frames.length + ' 张到 ' + run
        : '已请求浏览器下载，请检查下载列表和多文件权限',
    )
  } catch (error) {
    if (error.name !== 'AbortError') tell(error.message)
  } finally {
    busy = false
    refresh()
  }
}
$('batch').onclick = () => output(true)
// 从用户明确选取的文件句柄写入，关闭流时才提交替换。
async function writeFile(handle, blob) {
  const stream = await handle.createWritable()
  await stream.write(blob)
  await stream.close()
}

// 独立记录外部文件的最近写入版本，不替换工程底图。
async function fileVersion(blob) {
  return { size: blob.size, hash: await fingerprint(blob) }
}

// 文件写入不属于图层撤销历史，保持各快照版本一致。
function rememberVersion(id, change) {
  for (const snapshot of [...book.projects, ...past, ...future]) {
    const saved = snapshot.frames.find((f) => f.id === id)
    if (saved) Object.assign(saved, change)
  }
  persist()
}

// 系统文件保存仅使用用户授权的句柄；覆盖时重新核对导入文件。
async function saveSingle(mode) {
  if (busy) return
  const current = clone(frame)
  const replace = mode === 'replace'
  const target = current.source ? current.source.id : current.name
  if (replace && !await HueDialog.confirm('确认覆盖原图「' + target + '」？此操作无法通过工程撤销。', {title:'覆盖原图',confirmLabel:'确认覆盖',danger:true})) return
  $('panel').close()
  busy = true
  try {
    const source = current.source
    let handle
    if (mode === 'file') {
      handle = await window.showSaveFilePicker({
        suggestedName: '漫画-' + current.id + '.png',
        types: [{ description: 'PNG 图片', accept: { 'image/png': ['.png'] } }],
        excludeAcceptAllOption: true,
      })
    } else if (!source) {
      handle = (await window.showOpenFilePicker())[0]
    }
    await queue
    await document.fonts.ready
    const pngBlob = await renderPNG(current)
    if (handle) {
      let blob = pngBlob
      const file = await handle.getFile()
      if (!replace) {
        // 系统选择器允许点选已有文件，另存不能绕过图库确认和记录更新。
        if (file.size) throw Error('另存请选择新文件名，未写入已有文件')
        if (!/\.png$/i.test(file.name)) throw Error('另存文件名必须以 .png 结尾')
      } else {
        const version = current.external ?? await fileVersion(await read(current.id))
        if (file.name !== current.name || file.size !== version.size ||
            await fingerprint(file) !== version.hash)
          throw Error('所选文件与导入原图不一致，已停止覆盖')
        if (file.type !== 'image/png') {
          const bitmap = await createImageBitmap(blob)
          const out = new OffscreenCanvas(current.w, current.h)
          out.getContext('2d').drawImage(bitmap, 0, 0)
          bitmap.close()
          blob = await out.convertToBlob({ type: file.type, quality: 0.96 })
          if (blob.type !== file.type) throw Error('无法按原格式覆盖')
        }
      }
      await writeFile(handle, blob)
      if (replace) rememberVersion(current.id, { external: await fileVersion(blob) })
      tell('已保存到 ' + handle.name)
      return
    }
    const params = new URLSearchParams({ expected: source.hash, mode, confirmed: replace })
    const response = await fetch('/comic/save/' + encodeURIComponent(source.id) + '?' + params, {
      method: 'POST', headers: { 'X-HueLoom': 'local' }, body: pngBlob,
    })
    const result = await response.json()
    if (!response.ok) throw Error(result.error || '图库保存失败')
    if (replace) rememberVersion(current.id, { source: { ...source, hash: result.hash } })
    const channel = new BroadcastChannel('hueloom-comic-art')
    channel.postMessage(result.id)
    channel.close()
    tell((replace ? '已覆盖 ' : '已另存到图库 · ') + result.name)
  } catch (error) {
    if (error.name !== 'AbortError') tell(error.message)
  } finally {
    busy = false
    refresh()
  }
}

// 将图库写入和浏览器下载分开，避免静默改变目标。
$('export').onclick = () => {
  const content = panel('导出本张')
  const hint = document.createElement('small')
  hint.textContent = frame.source
    ? frame.name + ' · ' + frame.source.id + ' · 另存到原目录，保留原格式'
    : frame.name + ' · 覆盖时需重新选择导入原图'
  content.append(hint)
  if (frame.source)
    button(content, '另存为图库新图', () => saveSingle('copy')).className = 'primary'
  if (window.showSaveFilePicker)
    button(content, '另存为 PNG…', () => saveSingle('file'))
  button(content, '下载 PNG', () => {
    $('panel').close()
    output(false)
  })
  if (frame.source || window.showOpenFilePicker)
    button(content, '覆盖原图…', () => saveSingle('replace')).className = 'danger'
  else hint.textContent += ' · 此浏览器不支持系统文件授权，请使用桌面 Chrome 或 Edge'
}
window.onunhandledrejection = (e) => tell(e.reason.message)
window.onhashchange = fromGallery
book = (await openBook()) ?? {
  active: 0,
  projects: [blank()],
  custom: [],
  stars: [],
}
project = book.projects[book.active]
$('saved').dataset.state = 'saved'
$('saved').textContent = '✓ 已保存'
catalog()
await activate()
await fromGallery()
