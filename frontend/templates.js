const $=id=>document.getElementById(id)
const states={draft:'Загвар үүссэн · шалгах',enabled:'Танилт идэвхтэй',validated:'Шалгалтын баримттай',needs_improvement:'Сайжруулах шаардлагатай'}
export function templateManager({api,action,refresh,stream,cards,draw}){
  let photos=[],catalog,asset='',item=null,recorder=null,lastLive=''
  const listen=(id,event,fn)=>$(id).addEventListener(event,()=>action(fn))
  function displayMedia(url,video,picture){
    const isPicture=/\.(jpe?g|png|webp|gif)$/i.test(url??'')
    for(const [id,show] of [[picture,isPicture],[video,!isPicture]]){
      const node=$(id);node.hidden=!url||!show
      if(node.hidden)node.removeAttribute('src');else node.src=url
    }
  }
  function media(url){asset=url??'';displayMedia(url,'tVideo','tPicture')}
  function coverage(label){
    const card=cards()[label],rows=catalog.items.filter(r=>r.label===label)
    if(card.kind==='dynamic' && catalog.settings.recognition_mode==='static')return 'Хөдөлгөөнт — дараагийн шат'
    if(card.kind==='unverified')return 'Баталгаажаагүй'
    if(rows.some(r=>r.status==='validated'&&catalog.active.includes(r.id)))return states.validated
    if(rows.some(r=>catalog.active.includes(r.id)))return 'Танилт идэвхтэй'
    if(rows.some(r=>r.status==='needs_improvement'))return states.needs_improvement
    if(rows.some(r=>r.status==='draft'))return 'Шалгалт хүлээж байна'
    return 'Лавлах загвар шаардлагатай'
  }
  function render(){
    const label=$('tLabel').value
    $('tSourceLink').href=catalog.sources.clips[label]??catalog.sources.page
    const list=$('tItems');list.replaceChildren()
    const rows=catalog.items.filter(x=>x.label===label)
    const card=cards()[label],metric=catalog.evaluation?.[label]
    $('tState').textContent=[coverage(label),card.hands+' гар',rows.length+' загвар',card.reference_issue,metric?.support ? "Recall "+metric.recall.toFixed(3)+" · "+metric.support+" бичлэг" : "Үнэлгээний бичлэг алга"].filter(Boolean).join(' · ')
    showPhoto(null)
    const failed=photos.filter(r=>r.status==='failed'&&r.label===label)
    $('photoFailures').replaceChildren(...failed.map(r=>{const b=document.createElement('button');b.textContent='Дахин оролдох · '+r.digest.slice(0,8);b.onclick=()=>action(()=>retry(r));return b}))
    const picture=$('officialPhoto')
    picture.hidden=!card.reference_file
    if(card.reference_file)picture.src='/references/pilot/'+encodeURIComponent(card.reference_file)
    else picture.removeAttribute('src')
    for(const row of rows){
      const b=document.createElement('button')
      b.textContent=row.label+' · '+row.kind+' · '+states[row.status]
      b.onclick=()=>action(()=>inspect(row.id));list.append(b)
    }
  }
  function newItem(){
    item=null;media('');$('tVideo').removeAttribute('src');$('tStart').value=0;$('tEnd').value=1
    $('tReview').hidden=true;$('tGenerate').hidden=false;$('tGenerate').textContent='Загвар үүсгэх';$('tQuality').textContent=''
    const card=cards()[$('tLabel').value];$('tKind').value=card.kind==='dynamic'?'dynamic':'static';$('tHands').value=card.hands??1
    for(const id of ['tSource','tLicense','tSigner','tNote'])$(id).value=''
    $('tPerm').checked=false;if(/^\/media\/[a-f0-9]{32}\.(mp4|webm)$/.test(card.asset??''))media(card.asset);render()
  }
  function preview(){
    if(!item)return
    const i=Number($('tFrame').value),canvas=$('tCanvas'),ctx=canvas.getContext('2d')
    draw(canvas,item.frames[i].hands)
    for(const side of ['Right','Left']){
      ctx.strokeStyle='#e58d32';ctx.beginPath()
      let connected=false
      for(const f of item.frames.slice(0,i+1)){
        const h=f.hands.find(h=>h.side===side)
        if(!h){connected=false;continue}
        const [x,y]=h.points[0];ctx[connected?'lineTo':'moveTo'](x*canvas.width,y*canvas.height);connected=true
      }
      ctx.stroke()
    }
    $('tTime').textContent=item.frames[i].t.toFixed(2)+' с'
  }
  async function inspect(id){
    $('tExport').href='/api/templates/'+id;$('tExport').download=id+'.json'
    item=await api('templates/'+id);media(item.asset)
    for(const [id,k] of Object.entries({tStart:'start',tEnd:'end',tKind:'kind',tHands:'hands',tSource:'source',tLicense:'license',tSigner:'signer'}))$(id).value=item[k]??''
    $('tNote').value=item.review??'';$('tPerm').checked=true
    $('tGenerate').hidden=!item.asset||!!item.extraction;$('tGenerate').textContent='Интервалыг дахин боловсруулах'
    $('tReview').hidden=false;$('tFrame').max=item.frames.length-1;$('tFrame').value=item.quality.representative_index??Math.floor(item.frames.length/2)
    const q=item.quality
    $('tQuality').textContent=states[item.status]+' · '+q.usable+' сайн кадр · '+q.rejected+' хассан · хөдөлгөөн '+q.motion.toFixed(2)+(item.nearest_same_signer?' · Өмнөх загвартай төстэй байдал '+item.nearest_same_signer.score.toFixed(3):'')
    preview();showPhoto(item.extraction?{...item,...item.extraction}:null)
  }
  function showPhoto(r){
    for(const [id,url] of [['photoOriginal',r?.asset],['photoOverlay',r?.overlay]]){
      const img=$(id);img.hidden=!url;if(url)img.src=url;else img.removeAttribute('src')
    }
    $('photoResult').textContent=r?['Амжилттай оролдлого · '+(r.valid??'—')+' / '+(r.attempts??'—'),'Ашигласан боловсруулалтын арга · '+(r.method??'—'),r.reason,r.errors&&JSON.stringify(r.errors),r.status==='failed'?'Шинэ зураг эсвэл камерын бичлэг ашиглана уу.':''].filter(Boolean).join('\n'):''
  }
  async function retry(r){
    const out=await api('templates/photos/retry?'+new URLSearchParams(r?{digest:r.digest}:{label:$('tLabel').value}),'POST')
    await refresh();if(out.id)await inspect(out.id);else showPhoto(out)
  }
  listen('photoRetry','click',()=>retry(null))
  listen('photoAll','click',async()=>{for(const r of photos.filter(r=>r.status==='failed'))await retry(r)})
  listen('photoFiles','change',async()=>{
    permitted();const errors=[],source=$('tSource').value,permission=$('tLicense').value
    for(const file of $('photoFiles').files){
      try{
        const q=new URLSearchParams({filename:file.name,source,permission,authorized:true})
        const r=await api('templates/photos/import?'+q,'POST',file)
        await refresh();if(r.id){const data=await api('templates/'+r.id);$('tLabel').value=data.label;render();await inspect(r.id)}else showPhoto(r)
      }catch(e){errors.push(file.name+' · '+e.message)}
    }
    $('photoFiles').value='';if(errors.length)throw Error(errors.join(' / '))
  })
  listen('tLabel','change',newItem);listen('tNew','click',newItem);listen('tFrame','input',preview)
  function permitted(){if(!$('tPerm').checked)throw Error('Ашиглах эрхээ баталгаажуулна уу.')}
  async function upload(blob){
    permitted()
    const r=await api('templates/media','POST',blob);item=null;media(r.asset);$('tGenerate').hidden=false;$('tReview').hidden=true
    $('tGenerate').textContent='Загвар үүсгэх';render()
  }
  listen('tUpload','change',async()=>{const file=$('tUpload').files[0]
    if(!file)return
    permitted()
    const entry=Object.entries(catalog.sources.clips).find(([,url])=>decodeURI(url).split('/').pop()===file.name)
    if(entry){$('tLabel').value=entry[0];newItem();$('tPerm').checked=true;$('tSource').value=entry[1]}
    await upload(file);$('tUpload').value=''})
  listen('tRecord','click',()=>{
    if(recorder){recorder.stop();return}
    permitted();if(!stream()?.active)throw Error('Эхлээд камераа асаана уу.')
    const parts=[],r=new MediaRecorder(stream());recorder=r
    const label=$('tLabel').value
    r.ondataavailable=e=>{if(e.data.size)parts.push(e.data)}
    r.onstop=()=>action(async()=>{
      const seconds=(performance.now()-start)/1000
      recorder=null;$('tRecord').textContent='Камераар загвар бичих'
      if($('tLabel').value!==label)throw Error('Үсэг солигдсон. Дахин бичнэ үү.')
      await upload(new Blob(parts,{type:r.mimeType}))
      $('tSource').value='Өөрийн камер';$('tLicense').value='Оролцогчийн зөвшөөрөл'
      $('tEnd').value=Math.min(8,Math.max(.3,seconds-.12)).toFixed(2)
    })
    const start=performance.now();r.start();$('tRecord').textContent='Бичлэг дуусгах'
    setTimeout(()=>{if(r.state==='recording')r.stop()},8000)
  })
  for(const id of ['tStart','tEnd'])listen(id+'Now','click',()=>{$(id).value=$('tVideo').currentTime.toFixed(2)})
  listen('tGenerate','click',async()=>{
    if(item?.asset?.startsWith('/references/pilot/')){await api('templates/'+item.id+'/rebuild','POST');await refresh();await inspect(item.id);return}
    permitted();if(!asset)throw Error('Эх видеог сонгоно уу.')
    const spec={asset,label:$('tLabel').value,kind:$('tKind').value,hands:+$('tHands').value,source:$('tSource').value.trim(),
      license:$('tLicense').value.trim(),signer:$('tSigner').value.trim(),start:+$('tStart').value,end:+$('tEnd').value}
    $('tGenerate').disabled=true
    try{const r=await api('templates'+(item?'/'+item.id:''),item?'PUT':'POST',spec);await refresh();await inspect(r.id)}
    finally{$('tGenerate').disabled=false}
  })
  for(const [id,s] of [['tEnable','enabled'],['tImprove','needs_improvement'],['tValidate','validated']])listen(id,'click',async()=>{
    const q=new URLSearchParams({status:s,note:$('tNote').value,revision:item.revision})
    await api('templates/'+item.id+'/review?'+q,'POST');await refresh();await inspect(item.id)
    if(item.recording_id&&['enabled','validated'].includes(s)){
      $('model').value='template';$('model').dispatchEvent(new Event('change'));$('profile').value='hybrid';$('profilePerson').value=item.signer
      $('profile').dispatchEvent(new Event('change'))
      $('guideStatus').textContent=item.label+' · баталгаажлаа · '+item.signer+' · Хосолсон горим'
      $('record').textContent='Нэмэлт загвар бичих'
    }
  })
  listen('tDelete','click',async()=>{if(confirm('Загварыг устгах уу?')){await api('templates/'+item.id,'DELETE');await refresh();newItem()}})
  return {
    inspect,
    coverage,
    activeLabel(label){return catalog.items.some(r=>r.label===label&&catalog.active.includes(r.id))},
    reference(label){return catalog.sources.clips[label]},
    count(label){return catalog.items.filter(r=>r.label===label).length},
    async load(){
      catalog=await api('templates');photos=await api('templates/photos/history')
      const label=$('tLabel').value
      $('tLabel').replaceChildren(...Object.keys(cards()).map(k=>new Option(k,k)))
      if(label)$('tLabel').value=label
      render()
      const groups=new Map()
      for(const l of Object.keys(cards())){
        const key=coverage(l);groups.set(key,[...(groups.get(key)??[]),l])
      }
      $('tCoverage').replaceChildren(...Array.from(groups,([status,labels])=>{
        const p=document.createElement('p');p.textContent=status+' · '+labels.join(' ');return p
      }))
      $('staticCount').textContent=new Set(catalog.items.filter(r=>r.kind==='static'&&catalog.active.includes(r.id)).map(r=>r.label)).size
      return catalog.active.length
    },
    live(best,result){
      $('referenceCaption').textContent=best?'Баталгаажсан үсгийн лавлагаа · '+best.label:''
      $('tDebug').textContent=result?JSON.stringify({'Лавлах загварын төстэй байдал':result.leading?.source_scores?.publisher,'Хувийн загварын төстэй байдал':result.leading?.source_scores?.local,'Нэгдсэн төстэй байдал':result.leading?.score,'Хугацааны тогтвортой байдал':result.leading?.persistence,'Тэргүүлэх үсэг':result.leading?.label,'Дараагийн боломжит үсэг':result.runner_up?.label,'Онооны зөрүү':result.margin,'Танилтын босго':result.threshold,'Ашигласан загварын тоо':result.leading?.prototype_count,'Татгалзсан шалтгаан':result.reason,...result},null,2):'—'
      const url=best?.asset??''
      if(url!==lastLive){lastLive=url;displayMedia(url,'tLiveVideo','tLivePicture')}
    }
  }
}
