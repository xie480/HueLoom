// 漫画素材按原图像素保存，缩略图、编辑和导出共用同一绘制器。
export const groups = ['气泡', '文字', '拟声', '情绪', '特效', '旁白']
export const library = []
const ink = '#271f1e',
  red = '#b62e20'
export const fonts = [
  'Microsoft YaHei',
  'SimSun',
  'KaiTi',
  'SimHei',
  'FangSong',
  'Yu Gothic',
  'Meiryo',
  'Georgia',
  'Impact',
  'Arial',
]
export const effects =
  '漫画粗体 描边 立体 渐变 发光 故障 震动 手写 网点 夸张 双描边 阴影 弧形 波浪 倾斜 空心 竖排'.split(
    ' ',
  )
// 根据用途设置基准尺寸与排版，返回可序列化的图层模板。
export function preset(group, name, options = {}) {
  return {
    group,
    name,
    x: 0,
    y: 0,
    w: 320,
    h: 180,
    angle: 0,
    opacity: 100,
    fill: '#ffffff',
    stroke: ink,
    line: 4,
    color: ink,
    textLine: 0,
    textStroke: '#ffffff',
    size: 48,
    gap: 1,
    font: fonts[0],
    align: 'center',
    vertical: false,
    verticalOrder: 'rtl',
    effect: '漫画粗体',
    ...options,
  }
}
const bubbles =
  '椭圆 圆形 圆角 方框 云朵 思想 锯齿 爆炸 低语 虚线 双人 通讯 独白 竖长 胶囊 六角 菱形 波纹 尖叫 回声 斜框 破折'.split(
    ' ',
  )
for (const name of bubbles) {
  const vertical = name === '竖长'
  library.push(
    preset('气泡', name, {
      text: vertical ? '等等！' : '你好呀',
      w: vertical ? 160 : name === '圆形' ? 236 : 340,
      h: vertical ? 350 : name === '圆形' ? 236 : 200,
      vertical,
      tx: -0.26,
      ty: 0.77,
      tail: name !== '独白',
    }),
  )
}
// 细长的有机闭合气泡，不依赖随机抖动，尺寸和颜色仍可像普通气泡一样编辑。
library.push(
  preset('气泡', '手绘无尾', {
    text: '等等！',
    w: 168,
    h: 350,
    vertical: true,
    fill: '#cfe6bd',
    line: 4,
    tail: false,
    tx: -0.26,
    ty: 0.77,
  }),
)
for (const effect of effects)
  library.push(
    preset('文字', effect, {
      effect,
      text: '绘序',
      size: 100,
      vertical: effect === '竖排',
      color: red,
      stroke: effect === '空心' ? ink : '#ffffff',
      line: effect === '描边' ? 18 : 8,
      font: effect === '手写' ? 'KaiTi' : fonts[0],
    }),
  )
