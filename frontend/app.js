import {TextBuffer} from './text_buffer.mjs'
import {templateManager} from './templates.js'
import {DiagnosticTrace,reasons} from './segment.mjs'
import {Stabilizer} from './stability.mjs'
const $=id=>document.getElementById(id)
const el=(tag,text)=>Object.assign(document.createElement(tag),{textContent:text??''})
function message(s){$('notice').textContent=s}
async function action(fn){try{return await fn()}catch(e){message(e.message)}}
function on(id,fn,type='click'){$(id).addEventListener(type,()=>action(fn))}
async function api(path,method='GET',data){
  const blob=data instanceof Blob
  const response=await fetch('/api/'+path,{method,body:data===undefined?undefined:blob?data:JSON.stringify(data),
    headers:data===undefined||blob?{}:{'Content-Type':'application/json'}})
  const result=await response.json()
  if(!response.ok)throw Object.assign(Error(typeof result.detail==='string'?result.detail:JSON.stringify(result.detail)),{status:response.status})
  return result
}
function options(id,items,keep=true){
  const node=$(id),old=node.value
  node.replaceChildren(...items.map(v=>new Option(v,v)))
  if(keep&&items.includes(old))node.value=old
}
function table(parent,headers,rows){
  const box=el('div'),t=el('table'),h=t.createTHead().insertRow()
  box.className='tablebox'
  headers.forEach(x=>h.append(el('th',x)))
  const body=t.createTBody()
  rows.forEach(row=>{const tr=body.insertRow();row.forEach(v=>{const td=tr.insertCell();v instanceof Node?td.append(v):td.textContent=v??'—'})})
  box.append(t);parent.append(box)
}
function button(title,fn){const b=el('button',title);b.onclick=()=>action(fn);return b}
const names={live:'Таних',learn:'Сурах',practice:'Дасгал',data:'Өгөгдөл ба модел',research:'Судалгаа'}
let page='live',state,history,stream=null,generation=0,inflight=false,lastLabel=null,frames=null,exercise=null,attempt='',textResult=null,textVersion=0
let recordingId=null,saving=false,captureStarted=0,captureTimer
let timing={},timingN=0,lastTime=0,cameraFPS=null,cameraStart=null,lastScores=[],practiceEvidence={}
const buffer=new TextBuffer()
const stable=new Stabilizer(),video=document.querySelector('.stage video'),capture=el('canvas')
const segment=new DiagnosticTrace()
const manager=templateManager({api,action,refresh,stream:()=>stream,cards:()=>state.cards,draw})
let roles={}
let templateCount=0
const lines=[[0,1,2,3,4],[0,5,6,7,8],[5,9,13,17,0],[9,10,11,12],[13,14,15,16],[17,18,19,20]]
const kind={static:'Статик',dynamic:'Хөдөлгөөнт — дараагийн шат',unverified:'Баталгаажаагүй'}
for(const [key,title] of Object.entries(names)){
  const b=button(title,()=>navigate(key));b.dataset.key=key;document.querySelector('nav').append(b)
}
async function navigate(key){
  if(frames&&key!==page)throw Error('Бичлэгээ дуусгана уу.')
  if(exercise&&key!==page)throw Error('Дасгалаа дуусгана уу.')
  page=key;stable.reset();segment.reset();lastLabel=null;message('');$('heading').textContent=names[key]
  document.querySelectorAll('.page').forEach(p=>p.hidden=p.dataset.page!==key)
  document.querySelectorAll('nav button').forEach(b=>b.setAttribute('aria-current',b.dataset.key===key?'page':'false'))
  $('workspace').hidden=key==='research'
  if(key==='research'){stop();await dashboard()}
  if(key==='learn')renderCard()
}
async function refresh(){
  state=await api('state')
  const labels=Object.keys(state.cards),models=Object.keys(state.report.models??{})
  templateCount=await manager.load()
  options('model',['template',...models])
  $('model').options[0].textContent='Загвараар таних'
  modelStatus()
  options('collectLabel',[...labels.filter(l=>state.cards[l].kind==='static'),'unknown'])
  options('participants',[...new Set(state.recordings.map(r=>r.participant_id))])
  roles=await api('calibration/roles')
  for(const id of ['profilePerson','calPerson'])options(id,[...new Set(state.recordings.map(r=>r.participant_id))])
  options('calLabel',labels.filter(l=>state.cards[l].kind==='static'))
  options('sessions',[...new Set(state.recordings.map(r=>r.session_id))])
  $('corpusStats').textContent=state.corpus.lines+' мөр · '+state.corpus.words+' ялгаатай үг'
  const stats=await api('corpus?compact=true')
  $('frequencies').textContent=Object.entries(stats).filter(([,v])=>typeof v==='object').map(([k,v])=>k+' · '+Object.entries(v).sort((a,b)=>b[1]-a[1]).slice(0,10).map(([w,n])=>w+' ('+n+')').join(', ')).join('\n')
  history=await api('research');filterCards();collectCard();recordList()
}
function card(node,l,large){
  node.replaceChildren()
  if(!l){node.append(el('p','Тохирох үсэг алга.'));return}
  const c=state.cards[l]
  if(large){const title=el('div',l);title.className='letter';node.append(title)}
  node.append(el('small',[kind[c.kind],c.hands&&c.hands+' гар'].filter(Boolean).join(' · ')))
  if(c.asset){
    const media=el(/\.(mp4|webm)$/i.test(c.asset)?'video':'img')
    media.src=c.asset;media.controls=true;media.alt=l+' үсгийн лавлагаа'
    media.onerror=()=>media.replaceWith(el('p','Лавлах файл олдсонгүй.'));node.append(media)
  }else node.append(el('small','Дотоод лавлах зураг, видео алга.'))
  if(c.source){const a=el('a','Эх сурвалж ↗');a.href=c.source;a.target='_blank';a.rel='noopener';node.append(a)}
  node.append(el('p',c.description),el('small','Жишээ үг · '+c.examples.join(', ')))
  if(large){const r=history.practice.filter(r=>r.target===l)
    node.append(el('small',r.length?'Дасгал '+r.length+' · зөв '+r.filter(x=>x.baseline.exact).length:'Дасгал хийгээгүй'))}
}
function filterCards(){
  const s=$('search').value.trim().toUpperCase(),f=$('filter').value
  options('cardSelect',Object.keys(state.cards).filter(k=>(!f||state.cards[k].kind===f)&&[k,...state.cards[k].examples].some(x=>x.toUpperCase().includes(s))))
  renderCard()
}
function renderCard(){card($('learnCard'),$('cardSelect').value,true)}
function collectCard(){
  const label=$('collectLabel').value,node=$('collectCard')
  $('staticGrid').replaceChildren(...Object.keys(state.cards).filter(l=>state.cards[l].kind==='static').map(l=>{
    const status=manager.coverage(l),b=button(l+' · '+status,()=>{if(!frames){$('collectLabel').value=l;collectCard()}})
    b.setAttribute('aria-pressed',String(l===label));b.disabled=!!frames;return b
  }))
  $('guided').disabled=label==='unknown'||!!frames
  if(label==='unknown'){node.textContent='Саармаг эсвэл дэмжигдээгүй дохио · зөвхөн үнэлгээнд';return}
  node.replaceChildren(el('p',label+' · '+manager.coverage(label)+' · '+manager.count(label)+' загвар'))
  const url=manager.reference(label)
  if(url){
    const video=el('video');video.src=url;video.controls=true;video.preload='none';video.style.maxWidth='100%';video.setAttribute('aria-label',label+' · MNSL')
    const a=el('a','MNSL · Эх бичлэг ↗');a.href=url;a.target='_blank';a.rel='noopener';node.append(video,a)
  }
}
on('nextStatic',()=>{
  if(frames)return
  const labels=Object.keys(state.cards).filter(l=>state.cards[l].kind==='static'),start=labels.indexOf($('collectLabel').value)+1
  const ordered=[...labels.slice(start),...labels.slice(0,start)]
  $('collectLabel').value=ordered.find(l=>!manager.activeLabel(l))??ordered[0];collectCard()
})

