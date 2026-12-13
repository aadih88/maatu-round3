const studioGuide=(()=>{
  let player,control,lastStep='start',groupRun=null,epoch=0;
  function stop(){epoch++;control?.abort();player?.pause();control=null;}
  function speak(url){
    stop();control=new AbortController();player=new Audio();return playAudioEl(player,url,control.signal);
  }
  function instruction(){
    if(!document.querySelector('#spokenStudio')?.checked||!lastStep)return;
    speak('/api/studio/guide/instruction/'+lastStep).catch(()=>{});
  }
  function step(panel,index){
    stop();
    lastStep=panel==='take'?['consent','capture','capture'][index]:
      ({grant:'start',review:'review',approval:'publish'})[panel]||'';
    instruction();
  }
  function setup(){
    const toggle=$('spokenStudio');toggle.onchange=()=>{if(toggle.checked)instruction();else stop();};
    document.addEventListener('play',e=>{if(e.target!==player)stop();},true);
    document.addEventListener('click',e=>{if(!e.target.closest('#groupSheet,#spokenStudio'))stop();},true);
    document.addEventListener('visibilitychange',()=>{if(document.hidden){stop();if($('groupSheet').open)$('groupSheet').close();}});
    window.addEventListener('pagehide',stop);
  }
  function meaningUrl(d,c){
    const prefix='/api/studio/'+encodeURIComponent(d.id);
    if(d.notes?.[c.key]?.join()===c.span.join() || c.teaching_reviewed && d.batch_import?.teaching?.[c.key]?.notes.length)return prefix+'/meaning/'+encodeURIComponent(c.key)+'?generation='+d.generation;
    return prefix+'/suggested-meaning/'+encodeURIComponent(c.key)+'?revision='+d.revision+'&generation='+d.generation;
  }
  async function meaning(d,c){
    const ticket=epoch;
    if(dirty)await saveDraft();
    if(epoch!==ticket||draft!==d||work.selected!==c.key)return;
    const playback=speak(meaningUrl(d,c)),signal=control.signal;
    try{await playback;}catch(err){if(!signal.aborted)throw err;}
  }
  async function group(d,work,active,approve){
    if(groupRun)return;
    const sheet=$('groupSheet'),reviewed=[],run={};groupRun=run;
    let interrupted=false,skip=false;
    function close(){interrupted=true;stop();if(sheet.open)sheet.close();}
    const selected=()=>reviewed.filter(r=>r.check.checked);
    function refresh(){
      const rows=selected();
      $('groupApply').hidden=!rows.length;
      const units=rows.reduce((n,r)=>n+r.unitCount,0);
      $('groupApply').textContent='Approve '+rows.length+' reviewed expression'+(rows.length===1?'':'s')+(units?' and '+units+' learning item'+(units===1?'':'s'):'');
    }
    try{
      editor.stop();stop();
      if(dirty||!d.generation)await saveDraft();
      if(!active()||draft.id!==d.id)return;
      const generation=d.generation;
      const queue=work.candidates.filter(c=>['edited','unreviewed'].includes(c.status)&&(c.cue?.trim()||d.notes?.[c.key]?.join()===c.span.join())).sort((a,b)=>a.span[0]-b.span[0]);
      if(!queue.length){message('Add or record a meaning before group review.');return;}
      $('groupHeard').replaceChildren();$('groupHeard').hidden=true;$('groupApply').hidden=true;$('groupSkip').hidden=false;
      $('groupProgress').textContent='Starting review…';
      sheet.oncancel=close;sheet.onclose=()=>{interrupted=true;stop();if(groupRun===run)groupRun=null;};
      $('groupClose').onclick=close;$('groupSkip').onclick=()=>{skip=true;stop();};
      $('groupApply').onclick=()=>{
        if(!active()||d.generation!==generation){close();message('The draft changed. Review the current version.');return;}
        try{approve(selected());close();message('Reviewed selections approved. Continue to publication when all expressions are resolved.');}
        catch(err){close();message(err.message);}
      };
      sheet.showModal();
      for(const [i,c] of queue.entries()){
        if(interrupted||!active())return;
        skip=false;
        const signature=JSON.stringify(c),units=(c.learning_units||[]).filter(u=>u.included);
        $('groupProgress').textContent='Listening · '+(i+1)+' of '+queue.length;
        $('groupRoman').textContent=c.roman||c.name||'Expression '+(i+1);
        $('groupMeaning').textContent=c.cue||'Recorded meaning';
        $('groupUnits').replaceChildren(...units.map(u=>{const li=document.createElement('li');li.textContent=u.roman+' · '+u.meaning;return li;}));
        try{
          await speak('/api/studio/'+d.id+'/preview?revision='+d.revision+'&start='+c.span[0]+'&end='+c.span[1]);
          if(interrupted||skip||!active())continue;
          await speak(meaningUrl(d,c));
        }catch{if(interrupted)return;if(skip)continue;$('groupProgress').textContent='Playback interrupted. This item needs individual review.';break;}
        if(interrupted||skip||!active())continue;
        const li=document.createElement('li'),label=document.createElement('label'),check=document.createElement('input');
        check.type='checkbox';check.checked=true;check.onchange=refresh;
        label.append(check,' '+(c.roman||c.name||'Expression '+(i+1))+' · '+(c.cue||'Recorded meaning'));
        li.append(label);
        if(units.length){const line=document.createElement('small');line.textContent=' · '+units.map(u=>u.roman+' ('+u.meaning+')').join(', ');li.append(line);}
        $('groupHeard').append(li);reviewed.push({key:c.key,signature,check,unitCount:units.length});
      }
      if(interrupted||!active())return;
      $('groupHeard').hidden=false;$('groupSkip').hidden=true;$('groupRoman').textContent='';$('groupMeaning').textContent='';$('groupUnits').replaceChildren();
      $('groupProgress').textContent=reviewed.length+' of '+queue.length+' heard. Check the words and meanings below. Deselect anything that needs correction.';
      refresh();
    }catch(e){close();message(e.message);}
    finally{if(!sheet.open&&groupRun===run)groupRun=null;}
  }
  return {setup,step,stop,meaning,group};
})();
