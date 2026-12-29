"use strict";
// Sections are computed from the original triangles, after final placement.
// A change of view never changes a sherd's position or the section coordinates.
const pairbox=$("pairbox");
let pairSide=0, pairCut=0, pairZoom=1, points=[];
// Keep the same hues as the sherds. Darken light colours against the paper.
function sectionColour(id){
    const rgb=piece[id].colour.slice(1).match(/../g).map(x=>parseInt(x,16));
    const factor=Math.min(1,103/(rgb[0]*.21+rgb[1]*.72+rgb[2]*.07));
    return "rgb("+rgb.map(v=>Math.round(v*factor)).join(",")+")";
}
function openSection(magnification=1,atCut=null){
    if(!join||!gallery.pairs[join.id])return;
    pairSide=0;pairZoom=magnification;points=[];
    pairCut=atCut??gallery.pairs[join.id].sections.findIndex(s=>s.offset===0);
    displaySection();
    if(!pairbox.open)pairbox.showModal();
}
function cutDistance(value){
    if(Math.abs(value)<.005)return "Under 0.005 mm";
    return mm(Math.abs(value),2)+(value<0?" overlap":" gap");
}
function cutReadings(cut){
    if(!cut.samples)return "";
    const n=cut.samples.length;
    if(cut.median_mm==null)return `<span class="cut-stat">Only ${n} of 11 readings · Too few for a median</span>`;
    return `<span class="cut-stat">Median of ${n} at this cut &nbsp; <strong>${cutDistance(cut.median_mm)}</strong></span>
       <div class="pills" role="group" aria-label="Highlight a measured line">
         <button data-sample="tight" title="Least space between the facing outlines at this cut">Tightest</button>
         <button data-sample="wide" title="Most space between the facing outlines at this cut">Widest</button>
       </div>`;
}
function highlightSample(key){
    const d=gallery.pairs[join.id],samples=d.sections[pairCut].samples;
    const byGap=([,a,b],[,x,y])=>(b-a)-(y-x);
    const sorted=[...samples].sort(byGap);
    const [z,x,y]=sorted[key==="tight"?0:sorted.length-1];
    points=[{x,z,id:join.a,sample:key},{x:y,z,id:join.b}];
    // Use the closest zoom that leaves both end points inside the plot.
    pairZoom=[8,4,2,1].find(v=>Math.max(Math.abs(x),Math.abs(y))*v<.41*d.width
                                  &&Math.abs(z)*v<.24*d.width)||1;
}
function displaySection(){
    const c=join,d=gallery.pairs[c.id],cut=d.sections[pairCut];
    const list=page==="joins"?joinSequence:group.contacts;
    const pos=list.indexOf(c), n=list.length;
    $("pair-index").textContent=`Assembly ${piece[c.a].group}   ·   ${page==="joins"?"List":"Join"} ${pos+1} of ${n}`;
    $("pair-title").textContent=`${c.a} and ${c.b}`;
    $("pair-prev").disabled=pos===0;
    $("pair-next").disabled=pos===n-1;
    const iy=50-(pairSide?-1:1)*150*cut.offset/d.width;
    const control=(data,name,on)=>`<button ${data} ${pressed(on)}>${name}</button>`;
    const chooser=d.sections.map((s,k)=>control(`data-cut="${k}"`,s.offset===0?"Centre":(s.offset>0?" +":"")+mm(s.offset),k===pairCut)).join("");
    const names=[c.a,c.b].map(id=>`<div>${swatch(id)} <b>${id}</b> <span title="${esc(piece[id].file)}">${esc(piece[id].file)}</span></div>`).join("");
    const size=[1,2,5,10].filter(v=>v<=d.width*.24).pop();
    const label=(colour,id)=>`<span style="color:${colour}">━ ${id}</span>`;
    const limits=[1,2,4,8].map(z=>control(`data-scale="${z}"`,z+"×",pairZoom===z)).join("");
    $("pair-body").innerHTML=`
        <div class="pair-names">${names}</div>
        <div class="pair-grid">
          <div>
            <div class="row pair-row"><h3>Two sherds</h3>
                <div class="pills">${control('data-face="0"',"Side 1",!pairSide)}${control('data-face="1"',"Side 2",pairSide)}</div></div>
            <div class="pair-photo">
              <img src="${d.images[pairSide]}" alt="${c.a} and ${c.b} in their assembled positions">
              <span class="cutmark" style="top:${iy}%"></span>
              <div class="minibar" style="width:${100*size/d.width}%"><span>${size} mm</span></div>
            </div>
            <p class="subtle">The dashed line marks the cut through both scans. Only this pair is shown.</p>
          </div>
          <div>
            <div class="row pair-row"><h3>Cross-section</h3><div class="pills">${limits}</div></div>
            <div class="chart">
              <canvas id="section-lines" width="1080" height="640" role="img" aria-label="Cut through ${c.a} and ${c.b} in matching colours, millimetres"></canvas>
              <div class="legend">${label(sectionColour(c.a),c.a)}${label(sectionColour(c.b),c.b)}<span>mm</span></div>
            </div>
            <div class="reading"><output id="reading"></output>
              <button id="save-reading" class="textbutton" hidden>Add to note</button>
              <button id="clear-reading" class="textbutton" hidden>Clear</button></div>
          </div>
        </div>
        <div class="cut-controls"><span>Along the join</span><div class="pills">${chooser}</div>${cutReadings(cut)}</div>
        <div class="pair-values"><div>${c.area_mm2==null?"Contact length":"Contact area"}<strong>${contactSize(c,2)}</strong></div>${[["Signed separation",c.signed_gap_mm],["Gap variation",c.gap_spread_mm],["Wall step",c.wall_step_mm]].map(([k,v])=>`<div>${k}<strong>${mm(v,2)}</strong></div>`).join("")}</div>
        <div class="pair-bottom"><span class="subtle">${unusual(c)?esc(linkHint(c))+" ":"Estimates across the measured contact. "}A negative separation indicates local overlap.</span>
          <div class="buttons"><button class="secondary" id="pair-mark" ${pressed(checked(c))}>${svg("check")}${checked(c)?"Checked":"Mark checked"}</button>
          <button class="caution" id="pair-apart" ${pressed(apart(c))}>${apart(c)?"Undo separation":"Keep apart"}</button></div></div>`;
    ruler(cut,d.width/pairZoom);
    $("pair-mark").onclick=()=>{action("check");displaySection();$("pair-mark").focus()};
    $("pair-apart").onclick=()=>{action("apart");displaySection();$("pair-apart").focus()};
}
// Work in true section millimetres, including when a browser letterboxes
// the canvas. Point picking projects onto a segment of the original cut.
function nearest(cut,x,z,limit){
    let best=null;
    for(const [index,lines] of cut.lines.entries()){
        for(let k=0;k<lines.length;k+=4){
            const a=lines[k]/1000,b=lines[k+1]/1000;
            const u=lines[k+2]/1000-a,v=lines[k+3]/1000-b;
            const f=Math.min(1,Math.max(0,((x-a)*u+(z-b)*v)/(u*u+v*v||1)));
            const px=a+f*u,pz=b+f*v,d=Math.hypot(px-x,pz-z);
            if(d<limit){best={x:px,z:pz,id:index?join.b:join.a};limit=d}
        }
    }
    return best;
}
function ruler(cut,span){
    const canvas=$("section-lines"),p=canvas.getContext("2d"),w=canvas.width,h=canvas.height;
    const scale=(w-90)/span, side=pairSide?-1:1;
    const position=pt=>[w/2+pt.x*scale,h/2-side*pt.z*scale];
    const [a,b]=points;
    const distance=b?(a.sample?cutDistance(b.x-a.x):mm(Math.hypot(a.x-b.x,a.z-b.z),2)):"";
    const near=a?.sample==="tight"?"Tightest":a?.sample==="wide"?"Widest":"";
    for(const button of pairbox.querySelectorAll("[data-sample]")){
        button.setAttribute("aria-pressed",String(button.dataset.sample===a?.sample));
    }
    const text=$("reading");
    text.textContent=near?`${near} · ${distance}`:b?`${distance} · ${a.id} to ${b.id}`:a?`First point on ${a.id}. Pick the second point.`:"Choose two points on the outlines to measure.";
    $("clear-reading").hidden=!a;
    $("save-reading").hidden=!b;
    $("clear-reading").onclick=()=>{points=[];ruler(cut,span)};
    $("save-reading").onclick=()=>{
        const number=x=>(Math.abs(x)<.005?0:x).toFixed(2);
        const place=pt=>`${pt.id} (${number(pt.x)}, ${number(pt.z)})`;
        const label=cut.offset===0?"Centre cut":`Cut ${mm(cut.offset,2)}`;
        const source=near?`${near} of ${cut.samples.length} · `:"";
        const note=`${label} · ${source}${distance} between ${place(a)} and ${place(b)} in mm · pose ${join.pose_id.slice(0,8)}`;
        const old=review.notes[join.id]||"";
        if(!old.split("\n").includes(note))review.notes[join.id]=[old,note].filter(Boolean).join("\n");
        status(true);
        if(page==="assemblies")inspect();
        text.textContent=`${distance} added to the join note.`;
        $("save-reading").hidden=true;
    };
    function draw(){
        p.clearRect(0,0,w,h);
        drawSection(cut,span);
        p.save();
        p.beginPath();p.rect(58,12,w-70,h-65);p.clip();
        if(b){
            p.beginPath();p.moveTo(...position(a));p.lineTo(...position(b));
            p.strokeStyle="#fff";p.lineWidth=8;p.stroke();
            p.strokeStyle="#122e27";p.lineWidth=4;p.setLineDash([10,6]);p.stroke();
        }
        p.setLineDash([]);
        for(const pt of points){
            p.beginPath();p.arc(...position(pt),9,0,2*Math.PI);
            p.fillStyle="#fff";p.fill();
            p.strokeStyle=sectionColour(pt.id);p.lineWidth=5;p.stroke();
        }
        p.restore();
    }
    draw();
    canvas.onclick=e=>{
        const r=canvas.getBoundingClientRect(),size=Math.min(r.width/w,r.height/h);
        const x=(e.clientX-r.left-r.width/2)/size,y=(e.clientY-r.top-r.height/2)/size;
        if(x<58-w/2||x>w/2-12||y<12-h/2||y>h/2-53)return;
        const hit=nearest(cut,x/scale,-side*y/scale,14/(size*scale));
        if(!hit){text.textContent="Select a coloured outline. Zoom in for a closer view.";return}
        if(points.length===2)points=[];
        points.push(hit);
        ruler(cut,span);
    };
}
function drawSection(cut,span){
    const canvas=$("section-lines"),p=canvas.getContext("2d");
    p.save();
    const w=canvas.width,h=canvas.height, scale=(w-90)/span;
    const grids=[.1,.2,.5,1,2,5,10];
    const tick=grids.find(v=>v*scale>=107)||10;
    p.font='25px "Segoe UI",sans-serif';
    p.textAlign="center";p.textBaseline="middle";
    const grid=(x1,y1,x2,y2,k)=>{
        p.lineWidth=k===0?2.6:1.5;p.strokeStyle=k===0?"#b1c3bb":"#e1e4dc";
        p.beginPath();p.moveTo(x1,y1);p.lineTo(x2,y2);p.stroke();
    };
    const format=n=>Number(n.toFixed(2)).toString();
    for(let k=-10;k<=10;k++){
        const v=k*tick, u=w/2+v*scale,y=h/2-v*scale;
        p.fillStyle="#63716b";
        if(u>=53&&u<=w-31){
            grid(u,12,u,h-53,k);p.fillText(format(v),u,h-23);
        }
        if(y>=23&&y<h-60){
            grid(58,y,w-12,y,k);p.fillText(format(pairSide?-v:v),28,y);
        }
    }
    p.beginPath();p.rect(58,12,w-70,h-65);p.clip();
    const side=pairSide?-1:1;
    for(let i=0;i<2;i++){
        p.lineWidth=4.8;p.lineCap="round";p.strokeStyle=sectionColour(i?join.b:join.a);
        const seg=cut.lines[i];
        p.beginPath();
        for(let u=0;u<seg.length;u+=4){
            p.moveTo(w/2+seg[u]*scale/1000,h/2-side*seg[u+1]*scale/1000);
            p.lineTo(w/2+seg[u+2]*scale/1000,h/2-side*seg[u+3]*scale/1000);
        }
        p.stroke();
    }
    p.restore();
}
function stepSection(delta){
    if(page==="joins"){
        const next=joinSequence[joinSequence.indexOf(join)+delta];
        if(next)openFromTable(next,tableColumn);
        return;
    }
    const list=group.contacts;
    const next=list[list.indexOf(join)+delta];
    if(!next)return;
    const previous=lastSelection;
    showJoin(next.id);
    if(previous&&[join.a,join.b].includes(previous.id))lastSelection=previous;
    inspect();
    openSection();
    pairbox.scrollTop=0;
}
$("pair-close").onclick=()=>pairbox.close();
$("pair-prev").onclick=()=>stepSection(-1);
$("pair-next").onclick=()=>stepSection(1);
pairbox.addEventListener("click",e=>{
    const b=e.target.closest("button");
    if(!b)return;
    if(b.dataset.face!=null)pairSide=Number(b.dataset.face);
    else if(b.dataset.sample!=null)highlightSample(b.dataset.sample);
    else if(b.dataset.cut!=null){
        if(pairCut!==Number(b.dataset.cut))points=[];
        pairCut=Number(b.dataset.cut);
    }
    else if(b.dataset.scale!=null)pairZoom=Number(b.dataset.scale);
    else return;
    const [key,value]=Object.entries(b.dataset)[0];
    displaySection();
    pairbox.querySelector(`[data-${key}="${value}"]`).focus({preventScroll:true});
});
pairbox.addEventListener("keydown",e=>{
    if(e.key==="ArrowLeft"||e.key==="ArrowRight"){
        e.preventDefault();stepSection(e.key==="ArrowLeft"?-1:1);
    }
});
pairbox.addEventListener("close",()=>{
    if(page==="joins")return resumeTable();
    document.querySelector(".inspect-section")?.focus({preventScroll:true});
});
if(startJoin&&group&&group.id===startGroup&&group.contacts.some(c=>c.id===startJoin)){
    showJoin(startJoin);
    openSection(4);
}