for (const [
  i,
  text,
] of '咚！ 啪！ 诶？ 呜呜 じーっ 轰隆 哒哒 咔嚓 沙沙 叮咚 嘘… 啾~ 哈哈 咕噜 嗖！ 嗯？ 呼—— 喵～ ドキッ キラキラ ガーン えっ しーん BANG POW Zzz WOW OOPS'
  .split(' ')
  .entries()) {
  library.push(
    preset('拟声', text, {
      text,
      size: 100,
      effect: effects[i % effects.length],
      angle: i % 2 ? -10 : 8,
      color: i % 3 ? red : ink,
      stroke: '#ffffff',
      line: 7,
    }),
  )
}
// 原创路径使用 100×100 局部坐标，开放路径只描线。
const marks = {
  汗滴: 'M50 5 Q15 53 19 69 A32 30 0 1 0 81 69 Q80 48 50 5Z M34 61 Q29 75 45 82',
  怒气: 'M8 37 Q39 40 37 8 M63 8 Q61 40 92 37 M8 63 Q39 60 37 92 M63 92 Q61 60 92 63',
  爱心: 'M50 91 C-48 20 29 -14 50 28 C71 -14 148 20 50 91Z',
  心碎: 'M45 88 C-40 24 25 -10 47 28 L34 48 49 57 39 73 M56 91 L68 55 53 44 67 16 C116 6 100 62 56 91Z',
  星光: 'M50 4 Q53 47 94 50 Q53 53 50 96 Q47 53 6 50 Q47 47 50 4Z',
  黑线: 'M15 9V54 M29 9V83 M43 9V66 M57 9V93 M71 9V74 M85 9V50',
  脸红: 'M9 67L26 34 M29 67L46 34 M49 67L66 34 M69 67L86 34',
  灵魂出窍:
    'M26 94 Q60 71 26 52 A32 27 0 1 1 78 48 Q92 90 26 94Z M40 25V36 M60 25V36',
  闪电: 'M60 5 L16 57 46 56 31 95 84 38 54 40 72 5Z',
  惊吓: 'M8 65L29 15 42 56 62 8 68 54 94 27',
  音符: 'M34 70V22L84 10V63 A13 10 0 1 1 75 54 V27L43 35V70 A14 11 0 1 1 34 60Z',
  困惑: 'M50 53 C50 28 82 55 53 69 C21 84 5 26 51 22 C93 19 103 78 48 90',
  哭泣: 'M19 12 Q10 40 14 77 Q26 99 36 77 L35 12 M65 12L64 77 Q74 99 86 77 Q90 40 81 12',
  猫耳: 'M9 66L13 16 41 45 Q50 41 59 45 L87 16 91 66',
  王冠: 'M18 80 L6 23 32 48 50 10 68 48 94 23 82 80Z M22 90H78',
  铃铛: 'M12 73 Q23 61 22 39 A28 28 0 0 1 78 39 Q77 61 88 73Z M40 83 Q50 99 60 83',
  气急: 'M8 86L25 60 A19 19 0 0 1 33 23 A18 18 0 0 1 68 22 A20 20 0 1 1 74 62Z',
  指向: 'M7 39H55V14L94 50 55 86V61H7Z',
  划掉: 'M16 16L84 84 M16 84L84 16',
  勾选: 'M7 51L36 80 92 15',
  震惊: 'M26 86L10 24 26 20Z M46 80L43 5 60 6Z M66 86L79 21 94 29Z',
  小花: 'M50 32 C7 -9 5 59 32 50 C-6 93 56 99 50 68 C92 106 99 42 68 50 C109 7 41 0 50 32Z',
  爪印: 'M22 74Q50 15 78 74 Q86 99 50 86 Q14 99 22 74Z M15 35V43 M38 15V26 M62 15V26 M85 35V43',
  蝴蝶结: 'M50 50 Q2 -18 8 52 Q1 118 50 50 Q98 118 92 52 Q98 -18 50 50Z',
}
// 返回绘制器实际使用的填充和描线参数，避免显示无效控件。
export function shapeControls(layer) {
  if (layer.group === '情绪')
    return { fill: marks[layer.name]?.includes('Z'), line: true }
  const solid = ['集中线', '放射光', '网点', '阴影', '闪光', '纸屑', '雪点', '花瓣', '边缘暗角']
  return { fill: false, line: layer.group !== '特效' || !solid.includes(layer.name) }
}

for (const name of Object.keys(marks))
  library.push(
    preset('情绪', name, {
      w: 164,
      h: 164,
      fill: name === '汗滴' ? '#83dcef' : '#ffbc74',
      stroke: ['怒气', '脸红', '爱心', '划掉'].includes(name) ? red : ink,
      line: 9,
    }),
  )
for (const text of ['？！', '？', '!!', '…', 'zzz', '囧'])
  library.push(preset('情绪', text, { text, size: 128, color: red }))
const scenes =
  '速度线 集中线 冲击波 闪光 网点 阴影 纸屑 花瓣 雨幕 雪点 斜线 格纹 放射光 竖漫线 气泡光 边缘暗角 漫画边框 取景框'.split(
    ' ',
  )
