
"use strict";
const $ = id => document.getElementById(id);
const $$ = selector => [...document.querySelectorAll(selector)];
const {record:tray,gallery}=JSON.parse($("payload").textContent);
$("payload").remove();
const {pieces,groups}=tray;
const piece = Object.fromEntries(pieces.map(p=>[p.id,p]));
const names = new Map(pieces.map(p=>[p.file,p.id]));
const assemblies = Object.fromEntries(groups.map(g=>[g.id,g]));
const loose = pieces.filter(p=>!p.group);
const added = pieces.filter(p=>p.added);
const allJoins = groups.flatMap(g=>g.contacts);
const contacts = Object.fromEntries(allJoins.map(c=>[c.id,c]));
const [W,H]=gallery.size;
const {ring}=gallery;
const canvas=$("image"), ctx=canvas.getContext("2d");
canvas.width=W;canvas.height=H;
const stage=$("stage");
const [startGroup,startJoin]=location.hash.slice(1).split("/");
let group=groups.find(g=>g.id===startGroup)||groups[0];
let page=group?"assemblies":"scans", selected=null, join=null;
let lastSelection=null, filter="all", category="all", search="", review=tray.review;
let side=0, angle="side", zoom=1, pan=[0,0], flip=false, mono=false, drag=null;
let fitScale=1, task=0, hitMap=null, activeFrame=null, timer=0, dirty=false;
const frames = new Map();
const icons={
    sheet:'<rect x="5" y="3" width="14" height="18" rx="2"/><path d="M8 8h8M8 12h8M8 16h5"/>',
    help:'<circle cx="12" cy="12" r="9"/><path d="M9.3 9a2.75 2.75 0 1 1 4.45 2.15C12.3 12.1 12 12.3 12 14M12 17h.01"/>',
    download:'<path d="M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5"/>',
    upload:'<path d="M12 16V3m-5 5 5-5 5 5M4 15v5h16v-5"/>',
    contrast:'<circle cx="12" cy="12" r="9"/><path d="M12 3a9 9 0 0 0 0 18Z" fill="currentColor"/>',
    flip:'<path d="M4 7h4V3M4 7a9 9 0 0 1 16 5M20 17h-4v4m4-4A9 9 0 0 1 4 12"/>',
    expand:'<path d="M4 9V4h5m6 0h5v5m0 6v5h-5m-6 0H4v-5"/>',
    fit:'<rect x="4" y="5" width="16" height="14" rx="2"/><path d="M9 12h6m-3-3v6"/>',
    plus:'<path d="M5 12h14M12 5v14"/>',minus:'<path d="M5 12h14"/>',
    left:'<path d="m15 5-7 7 7 7"/>',right:'<path d="m9 5 7 7-7 7"/>',
    close:'<path d="m6 6 12 12M18 6 6 18"/>',check:'<path d="m4 12 5 5L20 6"/>',
    tray:'<path d="m6 4-4 11h20L18 4ZM2 15v5h20v-5M9 10h6"/>',
    back:'<path d="M20 12H4m7-7-7 7 7 7"/>',reset:'<path d="m3 8 5-5M3 8l5 5M3 8h11a6 6 0 1 1 0 12h-3"/>',
    mark:'<circle cx="12" cy="12" r="9"/><path d="m8 12 3 3 5-6"/>',
    alert:'<circle cx="12" cy="12" r="9"/><path d="M12 7v6m0 3h.01"/>',
    photo:'<rect x="3" y="4" width="18" height="16" rx="2"/><path d="m3 15 6-5 5 5 3-2 4 4"/>'
};
const svg=(name,cls="")=>`<svg viewBox="0 0 24 24" class="${cls}" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linejoin="round" stroke-linecap="round">${icons[name]}</svg>`;
const esc=value=>String(value).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const mm=(value,digits=1)=>value==null?"—":`${Number(value).toFixed(digits)} mm`;
const contactSize=(c,digits=1)=>c.area_mm2==null?mm(c.length_mm,digits):`${c.area_mm2.toFixed(digits)} mm²`;
const units=(n,word)=>`${n} ${word}${n===1?"":"s"}`;
const pressed=b=>`aria-pressed="${Boolean(b)}"`;
const swatch=id=>`<i class="dot" style="background:${piece[id].colour}"></i>`;
const badge=(text,warn=false)=>`<span class="badge ${warn?"warn":""}">${esc(text)}</span>`;
const button=(action,text,cls="secondary",on=false)=>`<button class="${cls}" data-action="${action}" ${pressed(on)}>${text}</button>`;
const details=rows=>`<dl>${rows.map(([term,val])=>`<div><dt>${esc(term)}</dt><dd>${esc(val)}</dd></div>`).join("")}</dl>`;
const note=id=>`<label class="note">Review note<textarea data-note="${id}" placeholder="What should be checked?">${esc(Object.hasOwn(review.notes,id)?review.notes[id]:"")}</textarea></label>`;
const checked=c=>review.checked.includes(c.id);
const apart=c=>hasPair("apart",piece[c.a].file,piece[c.b].file);
let resetChecks=tray.checks_reset;
const unusualLinks=new Set(tray.link_review?.flagged||[]);
const unusual=c=>unusualLinks.has(c.id);
const fractureAngle=c=>c.fracture_angle_deg==null?"—":Number(c.fracture_angle_deg).toFixed(1)+"°";
function linkHint(c){
    const check=tray.link_review, reasons=[];
    if((check.gap_flags||check.flagged).includes(c.id))
        reasons.push(`The gap varies by ${mm(c.gap_spread_mm,2)} with a wall step of ${mm(c.wall_step_mm,2)}.`);
    if(check.shape?.flagged?.includes(c.id))
        reasons.push(`The thickness differs by ${mm(c.thickness_delta_mm,2)} and the break faces differ by ${fractureAngle(c)}.`);
    return `This is the only connection. ${reasons.join(" ")} Check wear and scan quality before deciding.`;
}
const attention=c=>c.inspect.length||apart(c)||[c.a,c.b].some(id=>review.aside.includes(piece[id].file));
const back=label=>`<button data-action="back" class="back">${svg("back")}${label}</button>`;
function hasPair(key,a,b){
    return review[key].some(([x,y])=>(a===x&&b===y)||(a===y&&b===x));
}
function pairToggle(key,a,b){
    const pair=review[key].find(([x,y])=>(a===x&&b===y)||(a===y&&b===x));
    if(pair)review[key].splice(review[key].indexOf(pair),1);
    else review[key].push([a,b]);
}
function toggle(list,id){
    if(list.includes(id))list.splice(list.indexOf(id),1);
    else list.push(id);
}
function toast(message){
    clearTimeout(timer);
    $("toast").textContent=message;
    $("toast").hidden=false;
    timer=setTimeout(()=>$("toast").hidden=true,3700);
}
function status(changed=false){
    dirty=changed||dirty;
    const count=review.aside.length+review.apart.length+review.distinct.length+review.checked.length+Object.keys(review.notes).length;
    $("change-count").textContent=count||"";
    $("save").classList.toggle("dirty",dirty);
}
function header(){
    $("flow-tab").hidden=!tray.flow;
    document.title=tray.title+" · Sherd Fit";
    $("title").textContent=tray.title;
    $("title").title=tray.title;
    $("version").textContent=`Sherd Fit ${tray.version} · ${tray.tray.slice(0,12)} · Input in ${tray.input_units}`;
    $$("[data-icon]").forEach(el=>el.innerHTML=svg(el.dataset.icon));
    $("metrics").innerHTML=[[pieces.length,"scans"],[tray.counts.placed,"placed"],[allJoins.length,"joins"],[loose.length,"unplaced"]].map(([n,label])=>`<span><b>${n}</b> ${label}</span>`).join("");
    $("assembly-count").textContent=groups.length;
    $("compare").hidden=!gallery.comparison;
    $("turn").max=ring-1;
    status();
}
function changePage(where){
    if(where==="assemblies"&&!groups.length)where="scans";
    page=where;
    document.body.classList.remove("wide");
    $("expand").setAttribute("aria-pressed","false");
    $$("main").forEach(m=>m.hidden=m.id!==page);
    $$("[data-page]").forEach(b=>{
        if(b.dataset.page===page)b.setAttribute("aria-current","page");
        else b.removeAttribute("aria-current");
        if(b.dataset.page==="assemblies")b.disabled=!groups.length;
    });
    if(page==="assemblies"){rail();inspect();paint()}
    if(page==="scans")catalogue();
    if(page==="joins")joinTable();
    if(page==="model-checks"&&!$("model-checks").childElementCount)flowReview();
    if(page==="review")summary();
    if(page==="changes")compareFits();
    if(innerWidth<=710)window.scrollTo(0,0);
}
function rail(){
    const scroll=$("groups").scrollTop, left=$("groups").scrollLeft;
    $("groups").innerHTML=groups.map(g=>`<button class="group" data-group="${g.id}" ${group===g?'aria-current="true"':""}>
        <img alt="" src="${gallery.views[g.id][0].picture}">
        <span><strong>${g.id} · ${units(g.members.length,"sherd")}</strong><small>${units(g.contacts.length,"join")}</small></span></button>`).join("");
    $("groups").scrollTop=scroll;$("groups").scrollLeft=left;
    $("loose").innerHTML=`<button data-action="loose"><span>${svg("tray")}Unplaced</span><b class="num">${loose.length}</b></button>`;
    const current=$("groups").querySelector('[aria-current="true"]');
    if(current)current.scrollIntoView({block:"nearest",inline:"nearest"});
    $("which").textContent=`Assembly ${group.id}`;
    $("dimensions").textContent=group.extents_mm?group.extents_mm.map(Math.round).join(" × ")+" mm":units(group.members.length,"sherd");
}
function reset(){
    zoom=1;pan=[0,0];
}
function pickGroup(id){
    const next=assemblies[id];
    if(group!==next){
        side=0;angle="side";flip=false;frames.clear();
    }
    group=next;selected=join=lastSelection=null;reset();filter="all";
    changePage("assemblies");
}
function maskValues(map,n){
    const temp=document.createElement("canvas");
    temp.width=W;temp.height=H;
    const context=temp.getContext("2d",{willReadFrequently:true});
    context.drawImage(map,0,0);
    const pixels=context.getImageData(0,0,W,H).data;
    const labels=new Uint16Array(W*H), area=new Uint32Array(n+1);
    for(let k=0;k<labels.length;k++){
        const id=pixels[4*k]+(n>255?pixels[4*k+1]*256:0);
        labels[k]=id;area[id]++;
    }
    return {area,labels};
}
function readImage(src){
    return new Promise((resolve,reject)=>{
        const img=new Image();
        img.onload=()=>resolve(img);
        img.onerror=()=>reject(new Error("This browser could not display a view."));
        img.src=src;
    });
}
function frameIndex(){
    if(angle==="side")return side;
    return (angle==="top")!==flip?ring:ring+1;
}
function layout(){
    if(page!=="assemblies"||!group)return;
    const w=stage.clientWidth,h=stage.clientHeight;
    if(!w||!h)return;
    fitScale=Math.min(w/W,h/H);
    const z=fitScale*zoom;
    const [cw,ch]=[W*z,H*z];
    const x=Math.max(0,(cw-w)/2), y=Math.max(0,(ch-h)/2);
    pan=[Math.max(-x,Math.min(x,pan[0])), Math.max(-y,Math.min(y,pan[1]))];
    canvas.style.cssText=`width:${cw}px;height:${ch}px;left:${(w-cw)/2+pan[0]}px;top:${(h-ch)/2+pan[1]}px;transform:rotate(${flip?180:0}deg)`;
    if(activeFrame){
        const px=activeFrame.scale*z;
        const len=[.1,.2,.5,1,2,5,10,20,50,100,200,500,1000].filter(x=>x*px<=96).pop()||.1;
        $("unit").textContent=`${len} mm`;
        $("bar").style.width=`${len*px}px`;
    }
}
function projection(f,x){
    return f.projection.map(row=>row[0]*x[0]+row[1]*x[1]+row[2]*x[2]+row[3]);
}
function bestView(g,id,contact){
    const scores=g.viewScores;
    if(!scores)return;
    const k=contact?scores.joins[contact.id]:scores.members[id];
    if(k==null)return;
    if(k<ring){side=k;angle="side"}
    else angle=(k===ring)!==flip?"top":"base";
}
async function paint(focus=false){
    if(page!=="assemblies"||!group)return;
    const request=++task;
    const k=frameIndex(), frame=gallery.views[group.id][k], n=group.members.length;
    $("turn").value=side;
    $("turn").setAttribute("aria-valuetext",`${Math.round(side*360/ring)} degrees`);
    $$("[data-angle]").forEach(b=>b.setAttribute("aria-pressed",b.dataset.angle===angle));
    $("mono").setAttribute("aria-pressed",mono);
    $("flip").setAttribute("aria-pressed",flip);
    hitMap=null;
    if(!frames.has(k)){
        frames.set(k,Promise.all([readImage(frame.picture),readImage(frame.mask)]).then(([img,map])=>({img,...maskValues(map,n)})));
        if(frames.size>5)frames.delete(frames.keys().next().value);
    }
    try{
        const {img,labels,area}=await frames.get(k);
        if(request!==task||page!=="assemblies")return;
        hitMap=labels;
        activeFrame=frame;
        ctx.drawImage(img,0,0);
        const ids=join?[join.a,join.b]:(selected?[selected.id]:[]);
        const positions=ids.map(x=>group.members.indexOf(x)+1);
        if(mono||positions.length){
            const data=ctx.getImageData(0,0,W,H), rgb=data.data;
            const selectedLabels=new Set(positions);
            for(let i=0;i<labels.length;i++){
                const id=labels[i];
                if(!id)continue;
                const j=4*i;
                if(mono&&!positions.length){
                    const {colour}=piece[group.members[id-1]];
                    const ref=.299*parseInt(colour.slice(1,3),16)+.587*parseInt(colour.slice(3,5),16)+.114*parseInt(colour.slice(5,7),16);
                    const light=(.299*rgb[j]+.587*rgb[j+1]+.114*rgb[j+2])/ref;
                    rgb[j]=198*light;rgb[j+1]=151*light;rgb[j+2]=116*light;
                }else if(positions.length&&!selectedLabels.has(id)){
                    const gray=(rgb[j]+rgb[j+1]+rgb[j+2])/3;
                    rgb[j]=gray*.47+130;rgb[j+1]=gray*.47+130;rgb[j+2]=gray*.47+126;
                }
            }
            ctx.putImageData(data,0,0);
        }
        if(focus&&join){
            const [x,y]=projection(frame,join.centre_mm);
            zoom=1.85;layout();
            pan=[W/2-x,H/2-y].map(v=>v*zoom*fitScale*(flip?-1:1));
        }
        layout();
        const hidden=positions.some(p=>!area[p]||area[p]<45);
        $("hint").textContent=hidden?"Selection partly hidden · Turn for another view":
            zoom>1?"Drag to pan · Use the arrows to turn":join?"Selected join in colour · Drag to turn":"Drag to turn · Click a sherd to inspect";
    }catch(error){toast(error.message)}
}
function moveZoom(value,where){
    const prev=zoom;
    zoom=Math.min(5,Math.max(1,value));
    const ratio=zoom/prev;
    pan=pan.map((p,i)=>p*ratio+(where?where[i]*(1-ratio):0));
    if(zoom===1)reset();
    layout();
    $("hint").textContent=zoom>1?"Drag to pan · Use the arrows to turn":"Drag to turn · Click a sherd to inspect";
}
function turn(index){
    side=(index%ring+ring)%ring;angle="side";reset();paint();
}
function at(event){
    if(!hitMap||!group)return null;
    const r=canvas.getBoundingClientRect();
    let x=Math.floor(W*(event.clientX-r.left)/r.width),y=Math.floor(H*(event.clientY-r.top)/r.height);
    if(flip){x=W-1-x;y=H-1-y}
    if(x<0||x>=W||y<0||y>=H)return null;
    return group.members[hitMap[x+y*W]-1]||null;
}


