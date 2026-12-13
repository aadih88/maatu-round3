  const roomIcons = {
    mic: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"><rect x="8.5" y="3" width="7" height="12" rx="3.5"/><path d="M5.5 11.5a6.5 6.5 0 0 0 13 0M12 18v3"/></svg>',
    play: '<svg viewBox="0 0 24 24" fill="currentColor"><path d="M8 5.5v13a1 1 0 0 0 1.5.86l10.2-6.5a1 1 0 0 0 0-1.72L9.5 4.64A1 1 0 0 0 8 5.5z"/></svg>',
    stop: '<svg viewBox="0 0 24 24" fill="currentColor"><rect x="6" y="6" width="12" height="12" rx="2.5"/></svg>',
    back: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M15 5l-7 7 7 7"/></svg>',
    close: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><path d="M6 6l12 12M18 6L6 18"/></svg>',
    redo: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M4 12a8 8 0 1 0 2.4-5.7L4 8.5"/><path d="M4 4v4.5h4.5"/></svg>',
    check: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>',
    speaker: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M4 9.5h3.5L12 6v12l-4.5-3.5H4z"/><path d="M15.5 9a4 4 0 0 1 0 6M18 6.5a7.5 7.5 0 0 1 0 11"/></svg>',
    upload: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M12 16V4M7 9l5-5 5 5M5 20h14"/></svg>',
    star: '<svg viewBox="0 0 24 24" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"><path d="M12 3.8l2.5 5.1 5.6.8-4 3.9.9 5.6-5-2.6-5 2.6.9-5.6-4-3.9 5.6-.8z"/></svg>',
    search: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"><circle cx="11" cy="11" r="6.5"/><path d="M20 20l-4.2-4.2"/></svg>',
    scissors: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"><circle cx="6" cy="7" r="2.5"/><circle cx="6" cy="17" r="2.5"/><path d="M8 8.5L20 17M8 15.5L20 7"/></svg>',
    arrow: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12h14M13 6l6 6-6 6"/></svg>'
  };
  const roomLogo = '<svg class="logo-mark" viewBox="0 0 64 64" aria-hidden="true"><rect width="64" height="64" rx="18" fill="currentColor"/><g fill="#F6F1E6"><rect x="15" y="26" width="6" height="12" rx="3"/><rect x="25" y="17" width="6" height="30" rx="3"/><rect x="35" y="22" width="6" height="20" rx="3"/></g><circle cx="48" cy="32" r="4" fill="#C6A15B"/></svg>';

  const collectionArt = {
    family: '<svg viewBox="0 0 200 140" aria-hidden="true"><circle cx="78" cy="74" r="38" fill="none" stroke="#E9D9B4" stroke-width="1.2"/><circle cx="118" cy="74" r="38" fill="none" stroke="#E9D9B4" stroke-width="1.2"/><circle cx="98" cy="50" r="30" fill="none" stroke="#C6A15B" stroke-width="1.2"/><circle cx="98" cy="74" r="4" fill="#C6A15B"/></svg>',
    village: '<svg viewBox="0 0 200 140" aria-hidden="true"><circle cx="140" cy="44" r="16" fill="#C6A15B"/><path d="M0 110 Q50 60 100 100 T200 92 V140 H0z" fill="#2D5140"/><path d="M0 124 Q70 90 130 118 T200 116 V140 H0z" fill="#173025"/><path d="M40 92v-20M34 80l6-10 6 10" stroke="#E9D9B4" stroke-width="1.2" fill="none"/></svg>',
    everyday: '<svg viewBox="0 0 200 140" aria-hidden="true"><g fill="none" stroke="#E9D9B4" stroke-width="1.2" stroke-linecap="round"><path d="M20 100 C60 40 100 130 140 60 S190 70 190 40"/><path d="M20 116 C60 56 100 146 140 76 S190 86 190 56" stroke="#C6A15B"/></g><circle cx="140" cy="60" r="4" fill="#C6A15B"/></svg>'
  };

function shellNav(session,active){
  const header=document.querySelector('.site-header');
  header.querySelector('.brand').innerHTML=roomLogo+'<span class="brand-kn" lang="kn">ಮಾತು</span><span class="brand-lat">maatu</span>';
  let nav=document.querySelector('#navigation')||header.querySelector('nav')||document.createElement('nav');
  nav.id='navigation';nav.className='nav';nav.setAttribute('aria-label','Main navigation');
  header.insertBefore(nav,header.querySelector('.demo-role'));
  const curator=session.role==='operator';
  const links=curator?[['overview','Home'],['contributions','My Contributions'],['studio','Studio'],['settings','Settings']]:
    [['today','Today'],['explore','Explore'],['mine','My Language'],['settings','Settings']];
  nav.replaceChildren();
  for(const [key,label] of links){const a=document.createElement('a');a.textContent=label;a.className='nav-link'+(active===key?' active':'');
    a.href=key==='studio'?'/studio.html':'/home.html#'+key;if(key===active)a.setAttribute('aria-current','page');nav.append(a);}
}
