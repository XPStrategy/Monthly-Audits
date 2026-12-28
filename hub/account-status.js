/* Account status: the first tab of the Overview in hub/app.html.
   Numbers come from hub/status/<account>.json (open, like the rest of the hub). Client sentiment, confirmed goals, profit,
   concerns and next steps are only in hub/status/client.enc.json, locked, and open with a password in the browser.
   Built by the account status build (see README). The hub's data files never hold those parts in the clear. */
window.AccountStatus = (() => {
"use strict";
const CSS = `.av{--soft:#f3f2ee;font-size:14px}
.av *{box-sizing:border-box;min-width:0}
.av button{color:inherit}
.av button,.av input{font:inherit;color:inherit}
.av button{cursor:pointer}
.av a{color:var(--ink)}
.av input[type=search]{font-size:13px;padding:9px 8px;border:1px solid var(--bd);border-radius:6px;background:#fff;width:100%;min-height:40px}
.av h2{margin:0;font-size:17px;color:var(--ink)}
.av .mut{color:var(--mut)}
.av .sm{font-size:12.5px}
.av .pills{display:flex;flex-wrap:wrap;gap:6px}
.av .pill{border:1px solid var(--ink);background:#fff;border-radius:5px;padding:6px 11px;font-size:12.5px;font-weight:600;min-height:34px}
.av .pill.on{background:var(--ink);color:#fff}
.av .card{background:#fff;border:1px solid var(--line);border-radius:8px;padding:16px 18px;margin-bottom:16px}
.av .hd{display:flex;flex-wrap:wrap;gap:4px 14px;align-items:baseline;justify-content:space-between;margin-bottom:10px}
.av .two{display:grid;grid-template-columns:minmax(0,3fr) minmax(0,2fr);gap:16px}
.av .two>.card{margin-bottom:0}
.av .two{margin-bottom:16px}
.av .eq{grid-template-columns:minmax(0,1fr) minmax(0,1fr)}
.av .verdict{font-size:34px;font-weight:700;line-height:1.1;color:var(--ink);margin:2px 0 4px}
.av .yes{color:var(--ok)}
.av .close{color:var(--warn)}
.av .no{color:var(--bad)}
.av .none{color:var(--mut)}
.av .tag{display:inline-block;font-size:12px;font-weight:600;border-radius:4px;padding:2px 8px;background:var(--soft);white-space:nowrap}
.av .tag.yes{background:#e3f3e7}
.av .tag.close{background:#fff0d1}
.av .tag.no{background:#fde7e4}
.av .tag.l1,.av .tag.l2{background:var(--bad);color:#fff}
.av .tag.l3{background:#fde7e4;color:var(--bad)}
.av .tag.l4{background:#fff0d1;color:var(--warn)}
.av .tag.l5{background:var(--soft);color:var(--mut)}
.av .meas{display:grid;grid-template-columns:minmax(0,1fr) auto auto;gap:4px 14px;align-items:center;margin-top:10px}
.av .meas>*{padding:5px 0;border-top:1px solid var(--line)}
.av .num{font-variant-numeric:tabular-nums}
.av .five{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:10px;border-top:1px solid var(--line);margin-top:14px;padding-top:12px}
.av .five b{display:block;font-size:17px;color:var(--ink)}
.av .five span{font-size:12px;color:var(--mut)}
.av .scroll{overflow-x:auto}
.av table{width:100%;border-collapse:collapse}
.av th,.av td{padding:8px 10px;border-bottom:1px solid var(--line);text-align:left;font-size:13.5px;vertical-align:top}
.av thead th{background:var(--soft);font-size:12.5px;font-weight:600;white-space:nowrap;vertical-align:bottom}
.av tbody tr:last-child td,.av tbody tr:last-child th{border-bottom:0}
.av .r{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
.av tbody th{font-weight:600}
.av .pb{display:grid;grid-template-columns:190px minmax(0,1fr) auto;gap:4px 14px;padding:10px 0;border-top:1px solid var(--line);align-items:start}
.av .pb:first-of-type{border-top:0}
.av .pb b{color:var(--ink)}
.av .big{font-size:28px;font-weight:700;color:var(--ink)}
.av .grp{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px;margin-bottom:12px}
.av .grp button{display:block;height:auto;text-align:left;background:#fff;border:1.5px solid var(--bd);border-radius:8px;padding:10px 12px}
.av .grp button.on{border-color:var(--ink);background:var(--sel)}
.av .grp b{display:block;font-size:20px;color:var(--ink)}
.av .lnk{border:0;background:none;padding:8px 0;font-weight:600;text-decoration:underline;text-underline-offset:3px;min-height:36px}
.av .dots{display:flex;gap:14px;flex-wrap:wrap;margin:10px 0}
.av .dots a{display:block;text-align:center;font-size:12px;text-decoration:none;color:var(--mut)}
.av .dot{display:inline-block;width:13px;height:13px;border-radius:50%;vertical-align:-2px;margin-right:5px;background:var(--bd)}
.av .dot.green{background:var(--ok)}
.av .dot.yellow{background:#e0a100;border-radius:3px}
.av .dot.red{background:var(--bad);border-radius:0;transform:rotate(45deg) scale(.85)}
.av .dots .dot{display:block;margin:0 auto 5px}
.av .flag{background:#fde7e4;border:1px solid #f0b8b0;border-radius:8px;padding:12px 16px;margin-bottom:16px;color:var(--ink)}
.av .hint{background:var(--sel);border:1px solid #f0d9a8;border-radius:8px;padding:10px 14px;margin-bottom:16px;font-size:13px}
.av .tip{position:fixed;pointer-events:none;background:var(--ink);color:#fff;font-size:12.5px;padding:7px 10px;border-radius:6px;z-index:9;display:none;white-space:pre-line}
.av .leg{display:flex;gap:16px;font-size:12.5px;color:var(--mut)}
.av .leg i{display:inline-block;width:18px;height:3px;vertical-align:3px;margin-right:6px}
.av svg{display:block;width:100%}
.av .reps{display:flex;flex-wrap:wrap;gap:8px}
.av .reps a{border:1px solid var(--bd);border-radius:6px;padding:8px 12px;background:#fff;text-decoration:none;font-weight:500;font-size:13px}
.av footer{font-size:12.5px;color:var(--mut);max-width:1000px}
.av footer p{margin:6px 0}
@media(max-width:980px){.av .two,.av .eq{grid-template-columns:minmax(0,1fr)}}
@media(max-width:860px){.av .pb{grid-template-columns:minmax(0,1fr) auto}.av .pb>div:nth-child(2){grid-column:1/-1;grid-row:2}.av .five{grid-template-columns:repeat(3,minmax(0,1fr))}.av .grp{grid-template-columns:1fr 1fr}}
.av .card h2{margin:0}
.av .stores{display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin:0 0 14px}
.av .lock form{display:flex;flex-wrap:wrap;gap:8px;margin-top:12px}
.av .lock input{flex:1 1 160px;font-size:14px;padding:9px 10px;border:1px solid var(--bd);border-radius:6px;min-height:40px}
.av .lock button{border:0;border-radius:6px;background:var(--ink);color:#fff;font-weight:600;padding:8px 16px;min-height:40px}`;
const $=i=>document.getElementById(i),esc=x=>String(x==null?"":x).replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;").replace(/"/g,"&quot;").replace(/'/g,"&#39;");
const get=async f=>{const r=await fetch("status/"+f,{cache:"no-cache"});if(!r.ok)throw new Error(f+" "+r.status);return r.json()};
let D=null,CLIENT=null,CL=null,CUR=null,RESIZE=null,TURN=0;const FILES={},S={view:{},g:"cost",more:{}};
const SY={USD:"$",EUR:"€",GBP:"£",CAD:"C$",AUD:"A$"},MN=["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"];
const dash="–";
const M=(v,c)=>{if(v==null)return dash;const a=Math.abs(v),s=v<0?"-":"";return s+(SY[c]||c+" ")+(a>=1e6?(a/1e6).toFixed(2)+"M":a>=1e4?(a/1e3).toFixed(1)+"k":Math.round(a).toLocaleString("en-US"))};
const P=(v,k=1)=>v==null?dash:(v*100).toFixed(k)+"%",N=v=>v==null?dash:Math.round(v).toLocaleString("en-US");
const chg=(a,b)=>a==null||!b?null:a/b-1,G=(v)=>v==null?dash:(v>=0?"+":"")+(Math.abs(v)>=10?">1,000":(v*100).toFixed(0))+"%";
const DM=(v,c)=>v==null?dash:(v>=0?"+":"")+M(v,c);
const dt=s=>s?MN[+s.slice(5,7)-1]+" "+(+s.slice(8,10)):dash,span=a=>a[0]===a[1]?dt(a[0]):dt(a[0])+" to "+dt(a[1]);
const url=u=>/^https:\/\//.test(u||"")?esc(u):"";const link=(u,t)=>url(u)?`<a href="${url(u)}" target="_blank" rel="noopener">${esc(t)}</a>`:esc(t);
const V={yes:"Yes",close:"Close",no:"No",none:"No goal set",nodata:"No data"};
const verdict=g=>g.confirmed||g.status==="none"||g.status==="nodata"?[V[g.status],g.status]:["Not confirmed","none"];
const open=a=>((a.pulse||{}).concerns||[]).filter(c=>c.status==="open").length,last=a=>((a.pulse||{}).calls||[])[0];
const only=x=>{const z=x&&x.lya;if(!z||z.full)return "";const s=[];if(z.days<z.of)s.push(z.span[0]===z.span[1]?dt(z.span[0]):dt(z.span[0])+" to "+dt(z.span[1]));if(z.stores.length)s.push(esc(z.stores.join(" and ")));return s.join(", ")+(s.length?" only":"")};
const adly=(x,k,pct)=>{const z=x&&x.lya;if(!x||!x.cur||x.cur.sp==null)return "no ad data for this store";if(!z||z.ly[k]==null)return "last year's ad data is missing";const o=only(x);return (pct?(o?`${P(z.cur[k])} against ${P(z.ly[k])} last year`:`${P(z.ly[k])} last year`):z.ly[k]?G(chg(z.cur[k],z.ly[k]))+" on last year":"none last year")+(o?`, ${o}`:"")};
function goalCard(v){
  const g=v.goal,[w,k]=CL?verdict(g):[V[g.status],g.status],c=v.per.mtd.cur,l=v.per.mtd.ly,cu=v.cur;
  const five=[["Total sales",M(c&&c.s,cu),c&&l&&l.s?G(chg(c.s,l.s))+" on last year":"no sales last year"],["Ad spend",M(c&&c.sp,cu),adly(v.per.mtd,"sp")],["Ad sales",M(c&&c.ads,cu),adly(v.per.mtd,"ads")],["ACoS",P(c&&c.acos),adly(v.per.mtd,"acos",1)],["TACoS",P(c&&c.tacos),adly(v.per.mtd,"tacos",1)]];
  return `<div class="card"><h2>${CL?"Are we hitting the client's goal?":"Is the account on target?"}</h2><div class="verdict ${k}">${w}</div>
  <div>${!CL?(g.measures.length?"Measured against the target in the alerts master sheet.":"There is no target in the alerts master sheet for this store."):g.confirmed?`Goal: ${esc(g.text)} <span class="mut">(${link(g.link,g.by)})</span>`:g.measures.length?"Nobody on the team has confirmed this client's goal. Measured against the target in the alerts master sheet instead:":"There is no confirmed goal and no target in the alerts master sheet for this store."}${g.confirmed&&!g.measures.length?'<div class="mut">This goal can\'t be measured from the connected data yet.</div>':""}</div>
  ${g.vs_sheet&&/^Differs/.test(g.vs_sheet)?`<div class="close sm">The master sheet still says otherwise. ${esc(g.vs_sheet)}.</div>`:""}
  ${g.inferred?`<div class="mut sm" style="margin-top:6px">Seen elsewhere, not confirmed: ${esc(g.inferred)} (${link(g.inferred_link,g.inferred_source)})</div>`:""}
  ${g.measures.length?`<div class="meas num">${g.measures.map(m=>`<div>${esc(m.name)}</div><div><b>${m.growth?G(m.cur):P(m.cur)}</b> <span class="mut">${m.growth?"goal: growth":"target "+P(m.target,0)}</span></div><div><span class="tag ${m.st}">${V[m.st]}</span></div>`).join("")}</div>`:""}
  <div class="five num">${five.map(f=>`<div><span>${f[0]}</span><b>${f[1]}</b><span>${f[2]}</span></div>`).join("")}</div><div class="mut sm" style="margin-top:6px">Month to date</div></div>`;
}
function pulseMini(a){
  const p=a.pulse||{},l=last(a),cs=(p.calls||[]).slice(0,8).reverse(),al=p.alerts,ns=(p.next_steps||[]),late=ns.filter(s=>s.due&&s.due<D.built).length;
  return `<div class="card"><h2>How does the client feel?</h2>${l?`<div class="verdict" style="font-size:26px"><span class="dot ${esc(l.level)}" style="width:18px;height:18px"></span>${esc(l.label)}</div><div>${esc(l.client_view)} <span class="mut">(${link(l.link,"call of "+dt(l.date)+", rated by "+l.am)})</span></div><div class="dots" aria-label="Sentiment of the last calls">${cs.map(c=>`<a href="${url(c.link)}" target="_blank" rel="noopener" title="${esc(c.label+": "+c.client_view)}"><span class="dot ${esc(c.level)}"></span>${dt(c.date)}</a>`).join("")}</div>`:`<div class="verdict none" style="font-size:26px">No call posted since Nov 1</div>`}
  <div class="meas num" style="grid-template-columns:minmax(0,1fr) auto"><div>Open concerns</div><b>${open(a)}</b><div>Next steps not seen as done</div><b>${ns.length}${late?`, ${late} past due`:""}</b><div>Alerts since ${al?dt(al.since):"Dec 21"} with a reply</div><b>${al?al.with_reply+" of "+al.posts:dash}</b></div></div>`;
}
function probs(v,a){
  const ps=v.problems,k=a.hub+v.key,all=S.more["p"+k],show=all?ps:ps.slice(0,6);
  return `<div class="card"><div class="hd"><h2>${ps.length?"What needs attention, most urgent first":"Nothing reached a trigger"}</h2><span class="mut sm">Draft triggers, not approved yet</span></div>${show.map(p=>`<div class="pb"><div><span class="tag l${p.l}">${esc(D.levels[p.l])}</span></div><div><b>${esc(p.what)}</b><div>${esc(p.detail)}</div><div class="mut sm">Trigger: ${esc(p.rule)}</div></div><div class="r"><b>${p.money?M(p.money,v.cur):""}</b></div></div>`).join("")}${ps.length>6?`<button class="lnk" data-more="p${esc(k)}">${all?"Show fewer":"Show all "+ps.length}</button>`:""}</div>`;
}
function yest(v){
  const y=v.yd,c=v.cur;if(!y)return "";const mv=v.prod?v.prod.rows.filter(p=>p.sy!=null&&p.avg6!=null&&Math.abs(p.sy-p.avg6)>=1).sort((a,b)=>Math.abs(b.sy-b.avg6)-Math.abs(a.sy-a.avg6)).slice(0,6):[];
  const cov=v.prod&&y.s?v.prod.ysum/y.s:null;
  return `<div class="two"><div class="card"><div class="hd"><h2>Yesterday, by product</h2><span class="mut sm">Biggest moves in money, against the daily average of the 6 days before</span></div>${mv.length?`<div class="scroll"><table style="min-width:520px"><thead><tr><th>Product</th><th class="r">Yesterday</th><th class="r">Daily average</th><th class="r">Change</th><th class="r">Ad spend</th></tr></thead><tbody>${mv.map(p=>`<tr><td>${pn(p)}</td><td class="r">${M(p.sy,c)}</td><td class="r">${M(p.avg6,c)}</td><td class="r"><b>${DM(p.sy-p.avg6,c)}</b><div class="mut sm">${G(chg(p.sy,p.avg6))}</div></td><td class="r">${M(p.spy,c)}</td></tr>`).join("")}</tbody></table></div>`:`<p class="mut">${v.vendor?"Vendor Central gives product numbers by period, not for one day.":"No product-level numbers for yesterday."}</p>`}${cov!=null&&mv.length&&cov<.9?`<div class="mut sm">Products listed cover ${P(cov,0)} of yesterday's sales. The rest is not in the product feed yet or sits in smaller products.</div>`:""}</div>
  <div class="card"><h2>Yesterday, whole account</h2>${v.late?'<div class="close sm">The latest day for this store can arrive incomplete, so it raises no alert.</div>':""}<div class="big" style="margin-top:6px">${M(y.s,c)}</div><div class="meas num" style="grid-template-columns:minmax(0,1fr) auto"><div>Against the last 4 same weekdays (${M(y.base,c)})</div><b>${G(y.chg)}</b><div>What last year did on the same dates</div><b>${y.season==null?"no usable data":G(y.season)}</b><div>What is left after the season</div><b>${y.adj==null?dash:G(y.adj)}</b><div>Same date last year</div><b>${y.ly?M(y.ly,c):dash}</b><div>Ad spend (4 same weekdays: ${M(y.base_sp,c)})</div><b>${M(y.sp,c)}</b></div></div></div>`;
}
const pn=p=>`${/^[A-Z0-9]{10}$/.test(p.asin||"")&&p.mk==="US"?`<a href="https://www.amazon.com/dp/${esc(p.asin)}" target="_blank" rel="noopener">${esc(p.t.length>78?p.t.slice(0,76)+"…":p.t)}</a>`:esc(p.t.length>78?p.t.slice(0,76)+"…":p.t)}<div class="mut sm">${p.n>1?p.n+" sizes or variants":esc(p.asin||"")}</div>`;
function prods(v,a){
  const p=v.prod,c=v.cur;if(!p)return `<div class="card"><h2>Products under the total</h2><p class="mut">Product-level numbers were not pulled for this store.</p></div>`;
  const B=[["cost","Cost too high",`${M(p.groups.cost.money,c)} over target in 7 days`],["stock","Too much stock",`${M(p.groups.stock.money,c)} beyond ${D.rules.stock_days} days, at selling price`],["low","Running out",`${M(p.groups.low.money,c)} of daily sales at risk`],["fine","Doing fine",`${M(p.groups.fine.money,c)} of sales in 7 days`]];
  const F={cost:x=>x.g.includes("cost"),stock:x=>x.g.includes("stock"),low:x=>x.g.includes("low"),fine:x=>!x.g.length&&x.s7>0},O={cost:x=>-x.over,stock:x=>-x.excess,low:x=>x.cover7,fine:x=>-x.s7};
  const k="r"+a.hub+v.key+S.g,rs=p.rows.filter(F[S.g]).sort((x,y)=>O[S.g](x)-O[S.g](y)),sh=S.more[k]?rs:rs.slice(0,8);
  const no={cost:p.target?"No product is over the target with enough spend to judge.":"This store has no target, so no product can be judged on cost.",stock:v.no_stock?"Stock isn't counted here: the quantities in the feed are placeholders.":p.vendor?"Vendor stock isn't in this feed.":"No product holds too much stock.",low:"No product that matters is running out.",fine:"Nothing here."};
  return `<div class="card"><div class="hd"><h2>Products under the total</h2><span class="mut sm">${p.total} products${p.basis?`, judged on ${p.basis} against ${P(p.target,0)}`:""}</span></div><div class="grp">${B.map(b=>`<button data-g="${b[0]}" class="${S.g===b[0]?"on":""}" aria-pressed="${S.g===b[0]}">${b[1]}<b>${p.groups[b[0]].n}</b><span class="mut sm">${p.groups[b[0]].n?b[2]:""}</span></button>`).join("")}</div>
  ${rs.length?`<div class="scroll"><table style="min-width:900px"><thead><tr><th>Product</th><th class="r">Sales, 7 days</th><th class="r">7 days before</th><th class="r">Ad spend</th><th class="r">TACoS</th><th class="r">ACoS</th><th class="r">Over target</th><th class="r">Stock</th><th class="r">Days left</th><th class="r">Sales, 30 days</th><th class="r">Last year</th></tr></thead><tbody>${sh.map(x=>`<tr><td>${pn(x)}</td><td class="r">${M(x.s7,c)}</td><td class="r">${M(x.ps7,c)}</td><td class="r">${M(x.sp7,c)}</td><td class="r">${P(x.tac7)}</td><td class="r">${P(x.ac7)}</td><td class="r"><b>${x.over!=null?M(x.over,c):dash}</b></td><td class="r">${N(x.q)}</td><td class="r">${x.cover7==null?(x.q?"no sales":dash):N(x.cover7)}</td><td class="r">${M(x.s30,c)}</td><td class="r">${x.ly30?M(x.ly30,c):dash}</td></tr>`).join("")}</tbody></table></div>${rs.length>8?`<button class="lnk" data-more="${esc(k)}">${S.more[k]?"Show fewer":"Show all "+rs.length+" listed"}</button>`:""}`:`<p class="mut">${no[S.g]}</p>`}
  <div class="mut sm">Sizes and variants with the same title are added together, because the feed has no parent ASIN. Days left uses the speed of the last 7 days and leaves out units on the way.${p.cov7!=null&&p.cov7<.9?` These products cover ${P(p.cov7,0)} of the last 7 days' sales; the rest sits in smaller products.`:""}</div></div>`;
}
function trend(v){
  const c=v.cur,r=["y","d3","d7","d30","mtd"].map(k=>v.per[k]).filter(x=>x.cur);
  return `<div class="card"><div class="hd"><h2>Trend and pace</h2><div class="leg"><span><i style="background:#111318"></i>This year</span><span><i style="background:#a3a7b0"></i>Last year</span></div></div><div class="sm mut">Daily sales, average of 7 days</div><svg id="avch" height="190" role="img" aria-label="Daily sales this year and last year"></svg><div class="sm mut" style="margin-top:8px">Daily ad spend, average of 7 days</div><svg id="avcs" height="80" role="img" aria-label="Daily ad spend"></svg>
  <div class="scroll" style="margin-top:12px"><table style="min-width:820px"><thead><tr><th>Period</th><th class="r">Sales</th><th class="r">Against the period before</th><th class="r">Against last year</th><th class="r">Ad spend</th><th class="r">Against last year</th><th class="r">ACoS</th><th class="r">TACoS</th></tr></thead><tbody>${r.map(x=>{const q=x.cur,b=x.prior,l=x.ly,w=(a,z)=>a==null||!z?dash:`${G(chg(a,z))}<div class="mut sm">${DM(a-z,c)}</div>`;return `<tr><th>${x.label}</th><td class="r">${M(q.s,c)}</td><td class="r">${b?w(q.s,b.s):dash}</td><td class="r">${l?w(q.s,l.s):dash}</td><td class="r">${M(q.sp,c)}</td><td class="r">${x.lya&&x.lya.ly.sp?w(x.lya.cur.sp,x.lya.ly.sp)+(only(x)?`<div class="mut sm">${only(x)}</div>`:""):`<span class="mut sm">missing</span>`}</td><td class="r">${P(q.acos)}</td><td class="r">${P(q.tacos)}</td></tr>`}).join("")}</tbody></table></div><div class="mut sm">No monthly sales or budget plan is connected, so pace is read against last year. Ad spend is compared only over days and stores where last year has ad data; "missing" means it has none. ACoS of the last days can still improve as late ad sales come in.</div></div>`;
}
function traffic(v){
  const x=v.per.d7,q=x.cur,b=x.prior,l=x.ly?{...x.ly,...(x.lya&&x.lya.full?{imp:x.lya.ly.imp,ctr:x.lya.ly.ctr,cpc:x.lya.ly.cpc}:{})}:null;if(!q)return "";
  const R=[[v.vendor?"Page views":"Sessions","ses",N],["Conversion","conv",P],["Buy Box","bb",z=>z==null?dash:z.toFixed(0)+"%"],["Ad impressions","imp",N],["Ad click rate","ctr",z=>P(z,2)],["Cost per click","cpc",z=>z==null?dash:(SY[v.cur]||"")+z.toFixed(2)]];
  return `<div class="card"><div class="hd"><h2>Traffic</h2><span class="mut sm">Last 7 days</span></div><div class="scroll"><table><thead><tr><th></th><th class="r">Now</th><th class="r">Week before</th><th class="r">Last year</th></tr></thead><tbody>${R.map(r=>`<tr><th>${r[0]}</th><td class="r"><b>${r[2](q[r[1]])}</b></td><td class="r">${b?r[2](b[r[1]]):dash}</td><td class="r">${l?r[2](l[r[1]]):dash}</td></tr>`).join("")}</tbody></table></div><div class="mut sm">Sessions and Buy Box arrive a day late, so they may cover 6 of the 7 days.${x.lya&&x.lya.full?"":" Last year's ad traffic isn't complete for these days, so it is left out."}</div></div>`;
}
function profit(v){
  const p=v.pnl,c=v.cur;if(!p)return `<div class="card"><h2>Profit</h2><p class="mut">${v.vendor?"Vendor profit isn't pulled yet.":"No profit data for this store."}</p></div>`;
  const row=(a,b,s)=>`<tr><th>${a}</th><td class="r">${M(b,c)}</td><td class="r">${P(p.sales?b/p.sales:null)}</td></tr>`;
  return `<div class="card"><div class="hd"><h2>Profit</h2><span class="mut sm">Last 30 days</span></div>${p.has_cogs?`<div class="big">${M(p.net,c)}</div><div class="mut">left after product cost, fees and ads, ${P(p.net/p.sales)} of sales</div>`:`<div class="verdict no" style="font-size:22px">Product costs aren't loaded</div><div>Real profit can't be read here until they are.</div>`}<table class="num" style="margin-top:8px"><tbody>${row("Sales",p.sales)}${row("Product cost",p.cogs)}${row("Selling fees",p.selling)}${row("Shipping and FBA fees",p.shipping)}${row("Ads",p.ads)}</tbody></table>${p.has_cogs?`<div class="mut sm">Costs loaded come to ${P(p.cogs_share,0)} of sales. Not checked product by product, so some may be missing.</div>`:""}</div>`;
}
function client(a){
  const p=a.pulse||{},cs=(p.concerns||[]).slice().sort((x,y)=>(x.status==="open"?0:1)-(y.status==="open"?0:1)||(x.raised<y.raised?1:-1)),ns=p.next_steps||[],k="c"+a.hub,sc=S.more[k]?cs:cs.slice(0,6),sn={open:"no",answered:"yes",unclear:"close"};
  return `<div class="two eq"><div class="card"><div class="hd"><h2>Issues and concerns raised</h2><span class="mut sm">Since Nov 25</span></div>${cs.length?`<table><tbody>${sc.map(c=>`<tr><td><b style="font-weight:600">${esc(c.text)}</b><div class="mut sm">${c.by==="client"?"Client":"XP"}, ${dt(c.raised)}, ${link(c.link,c.source)}</div></td><td class="r"><span class="tag ${sn[c.status]||""}">${esc(c.status)}</span></td></tr>`).join("")}</tbody></table>${cs.length>6?`<button class="lnk" data-more="${esc(k)}">${S.more[k]?"Show fewer":"Show all "+cs.length}</button>`:""}`:'<p class="mut">None found in the calls channel or Slack.</p>'}</div>
  <div class="card"><div class="hd"><h2>Next steps</h2><span class="mut sm">Agreed on calls or in Slack, not seen as done</span></div>${ns.length?`<table><tbody>${ns.map(s=>`<tr><td><b style="font-weight:600">${esc(s.step)}</b><div class="mut sm">Agreed ${dt(s.agreed)}, ${link(s.link,s.source)}</div></td><td class="r"><span class="tag">${esc(s.side==="Client"?"Client":s.owner||"XP")}</span><div class="sm ${s.due&&s.due<D.built?"no":"mut"}">${s.due?(s.due<D.built?"was due ":"due ")+dt(s.due):"no date"}</div></td></tr>`).join("")}</tbody></table>`:'<p class="mut">None found.</p>'}</div></div>`;
}
function charts(v){
  const av=(i)=>v.days.map((_,k)=>{if(k<6)return null;const w=v.days.slice(k-6,k+1).map(x=>x[i]);return w.some(x=>x==null)?null:w.reduce((a,b)=>a+b,0)/7}),A=av(1),L=av(2),C=av(3),days=v.days.map(x=>x[0]);
  const draw=(el,ser,H)=>{const W=el.clientWidth||800,l=54,r=10,t=8,b=20,mx=Math.max(1,...ser.flatMap(s=>s.d).filter(x=>x!=null)),X=i=>l+(W-l-r)*(i-6)/(days.length-7),Y=y=>t+(H-t-b)*(1-y/mx);el.setAttribute("viewBox",`0 0 ${W} ${H}`);
    let s=[0,.5,1].map(f=>`<line x1="${l}" x2="${W-r}" y1="${Y(mx*f)}" y2="${Y(mx*f)}" stroke="#e6e4de"/><text x="${l-6}" y="${Y(mx*f)+4}" text-anchor="end" font-size="12" fill="#5b6070">${M(mx*f,v.cur)}</text>`).join("");
    days.forEach((d,i)=>{if(i>=6&&d.slice(8)==="01")s+=`<text x="${X(i)}" y="${H-4}" font-size="12" fill="#5b6070">${dt(d)}</text>`});
    ser.forEach(q=>{let p="",pen=false;q.d.forEach((y,i)=>{if(y==null){pen=false;return}p+=(pen?"L":"M")+X(i).toFixed(1)+" "+Y(y).toFixed(1);pen=true});s+=`<path d="${p}" fill="none" stroke="${q.c}" stroke-width="2" stroke-linejoin="round"/>`});
    el.innerHTML=s+`<line class="x" y1="${t}" y2="${H-b}" stroke="#111318" stroke-dasharray="3 3" visibility="hidden"/>`;
    const x=el.querySelector(".x"),mv=e=>{const bx=el.getBoundingClientRect(),i=Math.max(6,Math.min(days.length-1,Math.round(6+(e.clientX-bx.left-l)/(W-l-r)*(days.length-7))));x.setAttribute("x1",X(i));x.setAttribute("x2",X(i));x.setAttribute("visibility","visible");const T=$("avtip");T.textContent=dt(days[i])+"\n"+ser.map(q=>q.n+": "+M(q.d[i],v.cur)).join("\n");T.style.display="block";T.style.left=Math.min(innerWidth-180,e.clientX+14)+"px";T.style.top=(e.clientY+14)+"px"};
    el.onpointermove=mv;el.onpointerleave=()=>{x.setAttribute("visibility","hidden");$("avtip").style.display="none"}};
  const go=()=>{if(!$("avch"))return;draw($("avch"),[{d:L,c:"#a3a7b0",n:"Last year"},{d:A,c:"#111318",n:"This year"}],190);draw($("avcs"),[{d:C,c:"#c26a00",n:"Ad spend"}],80)};go();RESIZE=go;
}

/* ---------- the client part, behind a password ---------- */
const b64=s=>Uint8Array.from(atob(s),c=>c.charCodeAt(0));
async function unlock(pw){
  const [K,B]=await Promise.all([get("key.json"),get("client.enc.json")]);
  const km=await crypto.subtle.importKey("raw",new TextEncoder().encode(pw),"PBKDF2",false,["deriveKey"]);
  const k=await crypto.subtle.deriveKey({name:"PBKDF2",salt:b64(K.salt),iterations:K.iter,hash:"SHA-256"},km,{name:"AES-GCM",length:256},false,["decrypt"]);
  let pk;try{pk=await crypto.subtle.decrypt({name:"AES-GCM",iv:b64(K.iv)},k,b64(K.ct))}catch(e){throw new Error("password")}
  const priv=await crypto.subtle.importKey("pkcs8",pk,{name:"RSA-OAEP",hash:"SHA-256"},false,["decrypt"]);
  const raw=await crypto.subtle.decrypt({name:"RSA-OAEP"},priv,b64(B.key)),dk=await crypto.subtle.importKey("raw",raw,"AES-GCM",false,["decrypt"]);
  CLIENT=JSON.parse(new TextDecoder().decode(await crypto.subtle.decrypt({name:"AES-GCM",iv:b64(B.iv)},dk,b64(B.ct))));
  try{sessionStorage.setItem("xpca",pw)}catch(e){}
}
const lockCard=()=>`<div class="card lock"><h2>Client, goal and profit</h2><p style="margin:8px 0 0">Client sentiment, confirmed goals, profit, concerns and next steps open with the Weekly Changes password.</p><form id="avlock"><input id="avpw" type="password" autocomplete="current-password" aria-label="Password" placeholder="Password"><button>Open</button></form><div id="averr" class="no sm" role="alert" style="margin-top:6px"></div></div>`;

function foot(v){
  const w=v?["y","d7","d30","mtd"].map(k=>v.per[k].label+": "+span(v.per[k].span)).join(". ")+". ":"";
  return `<footer><p><b>Dates.</b> ${w}Data through ${dt(D.yesterday)}, ${D.yesterday.slice(0,4)}. Days follow Pacific time.</p><p><b>Sources.</b> Sales, ads and stock: MerchantSpring. Targets: XPS PPC Alerts Master Sheet, read ${dt(D.targetsAsOf)}.${CL?` Goals: team replies in Slack, read ${dt(CLIENT.goalsRead)}. Client sentiment: the AM's own rating of each call. Concerns and next steps: summarised by AI from the calls channel and the account's Slack channels, each linked to its source.`:""}</p><p><b>Last year's ads.</b> For some stores MerchantSpring has no ad data for part or all of last year. Those days are left out of every ad comparison, never counted as zero.</p><p><b>Draft rules.</b> "Close" means up to ${P(D.rules.close,0)} over the target. That, the cost, stock and "running out" limits and every trigger are proposals, not approved yet.</p></footer>`;
}

/* ---------- which stores belong to the marketplace picked in the hub ---------- */
function stores(a,row){
  const mk=a.views.filter(v=>v.mk===row.mk);
  if(row.sub){const own=mk.filter(v=>v.label===row.mlab);return own.concat(mk.filter(v=>/-all$/.test(v.key)))}
  if(row.sec==="US-VC"){const vc=mk.filter(v=>v.vendor);if(vc.length)return vc}
  return mk;
}
function draw(){
  const {el,a,row,lead}=CUR,vs=stores(a,row),v0=vs.find(x=>x.key===S.view[a.hub+row.key])||vs.find(x=>!x.empty)||vs[0];
  CL=CLIENT?CLIENT.accounts[a.hub]||{}:null;
  const c=CL?{...a,pulse:CL.pulse}:a,v=v0&&CL&&CL.views&&CL.views[v0.key]?{...v0,...CL.views[v0.key]}:v0,locked=!CL&&D.client==="locked";
  let h=lead||"";
  if(vs.length>1)h+=`<div class="stores" role="group" aria-label="Store"><span class="mut sm">Store</span>${vs.map(x=>`<button class="pill${x===v0?" on":""}" data-av="${esc(x.key)}" aria-pressed="${x===v0}">${esc(x.label)}${x.empty?" (no sales)":""}</button>`).join("")}</div>`;
  if(CL&&CL.flag)h+=`<div class="flag"><b>${esc(CL.flag.text)}</b> <span class="sm">${link(CL.flag.link,CL.flag.source)}, ${dt(CL.flag.date)}</span></div>`;
  const side=CL?pulseMini(c):locked?lockCard():"";
  if(!v||v.empty)h+=`<div class="hint">${v?"This store shows no sales in the last 30 days.":"No store of this account is connected in MerchantSpring yet, so there are no numbers here."}</div>`+(side||"")+(CL?client(c):"")+foot(null);
  else h+=(side?`<div class="two">${goalCard(v)}${side}</div>`:goalCard(v))+probs(v,c)+yest(v)+prods(v,c)+trend(v)+(CL?`<div class="two eq">${traffic(v)}${profit(v)}</div>`+client(c):traffic(v))+foot(v);
  el.innerHTML=`<div class="av">${h}<div class="tip" id="avtip"></div></div>`;RESIZE=null;
  if(v&&!v.empty)charts(v);
}
document.addEventListener("click",e=>{const t=e.target.closest&&e.target.closest(".av button");if(!t||!CUR)return;const d=t.dataset;
  if(d.av)S.view[CUR.a.hub+CUR.row.key]=d.av;else if(d.g)S.g=d.g;else if(d.more)S.more[d.more]=!S.more[d.more];else return;
  const y=CUR.el.scrollTop;draw();CUR.el.scrollTop=y});
document.addEventListener("submit",async e=>{if(e.target.id!=="avlock")return;e.preventDefault();$("averr").textContent="Opening…";
  try{await unlock($("avpw").value);draw()}catch(x){const n=$("averr");if(n)n.textContent=x.message==="password"?"Wrong password. Try again.":"These parts could not be loaded. Try again later."}});
addEventListener("resize",()=>{if(RESIZE&&$("avch"))RESIZE()});

return {
  ready:get("index.json").then(async j=>{D=j;const st=document.createElement("style");st.textContent=CSS;document.head.appendChild(st);
    if(D.client==="locked"){let s=null;try{s=sessionStorage.getItem("xpca")}catch(e){}if(s)await unlock(s).catch(()=>{})}}).catch(()=>{D=null}),
  has:(slug,row)=>!!(D&&D.accounts[slug]&&(D.accounts[slug].includes(row.mk)||(D.client==="locked"&&!D.accounts[slug].length))),
  through:()=>D?dt(D.yesterday):"",
  async render(el,slug,row,lead){const t=++TURN;if(!FILES[slug])FILES[slug]=get(slug+".json");
    try{const j=await FILES[slug];if(t!==TURN)return;CUR={el,a:{...j,hub:slug},row,lead};draw()}
    catch(e){delete FILES[slug];if(t===TURN)el.innerHTML=(lead||"")+'<div class="hint">The account status could not be loaded. Reload the page to try again.</div>'}},
  leave(){TURN++;CUR=null;RESIZE=null},
  preview(c){CLIENT=c}
};
})();
