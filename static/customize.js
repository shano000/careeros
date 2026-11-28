/* CareerOS personalization: themes, backgrounds, drag-to-arrange layout,
   profile personalization and the music dock. Shared by ResumeIQ, CareerOS
   and UniStudio. Preferences are saved to the active profile on this machine. */
(function(){
const PAGE=location.pathname.replace(/\/$/,'')||'/';
const SCENES={
  paper:{label:'Paper',accent:'#2b54d6',light:null,dark:null},
  slate:{label:'Slate',accent:'#0e8a8f',light:['#eef1f5','#ffffff','#f6f8fb','#dde3ea','#cbd3dd'],dark:['#0f141a','#161c24','#1b222c','#263040','#334052']},
  midnight:{label:'Midnight',accent:'#5b6cff',light:['#eceffa','#ffffff','#f5f7fd','#dce1f2','#c7cfea'],dark:['#0a0e1d','#111731','#161e3d','#222c52','#2e3a68']},
  forest:{label:'Forest',accent:'#0f8a5f',light:['#eef3ee','#ffffff','#f6faf6','#dbe6dc','#c6d6c8'],dark:['#0d1411','#131c18','#18231e','#23322b','#30433a']},
  dusk:{label:'Dusk',accent:'#8a4fd8',light:['#f3eff7','#ffffff','#faf7fc','#e6dfee','#d5cae2'],dark:['#14101b','#1c1726','#221c2e','#30283f','#3e3452']},
  sand:{label:'Sand',accent:'#c0661a',light:['#f6f0e6','#fffdf8','#fbf6ee','#e9dfcd','#dacdb5'],dark:['#17140f','#1f1b15','#25201a','#352e24','#463d30']},
};
const ACCENTS=['#2b54d6','#5b6cff','#8a4fd8','#d23c6e','#e0533d','#c0661a','#0f8a5f','#0e8a8f','#3d4452'];
const mix=(c,p)=>`color-mix(in srgb,${c} ${p}%,transparent)`;
const GRAIN=`url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='220' height='220'%3E%3Cfilter id='n'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='.85' numOctaves='3' stitchTiles='stitch'/%3E%3CfeColorMatrix values='0 0 0 0 .5 0 0 0 0 .5 0 0 0 0 .5 0 0 0 .09 0'/%3E%3C/filter%3E%3Crect width='100%25' height='100%25' filter='url(%23n)'/%3E%3C/svg%3E")`;
const PRESETS={
  aurora:{label:'Aurora',css:a=>`radial-gradient(55% 50% at 12% 8%,${mix(a,55)} 0,transparent 70%),radial-gradient(45% 45% at 88% 12%,${mix('#b06cff',45)} 0,transparent 70%),radial-gradient(60% 55% at 72% 96%,${mix('#14b8a6',40)} 0,transparent 70%),var(--bg)`},
  sunrise:{label:'Sunrise',css:()=>`radial-gradient(60% 55% at 10% 0%,${mix('#ff8a5b',55)} 0,transparent 70%),radial-gradient(50% 50% at 90% 10%,${mix('#ffcf70',50)} 0,transparent 70%),radial-gradient(60% 60% at 60% 100%,${mix('#ff5d8f',40)} 0,transparent 70%),var(--bg)`},
  ocean:{label:'Ocean',css:()=>`radial-gradient(60% 55% at 0% 10%,${mix('#2563eb',50)} 0,transparent 70%),radial-gradient(55% 50% at 100% 30%,${mix('#06b6d4',45)} 0,transparent 70%),radial-gradient(70% 60% at 40% 110%,${mix('#1e3a8a',50)} 0,transparent 70%),var(--bg)`},
  meadow:{label:'Meadow',css:()=>`radial-gradient(60% 55% at 8% 5%,${mix('#22c55e',42)} 0,transparent 70%),radial-gradient(55% 50% at 95% 20%,${mix('#a3e635',38)} 0,transparent 70%),radial-gradient(70% 60% at 50% 105%,${mix('#0f766e',45)} 0,transparent 70%),var(--bg)`},
  nebula:{label:'Nebula',css:()=>`radial-gradient(55% 50% at 15% 15%,${mix('#7c3aed',55)} 0,transparent 70%),radial-gradient(50% 50% at 85% 25%,${mix('#db2777',45)} 0,transparent 70%),radial-gradient(70% 60% at 50% 100%,${mix('#1e1b4b',70)} 0,transparent 75%),var(--bg)`},
  grain:{label:'Grain',css:a=>`${GRAIN},radial-gradient(70% 60% at 85% 0%,${mix(a,22)} 0,transparent 70%),radial-gradient(60% 60% at 0% 100%,${mix(a,14)} 0,transparent 70%),var(--bg)`},
};
const DEF={mode:'system',scene:'paper',accent:'#2b54d6',corners:'soft',headings:'serif',width:'comfortable',density:'cozy',bg:{kind:'none',preset:'aurora',dim:35,blur:0,glass:82},layout:{},music:{links:[],dock:'closed',last:null}};
let P=JSON.parse(JSON.stringify(DEF)),BG=null,ME=null;
const ls={get(k){try{return JSON.parse(localStorage.getItem(k))}catch{return null}},set(k,v){try{localStorage.setItem(k,JSON.stringify(v))}catch{}}};
const el=(t,p={},...k)=>{const n=document.createElement(t);for(const[a,v]of Object.entries(p)){if(a==='class')n.className=v;else if(a==='text')n.textContent=v;else if(a==='style')n.style.cssText=v;else if(a.startsWith('on'))n[a]=v;else if(v!=null&&v!==false)n.setAttribute(a,v===true?'':v)}for(const c of k.flat())if(c!=null&&c!==false)n.append(c.nodeType?c:document.createTextNode(c));return n};
const merge=(a,b)=>{const o={...a};for(const[k,v]of Object.entries(b||{}))o[k]=(v&&typeof v==='object'&&!Array.isArray(v)&&k!=='layout'&&a[k]&&typeof a[k]==='object')?merge(a[k],v):v;return o};

/* ---------------- styles ---------------- */
const base=el('style',{id:'cz-base'});base.textContent=`
#theme{display:none!important}
.cz-btn{all:unset;cursor:pointer;width:32px;height:32px;border-radius:10px;display:grid;place-items:center;color:var(--ink-2);border:1px solid var(--line);background:var(--surface);flex:none}
.cz-btn:hover{color:var(--ink);border-color:var(--line-2)}
.cz-btn svg{width:17px;height:17px}
.cz-drawer{position:fixed;top:10px;right:10px;bottom:10px;width:min(410px,calc(100vw - 20px));z-index:85;background:color-mix(in srgb,var(--surface) 94%,transparent);backdrop-filter:blur(22px) saturate(1.3);-webkit-backdrop-filter:blur(22px) saturate(1.3);border:1px solid var(--line);border-radius:20px;box-shadow:0 30px 80px rgba(0,0,0,.25);display:flex;flex-direction:column;transform:translateX(calc(100% + 24px));transition:transform .28s cubic-bezier(.2,.8,.2,1);color:var(--ink)}
.cz-drawer.open{transform:none}
.cz-dh{display:flex;align-items:center;gap:10px;padding:18px 18px 10px}
.cz-dh h2{flex:1;font:600 21px/1.2 var(--display);margin:0}
.cz-tabs{display:flex;gap:4px;padding:4px;margin:0 18px;border-radius:12px;background:var(--surface-2);border:1px solid var(--line)}
.cz-tab{all:unset;cursor:pointer;flex:1;text-align:center;padding:7px 4px;border-radius:9px;font-size:12.5px;font-weight:600;color:var(--muted)}
.cz-tab[aria-selected="true"]{background:var(--surface);color:var(--ink);box-shadow:0 1px 3px rgba(0,0,0,.08)}
.cz-body{flex:1;overflow:auto;padding:16px 18px 18px}
.cz-sec{margin-bottom:20px}
.cz-sec>h4{margin:0 0 8px;font-size:11.5px;letter-spacing:.06em;text-transform:uppercase;color:var(--muted);font-weight:600}
.cz-seg{display:flex;gap:4px;padding:3px;border-radius:11px;background:var(--surface-2);border:1px solid var(--line)}
.cz-seg button{all:unset;cursor:pointer;flex:1;text-align:center;padding:7px 6px;border-radius:8px;font-size:12.5px;font-weight:600;color:var(--ink-2)}
.cz-seg button[aria-pressed="true"]{background:var(--ink);color:var(--bg)}
.cz-tiles{display:grid;grid-template-columns:repeat(3,1fr);gap:8px}
.cz-tile{all:unset;cursor:pointer;display:flex;flex-direction:column;gap:6px;font-size:12px;font-weight:600;color:var(--ink-2);text-align:center}
.cz-sw{height:64px;border-radius:12px;border:1px solid var(--line);position:relative;overflow:hidden;background-size:cover;background-position:center}
.cz-tile[aria-pressed="true"] .cz-sw{outline:2px solid var(--brand);outline-offset:2px}
.cz-sw i{position:absolute;left:10px;right:22px;bottom:10px;height:22px;border-radius:7px}
.cz-sw b{position:absolute;right:9px;top:9px;width:12px;height:12px;border-radius:50%}
.cz-dots{display:flex;flex-wrap:wrap;gap:8px;align-items:center}
.cz-dot{all:unset;cursor:pointer;width:28px;height:28px;border-radius:50%;box-shadow:inset 0 0 0 1px rgba(0,0,0,.12)}
.cz-dot[aria-pressed="true"]{box-shadow:0 0 0 2px var(--surface),0 0 0 4px currentColor}
.cz-color{width:28px;height:28px;border:0;padding:0;border-radius:50%;overflow:hidden;cursor:pointer;background:conic-gradient(red,yellow,lime,cyan,blue,magenta,red)}
.cz-color::-webkit-color-swatch-wrapper{padding:0}.cz-color::-webkit-color-swatch{border:0;border-radius:50%;opacity:0}
.cz-range{display:grid;grid-template-columns:70px 1fr 38px;gap:10px;align-items:center;font-size:12.5px;color:var(--ink-2);margin-top:8px}
.cz-range input{accent-color:var(--brand)}
.cz-note{font-size:12px;color:var(--muted);margin-top:8px}
.cz-act{all:unset;cursor:pointer;display:inline-flex;align-items:center;gap:6px;padding:8px 14px;border-radius:10px;font-weight:600;font-size:13px;background:var(--ink);color:var(--bg)}
.cz-act.ghost{background:transparent;color:var(--ink);border:1px solid var(--line)}
.cz-act.big{display:flex;justify-content:center;padding:12px}
.cz-f{display:block;font-size:12.5px;font-weight:500;color:var(--ink-2);margin-top:10px}
.cz-f input,.cz-f textarea{display:block;width:100%;box-sizing:border-box;margin-top:4px;font:inherit;font-size:14px;padding:9px 11px;border-radius:10px;border:1px solid var(--line);background:var(--surface-2);color:var(--ink)}
.cz-me{display:flex;gap:16px;align-items:center;padding:16px;border-radius:16px;background:linear-gradient(135deg,color-mix(in srgb,var(--pc) 22%,var(--surface)),var(--surface-2));border:1px solid var(--line)}
.cz-ava{width:76px;height:76px;border-radius:50%;display:grid;place-items:center;font:700 26px var(--sans);color:#fff;background-size:cover;background-position:center;flex:none;box-shadow:0 0 0 3px var(--surface),0 8px 24px rgba(0,0,0,.18)}
.cz-drop{border:1.5px dashed var(--line-2);border-radius:12px;padding:14px;text-align:center;font-size:12.5px;color:var(--muted);cursor:pointer}
.cz-drop.over{border-color:var(--brand);background:var(--brand-soft)}
/* arrange */
.cz-arrange .cz-item{position:relative;cursor:grab;outline:2px dashed color-mix(in srgb,var(--brand) 55%,transparent);outline-offset:4px;transition:transform .18s,box-shadow .18s}
.cz-arrange .cz-item:hover{transform:translateY(-2px);box-shadow:0 14px 34px rgba(0,0,0,.14)}
.cz-arrange .cz-item>*{pointer-events:none;user-select:none}
.cz-arrange .cz-item::before{content:"⠿  drag";position:absolute;top:-12px;left:50%;transform:translateX(-50%);z-index:3;background:var(--brand);color:#fff;font:600 11px var(--sans);padding:2px 10px;border-radius:999px;letter-spacing:.02em}
.cz-arrange .cz-col{min-height:90px;border-radius:calc(var(--radius) + 6px);transition:background .15s}
.cz-col.cz-over{background:color-mix(in srgb,var(--brand) 8%,transparent)}
.cz-dragging{opacity:.4}
.cz-bar{position:fixed;top:72px;left:50%;transform:translateX(-50%);z-index:60;display:flex;align-items:center;gap:10px;padding:8px 8px 8px 16px;border-radius:14px;background:var(--ink);color:var(--bg);font-size:13px;box-shadow:0 12px 34px rgba(0,0,0,.25);max-width:calc(100vw - 32px)}
.cz-bar button{all:unset;cursor:pointer;padding:6px 12px;border-radius:9px;font-weight:600;font-size:12.5px;background:color-mix(in srgb,var(--bg) 16%,transparent)}
.cz-bar button.p{background:var(--bg);color:var(--ink)}
/* music dock */
.cz-mfab{all:unset;position:fixed;left:18px;bottom:18px;z-index:70;cursor:pointer;width:46px;height:46px;border-radius:50%;display:grid;place-items:center;background:var(--ink);color:var(--bg);box-shadow:0 10px 28px rgba(0,0,0,.25);transition:transform .15s}
.cz-mfab:hover{transform:scale(1.06)}
.cz-eq{display:flex;gap:2px;align-items:flex-end;height:16px}
.cz-eq i{width:3px;background:currentColor;border-radius:2px;height:5px}
.cz-mfab.on .cz-eq i{animation:czq 1s ease-in-out infinite}
.cz-mfab.on .cz-eq i:nth-child(2){animation-delay:-.4s}.cz-mfab.on .cz-eq i:nth-child(3){animation-delay:-.7s}.cz-mfab.on .cz-eq i:nth-child(4){animation-delay:-.2s}
@keyframes czq{0%,100%{height:4px}50%{height:16px}}
.cz-music{position:fixed;left:18px;bottom:74px;z-index:70;width:min(360px,calc(100vw - 36px));max-height:min(620px,calc(100vh - 100px));overflow:auto;background:color-mix(in srgb,var(--surface) 94%,transparent);backdrop-filter:blur(22px) saturate(1.3);-webkit-backdrop-filter:blur(22px) saturate(1.3);border:1px solid var(--line);border-radius:18px;box-shadow:0 24px 60px rgba(0,0,0,.25);padding:16px;color:var(--ink);transform-origin:bottom left;transition:transform .2s,opacity .2s}
.cz-music[hidden]{display:block!important;transform:scale(.92);opacity:0;pointer-events:none}
.cz-music h3{margin:0;font:600 18px var(--display)}
.cz-np{display:flex;gap:12px;align-items:center;padding:10px;border-radius:14px;border:1px solid var(--line);background:var(--surface-2);margin-top:8px}
.cz-art{width:48px;height:48px;border-radius:10px;flex:none;background:linear-gradient(135deg,var(--brand),color-mix(in srgb,var(--brand) 40%,#ff5d8f));background-size:cover;display:grid;place-items:center;color:#fff;font-weight:700}
.cz-np .t{flex:1;min-width:0;font-size:12.5px}
.cz-np .t b{display:block;font-size:13px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.cz-np .t span{color:var(--muted);display:block;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.cz-ctl{display:flex;gap:2px}
.cz-ctl button{all:unset;cursor:pointer;width:30px;height:30px;border-radius:50%;display:grid;place-items:center;font-size:13px;color:var(--ink)}
.cz-ctl button:hover{background:var(--line)}
.cz-pl{display:flex;align-items:center;gap:10px;padding:8px 6px;border-radius:10px}
.cz-pl:hover{background:var(--surface-2)}
.cz-pl .t{flex:1;min-width:0;font-size:13px;font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.cz-chip{font-size:10.5px;font-weight:700;padding:2px 7px;border-radius:999px;background:var(--brand-soft);color:var(--brand-ink)}
.cz-x{all:unset;cursor:pointer;color:var(--muted);padding:2px 6px;border-radius:6px}.cz-x:hover{color:var(--ink);background:var(--line)}
.cz-add{display:flex;gap:6px;margin-top:8px}
.cz-add input{flex:1;min-width:0;font:inherit;font-size:13px;padding:8px 10px;border-radius:10px;border:1px solid var(--line);background:var(--surface-2);color:var(--ink)}
@media (prefers-reduced-motion:reduce){.cz-drawer,.cz-music,.cz-arrange .cz-item{transition:none}.cz-mfab.on .cz-eq i{animation:none;height:10px}}
`;
document.head.append(base);
const theme=el('style',{id:'cz-theme'});document.head.append(theme);
const bgLayer=el('div',{id:'cz-bg','aria-hidden':'true'}),dimLayer=el('div',{id:'cz-dim','aria-hidden':'true'});

/* ---------------- apply ---------------- */
function apply(){
  const s=SCENES[P.scene]||SCENES.paper,v=o=>o?`--bg:${o[0]};--surface:${o[1]};--surface-2:${o[2]};--line:${o[3]};--line-2:${o[4]};`:'';
  const lb='--brand:var(--accent);--brand-ink:color-mix(in srgb,var(--accent) 72%,#000);--brand-soft:color-mix(in srgb,var(--accent) 12%,var(--surface));';
  const db='--brand:color-mix(in srgb,var(--accent) 62%,#fff);--brand-ink:color-mix(in srgb,var(--accent) 40%,#fff);--brand-soft:color-mix(in srgb,var(--accent) 22%,var(--surface));';
  const R={sharp:'6px',soft:'14px',round:'22px'}[P.corners]||'14px';
  const F={serif:'"Fraunces",Georgia,serif',sans:'"Inter",-apple-system,system-ui,sans-serif',rounded:'ui-rounded,"SF Pro Rounded","Nunito","Inter",system-ui,sans-serif'}[P.headings];
  const W={comfortable:'1240px',wide:'1480px',full:'100%'}[P.width]||'1240px';
  let t=`:root:root:root{--accent:${P.accent};${v(s.light)}${lb}--radius:${R};--display:${F};--cz-w:${W}}
@media (prefers-color-scheme:dark){:root:root:root:not([data-theme="light"]){${v(s.dark)}${db}}}
:root:root:root[data-theme="dark"]{${v(s.dark)}${db}}
main,.top-in{max-width:var(--cz-w)!important}
.btn.primary,.btn.brand{background:var(--brand)}
`;
  if(P.headings!=='serif')t+=`h2{letter-spacing:-.02em;font-weight:700}`;
  if(P.density==='compact')t+=`.card{padding:14px!important}.card+.card,.cols>div>.card+.card{margin-top:10px!important}.cols{gap:14px!important}main{padding-top:18px!important}.stack>*+*{margin-top:9px}`;
  const b=P.bg||DEF.bg;let img=null;
  if(b.kind==='preset'&&PRESETS[b.preset])img=PRESETS[b.preset].css(P.accent);
  else if(b.kind==='image'&&BG)img=`url("${BG}") center/cover no-repeat, var(--bg)`;
  if(img){
    if(!bgLayer.isConnected)document.body.prepend(bgLayer,dimLayer);
    bgLayer.style.cssText=`position:fixed;inset:${b.blur?-40:0}px;z-index:-1;pointer-events:none;background:${img};background-size:${b.kind==='image'?'cover':'auto'};filter:${b.blur?`blur(${b.blur}px)`:'none'}`;
    if(b.kind==='preset'&&b.preset==='grain')bgLayer.style.backgroundSize='220px 220px,auto,auto,auto';
    dimLayer.style.cssText=`position:fixed;inset:0;z-index:-1;pointer-events:none;background:color-mix(in srgb,var(--bg) ${b.dim}%,transparent)`;
    const g=b.glass;
    t+=`html{background:var(--bg)}body{background:transparent!important}
.card,.pf-box{background:color-mix(in srgb,var(--surface) ${g}%,transparent)!important;backdrop-filter:blur(18px) saturate(1.25);-webkit-backdrop-filter:blur(18px) saturate(1.25)}
.top{background:color-mix(in srgb,var(--bg) ${Math.max(35,g-30)}%,transparent)!important}`;
  }else{bgLayer.remove();dimLayer.remove()}
  theme.textContent=t;
  const r=document.documentElement;if(P.mode==='system'){delete r.dataset.theme;try{localStorage.removeItem('careeros-theme')}catch{}}else{r.dataset.theme=P.mode;try{localStorage.setItem('careeros-theme',P.mode)}catch{}}
}
/* instant apply from this browser's cache to avoid a flash */
const lastPid=ls.get('cz:last');if(lastPid){const c=ls.get('cz:'+lastPid);if(c){P=merge(DEF,c.prefs);BG=c.bg;apply()}}

let saveT;
function save(){apply();if(ME)ls.set('cz:'+ME.id,{prefs:P,bg:BG});clearTimeout(saveT);saveT=setTimeout(async()=>{try{await fetch('/api/appearance',{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({prefs:P})})}catch{}},400)}
const set=(k,v)=>{P[k]=v;save();render()};
const setBg=o=>{P.bg={...P.bg,...o};save();render()};

/* ---------------- drawer ---------------- */
const ICON_PAL='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3a9 9 0 1 0 0 18c1.1 0 1.6-.8 1.6-1.6 0-.5-.2-.9-.5-1.2-.3-.3-.5-.7-.5-1.2 0-.9.7-1.6 1.6-1.6H16a5 5 0 0 0 5-5c0-4-4-7.4-9-7.4z"/><circle cx="7.5" cy="11" r="1.2"/><circle cx="10.5" cy="7.2" r="1.2"/><circle cx="15" cy="7.5" r="1.2"/></svg>';
const drawer=el('aside',{class:'cz-drawer',role:'dialog','aria-label':'Make it yours','aria-hidden':'true'});
let TAB='look';
function seg(opts,val,fn){return el('div',{class:'cz-seg'},opts.map(([k,l])=>el('button',{'aria-pressed':String(val===k),onclick:()=>fn(k)},l)))}
function sec(title,...kids){return el('div',{class:'cz-sec'},el('h4',{text:title}),...kids)}
function range(label,val,min,max,fn,unit=''){const out=el('span',{text:val+unit});const r=el('input',{type:'range',min,max,value:val});r.oninput=()=>{out.textContent=r.value+unit;fn(+r.value,false)};r.onchange=()=>fn(+r.value,true);return el('label',{class:'cz-range'},label,r,out)}
const dark=()=>document.documentElement.dataset.theme?document.documentElement.dataset.theme==='dark':matchMedia('(prefers-color-scheme:dark)').matches;
function initials(n){return(n||'?').split(/\s+/).filter(w=>/^[A-Za-z]/.test(w)).slice(0,2).map(w=>w[0].toUpperCase()).join('')||'?'}
function look(){
  const d=dark();
  return[sec('Mode',seg([['system','Auto'],['light','Light'],['dark','Dark']],P.mode,k=>set('mode',k))),
  sec('Scene',el('div',{class:'cz-tiles'},Object.entries(SCENES).map(([k,s])=>{const pal=(d?s.dark:s.light)||(d?['#121317','#1a1c21','#1f2127','#2b2e35']:['#f5f4f0','#ffffff','#faf9f6','#e6e3dc']);
    return el('button',{class:'cz-tile','aria-pressed':String(P.scene===k),onclick:()=>{P.scene=k;P.accent=s.accent;save();render()}},el('span',{class:'cz-sw',style:`background:${pal[0]}`},el('i',{style:`background:${pal[1]};border:1px solid ${pal[3]}`}),el('b',{style:`background:${s.accent}`})),s.label)}))),
  sec('Accent color',el('div',{class:'cz-dots'},ACCENTS.map(c=>el('button',{class:'cz-dot',style:`background:${c};color:${c}`,'aria-label':'Accent '+c,'aria-pressed':String(P.accent.toLowerCase()===c),onclick:()=>set('accent',c)})),
    (()=>{const i=el('input',{type:'color',class:'cz-color',value:P.accent,title:'Pick any color'});i.oninput=()=>{P.accent=i.value;apply()};i.onchange=()=>set('accent',i.value);return i})()),
    ME&&ME.color?el('button',{class:'cz-act ghost',style:'margin-top:10px',onclick:()=>set('accent',ME.color)},el('span',{class:'cz-dot',style:`width:14px;height:14px;background:${ME.color}`}),'Use my profile color'):null),
  sec('Corners',seg([['sharp','Crisp'],['soft','Soft'],['round','Round']],P.corners,k=>set('corners',k))),
  sec('Headings',seg([['serif','Serif'],['sans','Sans'],['rounded','Rounded']],P.headings,k=>set('headings',k)),el('div',{class:'cz-note',text:'Rounded uses the system’s rounded font where available (it looks best in the desktop app).'}))]}
function bgTab(){
  const b=P.bg,tile=(key,label,css,on)=>el('button',{class:'cz-tile','aria-pressed':String(on),onclick:key},el('span',{class:'cz-sw',style:css}),label);
  const file=el('input',{type:'file',accept:'image/*',hidden:true});file.onchange=()=>file.files[0]&&upload(file.files[0]);
  const drop=el('div',{class:'cz-drop',onclick:()=>file.click()},BG?'Replace photo — drop an image here or click':'Use your own photo — drop an image here or click',file);
  drop.ondragover=e=>{e.preventDefault();drop.classList.add('over')};drop.ondragleave=()=>drop.classList.remove('over');drop.ondrop=e=>{e.preventDefault();drop.classList.remove('over');const f=e.dataTransfer.files[0];if(f)upload(f)};
  async function upload(f){drop.textContent='Uploading…';const fd=new FormData();fd.append('file',f);const r=await fetch('/api/appearance/background',{method:'POST',body:fd});const d=await r.json();if(!r.ok){drop.textContent=d.detail||'Upload failed';return}BG=d.background;setBg({kind:'image',dim:35})}
  return[sec('Background',el('div',{class:'cz-tiles'},
      tile(()=>setBg({kind:'none'}),'None','background:var(--bg)',b.kind==='none'),
      ...Object.entries(PRESETS).map(([k,p])=>tile(()=>setBg({kind:'preset',preset:k,dim:Math.min(b.dim,15)}),p.label,`background:${p.css(P.accent)};${k==='grain'?'background-size:120px 120px,auto,auto,auto':''}`,b.kind==='preset'&&b.preset===k)),
      BG?tile(()=>setBg({kind:'image',dim:Math.max(b.dim,30)}),'Your photo',`background:url("${BG}") center/cover`,b.kind==='image'):null),
    el('div',{style:'margin-top:10px'},drop),
    BG?el('button',{class:'cz-act ghost',style:'margin-top:8px',onclick:async()=>{await fetch('/api/appearance/background',{method:'DELETE'});BG=null;if(P.bg.kind==='image')P.bg.kind='none';save();render()}},'Remove photo'):null,
    el('div',{class:'cz-note',text:'Photos stay on this computer. Location and camera details are removed when it’s saved.'})),
   b.kind!=='none'?sec('Fine-tune',
     range('Soften',b.dim,0,85,(v,f)=>{P.bg.dim=v;f?save():apply()},'%'),
     range('Blur',b.blur,0,24,(v,f)=>{P.bg.blur=v;f?save():apply()},'px'),
     range('Glass',b.glass,50,100,(v,f)=>{P.bg.glass=v;f?save():apply()},'%'),
     el('div',{class:'cz-note',text:'Soften fades the background toward the page color. Glass sets how see-through the boxes are.'})):null]}
function layoutTab(){
  const n=Object.keys(P.layout[PAGE]||{}).length;
  return[sec('Arrange boxes',el('p',{class:'cz-note',style:'margin:0 0 10px',text:'Drag the boxes on this page into the order and column you like. Each page remembers its own arrangement.'}),
      el('button',{class:'cz-act big',onclick:()=>{close();arrange(true)}},'⠿  Rearrange this page'),
      n?el('button',{class:'cz-act ghost',style:'margin-top:8px',onclick:()=>{delete P.layout[PAGE];save();location.reload()}},'Reset this page'):null,
      Object.keys(P.layout).length?el('button',{class:'cz-act ghost',style:'margin:8px 0 0 6px',onclick:()=>{P.layout={};save();location.reload()}},'Reset all pages'):null),
   sec('Page width',seg([['comfortable','Comfortable'],['wide','Wide'],['full','Full']],P.width,k=>set('width',k))),
   sec('Spacing',seg([['cozy','Cozy'],['compact','Compact']],P.density,k=>set('density',k)))]}
function profileTab(){
  if(!ME)return[el('p',{class:'cz-note',text:'Open a profile first.'})];
  const name=el('input',{value:ME.name}),role=el('input',{value:ME.role||'',placeholder:'e.g. Software engineer'}),tag=el('input',{value:ME.tagline||'',placeholder:'A line that keeps you going, e.g. “Ship something small every day.”',maxlength:120});
  let color=ME.color;const err=el('div',{class:'cz-note',style:'color:var(--bad)'});
  const ava=el('div',{class:'cz-ava',style:ME.avatar?`background-image:url(/api/accounts/${ME.id}/avatar?v=${ME.avatar})`:`background:${ME.color}`,text:ME.avatar?'':initials(ME.name)});
  const file=el('input',{type:'file',accept:'image/*',hidden:true});
  file.onchange=async()=>{const fd=new FormData();fd.append('file',file.files[0]);const r=await fetch('/api/accounts/avatar',{method:'POST',body:fd});const d=await r.json();if(!r.ok){err.textContent=d.detail;return}ME={...ME,...d};refreshChip();render()};
  const card=el('div',{class:'cz-me',style:`--pc:${ME.color}`},ava,el('div',{},el('div',{style:'font:600 17px var(--display)',text:ME.name}),el('div',{class:'cz-note',style:'margin:2px 0 8px',text:[ME.role,ME.tagline].filter(Boolean).join(' · ')||'Add a role and a tagline below'}),
    el('div',{style:'display:flex;gap:6px;flex-wrap:wrap'},el('button',{class:'cz-act',style:'padding:6px 12px;font-size:12px',onclick:()=>file.click()},ME.avatar?'Change photo':'Add photo'),
      ME.avatar?el('button',{class:'cz-act ghost',style:'padding:6px 12px;font-size:12px',onclick:async()=>{const r=await fetch('/api/accounts/avatar',{method:'DELETE'});ME={...ME,...await r.json()};refreshChip();render()}},'Remove'):null),file));
  const dots=el('div',{class:'cz-dots'},['#2b54d6','#5b6cff','#8a4fd8','#c2185b','#e0533d','#b4561f','#0f8a5f','#00838f','#455a64'].map(c=>el('button',{class:'cz-dot',style:`background:${c};color:${c}`,'aria-pressed':String(c===color),onclick:e=>{color=c;for(const b of dots.children)b.setAttribute('aria-pressed',String(b===e.currentTarget));card.style.setProperty('--pc',c);if(!ME.avatar)ava.style.background=c}})));
  return[card,sec('',el('label',{class:'cz-f'},'Name',name),el('label',{class:'cz-f'},'Role or focus',role),el('label',{class:'cz-f'},'Tagline',tag)),
    sec('Profile color',dots,el('div',{class:'cz-note',text:'Used for your avatar and, if you like, as the accent color (Look tab).'})),err,
    el('div',{style:'display:flex;gap:8px;flex-wrap:wrap'},el('button',{class:'cz-act',onclick:async()=>{const r=await fetch('/api/accounts/'+ME.id,{method:'PATCH',headers:{'Content-Type':'application/json'},body:JSON.stringify({name:name.value,role:role.value,tagline:tag.value,color})});const d=await r.json();if(!r.ok){err.textContent=d.detail;return}ME={...ME,...d};refreshChip();render();flash('Profile saved')}},'Save profile'),
      el('button',{class:'cz-act ghost',onclick:()=>{close();window.Profiles&&Profiles.settings&&Profiles.settings()}},'Passcode & more…'))]}
function render(){
  const tabs=[['look','Look'],['bg','Background'],['layout','Layout'],['me','Profile']];
  const body=el('div',{class:'cz-body'},...({look,bg:bgTab,layout:layoutTab,me:profileTab}[TAB])());
  const st=drawer.querySelector('.cz-body')?.scrollTop||0;
  drawer.replaceChildren(el('div',{class:'cz-dh'},el('h2',{text:'Make it yours'}),el('button',{class:'cz-btn','aria-label':'Close',onclick:close,text:'✕'})),
    el('div',{class:'cz-tabs',role:'tablist'},tabs.map(([k,l])=>el('button',{class:'cz-tab',role:'tab','aria-selected':String(TAB===k),onclick:()=>{TAB=k;render()}},l))),body,
    el('div',{class:'cz-note',style:'padding:0 18px 16px;margin:0',text:ME?`Saved to ${ME.name}’s profile on this computer.`:''}));
  body.scrollTop=st}
function openD(tab){if(tab)TAB=tab;render();drawer.classList.add('open');drawer.setAttribute('aria-hidden','false')}
function close(){drawer.classList.remove('open');drawer.setAttribute('aria-hidden','true')}
addEventListener('keydown',e=>{if(e.key==='Escape'){close();music.hidden=true;if(document.body.classList.contains('cz-arrange'))arrange(false)}});
document.addEventListener('mousedown',e=>{if(drawer.classList.contains('open')&&!drawer.contains(e.target)&&!e.target.closest('.cz-btn,.pf-veil'))close()});
function flash(t){const n=el('div',{class:'cz-bar',style:'top:auto;bottom:24px'},t);document.body.append(n);setTimeout(()=>n.remove(),1800)}
function refreshChip(){const c=document.getElementById('pf-chip');if(!c||!ME)return;const a=c.querySelector('.pf-av');if(a){a.textContent=ME.avatar?'':initials(ME.name);a.style.cssText=ME.avatar?`background:url(/api/accounts/${ME.id}/avatar?v=${ME.avatar}) center/cover`:`background:${ME.color}`}c.title=[ME.name,ME.role].filter(Boolean).join(' · ')}

/* ---------------- arrange ---------------- */
const GROUPS=[];
function setupGroups(){
  for(const g of document.querySelectorAll('.cols')){if(g.closest('.card'))continue;
    const panel=g.closest('.panel');const scope=panel||document;const gkey=(panel?.id||'page')+'#'+[...scope.querySelectorAll('.cols')].filter(x=>!x.closest('.card')).indexOf(g);
    const cols=[...g.children].some(c=>c.classList.contains('card'))?[g]:[...g.children].filter(c=>c.tagName==='DIV');
    cols.forEach((c,ci)=>{c.dataset.czg=gkey;[...c.children].forEach((it,ii)=>{if(['SCRIPT','TEMPLATE','STYLE'].includes(it.tagName))return;it.dataset.czk=it.id||`${gkey}.${ci}.${ii}`})});
    GROUPS.push({g,gkey,cols})}}
function applyLayout(){const L=P.layout[PAGE]||{};
  for(const{gkey,cols}of GROUPS){const want=L[gkey];if(!want)continue;
    const all=new Map(cols.flatMap(c=>[...c.children]).filter(x=>x.dataset.czk).map(x=>[x.dataset.czk,x]));
    want.forEach((keys,ci)=>{if(!cols[ci])return;for(const k of keys){const it=all.get(k);if(it)cols[ci].append(it)}})}}
function saveLayout(){P.layout={...P.layout,[PAGE]:Object.fromEntries(GROUPS.map(({gkey,cols})=>[gkey,cols.map(c=>[...c.children].filter(x=>x.dataset.czk).map(x=>x.dataset.czk))]))};save()}
let drag=null,bar=null;
function arrange(on){
  document.body.classList.toggle('cz-arrange',on);bar?.remove();bar=null;
  for(const{cols}of GROUPS)for(const c of cols){c.classList.toggle('cz-col',on);
    c.ondragover=on?e=>{if(!drag||drag.parentElement.dataset.czg!==c.dataset.czg)return;e.preventDefault();c.classList.add('cz-over');
      const after=[...c.children].filter(x=>x!==drag&&x.dataset.czk&&!x.hidden).find(x=>{const r=x.getBoundingClientRect();return e.clientY<r.top+r.height/2});
      if(after){if(after.previousElementSibling!==drag)c.insertBefore(drag,after)}else if(c.lastElementChild!==drag)c.append(drag)}:null;
    c.ondragleave=on?()=>c.classList.remove('cz-over'):null;c.ondrop=on?e=>{e.preventDefault();c.classList.remove('cz-over')}:null;
    for(const it of c.children){if(!it.dataset.czk)continue;it.classList.toggle('cz-item',on);it.draggable=on;
      it.ondragstart=on?e=>{drag=it;e.dataTransfer.effectAllowed='move';try{e.dataTransfer.setData('text/plain',it.dataset.czk)}catch{}requestAnimationFrame(()=>it.classList.add('cz-dragging'))}:null;
      it.ondragend=on?()=>{it.classList.remove('cz-dragging');drag=null;for(const x of document.querySelectorAll('.cz-over'))x.classList.remove('cz-over');saveLayout()}:null}}
  if(on){bar=el('div',{class:'cz-bar',role:'status'},'Drag boxes to rearrange this page',
    el('button',{onclick:()=>{delete P.layout[PAGE];save();location.reload()}},'Reset'),el('button',{class:'p',onclick:()=>{saveLayout();arrange(false);flash('Layout saved')}},'Done'));document.body.append(bar)}}

/* ---------------- music ---------------- */
const fab=el('button',{class:'cz-mfab','aria-label':'Music',title:'Music for focus'},el('span',{class:'cz-eq'},el('i'),el('i'),el('i'),el('i')));
const music=el('div',{class:'cz-music',hidden:true,role:'dialog','aria-label':'Music'});
fab.onclick=()=>{music.hidden=!music.hidden;if(!music.hidden){renderMusic();poll()}P.music={...P.music,dock:music.hidden?'closed':'open'};if(ME)save()};
let APPS=[],pollT;
async function poll(){clearTimeout(pollT);try{const r=await fetch('/api/music/apps');if(r.ok)APPS=await r.json()}catch{}
  fab.classList.toggle('on',APPS.some(a=>a.state==='playing'));if(!music.hidden)renderMusic(true);pollT=setTimeout(poll,music.hidden?20000:4000)}
async function ctl(id,action){try{const r=await fetch(`/api/music/apps/${id}/${action}`,{method:'POST'});const d=await r.json();if(!r.ok){flash(d.detail||'Couldn’t reach the app');return}APPS=APPS.map(a=>a.id===id?d:a);fab.classList.toggle('on',APPS.some(a=>a.state==='playing'));renderMusic(true)}catch{}}
function openPlayer(link,title){P.music={...P.music,last:link?{link,title}:null};save();
  if(window.pywebview&&pywebview.api&&pywebview.api.open_player){pywebview.api.open_player(link||'',title||'');return}
  window.open(`/player?link=${encodeURIComponent(link||'')}&title=${encodeURIComponent(title||'')}`,'careeros-player','width=420,height=600')}
function renderMusic(soft){
  const inst=APPS.filter(a=>a.installed);
  const appRows=inst.length?inst.map(a=>{const on=a.running&&!['stopped','unknown','needs_permission'].includes(a.state);
      return el('div',{class:'cz-np'},el('div',{class:'cz-art',style:a.artwork?`background-image:url(${a.artwork})`:'',text:a.artwork?'':(a.id==='spotify'?'S':'♫')}),
        el('div',{class:'t'},el('b',{text:on?a.track:a.name}),el('span',{text:on?`${a.artist}${a.state==='paused'?' · paused':''}`:a.state==='needs_permission'?'Allow control: System Settings → Privacy & Security → Automation':a.running?'Nothing playing':'Not open'})),
        a.running&&a.state!=='needs_permission'?el('div',{class:'cz-ctl'},el('button',{'aria-label':'Previous',onclick:()=>ctl(a.id,'previous'),text:'⏮'}),el('button',{'aria-label':'Play or pause',onclick:()=>ctl(a.id,'playpause'),text:a.state==='playing'?'⏸':'▶'}),el('button',{'aria-label':'Next',onclick:()=>ctl(a.id,'next'),text:'⏭'}))
          :el('button',{class:'cz-act ghost',style:'padding:6px 10px;font-size:12px',onclick:()=>ctl(a.id,'open')},'Open'))})
    :[el('p',{class:'cz-note',text:'Spotify and Apple Music desktop apps appear here when installed on this Mac.'})];
  const inp=el('input',{placeholder:'Paste a Spotify, Apple Music, YouTube or SoundCloud link'}),nm=el('input',{placeholder:'Name (optional)',style:'max-width:120px'});
  const add=async()=>{const r=await fetch('/api/music/embed',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({link:inp.value})});const d=await r.json();if(!r.ok){flash(d.detail);return}
    P.music.links=[{link:inp.value.trim(),title:nm.value.trim()||`${d.provider} ${d.kind}`,provider:d.provider},...(P.music.links||[])].slice(0,30);save();renderMusic()};
  inp.onkeydown=e=>{if(e.key==='Enter')add()};
  const pls=(P.music.links||[]).map((l,i)=>el('div',{class:'cz-pl'},el('button',{class:'cz-btn',style:'width:30px;height:30px;border-radius:50%','aria-label':'Play '+l.title,onclick:()=>openPlayer(l.link,l.title),text:'▶'}),el('span',{class:'t',text:l.title}),el('span',{class:'cz-chip',text:l.provider}),
    el('button',{class:'cz-x','aria-label':'Remove',onclick:()=>{P.music.links=P.music.links.filter((_,j)=>j!==i);save();renderMusic()},text:'✕'})));
  if(soft&&music.contains(document.activeElement)&&document.activeElement.tagName==='INPUT'){const box=music.querySelector('[data-apps]');if(box)box.replaceChildren(...appRows);return}
  music.replaceChildren(el('div',{style:'display:flex;align-items:center;gap:8px'},el('h3',{style:'flex:1',text:'Listen while you work'}),el('button',{class:'cz-x','aria-label':'Close',onclick:()=>{music.hidden=true},text:'✕'})),
    el('div',{class:'cz-sec',style:'margin:10px 0 14px'},el('h4',{text:'Your music apps'}),el('div',{'data-apps':''},appRows)),
    el('div',{class:'cz-sec',style:'margin-bottom:12px'},el('h4',{text:'Playlists'}),...pls,el('div',{class:'cz-add'},inp,nm,el('button',{class:'cz-act',style:'padding:8px 12px',onclick:add},'Add')),
      el('div',{class:'cz-note',text:'Plays in a small player window that keeps going while you switch pages. Spotify and Apple Music play full songs there once you sign in; otherwise 30-second previews. For full playback, use your desktop app above.'})),
    el('button',{class:'cz-act ghost big',onclick:()=>openPlayer('','Focus sounds')},'🌧  Focus sounds (rain, brown noise)'))}

/* ---------------- boot ---------------- */
function mount(){
  const host=document.querySelector('.top-right');
  if(host&&!document.getElementById('cz-open')){const b=el('button',{class:'cz-btn',id:'cz-open','aria-label':'Make it yours',title:'Themes, background, layout, profile'});b.innerHTML=ICON_PAL;b.onclick=e=>{e.stopPropagation();drawer.classList.contains('open')?close():openD()};host.append(b)}
  document.body.append(drawer,fab,music);setupGroups()}
mount();
(window.Profiles?Profiles.ready:Promise.resolve(null)).then(async me=>{if(!me)return;
  try{const info=await (await fetch('/api/accounts')).json();ME=info.active}catch{ME=me}
  try{const r=await fetch('/api/appearance');if(r.ok){const d=await r.json();P=merge(DEF,d.prefs);BG=d.background}}catch{}
  ls.set('cz:last',ME.id);ls.set('cz:'+ME.id,{prefs:P,bg:BG});apply();applyLayout();refreshChip();
  if(P.music&&P.music.dock==='open'){music.hidden=false;renderMusic()}poll()});
window.Customize={open:openD,arrange};
})();
