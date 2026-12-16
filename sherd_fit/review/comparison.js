"use strict";
// Both images in each pair were rendered in one world frame. Switching the
// view swaps the two images together. No changes here modify the new fit.
const comparison=gallery.comparison;
let pairView=0, diffIndex=0;
function compareFits(){
    const box=$("changes");
    const c=comparison, changes=c.changed;
    const same=c.same.map(p=>p.before===p.after?p.after:p.before+" → "+p.after).join(", ");
    const idButton=id=>`<button class="textbutton" data-piece="${id}" title="${esc(piece[id].file)}">${id}</button>`;
    const list=(caption,ids)=>ids?.length?`<div><strong>${caption}</strong> ${ids.map(idButton).join(" ")}</div>`:"";
    const changesByScan=[
        list("No longer placed",c.released),
        list("Previously loose, now placed",c.seated),
        added.length?`<div><button class="textbutton" data-action="added">New scans ↗</button> ${added.filter(p=>p.group).length} of ${added.length} placed</div>`:""
    ].join("");
    const intro=`<div class="row"><h2 class="hero">Compare fits</h2>
        <span class="subtle">${c.earlier} earlier · ${c.current} current ${c.current===1?"assembly":"assemblies"}</span></div>
        ${changesByScan?`<div class="diff-counts">${changesByScan}</div>`:""}`;
    const stable=same?`<p class="unchanged">Same pieces with less than 0.01 mm movement relative to the largest sherd &nbsp; · &nbsp; ${same}</p>`:"";
    if(!changes.length){
        box.innerHTML=intro+`<div class="panel diff-card"><h3>No change in assembly positions</h3>
            ${stable||"<p>Both fits left every sherd unplaced.</p>"}</div>`;
        return;
    }
    const row=changes[diffIndex],left=row.views[pairView][0],right=row.views[pairView][1];
    const move=Object.entries(row.motion).sort((a,b)=>b[1]-a[1]);
    const option=(p,i)=>`<option value="${i}" ${i===diffIndex?"selected":""}>${p.before||"New"} → ${p.after||"Separated"}</option>`;
    const view=["Side","Reverse","Top","Base"].map((label,i)=>
        `<button data-view="${i}" ${pressed(i===pairView)}>${label}</button>`).join("");
    const photo=(title,group,src,ids,tone)=>`<div class="diff-photo ${tone}">
        <h3>${title} &nbsp; · &nbsp; ${group?group+" &nbsp; / &nbsp; "+units(row.shared+ids.length,"sherd"):"No corresponding assembly"}</h3>
        ${src?`<img src="${src}" alt="${title} ${group}">`:'<div class="empty">No assembly in this fit</div>'}
        <div class="delta">${ids.length?`<strong>Only in this group</strong> ${ids.map(idButton).join(" ")}`:""}</div>
        </div>`;
    box.innerHTML=intro+`<div class="diff-card panel">
      <div class="row diff-tools">
        <div class="row">
        ${changes.length>1?`<label>Comparison &nbsp;<select id="which-fit">${changes.map(option).join("")}</select></label>
          <span class="subtle">${diffIndex+1} of ${changes.length}</span>`:""}
        ${row.anchor?`<span>${idButton(row.anchor)} held still &nbsp; · &nbsp; ${row.shared} in both</span>`:""}
        </div>
        <div class="pills">${view}</div>
      </div>
      <div class="diff-images">${photo("Earlier",row.before,left,row.before_only,"past")}
                              ${photo("Current",row.after,right,row.after_only,"present")}</div>
      <div class="row diff-link"><span>
        ${move.length?`Largest movement of a shared sherd &nbsp; · &nbsp; ${idButton(move[0][0])}
        &nbsp; ${move[0][1]<.005?"under 0.01 mm":mm(move[0][1],2)}`:""}
      </span>
      ${row.after?`<button class="secondary" data-group="${row.after}">Inspect ${row.after} →</button>`:""}
      </div>
      <p class="subtle">Shared sherds are sand coloured. Orange marks pieces only in the earlier group and green only in the current one.
      ${row.anchor?"Both views use the same scale and camera. Movement is the largest shift of a scan vertex relative to the fixed sherd.":""}
      A split or merge can appear in more than one comparison. Choose a sherd ID to see where it is now.</p>
      ${stable}
    </div>`;
    if($("which-fit"))$("which-fit").onchange=e=>{
        diffIndex=Number(e.target.value);pairView=0;compareFits();$("which-fit").focus({preventScroll:true});
    };
    for(const b of box.querySelectorAll("[data-view]"))b.onclick=()=>{
        pairView=Number(b.dataset.view);compareFits();
        box.querySelector(`[data-view="${pairView}"]`).focus({preventScroll:true});
    };
}
if(comparison&&location.hash==="#compare"){
    pairView=2;
    changePage("changes");
}
