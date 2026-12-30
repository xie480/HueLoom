// Native WebSocket presence avoids timer throttling in background tabs.
(() => {
  let socket = null, active = true, retry = null
  function connect() {
    if (!active || socket) return
    const ws = new WebSocket('ws://' + location.host + '/browser-presence')
    socket = ws
    ws.addEventListener('close', () => {
      if (socket !== ws) return
      socket = null
      if (active) retry = setTimeout(connect, 2000)
    })
  }
  window.addEventListener('pagehide', () => {
    active = false
    clearTimeout(retry)
    const previous = socket
    socket = null
    if (previous) previous.close()
  })
  window.addEventListener('pageshow', () => {
    active = true
    clearTimeout(retry)
    connect()
  })
  connect()
})()