function joinRow(c){
    const subtitle=apart(c)?"Keep apart on next run":checked(c)?"Checked":unusual(c)?"Unusual fit":c.smaller_side?`Only link · ${c.smaller_side} + ${c.larger_side}`:c.inspect.length?c.inspect[0]:"Alternate path";
    const label=`${c.a} · ${c.b}`;
    return `<button class="join" data-join="${c.id}">
        <span class="swatch">${swatch(c.a)}${swatch(c.b)}</span>
        <span><strong>${label}</strong><small>${contactSize(c,0)} · ${esc(subtitle)}</small></span>
        ${apart(c)?svg("close","alert"):checked(c)?svg("mark","checked"):c.inspect.length?svg("alert","alert"):svg("right")}</button>`;
}
function pieceRow(id){
    const p=piece[id];
    return `<button class="item" data-piece="${id}"><img src="${gallery.thumbs[id]}" alt="">
        <span class="fill"><strong>${swatch(id)} ${id}</strong><span class="file">${esc(p.file)}</span></span>${svg("right")}</button>`;
}
function inspect(){
    const box=$("inspector");
    if(!group)return;
    if(join){
        const c=join, excluded=apart(c), marked=checked(c);
        const description=c.alternate?"A second path through the assembly connects these pieces.":
            `Removing this join would split the assembly into ${units(c.smaller_side,"sherd")} and ${units(c.larger_side,"sherd")}.`;
        const reason={relief:"Surface relief",profile:"Break profile",outline:"Face outline",walls:"Wall continuity",footprint:"Multiple face contacts"}[c.evidence];
        box.innerHTML=`<div class="detail">${back(lastSelection?lastSelection.id:"All joins")}
          <h2>${c.a} &nbsp;·&nbsp; ${c.b}</h2>
          <div>${c.inspect.map(label=>badge(label,true)).join(" ")} ${marked?badge("Checked"):""}</div>
          <div class="buttons"><button data-action="section" class="primary inspect-section">${svg("photo")}Inspect section</button></div>
          <p class="subtle" style="margin-top:10px">${description}</p>
          ${unusual(c)?`<p class="subtle">${esc(linkHint(c))}</p>`:""}
          ${details([["Estimated contact",contactSize(c)],["Signed separation",mm(c.signed_gap_mm,2)],["Gap variation",mm(c.gap_spread_mm,2)],["Wall step",mm(c.wall_step_mm,2)],...("fracture_angle_deg" in c&&c.evidence!=="footprint"?[["Thickness difference",mm(c.thickness_delta_mm,2)],["Break face angle",fractureAngle(c)]]:[]),["Main evidence",reason]])}
          <p class="subtle">A negative separation indicates local overlap. Measurements are estimates from sampled surfaces.</p>
          <div class="buttons">${button("check",svg("check")+(marked?"Checked":"Mark checked"),"secondary",marked)}
          ${button("apart",excluded?"Undo separation":"Keep apart","caution",excluded)}</div>
          ${excluded?'<p class="subtle">These pieces will be separated on the next run.</p>':""}
          ${note(c.id)}<h3>At this join</h3>${pieceRow(c.a)}${pieceRow(c.b)}</div>`;
    }else if(selected){
        const p=selected,related=group.contacts.filter(c=>c.a===p.id||c.b===p.id);
        box.innerHTML=`<div class="detail">${back("All joins")} ${pieceInfo(p)}
          <h3>${units(related.length,"join")}</h3>${related.map(joinRow).join("")}${note(p.id)}</div>`;
    }else{
        const joins=group.contacts, flagged=joins.filter(c=>attention(c)&&!checked(c));
        const separate=(tray.separations||[]).filter(r=>[r.a,r.b].some(id=>piece[id].group===group.id));
        const done=joins.filter(checked).length;
        const list=filter==="all"?joins:filter==="flag"?flagged:joins.filter(c=>!checked(c));
        box.innerHTML=`<div class="inhead">
          <div class="row"><h2>Inspect joins</h2><span class="num">${joins.length}</span></div>
          <p>Choose a join to see both pieces and the contact between them.</p>
          ${separate.map(r=>`<p class="separated">Kept <button class="textbutton" data-piece="${r.a}">${r.a}</button>
          and <button class="textbutton" data-piece="${r.b}">${r.b}</button> apart.
            ${r.profile_mm!=null?`Their only connection put a section about ${mm(r.profile_mm)} beyond the main wall profile. Check for a projecting feature.`:
            `Their only connection put the two vessel axes ${Math.round(r.degrees)}° out of line,
            with a sideways offset of ${mm(r.offset_mm)}.`}</p>`).join("")}
          <div class="pills"><button data-filter="all" ${pressed(filter==="all")}>All</button>
          <button data-filter="flag" ${pressed(filter==="flag")}>Priority ${flagged.length}</button>
          <button data-filter="open" ${pressed(filter==="open")}>Unchecked</button></div>
          </div>
          <div class="scroll">${list.map(joinRow).join("")||'<p class="empty">No joins in this view.</p>'}</div>
          <div class="summary"><div class="row"><span>${done} of ${joins.length} checked</span>
          <button data-action="help" class="textbutton">How to read</button></div>
          <div class="track"><span style="width:${100*done/Math.max(1,joins.length)}%"></span></div></div>`;
    }
}
function pieceInfo(p){
    const excluded=review.aside.includes(p.file);
    const alternate=p.repeat_of?piece[p.repeat_of]:null;
    const retain=alternate&&hasPair("distinct",p.file,alternate.file);
    const repeats=pieces.filter(a=>a.repeat_of===p.id);
    const action=excluded?"Return to tray":"Set aside";
    const status=p.group?`Assembly ${p.group}`:p.status;
    return `<h2>${swatch(p.id)} ${p.id}</h2><div class="file">${esc(p.file)}</div>
      <div class="cutout"><img src="${gallery.thumbs[p.id]}" alt="Individual scan ${p.id}"></div>
      ${badge(status,!p.group)} ${p.added?badge("New scan",false):""}
      ${alternate?`<p class="subtle" style="margin-top:9px">The fit uses ${alternate.id}. ${p.identical?"The files are identical.":`After alignment, 95% of samples in both directions are within ${mm(p.repeat_p95_mm,2)}.`}</p>
      ${pieceRow(alternate.id)}<div class="buttons">${button("distinct",retain?"Undo separate identities":"Use both as distinct sherds","secondary",retain)}</div>`:""}
      ${repeats.length?`<p class="subtle">Possible repeat of ${repeats.map(r=>r.id).join(", ")}. Review under All sherds.</p>`:""}
      ${p.status==="insufficient edge"?'<p class="subtle">Check that the scan includes both walls and a broken face and that the units are correct.</p>':""}
      ${details([["Area of scan",`${Math.round(p.area_mm2).toLocaleString()} mm²`],
                 ["Typical wall",mm(p.thickness_mm)],["Triangles",p.triangles.toLocaleString()]])}
      <div class="buttons">${button("aside",action,"caution",excluded)}</div>
      ${excluded?'<p class="subtle">Left out on the next run. Save your review to apply this.</p>':""}`;
}
function focusInspector(){
    if(innerWidth<=710)$("inspector").scrollIntoView({block:"start"});
}
function showPiece(id,fromCanvas=false){
    const p=piece[id];
    if(!p)return;
    if(!p.group){
        page="scans";selected=p;join=lastSelection=null;
        changePage(page);
        return;
    }
    if(group!==assemblies[p.group])pickGroup(p.group);
    join=lastSelection=null;selected=p;
    if(!fromCanvas){reset();bestView(group,id,null)}
    if(page!=="assemblies")changePage("assemblies");
    else{inspect();paint()}
    if(!fromCanvas)focusInspector();
}
function showJoin(id){
    const c=contacts[id];
    if(!c)return;
    if(group!==assemblies[piece[c.a].group])pickGroup(piece[c.a].group);
    lastSelection=selected;
    join=c;selected=null;reset();
    if(page!=="assemblies")changePage("assemblies");
    bestView(group,null,c);
    inspect();paint(true);
}
function backToList(){
    if(page==="scans"){selected=null;catalogue();return}
    selected=join?lastSelection:null;
    join=lastSelection=null;reset();inspect();paint();
}
function catalogue(){
    const box=$("scans");
    const view=selected&&!selected.group?selected:null;
    if(view){
        box.innerHTML=`<div class="review-body"><div class="panel">${back("All sherds")}${pieceInfo(view)}</div>
            <div class="panel"><h3>Notes for ${view.id}</h3>${note(view.id)}
            <p class="subtle">The original file stays in the inventory, even when set aside.</p></div></div>`;
        box.scrollTop=0;
        return;
    }
    box.innerHTML=`<div class="row"><h2 class="hero">Scan inventory</h2><div class="filterbox">
        <input id="query" type="search" aria-label="Search scans" placeholder="Find a sherd or file…" value="${esc(search)}">
        <select aria-label="Filter sherds" id="category"><option value="all">All scans (${pieces.length})</option>
          <option value="unplaced">Unplaced (${loose.length})</option>
          ${added.length?`<option value="added">New scans (${added.length})</option>`:""}
          <option value="repeats">Possible repeats</option>
          ${groups.map(g=>`<option value="${g.id}">Assembly ${g.id}</option>`).join("")}
        </select>
        </div></div>
        ${!groups.length?'<p class="empty">No supported joins. Review the units and the completeness of the broken faces.</p>':""}
        <div class="catalogue" id="tiles"></div>`;
    $("category").value=category;
    $("category").onchange=e=>{category=e.target.value;tiles()};
    $("query").oninput=e=>{search=e.target.value;tiles()};
    tiles();
}
function tiles(){
    const query=search.toLocaleLowerCase().trim();
    const visible=pieces.filter(p=>{
        if(category==="unplaced"&&p.group)return false;
        if(category==="added"&&!p.added)return false;
        if(category==="repeats"&&!(p.repeat_of||pieces.some(r=>r.repeat_of===p.id)))return false;
        if(category.startsWith("A")&&category!==p.group)return false;
        return [p.id,p.file,p.group,p.status].join(" ").toLocaleLowerCase().includes(query);
    });
    $("tiles").innerHTML=visible.map(p=>{
        const aside=review.aside.includes(p.file);
        return `<button class="tile" data-piece="${p.id}">
            <img src="${gallery.thumbs[p.id]}" alt="" loading="lazy">
            <span class="row"><strong>${swatch(p.id)} ${p.id}</strong>${badge(aside?"Set aside":p.group||p.status,!p.group||aside)}</span>
            <span class="file" title="${esc(p.file)}">${p.added?"New · ":""}${esc(p.file)}</span></button>`;
    }).join("")||'<p class="empty">No matching sherds.</p>';
}
function summary(){
    const corrections=["aside","apart","distinct"].flatMap(key=>review[key].map((v,i)=>{
        const label=key==="aside"?`Set aside ${names.get(v)}`:`${key==="apart"?"Keep apart":"Distinct sherds"} · ${v.map(f=>names.get(f)).join(" and ")}`;
        return `<div class="checkrow"><span class="fill">${esc(label)}</span><button class="textbutton" data-undo="${key}:${i}">${svg("reset")}Undo</button></div>`;
    }));
    const link=id=>{
        const attr=Object.hasOwn(contacts,id)?"join":Object.hasOwn(piece,id)?"piece":null;
        return attr?`<button class="textbutton" data-${attr}="${esc(id)}">${esc(id)} ${svg("right")}</button>`:`<strong>${esc(id)}</strong> · Earlier fit`;
    };
    const notes=Object.entries(review.notes).map(([k,v])=>`<div class="checkrow"><span class="fill">${link(k)}<br>${esc(v)}</span></div>`);
    const done=review.checked.map(id=>`<div class="checkrow"><span class="fill">${link(id)}</span><button class="textbutton" data-uncheck="${esc(id)}">Undo check</button></div>`);
    const modelList=groups.filter(g=>g.models.length).map(g=>`${g.id} &nbsp; ${g.models.map(f=>esc(f.split("/").pop())).join("  ")}`).join("<br>");
    $("review").innerHTML=`<div class="row"><h2 class="hero">My review</h2>
      ${button("import",svg("upload")+"Open review","secondary")}</div>
      <div class="review-body">
      <div class="panel">
        <h3>For the next fit</h3>${corrections.join("")||'<p class="subtle">No pieces set aside or kept apart.</p>'}
        ${added.length?`<p>Kept the numbers of ${pieces.length-added.length} earlier scans. ${units(added.length,"new scan")} added from ${added[0].id}.</p>
          <div class="buttons">${button("added","Show new scans")}</div>`:""}
        ${notes.length?`<h3 style="margin-top:21px">Notes</h3>${notes.join("")}`:""}
        <h3 style="margin-top:21px">Checked joins · ${done.length}</h3>
        ${resetChecks?`<p class="subtle">${units(resetChecks,"check")} cleared. Recheck joins whose placement changed or could not be verified.</p>`:""}
        ${done.join("")||'<p class="subtle">Open a join and mark it checked to record your inspection.</p>'}
      </div>
      <div class="panel">
        <h3>Keep your decisions</h3>
        <p>Save the JSON file before closing. Open it here to resume reviewing this tray.</p>
        <div class="buttons">${button("save",svg("download")+"Save review","primary")}</div>
        <h3>Adding sherds later?</h3>
        <p>Keep the current numbers and notes. Use this file with the larger folder and the same units. Include every earlier scan unchanged.</p>
        <div class="buttons">${button("extend",svg("download")+"Save for a larger tray")}</div>
        <h3>For the bench</h3>
        <p>Take the views, filenames, neighbouring pieces and notes with you. Print one assembly or the whole tray.</p>
        <div class="buttons">${button("sheet",svg("sheet")+"Bench sheet")}</div>
        <h3>Apply corrections</h3>
        ${tray.delivery==="example"?'<p>This example uses anonymous scans. You can practise reviewing and save your decisions. Its trial models were checked and discarded.</p>':`
        <p>The current models stay unchanged. Run the same input with the saved file and a new output folder.</p>
        <code>sherd-fit assemble SCANS --units ${esc(tray.input_units)} --review review-${tray.tray.slice(0,8)}.json --out revised</code>
        <p class="subtle">Replace SCANS with your scan folder. On Spartan, use the run instructions beside the report.</p>`}
        ${tray.delivery==="preview"&&groups.length?'<h3>Preview only</h3><p>Use <strong>Make models</strong> in Recent trays to create the full 3D files on Spartan.</p>':""}
        ${modelList?`<h3 style="margin-top:20px">Models on the processing machine</h3><p class="subtle">The models folder holds each assembly. Each sherd is a separate object. OBJ coordinates are in millimetres. GLB uses metres.</p><code>${modelList}</code>`:""}
        <p class="subtle">Tray ${tray.tray.slice(0,12)} · Sherd Fit ${tray.version}</p>
      </div></div>`;
}