for (const name of scenes)
  library.push(
    preset('特效', name, {
      w: 660,
      h: 520,
      count: 24,
      stroke: ['雪点', '闪光', '气泡光'].includes(name)
        ? '#ffffff'
        : name === '花瓣'
          ? '#f6899e'
          : ink,
    }),
  )
for (const [name, text] of Object.entries({
  时间: '08:30',
  地点: '车站前',
  内心: '我想…',
  手机: '在吗？',
  旁白: '次日清晨',
  胶带: '备忘录',
  卷轴: '前情提要',
  贴纸: '限定！',
  标题: '第一幕',
  信笺: '致明天',
  字幕: '未完待续',
  印章: '完',
}))
  library.push(
    preset('旁白', name, {
      text,
      color: ['字幕', '内心'].includes(name) ? '#ffffff' : ink,
      h: 132,
      fill: '#fff2cd',
      angle: name === '贴纸' ? -8 : 0,
    }),
  )

// 将中心相对坐标转换成闭合气泡轮廓，返回 Path2D。
function outline(l) {
  const { name: n, w, h } = l,
    a = w / 2,
    b = h / 2,
    p = new Path2D()
  const spikes = {
    锯齿: [18, 0.78],
    爆炸: [11, 0.68],
    尖叫: [47, 0.8],
    波纹: [14, 0.93],
    贴纸: [12, 0.85],
  }[n]
  if (n === '手绘无尾') {
    // 归一化贝塞尔轮廓：偏斜圆尖、轻微起伏和圆钝底部；缩放后保持同一形状。
    p.moveTo(-0.23 * a, -0.99 * b)
    p.bezierCurveTo(0.09 * a, -0.98 * b, 0.54 * a, -0.9 * b, 0.78 * a, -0.67 * b)
    p.bezierCurveTo(0.97 * a, -0.45 * b, 0.91 * a, -0.27 * b, 0.94 * a, -0.03 * b)
    p.bezierCurveTo(1.0 * a, 0.25 * b, 0.96 * a, 0.56 * b, 0.72 * a, 0.76 * b)
    p.bezierCurveTo(0.49 * a, 0.97 * b, 0.05 * a, 1.0 * b, -0.25 * a, 0.94 * b)
    p.bezierCurveTo(-0.7 * a, 0.86 * b, -0.94 * a, 0.65 * b, -0.94 * a, 0.37 * b)
    p.bezierCurveTo(-0.95 * a, 0.15 * b, -0.83 * a, -0.06 * b, -0.9 * a, -0.31 * b)
    p.bezierCurveTo(-0.98 * a, -0.57 * b, -0.87 * a, -0.8 * b, -0.61 * a, -0.91 * b)
    p.bezierCurveTo(-0.43 * a, -0.99 * b, -0.32 * a, -1.0 * b, -0.23 * a, -0.99 * b)
    p.closePath()
  } else if (spikes) {
    const [count, r] = spikes
    for (let i = 0; i < count * 2; i++) {
      const t = (i * Math.PI) / count,
        k = i % 2 ? r : 1
      p.lineTo(a * k * Math.cos(t), b * k * Math.sin(t))
    }
    p.closePath()
  } else if (
    ['椭圆', '圆形', '思想', '低语', '虚线', '回声', '竖长', '印章'].includes(n)
  )
    p.ellipse(0, 0, a, b, 0, 0, Math.PI * 2)
  else if (n === '云朵' || n === '双人') {
    const count = n === '云朵' ? 11 : 4
    p.moveTo(a * 0.87, 0)
    for (let i = 1; i <= count; i++) {
      const t = (i * 2 * Math.PI) / count,
        u = t - Math.PI / count,
        k = n === '双人' ? 1.58 : 1.12
      p.quadraticCurveTo(
        a * k * Math.cos(u),
        b * k * Math.sin(u),
        a * 0.87 * Math.cos(t),
        b * 0.87 * Math.sin(t),
      )
    }
    p.closePath()
  } else {
    const points = {
      六角: [-1, 0, -0.7, -1, 0.7, -1, 1, 0, 0.7, 1, -0.7, 1],
      菱形: [0, -1, 1, 0, 0, 1, -1, 0],
      斜框: [-0.7, -1, 1, -1, 0.7, 1, -1, 1],
      通讯: [-1, -1, 0.7, -1, 1, -0.48, 1, 1, -0.7, 1, -1, 0.48],
      破折: [
        -1, -1, 1, -1, 0.86, -0.5, 1, 0, 0.86, 0.5, 1, 1, -1, 1, -0.86, 0.5, -1,
        0, -0.86, -0.5,
      ],
      地点: [-1, -1, 1, -1, 1, 1, -0.7, 1, -1, 0],
      标题: [-1, -1, 1, -1, 0.8, 0, 1, 1, -1, 1, -0.8, 0],
    }[n]
    if (points) {
      for (let i = 0; i < points.length; i += 2)
        p.lineTo(points[i] * a, points[i + 1] * b)
      p.closePath()
    } else
      p.roundRect(
        -a,
        -b,
        w,
        h,
        n === '胶囊' ? b : ['圆角', '手机', '时间'].includes(n) ? b * 0.35 : 0,
      )
  }
  return p
}
// 先画尾部再填充主体，盖住内部接缝。
function bubble(c, l) {
  const { name: n, w, h, line } = l,
    p = outline(l)
  if (n === '虚线' || n === '低语')
    c.setLineDash(n === '虚线' ? [line * 4, line * 2] : [1, line * 2])
  if (n === '内心' || n === '字幕') {
    c.fillStyle = l.stroke
  }
  if (n === '贴纸' || n === '独白') {
    const transform = c.getTransform()
    c.shadowOffsetX = line * 2 * Math.hypot(transform.a, transform.b)
    c.shadowOffsetY = c.shadowOffsetX
    c.shadowColor = l.stroke
  }
  if (line) c.stroke(p)
  if (l.tail) {
    const x = l.tx * w,
      y = l.ty * h,
      t = Math.atan2(y, x),
      r = Math.min(w, h) * 0.09
    c.beginPath()
    if (n === '思想') {
      for (const f of [0.74, 0.88, 1]) {
        const size = r * (1.4 - f)
        c.moveTo(x * f + size, y * f)
        c.arc(x * f, y * f, size, 0, 2 * Math.PI)
      }
    } else {
      const dx = r * Math.sin(t),
        dy = -r * Math.cos(t)
      c.moveTo(dx, dy)
      c.lineTo(x, y)
      c.lineTo(-dx, -dy)
    }
    c.fill()
    if (line) c.stroke()
  }
  c.shadowColor = 'transparent'
  c.fill(p)
  if (!line) return
  if (['回声', '卷轴', '印章'].includes(n)) {
    c.scale(0.91, 0.87)
    c.stroke(p)
  }
  if (l.group === '旁白') {
    c.beginPath()
    if (n === '手机')
      c.roundRect(-w * 0.14, -h * 0.42, w * 0.28, h * 0.04, line)
    if (n === '胶带')
      for (const s of [-1, 1])
        c.fillRect(s * w * 0.43 - w * 0.08, -h * 0.61, w * 0.16, h * 1.22)
    if (n === '信笺' || n === '时间') {
      c.moveTo(-w * 0.43, -h * 0.34)
      c.lineTo(w * 0.43, -h * 0.34)
    }
    if (n === '旁白') c.rect(-w * 0.47, -h * 0.41, w * 0.94, h * 0.82)
    c.stroke()
  }
}