for(const [id,event] of [['search','input'],['filter','change']])on(id,filterCards,event)
on('cardSelect',renderCard,'change');on('collectLabel',collectCard,'change')
for(const [id,d] of [['prev',-1],['next',1]])on(id,()=>{const s=$('cardSelect');if(s.length)s.selectedIndex=(s.selectedIndex+d+s.length)%s.length;renderCard()})
on('upload',async()=>{const f=$('upload').files[0];if(!f)return;await api('reference/'+encodeURIComponent($('cardSelect').value),'PUT',f);await refresh()},'change')
function recordList(){
  const node=$('recordings');node.replaceChildren()
  if(!state.recordings.length){node.append(el('p','Эхний бичлэгээ цуглуулна уу.'));return}
  table(node,['Сонгох','Хуваалт','Үсэг','Оролцогч','Сесс','Кадр','',''],state.recordings.map(r=>[Object.assign(el('input'),{type:'checkbox',value:r.recording_id,ariaLabel:r.label+' '+r.recording_id}),roles[r.recording_id]??'—',r.label,r.participant_id,r.session_id,r.frames,button('Шалгах',()=>inspect(r.recording_id)),button('Загвар үүсгэх',async()=>{const t=await api('templates/recording/'+r.recording_id,'POST');await refresh();$('tLabel').value=t.label;$('tLabel').dispatchEvent(new Event('change'));await manager.inspect(t.id)})]))
}
for(const id of ['profile','profilePerson'])on(id,()=>{segment.reset();stable.reset();manager.live(null,null);$('prediction').textContent='—'},'change')
on('batchRun',async()=>{
  const ids=[...document.querySelectorAll('#recordings input:checked')].map(x=>x.value)
  if(!ids.length)throw Error('Бичлэг сонгоно уу.')
  const action=$('batchAction').value
  if(action==='approve'&&!confirm('Сонгосон бичлэг бүрийн гарын байрлал, үсгийг шалгасан уу?'))return
  $('batchResult').textContent=JSON.stringify(await api('calibration/batch','POST',{ids,action}),null,2)
  await refresh()
})
on('calRun',async()=>{
  const report=await api('calibration/compare?participant='+encodeURIComponent($('calPerson').value),'POST')
  $('batchResult').textContent=JSON.stringify({counts:report.counts,skipped:report.skipped,thresholds:report.thresholds},null,2)
})
for(const [id,action] of [['calApply','apply'],['calRestore','restore']])on(id,async()=>{
  const q=new URLSearchParams({action,participant:$('calPerson').value,label:$('calLabel').value,threshold:$('calThreshold').value,margin:$('calMargin').value})
  $('batchResult').textContent=JSON.stringify(await api('calibration/settings?'+q,'POST'),null,2);segment.reset()
})
async function inspect(id){
  const node=$('samples');node.replaceChildren()
  const rows=await api('recordings/'+id)
  async function remove(suffix){
    if(!confirm('Сонгосон өгөгдлийг устгах уу?'))return
    await api('recordings/'+id+suffix,'DELETE');await refresh();await inspect(id)
  }
  if(!rows.length)return
  node.append(el('h2',rows[0].label+' · '+id),button('Бичлэг устгах',()=>remove('')))
  table(node,['Кадр','Цаг','Чанар','Цэгүүд',''],rows.map(r=>{
    const preview=el('canvas');preview.width=140;preview.height=90;draw(preview,JSON.parse(r.original))
    return [r.frame_index,r.timestamp,r.quality_status,preview,button('Устгах',()=>remove('?sample='+r.sample_id))]
  }))
}
function draw(canvas,hands){
  const ctx=canvas.getContext('2d'),w=canvas.width,h=canvas.height
  ctx.clearRect(0,0,w,h);ctx.lineWidth=2;ctx.strokeStyle='#43dca5';ctx.fillStyle='#ffe5ae'
  for(const {points} of hands){
    for(const chain of lines){ctx.beginPath();chain.forEach((i,j)=>ctx[j?'lineTo':'moveTo'](points[i][0]*w,points[i][1]*h));ctx.stroke()}
    points.forEach(([x,y])=>{ctx.beginPath();ctx.arc(x*w,y*h,2.5,0,2*Math.PI);ctx.fill()})
  }
}
function stop(){
  generation++;stream?.getTracks().forEach(t=>t.stop());stream=null;video.srcObject=null
  $('power').textContent='Камер асаах';$('cameraState').textContent='Камер унтарсан'
  $('telemetry').textContent='';lastLabel=null;stable.reset();draw($('overlay'),[])
  manager.live(null,null);for(const id of ['candidate','similarity','rejection'])$(id).textContent='—';$('prediction').textContent='—';$('certainty').textContent='Камер унтарсан';$('alternatives').textContent='';$('stability').value=0
}
async function camera(){
  if(stream){stop();return}
  if(!navigator.mediaDevices)throw Error('Камер ашиглахын тулд localhost хаягаар нээнэ үү.')
  try{stream=await navigator.mediaDevices.getUserMedia({audio:false,video:{width:{ideal:640},height:{ideal:480}}})
    video.srcObject=stream;await video.play()
  }catch(e){stop();throw Error('Камер нээгдсэнгүй. Холболт болон браузерын зөвшөөрлийг шалгана уу. '+e.name)}
  capture.width=640;capture.height=Math.round(640*video.videoHeight/video.videoWidth)
  $('overlay').width=capture.width;$('overlay').height=capture.height
  document.querySelector('.stage').style.aspectRatio=capture.width+'/'+capture.height
  $('power').textContent='Камер унтраах';$('cameraState').textContent='';message('')
  segment.reset();lastTime=performance.now();timing={};timingN=0;cameraFPS=null;cameraStart=null
  const id=++generation
  function countCamera(now,meta){
    if(id!==generation)return
    if(!cameraStart)cameraStart=[now,meta.presentedFrames]
    else if(now-cameraStart[0]>=500)cameraFPS=1000*(meta.presentedFrames-cameraStart[1])/(now-cameraStart[0])
    video.requestVideoFrameCallback(countCamera)
  }
  video.requestVideoFrameCallback?.(countCamera);loop(id)
}
on('power',camera)
function modelStatus(){$('modelStatus').textContent=selected()==='template'?'Идэвхтэй загвар · '+templateCount:'Модел · '+selected()}
function selected(){return $('model').value==='—'?'':$('model').value}
async function loop(id){
  if(id!==generation||!stream)return
  if(inflight){setTimeout(()=>loop(id),60);return}
  inflight=true
  try{
    const start=performance.now()
    capture.getContext('2d').drawImage(video,0,0,capture.width,capture.height)
    const blob=await new Promise(resolve=>capture.toBlob(resolve,'image/jpeg',.76))
    const mode=selected(),view=page,streamId=segment.id
    const r=await api('frame?model='+encodeURIComponent(mode)+'&profile='+$('profile').value+'&participant='+encodeURIComponent($('profilePerson').value)+'&stream_id='+streamId+'&t='+start/1000,'POST',blob)
    if(id!==generation||mode!==selected()||view!==page||streamId!==segment.id){setTimeout(()=>loop(id),60);return}
    const now=performance.now(),fps=1000/Math.max(1,now-lastTime);lastTime=now
    const measures={fps,webcam_fps:cameraFPS,landmark_ms:r.landmark_ms,classification_ms:r.classification_ms,end_to_end_ms:now-start}
    timingN++;for(const [k,v] of Object.entries(measures))if(Number.isFinite(v))timing[k]=(timing[k]??0)+(v-(timing[k]??0))/timingN
    draw($('overlay'),r.hands)
    let best=r.scores[0],status
    if(r.scale==='similarity'){
      const result=r.template
      segment.add(start/1000,r.hands,result)
      lastLabel=result.confirmed?.label??null
      status={append:result.label,ratio:result.progress}
      best=result.leading
      $('candidate').textContent=best?.label??'—'
      $('similarity').textContent=best?.score.toFixed(3)??'—'
      $('certainty').textContent=result.label?'Үсэг баталгаажлаа':reasons[result.reason]??'Үсгийг таньж байна'
      $('rejection').textContent=result.reason?reasons[result.reason]??result.reason:'—'
      manager.live(['held','confirmed'].includes(result.state)?result.confirmed:null,result)
    }else{
      $('candidate').textContent=best?.label??'—';$('similarity').textContent='—';$('rejection').textContent='—'
      const gap=best?best.score-(r.scores[1]?.score??0):0
      lastLabel=best&&(r.scale==='margin'?gap>=Number($('margin').value):best.score>=Number($('threshold').value))?best.label:null
      status=stable.update(lastLabel,r.hands.length,now,Number($('cooldown').value))
      $('certainty').textContent=!r.hands.length?'Гар илрээгүй':!best?(r.model_issue??'Таних боломжгүй'):(lastLabel?'':'Эргэлзээтэй · ')+(r.scale==='vote'?'Санал '+Math.round(best.score*100)+'%':'SVM зөрүү '+gap.toFixed(2))
    }
    lastScores=r.scores.slice(0,5).map(({label,score})=>({label,score}))
    $('stability').value=status.ratio;$('prediction').textContent=lastLabel??'—'
    $('alternatives').textContent=r.scores.slice(1,4).map(x=>x.label+' '+x.score.toFixed(2)).join(' · ')
    $('telemetry').textContent=r.hands.length+' гар · '+fps.toFixed(1)+' FPS'
    if(status.append&&page==='live'&&!$('manual').checked)appendLetter(status.append)
    if(status.append&&page==='practice'&&exercise){practiceEvidence[attempt.length]=evidence(status.append);attempt=(attempt+status.append).slice(0,1000);$('attempt').textContent=attempt}
    if(frames&&!saving&&frames.length<150){frames.push({hands:r.hands,timestamp:new Date(performance.timeOrigin+start).toISOString()});if(draft().enrollment)$('holdProgress').value=performance.now()-captureStarted;$('count').textContent=frames.length+' / 150 кадр';persistDraft()}
  }catch(e){if(id===generation){stop();message(e.message)}}
  finally{inflight=false}
  if(id===generation)setTimeout(()=>loop(id),20)
}
on('traceExport',()=>{
  const url=URL.createObjectURL(new Blob([JSON.stringify({stream:segment.id,frames:segment.frames},null,2)],{type:'application/json'}))
  const a=document.createElement('a');a.href=url;a.download='mongolsign-diagnostics.json';a.click()
  setTimeout(()=>URL.revokeObjectURL(url),1000)
})
on('model',()=>{stable.reset();segment.reset();lastLabel=null;manager.live(null,null);modelStatus()},'change')
function evidence(letter){
  const candidates=lastScores.filter(x=>Number.isFinite(x.score))
  return {event_id:crypto.randomUUID(),letter,candidates,margin:candidates.length>1?candidates[0].score-candidates[1].score:null}
}
function appendLetter(letter){
  if(buffer.raw.length>=1000)return
  buffer.edit(buffer.raw.length,buffer.raw.length,letter,evidence(letter));return renderText()
}
function approve(start,end,value,kind){
  if(buffer.enhanced.length+value.length-(end-start)>1000)throw Error('Текст хэт урт.')
  buffer.accept(start,end,value,kind);return renderText()
}
async function renderText(){
  const version=++textVersion,text=buffer.enhanced
  if($('raw').value!==buffer.raw)$('raw').value=buffer.raw;$('enhanced').textContent=text;textResult=null
  for(const id of ['suggestions','nextWords','shortWords','corrected'])$(id).replaceChildren()
  if(!text)return
  const r=await api('text','POST',{raw:text,alternatives:buffer.mappedEvidence()})
  if(version!==textVersion)return
  textResult=r
  const populate=(id,words,start,kind)=>$(id).replaceChildren(...words.map(w=>button(w,()=>approve(start,text.length,w+' ',kind))))
  populate('suggestions',r.completion,text.search(/[а-яёөү]+$/iu),'completion')
  populate('nextWords',r.next_words,text.length,'next')
  if(r.abbreviation)populate('shortWords',[r.abbreviation.value],r.abbreviation.start,'abbreviation')
  if($('auto').checked&&r.corrected!==text)$('corrected').append(button(r.corrected,acceptCorrection))
  if(buffer.actions.length<1900)buffer.actions.push({proposed:true,text,corrected:r.corrected,completion:r.completion,next:r.next_words,abbreviation:r.abbreviation})
}
function acceptCorrection(){
  if(!textResult||!$('auto').checked)return
  const before=Array.from(buffer.enhanced.matchAll(/[а-яёөү]+/giu)),after=Array.from(textResult.corrected.matchAll(/[а-яёөү]+/giu))
  if(before.length!==after.length)return
  for(let i=before.length-1;i>=0;i--)if(before[i][0]!==after[i][0])buffer.accept(before[i].index,before[i].index+before[i][0].length,after[i][0],'correction')
  return renderText()
}
let selection
$('raw').addEventListener('beforeinput',()=>selection=[$('raw').selectionStart,$('raw').selectionEnd])
on('raw',()=>{
  const node=$('raw'),value=node.value,old=buffer.raw,caret=node.selectionStart
  let start=selection?.[0]??0,end=selection?.[1]??old.length
  const delta=value.length-old.length
  if(old.slice(0,start)!==value.slice(0,start)||old.slice(end)!==value.slice(end+delta)||end+delta<start){
    start=0;while(start<Math.min(caret,old.length,value.length)&&old[start]===value[start])start++
    end=old.length;while(end>start&&end+delta>start&&old[end-1]===value[end+delta-1])end--
  }
  selection=null;buffer.edit(start,end,value.slice(start,end+delta),null,true)
  const pending=renderText();node.setSelectionRange(caret,caret);return pending
},'input')
on('append',()=>{if(lastLabel)return appendLetter(lastLabel);message('Итгэлтэй таньсан үсэг алга.')})
on('space',()=>{if(buffer.raw.length<1000)buffer.edit(buffer.raw.length,buffer.raw.length,' ');return renderText()})
on('del',()=>{buffer.edit(Math.max(0,buffer.raw.length-1),buffer.raw.length,'');return renderText()})
on('clear',()=>{buffer.edit(0,buffer.raw.length,'');return renderText()})
on('auto',renderText,'change');on('accept',acceptCorrection)
on('reject',()=>{buffer.actions.push({kind:'correction',accepted:false});$('corrected').replaceChildren();textResult=null})
on('copy',()=>navigator.clipboard.writeText(buffer.enhanced))
on('save',async()=>{
  if(!buffer.raw.trim())throw Error('Хадгалах текст алга.')
  const camera=Object.keys(buffer.evidence).length>0
  await api('sessions','POST',{raw:buffer.raw,accepted:buffer.enhanced,alternatives:buffer.evidence,actions:buffer.actions.slice(-2000),input_mode:camera?(buffer.manual?'mixed':'camera'):'manual',intended:$('intended').value,model:selected(),timing})
  message('Сесс хадгалагдлаа.')
})
async function showShort(){const m=await api('shorthand');$('shortList').textContent=Object.entries(m).map(([k,v])=>k+' → '+v).join(' · ')}
for(const [id,remove] of [['shortSave',false],['shortRemove',true]])on(id,async()=>{await api('shorthand','PUT',{key:$('shortKey').value,value:remove?'':$('shortValue').value});await showShort();await renderText()})
action(showShort)
function draft(){return {enrollment:$('guided').checked&&$('collectLabel').value!=='unknown',recording_id:recordingId,participant:$('participant').value,session:$('session').value,label:$('collectLabel').value,frames}}
function persistDraft(){sessionStorage.setItem('recording',JSON.stringify(draft()))}
function recordingControls(active){
  for(const id of ['participant','session','collectLabel','nextStatic'])$(id).disabled=active
  $('guided').disabled=active||$('collectLabel').value==='unknown'
  $('discard').hidden=!active;$('record').textContent=active?'Зогсоож хадгалах':'Бичлэг эхлүүлэх'
}
function clearDraft(){clearTimeout(captureTimer);frames=null;recordingId=null;sessionStorage.removeItem('recording');recordingControls(false)}
on('discard',()=>{if(confirm('Хадгалаагүй бичлэгийг орхих уу?')){clearDraft();$('count').textContent=''}})
on('record',captureRecording)
async function captureRecording(){
  if(!frames){
    if(!stream)throw Error('Камераа асаана уу.')
    for(const id of ['participant','session'])if(!/^[\w-]{1,32}$/.test($(id).value))throw Error('Кодод латин үсэг, тоо, зураас оруулна уу.')
    frames=[];recordingId=crypto.randomUUID().replaceAll('-','');recordingControls(true);persistDraft();$('count').textContent='0 / 150';captureStarted=performance.now()
    $('holdProgress').value=0;$('guideStatus').textContent=''
    if(draft().enrollment)captureTimer=setTimeout(()=>action(captureRecording),2500)
  }else{
    clearTimeout(captureTimer);const payload=draft();saving=true;$('record').disabled=true;$('discard').disabled=true
    try{
      const r=await api('recordings','POST',payload)
      clearDraft();await refresh()
      $('count').textContent=r.accepted+' хадгалсан · '+r.rejected+' хассан'
      if(payload.enrollment){
        const t=await api('templates/recording/'+r.recording_id,'POST')
        await refresh();$('tLabel').value=t.label;$('tLabel').dispatchEvent(new Event('change'))
        await manager.inspect(t.id)
        $('guideStatus').textContent=t.label+' · Байрлал болон шошгыг шалгана уу.'
        $('tReview').scrollIntoView({block:'center'})
      }
    }catch(e){
      if(payload.enrollment){
        if(frames&&e.status===422)clearDraft()
        $('record').textContent='Дахин оролдох';$('guideStatus').textContent=e.message
      }
      throw e
    }finally{saving=false;$('record').disabled=false;$('discard').disabled=false;collectCard()}
  }
}
on('train',async()=>{$('train').disabled=true;try{await api('train','POST');await refresh();message('Моделууд бэлэн.')}finally{$('train').disabled=false}})
on('corpusFile',async()=>{const f=$('corpusFile').files[0];if(!f)return;await api('corpus?format='+f.name.split('.').pop().toLowerCase(),'POST',f);await refresh();message('Корпус шинэчлэгдлээ.')},'change')
async function begin(label=''){
  if(exercise)throw Error('Өмнөх дасгалаа дуусгана уу.')
  const q=new URLSearchParams({level:$('level').value,model:selected(),label})
  q.set('profile',$('profile').value);q.set('participant',$('profilePerson').value)
  exercise=await api('practice?'+q,'POST');attempt='';practiceEvidence={};stable.reset();segment.reset()
  $('target').textContent=exercise.target;$('attempt').textContent='';$('feedback').textContent='';$('level').disabled=true
}
on('begin',()=>begin())
on('practiceCard',async()=>{const l=$('cardSelect').value;await navigate('practice');$('level').value='letter';await begin(l)})
on('pSpace',()=>{if(exercise&&exercise.level==='sentence'){attempt+=' ';$('attempt').textContent=attempt}})
on('finish',async()=>{if(!exercise)throw Error('Дасгал эхлүүлнэ үү.')
  const r=await api('practice/'+exercise.id,'POST',{raw:attempt,alternatives:practiceEvidence});exercise=null;$('level').disabled=false
  $('feedback').textContent='Анхны CER '+r.baseline.cer.toFixed(2)+' · WER '+r.baseline.wer.toFixed(2)+' · засварын CER '+r.corrected.cer.toFixed(2)+' · '+r.seconds.toFixed(1)+' с · Алдаа '+r.baseline.errors.map(p=>p.map(x=>x??'∅').join('→')).join(', ')+' · Жишигтэй косинус '+(r.reference_similarity?.toFixed(2)??'—')+' · Төстэй жишээ '+r.related.map(x=>x[0]+' '+x[1].toFixed(2)).join(', ')
  await refresh()
})
on('evaluate',async()=>{await api('evaluation','POST',{reference:$('gold').value,raw:$('observed').value,source:$('source').value});$('scope').value=$('source').value;await dashboard()})
on('scope',()=>dashboard(),'change')
let plotLibrary
function plotsLoaded(){
  return plotLibrary??=new Promise((resolve,reject)=>{const script=el('script');script.src='/plotly.js';script.onload=resolve;script.onerror=reject;document.head.append(script)})
}
function plot(parent,title,traces){
  const n=el('div');n.className='plot';parent.append(n)
  Plotly.newPlot(n,traces,{title:{text:title,font:{size:15}},margin:{t:42,b:50,l:50,r:20},height:310,
    colorway:['#177667','#db9438','#497eb0','#7363a6','#884e64']},{responsive:true,displaylogo:false})
}
async function studyDashboard(){
  const [r,c,comparison]=await Promise.all([api('text-study'),api('corpus?compact=true'),api('corpus/comparison')]),box=$('studyPlots')
  box.replaceChildren(el('h2','Монгол текстийн туршилт'),el('p',c.lines+' мөр · '+c.tokens+' үг · '+c.unique_words+' ялгаатай үг · Жишгийн үгийн хамралт '+(100*r.vocabulary_coverage).toFixed(1)+'%'))
  if(comparison.models){
    box.append(el('h3','Ижил жишгээр харьцуулсан корпус · нэг тэмдэгтийн алдаа'))
    table(box,['Корпус','Өгүүлбэр','Хам сэдэв CER','WER','Гүйцээлт Top 1/3/5','Дараагийн үг Top 1/3/5','Шууд санал · медиан мс'],
      Object.entries(comparison.models).map(([label,m])=>[label,m.lines,...['cer','wer'].map(k=>m.single_edit.context[k].toFixed(3)),...[m.autocomplete,m.next_word].map(v=>[1,3,5].map(k=>(100*v['top'+k]).toFixed(1)+'%').join(' / ')),m.live_ms.median.toFixed(2)]))
  }
  for(const [key,title,n] of [['vocabulary','Түгээмэл 20 үг',20],['characters','Үсгийн давтамж',35],['bigrams','Хоёр үгийн холбоо',10],['trigrams','Гурван үгийн холбоо',10]]){
    const entries=Object.entries(c[key]).sort((a,b)=>b[1]-a[1]).slice(0,n)
    plot(box,title,[{type:'bar',x:entries.map(x=>x[0]),y:entries.map(x=>x[1])}])
  }
  plot(box,'Зөв саналын хувь',['autocomplete','next_word'].map(key=>({type:'bar',name:key,x:['Top 1','Top 3','Top 5'],y:[1,3,5].map(n=>r[key]['top'+n])})))
  plot(box,'Хэмнэсэн оролтын үйлдэл',[{type:'bar',x:['Үг гүйцээх','Товчлол'],y:[r.autocomplete.saved_actions,r.abbreviations.saved_actions]}])
  const select=el('select');select.setAttribute('aria-label','Туршилтын өгөгдөл')
  for(const name of Object.keys(r.groups))select.add(new Option((name==='real'?'Бодит · ':'Симуляци · ')+name,name))
  const results=el('div');box.append(select,results)
  function show(){
    results.replaceChildren();const g=r.groups[select.value];if(!g)return
    const methods=Object.keys(g.metrics)
    results.append(el('p',g.n+' жишээ · Өгүүлбэр тус бүрийн дундаж'))
    plot(results,'Тэмдэгт ба үгийн алдаа',['cer','wer'].map(k=>({type:'bar',name:k.toUpperCase(),x:methods,y:methods.map(m=>g.metrics[m][k])})))
    plot(results,'Боловсруулах хугацаа (мс)',[{type:'bar',x:methods,y:methods.map(m=>g.metrics[m].latency_ms)}])
    table(results,['Арга','Тэмдэгт зөв','Үг зөв','Өгүүлбэр зөв','Засварын precision','Хэт засвар'],methods.map(m=>[m,...['char_accuracy','word_accuracy','exact','precision','overcorrection'].map(k=>g.metrics[m][k]?.toFixed(3)??'—')]))
    table(results,['Жишиг','Анхны','Давтамж','Зай','Хам сэдэв','Хосолсон','CER өмнө','CER дараа'],g.examples.map(e=>[e.reference,e.raw,...['frequency','distance','context','hybrid'].map(k=>e.methods[k].output),e.methods.raw.cer.toFixed(3),e.methods.hybrid.cer.toFixed(3)]))
  }
  select.onchange=show;show()
}
async function dashboard(){
  await plotsLoaded();history=await api('research');state=await api('state')
  await studyDashboard()
  const overview=$('overview'),plots=$('plots'),ev=$('evaluation'),learn=$('learning')
  for(const n of [overview,plots,ev,learn])n.replaceChildren()
  const rows=state.recordings,counts={},framesBy={}
  const labels=Object.keys(state.cards).filter(l=>state.cards[l].kind==='static')
  for(const r of rows){counts[r.label]=(counts[r.label]??0)+1;framesBy[r.label]=(framesBy[r.label]??0)+r.frames}
  overview.append(el('p',new Set(rows.map(r=>r.participant_id)).size+' оролцогч · '+new Set(rows.map(r=>r.participant_id+'/'+r.session_id)).size+' сесс · '+rows.length+' бичлэг · '+rows.reduce((s,r)=>s+r.frames,0)+' кадр'))
  overview.append(el('p','20 бичлэгт хүрээгүй үсэг · '+labels.filter(l=>(counts[l]??0)<20).join(' ')))
  if(rows.length)plot(plots,'Үсэг тус бүрийн өгөгдөл',[{type:'bar',name:'Бичлэг',x:labels,y:labels.map(l=>counts[l]??0)},{type:'bar',name:'Кадр',x:labels,y:labels.map(l=>framesBy[l]??0)}])
  for(const run of history.hybrid??[]){
    plots.append(el('h3','Хосолсон аргууд · '+run.participant),el('p',run.scope+' · '+run.timestamp))
    table(plots,['Арга','Top 1','Top 3','Баталгаажсан','Macro F1','мс / бичлэг'],Object.entries(run.metrics).map(([name,m])=>[name,...[m.top1,m.top3,m.accuracy,m.macro_f1,m.mean_match_ms].map(n=>n?.toFixed(3))]))
    table(plots,['Үсэг','Арга','Бичлэг','Top 1','Зөв баталсан','Зөв таасан ч татгалзсан','Буруу таасан','Буруу баталсан','Худал зөвшөөрөл','Санал болгосон босго'],Object.entries(run.metrics).flatMap(([name,m])=>Object.entries(m.classes).map(([l,v])=>[l,name,v.n,v.top1,v.correct_accept,v.guessed_rejected,v.wrong_guess,v.wrong_confirm,v.false_accept,run.thresholds[l].suggested??'Өгөгдөл дутуу'])))
    plot(plots,'Зөв үсгийн төстэй байдал',Object.entries(run.metrics).map(([name,m])=>({type:'bar',name,x:Object.keys(m.classes),y:Object.values(m.classes).map(v=>v.genuine?.mean)})))
    const detail=el('details');detail.append(el('summary','Алдааны матриц ба босго'),el('pre',JSON.stringify({labels:run.labels,methods:run.metrics,coverage:run.coverage,thresholds:run.thresholds,skipped:run.skipped},null,2)));plots.append(detail)
  }
  for(const run of history.template_evaluations??[]){
    plots.append(el('h3','Лавлах загварын үнэлгээ'),el('p',run.timestamp+' · '+run.scope+' · '+JSON.stringify(run.counts)))
    table(plots,['Арга','Accuracy','Macro F1','Top 3','Unknown rejection','False acceptance','мс'],Object.entries(run.metrics).map(([k,v])=>[k,...[v.accuracy,v.macro_f1,v.top3,v.unknown_rejection,v.false_positive_rate,v.mean_match_ms].map(n=>n?.toFixed(3)??'—')]))
    plot(plots,'Тогтворжуулсан танилтын алдаа',[{type:'heatmap',x:run.labels,y:run.labels,z:run.metrics.temporal.confusion}])
    table(plots,['Үсэг','Precision','Recall','Бичлэг'],Object.entries(run.metrics.temporal.per_character).map(([l,v])=>[l,v.precision?.toFixed(3)??'—',v.recall?.toFixed(3)??'—',v.support]))
  }
  const m=Object.entries(state.report.models??{})
  if(m.length){
    plot(plots,'Моделийн тестийн үзүүлэлт',['accuracy','macro F1'].map((k,i)=>({type:'bar',name:k,x:m.map(v=>v[0]),y:m.map(([,v])=>i?v.metrics['macro avg']['f1-score']:v.accuracy)})))
    plot(plots,'Нэг бичлэг таних хугацаа (мс)',[{type:'bar',x:m.map(([k])=>k),y:m.map(([,v])=>v.latency_ms)}])
    table(plots,['Модел','Батлах F1','Латент мс','Сургалт с','Байт'],m.map(([k,v])=>[k,v.validation_f1.toFixed(3),v.latency_ms.toFixed(2),v.seconds.toFixed(2),v.bytes]))
    for(const [k,v] of m){const labs=state.report.labels
      plot(plots,k+' · мөр нь жишиг, багана нь танилт',[{type:'heatmap',x:labs,y:labs,z:v.confusion,colorscale:'Teal'}])
      table(plots,['Үсэг','Precision','Recall','F1'],labs.map(l=>[l,...['precision','recall','f1-score'].map(key=>v.metrics[l][key].toFixed(3))]))}
  }else plots.append(el('p','Модел хараахан сургагдаагүй байна. Өгөгдөл цуглуулж эхэлнэ үү.'))
  const evals=history.evaluations.filter(r=>r.source===$('scope').value)
  const cohort=evals.filter(r=>!r.training_overlap&&r.corpus===state.corpus.digest)
  ev.append(el('p','Одоогийн корпусын давхцаагүй жишиг · '+cohort.length+' / '+evals.length))
  if(cohort.length){
    const methods=Object.keys(cohort[0].methods).filter(m=>cohort.every(r=>r.methods[m]))
    plot(ev,'Туршилт тус бүрийн дундаж алдаа',['cer','wer'].map(k=>({type:'bar',name:k.toUpperCase(),x:methods,y:methods.map(m=>cohort.reduce((s,r)=>s+r.methods[m][k],0)/cohort.length)})))
  }
  if(evals.length)table(ev,['Жишиг','Анхны','Арга','Гаралт','CER','WER','Үг зөв','Өгүүлбэр зөв','Засварын precision','Хэт засвар','мс','Корпуст бий'],evals.flatMap(r=>Object.entries(r.methods).map(([k,v])=>[r.reference,r.raw,k,v.output,...[v.cer,v.wer,v.word_accuracy].map(n=>n.toFixed(2)),v.exact?'✓':'×',v.correction_precision?.toFixed(2),v.overcorrection?.toFixed(2),v.latency_ms.toFixed(2),r.training_overlap?'✓':'—'])))
  learn.append(el('h2','Суралцах явц'))
  if(history.practice.length){
    const p=history.practice
    plot(learn,'Дасгалын дараалал · тэмдэгтийн зөв байдал',[{type:'scatter',y:p.map(r=>r.baseline.char_accuracy),x:p.map((_,i)=>i+1)}])
    table(learn,['Цаг','Зорилт','Анхны','Үгийн зөв байдал','Хугацаа с'],p.map(r=>[r.timestamp,r.target,r.raw,r.baseline.word_accuracy.toFixed(2),r.seconds.toFixed(1)]))
    learn.append(el('p','Дундаж хугацаа · '+(p.reduce((a,b)=>a+b.seconds,0)/p.length).toFixed(1)+' с'),
      el('p','Давтах үсэг · '+history.confused.slice(0,8).map(([p,n])=>p.join('→')+' ('+n+')').join(', ')),
      el('p','Алдсан үг · '+history.misspelled.map(([w,n])=>w+' ('+n+')').join(', ')),
      el('p','Давтсан зорилт · '+history.practiced.map(([w,n])=>w+' ('+n+')').join(', ')))
    const hard=history.confused.map(([[expected]])=>expected).find(l=>state.report.labels?.includes(l))
    if(hard)learn.append(button(hard+' үсгийг давтах',async()=>{await navigate('practice');$('level').value='letter';await begin(hard)}))
  }else learn.append(el('p','Суралцах явцыг харахын тулд дасгал дуусгана уу.'))
  if(history.sessions.length){
    learn.append(el('p','Засвар санал болгосон сесс · '+history.corrections),
      el('p','Таньсан үсэг · '+history.recognized.map(([k,n])=>k+' ('+n+')').join(', ')))
    table(learn,['Сесс','Камер FPS¹','Танилт FPS','Гарын цэг мс','Ангилал мс','NLP мс','Нийт кадр мс'],history.sessions.map(s=>[s.timestamp,...['webcam_fps','fps','landmark_ms','classification_ms'].map(k=>s.timing[k]?.toFixed(2)),s.analysis.latency_ms.toFixed(2),s.timing.end_to_end_ms?.toFixed(2)]))
    learn.append(el('small','¹ Браузерт дүрслэгдсэн камерын кадраар хэмжсэн. Танилтын FPS нь боловсруулсан кадраар хэмжигдэнэ.'))
  }
}
await action(async()=>{await refresh();const saved=sessionStorage.getItem('recording')
  if(saved){
    const d=JSON.parse(saved);await navigate('data')
    for(const [id,v] of [['participant',d.participant],['session',d.session],['collectLabel',d.label]])$(id).value=v
    $('guided').checked=!!d.enrollment;frames=d.frames;recordingId=d.recording_id;collectCard();recordingControls(true);$('count').textContent=frames.length+' / 150';message('Дуусаагүй бичлэгийг сэргээлээ.')
  }else await navigate('live')})
