"use strict";
// Carry the on-screen inventory, current notes and checking order to the bench.
// The sheet can be read and navigated offline even without a printer.
function workSheet(scope){
    const box=$("sheet");
    const options=[["all","Whole tray"],...groups.map(g=>[g.id,"Assembly "+g.id])];
    if(loose.length)options.push(["loose","Unplaced"]);
    box.innerHTML=`<div class="row sheet-tools"><h2 class="hero">Bench sheet</h2>
        <div class="filterbox">
            <select id="sheet-which" aria-label="Sheet contents">${options.map(([id,label])=>
                `<option value="${id}">${label}</option>`).join("")}</select>
            <button id="sheet-print" class="primary">Print / Save PDF</button>
        </div></div>
        <p class="sheet-hint">Select a sherd to locate it, or a neighbour to inspect the join. Printing includes current notes and decisions.</p>
        <div id="paper"></div>`;
    const pick=$("sheet-which");
    pick.value=scope;
    pick.onchange=()=>sheetPages(pick.value);
    sheetPages(scope);
    box.scrollTop=0;
    $("sheet-print").onclick=async()=>{
        const images=$$("#paper img");
        await Promise.all(images.map(i=>i.decode().catch(()=>{})));
        window.print();
    };
}
function sheetPages(scope){
    const pages=groups.filter(g=>scope==="all"||scope===g.id).map(g=>sheetSection(g));
    if(loose.length&&(scope==="all"||scope==="loose"))pages.push(sheetSection(null));
    $("paper").innerHTML=pages.join("");
}
function sheetSection(g){
    const items=g?g.members.map(id=>piece[id]):loose;
    const title=g?"Assembly "+g.id:"Unplaced";
    const links=g?g.contacts:[];
    const count=links.filter(c=>attention(c)&&!checked(c)).length;
    const stats=g?`${units(items.length,"sherd")} · ${links.filter(checked).length} of ${links.length} joins checked · ${count} priority`:
        `${units(items.length,"scan")} · ${items.filter(p=>p.repeat_of).length} possible repeats`;
    const images=g?[[0,"Side"],[ring/2,"Reverse"],[ring,"Top"]].map(([i,label])=>
        `<figure><img alt="${label} of ${g.id}" src="${gallery.views[g.id][i].picture}"><figcaption>${label}</figcaption></figure>`).join(""):"";
    const rows=items.map(p=>{
        const nearby=links.filter(c=>c.a===p.id||c.b===p.id);
        const related=nearby.map(c=>{
            const other=c.a===p.id?c.b:c.a;
            const flag=apart(c)?"×":checked(c)?"✓":attention(c)?"!":"";
            return `<button data-join="${c.id}" class="neighbour${flag==="!"||flag==="×"?" urgent":""}">${flag} ${other}</button>`;
        }).join(" ");
        const excluded=review.aside.includes(p.file);
        const where=p.repeat_of?`Check against ${p.repeat_of}`:esc(p.status);
        const marks=[excluded?"Set aside on next fit":"",...review.distinct.filter(pair=>pair.includes(p.file))
            .map(pair=>"Distinct from "+names.get(pair.find(n=>n!==p.file)))].filter(Boolean);
        const notes=nearby.filter(c=>c.a===p.id&&review.notes[c.id]).map(c=>c.b+" · "+review.notes[c.id]);
        if(Object.hasOwn(review.notes,p.id))notes.unshift(review.notes[p.id]);
        return `<tr><td><button data-piece="${p.id}"><img alt="" src="${gallery.thumbs[p.id]}">
           <span><strong>${swatch(p.id)} ${p.id}</strong><br>${esc(p.file)}</span></button></td>
           <td>${g?related:where}${marks.map(s=>`<div class="urgent">${esc(s)}</div>`).join("")}</td>
           <td>${notes.map(s=>`<div>${esc(s)}</div>`).join("")}</td></tr>`;
    }).join("");
    const memberFiles=new Set(items.map(p=>p.file));
    const records=review.apart.filter(pair=>pair.some(n=>memberFiles.has(n))).map(pair=>pair.map(n=>names.get(n)).join(" and "));
    const archived=Object.entries(review.notes).filter(([id])=>!Object.hasOwn(contacts,id)&&items.some(p=>id.startsWith(p.id+"-")));
    return `<article class="sheet-page">
        <div class="row"><div class="eyebrow">Sherd Fit &nbsp; / &nbsp; ${esc(tray.title)}</div><span class="meta">Tray ${tray.tray.slice(0,12)}</span></div>
        <div class="row paper-title"><h2 class="hero">${title}</h2><span>${stats}</span></div>
        ${g?`<div class="paper-views">${images}</div><p class="key"><b>!</b> Priority &nbsp; ✓ Checked &nbsp; × Keep apart &nbsp; · &nbsp; Join notes appear beside the lower ID.</p>`:""}
        ${records.length?`<p class="urgent">Keep apart on the next fit &nbsp; ${esc(records.join(", "))}</p>`:""}
        <table><thead><tr><th>Scan and filename</th><th>${g?"Neighbours":"Status"}</th><th>Observations</th></tr></thead><tbody>${rows}</tbody></table>
        ${archived.map(([id,s])=>`<p>Earlier join ${esc(id)} &nbsp; ${esc(s)}</p>`).join("")}
        <div class="sheet-foot">Proposed assembly · Images scaled to fit · Check against the physical pieces</div>
    </article>`;
}