// 以局部坐标生成确定性纹理，避免导出时随机改变图案位置。
function scene(c, l) {
  const { name: n, w, h, count } = l
  c.beginPath()
  c.rect(-w / 2, -h / 2, w, h)
  c.clip()
  c.fillStyle = l.stroke
  if (n === '边缘暗角') {
    const shade = c.createRadialGradient(0, 0, 0, 0, 0, Math.hypot(w, h) / 2)
    shade.addColorStop(0, l.stroke + '00')
    shade.addColorStop(0.6, l.stroke + '00')
    shade.addColorStop(1, l.stroke)
    c.fillStyle = shade
    c.fillRect(-w / 2, -h / 2, w, h)
    return
  }
  if (n === '漫画边框') {
    c.strokeRect(-w / 2, -h / 2, w, h)
    return
  }
  if (n === '取景框') {
    for (const s of [-1, 1])
      for (const t of [-1, 1]) {
        c.beginPath()
        c.moveTo(s * w * 0.32, t * h * 0.46)
        c.lineTo(s * w * 0.46, t * h * 0.46)
        c.lineTo(s * w * 0.46, t * h * 0.31)
        c.stroke()
      }
    return
  }
  for (let i = 0; i < count; i++) {
    const u = i / count,
      x = (u - 0.5) * w,
      y = (u - 0.5) * h,
      r = ((i * 71) % 97) / 97
    c.save()
    c.beginPath()
    if (['集中线', '放射光'].includes(n)) {
      c.scale(w, h)
      c.rotate(u * Math.PI * 2)
      c.moveTo(0.16 + r * 0.23, 0)
      c.lineTo(0.8, 0)
      c.lineTo(0.8, (n === '集中线' ? 0.75 : 3) / count)
      c.fill()
    } else if (n === '冲击波') {
      c.globalAlpha *= 1 - u
      c.ellipse(0, 0, (w * u) / 2, (h * u) / 2, 0, 0, Math.PI * 2)
      c.stroke()
    } else if (
      ['网点', '阴影', '格纹', '斜线', '速度线', '竖漫线'].includes(n)
    ) {
      if (n === '网点' || n === '阴影') {
        for (let j = 0; j < count; j++) {
          const radius =
            (Math.min(w, h) / count) * (n === '阴影' ? u * 0.54 : 0.22)
          c.moveTo(x + radius, (j / count - 0.5) * h)
          c.arc(x, (j / count - 0.5) * h, radius, 0, 2 * Math.PI)
        }
        c.fill()
      } else {
        if (n === '格纹' || n === '竖漫线') {
          c.moveTo(x, -h / 2)
          c.lineTo(x, h * (n === '格纹' ? 0.5 : r - 0.5))
        }
        if (n === '斜线') {
          c.moveTo(x * 2 - w / 2, -h / 2)
          c.lineTo(x * 2 + w / 2, h / 2)
        }
        if (n === '速度线' || n === '格纹') {
          c.moveTo(-w / 2, y)
          c.lineTo(w * (n === '格纹' ? 0.5 : r - 0.5), y)
        }
        c.stroke()
      }
    } else {
      c.translate(x, (r - 0.5) * h)
      c.rotate(i)
      const k = Math.min(w, h) * (0.01 + 0.038 * r)
      if (n === '闪光') {
        c.scale(k / 50, k / 50)
        c.translate(-50, -50)
        c.fill(new Path2D(marks.星光))
      }
      if (n === '纸屑') c.fillRect(0, 0, k, k / 2)
      if (n === '雨幕') {
        c.rotate(-i)
        c.moveTo(0, 0)
        c.lineTo(-k, k * 4)
        c.stroke()
      }
      if (n === '雪点' || n === '气泡光') {
        c.arc(0, 0, n === '雪点' ? k * 0.4 : k, 0, Math.PI * 2)
        if (n === '雪点') c.fill()
        else c.stroke()
      }
      if (n === '花瓣') {
        c.moveTo(0, 0)
        c.bezierCurveTo(k, -k, 2 * k, k, 0, k * 2)
        c.quadraticCurveTo(-k, k, 0, 0)
        c.fill()
      }
    }
    c.restore()
  }
}
// 按字符实测宽度分行，竖排支持两种列顺序，每列仍从上向下。
function lettering(c, l) {
  const { effect: e, vertical: v, size: s } = l
  // 旧工程没有列顺序字段时，保留从右往左的排版。
  const columnSign = l.verticalOrder === 'ltr' ? 1 : -1
  const boxed = l.group === '气泡' || l.group === '旁白'
  const pad = l.name === '菱形' ? 0.46 : boxed ? 0.69 : 0.92
  const width = (v ? l.h : l.w) * pad,
    height = (v ? l.w : l.h) * pad
  c.font =
    (e === '手写' ? 'italic ' : '') +
    (l.weight ?? (e === '手写' ? 500 : 900)) + ' ' +
    s +
    'px "' +
    l.font +
    '", "Microsoft YaHei", sans-serif'
  c.textBaseline = 'middle'
  c.textAlign = 'center'
  const rows = []
  const advance = s * 1.24
  for (const paragraph of l.text.split('\n')) {
    let row = { letters: [], length: 0 }
    rows.push(row)
    for (const ch of paragraph) {
      const step = (v ? s : c.measureText(ch).width) + l.gap
      if (row.length && row.length + step > width && boxed) {
        row = { letters: [], length: 0 }
        rows.push(row)
      }
      row.letters.push({ ch, step })
      row.length += step
    }
  }
  const scale = Math.min(
    1,
    height / (rows.length * advance),
    width / Math.max(1, ...rows.map((row) => row.length)),
  )
  c.scale(scale, scale)
  if (e === '倾斜' || e === '夸张') c.transform(1, 0, -0.21, 1, 0, 0)
  const color = l.color
  c.fillStyle = color
  if (e === '渐变') {
    const gradient = c.createLinearGradient(0, -s / 2, 0, s / 2)
    gradient.addColorStop(0, l.fill)
    gradient.addColorStop(1, color)
    c.fillStyle = gradient
  }
  if (e === '网点') {
    const tile = document.createElement('canvas')
    tile.width = tile.height = Math.max(4, Math.round(s / 10))
    const g = tile.getContext('2d')
    g.fillStyle = color
    g.beginPath()
    g.arc(tile.width / 2, tile.width / 2, tile.width * 0.43, 0, Math.PI * 2)
    g.fill()
    c.fillStyle = c.createPattern(tile, 'repeat')
  }
  for (const [index, row] of rows.entries()) {
    let offset =
      {
        left: -width / scale,
        center: -row.length,
        right: width / scale - row.length * 2,
      }[l.align] / 2
    const cross = (index - (rows.length - 1) / 2) * advance
    for (const [i, { ch, step }] of row.letters.entries()) {
      c.save()
      const center = offset + step / 2
      c.translate(v ? columnSign * cross : center, v ? center : cross)
      // Canvas 不提供竖排替换字形，长音符和括号需沿行进方向旋转。
      if (v && 'ー—…（）「」『』【】'.includes(ch)) c.rotate(Math.PI / 2)
      offset += step
      const t = (i + 0.5) / row.letters.length - 0.5
      if (e === '波浪') c.translate(0, Math.sin(i * 2) * s * 0.18)
      if (e === '弧形') {
        c.translate(0, t * t * s * 1.8)
        c.rotate(t)
      }
      if (e === '夸张') c.scale(1, 1.45 - Math.abs(t))
      if (e === '发光' || e === '阴影') {
        c.shadowColor = e === '发光' ? color : '#35253199'
        const transform = c.getTransform()
        c.shadowBlur = s * ((l.shadow ?? 15) / 100) * Math.hypot(transform.a, transform.b)
        if (e === '阴影') c.shadowOffsetY = c.shadowBlur * 0.7
      }
      const border = boxed ? l.textLine : l.line
      c.strokeStyle = boxed ? l.textStroke : l.stroke
      if (e === '立体' || e === '故障' || e === '震动') {
        c.save()
        for (const d of [-1, 1]) {
          c.fillStyle =
            e === '故障'
              ? d < 0
                ? '#10ccdc'
                : '#ff1763'
              : e === '震动'
                ? color + '66'
                : '#462134'
          c.fillText(ch, d * s * 0.09, e === '立体' ? s * 0.12 : 0)
        }
        c.restore()
      }
      if (e === '双描边') {
        c.save()
        c.lineWidth = border * 2.4
        c.strokeStyle = color
        if (border) c.strokeText(ch, 0, 0)
        c.restore()
      }
      if (border) {
        c.lineWidth = border
        c.strokeText(ch, 0, 0)
      }
      if (e !== '空心') c.fillText(ch, 0, 0)
      c.restore()
    }
  }
}
// 调用方负责视口变换和位图解码，此处只绘制单层。
export function draw(c, l, bitmap) {
  if (l.hidden) return
  c.save()
  c.translate(l.x, l.y)
  c.rotate((l.angle * Math.PI) / 180)
  c.globalAlpha = l.opacity / 100
  c.lineJoin = c.lineCap = 'round'
  c.strokeStyle = l.stroke
  c.fillStyle = l.fill
  c.lineWidth = l.line || 0.01
  if (bitmap) c.drawImage(bitmap, -l.w / 2, -l.h / 2, l.w, l.h)
  else if (l.group === '特效') scene(c, l)
  else if (marks[l.name] && l.group === '情绪') {
    c.scale(l.w / 100, l.h / 100)
    c.lineWidth = (l.line * 100) / Math.min(l.w, l.h) || 0.01
    const path = new Path2D(marks[l.name])
    if (marks[l.name].includes('Z')) c.fill(path)
    if (l.line) c.stroke(path)
  } else if ('text' in l) {
    if (l.group === '气泡' || l.group === '旁白') {
      c.save()
      bubble(c, l)
      c.restore()
    }
    lettering(c, l)
  }
  c.restore()
}