function downloadFile(name,content,type){
    const url=URL.createObjectURL(new Blob([content],{type}));
    const a=document.createElement("a");
    a.href=url;a.download=name;
    document.body.appendChild(a);a.click();a.remove();
    setTimeout(()=>URL.revokeObjectURL(url),30000);
}
function save(extend=false){
    // Always compare the next fit with this report. Never forward a
    // baseline from an older set of notes opened in this window.
    review.baseline=Object.fromEntries(pieces.map(p=>[p.id,p.group?[p.group,p.pose]:null]));
    review.positions=Object.fromEntries(review.checked.map(id=>[id,contacts[id].pose_id]));
    const saved={...review,inventory:pieces.map(p=>p.file),allow_additions:extend};
    downloadFile(`${extend?"extend":"review"}-${tray.tray.slice(0,8)}.json`,
                 JSON.stringify(saved,null,2)+"\n","application/json");
    dirty=false;status();toast(extend?"Use the downloaded file with the larger tray.":"Review file requested. Keep it with this tray.");
}
function validReview(r){
    if(!r||r.schema!=="sherd-fit/review-1"||r.tray!==tray.tray)return false;
    if(!Array.isArray(r.aside)||!r.aside.every(n=>names.has(n)))return false;
    for(const key of ["apart","distinct"]){
        if(!Array.isArray(r[key])||!r[key].every(pair=>Array.isArray(pair)&&pair.length===2&&pair[0]!==pair[1]&&pair.every(n=>names.has(n))))return false;
    }
    return Array.isArray(r.checked)&&r.checked.every(id=>typeof id==="string")&&r.notes&&
        typeof r.notes==="object"&&!Array.isArray(r.notes)&&Object.values(r.notes).every(v=>typeof v==="string");
}
$("import").onchange=async e=>{
    const f=e.target.files[0];if(!f)return;
    e.target.value="";
    try{
        const imported=JSON.parse(await f.text());
        if(!validReview(imported))throw new Error("This review does not match this tray and its units.");
        if(dirty&&!window.confirm("Replace the unsaved review in this window?"))return;
        const verified=[...new Set(imported.checked)].filter(id=>
            Object.hasOwn(contacts,id)&&contacts[id].pose_id===imported.positions?.[id]);
        resetChecks=imported.checked.length-verified.length;
        review={...imported,checked:verified};dirty=false;status();summary();
        toast(resetChecks?"Review loaded. Recheck joins with changed or unverified positions.":"Review loaded. Models are unchanged.");
    }catch(error){toast(error instanceof SyntaxError?"Choose a review JSON file.":error.message)}
};
function redrawInspector(){
    if(page==="assemblies"){
        const prev=$("inspector").querySelector(".detail")?.scrollTop||0;
        inspect();
        const next=$("inspector").querySelector(".detail");if(next)next.scrollTop=prev;
    }else if(page==="scans")catalogue();
    else if(page==="review")summary();
    status(true);
}
function action(name){
    if(name==="sheet"){
        const scope=page==="assemblies"?group.id:"all";
        changePage("sheet");workSheet(scope);return;
    }
    if(name==="section")return openSection();
    if(name==="help")return $("helpbox").showModal();
    if(name==="save")return save();
    if(name==="extend")return save(true);
    if(name==="added"){
        category="added";selected=join=null;search="";changePage("scans");return;
    }
    if(name==="import")return $("import").click();
    if(name==="back")return backToList();
    if(name==="loose"){
        category="unplaced";selected=join=null;search="";changePage("scans");return;
    }
    if(name==="check"){
        toggle(review.checked,join.id);
        if(checked(join))toast("Join marked as checked.");
    }else if(name==="apart"){
        pairToggle("apart",piece[join.a].file,piece[join.b].file);
        if(apart(join)&&checked(join))toggle(review.checked,join.id);
        toast(apart(join)?"Kept apart on next run.":"Separation removed.");
    }else if(name==="aside"){
        toggle(review.aside,selected.file);
        toast(review.aside.includes(selected.file)?"Set aside on next run.":"Returned to the tray.");
    }else if(name==="distinct"){
        pairToggle("distinct",selected.file,piece[selected.repeat_of].file);
        toast("Repeat decision updated for next run.");
    }else return;
    redrawInspector();
}
document.addEventListener("click",e=>{
    const b=e.target.closest("button");if(!b||b.disabled)return;
    const d=b.dataset;
    if(d.page){
        selected=join=lastSelection=null;reset();
        if(d.page==="scans"){category="all";search=""}
        changePage(d.page);
    }else if(d.group)pickGroup(d.group);
    else if(d.piece)showPiece(d.piece);
    else if(d.join){showJoin(d.join);focusInspector()}
    else if(d.filter){filter=d.filter;inspect()}
    else if(d.angle){angle=d.angle;reset();paint()}
    else if(d.action)action(d.action);
    else if(d.undo){
        const [key,index]=d.undo.split(":");
        review[key].splice(Number(index),1);redrawInspector();
    }else if(d.uncheck){toggle(review.checked,d.uncheck);redrawInspector()}
});
document.addEventListener("input",e=>{
    const id=e.target.dataset.note;
    if(!id)return;
    if(e.target.value.trim())review.notes[id]=e.target.value;
    else delete review.notes[id];
    status(true);
});
$("help").onclick=()=>action("help");
$("dismiss").onclick=()=>$("helpbox").close();
$("save").onclick=()=>save();
$("turn").oninput=e=>turn(Number(e.target.value));
$("next").onclick=()=>turn(side+1);
$("prev").onclick=()=>turn(side-1);
$("fit").onclick=()=>{reset();paint()};
$("in").onclick=()=>moveZoom(zoom*1.35);
$("out").onclick=()=>moveZoom(zoom/1.35);
$("flip").onclick=()=>{flip=!flip;reset();paint()};
$("mono").onclick=()=>{mono=!mono;join=selected=null;inspect();reset();paint()};
$("expand").onclick=()=>{
    const open=document.body.classList.toggle("wide");
    $("expand").setAttribute("aria-pressed",open);
    $("expand").title=open?"Return to review":"Expand view";
    $("expand").setAttribute("aria-label",$("expand").title);
    layout();
};
stage.onpointerdown=e=>{
    if(e.button!==0||drag)return;
    drag={x:e.clientX,y:e.clientY,side,pan:[...pan],id:e.pointerId,moved:false};
    stage.setPointerCapture(e.pointerId);
    $("hover").hidden=true;
};
stage.onpointermove=e=>{
    if(!drag){
        const id=at(e);
        if(!id){$("hover").hidden=true;return}
        const bounds=stage.getBoundingClientRect();
        const el=$("hover");
        el.textContent=id;el.hidden=false;
        el.style.left=Math.min(bounds.width-67,e.clientX-bounds.left+13)+"px";
        el.style.top=Math.max(4,e.clientY-bounds.top-34)+"px";
        return;
    }
    if(e.pointerId!==drag.id)return;
    const dx=e.clientX-drag.x,dy=e.clientY-drag.y;
    if(Math.hypot(dx,dy)>5)drag.moved=true;
    if(!drag.moved)return;
    if(zoom>1){pan=[drag.pan[0]+dx,drag.pan[1]+dy];layout();return}
    const next=drag.side+Math.round(dx/Math.max(20,stage.clientWidth/ring))*(flip?-1:1);
    if((next%ring+ring)%ring!==side||angle!=="side")turn(next);
};
stage.onpointerup=e=>{
    if(!drag||e.pointerId!==drag.id)return;
    const click=!drag.moved;drag=null;
    if(!click)return;
    const id=at(e);
    if(id&&selected?.id!==id)showPiece(id,true);
    else{join=selected=lastSelection=null;inspect();reset();paint()}
};
stage.onpointerleave=()=>$("hover").hidden=true;
stage.onlostpointercapture=stage.onpointercancel=()=>drag=null;
stage.addEventListener("wheel",e=>{
    e.preventDefault();
    const r=stage.getBoundingClientRect();
    moveZoom(zoom*Math.exp(-Math.sign(e.deltaY)*.17),[e.clientX-r.left-r.width/2,e.clientY-r.top-r.height/2]);
},{passive:false});
document.addEventListener("keydown",e=>{
    if($("helpbox").open||$("pairbox").open||page!=="assemblies"||e.altKey||e.metaKey||e.ctrlKey||e.target.closest("input,textarea,select"))return;
    if(e.key==="ArrowLeft")turn(side-1);
    else if(e.key==="ArrowRight")turn(side+1);
    else if(e.key==="+"||e.key==="=")moveZoom(zoom*1.35);
    else if(e.key==="-")moveZoom(zoom/1.35);
    else if(e.key==="Home"){reset();turn(0)}
    else if(e.key==="Escape"){
        if(document.body.classList.contains("wide"))$("expand").click();
        else backToList();
    }else return;
    e.preventDefault();
});
new ResizeObserver(layout).observe(stage);
for(const g of groups)g.viewScores=gallery.best?.[g.id];
header();changePage(page);
