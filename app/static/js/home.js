const view=document.querySelector('#view'), notice=document.querySelector('#notice');
let session, epoch=0;
const learnerTabs={today:'Today',explore:'Explore',mine:'My Language',settings:'Settings'};
const curatorTabs={overview:'Home',contributions:'My Contributions',settings:'Settings'};
function el(tag,text,cls){const n=document.createElement(tag);if(text)n.textContent=text;if(cls)n.className=cls;return n;}
function link(text,url,primary=false){const n=el('a',text,primary?'room-primary':'room-link');n.href=url;return n;}
function button(text,fn){const n=el('button',text);n.onclick=async()=>{try{await fn();}catch(e){notice.textContent=e.message;}};return n;}
async function api(path,opts){const r=await fetch(path,opts);if(r.status===401){location.replace('/pair.html');throw Error('Pair this browser.');}
const data=await r.json();if(!r.ok)throw Error(data.detail||'Request failed.');return data;}
const lesson=(id,mode='learn')=>'/lesson.html?id='+encodeURIComponent(id)+'&mode='+mode;
function heading(label,sub){view.append(el('h1',label));if(sub)view.append(el('p',sub));}
function section(name){const n=el('section',null,'home-section');n.append(el('h2',name));view.append(n);return n;}
function entry(title,meta,url){const n=link('',url);n.className='material-entry';n.append(el('strong',title),el('span',meta));return n;}
function searchBox(label){const n=el('input');n.type='search';n.placeholder=label;n.setAttribute('aria-label',label);return n;}
function selection(label,items){const n=el('select');n.setAttribute('aria-label',label);for(const [key,title] of items)n.add(new Option(title,key));return n;}
const feedback={recognized:'Understood; needed retrieval help',supported:'Remembered with support',remembered:'Remembered independently',retrieval:'Struggled to say it',help:'Needed help',again:'Wanted earlier review',meaning:'Meaning unclear'};
function relative(t){if(!t)return '';const m=Math.ceil((Date.parse(t)-Date.now())/60000);return m<=0?'due now':m<60?'in '+m+' min':m<1440?'in '+Math.ceil(m/60)+' hours':'in '+Math.round(m/1440)+' day(s)';}
function settings(){
  heading('Settings');const panel=section('Device access');panel.append(el('p',(session.demo?'Local demonstration · ':'Paired as ')+(session.role==='operator'?'Curator':'Learner')+' · '+session.audience+' audience.'));
  if(!session.demo)panel.append(button('Switch role / unpair',async()=>{await api('/api/unpair',{method:'POST'});location.replace('/pair.html');}));
  if(session.role==='operator'){const material=section('Existing recordings');material.append(link('Restore starter audio','/studio.html?restore=1'));}
  if(session.graph_inspection){
    const panel=section('Developer · learning graph'),output=el('div');
    panel.append(button('Inspect current graph',async()=>{
      const graph=await api('/api/developer/graph');output.replaceChildren();
      if(!graph.available){output.append(el('p','Graph unavailable. Deterministic practice is active.'));return;}
      const trace=graph.assistance;
      output.append(el('h3','Most recent learning assistance'));
      if(trace){
        const path=el('ol');path.className='graph-path';
        for(const step of [trace.trigger,trace.title,trace.reason])path.append(el('li',step));
        output.append(path);
        if(trace.audio_kind){const audio=el('audio');audio.controls=true;audio.preload='none';audio.setAttribute('aria-label','Authentic assistance recording');
          audio.src='/api/lessons/'+encodeURIComponent(trace.audio_lesson)+'/'+trace.audio_kind;
          output.append(el('p','Hear the associated recording · '+trace.audio_title),audio);}
      }else output.append(el('p','No learning assistance has been selected in this running session.'));
      const total=o=>Object.values(o).reduce((a,b)=>a+b,0);
      output.append(el('p',total(graph.nodes)+' nodes · '+total(graph.relationships)+' relationships'));
      const details=el('details');details.append(el('summary','Types, actual connections and query'));output.append(details);
      for(const [title,counts] of [['Nodes',graph.nodes],['Relationships',graph.relationships]]){
        details.append(el('h3',title),el('p',Object.entries(counts).map(([type,n])=>type+' '+n).join(' · ')||'None'));
      }
      const list=el('ul');for(const edge of graph.links||[])list.append(el('li',edge.from+' → '+edge.relationship+' → '+edge.to));
      if(list.children.length)details.append(list);
      if(trace)details.append(el('code',trace.query));
    }),output);panel.querySelector('button').id='inspectGraph';
  }
  if(session.role==='learner'){
    const prefs=section('Practice preferences'),size=selection('Session length',[['1','One expression'],['3','Three expressions'],['5','Five expressions']]);
    size.value=localStorage.getItem('maatu.length')||'5';size.onchange=()=>localStorage.setItem('maatu.length',size.value);
    prefs.append(el('p','Preferred practice session length'),size);
    const pace=selection('Time to repeat',[['1.75','Standard'],['2.5','More time']]);pace.value=localStorage.getItem('maatu.pace')||'1.75';
    pace.onchange=()=>localStorage.setItem('maatu.pace',pace.value);prefs.append(el('p','Hands-free speaking time'),pace);
    const lang=selection('Preferred explanation language',['Any','English','Hindi','Kannada'].map(v=>[v,v]));
    lang.value=localStorage.getItem('maatu.language')||'Any';lang.onchange=()=>localStorage.setItem('maatu.language',lang.value);
    prefs.append(el('p','Prefer available spoken context in'),lang);const script=selection('Kannada script',[['off','Roman transliteration'],['on','Roman and Kannada script']]);script.value=localStorage.getItem('maatu.script')||'off';script.onchange=()=>localStorage.setItem('maatu.script',script.value);prefs.append(el('p','Display'),script);
  }
}
function curator(tab,rows){
  const drafts=rows.filter(r=>r.state==='draft'),published=rows.filter(r=>r.state==='published');
  if(tab==='overview'){
    view.innerHTML='<section class="c-hero"><div class="c-hero-copy"><p class="eyebrow">For curators</p><h1 class="display">Share a little<br><em>language.</em></h1><p class="lede">A few minutes of everyday speech becomes a lesson for someone finding their words.</p><a class="btn ghost" href="/studio.html?import=1">'+roomIcons.upload+'Import audio</a></div><div class="mic-stage"><div class="halo"></div><a aria-label="Record now" class="mic-xl" href="/studio.html"><span class="ring r1"></span><span class="ring r2"></span><span class="ring r3"></span><span class="mic-core">'+roomIcons.mic+'</span></a><span class="mic-label">Record something</span></div></section><section class="contrib"><div class="sec-head"><h2 class="sec-title">Your contributions</h2><a href="#contributions">View all</a></div><ul class="contrib-list"></ul></section>';
    if(session.graph_inspection)view.append(link('Inspect learning assistance','#graph'));
    const list=view.querySelector('ul');
    if(!rows.length)list.append(el('li','Your first saved recording will appear here.'));
    for(const r of rows.slice(0,5)){
      const li=el('li'),a=link('',r.state==='draft'?'/studio.html?draft='+r.id:'#contributions');a.className='contrib-item';
      const meta=el('div',null,'contrib-meta');meta.append(el('h3',r.title||'Untitled contribution'),el('span',r.speaker));
      a.append(meta,el('span',r.state,'chip chip-'+r.state));li.append(a);list.append(li);
    }
    return;
  }
  heading(curatorTabs[tab]);if(tab==='drafts')view.append(link('New contribution','/studio.html'));
  const q=searchBox('Find a recording, expression, speaker or collection'),list=el('div'),status=selection('Contribution status',['all','draft','published','hidden','withdrawn'].map(s=>[s,s]));view.append(q,status,list);
  function render(){
    list.replaceChildren();
    const found=rows.filter(r=>(status.value==='all'||status.value===r.state)&&
      [r.title,r.speaker,r.collection,...(r.expressions||[])].join(' ').toLowerCase().includes(q.value.trim().toLowerCase()));
    if(!found.length)list.append(el('p','No matching '+(tab==='drafts'?'drafts':'contributions')+'.'));
    for(const r of found){
      const card=el('article',null,'material-card');card.append(el('h3',r.title||'Untitled contribution'),el('p',r.speaker+' · '+r.state+(r.collection?' · '+r.collection:'')));
      if(r.state==='draft')card.append(link('Resume draft','/studio.html?draft='+r.id));
      if(r.state==='published'){card.append(el('p',(r.expressions||[]).join(' · ')),link('Learner preview',lesson(r.id)+'&preview=1'));}
      for(const action of (r.state==='draft'?['erase']:r.state==='withdrawn'?['erase']:r.state==='hidden'?['withdraw','erase']:['hide','withdraw','erase'])){
        card.append(button(action==='erase'&&r.state==='draft'?'Discard draft':action,async()=>{
          if(confirm(action+' this contribution? '+(action==='erase'?'This removes the local takes and associated learning records.':''))){
            await api('/api/studio/'+r.id+'/'+action,{method:'POST'});await load();
          }
        }));
      }list.append(card);
    }
  }q.oninput=status.onchange=render;render();
}
function learner(tab,rows,history,due,choice){
  const byId=new Map(rows.map(r=>[r.id,r])),known=new Map(history.map(r=>[r.lesson,r]));
  if(tab==='today'){
    view.innerHTML='<section class="l-hero"><div><p class="eyebrow">Today</p><h1 class="display">Find your<br><em>words.</em></h1></div><div class="week"></div></section><section class="opps"><a class="opp-main"><span class="opp-copy"><span class="eyebrow light">Today</span><span class="opp-title"></span><span class="opp-sub"></span></span><span class="opp-play">'+roomIcons.play+'</span></a><a class="opp" href="#explore"><span class="opp-t">Explore expressions</span>'+roomIcons.arrow+'</a><a class="opp" href="#mine"><span class="opp-t">Revisit my language</span>'+roomIcons.arrow+'</a></section>';
    const main=view.querySelector('.opp-main'), ready=byId.has(choice.lesson);
    const sessionUrl=lesson(choice.lesson,choice.mode)+'&session=1';
    main.href=ready?sessionUrl+'&guided=1':'#explore';
    if(ready){const manual=link('Self-paced practice',sessionUrl);manual.setAttribute('aria-label','Start practice');view.querySelector('.week').after(manual);}
    main.setAttribute('aria-label',ready?'Start guided practice':'Explore available material');
    main.querySelector('.opp-title').textContent=ready?'Start voice-guided practice':'Explore available material';
    main.querySelector('.opp-sub').textContent=ready?choice.reason:'No approved recording is available for this audience yet.';
    if(history.length)view.querySelector('.week').textContent=history.length+' encountered in My Language';
    const groups=new Map();
    for(const r of rows.filter(r=>r.has_audio)){const k=r.collection||r.category||'Expressions';groups.set(k,(groups.get(k)||0)+1);}
    if(groups.size){
      const group=section('Collections'),grid=el('div',null,'col-grid');group.append(grid);
      for(const [title,count] of groups){const a=el('a',null,'col-card col-everyday'),meta=el('span',null,'col-meta');
        a.href='#explore';a.onclick=()=>sessionStorage.setItem('maatu.filter',title);
        const art=el('span',null,'col-art');art.innerHTML=collectionArt.everyday;
        meta.append(el('span',title,'col-title'),el('span',count+' learning items','col-count'));a.append(art,meta);grid.append(a);}
    }
    if(choice.situations.length){const pick=selection('Practice situation',[['','Any situation'],...choice.situations.map(s=>[s,s])]);pick.value=sessionStorage.getItem('maatu.situation')||'';pick.onchange=()=>{sessionStorage.setItem('maatu.situation',pick.value);openRoom();};view.append(pick);}
    const resume=sessionStorage.getItem('maatu.resume');if(resume&&byId.has(resume))view.append(link('Resume last expression',lesson(resume)+'&continue=1'));
    return;
  }
  heading(learnerTabs[tab]);const q=searchBox('Search expression, vocabulary, speaker, region or situation');
  if(tab==='explore'){q.value=sessionStorage.getItem('maatu.filter')||'';sessionStorage.removeItem('maatu.filter');}
  const options=tab==='mine'?[['all','All encountered'],['bookmark','Bookmarked'],['help','To revisit'],['scheduled','Scheduled']]:
    [['all','All formats'],['audio','Audio supported'],['text','Text supported'],['unavailable','Audio unavailable']];
  const filter=selection('Filter material',options),list=el('div');view.append(q,filter,list);
  if(tab==='mine'){
    const head=el('section',null,'ml-head'),copy=el('div'),title=view.querySelector('h1');
    title.className='title-xl';copy.append(el('p','Your collection','eyebrow'),title);const search=el('label',null,'search');search.innerHTML=roomIcons.search;search.append(q);head.append(copy,search);view.prepend(head);
    const group=el('div',null,'filters');view.insertBefore(group,list);
    for(const [value,label] of options){const btn=button(label,()=>{filter.value=value;render();});btn.className='filter';btn.dataset.value=value;group.append(btn);}
    filter.hidden=true;list.className='ml-list';
  }
  function render(){
    view.querySelectorAll('.filter').forEach(b=>{b.classList.toggle('on',b.dataset.value===filter.value);b.setAttribute('aria-pressed',String(b.dataset.value===filter.value));});
    list.replaceChildren();let count=0;
    const data=tab==='mine'?history.map(h=>byId.get(h.lesson)).filter(Boolean):rows.slice().sort((a,b)=>Number(b.has_audio)-Number(a.has_audio));
    for(const r of data){
      const h=known.get(r.id),state=r.has_audio?'audio':r.has_cue?'text':'unavailable';
      if(![r.title,r.description,r.collection,r.context,r.dialect,r.speaker_label,r.vocabulary,r.roman,r.kannada].join(' ').toLowerCase().includes(q.value.toLowerCase()))continue;
      const f=filter.value;
      if(tab==='explore'&&f!=='all'&&f!==state||f==='bookmark'&&!h?.bookmarked||f==='scheduled'&&!h?.due||f==='help'&&(!h?.rating||h.rating==='remembered'))continue;
      const card=el('article',null,'material-card');
      card.classList.add('language-row');if(tab==='mine')card.classList.add('ml-row');card.append(el('h3',r.roman||r.title),el('p',[r.collection,r.speaker_label,r.dialect,r.language].filter(Boolean).join(' · ')));
      if(h&&tab==='mine'){
        const stats=h.counts;
        const status=h.rating==='remembered'?'Recalled':h.rating?'Needs practice':h.bookmarked?'Bookmarked':'Encountered';
        const chip=el('span',status,'chip chip-'+(h.rating==='remembered'?'approved':'pending'));
        card.append(el('p',r.description||'','ml-gloss'),chip);
        const mark=button('',async()=>{const current=await api('/api/lessons/'+encodeURIComponent(r.id));await api('/api/learning/'+encodeURIComponent(r.id)+'/bookmark',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({enabled:!h.bookmarked,version:current.recall.version})});await load();});
        mark.className='ml-star';mark.innerHTML=roomIcons.star;mark.setAttribute('aria-label',h.bookmarked?'Remove bookmark':'Bookmark expression');mark.setAttribute('aria-pressed',String(h.bookmarked));card.append(mark);
        const details=el('details');details.append(el('summary','Practice history'));card.append(details);details.append(el('p',[
          stats.visit?'Encountered':null,stats.listen?'Listened '+stats.listen+' time(s)':null,
          stats.practice?'Practised '+stats.practice+' time(s)':null,
          h.outcomes.remembered?'Independent recalls reported: '+h.outcomes.remembered:null,
          stats.comprehended?'Understood the recorded expression':null,stats.meaning_help?'Requested meaning support':null,stats.real_world?'Reported using this in conversation':null,stats.contextual?'Practised in context':null,stats.chunk?'Used pronunciation help':null,h.spoken_assessment?('Speech check · '+({match:'reviewed words heard',alternative:'accepted alternative heard',partial:'part of the target heard',different:'other reviewed words heard',bridge:'familiar equivalent heard'}[h.spoken_assessment]||'reviewed')):null,h.rating?feedback[h.rating]:null,h.due?'Next review '+relative(h.due):null,h.bookmarked?'Bookmarked':null
        ].filter(Boolean).join(' · ')));
      }
      if(r.has_audio){
        const audio=el('audio'),path='/api/lessons/'+encodeURIComponent(r.id);
        const contextOnly=r.in_context&&!r.isolated_audio;
        const label=contextOnly?'Hear in context':r.isolated_audio?(r.unit_kind==='word'?'Play word':'Play phrase'):'Play audio';
        const play=button(label,async()=>{
          if(!audio.paused){audio.pause();return;}
          view.querySelectorAll('audio').forEach(a=>a.pause());
          const current=await api(path);
          audio.onended=async()=>{try{await api('/api/learning/'+encodeURIComponent(r.id)+'/event',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({id:crypto.randomUUID(),version:current.recall.version,kind:contextOnly?'source_listen':'listen'})});}catch(e){notice.textContent=e.message;}};
          audio.src=path+(contextOnly?'/audio/in_context':'/long_audio');await audio.play();
        });
        audio.onplay=()=>play.setAttribute('aria-label','Pause audio');audio.onpause=()=>play.setAttribute('aria-label',label);
        play.setAttribute('aria-label',label);play.className='mini-play';play.innerHTML=roomIcons.play;card.prepend(audio,play);
      }
      if(r.has_cue){card.append(link(r.has_audio?'Listen & practise':'Read expression',lesson(r.id)),link('Independent recall',lesson(r.id,'recall')));}
      else card.append(el('p','Audio unavailable for this audience.'));
      list.append(card);count++;
    }
    if(!count)list.append(el('p',tab==='mine'?'No matching learning history yet. Open an expression in Explore.':'No matching expressions.'),link('Explore','#explore'));
  }q.oninput=filter.onchange=render;render();
  if(tab==='explore'){const d=el('details');d.append(el('summary','Public language references'));view.append(d);d.ontoggle=async()=>{if(d.open&&d.children.length===1){for(const r of await api('/api/learning/lexicon')){const a=el('a',r.attribution+' · '+r.license);a.href=r.url;a.target='_blank';a.rel='noreferrer';const p=el('p',r.text+' · '+r.gloss+' — ');p.append(a);d.append(p);}}};}
}
async function load(){
  const token=++epoch;notice.textContent='';session=await api('/api/session');showDemoRole(session);
  const isLearner=session.role==='learner',tabs=isLearner?learnerTabs:curatorTabs;
  const hash=location.hash.slice(1),tab=hash==='graph'&&session.graph_inspection?'settings':Object.hasOwn(tabs,hash)?hash:Object.keys(tabs)[0];
  document.querySelector('#role').textContent=isLearner?'Learner':'Curator';
  shellNav(session,tab);
  const data=tab==='settings'?[]:await Promise.all(isLearner?[api('/api/lessons'),api('/api/learning/progress'),api('/api/review/today'),api('/api/learning/selection?situation='+encodeURIComponent(sessionStorage.getItem('maatu.situation')||'')+'&language='+encodeURIComponent(localStorage.getItem('maatu.language')||''))]:[api('/api/studio/manage')]);
  if(token!==epoch)return;view.replaceChildren();document.title=tabs[tab]+' | Maatu';
  if(tab==='settings'){settings();if(hash==='graph')document.querySelector('#inspectGraph')?.click();}else if(isLearner)learner(tab,...data);else curator(tab,data[0].sort((a,b)=>b.updated.localeCompare(a.updated)));
}
function openRoom(){load().catch(e=>{notice.textContent=e.message;});}
window.addEventListener('hashchange',openRoom);window.addEventListener('pageshow',e=>{if(e.persisted)openRoom();});openRoom();