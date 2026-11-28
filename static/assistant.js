/* CareerOS assistant: local-AI chat (Help + Career coach) and reminders.
   Shared by CareerOS, Resume Studio and UniStudio. Runs on the free local
   model through /api/career/ai/*; nothing leaves this computer. */
(()=>{
const css=`
.as-fab{all:unset;position:fixed;right:18px;bottom:18px;z-index:72;cursor:pointer;width:52px;height:52px;border-radius:50%;display:grid;place-items:center;background:var(--brand,#2b54d6);color:#fff;box-shadow:0 10px 28px rgba(0,0,0,.25);transition:transform .15s}
.as-fab:hover{transform:scale(1.06)}.as-fab:focus-visible{outline:2px solid var(--ink,#111);outline-offset:3px}
.as-fab svg{width:24px;height:24px}
.as-badge{position:absolute;top:-3px;right:-3px;min-width:18px;height:18px;padding:0 5px;border-radius:9px;background:var(--bad,#b0243b);color:#fff;font:700 11px/18px var(--sans,system-ui);text-align:center}
.as-badge[hidden]{display:none}
.as-panel{position:fixed;right:18px;bottom:82px;z-index:86;width:min(420px,calc(100vw - 24px));height:min(640px,calc(100vh - 110px));display:flex;flex-direction:column;background:var(--surface,#fff);color:var(--ink,#111);border:1px solid var(--line,#e6e3dc);border-radius:18px;box-shadow:0 30px 80px rgba(0,0,0,.25);overflow:hidden;font:14px/1.5 var(--sans,system-ui)}
.as-panel[hidden]{display:none}
@media(max-width:560px){.as-panel{right:12px;left:12px;width:auto;bottom:78px;height:calc(100vh - 100px)}}
.as-head{display:flex;align-items:center;gap:8px;padding:12px 12px 10px 16px;border-bottom:1px solid var(--line,#e6e3dc)}
.as-head b{font-weight:700}
.as-tabs{display:inline-flex;background:var(--surface-2,#faf9f6);border:1px solid var(--line,#e6e3dc);border-radius:10px;padding:3px;margin-left:auto}
.as-tabs button{all:unset;cursor:pointer;padding:5px 10px;border-radius:7px;font-weight:600;font-size:12.5px;color:var(--ink-2,#454a55)}
.as-tabs button[aria-pressed="true"]{background:var(--surface,#fff);color:var(--ink,#111);box-shadow:0 1px 3px rgba(0,0,0,.12)}
.as-x{all:unset;cursor:pointer;width:28px;height:28px;border-radius:8px;display:grid;place-items:center;color:var(--muted,#7c8190)}
.as-x:hover{background:var(--surface-2,#faf9f6);color:var(--ink,#111)}
.as-x:focus-visible,.as-tabs button:focus-visible,.as-chip:focus-visible,.as-act:focus-visible{outline:2px solid var(--brand,#2b54d6);outline-offset:2px}
.as-status{font-size:12px;padding:6px 16px;color:var(--muted,#7c8190);border-bottom:1px solid var(--line,#e6e3dc);display:flex;gap:6px;align-items:center}
.as-status i{width:7px;height:7px;border-radius:50%;background:var(--ok,#11734d);display:inline-block}
.as-status.off i{background:var(--warn,#8a5600)}
.as-log{flex:1;overflow:auto;padding:14px 14px 6px;display:flex;flex-direction:column;gap:10px}
.as-msg{max-width:88%;padding:9px 12px;border-radius:14px;white-space:normal;overflow-wrap:anywhere}
.as-msg.u{align-self:flex-end;background:var(--brand,#2b54d6);color:#fff;border-bottom-right-radius:4px}
.as-msg.a{align-self:flex-start;background:var(--surface-2,#faf9f6);border:1px solid var(--line,#e6e3dc);border-bottom-left-radius:4px}
.as-msg.err{background:var(--bad-soft,#fbe7ea);color:var(--bad,#b0243b);border-color:transparent}
.as-msg p{margin:0 0 6px}.as-msg p:last-child{margin:0}.as-msg ul,.as-msg ol{margin:4px 0 6px;padding-left:18px}.as-msg li{margin:2px 0}
.as-intro{color:var(--ink-2,#454a55);font-size:13px;padding:2px 4px}
.as-chips[hidden]{display:none}.as-chips{display:flex;flex-wrap:wrap;gap:6px;padding:0 14px 8px}
.as-chip{all:unset;cursor:pointer;font-size:12.5px;padding:5px 10px;border-radius:999px;border:1px solid var(--line-2,#d6d2c8);color:var(--ink-2,#454a55);background:var(--surface,#fff)}
.as-chip:hover{border-color:var(--brand,#2b54d6);color:var(--brand,#2b54d6)}
.as-acts{display:flex;flex-wrap:wrap;gap:6px;align-self:flex-start;max-width:92%}
.as-act{all:unset;cursor:pointer;font-size:12.5px;font-weight:600;padding:6px 11px;border-radius:9px;background:var(--brand-soft,#e8edfc);color:var(--brand-ink,#1d3fae)}
.as-act:hover{filter:brightness(.96)}.as-act[disabled]{opacity:.5;pointer-events:none}
.as-in{display:flex;gap:8px;padding:10px 12px 12px;border-top:1px solid var(--line,#e6e3dc);align-items:flex-end}
.as-in textarea{flex:1;resize:none;min-height:40px;max-height:140px;font:inherit;color:var(--ink,#111);background:var(--surface-2,#faf9f6);border:1px solid var(--line,#e6e3dc);border-radius:12px;padding:9px 11px}
.as-in textarea:focus{outline:none;border-color:var(--brand,#2b54d6);box-shadow:0 0 0 3px var(--brand-soft,#e8edfc)}
.as-send{all:unset;cursor:pointer;width:40px;height:40px;border-radius:12px;display:grid;place-items:center;background:var(--brand,#2b54d6);color:#fff;flex:none}
.as-send[disabled]{opacity:.45;pointer-events:none}
.as-dots{display:inline-flex;gap:3px}.as-dots i{width:6px;height:6px;border-radius:50%;background:var(--muted,#7c8190);animation:asd 1s infinite}.as-dots i:nth-child(2){animation-delay:.15s}.as-dots i:nth-child(3){animation-delay:.3s}
@keyframes asd{0%,80%,100%{opacity:.3}40%{opacity:1}}
.as-foot{font-size:11px;color:var(--muted,#7c8190);padding:0 14px 8px}
/* reminders */
.as-bell{all:unset;cursor:pointer;position:relative;width:32px;height:32px;border-radius:9px;display:grid;place-items:center;color:var(--ink,#111);border:1px solid var(--line-2,#d6d2c8)}
.as-bell:hover{background:var(--surface,#fff)}.as-bell svg{width:17px;height:17px}
.as-bell.float{position:fixed;right:80px;bottom:28px;z-index:72;background:var(--surface,#fff);box-shadow:0 6px 18px rgba(0,0,0,.15)}
.as-drawer{position:fixed;top:10px;right:10px;bottom:10px;width:min(420px,calc(100vw - 20px));z-index:87;background:var(--surface,#fff);color:var(--ink,#111);border:1px solid var(--line,#e6e3dc);border-radius:18px;box-shadow:0 30px 80px rgba(0,0,0,.25);display:flex;flex-direction:column;font:14px/1.5 var(--sans,system-ui)}
.as-drawer[hidden]{display:none}
.as-dbody{flex:1;overflow:auto;padding:6px 16px 16px}
.as-grp{font-size:11.5px;font-weight:700;letter-spacing:.06em;text-transform:uppercase;color:var(--muted,#7c8190);margin:14px 0 6px}
.as-rem{border:1px solid var(--line,#e6e3dc);border-radius:12px;padding:10px 12px;background:var(--surface-2,#faf9f6)}
.as-rem+.as-rem{margin-top:8px}
.as-rem.over{border-color:var(--bad,#b0243b)}
.as-rem .t{font-weight:600}.as-rem .m{font-size:12px;color:var(--muted,#7c8190)}
.as-rem .row{display:flex;flex-wrap:wrap;gap:6px;margin-top:8px}
.as-sm{all:unset;cursor:pointer;font-size:12px;font-weight:600;padding:4px 9px;border-radius:8px;border:1px solid var(--line-2,#d6d2c8);color:var(--ink,#111);background:var(--surface,#fff)}
.as-sm.p{background:var(--brand,#2b54d6);color:#fff;border-color:transparent}
.as-sm:focus-visible{outline:2px solid var(--brand,#2b54d6);outline-offset:2px}
.as-form{display:grid;grid-template-columns:1fr 1fr;gap:8px;padding:12px 16px;border-bottom:1px solid var(--line,#e6e3dc)}
.as-form input{font:inherit;font-size:13px;color:var(--ink,#111);background:var(--surface-2,#faf9f6);border:1px solid var(--line,#e6e3dc);border-radius:9px;padding:7px 9px;min-width:0}
.as-form input.wide{grid-column:1/-1}
.as-set{padding:12px 16px;border-top:1px solid var(--line,#e6e3dc);font-size:12.5px;display:flex;flex-direction:column;gap:6px}
.as-set label{display:flex;gap:8px;align-items:center}.as-set input{width:16px;height:16px;flex:none;margin:0;accent-color:var(--brand,#2b54d6)}
.as-toast{position:fixed;right:18px;bottom:84px;z-index:95;max-width:340px;background:var(--ink,#111);color:var(--bg,#fff);padding:11px 14px;border-radius:12px;box-shadow:0 10px 30px rgba(0,0,0,.25);font:500 13.5px/1.4 var(--sans,system-ui);display:flex;gap:10px;align-items:flex-start}
.as-toast button{all:unset;cursor:pointer;font-weight:700;opacity:.8}
@media (prefers-reduced-motion:reduce){.as-fab,.as-dots i{transition:none;animation:none}}
`;
const st=document.createElement('style');st.textContent=css;document.head.append(st);
const el=(tag,props={},...kids)=>{const n=document.createElement(tag);for(const[k,v]of Object.entries(props)){if(k==='class')n.className=v;else if(k==='text')n.textContent=v;else if(k==='html')n.innerHTML=v;else if(k.startsWith('on'))n[k]=v;else if(v!==false&&v!=null)n.setAttribute(k,v===true?'':v)}for(const c of kids.flat())if(c!=null&&c!==false)n.append(c.nodeType?c:document.createTextNode(c));return n};
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'})[c]);
async function api(path,method='GET',body){const r=await fetch('/api/career'+path,{method,headers:{'Content-Type':'application/json'},body:body?JSON.stringify(body):undefined});if(!r.ok){let e={};try{e=await r.json()}catch{}const err=Error(typeof e.detail==='string'?e.detail:'Request failed ('+r.status+')');err.status=r.status;throw err}return r.json()}
/* tiny, safe markdown: escape first, then **bold**, `code`, bullets, numbered lists, paragraphs */
function md(text){const lines=esc(text).split('\n');let out='',list=null;const inline=s=>s.replace(/\*\*(.+?)\*\*/g,'<b>$1</b>').replace(/`([^`]+)`/g,'<code>$1</code>');
  const close=()=>{if(list){out+=`</${list}>`;list=null}};
  for(const raw of lines){const l=raw.trim();let m;
    if(m=l.match(/^[-*•]\s+(.*)/)){if(list!=='ul'){close();out+='<ul>';list='ul'}out+=`<li>${inline(m[1])}</li>`}
    else if(m=l.match(/^\d+[.)]\s+(.*)/)){if(list!=='ol'){close();out+='<ol>';list='ol'}out+=`<li>${inline(m[1])}</li>`}
    else if(!l){close()}
    else{close();out+=`<p>${inline(l.replace(/^#+\s*/,''))}</p>`}}
  close();return out}
const ICON_CHAT='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 12a8 8 0 0 1-11.6 7.1L4 20l1-4.6A8 8 0 1 1 21 12z"/></svg>';
const ICON_BELL='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 8a6 6 0 1 1 12 0c0 7 3 9 3 9H3s3-2 3-9"/><path d="M10.3 21a1.9 1.9 0 0 0 3.4 0"/></svg>';
const ICON_SEND='<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M22 2 11 13"/><path d="M22 2 15 22l-4-9-9-4z"/></svg>';

const CHIPS={help:['How do I tailor a resume for a job?','How do reminders and deadlines work?','What makes a strong resume summary? Look at mine.','How do I add my LinkedIn and GitHub?','Resume vs. academic CV — which do I need?'],
  coach:['What should I focus on this week?','Help me prepare for my next interview','Which career paths fit me beyond what I’m searching?','Review my application progress','How can I close my biggest skill gaps?']};
const INTRO={help:'Ask how anything in CareerOS works, or for resume, cover letter, CV and career advice. Paste a job link to import it, say “tailor a resume for …”, or “remind me to … on Friday”.',
  coach:'Your career coach knows your vault, tracked applications, deadlines and skill gaps. It will ask questions to understand your goals. It never adds facts to your resume — you confirm those yourself.'};

let mode='help',busy=false,ready=null,PROFILE_OK=true;
try{mode=localStorage.getItem('careeros-assistant-mode')||'help'}catch{}
const fab=el('button',{class:'as-fab','aria-label':'Open assistant',title:'Assistant',html:ICON_CHAT});
const log=el('div',{class:'as-log','aria-live':'polite'});
const chips=el('div',{class:'as-chips'});
const ta=el('textarea',{rows:1,placeholder:'Ask anything, paste a job link…','aria-label':'Message'});
const send=el('button',{class:'as-send','aria-label':'Send',html:ICON_SEND});
const status=el('div',{class:'as-status'},el('i'),el('span',{text:'Checking local AI…'}));
const tabs=el('div',{class:'as-tabs',role:'group','aria-label':'Assistant mode'},el('button',{'data-m':'help',text:'Help'}),el('button',{'data-m':'coach',text:'Career coach'}));
const panel=el('section',{class:'as-panel',hidden:true,role:'dialog','aria-label':'CareerOS assistant'},
  el('div',{class:'as-head'},el('b',{text:'Assistant'}),tabs,
    el('button',{class:'as-x',title:'Clear this conversation','aria-label':'Clear conversation',text:'⟲',onclick:clearThread}),
    el('button',{class:'as-x','aria-label':'Close',text:'×',onclick:()=>toggle(false)})),
  status,log,chips,el('div',{class:'as-in'},ta,send),el('div',{class:'as-foot',text:'Runs privately on this computer (Ollama). It can be wrong — check facts before using them.'}));
document.body.append(panel,fab);

function toggle(open){panel.hidden=!(open??panel.hidden);fab.setAttribute('aria-expanded',String(!panel.hidden));if(!panel.hidden){checkStatus();load();setTimeout(()=>ta.focus(),50)}}
fab.onclick=()=>toggle();
addEventListener('keydown',e=>{if(e.key==='Escape'&&!panel.hidden)toggle(false)});
tabs.onclick=e=>{const b=e.target.closest('button');if(!b||busy)return;mode=b.dataset.m;try{localStorage.setItem('careeros-assistant-mode',mode)}catch{}load()};
ta.oninput=()=>{ta.style.height='auto';ta.style.height=Math.min(140,ta.scrollHeight)+'px'};
ta.onkeydown=e=>{if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();submit()}};
send.onclick=()=>submit();

async function checkStatus(){try{const s=await api('/ai/status');ready=s.running&&s.installed;status.className='as-status'+(ready?'':' off');status.lastChild.textContent=ready?`Local AI ready · ${s.model}`:s.help}catch(e){if(e.status===401){PROFILE_OK=false;status.lastChild.textContent='Open a profile to use the assistant.'}}}
function bubble(role,content,cls=''){const b=el('div',{class:`as-msg ${role==='user'?'u':'a'} ${cls}`});if(role==='user')b.textContent=content;else b.innerHTML=md(content);log.append(b);log.scrollTop=log.scrollHeight;return b}
function actions(list){if(!list||!list.length)return;const row=el('div',{class:'as-acts'});for(const a of list)row.append(el('button',{class:'as-act',text:a.label,onclick:e=>runAction(a,e.currentTarget)}));log.append(row);log.scrollTop=log.scrollHeight}
async function load(){for(const b of tabs.children)b.setAttribute('aria-pressed',String(b.dataset.m===mode));log.replaceChildren(el('div',{class:'as-intro',text:INTRO[mode]}));
  chips.replaceChildren(...CHIPS[mode].map(c=>el('button',{class:'as-chip',text:c,onclick:()=>{ta.value=c;submit()}})));
  try{const t=await api('/ai/chat/'+mode);for(const m of t.messages){bubble(m.role,m.content);if(m.role==='assistant'&&m.actions&&m.actions.length)actions(m.actions.filter(a=>a.type!=='info'))}chips.hidden=t.messages.length>0}catch(e){if(e.status===401)PROFILE_OK=false}}
async function clearThread(){if(busy)return;if(!confirm('Clear this conversation?'))return;await api('/ai/chat/'+mode,'DELETE');load()}
function page(){const a=document.querySelector('.step[aria-current="step"]');return a?a.textContent.replace(/^\d+/,'').trim():location.pathname}
async function submit(text){const msg=(text??ta.value).trim();if(!msg||busy)return;ta.value='';ta.oninput();chips.hidden=true;busy=true;send.disabled=true;
  bubble('user',msg);const out=bubble('assistant','');out.innerHTML='<span class="as-dots"><i></i><i></i><i></i></span>';let txt='',acts=[];
  try{const r=await fetch('/api/career/ai/chat',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({mode,message:msg,page:page()})});
    if(!r.ok){let e={};try{e=await r.json()}catch{}throw Error(e.detail||'The assistant is unavailable')}
    const rd=r.body.getReader(),dec=new TextDecoder();let buf='';
    for(;;){const{value,done}=await rd.read();if(done)break;buf+=dec.decode(value,{stream:true});let i;
      while((i=buf.indexOf('\n'))>=0){const line=buf.slice(0,i);buf=buf.slice(i+1);if(!line.trim())continue;const ev=JSON.parse(line);
        if(ev.actions)acts=ev.actions;if(ev.t){txt+=ev.t;out.innerHTML=md(txt);log.scrollTop=log.scrollHeight}
        if(ev.error){out.classList.add('err');out.textContent=ev.error}}}
    if(!txt&&!out.classList.contains('err')){out.classList.add('err');out.textContent='No reply. Is the Ollama app running?'}
    actions(acts.filter(a=>a.type!=='info'));for(const a of acts.filter(a=>a.type==='info'))bubble('assistant',a.message)}
  catch(e){out.classList.add('err');out.textContent=e.message}
  finally{busy=false;send.disabled=false;ta.focus()}}

async function runAction(a,btn){
  if(a.type==='open_draft'){openDraft(a.draft_id);return}
  if(a.type==='open'){openReminders();return}
  btn.disabled=true;const label=btn.textContent;btn.textContent='Working… (the local AI can take a minute)';
  try{const r=await api('/ai/act','POST',a);btn.textContent='✓ '+label;
    let note=r.message||'Done.';const nxt=[];
    if(r.type==='blocked'){note=r.message}
    if(r.type==='job'){note+=` — “${r.job.title}${r.job.employer?' at '+r.job.employer:''}”${r.job.deadline?', deadline '+r.job.deadline:''}.`;nxt.push({type:'tailor',job_id:r.job.id,label:'Tailor a resume & track it'})}
    if(r.type==='source')note+=` (“${r.source.label}”)`;
    if(r.type==='tailored'){note+=` Match score ${Math.round(((r.draft.standards||{}).after||{}).score??r.draft.analysis.score.total)}.`;nxt.push({type:'open_draft',draft_id:r.draft.id,label:'Review the resume'})}
    if(r.reminder)refreshReminders();
    bubble('assistant',note);actions(nxt);window.CareerOS&&CareerOS.refresh&&CareerOS.refresh()}
  catch(e){btn.disabled=false;btn.textContent=label;bubble('assistant',e.message,'err')}}
function openDraft(id){if(window.CareerOS&&CareerOS.openDraft){CareerOS.openDraft(id);return}try{sessionStorage.setItem('careeros-open-draft',id)}catch{}location.href='/career#review'}

/* public hook so pages can open the coach with a question */
window.Assistant={open:(m,q)=>{if(m)mode=m;toggle(true);if(q){setTimeout(()=>submit(q),300)}}};

/* ---------------- reminders ---------------- */
const bell=el('button',{class:'as-bell','aria-label':'Reminders',title:'Reminders',html:ICON_BELL},el('span',{class:'as-badge',hidden:true}));
const slot=document.getElementById('reminderSlot');if(slot)slot.append(bell);else{bell.classList.add('float');document.body.append(bell)}
const fT=el('input',{class:'wide',placeholder:'New reminder, e.g. Email recruiter','aria-label':'Reminder'}),fD=el('input',{type:'date','aria-label':'Date'}),fH=el('input',{type:'time','aria-label':'Time (optional)'});
const dbody=el('div',{class:'as-dbody'});
const wk=el('input',{type:'checkbox'}),nt=el('input',{type:'checkbox'});let showDone=false;
const drawer=el('aside',{class:'as-drawer',hidden:true,role:'dialog','aria-label':'Reminders'},
  el('div',{class:'as-head'},el('b',{text:'Reminders'}),el('span',{style:'margin-left:auto'}),
    el('a',{class:'as-sm',href:'/api/career/reminders.ics',title:'Import into Apple Calendar or any calendar app',text:'Add to Calendar'}),
    el('button',{class:'as-x','aria-label':'Close',text:'×',onclick:()=>drawer.hidden=true})),
  el('form',{class:'as-form',onsubmit:async e=>{e.preventDefault();if(!fT.value.trim()||!fD.value)return toast('Add a title and a date');
      try{await api('/reminders','POST',{title:fT.value.trim(),due:fD.value+(fH.value?'T'+fH.value:'')});fT.value='';fH.value='';renderReminders()}catch(err){toast(err.message)}}},
    fT,fD,fH,el('button',{class:'as-sm p',type:'submit',style:'grid-column:1/-1;text-align:center',text:'Add reminder'})),
  dbody,
  el('div',{class:'as-set'},el('label',{},wk,'Weekly check-in reminder (Mondays)'),el('label',{},nt,'Desktop notifications while CareerOS is running'),
    el('button',{class:'as-sm',style:'align-self:flex-start',text:'Show completed',onclick:e=>{showDone=!showDone;e.target.textContent=showDone?'Hide completed':'Show completed';renderReminders()}}),
    el('span',{style:'color:var(--muted,#7c8190)',text:'Deadlines, follow-ups, interviews and offer replies are reminded automatically from your tracker. “Add to Calendar” keeps alerts working when CareerOS is closed.'})));
document.body.append(drawer);
const saveSet=()=>api('/reminders/settings','PUT',{weekly_checkin:wk.checked,notify:nt.checked}).then(renderReminders).catch(e=>toast(e.message));
wk.onchange=saveSet;nt.onchange=saveSet;
function openReminders(){drawer.hidden=false;renderReminders()}
bell.onclick=()=>drawer.hidden?openReminders():drawer.hidden=true;
const CAT={deadline:'Deadline',follow_up:'Follow-up',interview:'Interview',assessment:'Assessment',offer:'Offer',next_step:'Next step',profile:'Vault',resume:'Resume',jobs:'Jobs',coach:'Coach',custom:'Personal'};
function when(due){const d=new Date(due.length<=10?due+'T09:00':due),t=new Date();t.setHours(0,0,0,0);const days=Math.round((new Date(d.getFullYear(),d.getMonth(),d.getDate())-t)/864e5);
  const ds=d.toLocaleDateString(undefined,{weekday:'short',month:'short',day:'numeric'})+(due.length>10?' · '+d.toLocaleTimeString(undefined,{hour:'numeric',minute:'2-digit'}):'');
  return days<0?`${ds} · ${-days} day${days===-1?'':'s'} overdue`:days===0?`Today${due.length>10?' · '+d.toLocaleTimeString(undefined,{hour:'numeric',minute:'2-digit'}):''}`:days===1?`Tomorrow · ${ds}`:`${ds} · in ${days} days`}
async function renderReminders(){let data;try{data=await api('/reminders'+(showDone?'?include_done=true':''))}catch(e){if(e.status===401){bell.hidden=true;return}dbody.replaceChildren(el('p',{text:e.message}));return}
  bell.hidden=false;wk.checked=data.settings.weekly_checkin!==false;nt.checked=data.settings.notify!==false;setBadge(data.due);
  const loc=d=>`${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`,today=loc(new Date()),wk7=loc(new Date(Date.now()+7*864e5));
  const groups=[['Overdue',r=>!r.done&&r.overdue],['Today',r=>!r.done&&!r.overdue&&r.due.slice(0,10)<=today],['Next 7 days',r=>!r.done&&r.due.slice(0,10)>today&&r.due.slice(0,10)<=wk7],['Later',r=>!r.done&&r.due.slice(0,10)>wk7],['Completed',r=>r.done]];
  dbody.replaceChildren();if(!data.reminders.length){dbody.append(el('p',{style:'color:var(--muted,#7c8190);margin-top:14px',text:'Nothing coming up. Add dates to your tracked applications and reminders appear here automatically.'}));return}
  for(const[name,f]of groups){const list=data.reminders.filter(f);if(!list.length)continue;dbody.append(el('div',{class:'as-grp',text:`${name} · ${list.length}`}));
    for(const r of list)dbody.append(el('div',{class:'as-rem'+(r.overdue?' over':'')},el('div',{class:'t',text:r.title}),el('div',{class:'m',text:`${CAT[r.category]||r.category} · ${when(r.due)}${r.snoozed_until&&new Date(r.snoozed_until)>new Date()?' · snoozed':''}`}),
      r.detail?el('div',{class:'m',style:'color:var(--ink-2,#454a55)',text:r.detail}):null,
      el('div',{class:'row'},r.done?el('button',{class:'as-sm',text:'Reopen',onclick:()=>edit(r,{done:false})}):el('button',{class:'as-sm p',text:'Done',onclick:()=>edit(r,{done:true})}),
        r.done?null:el('button',{class:'as-sm',text:'Snooze 1 day',onclick:()=>edit(r,{snooze_days:1})}),
        r.done?null:el('button',{class:'as-sm',text:'Snooze 1 week',onclick:()=>edit(r,{snooze_days:7})}),
        r.app_id?el('button',{class:'as-sm',text:'Open in tracker',onclick:()=>{drawer.hidden=true;if(window.CareerOS&&CareerOS.go){CareerOS.go('track');setTimeout(()=>CareerOS.focusApp&&CareerOS.focusApp(r.app_id),200)}else location.href='/career#track'}}):null,
        r.category==='interview'&&!r.done?el('button',{class:'as-sm',text:'Prep with coach',onclick:()=>{drawer.hidden=true;Assistant.open('coach',`Help me prepare for this: ${r.title}`)}}):null,
        r.category==='coach'&&!r.done?el('button',{class:'as-sm',text:'Start check-in',onclick:()=>{drawer.hidden=true;Assistant.open('coach','What should I focus on this week?')}}):null,
        !r.auto?el('button',{class:'as-sm',text:'Delete',onclick:async()=>{await api('/reminders/'+r.id,'DELETE');renderReminders()}}):null)))}}
async function edit(r,body){try{await api('/reminders/'+r.id,'PATCH',body);renderReminders()}catch(e){toast(e.message)}}
function setBadge(n){const b=bell.querySelector('.as-badge');b.hidden=!n;b.textContent=n>9?'9+':n}
let seen=new Set();try{seen=new Set(JSON.parse(sessionStorage.getItem('careeros-rem-seen')||'[]'))}catch{}
async function refreshReminders(){try{const d=await api('/reminders');bell.hidden=false;setBadge(d.due);
    const fresh=d.reminders.filter(r=>r.is_due&&!seen.has(r.id+r.due));
    for(const r of fresh.slice(0,2))toast('⏰ '+r.title,true);
    for(const r of fresh)seen.add(r.id+r.due);try{sessionStorage.setItem('careeros-rem-seen',JSON.stringify([...seen]))}catch{}
    if(!drawer.hidden)renderReminders()}catch(e){if(e.status===401)bell.hidden=true}}
function toast(msg,withOpen){const t=el('div',{class:'as-toast',role:'status'},el('span',{text:msg}),withOpen?el('button',{text:'View',onclick:()=>{t.remove();openReminders()}}):null,el('button',{'aria-label':'Dismiss',text:'×',onclick:()=>t.remove()}));
  for(const o of document.querySelectorAll('.as-toast'))o.style.bottom=(parseInt(getComputedStyle(o).bottom)+56)+'px';document.body.append(t);setTimeout(()=>t.remove(),9000)}
window.Assistant.reminders={open:openReminders,refresh:refreshReminders};
const start=()=>{refreshReminders();setInterval(refreshReminders,60000)};
(window.Profiles&&Profiles.ready?Profiles.ready.then(me=>{if(me)start();else{bell.hidden=true}}):Promise.resolve(start()));
})();
