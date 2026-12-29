"use strict";
// Compare measured cuts in a whole tray. Keep a fixed snapshot while
// inspecting so a check mark cannot move the next join under the cursor.
let joinSequence=[], tableColumn="centre", joinOrder="low", joinDirection=1;
const cutIndex=new Map();
for(const c of allJoins){
    const cuts=gallery.pairs?.[c.id]?.sections||[];
    const usable=cuts.filter(s=>s.median_mm!=null).sort((a,b)=>a.median_mm-b.median_mm);
    const centre=cuts.find(s=>s.offset===0);
    const name=piece[c.a].group;
    const text=[name,c.id,c.a,c.b,piece[c.a].file,piece[c.b].file].join(" ").toLowerCase();
    cutIndex.set(c,{cuts,centre,name,text,impact:c.smaller_side||0,low:usable[0],
                    high:usable.at(-1),count:usable.length,missing:cuts.find(s=>s.median_mm==null)});
}
const joinTab=document.querySelector('[data-page="joins"]');
joinTab.hidden=!allJoins.length||!allJoins.every(c=>cutIndex.get(c).centre?.samples);
const linkCheck=tray.link_review;
const testedLinks=new Set(linkCheck?.tested||[]);
if(linkCheck?.tested){
    $("join-filter").querySelector('[value="unusual"]').hidden=false;
}
function linkReviewNote(scope){
    const note=$("link-review");
    note.hidden=!linkCheck||(!["only","unusual"].includes(scope)&&!(scope==="all"&&unusualLinks.size));
    if(note.hidden)return;
    const shape=linkCheck.shape;
    const gapNote=linkCheck.comparable<linkCheck.minimum
        ?`Gap and wall step need ${linkCheck.minimum} comparable joins. Only ${linkCheck.comparable} are available.`
        :`Gap and wall step compared against ${linkCheck.comparable} joins.`;
    const shapeNote=!shape?"":shape.reference<shape.minimum
        ?` Thickness and break angle need ${shape.minimum} measured joins with a second path. Only ${shape.reference} are available.`
        :` Thickness and break angle compared against ${shape.reference} joins with a second path.`;
    const count=linkCheck.tested
        ?`${unusualLinks.size} of ${testedLinks.size} sole links flagged across the tray.`
        :"No checks available.";
    note.textContent=`Unusual fit · ${count} ${gapNote}${shapeNote} A worn break can trigger a warning. Other joins can still be wrong.`;
}
function joinMatches(c,scope,search){
    const row=cutIndex.get(c);
    if(!search.every(s=>row.text.includes(s)))return false;
    if(scope==="open")return !checked(c);
    if(scope==="checked")return checked(c);
    if(scope==="priority")return attention(c)&&!checked(c);
    if(scope==="unusual")return unusual(c);
    if(scope==="only")return row.impact>0;
    if(scope==="missing")return !!row.missing;
    return true;
}
function compareJoins(a,b){
    const left=cutIndex.get(a),right=cutIndex.get(b);
    let order;
    if(joinOrder==="name")order=left.name.localeCompare(right.name);
    else if(joinOrder==="impact")order=left.impact-right.impact;
    else if(joinOrder==="count")order=left.count/left.cuts.length-right.count/right.cuts.length;
    else{
        const x=left[joinOrder]?.median_mm,y=right[joinOrder]?.median_mm;
        if((x==null)!==(y==null))return x==null?1:-1;
        order=(x??0)-(y??0);
    }
    return order*joinDirection||a.id.localeCompare(b.id);
}
function joinCells(c){
    const r=cutIndex.get(c);
    const state=apart(c)?"Keep apart":checked(c)?"Checked":attention(c)?"Priority":"";
    const support=r.impact?`Only link · ${c.smaller_side} + ${c.larger_side}`:c.inspect[0]||"Alternate path";
    const jump=(column,info,label)=>`<button data-jump="${c.id}" data-column="${column}"
        aria-label="${c.a} and ${c.b}, ${info}">${label}</button>`;
    const reading=(key,description)=>{
        const s=r[key];
        if(!s)return "<td>—</td>";
        const value=s.median_mm, label=value==null?"Too few lines":cutDistance(value);
        return `<td>${jump(key,description+", "+label,label)}</td>`;
    };
    const count=`${r.count} of ${r.cuts.length}`;
    const missing=r.missing?jump("missing",count+" cuts, inspect missing reading",count):count;
    return `<tr>
        <th scope="row"><button data-join="${c.id}" title="Open in assembly ${r.name}">${c.a} · ${c.b}</button>
          <small>${r.name}${state?" · "+state:""}${review.notes[c.id]?" · Note":""}</small>
          ${unusual(c)?'<small><strong>Unusual fit</strong></small>':""}
          <small class="short-cuts">${r.impact?esc(support)+"<br>":""}${r.missing?missing+" cuts":""}</small></th>
        <td>${esc(support)}</td>${reading("low","least space")}${reading("centre","centre")}${reading("high","most space")}
        <td>${missing}</td>
    </tr>`;
}
function joinTable(){
    const scope=$("join-filter").value;
    linkReviewNote(scope);
    const search=$("join-search").value.trim().toLowerCase().split(/\s+/);
    joinSequence=allJoins.filter(c=>joinMatches(c,scope,search)).sort(compareJoins);
    for(const b of $$("#joins [data-order]")){
        const current=b.dataset.order===joinOrder;
        if(current)b.parentNode.setAttribute("aria-sort",joinDirection===1?"ascending":"descending");
        else b.parentNode.removeAttribute("aria-sort");
    }
    $("join-count").textContent=`${joinSequence.length} of ${allJoins.length} joins · ${joinSequence.filter(checked).length} checked here`;
    $("join-rows").innerHTML=joinSequence.map(joinCells).join("");
    $("no-joins").hidden=joinSequence.length>0;
    $("save-cuts").disabled=joinSequence.length===0;
}
function openFromTable(c,column){
    tableColumn=column;join=c;
    const r=cutIndex.get(c),cut=r[column]??r.centre;
    openSection(2,r.cuts.indexOf(cut));
    pairbox.scrollTop=0;
}
function resumeTable(){
    const last=join, index=joinSequence.indexOf(last);
    join=null;
    joinTable();
    const c=joinSequence.includes(last)?last:joinSequence[Math.min(index,joinSequence.length-1)];
    const focus=c&&($$(`#join-rows [data-jump="${c.id}"][data-column="${tableColumn}"]`).find(el=>el.offsetWidth)||
                    $("join-rows").querySelector(`[data-join="${c.id}"]`));
    (focus||$("join-filter")).focus();
}
$("join-filter").onchange=joinTable;
$("join-search").oninput=joinTable;
$("joins").addEventListener("click",e=>{
    const b=e.target.closest("button");
    if(!b)return;
    const {order,jump,column}=b.dataset;
    if(order){
        joinDirection=order===joinOrder?-joinDirection:(order==="high"||order==="impact"?-1:1);
        joinOrder=order;joinTable();
    }else if(jump)openFromTable(contacts[jump],column);
});
$("save-cuts").onclick=()=>{
    // Only generated IDs, numbers and flags. Do not export user text into spreadsheet cells.
    const lines=["assembly,a,b,cut_mm,paired_lines,median_mm,least_mm,most_mm,only_link,smaller_side,checked,keep_apart,unusual_fit"];
    const digits=v=>v==null?"":v.toFixed(4);
    for(const c of joinSequence){
        const row=cutIndex.get(c);
        for(const cut of row.cuts){
            const values=(cut.samples||[]).map(([,a,b])=>b-a);
            const low=cut.median_mm==null?null:Math.min(...values);
            const high=cut.median_mm==null?null:Math.max(...values);
            lines.push([row.name,c.a,c.b,cut.offset,values.length,digits(cut.median_mm),
                        digits(low),digits(high),!!row.impact,row.impact||"",checked(c),apart(c),
                        testedLinks.has(c.id)?unusual(c):""].join(","));
        }
    }
    downloadFile(`cuts-${tray.tray.slice(0,8)}.csv`,lines.join("\r\n")+"\r\n","text/csv;charset=utf-8");
};
if(startGroup==="joins"&&!joinTab.hidden)changePage("joins");
