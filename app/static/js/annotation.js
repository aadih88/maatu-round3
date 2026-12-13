// Region keys and source milliseconds are shared by playback, metadata and model evidence.
let annotationToken=0, noteTake=null;
const extraFields={vocabulary:['Vocabulary',200],equivalent:['Familiar equivalent in this context',120],
  specific_context:['Expression context',300],situation:['Conversational situation',100],pattern:['Sentence pattern',100],
  concept:['Concept',100],dialect_note:['Dialect or register',80],context_prompt:['Answer-free contextual question',180],
  activity:['Illustrative speaking task',180]};
function showAnnotation(d,workspace,item,changed){
  const token=++annotationToken;
  if(noteTake){noteTake.cancel();noteTake=null;}
  $('recordNote').textContent='Correct meaning by voice';
  const current=()=>token===annotationToken&&workspace.selected===item.key&&draft?.id===d.id;
  const proposed=d.ml_candidates?.[item.key];
  $('regionHeading').textContent='Selected expression · '+item.span.map(n=>(n/1000).toFixed(3)).join('–')+' s';
  for(const [id,key] of [['itemName','name'],['itemRoman','roman'],['itemCue','cue'],['itemTranscript','transcript']]){
    const el=$(id);el.value=item[key]||'';el.oninput=()=>{
      item[key]=el.value;
      if(key==='cue')$('meaningView').textContent=el.value;
      if(key==='roman')$('wordsView').textContent=el.value;
      if(key==='transcript' || key==='cue'){item.teaching_reviewed=false;item.reviewed_forms=[];$('acceptedForms').value='';for(const u of item.learning_units||[])u.included=false;renderUnits();}
      if(key==='transcript'){item.roman='';$('itemRoman').value='';$('wordsView').textContent='';}
      if((key==='transcript'||key==='cue') && proposed){
        for(const field of Object.keys(extraFields)){
          if(proposed.suggestions?.[field] && item[field]===proposed.suggestions[field])item[field]='';
        }
        $('itemExtras').replaceChildren(control('Save correction and recheck suggested notes',async()=>{
          try{await saveDraft();showAnnotation(d,workspace,item,changed);}
          catch(e){message(e.message);}
        }));
      }
      item.origin='Curator edit';changed();editor?.annotationChanged();
    };
  }
  const forms=$('acceptedForms');forms.value=(item.reviewed_forms||[]).join(', ');
  forms.oninput=()=>{item.reviewed_forms=forms.value.split(',').map(s=>s.trim()).filter(Boolean);changed();editor.annotationChanged();};
  $('transcriptBox').open=false;
  $('corrections').open=!item.cue && d.notes?.[item.key]?.join()!==item.span.join() && !d.grant.local_analysis && !d.grant.self_audio && !d.grant.hosted_public_audio;
  $('wordsView').textContent=item.roman||'';
  function renderUnits(){
    const area=$('unitReview');area.replaceChildren();
    if(!item.learning_units?.length)return;
    const title=document.createElement('h3');title.textContent='Include in practice';area.append(title);
    for(const u of item.learning_units){
      const label=document.createElement('label'),check=document.createElement('input');
      check.type='checkbox';check.checked=u.included;
      check.onchange=()=>{u.included=check.checked;changed();editor.annotationChanged();};
      label.append(check,' '+u.roman+' · '+(u.meaning||'Meaning needs review')+' ('+(u.kind==='bridge'?'suggested alternative to '+u.source:u.kind)+')');
      label.title=u.context||u.meaning;const line=document.createElement('div');line.className='unit-line';line.append(label);
      const cut=d.unit_cuts?.[item.key]?.[u.id];
      if(cut && cut.transcript===item.transcript && cut.parent_span.join()===item.span.join()){
        const confirm=document.createElement('input');confirm.type='checkbox';confirm.checked=!!u.use_clip;confirm.disabled=!confirm.checked;
        const approval=document.createElement('label');approval.append(confirm,' Use reviewed clip');
        const audition=control(u.kind==='word'?'Preview word':'Preview phrase',async()=>{
          try{await editor.audition(cut.span,()=>{if(current())confirm.disabled=false;});}catch{message('Preview interrupted. Try again.');}
        });
        confirm.onchange=()=>{u.use_clip=confirm.checked;changed();editor.annotationChanged();};line.append(audition,approval);
      }
      const edit=control('Correct',()=>{
        edit.disabled=true;
        const roman=document.createElement('input'),meaning=document.createElement('input');roman.value=u.roman;meaning.value=u.meaning;
        roman.maxLength=meaning.maxLength=180;roman.setAttribute('aria-label','Learning item transliteration');meaning.setAttribute('aria-label','Learning item meaning');
        const extra=document.createElement('input'),label=document.createElement('label');
        extra.value=(u.reviewed_forms||[]).join(', ');extra.maxLength=640;
        label.append('Accepted target-language forms (optional)',extra);
        line.append(roman,meaning,label,control('Apply correction',()=>{
          if(!roman.value.trim()||!meaning.value.trim()){message('Enter a transliteration and a short meaning.');return;}
          u.reviewed_forms=extra.value.split(',').map(v=>v.trim()).filter(Boolean);u.roman=roman.value.trim();u.meaning=meaning.value.trim();changed();editor.annotationChanged();renderUnits();
        }),control('Cancel',renderUnits));
      });edit.setAttribute('aria-label','Correct '+u.roman);line.append(edit);area.append(line);
    }
  }
  renderUnits();
  $('meaningView').textContent=item.cue || (d.notes?.[item.key]?.join()===item.span.join()?'Recorded meaning available':'Meaning needs review');
  const flags=Object.values(d.batch_import?.flags?.[item.key]||{}).flat();
  if(flags.length){
    const note=document.createElement('p');
    note.textContent='Batch review notes · '+[...new Set(flags)].map(f=>f.replaceAll('_',' ')).join(' · ');
    $('unitReview').append(note);
  }

  $('itemExtras').replaceChildren();
  if(proposed && proposed.span.join()===item.span.join() && proposed.transcript===item.transcript &&
     proposed.suggestions?.cue===item.cue){
    const entries=Object.entries(extraFields).filter(([key])=>proposed.suggestions?.[key]);
    if(entries.length){
      const details=document.createElement('details'),summary=document.createElement('summary');
      summary.textContent=proposed.recheck?'Recheck learning notes against your correction':'Suggested learning notes';details.append(summary);
      const list=document.createElement('dl');
      for(const [key,[label]] of entries){
        const term=document.createElement('dt'),value=document.createElement('dd');
        term.textContent=label;value.textContent=proposed.suggestions[key];list.append(term,value);
      }
      const label=document.createElement('label'),check=document.createElement('input');check.type='checkbox';
      check.checked=entries.every(([key])=>item[key]===proposed.suggestions[key]);
      check.onchange=()=>{for(const [key] of entries)item[key]=check.checked?proposed.suggestions[key]:'';
        changed();editor.annotationChanged();};
      label.append(check,' Include these reviewed notes in practice');details.append(list,label);$('itemExtras').append(details);
    }
  }
  const player=$('notePlayer');
  player.pause();player.removeAttribute('src');player.hidden=true;
  const record=d.batch_import?.teaching?.[item.key];
  const attached=record && record.span.join()===item.span.join() && record.transcript===item.transcript;
  player.onended=null;
  if(attached){
    const review=document.createElement('label'),check=document.createElement('input');
    const head=d.work?.candidates.find(c=>c.key===record.headword_key);
    check.type='checkbox';check.checked=!!item.teaching_reviewed;
    check.disabled=!check.checked && !!record.notes.length;
    review.append(check,' Use reviewed '+(record.role==='example'?'example of '+(head?.roman||'the headword'):'headword')+
      (record.notes.length?' and speaker’s recorded explanation':'')+' in this lesson');
    const origin=document.createElement('p');origin.textContent=record.meaning_source==='speaker_spoken'?'Speaker-provided meaning · check against the original audio.':record.meaning_source==='ai_inferred'?'AI-suggested meaning · verify before use.':'Meaning needs review.';
    $('unitReview').append(origin,review);
    if(record.withheld_context)$('unitReview').append(document.createTextNode(' Additional dialect or commentary suggestions stay outside the published lesson.'));
    if(record.notes.some(n=>n.uncertain))$('unitReview').append(document.createTextNode(' The package flagged an uncertain reading.'));

    if(record.notes.length)$('unitReview').append(document.createTextNode('Listen to the English explanation below to confirm.'));
    if(record.flags.length)$('unitReview').append(document.createTextNode(' Check: '+record.flags.join(', ').replaceAll('_',' ')));
    player.onended=()=>{if(current())check.disabled=false;};
    check.onchange=()=>{item.teaching_reviewed=check.checked;changed();editor.annotationChanged();};
  }
  if(d.notes?.[item.key]?.join()===item.span.join() || attached && record.notes.length){
    player.src='/api/studio/'+d.id+'/meaning/'+item.key+'?generation='+d.generation;player.hidden=false;
  }
  async function attach(file,replaceText=false){
    if(!file||!current())return;
    try{
      await saveDraft();
      await api('/api/studio/'+d.id+'/meaning/'+item.key+'?revision='+d.revision+'&generation='+d.generation+'&replace_text='+replaceText,
        {method:'PUT',headers:{'Content-Type':file.type||'audio/wav'},body:file});
      if(current()){await openDraft(d.id);message('Expression meaning saved. Listen to the selection again to keep it.');}
    }catch(err){message('Could not attach the meaning. '+err.message);}
  }
  $('importNote').value='';$('importNote').onchange=e=>attach(e.target.files[0]);
  $('recordNote').onclick=async()=>{
    if(noteTake){noteTake.stop();return;}
    try{studioGuide.stop();editor.stop();noteTake=await startTake(blob=>{noteTake=null;$('recordNote').textContent='Correct meaning by voice';attach(blob,true);});
      if(!current()){noteTake.cancel();return;}$('recordNote').textContent='Stop and attach meaning';}
    catch{message('Microphone unavailable. Import an approved meaning or enter its text.');}
  };
  $('compilerStatus').textContent=item.origin?.includes('candidate')
    ? 'Suggested by AI. Check the words and meaning against the recording.'
    : '';
  $('retryOffline').hidden=!(d.grant.local_analysis && (d.grant.hosted_public_audio || d.grant.self_audio));
  $('compileAll').hidden=!!item.cue||(!d.grant.local_analysis&&!d.grant.hosted_public_audio&&!d.grant.self_audio);$('compileAll').disabled=!d.grant.local_analysis && !d.grant.hosted_public_audio && !d.grant.self_audio;
  $('hostText').hidden=!d.grant.hosted_public_text||$('hostScope').hidden;
  $('hostText').onclick=async()=>{
    if(!item.transcript || !confirm('Send only the reviewed public text to Gemini?'))return;
    try{
      await saveDraft();
      const result=await api('/api/studio/'+d.id+'/compile',jsonPost({key:item.key,revision:d.revision,
        generation:d.generation,provider:'gemini',confirm_public_text:true}));
      if(current() && result.suggestions?.cue){
        item.cue=result.suggestions.cue;item.origin='Gemini candidate';changed();showAnnotation(d,workspace,item,changed);
      } else if(current())message('No usable meaning returned. Enter a short meaning.');
    }catch(e){message(e.message);}
  };
}
function applyCandidates(results,fresh=false){
  let applied=false;
  for(const item of work.candidates){
    const result=results[item.key];
    if(!result || result.recheck || result.span.join()!==item.span.join() || item.status!=='unreviewed' && item.status!=='edited'
       || item.cue || !fresh && item.origin)continue;
    if(item.transcript && result.transcript!==item.transcript)continue;
    if(!result.suggestions?.cue && item.transcript)continue;
    item.transcript=item.transcript||result.transcript||'';item.cue=result.suggestions?.cue||'';
    if(item.transcript||item.cue){item.origin=result.source+' candidate';applied=true;}
  }
  return applied;
}
