// One abortable turn owns playback or command capture. Learner practice speech is never captured.
let disposeGuided=null;
async function commandTurn(signal, status) {
  let take,timer,permissionTimer,finish,inputError='Microphone unavailable. Choose a feedback button.';
  const capture = new Promise(resolve => { finish=resolve; });
  function cancel(){cancelCapture();finish(null);}
  signal.addEventListener('abort',cancel,{once:true});
  try {
    status.textContent='Waiting for microphone permission. Buttons are available.';
    permissionTimer=setTimeout(()=>{inputError='Microphone permission timed out. Choose a feedback button.';cancel();},8000);
    const started=startTake(finish).then(t=>{
      if(signal.aborted){t.cancel();return;}
      take=t;clearTimeout(permissionTimer);
      status.textContent='Listening for a command · Remembered, Need help, Repeat, Skip or Stop';
      timer=setTimeout(()=>take.stop(),2800);
    }).catch(e=>{if(e.name==='NotAllowedError')inputError='Microphone permission denied. Choose a feedback button.';finish(null);});
    const blob=await capture;
    if(signal.aborted)return null;
    if(!blob)throw Error(inputError);
    await started;
    status.textContent='Checking the command on this laptop…';
    const responseControl=new AbortController();
    const cancelRequest=()=>responseControl.abort();
    signal.addEventListener('abort',cancelRequest,{once:true});
    const timeout=setTimeout(cancelRequest,10000);
    try{
      const result=await fetch('/api/learning/voice-command',{method:'POST',signal:responseControl.signal,
        headers:{'Content-Type':blob.type,'X-Maatu-Command-Turn':'local'},body:blob});
      if(result.status===503)throw Error('Local voice recognition is unavailable. Choose a feedback button.');
      if(!result.ok)return null;
      const {command}=await result.json();
      return ['remembered','need help','repeat','skip','stop'].includes(command)?command:null;
    }finally{clearTimeout(timeout);signal.removeEventListener('abort',cancelRequest);}
  } finally {
    clearTimeout(timer);clearTimeout(permissionTimer);signal.removeEventListener('abort',cancel);
    if(take)take.cancel();
  }
}

