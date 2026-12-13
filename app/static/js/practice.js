const params=new URLSearchParams(location.search), root=document.querySelector('#session'), notice=document.querySelector('#notice');
let preview=false,isDraft=false,row,base,supported,attempt,run=null,stepIndex=0,activeAudio=null,viewEpoch=0;
let session={items:[],limit:1},bookmarked=false;
function node(tag,text,cls){const e=document.createElement(tag);if(text)e.textContent=text;if(cls)e.className=cls;return e;}
function button(text,fn,primary=false){
  const b=node('button',text,primary?'primary':'');b.onclick=async()=>{
    b.disabled=true;
    try{await fn();}catch(err){notice.textContent=err.message||'Could not complete the action. Try again.';}
    finally{b.disabled=false;}
  };return b;
}
function anchor(text,href){const a=node('a',text,'room-link');a.href=href;return a;}
async function request(path,body){
  const r=await fetch(path,body?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}:{cache:'no-store'});
  if(!r.ok)throw Error(r.status===401?'Pair this browser again in Settings.':r.status===404?'Material unavailable for this audience. Return to Explore.':'Could not save or load this step. Retry or return home.');
  return r.json();
}
async function track(kind){if(!preview)await request('/api/learning/'+row.id+'/event',{id:crypto.randomUUID(),version:row.recall.version,kind});}
async function review(action,rating){return preview?{}:request('/api/review/events',{attempt,action,rating,lesson:row.id,version:row.recall.version});}
function media(kind,idx){
  if(kind==='original'||kind==='context'||kind==='in_context')return base+(isDraft?'/':'/audio/')+kind;
  if(isDraft)return base+'/'+(kind==='meaning'?'meaning':'expression')+(idx==null?'':'?idx='+idx);
  return base+(kind==='meaning'?'/audio/meaning':idx==null?'/long_audio':'/segment/'+idx+'.wav');
}
function stop(){
  run?.abort();run=null;activeAudio?.pause();activeAudio=null;
  root.querySelectorAll('audio').forEach(a=>a.pause());
}
let visited=[],activityName='',assisted=false;
const activities={'Discover':learn,'Meaning':meaning,'Understand':understand,'Speak':practise,'Independent recall':recall,'Reveal and compare':rate};
function backActivity(){
  const previous=visited.pop();
  if(!previous)return;
  if(activityName==='Independent recall'||activityName==='Reveal and compare')assisted=true;
  activityName='';activities[previous]?.();
}
function facilitatorUrl(task){return '/api/facilitator/'+encodeURIComponent(row.id)+'/'+task+(isDraft?'?draft=true':'');}
function facilitatorButton(label,task){
  return button(label,async()=>{stop();const audio=new Audio(facilitatorUrl(task));activeAudio=audio;
    audio.onended=()=>{if(activeAudio===audio)notice.textContent='Facilitator finished.';};
    try{await audio.play();if(activeAudio===audio)notice.textContent='AI facilitator · speaking';}
    catch{if(activeAudio===audio)notice.textContent='Spoken guide unavailable. '+(task==='recall'?row.recall.prompt:task==='meaning'?row.recall.cue:'Read the on-screen instruction.');}});
}
async function scaffold(){
  if(preview)return;
  const epoch=viewEpoch;
  const choice=await request('/api/learning/selection?lesson='+encodeURIComponent(row.id));
  if(epoch!==viewEpoch||!choice.scaffold)return;
  const panel=node('section');panel.append(node('h3','A familiar way in'),node('p',choice.scaffold.reason));
  if(choice.scaffold.text)panel.append(node('p',choice.scaffold.text));
  else if(choice.scaffold.lesson===row.id)panel.append(modelPlayer('expression','Hear the approved example',null,false));
  else panel.append(anchor('Hear the related expression','/lesson.html?id='+encodeURIComponent(choice.scaffold.lesson)));
  root.append(panel);
}
function screen(task,title){
  closeSpokenResponse?.();disposeGuided?.();
  if(activityName && task!==activityName && activities[activityName])visited.push(activityName);
  activityName=task;const back=document.querySelector("#previous");back.hidden=!visited.length||task==="Session complete";back.onclick=backActivity;
  const stages=['Discover','Understand','Independent recall'];
  const index=stages.indexOf(task);
  document.querySelector('#position').textContent=index>=0?['Discover','Understand','Recall'][index]:task;
  const tabs=document.querySelector('#activityTabs');tabs.replaceChildren();
  if(['Discover','Understand','Meaning','Speak','Independent recall','Reveal and compare'].includes(task)){
    for(const [label,open] of [['Discover',learn],['Understand',understand],['Recall',recall]]){
      const b=button(label,()=>{if(task==='Independent recall'&&label!=='Recall')assisted=true;return open();});
      b.setAttribute('aria-current',String(label===task || label==='Recall' && ['Independent recall','Reveal and compare'].includes(task)));tabs.append(b);
    }
  }
  viewEpoch++;stop();discardComparisons();root.replaceChildren();notice.textContent='';
  root.append(node('p',(preview?'Curator · learner preview':'Learner')+' / '+task,'eyebrow'),node('h1',title));
  if(!preview && session.queue?.length && !['Session complete','Activity saved'].includes(task)){
    const i=session.queue.indexOf(row.id);
    document.querySelector('#position').textContent='Expression '+(i+1)+' of '+session.queue.length+' · '+task;
    const nav=document.querySelector('#expressionNav');nav.replaceChildren();
    if(i>0)nav.append(anchor('Previous expression',sessionLink(i-1)));
    if(i+1<session.queue.length)nav.append(anchor('Next expression',sessionLink(i+1)));
    nav.append(button('Skip',skip),button('Finish session',()=>finish()));
  }else if(['Session complete','Activity saved'].includes(task)){document.querySelector('#expressionNav').replaceChildren();}

}
function modelPlayer(kind,label,idx=null,primary=true){
  const box=node('div',null,'model-player'), a=node('audio'), status=node('span');
  a.preload='none';
  const seek=node('input');seek.type='range';seek.min=0;seek.step=.01;seek.value=0;seek.disabled=true;seek.setAttribute('aria-label',label+' playback position');
  const play=button(label,async()=>{
    if(!a.paused){a.pause();return;}
    const epoch=viewEpoch;await request(base);
    if(epoch!==viewEpoch)return;
    stop();activeAudio=a;
    if(!a.src)a.src=media(kind,idx);
    a.playbackRate=Number(speed.value);await a.play();
  },primary);
  const speed=node('select');speed.setAttribute('aria-label','Playback speed');
  for(const n of [.75,1,1.25])speed.add(new Option(n+'×',n,false,n===1));
  speed.onchange=()=>a.playbackRate=Number(speed.value);
  a.onplay=()=>play.textContent='Pause · listening';
  a.onpause=()=>play.textContent=label;
  a.onended=async()=>{play.textContent='Replay';status.textContent='Heard.';
    try{await track(kind==='meaning'?'meaning':kind==='context'?'recording_context':(kind==='original'||kind==='in_context')?'source_listen':idx==null?'listen':'chunk');}catch(e){notice.textContent=e.message;}};
  a.onerror=()=>{status.textContent='Playback interrupted. Retry or use text help.';a.removeAttribute('src');};
  a.onloadedmetadata=()=>{if(Number.isFinite(a.duration)){seek.max=a.duration;seek.disabled=false;}};
  a.ontimeupdate=()=>seek.value=a.currentTime;
  seek.oninput=()=>a.currentTime=Number(seek.value);
  const controls=node('details',null,'transport');controls.append(node('summary','Playback controls'),seek,speed);
  if(primary){
    play.className='orb orb-play';play.setAttribute('aria-label',label);play.innerHTML='<span class="orb-ring"></span><span class="orb-core">'+roomIcons.play+'</span>';
    const caption=node('span',label,'orb-label');a.onplay=()=>{play.classList.add('active');caption.textContent='Listening · pause';};
    a.onpause=()=>{play.classList.remove('active');caption.textContent=label;};
    const ended=a.onended;a.onended=async()=>{await ended();play.innerHTML='<span class="orb-core">'+roomIcons.play+'</span>';caption.textContent='Replay';};
    box.append(a,play,caption,status,controls);
  }else box.append(a,play,status,controls);return box;
}
function textHelp(){
  const d=node('details');d.append(node('summary','Read meaning and language notes'),node('p',row.recall.cue));
  const roman=row.roman||row.units?.[0]?.roman;if(roman)d.append(node('p',roman));
  const script=row.transcript||row.units?.[0]?.kannada;if(script && !(row.transcript && localStorage.getItem('maatu.script')==='on' && ['Discover','Reveal and compare'].includes(activityName))){const details=node('details');details.open=localStorage.getItem('maatu.script')==='on';details.append(node('summary','Kannada script'),node('p',script));d.append(details);}
  for(const [k,label] of [['context','Context'],['dialect','Region'],['vocabulary','Vocabulary'],['equivalent','Familiar equivalent']])if(row[k])d.append(node('p',label+' · '+row[k]));
  if(row.recording_context&&!row.parent)d.append(modelPlayer('context','Play spoken context',null,false));
  if(row.complete_playback)d.append(modelPlayer('original','Play complete source recording',null,false));
  if(row.specific_context)d.append(node('p',row.specific_context));
  return d;
}
function shortcuts(){
  const d=node('details');d.append(node('summary','Revisit or get help'));
  for(const [text,fn] of [['Hear expression',learn],['Hear meaning',meaning],['Test my understanding',understand],['Revisit speaking practice',practise],['Independent recall',recall]])
    d.append(button(text,fn));
  root.append(d);
  if(row.children?.length){for(const child of row.children)d.append(anchor('Practise a shorter item',isDraft?'/lesson.html?draft=1&preview=1&id='+encodeURIComponent(child):'/lesson.html?id='+encodeURIComponent(child)));}
  for(const id of row.teaching_examples||[])d.append(anchor('Hear the speaker’s example', '/lesson.html?id='+encodeURIComponent(id)));
  if(row.activity){d.append(node('p','Curator-reviewed speaking prompt · '+row.activity),button('I tried this speaking task',async()=>{await track('contextual');notice.textContent='Speaking practice recorded.';}));}
  if(!preview)d.append(button('I used this in conversation',async()=>{await track('real_world');notice.textContent='Real-world use recorded as your report.';}));
  if(!preview)d.append(button(bookmarked?'Remove bookmark':'Bookmark expression',async()=>{
    const r=await request('/api/learning/'+row.id+'/bookmark',{enabled:!bookmarked,version:row.recall.version});
    bookmarked=r.bookmarked;notice.textContent=bookmarked?'Bookmarked in My Language.':'Bookmark removed.';
    root.querySelector('button.bookmark').textContent=bookmarked?'Remove bookmark':'Bookmark expression';
  }));
  if(!preview)d.lastChild.classList.add('bookmark');
  const optional=[...root.querySelectorAll(':scope > details')].filter(el=>el!==d && !el.querySelector('.hands-panel'));
  for(const el of optional)d.append(el);
}
function learn(){
  screen('Discover',row.roman||row.title);if(row.edited_sequence)root.append(node('p','Edited practice sequence of approved excerpts.'));
  if(localStorage.getItem('maatu.script')==='on' && row.transcript)root.append(node('p',row.transcript));
  if(supported){
    root.append(modelPlayer('expression',row.parent?(row.unit_kind==='word'?'Play word':'Play phrase'):row.teaching_role==='headword'?'Hear the headword':row.teaching_role==='example'?'Hear the example sentence':'Play complete expression'));
    if(row.parent)root.append(modelPlayer('in_context','Hear in context',null,false));
  }
  else if(row.parent){
    if(row.unit_kind==='bridge')root.append(node('p','Reviewed Kannada alternative to “'+row.equivalent+'”. The recording contains the original wording.'));
    root.append(modelPlayer('in_context',row.unit_kind==='bridge'?'Hear the original wording':'Hear this in context'),node('p',row.recall.cue));
  }
  else root.append(node('p','Text-supported practice · reference audio unavailable.'),node('p',row.units?.[0]?.roman||row.recall.cue));
  root.append(button('Understand the meaning',meaning),textHelp());if(supported||row.parent)root.append(button('Hands-free Listen Mode',()=>{if(!preview)return guidedPractice('learn');screen('Speak','Hands-free preview');const panel=handsFree();root.append(panel);panel.querySelector('button').click();},true));shortcuts();
}
function understand(){
  screen('Understand','What does this mean?');
  if(!supported&&!row.parent){meaning();return;}
  if(row.parent&&!supported)root.append(node('p',(row.unit_kind==='bridge'?'Consider the alternative ':'Listen for ')+(row.roman||row.title)),modelPlayer('in_context','Hear the source expression'));
  else root.append(modelPlayer('expression','Play the expression'));
  root.append(button('Reveal meaning',()=>{
    stop();root.replaceChildren(node('p','Understand','eyebrow'),node('h1','Check the meaning'),node('p',row.recall.cue,'reviewed-cue'));
    root.append(row.specific_meaning?modelPlayer('meaning','Play expression meaning'):facilitatorButton('Hear reviewed meaning','meaning'));
    for(const [label,kind] of [['I understood','comprehended'],['I needed the meaning','meaning_help']]){
      root.append(button(label,async()=>{
        await track(kind);screen('Understand','Practice saved');
        if(kind==='meaning_help')await scaffold();
        root.append(button('Hear it again',learn),button('Try independent recall',recall),anchor('Finish session','/home.html'));
      }));
    }
  }));
}
function meaning(){
  screen('Meaning','What it means');
  root.append(node('p',row.recall.cue,'reviewed-cue'));
  if(row.specific_meaning)root.append(modelPlayer('meaning','Play expression meaning'));
  root.append(textHelp());
  root.append(facilitatorButton('AI facilitator · hear the reviewed meaning','meaning'),button('Practise saying it',practise,!row.specific_meaning));shortcuts();
}
function handsFree(){
  const panel=node('section',null,'hands-panel'),audio=node('audio'),progress=node('p','Ready. One tone starts your turn; two finish it.');progress.setAttribute('role','status');
  const reference=row.parent&&!supported?{src:media('in_context'),label:'Hear the original source context',kind:'source_listen'}:{src:media('expression'),label:'Listen to the complete expression',kind:'listen'};
  const steps=[{src:facilitatorUrl('instructions'),label:'AI facilitator · instructions',kind:null},reference];
  if(row.specific_meaning)steps.push({src:media('meaning'),label:'Listen to the expression meaning',kind:'meaning'});
  else steps.push({src:facilitatorUrl('meaning'),label:'AI facilitator · reviewed meaning',kind:null});
  for(const s of row.segments)steps.push({src:media('expression',s.idx),label:(row.chain_drill?'Chain pair ':'Practice chunk ')+(s.idx+1),kind:'chunk',repeat:true});
  steps.push({...reference,label:row.parent?'Hear the context, then try the learning item':'Repeat the complete expression',repeat:true});
  let index=0,controller,deadline=0;
  const extend=button('Extend by 5 seconds',()=>{deadline+=5000;});extend.hidden=true;
  const start=button('Start hands-free',async()=>{
    stop();controller=new AbortController();run=controller;activeAudio=audio;
    const signal=controller.signal;start.hidden=true;pause.hidden=false;
    try{
      while(index<steps.length){
        const s=steps[index];progress.textContent=s.label;
        try{await playAudioEl(audio,s.src,signal);}catch(e){if(s.kind||signal.aborted)throw e;}
        if(s.kind)await track(s.kind);
        if(signal.aborted)return;
        if(s.repeat){const gap=speakingWindowMs(audio.duration*1000,Number(localStorage.getItem('maatu.pace')));try{await playAudioEl(audio,facilitatorUrl('turn'),signal);}catch{if(signal.aborted)return;}progress.textContent='Your turn · speak aloud';playBeep();deadline=performance.now()+gap;extend.hidden=false;while(performance.now()<deadline)await waitForGap(Math.min(deadline-performance.now(),250),signal);extend.hidden=true;playEndTone();}
        index++;
      }
      progress.textContent='Sequence complete. Ready to try recall?';index=0;start.textContent='Replay sequence';
    }catch{if(!signal.aborted)progress.textContent='Playback interrupted. Retry this step.';}
    finally{start.hidden=false;pause.hidden=true;extend.hidden=true;}
  });
  const pause=button('Pause sequence',()=>{controller?.abort();audio.pause();start.textContent='Resume sequence';progress.textContent='Paused at this turn.';});
  pause.hidden=true;
  const end=button('Stop sequence',()=>{controller?.abort();audio.pause();index=0;start.textContent='Start hands-free';progress.textContent='Stopped.';});
  const replay=button('Replay turn',async()=>{controller?.abort();audio.pause();while(start.disabled)await new Promise(resolve=>setTimeout(resolve,20));start.click();});
  panel.append(node('h3','Hands-free Listen Mode'),audio,start,pause,replay,end,extend,progress);return panel;
}
function practise(){
  screen('Speak','Your turn.');root.append(node('p',supported?'Listen, then repeat in your own voice.':row.parent?'Hear the original context and try the learning item aloud.':'Practise aloud using the text. There is no reference recording for comparison.'));
  if(row.parent)root.append(modelPlayer('in_context','Hear the source expression',null,false));
  if(supported){
    root.append(modelPlayer('expression','Repeat the expression',null,false));
    if(row.segments.length){
      const select=node('select');select.setAttribute('aria-label','Approved practice chunk');
      row.segments.forEach(s=>select.add(new Option((row.chain_drill?'Pair ':'Chunk ')+(s.idx+1),s.idx)));
      const part=node('div');const change=()=>{stop();part.replaceChildren(modelPlayer('expression','Play approved chunk',Number(select.value),false));};
      change();const d=node('details');d.append(node('summary','Pronunciation help'),select,part);root.append(d);select.onchange=change;
    }
    const hands=node('details');hands.append(node('summary','Hands-free practice'),handsFree());root.append(hands);const d=node('details'),rec=node('button','Record a private comparison'),area=node('div');area.setAttribute('aria-live','polite');
    d.append(node('summary','Compare by ear (optional)'),rec,area);root.append(d);
    rec.addEventListener('click',stop);wireComparison(rec,area);
  }
  scaffold().catch(()=>{});
  root.append(button('I practised aloud · try recall',async()=>{await track('practice');await recall();},true),textHelp());shortcuts();
}
async function recall(){
  screen('Independent recall','How would you say it?');attempt=crypto.randomUUID();
  const epoch=viewEpoch;
  const prompted=review('prompt').then(()=>true,()=>false);
  if(row.specific_meaning && row.recall.cue.startsWith('Listen to the recorded meaning.'))root.append(modelPlayer('meaning','Hear the recorded meaning',null,false));
  else root.append(facilitatorButton('AI facilitator · hear recall cue','recall'));
  if(!preview && row.spoken_check)root.append(spokenCheck({ready:prompted,onStart:stop,onFinish:async result=>{
    if(viewEpoch!==epoch)return;
    await review('reveal');if(viewEpoch!==epoch)return;
    rate();const after=viewEpoch,controller=new AbortController(),audio=new Audio();run=controller;activeAudio=audio;
    const feedback=node('p',result.message||'Compare with the reviewed reference.','reviewed-cue');
    feedback.setAttribute('role','status');
    root.querySelector('h1').after(feedback);
    if(result.outcome==='bridge' && !supported)feedback.append(' The recording plays the original familiar wording.');

    await speakResponse(result,controller.signal,audio);
    if(viewEpoch!==after||controller.signal.aborted)return;
    if(supported||row.parent)await playAudioEl(audio,media(supported?'expression':'in_context'),controller.signal).catch(()=>{});
    if(viewEpoch===after && ['partial','different','bridge'].includes(result.outcome))await scaffold().catch(()=>{});
  }}));
  // During recall the only text support is the reviewed, answer-free cue.
  root.append(node('p',row.recall.prompt||row.recall.cue),button('Reveal expression',async()=>{
    if(!await prompted)await review('prompt');await review('reveal');if(viewEpoch===epoch)rate();
  },true));
}
function rate(){
  screen('Reveal and compare',row.roman||row.title);
  if(localStorage.getItem('maatu.script')==='on'&&row.transcript)root.append(node('p',row.transcript));
  if(supported){root.append(modelPlayer('expression',row.parent?(row.unit_kind==='word'?'Play word':'Play phrase'):'Play reference'));if(row.parent)root.append(modelPlayer('in_context','Hear in context'));}
  else if(row.parent)root.append(modelPlayer('in_context',row.unit_kind==='bridge'?'Hear the original wording':'Hear this in context'));else root.append(node('p',row.units?.[0]?.roman||row.recall.cue));
  root.append(textHelp());
  if(supported){
    const d=node('details'),b=node('button','Record my comparison'),area=node('div');
    d.append(node('summary','Compare my attempt'),b,area);root.append(d);b.addEventListener('click',stop);wireComparison(b,area);
  }
  const group=node('section');group.append(node('h2','How did that feel?'));
  const save=async key=>{group.inert=true;try{const result=assisted&&key==='remembered'?'supported':key;const saved=await review('rate',result);await complete(result,saved.due_at);}finally{group.inert=false;}};
  group.append(button('Remembered',()=>save('remembered'),true),button('Needed help',()=>{
    group.replaceChildren(node('h2','What was difficult?'));
    for(const [key,label] of [['meaning','Understanding the meaning'],['recognized','Recalling the words'],['retrieval','Saying it aloud']])group.append(button(label,()=>save(key)));
  }));root.append(group);
}
function sessionLink(i){return '/lesson.html?id='+encodeURIComponent(session.queue[i])+'&continue=1&mode='+(session.modes?.[session.queue[i]]||'learn');}
async function skip(){await track('skip');await complete('skip',null);}
function finish(outcome,due){
  const index=session.queue.indexOf(row.id);
  const more=!!outcome&&index+1<session.queue.length;
  visited=[];activityName='';screen(more?'Activity saved':'Session complete',more?'Ready for the next expression?':'Practice complete.');
  if(more)root.append(anchor('Continue practice',sessionLink(index+1)));
  sessionStorage.removeItem('maatu.resume');
  const count=session.items.filter(i=>i.outcome!=='skip').length,skips=session.items.length-count;
  root.append(node('p',count+' self-assessment(s) saved · '+skips+' skipped.'));
  if(due){const mins=Math.max(1,Math.round((Date.parse(due)-Date.now())/60000));root.append(node('p',mins>720?(mins<2160?'Next review tomorrow.':'Next review in '+Math.round(mins/1440)+' days.'):'Next review in about '+mins+' minutes.'));}
  if(outcome==='skip')root.append(node('p','Skipped. Your review schedule is unchanged.'));
  root.append(anchor('Finish session','/home.html'),anchor('Explore more expressions','/home.html#explore'));
}
async function complete(outcome,due){
  if(preview){screen('Learner preview','Preview complete.');root.append(anchor('Return to Studio',document.querySelector('#exit').href));return;}
  session.items.push({id:row.id,outcome});sessionStorage.setItem('maatu.session',JSON.stringify(session));
  finish(outcome,due);

  if(['retrieval','recognized','help','supported'].includes(outcome))await scaffold().catch(()=>{});
  if(outcome==='meaning')root.append(button('Revisit the explanation',meaning));
}
async function init(){
  const identity=await request('/api/session');
  shellNav(identity,"practice");showDemoRole(identity,stop);
  preview=identity.role==='operator';isDraft=preview&&params.get('draft')==='1';
  document.querySelector('#identity').textContent=preview?'Curator · learner preview':'Learner';
  const id=encodeURIComponent(params.get('id')||'');
  base=isDraft?'/api/studio/'+id+'/rehearsal':'/api/lessons/'+id;
  row=await request(base);if(!isDraft)base='/api/lessons/'+encodeURIComponent(row.id);
  if(preview){const exit=document.querySelector('#exit');exit.href=isDraft?'/studio.html?draft='+row.id.split('~')[0]:'/home.html#contributions';exit.textContent=isDraft?'Return to Studio':'My Contributions';}
  if(preview&&row.siblings?.length>1){const nav=document.querySelector('#expressionNav'),i=row.siblings.indexOf(row.id);for(const [delta,label] of [[-1,'Previous expression'],[1,'Next expression']])if(row.siblings[i+delta])nav.append(anchor(label,'/lesson.html?id='+encodeURIComponent(row.siblings[i+delta])+(preview?'&preview=1':'')+(isDraft?'&draft=1':'')));}
  if(!row.recall){screen('Catalog',row.title);root.append(node('p','No approved audio or recall cue available.'),anchor('Return home','/home.html'));return;}
  supported=!!row.audio.full?.available;
  if(!preview){
    session.limit=Number(localStorage.getItem('maatu.length'))||5;
    const due=await request('/api/review/today'), catalog=params.has('session')?await request('/api/lessons'):[];
    const ids=[row.id,...due.filter(i=>i.due_at&&(i.audio_supported||i.context_audio)).map(i=>i.lesson),...catalog.filter(r=>r.has_audio&&r.has_cue).sort((a,b)=>Number(b.isolated_audio)-Number(a.isolated_audio)||Number(b.in_context)-Number(a.in_context)).map(r=>r.id)];
    session.queue=[...new Set(ids)].slice(0,params.has('session')?session.limit:1);
    session.modes=Object.fromEntries(due.filter(i=>i.due_at).map(i=>[i.lesson,'recall']));
    if(params.has('continue')){try{session=JSON.parse(sessionStorage.getItem('maatu.session'))||session;}catch{}}
    if(!Array.isArray(session.queue)||!session.queue.includes(row.id))session={queue:[row.id],items:[]};sessionStorage.setItem('maatu.session',JSON.stringify(session));
    const h=await request('/api/learning/progress');bookmarked=!!h.find(i=>i.lesson===row.id)?.bookmarked;
    await track('visit');sessionStorage.setItem('maatu.resume',row.id);
  }
  if(params.has('guided')&&!preview){guidedPractice(params.get('mode'));return;}
  if(params.has('continue')&&params.get('mode')==='recall'&&row.unit_kind==='context')understand();else if(params.get('mode')==='recall')await recall();else if(params.get('mode')==='understand')understand();else if(params.get('mode')==='supported')practise();else learn();
}
window.addEventListener('pagehide',()=>{viewEpoch++;stop();});window.addEventListener('pageshow',e=>{if(e.persisted)location.reload();});
init().catch(e=>{notice.textContent=e.message;root.append(anchor('Return home','/home.html'));});