// 在留白缓冲区测量实际着色像素，涵盖偏心路径、气泡尾尖和旋转文字。
// 只缩放预览副本，画布与导出继续使用原始坐标。
export function thumbnail(item) {
  const side = 456
  const buffer = document.createElement('canvas')
  buffer.width = buffer.height = side
  const c = buffer.getContext('2d', { willReadFrequently: true })
  const span = Math.max(item.w, item.h,
    item.tail ? Math.abs(item.tx * item.w) : 0,
    item.tail ? Math.abs(item.ty * item.h) : 0)
  const scale = side * 0.4 / span
  c.translate(side / 2, side / 2)
  c.scale(scale, scale)
  draw(c, { ...item, x: 0, y: 0 })
  const pixels = c.getImageData(0, 0, side, side).data
  let left = side, top = side, right = -1, bottom = -1
  for (let i = 3; i < pixels.length; i += 4) {
    if (!pixels[i]) continue
    const pixel = i >> 2
    const x = pixel % side
    const y = Math.floor(pixel / side)
    left = Math.min(x, left)
    right = Math.max(x, right)
    top = Math.min(y, top)
    bottom = y
  }
  const icon = document.createElement('canvas')
  icon.width = 180
  icon.height = 128
  if (right < 0) return icon
  const width = right - left + 1
  const height = bottom - top + 1
  const inset = 10
  const k = Math.min((icon.width - inset * 2) / width, (icon.height - inset * 2) / height)
  icon.getContext('2d').drawImage(buffer, left, top, width, height,
    (icon.width - width * k) / 2, (icon.height - height * k) / 2, width * k, height * k)
  return icon
}

// 预览字体、字效和轮廓时复用实际排字器，缩短示例以适配窄栏。
export function sample(canvas, layer) {
  const c = canvas.getContext('2d')
  canvas.width = 480
  canvas.height = 120
  c.translate(240, 60)
  const k = 58 / layer.size
  c.scale(k, k)
  c.lineJoin = 'round'
  lettering(c, {
    ...layer, w: 440 / k, h: 108 / k, align: 'center',
    text: Array.from(layer.text.trim() || '绘序 Aa').slice(0, 6).join(''),
  })
}