function guidedPractice(mode='learn', commands=false){
  if(preview || (!supported&&!row.parent)){learn();return;}
  const independent=mode==='recall', comprehension=mode==='understand'||row.unit_kind==='context';
  const activity=comprehension?'Understand':independent?'Recall':'Discover';
  screen('Guided practice',activity==='Recall'?'How would you say it?':activity==='Understand'?'What does it mean?':'Listen and try it');
  const epoch=viewEpoch, current=()=>epoch===viewEpoch;
  let stage=0,controller,deadline=0,phase='',busy=false,pendingAdvance=false,heardAnswer=false;
  let seconds=row.interval?(row.interval[1]-row.interval[0])/1000:0;
  attempt=crypto.randomUUID();
  const guide=task=>facilitatorUrl(task);
  const ref=supported?media('expression'):media('in_context');
  const refText=supported?(row.parent?'Listen to the reviewed '+row.unit_kind:'Listen to the expression'):'Hear the original wording in context';
  const meaningAudio=row.specific_meaning?media('meaning'):guide('meaning');
  const status=node('p','','reviewed-cue');status.setAttribute('role','status');
  const helpText=node('p'),actions=node('div'),tools=node('div'),audio=new Audio();
  actions.className='guide-actions';tools.className='guide-actions';helpText.className='translit';
  const voice=node('label'),enable=node('input');enable.type='checkbox';enable.checked=commands;
  enable.setAttribute('aria-label','Use microphone for local feedback commands');
  voice.append(enable,' Voice commands on this laptop');
  voice.title='Only the short feedback turn goes to this laptop. Command audio is discarded.';
  const pause=button('Pause',()=>{if(phase==='paused')play();else halt('Paused. Resume this turn.');});
  const repeat=button('Repeat',()=>repeatTurn());
  const extra=button('More time (+5s)',()=>{deadline+=5000;});extra.hidden=true;
  const remember=button('Remembered',()=>submit('remembered'),true),help=button('Need help',()=>submit('need help'));
  const advance=button('Continue',()=>{if(pendingAdvance)next();else {stage++;play();}});
  const mic=button('Listen for command',()=>listenCommand());
  const nav=document.querySelector('#expressionNav');nav.replaceChildren(button('Skip',()=>submit('skip')),button('Finish session',end));
  actions.append(remember,help,advance);tools.append(pause,repeat,extra);
  root.querySelector('.eyebrow').textContent=activity+' · AI voice guide';
  document.querySelector('#position').textContent='Expression '+(session.queue.indexOf(row.id)+1)+' of '+session.queue.length;
  root.append(status,helpText,actions,tools,voice,mic);
  let assessment=null;
  const steps=[];
  const say=(text,src,kind)=>steps.push({text,src,kind});
  const reference=()=>say(refText,ref,supported?'listen':'source_listen');
  const first=!session.items.length;
  if(first)say('Listen to the instructions.',guide('instructions'));
  if(comprehension){
    say('Listen and recall the meaning.',guide('understand'));reference();
    steps.push({turn:true});say(row.recall.cue,meaningAudio,'meaning');
  } else {
    if(!independent){
      if(row.parent)helpText.textContent=(row.unit_kind==='bridge'?'Reviewed alternative · ':'')+(row.roman||'');
      if(!supported)say('The recording contains the source context.',guide('context'));
      reference();say(row.recall.cue,meaningAudio,'meaning');
    }
    steps.push({prompt:true});
    say('Your turn. Say the expression aloud.',guide('turn'));
    if(independent || row.context_prompt && row.recall.prompt===row.context_prompt){
      say(row.recall.prompt||row.recall.cue,row.specific_meaning&&row.recall.cue.startsWith('Listen to the recorded meaning')?media('meaning'):guide('recall'));
    }
    steps.push({turn:true},{reveal:true});
    if(first||independent)say('Compare with the recording.',guide(!supported?'context':'reference'));
    reference();
  }
  say('Choose Remembered or Need help.',guide(first?'feedback':'feedback-short'));
  function controls(){
    const feedback=phase==='feedback';
    remember.hidden=help.hidden=!feedback;advance.hidden=phase!=='failed'&&!pendingAdvance;
    mic.hidden=!enable.checked||!feedback||!!controller;
    pause.hidden=feedback||phase==='failed'||pendingAdvance;pause.textContent=phase==='paused'?'Resume':'Pause';
    extra.hidden=phase!=='turn';
    actions.hidden=remember.hidden&&advance.hidden;tools.hidden=pendingAdvance;
    pause.classList.toggle('primary',!feedback);
  }
  function abort(){controller?.abort();controller=null;audio.pause();}
  function halt(text){abort();phase='paused';status.textContent=text;controls();}
  function end(){abort();finish();const a=new Audio(guide('finished'));activeAudio=a;a.play().catch(()=>{});}
  function repeatTurn(){
    if(busy||pendingAdvance)return;
    abort();
    if(phase==='feedback'){stage=0;heardAnswer=true;helpText.textContent='';}
    play();
  }
  enable.onchange=()=>{
    if(phase!=='feedback')return;
    if(enable.checked)listenCommand();else{abort();status.textContent='Choose your feedback.';controls();}
  };
  function start(){
    abort();controller=new AbortController();run=controller;activeAudio=audio;return controller.signal;
  }
  async function listenCommand(){
    if(!current()||phase!=='feedback'||busy||!enable.checked)return;
    const signal=start();controls();
    let word,message='No clear command. Choose a button or try the microphone again.';
    try{word=await commandTurn(signal,status);}catch(e){if(/^(Microphone|Local voice)/.test(e.message))message=e.message;}
    if(signal.aborted||!current())return;
    controller=null;controls();
    if(!word){status.textContent=message;return;}
    if(word==='repeat')repeatTurn();else if(word==='stop')end();else await submit(word);
  }
  async function play(){
    if(!current()||busy)return;
    const signal=start();phase='playing';controls();
    try{
      while(stage<steps.length && !signal.aborted){
        const s=steps[stage];
        if(s.prompt){helpText.textContent='';await review('prompt');}
        else if(s.reveal){
          await review('reveal');
          if(!signal.aborted)helpText.textContent=(row.unit_kind==='bridge'?'Reviewed alternative · ':'')+(row.roman||'');
        }
        else if(s.turn){
          status.textContent='Your turn · answer aloud';phase='turn';controls();playBeep();
          deadline=performance.now()+speakingWindowMs(seconds*1000,Number(localStorage.getItem('maatu.pace')));
          let checking=false,box;
          if(independent&&!heardAnswer&&!comprehension&&row.spoken_check){
            box=spokenCheck({onStart:()=>{checking=true;},onFinish:r=>{assessment=r;checking=false;deadline=0;}});
            root.insertBefore(box,voice);
          }
          try{
            while(checking||performance.now()<deadline)await waitForGap(200,signal);
          }finally{if(box){closeSpokenResponse?.();box.remove();}}
          if(assessment){status.textContent=assessment.message||'Compare with the recording.';await speakResponse(assessment,signal,audio);}
          playEndTone();
        }else{
          phase='playing';controls();status.textContent=s.text;
          await playAudioEl(audio,s.src,signal);
          if(signal.aborted)return;
          if(s.kind==='listen'||(s.kind==='source_listen'&&comprehension))seconds=audio.duration||seconds;
          if(s.kind)await track(s.kind);
          if(assessment && ['partial','different','bridge'].includes(assessment.outcome) && s.src===ref){
            const choice=await request('/api/learning/selection?lesson='+encodeURIComponent(row.id));
            if(choice.scaffold && !signal.aborted){
              status.textContent=choice.scaffold.reason;
              if(choice.scaffold.text)await playAudioEl(audio,guide('scaffold'),signal);
              else if(choice.scaffold.lesson){
                const related='/api/lessons/'+encodeURIComponent(choice.scaffold.lesson);
                const detail=await request(related);
                await playAudioEl(audio,related+(detail.audio.full?.available?'/long_audio':'/audio/in_context'),signal);
              }
            }
            assessment=null;
          }
        }
        if(signal.aborted)return;
        stage++;
      }
      if(signal.aborted||!current())return;
      controller=null;phase='feedback';status.textContent='How did that feel?';controls();
      if(enable.checked)listenCommand();
    }catch{
      if(signal.aborted||!current())return;
      controller=null;
      if(stage===0 && !navigator.userActivation?.hasBeenActive){
        phase='paused';controls();pause.textContent='Start audio';status.textContent='Tap Start audio to begin guided practice.';return;
      }
      phase='failed';controls();
      // Do not skip a failed authentic reference or a failed durable event and then score it.
      const s=steps[stage];advance.hidden=!s.src||s.src===ref||s.src===media('meaning');
      status.textContent=(s.text||'This turn')+' · Audio or saving interrupted. Repeat to retry, or skip this item.';
    }
  }
  async function next(){
    if(!current()||busy)return;
    const i=session.queue.indexOf(row.id),id=session.queue[i+1];
    if(!id){end();return;}
    busy=true;
    try{
      const url='/api/lessons/'+encodeURIComponent(id);
      const [detail,choice]=await Promise.all([request(url),request('/api/learning/selection?lesson='+encodeURIComponent(id))]);
      if(!current())return;
      if(!detail.recall)throw Error('The next item changed. Finish or return to Explore.');
      row=detail;base=url;supported=!!detail.audio.full?.available;
      history.replaceState(null,'',sessionLink(i+1)+'&guided=1');
      sessionStorage.setItem('maatu.resume',row.id);await track('visit');
      if(current())guidedPractice(choice.mode,enable.checked);
    }catch(e){if(current()){pendingAdvance=true;phase='failed';status.textContent=e.message;controls();}}
    finally{busy=false;}
  }
  async function submit(word){
    if(!current()||busy||pendingAdvance||(word!=='skip'&&phase!=='feedback'))return;
    busy=true;const signal=start();phase='saving';controls();status.textContent='Saving…';
    try{
      const outcome=word==='skip'?'skip':word==='need help'?'help':independent&&!heardAnswer?'remembered':'supported';
      if(word==='skip')await track('skip');
      else if(comprehension)await track(word==='need help'?'meaning_help':'comprehended');
      else await review('rate',outcome);
      if(!current())return;
      session.items.push({id:row.id,outcome});sessionStorage.setItem('maatu.session',JSON.stringify(session));
      pendingAdvance=true;
      if(word==='need help'){
        const choice=await request('/api/learning/selection?lesson='+encodeURIComponent(row.id));
        if(!current())return;
        if(choice.scaffold){
          status.textContent=choice.scaffold.reason;
          helpText.textContent=choice.scaffold.text||'';
          await playAudioEl(audio,guide('help-context'),signal);
          if(choice.scaffold.text)await playAudioEl(audio,guide('scaffold'),signal);
          else if(choice.scaffold.lesson){
            const related='/api/lessons/'+encodeURIComponent(choice.scaffold.lesson);
            const item=await request(related);
            await playAudioEl(audio,related+(item.audio.full?.available?'/long_audio':'/audio/in_context'),signal);
          }
        }else{
          status.textContent='Hear the reviewed meaning and recording again.';
          await playAudioEl(audio,meaningAudio,signal);
          await playAudioEl(audio,ref,signal);
        }
      }
    }catch(e){
      if(!current()||signal.aborted)return;
      status.textContent=pendingAdvance?'Response saved. Help audio interrupted. Continue when ready.':e.message;
      phase=pendingAdvance?'failed':'feedback';controls();return;
    }finally{busy=false;}
    if(current()&&!signal.aborted)next();
  }
  // Leaving the tab must close a command microphone even during a permission prompt.
  function visibility(){
    if(!current()){document.removeEventListener('visibilitychange',visibility);return;}
    if(document.hidden && !busy){if(phase==='feedback'){abort();controls();}else halt('Paused while the tab was hidden.');}
  }
  document.addEventListener('visibilitychange',visibility);
  disposeGuided=()=>{abort();document.removeEventListener('visibilitychange',visibility);disposeGuided=null;};
  controls();play();
}
