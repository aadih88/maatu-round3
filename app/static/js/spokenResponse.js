// Each button press authorizes one short local check. The result never rates a review.
let closeSpokenResponse=null;
function spokenCheck({ready=Promise.resolve(true),onStart=()=>{},onFinish}){
  const box=node('section'),status=node('p'),controls=node('div');
  const familiar=node('input');familiar.type='checkbox';
  const epoch=viewEpoch, url='/api/learning/'+encodeURIComponent(row.id)+'/spoken/'+attempt;
  let take,timer,permissionTimer,timeout,ended=false,active=false;
  const controller=new AbortController();
  const current=()=>!ended&&epoch===viewEpoch;
  function clean(){
    clearTimeout(timer);clearTimeout(permissionTimer);clearTimeout(timeout);
    if(active)cancelCapture();
    controller.abort();ended=true;
    document.removeEventListener('visibilitychange',hidden);
    if(closeSpokenResponse===clean)closeSpokenResponse=null;
  }
  function hidden(){if(document.hidden&&current()){clean();box.replaceChildren(node('p','Recording stopped. Reveal or resume when ready.'));}}
  function completed(result){if(current()){clean();box.remove();onFinish(result);}}
  function fallback(text){
    if(!current())return;
    status.textContent=text;
    controls.replaceChildren(button('Compare with reference',()=>completed({outcome:'uncertain'})));
  }
  async function process(blob){
    clearTimeout(timer);clearTimeout(permissionTimer);take=null;
    if(!current())return;
    if(!blob){fallback('No response captured. You can compare by ear.');return;}
    status.textContent='Checking on this laptop…';
    controls.replaceChildren(button('Skip check',()=>completed({outcome:'uncertain'})));
    timeout=setTimeout(()=>controller.abort(),18500);
    try{
      const r=await fetch(url,{method:'POST',headers:{'Content-Type':blob.type,'X-Maatu-Response-Permission':'local-this-take','X-Maatu-Response-Language':familiar.checked?'familiar':'target'},body:blob,signal:controller.signal});
      if(!r.ok)throw Error();
      const result=await r.json();clearTimeout(timeout);if(!current())return;
      if(!result.ticket){status.textContent=result.message;controls.replaceChildren(button('Compare with reference',()=>completed(result)));return;}
      status.textContent='I heard “'+result.heard+'”. Is that what you said?';
      controls.replaceChildren(button('Yes, compare',async()=>{
        controls.replaceChildren();
        status.textContent='Saving the confirmed response…';
        timeout=setTimeout(()=>controller.abort(),5000);
        try{
          const saved=await fetch(url+'/confirm',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({ticket:result.ticket,expires:result.expires,outcome:result.outcome}),signal:controller.signal});
          if(!saved.ok)throw Error();
          completed(result);
        }catch{fallback('Could not confirm this response. Compare by ear.');}
        finally{clearTimeout(timeout);}
      },true),button('Misheard · compare by ear',()=>completed({outcome:'uncertain'})));
    }catch{fallback('Local feedback unavailable. Compare by ear.');}
    finally{clearTimeout(timeout);}
  }
  const record=button('Record and check on this laptop',async()=>{
    if(active||!current())return;
    if(!await ready){fallback('Start a new recall to check an answer.');return;}
    active=true;onStart();
    controls.replaceChildren(button('Skip check',()=>completed({outcome:'uncertain'})));
    status.textContent='Preparing offline speech · microphone is off. You can skip this check.';
    const started=performance.now();
    try{
      for(;;){
        const r=await fetch(url+'/prepare',{method:'POST',headers:{'X-Maatu-Response-Permission':'local-this-take'},signal:controller.signal});
        if(!r.ok)throw Error();
        if((await r.json()).ready)break;
        if(performance.now()-started>45000)throw Error();
        await waitForGap(650,controller.signal);
      }
    }catch{fallback('Offline speech is busy or warming up. Compare by ear and try again later.');return;}
    if(!current())return;
    status.textContent='Waiting for microphone permission…';
    permissionTimer=setTimeout(()=>{cancelCapture();fallback('Microphone permission timed out.');},7000);
    try{
      take=await startTake(process);
      clearTimeout(permissionTimer);
      if(!current()){take.cancel();return;}
      status.textContent='Listening to your answer · up to 7 seconds';
      controls.replaceChildren(button('Done speaking',()=>take?.stop(),true),button('Cancel check',()=>completed({outcome:'uncertain'})));
      timer=setTimeout(()=>take?.stop(),7000);
    }catch{clearTimeout(permissionTimer);fallback('Microphone unavailable. You can still practise aloud.');}
  });
  closeSpokenResponse?.();closeSpokenResponse=clean;
  document.addEventListener('visibilitychange',hidden);
  status.textContent='Optional vocabulary check · voice stays on this laptop and is discarded.';
  controls.append(record);box.append(status);
  if(row.unit_kind==='bridge'){const label=node('label');label.append(familiar,' Answer in the familiar language');box.append(label);}
  box.append(controls);return box;
}

async function speakResponse(result,signal,audio){
  await playAudioEl(audio,facilitatorUrl('response-'+result.outcome),signal).catch(()=>{});
}
