/* Shared profile switcher + saved-progress helper for ResumeIQ, CareerOS and UniStudio.
   Profiles are local workspaces (one per person or role). Progress is saved to
   the active profile on this machine, so closing and reopening picks up where
   you left off. */
(function(){
  const css=`
.pf-chip{all:unset;cursor:pointer;display:flex;align-items:center;gap:8px;padding:4px 10px 4px 4px;border-radius:999px;border:1px solid var(--line);background:var(--surface);font-size:13px;font-weight:600;color:var(--ink);max-width:140px}
.pf-nm{display:none}.pf-chip{padding:3px}
.pf-chip:hover{border-color:var(--line-2)}
.pf-av{flex:none;width:26px;height:26px;border-radius:50%;display:grid;place-items:center;color:#fff;font-size:11.5px;font-weight:700}
.pf-nm{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.pf-menu{position:fixed;z-index:80;min-width:280px;max-width:340px;background:var(--surface);border:1px solid var(--line);border-radius:14px;box-shadow:0 18px 50px rgba(0,0,0,.18);padding:8px}
.pf-row{all:unset;box-sizing:border-box;cursor:pointer;display:flex;align-items:center;gap:10px;width:100%;padding:8px;border-radius:10px;font-size:13.5px;color:var(--ink)}
.pf-row:hover{background:var(--surface-2)}
.pf-row small{display:block;color:var(--muted);font-weight:400;font-size:12px}
.pf-sep{height:1px;background:var(--line);margin:6px 2px}
.pf-veil{position:fixed;inset:0;z-index:90;background:color-mix(in srgb,var(--bg) 80%,transparent);backdrop-filter:blur(8px);display:grid;place-items:center;padding:16px}
.pf-box{width:min(460px,100%);background:var(--surface);border:1px solid var(--line);border-radius:18px;box-shadow:0 24px 70px rgba(0,0,0,.2);padding:24px}
.pf-box h2{font-family:Fraunces,Georgia,serif;font-size:24px;margin:0 0 4px}
.pf-box p{color:var(--muted);font-size:13.5px;margin:0 0 16px}
.pf-list{display:flex;flex-direction:column;gap:6px;margin-bottom:14px}
.pf-list .pf-row{border:1px solid var(--line)}
.pf-f{display:block;font-size:12.5px;font-weight:500;color:var(--ink-2);margin-top:10px}
.pf-f input,.pf-box>input{display:block;width:100%;box-sizing:border-box;margin-top:4px;font:inherit;font-size:14px;padding:10px 12px;border-radius:10px;border:1px solid var(--line);background:var(--surface-2,var(--surface));color:var(--ink)}
.pf-act{display:flex;gap:8px;justify-content:flex-end;margin-top:16px;flex-wrap:wrap}
.pf-note{font-size:12px;color:var(--muted);margin-top:10px}
.pf-err{color:var(--bad,#c0392b);font-size:12.5px;margin-top:8px;min-height:16px}
.pf-check input{flex:none;margin-top:3px;width:auto}
.pf-check{display:flex;gap:8px;align-items:flex-start;font-size:13px;margin-top:12px;color:var(--ink-2)}
.pf-welcome{position:fixed;left:50%;bottom:20px;transform:translateX(-50%);z-index:70;display:flex;gap:10px;align-items:center;padding:10px 12px 10px 16px;border-radius:14px;background:var(--ink);color:var(--bg);font-size:13.5px;box-shadow:0 10px 30px rgba(0,0,0,.25);max-width:calc(100vw - 32px)}
.pf-welcome button{all:unset;cursor:pointer;padding:6px 10px;border-radius:9px;background:color-mix(in srgb,var(--bg) 18%,transparent);font-weight:600;font-size:12.5px}
`;
  const st=document.createElement('style');st.textContent=css;document.head.append(st);
  const el=(t,p={},...k)=>{const n=document.createElement(t);for(const[a,v]of Object.entries(p)){if(a==='class')n.className=v;else if(a==='text')n.textContent=v;else if(a.startsWith('on'))n[a]=v;else if(v!=null&&v!==false)n.setAttribute(a,v===true?'':v)}for(const c of k.flat())if(c!=null&&c!==false)n.append(c.nodeType?c:document.createTextNode(c));return n};
  const initials=n=>(n||'?').split(/\s+/).filter(w=>/^[A-Za-z]/.test(w)).slice(0,2).map(w=>w[0].toUpperCase()).join('')||'?';
  const av=p=>p.avatar?el('span',{class:'pf-av',style:`background:url(/api/accounts/${p.id}/avatar?v=${p.avatar}) center/cover`}):el('span',{class:'pf-av',style:`background:${p.color}`,text:initials(p.name)});
  const _fetch=window.fetch.bind(window);
  let INFO=null,veilOpen=false;
  async function j(url,method='GET',body){const r=await _fetch(url,{method,headers:{'Content-Type':'application/json'},body:body?JSON.stringify(body):undefined,credentials:'same-origin'});let d={};try{d=await r.json()}catch{}if(!r.ok)throw Error(typeof d.detail==='string'?d.detail:'Request failed');return d}
  /* Any API call made without an open profile shows the picker. */
  window.fetch=async(...a)=>{const r=await _fetch(...a);if(r.status===401){try{const d=await r.clone().json();if(d.detail==='profile_required')picker()}catch{}}return r};

  function chip(){const host=document.querySelector('.top-right');if(!host||!INFO||!INFO.active)return;let c=document.getElementById('pf-chip');
    if(!c){c=el('button',{class:'pf-chip',id:'pf-chip','aria-haspopup':'menu','aria-label':'Profile menu'});host.prepend(c)}
    const p=INFO.active;c.replaceChildren(av(p),el('span',{class:'pf-nm',text:p.name.split(/\s+/)[0]}));c.title=p.role?`${p.name} · ${p.role}`:p.name;c.onclick=e=>{e.stopPropagation();menu(c)}}
  function closeMenu(){document.querySelector('.pf-menu')?.remove()}
  document.addEventListener('click',e=>{if(!e.target.closest('.pf-menu'))closeMenu()});
  function menu(anchor){closeMenu();const r=anchor.getBoundingClientRect();const m=el('div',{class:'pf-menu',role:'menu',style:`top:${r.bottom+8}px;right:${Math.max(8,innerWidth-r.right)}px`});
    m.append(el('div',{class:'pf-row',style:'cursor:default'},av(INFO.active),el('span',{},INFO.active.name,el('small',{text:[INFO.active.role,INFO.active.tagline].filter(Boolean).join(' · ')||'Profile'}))),el('div',{class:'pf-sep'}));
    for(const p of INFO.profiles.filter(p=>!p.active))m.append(el('button',{class:'pf-row',role:'menuitem',onclick:()=>openProfile(p)},av(p),el('span',{},p.name+(p.locked?'  🔒':''),el('small',{text:p.role||'Switch to this profile'}))));
    m.append(el('button',{class:'pf-row',role:'menuitem',onclick:()=>{closeMenu();createDialog()}},el('span',{class:'pf-av',style:'background:var(--line-2);color:var(--ink)',text:'+'}),el('span',{},'New profile',el('small',{text:'For another person or another role you’re targeting'}))),
      el('div',{class:'pf-sep'}),el('button',{class:'pf-row',role:'menuitem',onclick:()=>{closeMenu();window.Customize?Customize.open('me'):settings()}},'Personalize profile'),el('button',{class:'pf-row',role:'menuitem',onclick:()=>{closeMenu();settings()}},'Passcode & profile settings'),
      el('button',{class:'pf-row',role:'menuitem',onclick:async()=>{await j('/api/accounts/signout','POST');location.reload()}},INFO.active.locked?'Lock and switch profile':'Switch profile'));
    document.body.append(m)}
  function veil(box){document.querySelector('.pf-veil')?.remove();const v=el('div',{class:'pf-veil',role:'dialog','aria-modal':'true'},box);document.body.append(v);veilOpen=true;setTimeout(()=>box.querySelector('input,button')?.focus(),30);return v}
  function shut(){document.querySelector('.pf-veil')?.remove();veilOpen=false}
  async function picker(){if(veilOpen)return;INFO=await j('/api/accounts');const box=el('div',{class:'pf-box'},el('h2',{text:'Who’s using this?'}),el('p',{text:'Each profile keeps its own vault, jobs, resumes, letters and progress on this computer.'}));
    box.append(el('div',{class:'pf-list'},INFO.profiles.map(p=>el('button',{class:'pf-row',onclick:()=>openProfile(p)},av(p),el('span',{},p.name+(p.locked?'  🔒':''),el('small',{text:(p.role||'Profile')+(p.last_used?` · last used ${new Date(p.last_used*1000).toLocaleDateString()}`:'')}))))),
      el('div',{class:'pf-act'},el('button',{class:'btn ghost',text:'+ New profile',onclick:()=>createDialog(true)})));veil(box)}
  async function openProfile(p){closeMenu();if(!p.locked){await j(`/api/accounts/${p.id}/open`,'POST',{});location.reload();return}
    const inp=el('input',{type:'password',autocomplete:'off',placeholder:'Passcode'}),err=el('div',{class:'pf-err'});
    const go=async()=>{try{await j(`/api/accounts/${p.id}/open`,'POST',{passcode:inp.value});location.reload()}catch(e){err.textContent=e.message;inp.select()}};inp.onkeydown=e=>{if(e.key==='Enter')go()};
    veil(el('div',{class:'pf-box'},el('h2',{},av(p),' ',p.name),el('p',{text:'This profile is locked. Enter its passcode.'}),inp,err,el('div',{class:'pf-act'},el('button',{class:'btn ghost',text:'Back',onclick:()=>{shut();if(!INFO.active)picker()}}),el('button',{class:'btn primary',text:'Open',onclick:go}))))}
  function createDialog(fromPicker){const name=el('input',{placeholder:'e.g. Jordan, or Jordan — Research'}),role=el('input',{placeholder:'e.g. Software engineer, Academic, Consultant'}),code=el('input',{type:'password',autocomplete:'new-password',placeholder:'Optional — at least 4 characters'}),copy=el('input',{type:'checkbox'}),err=el('div',{class:'pf-err'});
    const canCopy=!!(INFO&&INFO.active);
    const go=async()=>{try{await j('/api/accounts','POST',{name:name.value,role:role.value,passcode:code.value,copy_vault:canCopy&&copy.checked});location.reload()}catch(e){err.textContent=e.message}};
    veil(el('div',{class:'pf-box'},el('h2',{text:'New profile'}),el('p',{text:'Use one per person, or one per career direction (for example engineering vs. research), so jobs, drafts and progress stay separate.'}),
      el('label',{class:'pf-f'},'Name',name),el('label',{class:'pf-f'},'Role or focus (optional)',role),el('label',{class:'pf-f'},'Passcode (optional)',code),
      canCopy?el('label',{class:'pf-check'},copy,el('span',{text:`Start with a copy of ${INFO.active.name}’s verified vault and profile updates (jobs and drafts aren’t copied). Only for the same person.`})):null,
      el('div',{class:'pf-note',text:'Profiles stay on this computer. A passcode keeps others who share it out of the app; it doesn’t encrypt the files.'}),err,
      el('div',{class:'pf-act'},el('button',{class:'btn ghost',text:'Cancel',onclick:()=>{shut();if(fromPicker||!INFO.active)picker()}}),el('button',{class:'btn primary',text:'Create profile',onclick:go}))))}
  function settings(){const p=INFO.active,name=el('input'),role=el('input'),cur=el('input',{type:'password',autocomplete:'current-password',placeholder:p.locked?'Current passcode':'Not set'}),nw=el('input',{type:'password',autocomplete:'new-password',placeholder:p.locked?'New passcode (blank = remove)':'New passcode (optional)'}),err=el('div',{class:'pf-err'});name.value=p.name;role.value=p.role||'';
    const save=async()=>{try{const body={name:name.value,role:role.value};if(nw.value||(p.locked&&cur.value)){body.current_passcode=cur.value;body.new_passcode=nw.value}await j('/api/accounts/'+p.id,'PATCH',body);location.reload()}catch(e){err.textContent=e.message}};
    const del=()=>{const conf=el('input',{placeholder:p.name}),pc=el('input',{type:'password',placeholder:'Passcode'}),e2=el('div',{class:'pf-err'});
      veil(el('div',{class:'pf-box'},el('h2',{text:'Remove this profile?'}),el('p',{text:'Its data is moved to profile/accounts/.removed on the drive, so it can be recovered. Type the profile name to confirm.'}),conf,p.locked?pc:null,e2,
        el('div',{class:'pf-act'},el('button',{class:'btn ghost',text:'Cancel',onclick:shut}),el('button',{class:'btn',style:'background:var(--bad,#c0392b);color:#fff',text:'Remove profile',onclick:async()=>{try{await j(`/api/accounts/${p.id}/delete`,'POST',{confirm_name:conf.value,passcode:pc.value});location.reload()}catch(e){e2.textContent=e.message}}}))))};
    veil(el('div',{class:'pf-box'},el('h2',{text:'Profile settings'}),el('label',{class:'pf-f'},'Name',name),el('label',{class:'pf-f'},'Role or focus',role),p.locked?el('label',{class:'pf-f'},'Current passcode',cur):null,el('label',{class:'pf-f'},p.locked?'Change passcode':'Add a passcode',nw),err,
      el('div',{class:'pf-act'},INFO.profiles.length>1?el('button',{class:'btn ghost',style:'margin-right:auto',text:'Remove profile…',onclick:del}):null,el('button',{class:'btn ghost',text:'Cancel',onclick:shut}),el('button',{class:'btn primary',text:'Save',onclick:save}))))}

  /* ---- saved progress ---- */
  let pending={},timer=null,loaded=null;
  const AppState={
    async load(){if(loaded)return loaded;try{loaded=await j('/api/accounts/state')}catch{loaded={data:{}}}return loaded},
    get(){return(loaded&&loaded.data)||{}},
    save(part){Object.assign(pending,part);if(loaded)Object.assign(loaded.data,part);clearTimeout(timer);timer=setTimeout(AppState.flush,600)},
    async flush(){if(!Object.keys(pending).length)return;const body=pending;pending={};try{await _fetch('/api/accounts/state',{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({data:body}),keepalive:true})}catch{}},
    welcome(text,actions=[]){if(!text)return;const w=el('div',{class:'pf-welcome',role:'status'},el('span',{text}),...actions.map(([label,fn])=>el('button',{text:label,onclick:()=>{w.remove();fn()}})),el('button',{text:'×','aria-label':'Dismiss',onclick:()=>w.remove()}));document.body.append(w);setTimeout(()=>w.remove(),14000)},
    since(ts){if(!ts)return'';const m=(Date.now()/1000-ts)/60;return m<60?`${Math.round(m)} min ago`:m<1440?`${Math.round(m/60)} h ago`:`${Math.round(m/1440)} day${m<2880?'':'s'} ago`}};
  addEventListener('pagehide',()=>AppState.flush());addEventListener('visibilitychange',()=>{if(document.visibilityState==='hidden')AppState.flush()});
  window.AppState=AppState;
  window.Profiles={settings:()=>settings(),ready:(async()=>{INFO=await j('/api/accounts');if(!INFO.active){picker();return null}chip();await AppState.load();return INFO.active})(),picker};
})();
