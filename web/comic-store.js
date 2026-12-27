// 单个浏览器来源保存工程索引和不可变图片副本。事务版本避免多标签互相覆盖。
let db,
  revision = 0
const table = 'drafts'
// 生成不依赖用户文件名的本地素材与工程标识。
export const uid = () => crypto.randomUUID()
const maxPixels = 16000000,
  maxSide = 8192,
  maxBytes = 40 * 1024 * 1024

// 将 IndexedDB 请求转换为可等待的结果，保留原始错误。
function result(request) {
  return new Promise((resolve, reject) => {
    request.onsuccess = () => resolve(request.result)
    request.onerror = () => reject(request.error)
  })
}
// 打开当前来源的工程库，返回上次使用的工程集合。
export async function openBook() {
  const request = indexedDB.open('HueLoom-comic', 1)
  request.onupgradeneeded = () => request.result.createObjectStore(table)
  db = await result(request)
  const saved = await read('book')
  revision = saved?.revision ?? 0
  return saved?.book
}
// 按内部标识读取图片或工程，不接受文件路径。
export function read(id) {
  return result(db.transaction(table).objectStore(table).get(id))
}
// 事务内先检查旧版本，再提交结构化快照。调用者串行等待保存。
export async function save(book, images = []) {
  const tx = db.transaction(table, 'readwrite')
  const store = tx.objectStore(table)
  const done = new Promise((resolve, reject) => {
    tx.oncomplete = resolve
    tx.onabort = () => reject(tx.error)
  })
  const old = await result(store.get('book'))
  if ((old?.revision ?? 0) !== revision)
    throw Error('其他窗口已更新工程，请刷新后继续')
  for (const [id, blob] of images) store.add(blob, id)
  store.put({ book, revision: revision + 1 }, 'book')
  await done
  revision++
}
// 限制解码尺寸，避免高分辨率素材撑满显存与系统内存。
function checkSize(w, h) {
  if (!(w > 0 && h > 0 && w <= maxSide && h <= maxSide && w * h <= maxPixels))
    throw Error('单图限 1600 万像素，最长边 8192 px')
}
// 仅接受基础矢量元素和静态属性，不将 SVG 注入页面，不允许任何资源引用。
async function vector(file) {
  if (file.size > 256 * 1024) throw Error('SVG 限 256 KB')
  const raw = await file.text()
  const invalid = Error('SVG 仅支持基础图形和静态颜色，不能含脚本、样式或引用')
  if (/<!|<\?(?!xml\s)/i.test(raw)) throw invalid
  const xml = new DOMParser().parseFromString(raw, 'image/svg+xml')
  const root = xml.documentElement
  if (
    root.tagName !== 'svg' ||
    root.namespaceURI !== 'http://www.w3.org/2000/svg' ||
    xml.querySelectorAll('*').length > 1000
  )
    throw invalid
  for (const el of xml.querySelectorAll('*')) {
    if (
      !/^(svg|g|path|rect|circle|ellipse|line|polyline|polygon)$/.test(
        el.tagName,
      ) ||
      el.namespaceURI !== root.namespaceURI
    )
      throw invalid
    for (const { name, value } of el.attributes) {
      if (name === 'xmlns' && value === root.namespaceURI) continue
      if (
        !/^(viewBox|width|height|x|y|x1|x2|y1|y2|d|points|cx|cy|r|rx|ry|opacity|fill|fill-rule|stroke|stroke-width|stroke-linecap|stroke-linejoin|transform)$/.test(
          name,
        )
      )
        throw invalid
      if (!/^[\w\s.,#%()+-]*$/.test(value) || /url\s*\(/i.test(value))
        throw invalid
    }
  }
  const box = root.viewBox.baseVal
  const w = Math.ceil(root.width.baseVal.value || box.width),
    h = Math.ceil(root.height.baseVal.value || box.height)
  checkSize(w, h)
  root.setAttribute('width', w)
  root.setAttribute('height', h)
  const url = URL.createObjectURL(
    new Blob([new XMLSerializer().serializeToString(root)], {
      type: 'image/svg+xml',
    }),
  )
  try {
    const img = new Image()
    img.src = url
    await img.decode()
    const canvas = document.createElement('canvas')
    canvas.width = w
    canvas.height = h
    canvas.getContext('2d').drawImage(img, 0, 0)
    return await png(canvas)
  } finally {
    URL.revokeObjectURL(url)
  }
}
// 用文件签名限制位图解码类型，SVG 只在显式导入素材时允许。
export async function prepare(file, sticker) {
  if (file.size > maxBytes) throw Error('图片不能超过 40 MB')
  const data = new Uint8Array(await file.slice(0, 32).arrayBuffer())
  const prefix = String.fromCharCode(...data)
  let blob = file
  if (sticker && file.name?.toLowerCase().endsWith('.svg'))
    blob = await vector(file)
  else if (prefix.startsWith('\x89PNG\r\n\x1a\n')) {
    const view = new DataView(data.buffer)
    checkSize(view.getUint32(16), view.getUint32(20))
  } else if (
    !prefix.startsWith('\xff\xd8\xff') &&
    !/^RIFF....WEBP/s.test(prefix)
  )
    throw Error('请选择 PNG、JPEG 或 WebP 图片')
  // File 可能仍指向用户磁盘，显式快照后再解码和入库。
  if (blob instanceof File)
    blob = new Blob([await blob.arrayBuffer()], { type: blob.type })
  const image = await createImageBitmap(blob)
  try {
    const { width: w, height: h } = image
    checkSize(w, h)
    const mini = document.createElement('canvas')
    mini.width = 112
    mini.height = 100
    const k = Math.min(112 / w, 100 / h)
    mini
      .getContext('2d')
      .drawImage(image, (112 - w * k) / 2, (100 - h * k) / 2, w * k, h * k)
    return { blob, w, h, thumb: mini.toDataURL() }
  } finally {
    image.close()
  }
}
// 输出无损 PNG，编码失败时明确提示。
export function png(canvas) {
  return new Promise((resolve, reject) =>
    canvas.toBlob(
      (blob) => (blob ? resolve(blob) : reject(Error('PNG 编码失败'))),
      'image/png',
    ),
  )
}
