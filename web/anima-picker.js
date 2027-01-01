// Native modal runs in its own document. Only activate on explicit opening.
const nonce=location.hash.slice(1)
const send=(type,text)=>parent.postMessage({source:'hueloom-anima-picker',nonce,type,text},location.origin)
const status=document.querySelector('#pickerStatus'), error=document.querySelector('#pickerError')
const rawFetch=window.fetch.bind(window)
window.fetch=(resource,options={})=>{
  const url=new URL(resource instanceof Request?resource.url:resource,location.href)
  const method=String(options.method||(resource instanceof Request?resource.method:'GET')).toUpperCase()
  if(url.origin!==location.origin||method!=='GET')return Promise.resolve(new Response('',{status:403}))
  if(url.pathname==='/anima-tools/favorites'||url.pathname==='/anima-tools/my-tags')
    return rawFetch(url,{headers:{'X-HueLoom-Selector':'read'},credentials:'omit',redirect:'error'})
  if(url.pathname==='/anima-picker/extensions/local/character_official_data.json')
    return rawFetch(url,{credentials:'omit',redirect:'error'})
  return Promise.resolve(new Response('',{status:404}))
}
document.addEventListener('click',event=>{
  if(event.target.closest('a[href], [data-action="copy-qq"]'))event.preventDefault()
},true)
// The installed selector dismisses on click (nested dialogs on pointerdown).
// Guard both without altering any third-party plugin file or submit handler.
let backdropPress=null,backdropReady=null
function nativeBackdrop(event){
  const nested=[...document.querySelectorAll('.anima-sel-dialog')].at(-1)
  if(nested)return nested.querySelector('.anima-sel-dialog-card').contains(event.target)?null:nested
  return event.target.matches?.('.anima-sel-overlay')?event.target:null
}
document.addEventListener('pointerdown',event=>{
  const target=nativeBackdrop(event)
  backdropReady=null
  backdropPress=target&&event.isPrimary&&event.button===0?{target,id:event.pointerId}:null
  if(target?.matches('.anima-sel-dialog')){event.preventDefault();event.stopImmediatePropagation()}
},true)
document.addEventListener('pointerup',event=>{
  const target=nativeBackdrop(event)
  backdropReady=backdropPress?.target===target&&backdropPress.id===event.pointerId?target:null
  backdropPress=null
},true)
document.addEventListener('pointercancel',()=>{backdropPress=backdropReady=null},true)
document.addEventListener('click',event=>{
  const target=nativeBackdrop(event)
  const valid=target&&target===backdropReady
  backdropReady=null
  if(!target)return
  if(!valid||target.matches('.anima-sel-dialog')){
    event.preventDefault()
    event.stopImmediatePropagation()
    if(valid)target.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true,cancelable:true}))
  }
},true)
document.querySelector('#pickerClose').onclick=()=>send('cancel')
async function start(){
  if(parent===window||! /^[a-f0-9]{32}$/.test(nonce))throw Error('invalid session')
  const base='/anima-picker/extensions/local/'
  const [{openBoxSelector},{characterSelector},{TAG_SELECTORS},{myTagsSelector}]=await Promise.all([
    import(base+'anima_gallery_selector.js'),import(base+'anima_character_selector.js'),
    import(base+'anima_tag_selectors.js'),import(base+'anima_my_tags.js')
  ])
  const [clothing,background,pose,...libraries]=TAG_SELECTORS
  const selectors=[characterSelector,clothing,pose,background,...libraries,myTagsSelector]
  for(let n=0;!myTagsSelector.ready()&&n<70;n++)await new Promise(resolve=>setTimeout(resolve,100))
  let opened=false,done=false
  const finish=(type,text)=>{if(!done){done=true;send(type,text)}}
  const observer=new MutationObserver(()=>{
    if(document.querySelector('.anima-sel-overlay')){opened=true;status.hidden=true}
    else if(opened)queueMicrotask(()=>{
      if(!document.querySelector('.anima-sel-overlay')){observer.disconnect();finish('cancel')}
    })
  })
  observer.observe(document.body,{childList:true})
  await openBoxSelector('Anima 提示词库',selectors,{text:'',picks:{}},box=>finish('apply',box.text))
  if(!document.querySelector('.anima-sel-overlay'))throw Error('selector unavailable')
}
start().catch(()=>{
  status.hidden=true;error.hidden=false
  error.querySelector('p').textContent='无法加载本机 Anima-Tools 选择器，请检查插件安装和版本。'
})
