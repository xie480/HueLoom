// 绘序工作台及漫画编辑器共用的确认、输入与提示对话框。
(() => {
  // Only an uninterrupted press/release on the backdrop counts as dismissal.
  // Wait for click before closing so the same gesture cannot activate the page below.
  function bindBackdrop(dialog, dismiss=()=>dialog.close()) {
    let pointer=null, ready=false
    const outside=event=>{
      const b=dialog.getBoundingClientRect()
      return event.target===dialog && (event.clientX<b.left||event.clientX>b.right||event.clientY<b.top||event.clientY>b.bottom)
    }
    dialog.addEventListener('pointerdown',event=>{
      pointer=event.isPrimary&&event.button===0&&outside(event)?event.pointerId:null
      ready=false
    },true)
    dialog.addEventListener('pointerup',event=>{
      ready=pointer!==null&&event.pointerId===pointer&&outside(event)
      pointer=null
    },true)
    dialog.addEventListener('pointercancel',()=>{pointer=null;ready=false},true)
    dialog.addEventListener('click',event=>{
      const close=ready&&dialog.open&&outside(event)
      ready=false
      if(!close)return
      event.preventDefault()
      event.stopImmediatePropagation()
      dismiss()
    },true)
  }
  const dialog = document.createElement('dialog')
  dialog.id = 'hue-dialog'
  dialog.setAttribute('aria-labelledby', 'hue-dialog-title')
  dialog.setAttribute('aria-describedby', 'hue-dialog-message')
  dialog.innerHTML = `
    <form class="hue-dialog-form">
      <div class="hue-dialog-heading">
        <span class="hue-dialog-icon" aria-hidden="true"></span>
        <h2 id="hue-dialog-title"></h2>
      </div>
      <p id="hue-dialog-message"></p>
      <label id="hue-dialog-input-row" hidden>输入内容
        <input id="hue-dialog-input" type="text" autocomplete="off">
      </label>
      <p id="hue-dialog-input-error" role="alert" hidden></p>
      <div class="hue-dialog-actions">
        <button type="button" id="hue-dialog-cancel">取消</button>
        <button type="button" id="hue-dialog-alternative" hidden>保留</button>
        <button type="submit" id="hue-dialog-confirm" class="primary">确认</button>
      </div>
    </form>`
  document.body.append(dialog)
  const title = dialog.querySelector('#hue-dialog-title')
  const message = dialog.querySelector('#hue-dialog-message')
  const input = dialog.querySelector('#hue-dialog-input')
  const inputRow = dialog.querySelector('#hue-dialog-input-row')
  const inputError = dialog.querySelector('#hue-dialog-input-error')
  const cancel = dialog.querySelector('#hue-dialog-cancel')
  const confirm = dialog.querySelector('#hue-dialog-confirm')
  const alternative = dialog.querySelector('#hue-dialog-alternative')
  const icon = dialog.querySelector('.hue-dialog-icon')
  const queue = []
  let active = null

  // 逐个显示请求，避免并发提醒覆盖尚未完成的选择。
  function showNext() {
    if (active || !queue.length) return
    active = queue.shift()
    const { kind, text, options } = active
    dialog.dataset.kind = kind
    dialog.dataset.tone = options.danger ? 'danger' : 'normal'
    dialog.setAttribute('role', kind === 'prompt' ? 'dialog' : 'alertdialog')
    title.textContent = options.title || (kind === 'prompt' ? '输入内容' : kind === 'alert' ? '操作提示' : '确认操作')
    message.textContent = String(text ?? '')
    icon.textContent = options.danger ? '!' : kind === 'prompt' ? '✎' : kind === 'alert' ? 'i' : '?'
    inputRow.hidden = kind !== 'prompt'
    input.value = String(options.value ?? '')
    input.placeholder = options.placeholder || ''
    input.readOnly = false
    confirm.disabled = cancel.disabled = false
    clearInputError()
    cancel.hidden = kind === 'alert'
    alternative.hidden = kind !== 'choose'
    alternative.textContent = options.alternativeLabel || '保留'
    confirm.textContent = options.confirmLabel || (kind === 'alert' ? '知道了' : '确认')
    dialog.showModal()
    // 取消是确认操作的安全默认焦点；输入框则允许直接键入。
    if (kind === 'prompt') {
      input.focus()
      input.select()
    } else if (kind === 'choose') {
      alternative.focus()
    } else if (kind === 'confirm') {
      cancel.focus()
    } else {
      confirm.focus()
    }
  }

  // 结束当前选择。只有明确提交才返回 true；取消和 Esc 一律不授权。
  function finish(accepted) {
    if (!active) return
    const { kind, resolve } = active
    const result = kind === 'prompt' ? (accepted ? input.value : null) : kind === 'choose' ? (accepted === true ? 'confirm' : accepted === 'alternative' ? 'alternative' : null) : accepted
    active = null
    dialog.close()
    resolve(result)
    showNext()
  }

  // 将调用方请求加入队列，保持原生确认与输入的返回值语义。
  function request(kind, text, options = {}) {
    return new Promise(resolve => {
      queue.push({ kind, text, options, resolve })
      showNext()
    })
  }

  function clearInputError() {
    inputError.hidden = true
    inputError.textContent = ''
    input.removeAttribute('aria-invalid')
    input.removeAttribute('aria-describedby')
  }

  input.addEventListener('input',()=>{
    if(active)active.dismissArmed=false
    clearInputError()
  })
  bindBackdrop(dialog,()=>{
    if(!active||active.pending)return
    if(active.kind==='prompt'&&input.value!==String(active.options.value??'')&&!active.dismissArmed){
      active.dismissArmed=true
      inputError.textContent='输入尚未提交，再次点击空白处将取消。'
      inputError.hidden=false
      return
    }
    finish(false)
  })
  dialog.querySelector('form').addEventListener('submit', async event => {
    event.preventDefault()
    if (!active || active.pending) return
    const current = active
    if (current.kind === 'prompt' && current.options.onSubmit) {
      current.pending = true
      input.readOnly = confirm.disabled = cancel.disabled = true
      clearInputError()
      try {
        await current.options.onSubmit(input.value)
      } catch (error) {
        current.pending = false
        input.readOnly = confirm.disabled = cancel.disabled = false
        inputError.textContent = error.message || String(error)
        inputError.hidden = false
        input.setAttribute('aria-invalid', 'true')
        input.setAttribute('aria-describedby', inputError.id)
        input.focus()
        return
      }
      current.pending = false
      input.readOnly = confirm.disabled = cancel.disabled = false
    }
    finish(true)
  })
  cancel.addEventListener('click', () => { if (!active?.pending) finish(false) })
  alternative.addEventListener('click', () => finish('alternative'))
  dialog.addEventListener('cancel', event => {
    event.preventDefault()
    if (!active?.pending) finish(false)
  })

  // 外部页面只使用这些异步方法，不直接操作对话框节点。
  window.HueDialog = Object.freeze({
    confirm: (text, options) => request('confirm', text, options),
    choose: (text, options) => request('choose', text, options),
    prompt: (text, options) => request('prompt', text, options),
    alert: (text, options) => request('alert', text, options),
    isOpen: () => dialog.open,
    bindBackdrop,
  })
})()
