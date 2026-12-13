const $ = id => document.getElementById(id);
let draft, role, audience, step, take, blob, previewUrl, proposals, editor, targetChoices;
let generation = 0, captureSource, work, chosenTarget=null, dirty=false, editCount=0, saving=false;
let capabilities={}, grantUrl, stopAnalysisForSwitch;
let recordingTimer, paused=false, elapsed=0;
const kinds = ['consent', 'expression', 'meaning'];
const instructions = [
  'Ask the speaker to state their permission for recording, reviewed clips and lesson playback to the audience above. State whether offline transcription and suggestions are permitted. Include any agreed stage, filming and complete-source permissions. Evidence stays private.',
  'Speak naturally in Kannada, English or Hindi, including code-switching. Maatu will suggest audio regions; you choose what learners hear.',
  'Optionally give background for the recording. Add an individual meaning beside each expression during review.'
];
async function api(path, options) {
  let res;
  try { res = await fetch(path, options); }
  catch { throw Error('Cannot reach the local server. Keep this page open and retry after checking the connection.'); }
  if (res.status === 401) throw Error('Your session expired. Pair this browser again with the operator code.');
  if (res.status === 404) throw Error('Draft or lesson unavailable. Check the audience and operator pairing. Use Drafts to reopen saved material.');
  const data = await res.json().catch(() => ({detail:'The server could not complete this step. Retry or check the server console.'}));
  if (!res.ok) throw Error(data.detail || 'The request could not be completed.');
  return data;
}
function message(text) { $('status').textContent = text; }
function change(){
  dirty=true;editCount++;$('saved').textContent='Unsaved changes';$('approve').checked=false;
}
async function saveDraft(){
  if(saving || blob || take || noteTake || editor && !editor.valid()) throw Error('Finish the take with Use take, or correct the boundaries before saving.');
  const ticket=editCount;saving=true;$('saveDraft').disabled=true;
  try {
    const data=await api('/api/studio/'+draft.id+'/draft',{...jsonPost({revision:draft.revision,generation:draft.generation,work}),method:'PUT'});
    draft.generation=data.generation;draft.ml_candidates=data.ml_candidates;
    if(ticket===editCount && work.order.join()!==data.work.order.join()){await openDraft(draft.id);throw Error("Updated language notes need approval. Check the selected expression and approve again.");}
    if(ticket===editCount){dirty=false;$('saved').textContent='Saved on this device';}
  } finally {saving=false;$('saveDraft').disabled=false;}
}
$('saveDraft').onclick=async()=>{try{await saveDraft();message('Saved. Resume from Curator → Drafts.');}
catch(err){message('Draft save failed. '+err.message+' Your edits are still in this tab.');}};
function jsonPost(data) { return {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(data)}; }
function releasePreview() {
  $('takePreview').pause();
  $('takePreview').removeAttribute('src');
  $('takePreview').hidden = true;
  if (previewUrl) URL.revokeObjectURL(previewUrl);
  previewUrl = null;
  blob = null;
}
function stage(panel, n) {
  studioGuide.step(panel,step);
  for (const id of ['grant','grantReview','take','review','approval','publication','success']) $(id).hidden = id !== panel;
  [...document.querySelectorAll('.steps li')].forEach((li,i) => {
    if (i===n) li.setAttribute('aria-current','step'); else li.removeAttribute('aria-current');
  });
  if(panel!=='grantReview' && grantUrl){$('grantPlayer').pause();$('grantPlayer').removeAttribute('src');URL.revokeObjectURL(grantUrl);grantUrl=null;}
  message('');
}
function prepareBlob(value, source) {
  releasePreview();
  blob = value; captureSource = source;
  $('batchTools').hidden=!(source==='import'&&step===1&&!draft.grant.self_audio&&!draft.grant.hosted_public_audio&&!draft.grant.hosted_public_text);
  $('batchFile').value='';$('batchConfirmed').checked=false;$('batchSpeaker').hidden=true;
  $('authorizeTake').hidden=!(step===1 && draft.grant.self_audio);$('myTake').checked=false;
  $('record').hidden = true;
  $('importTools').hidden = true;
  $('use').hidden = $('redoTake').hidden = false;
  {
    previewUrl = URL.createObjectURL(blob);
    $('takePreview').src = previewUrl; $('takePreview').hidden = false;
  }
  $('takePreview').load();
  message(step === 0 ? 'Check the recorded permission before continuing.' : 'Your take is ready.');
}
$('importFile').onchange = () => {
  if($('take').inert || $('take').hidden)return;
  const file = $('importFile').files[0];
  if (!file) return;
  const mime = {wav:'audio/wav',mp3:'audio/mpeg',m4a:'audio/mp4',ogg:'audio/ogg',webm:'audio/webm'}[file.name.split('.').pop().toLowerCase()];
  const localBatch=step===1&&!draft.grant.self_audio&&!draft.grant.hosted_public_audio&&!draft.grant.hosted_public_text;
  const limit=localBatch?24:4;
  if (!mime || file.size > limit*1024*1024) { message('Choose WAV, MP3, M4A, Ogg or WebM up to '+limit+' MiB.'); return; }
  prepareBlob(new Blob([file],{type:mime}), 'import');
};
function processor(grant){
  if(grant.self_audio || grant.hosted_public_audio){
    const available=grant.self_audio?capabilities.self_audio:capabilities.hosted_audio;
    return {ready:available,label:available?'Gemini configured · only the explicitly cleared take may be sent.':'Gemini unavailable on this server. Manual review is available.'};
  }
  if(grant.local_analysis){
    const ready=capabilities.local_model==='configured';
    return {ready,label:ready?'On-device Whisper + Gemma configured.':'On-device AI unavailable: '+capabilities.local_model+'. Enter a reviewed meaning manually or restore the local runtime.'};
  }
  return {ready:false,label:'Manual review · no AI processing permission selected. You will supply the meaning.'};
}
function configureProvider(){
  const picker=$('processingProvider');
  const options=[['manual','Manual review']];
  if(capabilities.local_model==='configured')options.push(['local','On-device AI']);
  if(capabilities.hosted_audio||capabilities.self_audio)options.push(['gemini','Cloud-assisted AI using Gemini']);
  options.forEach(([id,label])=>picker.add(new Option(label,id)));
  const preference=localStorage.getItem('maatu.provider');
  picker.value=options.some(([v])=>v===preference)?preference:'manual';
  function update(){
    const selected=picker.value;
    for(const [id,show] of [['selfScope',selected==='gemini'&&capabilities.self_audio],['hostAudioScope',selected==='gemini'&&capabilities.hosted_audio],['localScope',selected==='local'||selected==='gemini'&&capabilities.alignment_available]]){
      const wrap=$(id);wrap.hidden=!show;wrap.querySelector('input').checked=false;
    }
    setupProvider();
  }
  picker.onchange=update;update();
}
function setupProvider(){
  const data=new FormData($('grant'));
  const grant=Object.fromEntries(data);
  $('setupProvider').textContent=processor(grant).label+(!grant.local_analysis && !grant.self_audio && !grant.hosted_public_audio?
    ' Local models: '+(capabilities.local_model||'checking')+'. Gemini: '+(capabilities.gemini_configured?'configured; separate audio permission required.':'key or model not configured.'):'');
}
$('grant').addEventListener('change',setupProvider);
async function reviewGrant(){
  stage('grantReview',0);
  const scope=draft.grant;
  const names={practice:'reviewed lesson playback',stage:'public stage',filming:'organizer filming',backup:'backup video',complete_playback:'complete source playback',local_analysis:'offline AI',self_audio:'Gemini for this speaker’s selected nonprivate take',hosted_public_audio:'Gemini for an exact cleared public file',hosted_public_text:'Gemini for reviewed public text'};
  $('grantScope').textContent=draft.speaker+' · '+scope.audience+' audience · '+Object.keys(names).filter(k=>scope[k]).map(k=>names[k]).join(', ');
  const btn=$('confirmGrant'),player=$('grantPlayer');btn.disabled=true;
  const base='/api/studio/'+draft.id;
  const response=await fetch(base+'/grant-review?revision='+draft.revision,{cache:'no-store'});
  if(!response.ok)throw Error('Permission recording unavailable. Reopen this draft or record a new statement.');
  const proof=response.headers.get('X-Maatu-Grant');
  if(grantUrl)URL.revokeObjectURL(grantUrl);
  grantUrl=URL.createObjectURL(await response.blob());player.preload='auto';player.src=grantUrl;player.load();
  const play=$('playGrant');play.hidden=false;
  player.onplay=()=>{play.hidden=true;};player.onpause=()=>{play.hidden=player.ended;};
  player.onended=()=>{btn.disabled=false;play.hidden=true;};
  play.onclick=()=>player.play().catch(()=>message('Use the audio player to listen to the recorded permission.'));
  if($('spokenStudio').checked)player.play().catch(()=>{play.hidden=false;});
  btn.onclick=async()=>{btn.disabled=true;try{await api(base+'/grant-confirmation',jsonPost({revision:draft.revision,proof,confirmed:true}));await openDraft(draft.id);}
    catch(e){message(e.message);btn.disabled=false;}};
}
function takeStep(index) {
  $('batchTools').hidden=true;
  generation++;
  step = index;$('authorizeTake').hidden=true;
  releasePreview();
  editor?.close(); editor=null;
  stage('take',1);$('saveBar').hidden=$('discard').hidden=true;
  $('importTools').hidden = false; $('importTools').open = false; $('importFile').value = '';
  $('skipContext').hidden=index!==2;
  $('takeCount').textContent = ['Speaker permission','Lesson audio','Optional context'][index];
  $('review').hidden = true;
  $('stepTitle').textContent = ['Record permission', 'Record the expression', 'General recording context (optional)'][index];
  $('instruction').textContent=instructions[index];
  if(index===0&&draft.grant.hosted_public_text)$('instruction').append(' Also record explicit permission for Gemini to process this reviewed nonprivate public text.');

  $('providerNotice').textContent=(draft.confirmed?'Permission confirmed · ':'Permission pending · ')+processor(draft.grant).label;
  $('use').textContent = ['Save permission',$('addContext').checked?'Record context':'Create lesson','Create lesson'][index];
  if(index>0 && !processor(draft.grant).ready && $('use').textContent==='Create lesson')$('use').textContent='Continue with manual review';
  if(index===0 && draft.grant.self_audio)$('instruction').append(' State that this is your own nonprivate voice and you permit Gemini to process the selected take.');
  if(index===0 && draft.grant.hosted_public_audio)$('instruction').append(' Include permission for Google Gemini to process this public recording.');
  $('record').textContent = 'Record';$('record').dataset.live='false';
  $('record').hidden = index===1 && draft.grant.hosted_public_audio;
  if($('record').hidden)$('instruction').textContent='Import the public file cleared for Gemini on this device.';
  $('use').hidden = $('redoTake').hidden = true;
  message('');
}
$('grant').onsubmit = async event => {
  event.preventDefault();
  const form = event.target, submit = form.querySelector('[type=submit]');
  submit.disabled = true;
  const fields = new FormData(form);
  try {
    const selected=$('processingProvider').value;
    if(selected==='gemini'&&!fields.has('self_audio')&&!fields.has('hosted_public_audio'))throw Error('Confirm a permitted Gemini processing scope for this contribution, or choose manual review.');
    if(selected==='local'&&!fields.has('local_analysis'))throw Error('Confirm on-device analysis permission, or choose manual review.');
    localStorage.setItem('maatu.provider',selected);
    const created=await api('/api/studio/drafts',jsonPost({audience,catalog_id:chosenTarget,
      title:fields.get('title'),speaker:fields.get('speaker'),category:fields.get('category'),
      collection:fields.get('collection'),language:fields.get('language'),backup:fields.has('backup'),
      self_audio:fields.has('self_audio'),hosted_public_audio:fields.has('hosted_public_audio'),hosted_public_text:fields.has('hosted_public_text'),complete_playback:fields.has('complete_playback'),local_analysis:fields.has('local_analysis'),permission:fields.has('permission'),practice:fields.has('practice'),stage:fields.has('stage'),filming:fields.has('filming')}));
    await openDraft(created.id);

  } catch (err) { message(err.message); }
  finally { submit.disabled = false; }
};
$('record').onclick = async () => {
  studioGuide.stop();
  if (take) { take.stop(); return; }
  $('record').disabled = true;
  $('importTools').hidden = true;
  const epoch = generation;
  const levels=[],canvas=$('liveLevel'),pen=canvas.getContext('2d');
  try {
    take = await startTake(value => {
      take = null;canvas.hidden=true;clearInterval(recordingTimer);$('pauseTake').hidden=$('level').hidden=true;$('timer').textContent='';
      if (epoch !== generation) return;
      if (!value) { takeStep(step); message('Capture cancelled. Record again when ready.'); return; }
      prepareBlob(value, 'microphone');
    }, value=>{
      $('level').value=value;if(paused)return;
      levels.push(value);if(levels.length>44)levels.shift();
      pen.clearRect(0,0,canvas.width,canvas.height);
      levels.forEach((level,i)=>{const h=Math.max(2,Math.sqrt(level)*canvas.height);pen.fillStyle='#2d5140';pen.fillRect(i*10,(canvas.height-h)/2,5,h);});
    });canvas.hidden=false;
    elapsed=0;paused=false;$('pauseTake').hidden=$('level').hidden=false;$('pauseTake').textContent='Pause';
    $('timer').textContent='00:00';
    recordingTimer=setInterval(()=>{if(!paused)elapsed++;$('timer').textContent=(paused?'Paused · ':'')+String(Math.floor(elapsed/60)).padStart(2,'0')+':'+String(elapsed%60).padStart(2,'0');},1000);
    $('record').textContent = 'Stop recording';$('record').dataset.live='true';
    message('Recording…');
  } catch { $('importTools').hidden = false; message('Microphone unavailable. Check browser permission and try again.'); }
  finally { $('record').disabled = false; }
};
$('pauseTake').onclick=()=>{if(!take)return;paused=!paused;if(paused)take.pause();else take.resume();$('pauseTake').textContent=paused?'Resume':'Pause';};
$('redoTake').onclick = () => takeStep(step);
$('batchFile').onchange=()=>{$('batchSpeaker').hidden=!$('batchFile').files.length;$('batchConfirmed').checked=false;};
$('use').onclick = async () => {
  const button = $('use');
  $('take').inert=true;message('Saving this take…');
  button.disabled = $('redoTake').disabled = $('discard').disabled = true;
  try {
    const batch=step===1&&!$('batchTools').hidden && $('batchFile').files[0];
    if(batch && (!$('batchConfirmed').checked||batch.size>1048576))throw Error('Confirm a single speaker and choose a package under 1 MiB.');
    const headers={'Content-Type':blob.type};
    if(step===1 && draft.grant.self_audio){
      if(!$('myTake').checked)throw Error('Listen to this take and confirm permission to send it to Gemini.');
      const hash=await crypto.subtle.digest('SHA-256',await blob.arrayBuffer());
      headers['x-maatu-self-audio']=Array.from(new Uint8Array(hash),v=>v.toString(16).padStart(2,'0')).join('');
    }
    let upload='/api/studio/'+draft.id+'/capture/'+kinds[step]+'?revision='+draft.revision+'&source='+captureSource;
    if(batch){
      const pkg=JSON.parse(await batch.text());
      if(pkg.format!=='maatu-draft-lesson/1'||pkg.status!=='draft'||!/^[a-f0-9]{64}$/.test(pkg.source?.sha256))throw Error('Choose the exported lesson_package.json for this original.');
      upload='/api/studio/'+draft.id+'/batch-source?revision='+draft.revision+'&single_speaker=true&expected_sha256='+pkg.source.sha256;
    }else if(blob.size>4*1024*1024)throw Error('Select the matching local batch package for files over 4 MiB.');
    const result=await api(upload,{method:'PUT',headers,body:blob});
    if(batch){
      const resultDraft=await api('/api/studio/'+draft.id+'/batch?revision='+result.revision+'&generation='+draft.generation+'&single_speaker=true',
        {method:'POST',headers:{'Content-Type':'application/json'},body:batch});
      releasePreview();$('batchTools').hidden=true;await openDraft(resultDraft.id);
      message('Local package imported for review. '+resultDraft.batch_import.skipped_candidates+' unsupported suggestions omitted.');return;
    }
    const create = step === 2 || step === 1 && !$('addContext').checked;
    if (create && step===1 && !draft.assets.meaning) {
      await api('/api/studio/'+draft.id+'/skip-context',jsonPost({revision:result.revision}));
    }
    const processing=processor(draft.grant);
    const analyse=create && processing.ready;
    if(analyse){$('processing').hidden=false;$('processingText').textContent='Preparing your recording…';$('cancelProcessing').disabled=true;}
    releasePreview();await openDraft(draft.id);
    if(analyse && draft.category==='A word or expression' && draft.assets.expression<=10000 && work.candidates.length>1){
      editor.groupShortTake();await saveDraft();
    }
    if(analyse)await suggestLesson();
    else if(create){$('compilerStatus').textContent=processing.label+' Listen and supply a meaning before approval.';$('corrections').open=true;}
  } catch (err) { $('processing').hidden=true;message(err.message); }
  finally { $('take').inert=false;button.disabled = $('redoTake').disabled = $('discard').disabled = false; }
};
function control(text, action) {
  const button = document.createElement('button');
  button.type='button';button.textContent = text;
  button.onclick = action;
  return button;
}
async function openDraft(id){
  editor?.close();editor=null;
  draft=await api('/api/studio/'+id+'/draft');work=draft.work;
  history.replaceState(null,'','/studio.html?draft='+id);
  $('saved').textContent='Saved on this device';dirty=false;
  $('discard').hidden=$('saveBar').hidden=false;
  if(draft.assets.consent && !draft.confirmed){await reviewGrant();return;}
  const missing=kinds.findIndex(k=>!draft.assets[k]&&!(k==='meaning'&&draft.skip_context));
  if(missing!==-1){takeStep(missing);return;}
  applyCandidates(draft.ml_candidates || {});
  stage('review',2);editor=excerptEditor(draft,work,change);
}
$('redoExpression').onclick=()=>{
  if(confirm('Replace this expression take and invalidate its region approvals?'))takeStep(1);
};
function retained(){return work.order.map(key=>work.candidates.find(c=>c.key===key));}
$('toApproval').onclick=async()=>{
  if(!editor.ready())return;
  const missing=retained().find(c=>!c.cue.trim());
  if(missing){editor.choose(missing.key);message('Add a reviewed meaning for this expression, then choose Preview and publish.');$('itemCue').focus();return;}
  editor.stop();
  if(!work.title.trim())work.title=(retained()[0].name || retained()[0].cue || 'New expression').slice(0,100);
  stage('approval',2);
  $('pubTitle').value=work.title;
  $('selectionSummary').textContent=retained().length+' approved source expressions · '+retained().reduce((n,c)=>n+(c.learning_units||[]).filter(u=>u.included).length,0)+' vocabulary and phrase items';
  $('catalogCheck').textContent=draft.catalog_id?' I also confirm the first retained expression matches the selected starter phrase and its written material.':'';
  $('approve').checked=false;
  approvalFeedback();
};
function approvalFeedback(){
  const missing=[];
  if(!work.title.trim())missing.push('Give the contribution a title.');
  retained().forEach((c,i)=>{if(!c.cue.trim())missing.push('Enter the meaning of expression '+(i+1)+'.');});
  if(!$('approve').checked)missing.push('Confirm the recorded grant and final learning material.');
  $('toPublish').disabled=!!missing.length;message(missing.join(' ')||'Ready for learner preview.');
}
$('pubTitle').oninput=()=>{work.title=$('pubTitle').value;change();approvalFeedback();};
$('approve').onchange=approvalFeedback;
$('backReview').onclick=()=>{stage('review',2);$('approve').checked=false;};
$('backApproval').onclick=()=>stage('review',2);
function finalSelection(){const kept=retained();return {revision:draft.revision,generation:draft.generation,spans:kept.map(c=>c.span),cue:kept[0].cue.trim(),reviewed:true};}
async function preparePublication(){
  if(!editor.ready() || !$('approve').checked)return;
  $('approval').inert=true;
  try{
    await saveDraft();await api('/api/studio/'+draft.id+'/approve',jsonPost(finalSelection()));
    stage('publication',3);
    $('summary').textContent=work.title+' · '+draft.speaker+' · '+audience+' audience · '+work.order.length+' approved expression(s).';
    const scopes=['local learning and reviewed clips'];
    if(draft.grant.stage)scopes.push('stage playback');
    if(draft.grant.filming)scopes.push('organizer filming');
    if(draft.grant.backup)scopes.push('backup video');
    $('summary').append(' Recorded permission: '+scopes.join(', ')+'.');
    $('summaryList').replaceChildren();
    for(const c of retained()){
      const li=document.createElement('li'),link=document.createElement('a');
      li.append((c.name||c.roman||'Expression')+' · '+c.cue+' · '+c.span.map(n=>n/1000).join('–')+' s · ');
      link.href='/lesson.html?preview=1&draft=1&id='+draft.id+'~'+c.key;link.target='_blank';link.rel='noopener';
      link.textContent='Learner preview';li.append(link);
      for(const u of c.learning_units||[]){if(!u.included)continue;const child=document.createElement('a');child.textContent=u.roman+' · '+u.meaning;child.href=link.href+'~'+u.id;child.target='_blank';child.rel='noopener';li.append(document.createElement('br'),child);}
      $('summaryList').append(li);
    }
    message('Only the listed, approved expressions will be published.');
  }catch(err){message('Could not prepare publication. '+err.message);}
  finally{$('approval').inert=false;}
}
$('toPublish').onclick=preparePublication;
$('publish').onclick=async()=>{
  $('publication').inert=true;
  try{
    const result=await api('/api/studio/'+draft.id+'/publish',jsonPost(finalSelection()));
    const first=work.order[0];editor.close();editor=null;draft=null;dirty=false;stage('success',3);
    $('discard').hidden=$('saveBar').hidden=true;
    $('openLesson').href='/lesson.html?preview=1&id='+result.id+'~'+first;
    $('publishedCount').textContent=work.title+' · '+work.order.length+' approved expression(s) · '+audience+' audience.';
    $('switchAfterPublish').hidden=!capabilities.demo;
    $('switchAfterPublish').onclick=()=>{ $('success').close();document.querySelector('.demo-role button:last-child').click(); };
    $('success').oncancel=()=>location.assign('/home.html#contributions');
    $('success').showModal();
    history.replaceState(null,'','/studio.html');
  }catch(err){message(err.message);}
  finally{$('publication').inert=false;}
};
$('discard').onclick = async () => {
  if (!confirm('Erase this local draft and its takes?')) return;
  generation++;
  cancelCapture();
  editor?.stop();
  releasePreview();
  try { await api('/api/studio/' + draft.id + '/erase', {method:'POST'}); draft=null; location.reload(); }
  catch (err) { message(err.message); }
};
async function init(){
  studioGuide.setup();
  const session=await api('/api/session');capabilities=session;shellNav(session,"studio");
  showDemoRole(session,async()=>{
    if(stopAnalysisForSwitch)await stopAnalysisForSwitch();
    if(saving || $('take').inert || !$('processing').hidden || $('publication').inert)
      throw Error('Finishing the current save. Switch once it completes.');
    if(take || noteTake || blob){
      if(!confirm('Switch and discard this unsaved take? All saved recordings and draft edits will remain.'))
        throw Error('Still in Curator. Finish saving this take when ready.');
      cancelCapture();
      if(blob)takeStep(step);
    }
    if(dirty)await saveDraft();
    editor?.stop();
  });configureProvider();audience=session.audience;$('hostScope').hidden=!session.hosted_text;
  if(session.role!=='operator'){location.replace('/home.html');return;}
  $('skipContext').onclick=async()=>{try{await api('/api/studio/'+draft.id+'/skip-context',jsonPost({revision:draft.revision}));await openDraft(draft.id);}catch(e){message(e.message);}};
  $('audience').textContent=audience==='stage'?'Stage audience · public playback and organizer filming':'Audience · private local practice';
  $('stage').hidden=audience!=='stage';
  for(const input of $('stage').querySelectorAll('input'))input.required=audience==='stage';
  const rows=await api('/api/studio/manage');
  for(const speaker of new Set(rows.map(r=>r.speaker)))$('speakers').append(new Option(speaker,speaker));
  const choices=await api('/api/studio/catalog');targetChoices=choices;
  const collections=[...new Set(rows.map(r=>r.collection).filter(Boolean))];
  function matches(){
    const q=$('findTarget').value.trim().toLowerCase();$('matches').replaceChildren();
    const options=[...choices.map(t=>({label:t.title+' · starter phrase',id:t.id,title:t.title})),
      ...collections.map(c=>({label:c+' · collection',collection:c}))];
    for(const t of options.filter(x=>x.label.toLowerCase().includes(q)).slice(0,12)){
      $('matches').append(control(t.label,()=>{chosenTarget=t.id||null;$('grant').elements.collection.value=t.collection||'Starter phrases';
        $('grant').elements.title.value=t.title||'';$('chosen').textContent='Selected: '+t.label;}));
    }
  }
  $('findTarget').oninput=matches;
  $('destination').onchange=()=>{$('picker').hidden=$('destination').selectedIndex===0;chosenTarget=null;$('chosen').textContent='';$('grant').elements.collection.value='';matches();};
  const params=new URLSearchParams(location.search);
  if(params.get('draft'))await openDraft(params.get('draft'));else stage('grant',0);
  if(params.has('restore')){
    $('setupOptions').open=true;$('destination').selectedIndex=1;$('destination').onchange();
    message('Select the matching starter phrase. Supply its recorded permission and the eligible source from this device.');
    $('findTarget').focus();
  }
  if(params.has('import'))message('Complete setup and consent, then choose an approved file at each capture step.');
}
window.addEventListener('beforeunload', event => {
  if (dirty || take || noteTake || blob) { event.preventDefault(); event.returnValue=''; }
});
window.addEventListener('pageshow', event => { if (event.persisted) location.reload(); });
window.addEventListener('pagehide', () => { generation++; editor?.stop(); releasePreview(); });
async function suggestLesson(provider){
  const controller=new AbortController(), started=Date.now(), id=draft.id;
  let settled;
  const completion=new Promise(resolve=>{settled=resolve;});
  stopAnalysisForSwitch=()=>{controller.abort();return completion;};
  const hosted=(draft.grant.hosted_public_audio || draft.grant.self_audio) && provider!=='local';
  $('processing').hidden=false;$('reviewBody').inert=true;
  $('cancelProcessing').disabled=false;$('cancelProcessing').onclick=()=>controller.abort();
  const phases={starting:'Starting the model worker',asr:'Whisper is transcribing the proposed intervals',
    semantic:'Gemma is preparing meanings and vocabulary',gemini:'Waiting for Gemini suggestions',validating:'Checking the source intervals'};
  let phase='',polling=false,finished=false;
  const update=async()=>{
    if(polling||finished)return;
    polling=true;
    try{const r=await api('/api/studio/'+id+'/processing',{signal:controller.signal});phase=phases[r.phase]||phase;}
    catch{}finally{polling=false;}
    if(!finished)$('processingText').textContent=(phase||(hosted?'Preparing the authorized Gemini request':'Preparing on-device analysis'))+' · '+Math.floor((Date.now()-started)/1000)+' s of up to '+capabilities.compiler_seconds+' s';
  };
  update();const timer=setInterval(update,900),limit=setTimeout(()=>controller.abort(),(capabilities.compiler_seconds+15)*1000);
  try {
    await saveDraft();
    const res=await fetch('/api/studio/'+id+'/create-lesson',{...jsonPost({revision:draft.revision,generation:draft.generation,language:$('speechLanguage').value,provider:hosted?'gemini':'local'}),signal:controller.signal});
    const data=await res.json();if(!res.ok)throw Error(data.detail);
    if(draft?.id!==id)return;
    if(data.generated){await openDraft(id);$('compilerStatus').textContent=data.message;return;}
    Object.assign(draft.ml_candidates,data.results);
    if(applyCandidates(data.results,true)){change();await saveDraft();}
    editor.choose(work.selected,false);$('compilerStatus').textContent=data.message;
  }catch(e){if(draft?.id===id)$('compilerStatus').textContent=controller.signal.aborted?'Analysis stopped. Your audio is saved. Enter a meaning to continue.':e.message;}
  finally{finished=true;clearTimeout(limit);clearInterval(timer);$('processing').hidden=true;$('reviewBody').inert=false;if(!$('itemCue').value){$('corrections').open=true;$('compileAll').hidden=false;}stopAnalysisForSwitch=null;settled();}
}
$('compileAll').onclick=()=>suggestLesson();
$('retryOffline').onclick=()=>suggestLesson('local');
init().catch(err => message(err.message));

document.querySelectorAll('a[href]').forEach(a=>a.addEventListener('click',event=>{
  if(!dirty||event.ctrlKey||event.metaKey||a.target==='_blank')return;
  event.preventDefault();
  const dialog=document.createElement('dialog'),info=document.createElement('p');
  info.textContent='Save your edits before leaving Studio?';dialog.append(info);
  const leave=()=>{dirty=false;dialog.close();location.assign(a.href);};
  dialog.append(control('Save and leave',async()=>{try{await saveDraft();leave();}catch(e){info.textContent=e.message;}}),
    control('Leave without saving',leave),control('Stay here',()=>dialog.close()));
  dialog.onclose=()=>dialog.remove();document.body.append(dialog);dialog.showModal();
}));
