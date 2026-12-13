function excerptEditor(draft, work, changed) {
  const duration=draft.assets.expression, original=$('original');
  const url=(a,b)=>'/api/studio/'+draft.id+'/preview?revision='+draft.revision+'&start='+a+'&end='+b;
  const sec=v=>(v/1000).toFixed(3);
  const active=()=>work.candidates.filter(c=>c.status!=='superseded').sort((a,b)=>a.span[0]-b.span[0]);
  const current=()=>work.candidates.find(c=>c.key===work.selected);
  const pending=c=>['unreviewed','edited'].includes(c.status);
  const history=[];
  const signature=c=>c.key+':'+c.span.join('-');
  const listened=new Set(active().filter(c=>c.status==='kept').map(signature));
  let cursorMs=0,lastKey=null;
  let heard=false, playback=null, closed=false, run=0, valid=true;
  original.src=url(0,duration);
  function remember(){history.push(JSON.stringify([work.candidates,work.order,work.selected]));if(history.length>20)history.shift();}
  function stop(){run++;if(playback){playback.pause();playback=null;}original.pause();}
  function removeOrder(key){work.order=work.order.filter(k=>k!==key);}
  function changedCut(){const c=current();removeOrder(c.key);c.status='edited';c.chain=[];heard=false;changed();}
  function candidate(a,b){return {key:crypto.randomUUID(),span:[a,b],status:'edited',name:'',cue:'',vocabulary:'',equivalent:'',split:null};}
  function advance(){
    const rows=active(), index=rows.indexOf(current());
    const next=rows.slice(index+1).concat(rows.slice(0,index)).find(pending);
    if(next)work.selected=next.key;
    heard=false;draw();
  }
  function choose(key,mark=true){stop();work.selected=key;heard=false;draw();if(mark)changed();}
  function transition(status){
    if(!valid || (status==='kept' && !heard))return;
    if(status==='kept' && !current().cue?.trim()){
      const c=current();
      if(draft.notes?.[c.key]?.join()===c.span.join())c.cue='Listen to the recorded meaning. How would you say it?';
      else {message('Add a meaning or record an explanation before approval.');$('corrections').open=true;$('itemCue').focus();return;}
    }
    remember();stop();const c=current();removeOrder(c.key);c.status=status;
    if(status==='kept'){work.order.push(c.key);if(!work.custom_order)work.order.sort((x,y)=>work.candidates.find(k=>k.key===x).span[0]-work.candidates.find(k=>k.key===y).span[0]);}
    changed();advance();
  }
  function timing(){
    const [a,b]=current().span;
    $('selection').style.left=a/duration*100+'%';$('selection').style.width=(b-a)/duration*100+'%';
    $('rangeLabel').textContent='Selection '+sec(a)+' – '+sec(b)+' s · '+current().status;
    $('cursor').style.left=Math.min(100,cursorMs*100/duration)+'%';
  }
  function readiness(){
    heard=valid && listened.has(signature(current()));
    const rows=active(), remaining=rows.filter(pending).length;
    $('reviewProgress').textContent=work.order.length+' kept · '+rows.filter(c=>c.status==='excluded').length+' excluded · '+remaining+' remaining';
    $('partHint').textContent=!valid?'Use valid bounds at least 0.080 seconds apart.':playback?'Listening…':current().status==='kept'?'Kept in the learning sequence.':heard?'Keep this expression or exclude it.':'Listen through to keep, or exclude this region.';
    const c=current(),hasMeaning=!!c.cue?.trim()||draft.notes?.[c.key]?.join()===c.span.join();
    if(valid && heard && !hasMeaning)$('partHint').textContent='Audio reviewed. Use Correct to add a short meaning or record one, then approve.';
    $('keep').disabled=!valid||!heard||!hasMeaning||c.status==='kept';
    $('exclude').disabled=current().status==='excluded';
    $('listenPart').textContent=playback?'Stop playback':'Play expression';
    $('listenPart').disabled=!valid;$('editPreview').textContent=playback?'Pause at cursor':'Preview edited selection';
    $('toApproval').disabled=!valid||!work.order.length||!!remaining;
    $('nextHint').hidden=false;
    $('nextHint').textContent=!work.order.length?'Keep at least one complete expression.':remaining?'Resolve the remaining regions, or choose Exclude remaining.':'All proposals resolved. Preview and publish your lesson.';
    $('toApproval').hidden=false;
    $('reviewGroup').hidden=!rows.some(c=>pending(c)&&(c.cue||draft.notes?.[c.key]?.join()===c.span.join()));
    $('keep').classList.toggle('primary',!$('keep').disabled);
    $('listenPart').classList.toggle('primary',!heard && !playback && current().status!=='kept');
    $('undo').disabled=!history.length;
    $('dropRest').disabled=!remaining;
    $('previewOrder').disabled=!work.order.length;
  }
  async function listen(pairs,confirm=false){
    stop(); const token=run;
    for(const [a,b] of pairs){
      if(token!==run)return;
      const audio=new Audio(url(a,b));playback=audio;readiness();
      audio.ontimeupdate=()=>{if(playback===audio){if(confirm)$('partHint').textContent='Listening · '+audio.currentTime.toFixed(1)+' / '+((b-a)/1000).toFixed(1)+' s. Approval unlocks at the end.';cursorMs=Math.min(b,Math.round(a+audio.currentTime*1000));$('cutTime').value=sec(cursorMs);timing();syncCursor();}};
      const ended=await new Promise(resolve=>{
        audio.onended=()=>resolve(true);
        audio.onpause=()=>{if(!audio.ended)resolve(false);};
        audio.onerror=()=>resolve(false);
        audio.play().catch(()=>resolve(false));
      });
      if(token!==run)return;
      if(!ended){message('Preview interrupted. Choose Listen to retry.');playback=null;readiness();return false;}
      if(confirm)listened.add(signature(current()));
    }
    if(token===run){playback=null;readiness();return true;}
  }
  function reorder(from,to){
    if(to<0||to>=work.order.length||from===to)return;
    remember();work.custom_order=true;work.order.splice(to,0,work.order.splice(from,1)[0]);changed();draw();
  }
  function selectedList(){
    $('retained').replaceChildren();
    work.order.forEach((key,i)=>{
      const c=work.candidates.find(row=>row.key===key), row=document.createElement('li');
      const name=c.name||'Expression '+(i+1);
      const label=control((c.name||'Region '+(active().indexOf(c)+1))+' · '+sec(c.span[0])+'–'+sec(c.span[1])+' s',()=>choose(key));
      label.setAttribute('aria-pressed',String(work.selected===key));row.append(label);
      if(work.selected===key)for(const [text,to] of [['Earlier',i-1],['Later',i+1]]){
        const btn=control(text,()=>reorder(i,to));btn.disabled=to<0||to>=work.order.length;row.append(btn);
      }
      row.draggable=true;row.ondragstart=e=>e.dataTransfer.setData('text/plain',key);
      row.ondragover=e=>e.preventDefault();row.ondrop=e=>{e.preventDefault();const j=work.order.indexOf(e.dataTransfer.getData('text/plain'));if(j>=0)reorder(j,i);};
      $('retained').append(row);
    });
  }
  function draw(){
    stop();valid=true;
    const rows=active();if(!rows.includes(current()))work.selected=rows[0].key;
    const c=current(),i=rows.indexOf(c),[a,b]=c.span;
    $('currentSpan').textContent='Expression '+(i+1)+' · '+sec(a)+'–'+sec(b)+' s';
    $('expressionList').replaceChildren();
    for(const [j,item] of rows.entries()){
      const li=document.createElement('li'),btn=control('',()=>choose(item.key));
      const num=document.createElement('span'),body=document.createElement('span'),title=document.createElement('strong'),gloss=document.createElement('small'),state=document.createElement('span');
      num.className='expr-num';num.textContent=String(j+1).padStart(2,'0');body.className='expr-body';title.textContent=item.roman||item.name||'Expression '+(j+1);
      gloss.className='expr-en';gloss.textContent=item.cue||'Review meaning';body.append(title,gloss);
      state.className='chip chip-'+(item.status==='kept'?'approved':item.status==='excluded'?'excluded':'pending');
      state.textContent=({kept:'Approved',excluded:'Excluded'}[item.status]||'To review');
      btn.className='expr-card'+(item===c?' active':'');btn.append(num,body,state);btn.setAttribute('aria-pressed',String(item===c));li.append(btn);$('expressionList').append(li);
    }
    $('overviewRegions').replaceChildren();
    for(const [j,r] of rows.entries()){const b=control(String(j+1),()=>choose(r.key));b.setAttribute('aria-label','Select expression '+(j+1));b.style.left=r.span[0]/duration*100+'%';b.style.width=(r.span[1]-r.span[0])/duration*100+'%';b.setAttribute('aria-pressed',String(r===c));$('overviewRegions').append(b);}
    $('regionMap').replaceChildren();for(const region of rows){const box=document.createElement('i');box.dataset.key=region.key;box.className=region.status;box.style.left=region.span[0]/duration*100+'%';box.style.width=(region.span[1]-region.span[0])/duration*100+'%';$('regionMap').append(box);}
    if(lastKey!==c.key){cursorMs=a;lastKey=c.key;}
    $('cutTime').value=sec(cursorMs);$('cutTime').max=sec(duration);
    $('partTabs').replaceChildren();
    rows.forEach((r,j)=>$('partTabs').add(new Option((j+1)+' of '+rows.length+' · '+r.status,r.key,false,r===c)));
    $('partTabs').onchange=e=>choose(e.target.value);
    for(const [id,value] of [['start',a],['end',b]]){
      const n=$(id+'Time'),slider=$(id+'Range');
      slider.min=rows[i-1]?.span[1]??0;slider.max=rows[i+1]?.span[0]??duration;slider.value=value;
      n.value=sec(value);n.min=sec(+slider.min);n.max=sec(+slider.max);
    }
    syncCursor();
    $('merge').disabled=i===rows.length-1;
    $('chunkInfo').textContent=c.split?'Rehearsal split at '+sec(c.split)+' s.':'Whole expression; no smaller rehearsal chunks.';
    const pairs=targetChoices.find(t=>t.id===draft.catalog_id)?.pairs.filter(p=>p[0]>=a && p[1]<=b) || [];
    $('catalogPairs').hidden=!pairs.length;
    $('catalogPairs').onclick=async()=>{
      const complete=await listen(pairs);
      if(complete && current()===c && confirm('Do all these original overlapping word pairs match this speaker and these exact boundaries?')){
        remember();changedCut();c.chain=pairs;c.split=null;draw();
      }
    };
    if(c.chain?.length)$('chunkInfo').textContent=c.chain.length+' verified overlapping chain pairs.';
    $('hearChunks').hidden=!c.split;
    timing();selectedList();readiness();showAnnotation(draft,work,c,changed);
  }
  function edit(id,slider){
    stop();if(slider)$(id+'Time').value=sec(Number($(id+'Range').value));
    const a=Math.round($('startTime').valueAsNumber*1000),b=Math.round($('endTime').valueAsNumber*1000);
    valid=Number.isInteger(a)&&Number.isInteger(b)&&a>=+$('startRange').min&&b<=+$('endRange').max&&b-a>=80;
    if(valid){remember();current().span=[a,b];current().learning_units=[];current().split=null;changedCut();draw();}
    else {heard=false;readiness();changed();}
  }
  for(const id of ['start','end']){
    $(id+'Time').onchange=()=>edit(id,false);$(id+'Range').oninput=()=>edit(id,true);
  }
  const timeline=$('wave').parentElement;
  function point(e){const box=timeline.getBoundingClientRect();return Math.max(0,Math.min(duration,Math.round((e.clientX-box.left)/box.width*duration)));}
  let dragging=null;
  timeline.onpointerdown=e=>{
    const t=point(e),[a,b]=current().span,margin=duration*14/timeline.clientWidth;
    dragging=Math.abs(t-a)<=margin?'start':Math.abs(t-b)<=margin?'end':null;
    if(dragging){timeline.setPointerCapture(e.pointerId);e.preventDefault();}
    else {const hit=active().find(r=>r.span[0]<=t && t<r.span[1]);if(hit && hit.key!==work.selected)choose(hit.key);setCursor(t);}
  };
  timeline.onpointermove=e=>{if(dragging){$(dragging+'Range').value=point(e);edit(dragging,true);}};
  timeline.onpointerup=timeline.onpointercancel=()=>{dragging=null;};
  original.ontimeupdate=()=>{if(!original.paused)setCursor(Math.round(original.currentTime*1000),false);};
  function syncCursor(){const [a,b]=current().span;
    $('split').disabled=!Number.isInteger(cursorMs)||cursorMs<a+80||cursorMs>b-80||active().length>=32;
  }
  function setCursor(t,seek=true){
    cursorMs=t;$('cutTime').value=Number.isFinite(t)?sec(t):'';syncCursor();timing();
    if(seek && Number.isFinite(t) && original.readyState)original.currentTime=t/1000;
  }
  $('cutTime').oninput=()=>{cursorMs=Math.round($('cutTime').valueAsNumber*1000);syncCursor();timing();};
  $('cutTime').onchange=()=>setCursor(Math.round($('cutTime').valueAsNumber*1000));
  $('editAudio').onclick=()=>{stop();$('editTools').showModal();};
  $('editTools').oncancel=e=>{if(!valid)e.preventDefault();stop();};
  $('doneEditing').onclick=()=>{if(!valid)return message('Correct the interval first.');stop();$('editTools').close();};

  original.onplay=()=>{run++;playback?.pause();playback=null;readiness();};
  $('listenPart').onclick=async()=>{
    studioGuide.stop();
    if(playback){stop();readiness();return;}
    const c=current();
    if(await listen([c.span],true) && $('spokenStudio').checked && current()===c && !$('editTools').open){
      try{await studioGuide.meaning(draft,c);}catch{message('Spoken meaning unavailable. Review the meaning on screen.');}
    }
  };
  $('editPreview').onclick=$('listenPart').onclick;
  $('keep').onclick=()=>transition('kept');$('exclude').onclick=()=>transition('excluded');
  $('dropRest').onclick=()=>{if(!confirm('Exclude every remaining unreviewed region? You can undo this change.'))return;remember();active().filter(pending).forEach(c=>c.status='excluded');changed();draw();};
  $('previewOrder').onclick=()=>listen(work.order.map(k=>work.candidates.find(c=>c.key===k).span));
  function cutPoint(){const [a,b]=current().span,t=Math.round(original.currentTime*1000);return t>=a+80&&t<=b-80?t:Math.floor((a+b)/2);}
  function replace(old,newRows){
    if(work.candidates.length+newRows.length>160){message('Reset cuts before adding more edits.');return;}
    remember();old.forEach(c=>{removeOrder(c.key);c.status='superseded';});
    for(const row of newRows)row.parents=old.map(c=>c.key);
    work.candidates.push(...newRows);work.selected=newRows[0].key;heard=false;changed();draw();
  }
  $('split').onclick=()=>{if($('split').disabled)return;const c=current(),m=cursorMs;replace([c],[candidate(c.span[0],m),candidate(m,c.span[1])]);};
  $('merge').onclick=()=>{const c=current(),rows=active(),next=rows[rows.indexOf(c)+1];
    if(confirm('Merge these neighbouring regions, including '+sec(next.span[0]-c.span[1])+' seconds between them?'))replace([c,next],[candidate(c.span[0],next.span[1])]);};
  $('defer').onclick=()=>{advance();changed();message('Deferred. This region stays unresolved in the draft.');};
  $('missingRegion').onclick=()=>{const t=cursorMs,rows=active();
    if(rows.length>=32 || rows.some(r=>r.span[0]<=t && t<r.span[1]))return message('Seek in a gap between regions first.');
    const a=rows.filter(r=>r.span[1]<=t).at(-1)?.span[1]||0,b=rows.find(r=>r.span[0]>t)?.span[0]??duration;
    if(b-a<80)return message('Choose a gap at least 80 milliseconds long.');replace([],[candidate(a,b)]);};
  $('whole').onclick=()=>replace(active(),[candidate(0,duration)]);
  $('setChunk').onclick=()=>{if(current().span[1]-current().span[0]<160)return message('Select at least 160 ms for two chunks.');
    remember();current().split=cutPoint();changedCut();draw();};
  $('hearChunks').onclick=()=>{const c=current();listen([[c.span[0],c.split],[c.split,c.span[1]]]);};
  $('undo').onclick=()=>{if(history.length){[work.candidates,work.order,work.selected]=JSON.parse(history.pop());heard=false;changed();draw();}};
  $('reset').onclick=()=>{remember();work.order=[];work.candidates=draft.proposals.map(([a,b],i)=>({...candidate(a,b),key:'p'+i,status:'unreviewed'}));work.selected='p0';heard=false;changed();draw();};
  const ctx=$('wave').getContext('2d');
  fetch(original.src).then(r=>{if(!r.ok)throw Error();return r.arrayBuffer();}).then(data=>{
    if(closed)return;const pcm=new Int16Array(data,44),w=$('wave').width,h=$('wave').height;
    ctx.clearRect(0,0,w,h);ctx.fillStyle='#52765c';
    for(let x=0;x<w;x+=3){let p=0;for(let j=Math.floor(x*pcm.length/w);j<Math.min(pcm.length,(x+3)*pcm.length/w);j++)p=Math.max(p,Math.abs(pcm[j]));
      const v=Math.max(1,p*h/65536);ctx.fillRect(x,h/2-v,2,v*2);}
    $('overviewWave').getContext('2d').drawImage($('wave'),0,0);
  }).catch(()=>{});
  draw();
  function acceptReviewed(rows){
    const eligible=rows.map(({key,signature})=>{
      const c=active().find(item=>item.key===key);
      if(!c||!pending(c)||JSON.stringify(c)!==signature)throw Error('An expression changed. Review it again.');
      return c;
    });
    if(!eligible.length)return;
    remember();
    for(const c of eligible){
      if(!c.cue)c.cue='Listen to the recorded meaning. How would you say it?';
      c.status='kept';listened.add(signature(c));work.order.push(c.key);
    }
    if(!work.custom_order)work.order.sort((a,b)=>active().find(c=>c.key===a).span[0]-active().find(c=>c.key===b).span[0]);
    changed();advance();
  }
  $('reviewGroup').onclick=()=>studioGuide.group(draft,work,()=>!closed,acceptReviewed);
  return {audition:async(span,complete)=>{if(await listen([span]))complete();},stop,choose,groupShortTake(){
    const rows=active();
    if(rows.length>1)replace(rows,[candidate(rows[0].span[0],rows.at(-1).span[1])]);
  },annotationChanged(){if(current().status==='kept'){removeOrder(current().key);current().status='edited';}readiness();},ready:()=>valid && work.order.length>0&&!active().some(pending),valid:()=>valid,
    close(){closed=true;stop();original.ontimeupdate=null;original.removeAttribute('src');original.load();}};
}
