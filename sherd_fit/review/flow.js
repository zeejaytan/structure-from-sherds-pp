"use strict";
// Limited to the local report. No weights or Python needed for inspection.
function flowReview(){
    const evidence=tray.flow, pack=gallery.flow;
    if(!evidence)return;
    const root=$("model-checks"), canTurn=Boolean(pack?.binary);
    const names=Object.keys(evidence.models);
    const nameOf=m=>m.toUpperCase().replace("-LORA"," + LoRA");
    const contextName=(id,method)=>method==="moca"?"MOCA group":({
        "standard":"Loose sherds", "local":"Local group", "sorted":"MOCA-guided group",
        "local-sections":"Local sections", "standard-sections":"Fitted sections",
        "standard-free":"Free reference", "local-free":"Local · free reference",
        "standard-garf-centred":"GARF centre estimate"
    })[id]||id||"Loose sherds";
    // A seed can cover many overlapping windows. Trace the movement itself:
    // P_a * T_(a<-b) must equal P_b in the very same observation.
    const matchedRuns=new WeakMap();
    function origin(row,method){
        const v=row.support[method];
        if(!v?.pose)return -1;
        if(matchedRuns.has(v))return matchedRuns.get(v);
        const index=evidence.observations.findIndex(r=>{
            if(r.method!==method||r.seed!==v.seed||
               (row.state==="control"&&r.context?.endsWith("-sections")))return false;
            const a=r.poses[row.a], b=r.poses[row.b];
            if(!a||!b)return false;
            for(let i=0;i<3;i++)for(let j=0;j<4;j++){
                let z=0;
                for(let k=0;k<4;k++)z+=a[i][k]*v.pose[k][j];
                if(!(Math.abs(z-b[i][j])<1e-5))return false;
            }
            return true;
        });
        matchedRuns.set(v,index);
        return index;
    }
    const entries=[...evidence.held,...evidence.contacts];
    const conflicts=evidence.conflicts||[];
    const informed=model=>model.fixed_units?
        `<strong>${model.fixed_units}</strong><span>moving units · internal joins excluded</span>`:
        `<strong>${model.matched} <small>/ ${evidence.initial_joins}</small></strong>
         <span>control joins near a prediction</span>`;
    const summary=Object.entries(evidence.models).map(([method,model])=>
        `<div><b>${esc(nameOf(method))}</b>${informed(model)}
         <small>${units(model.seeds.length,"seed")} · ${units(model.windows,"run")} · ${model.starts} poses checked</small></div>`).join("");
    const state={control:"Control",added:"Added",review:"For review"};
    const groupLink=id=>`<button class="flow-scan" data-piece="${id}" title="${esc(piece[id].file)}">${id}</button>`;
    function inspection(row){
        const report=row.inspection;
        if(!report)return "";
        const scope=report.layout?.startsWith("flow-context-")?"With neighbours":"Trial";
        const alerts=report.warnings.map(hit=>{
            const label=hit.status==="inside"?"Overlap":"Possible overlap";
            const section=piece[hit.first]?.group;
            const prior=section&&section===piece[hit.second]?.group?" within "+section:"";
            const distance=Number.isFinite(hit.clearance_mm)?
                " ("+hit.clearance_mm.toFixed(2)+" mm local distance)":"";
            return `${label} at ${hit.first} + ${hit.second}${prior}${distance}`;
        });
        if(report.skipped)alerts.push(`${units(report.skipped,"pair")} with open or inconsistent scans`);
        if(report.folded?.length)alerts.push("Folded surfaces limit the check on "+report.folded.join(", "));
        const text=alerts.length?alerts.join(". "):"No overlap warning";
        return `${scope} · ${text}.`;
    }
    function warning(row){
        const check=row.inspection;
        if(!check)return "";
        const colour=check.warnings.length||check.skipped||check.folded?.length?"flow-caution":"";
        return `<small class="${colour}">${esc(inspection(row))}</small>`;
    }
    function combined(row,index){
        const n=index+1, count=row.members.length;
        const extra=count-row.start.length;
        const start=row.start.length===1?row.start[0]:piece[row.start[0]].group;
        const spanning=row.links.map(ref=>{
            const [kind,k]=ref.split("-");
            if(kind==="seat"){
                const s=evidence.seats[+k-1];
                return s.piece+" against "+s.contacts.map(c=>c.neighbour).join(", ");
            }
            const x=evidence.held[+k-1];
            return x.a+" + "+x.b;
        }).join(" · ");
        return `<article class="flow-seat"><img src="${gallery.thumbs[row.start[0]]}" alt="">
        <div><strong>Combined trial ${n} · ${units(count,"sherd")}</strong>
        <p>Start with ${esc(start)}. Try ${units(extra,"more sherd")} in place. At least ${row.min_starts} starts support each connection.</p>
        <p>${esc(spanning)}</p>
        ${warning(row)}
        <small>Separate trial flow-group-${n} · the saved assembly is unchanged</small></div>
        ${canTurn?`<button class="secondary" data-combined="${index}">Try together</button>`:""}</article>`;
    }
    function seat(row,index){
        const n=index+1;
        const lengths=row.contacts.map(x=>x.length_mm.toFixed(1)).join(", ");
        const neighbours=row.contacts.map(c=>c.neighbour).join(", ");
        return `<article class="flow-seat"><img src="${gallery.thumbs[row.piece]}" alt="">
        <div><strong>Try ${row.piece} against ${neighbours}</strong>
        <p>Break lengths in mm are ${lengths}. Starting from each break gave a maximum difference of ${row.convergence_mm.toFixed(3)} mm. This measures repeatability. Accuracy is unknown.</p>
        ${warning(row)}
        <small>Unplaced in the fit · separate trial flow-seat-${n}</small></div>
        ${canTurn?`<button class="secondary" data-seat="${index}">Try in 3D</button>`:""}</article>`;
    }
    root.innerHTML=`<div class="flow-body">
      <div class="flow-heading"><div><h2 class="hero">Model checks</h2>
      <p>${evidence.mode==="audit"?"Audit only. The geometry fit is unchanged.":`Started with ${evidence.initial_placed} sherds and ${units(evidence.initial_joins,"join")}. Added ${units(evidence.added_joins,"contact")} after checking the scans.`}</p></div>
      <div class="flow-switch"><button aria-pressed="true" data-mode="links">Contacts</button><button aria-pressed="false" data-mode="runs">Model runs</button></div></div>
      ${pack?.notice?`<p class="flow-note">${esc(pack.notice)}</p>`:""}
      <div id="flow-links">
        <div class="flow-summary">${summary}</div>
        <details class="flow-key"><summary>How to read the movements</summary>
        <p>Control joins come from the ordinary fit. An added contact passed the assembly checks. Pairs for review remain outside the assembly. A suggestion is near if the relative movement is within 5 mm and 10° of the fitted pose. This is agreement between methods. Only a physical check can confirm a join.</p>
        <p>In a whole-section run the network sees previously fitted sherds as one unit. Their internal joins are inputs. They are excluded from agreement counts. Otherwise each active sherd moves individually.</p>
        <p>For a review pair, the gap is the signed separation across the break. A negative value suggests penetration. The step is the offset between adjacent wall surfaces. Both are medians in mm. Even a very small gap can occur at the wrong position. Choose Neighbours to see any attached sections in place.</p>
        <p>Combined trials link at least three separate units. For each connection at least two starts of one model agree with the measured fit. A trial with several breaks on one section takes priority. We check additional links for agreement and inspect the full group for overlap. Small position errors can accumulate across several joins. Confirm each break separately.</p>
        <p>Overlap warnings use the original triangles in the widest available trial, including neighbours. The test looks for a point at least 0.35 mm inside both closed scans. Open, inconsistent or folded surfaces can give only partial evidence. Small overlaps can escape the check.</p>
        <p>We hold each sherd still in turn, measure how far the other surface moves and report the larger root mean square distance. Millimetres and degrees describe the same closest prediction. A seed starts one random draw. Overlapping groups count once per seed. Open the run under a movement to see the sherds the model saw together. For an extended search, a contact inside a section can earn agreement only from the loose sherds. The same seed can still give different results on different hardware.</p></details>
        ${conflicts.length?`<details class="flow-key"><summary>Set aside for overlap · ${units(conflicts.length,"pair")}</summary>
          <p>The proposed break could meet in isolation. With the other sherds attached, sampled clay occupies the same space. The sections stay apart.</p>
          ${conflicts.map(x=>`<p>Trying ${x.pair.join(" + ")} would overlap ${x.collision.join(" and ")}.</p>`).join("")}
          </details>`:""}
        ${(evidence.combinations||[]).map(combined).join("")}
        ${evidence.combination_holds?.length?`<details class="flow-key"><summary>Combined trials set aside · ${evidence.combination_holds.length}</summary>
          ${evidence.combination_holds.map(r=>`<p>${esc(r.members.join(", "))} · ${({overlap:"Overlap warning",open:"Incomplete surface check",separation:"A separation would be reversed",disagreement:"Repeated positions disagree"})[r.reason]}${warning(r)}</p>`).join("")}</details>`:""}
        ${(evidence.seats||[]).map(seat).join("")}
        <div class="flow-tools"><h3 id="flow-total"></h3>
          <select id="flow-filter" aria-label="Contact type"><option value="">All contacts</option>
            <option value="review">For review</option><option value="added">Added</option>
            <option value="control">Control</option><option value="near">Near a prediction</option>
            <option value="repeated">Review · repeated</option>
            <option value="warnings">Review · overlap warning</option>
            <option value="partial">Review · incomplete check</option></select>
          <input id="flow-find" type="search" aria-label="Search by sherd or filename" placeholder="Sherd or filename"></div>
        <div id="flow-list"></div>
      </div>
      <div id="flow-runs" hidden>
        <p class="flow-note">These are model proposals. A MOCA group may contain pieces from different vessels. A GARF or TORA window is a set of pieces tested together. Neither establishes a join.</p>
        <div class="flow-tools"><h3 id="run-total"></h3>
          <select id="run-model" aria-label="Model">${names.map(m=>`<option value="${m}" ${m==="moca"?"selected":""}>${esc(nameOf(m))}</option>`).join("")}</select>
          <select id="run-seed" aria-label="Seed"></select>
          <select id="run-context" aria-label="Type of model run" hidden></select>
          <select id="run-focus" aria-label="Containing sherd"><option value="">All sherds</option>${pieces.map(p=>`<option>${p.id}</option>`).join("")}</select>
        </div><div id="run-list"></div>
      </div></div>`;
    function movement(m,x){
        const v=x.support[m];
        if(evidence.models[m].fixed_units&&x.state==="control")return '<span class="flow-none">Given in section</span>';
        if(!v.seen)return '<span class="flow-none">No shared group</span>';
        const index=origin(x,m), r=evidence.observations[index];
        const button=canTurn&&r&&pack.frames?.[index]?
            `<button class="flow-origin" data-origin="${index}" aria-label="Open ${esc(nameOf(m))} run ${index+1} for ${x.a} and ${x.b}">${esc(contextName(r.context,m))} · run ${index+1} ↗</button>`:"";
        return `<span class="flow-value ${v.near?"agrees":""}">${v.mm.toFixed(2)} mm · ${v.degrees.toFixed(1)}°</span>
            <small>${v.near} of ${v.seen} near</small>${button}`;
    }
    function links(){
        const text=$("flow-find").value.trim().toLowerCase(), kind=$("flow-filter").value;
        const rows=entries.filter(x=>(!kind||x.state===kind||
            (kind==="near"&&Object.values(x.support).some(v=>v.near))||
            (kind==="repeated"&&x.state==="review"&&Object.values(x.support).some(v=>v.near>=2))||
            (kind==="warnings"&&x.inspection?.warnings.length)||
            (kind==="partial"&&(x.inspection?.skipped||x.inspection?.folded?.length)))&&
            [x.a,x.b,piece[x.a].file,piece[x.b].file].some(t=>t.toLowerCase().includes(text)));
        $("flow-total").textContent=units(rows.length,"pair");
        $("flow-list").innerHTML=rows.length?`<div class="flow-scroll"><table>
           <thead><tr><th>Pair</th><th>Fit</th>${names.map(m=>`<th>${esc(nameOf(m))}</th>`).join("")}<th>Inspect</th></tr></thead>
           <tbody>${rows.map(row=>{
             const key=row.a+"-"+row.b;
             const n=entries.indexOf(row);
             const hint=row.state==="review"?`${row.length_mm.toFixed(1)} mm break`:piece[row.a].group;
             const dimensions=row.state==="review"?`<small>Gap ${row.gap_mm.toFixed(2)} mm<br>Step ${row.step_mm.toFixed(2)} mm</small>`:"";
             return `<tr><td>${groupLink(row.a)} <span>+</span> ${groupLink(row.b)}</td>
             <td><b>${state[row.state]}</b><small>${esc(hint)}</small>${dimensions}${warning(row)}</td>
             ${names.map(m=>`<td data-model="${esc(nameOf(m))}">${movement(m,row)}</td>`).join("")}
             <td><div class="flow-actions">${canTurn&&pack.pairs[key]?`<button class="secondary" data-compare="${n}">3D</button>`:""}
              ${canTurn&&pack.pairs[key]?.neighbours?`<button class="secondary" data-compare="${n}" data-context>Neighbours</button>`:""}
              ${row.state==="review"?"":`<button class="secondary" data-join="${key}">Join</button>`}</div></td></tr>`;
           }).join("")}</tbody></table></div>`:'<p class="flow-note">No pairs match these filters. You can still inspect individual model runs.</p>';
    }
    function runs(){
        const seed=Number($("run-seed").value), model=$("run-model").value, focus=$("run-focus").value;
        const context=$("run-context").value;
        const rows=evidence.observations.filter(r=>r.method===model&&r.seed===seed&&
            (!context||r.context===context)&&(!focus||r.poses[focus]));
        const kind=model==="moca"?"group":"window";
        $("run-total").textContent=units(rows.length,kind);
        $("run-list").innerHTML=rows.map((r,i)=>{
            const keys=Object.keys(r.poses).sort(), ix=evidence.observations.indexOf(r);
            return `<article class="flow-run"><div>
                <strong>${esc(nameOf(model))} ${kind} · ${units(keys.length,"sherd")}</strong>
                <small>Seed ${seed} · ${esc(contextName(r.context,model))} · flow-draw-${ix+1}</small>
                ${canTurn?`<button class="secondary" data-flow-run="${ix}">Inspect in 3D</button>`:""}</div>
                <div class="flow-chips">${keys.map(groupLink).join("")}</div></article>`;
        }).join("")||'<p class="flow-note">No group contains this sherd in the selected run.</p>';
    }
    function seeds(){
        const m=$("run-model").value, info=evidence.models[m];
        const contexts=info.contexts||[], control=$("run-context");
        control.hidden=contexts.length<2;
        control.replaceChildren(new Option("All groups",""),...contexts.map(k=>new Option(contextName(k,m),k)));
        const items=info.seeds;
        $("run-seed").replaceChildren(...items.map(i=>new Option("Seed "+i,i)));
        runs();
    }
    $("run-model").onchange=seeds;
    $("run-seed").onchange=$("run-focus").onchange=$("run-context").onchange=runs;
    $("flow-filter").onchange=$("flow-find").oninput=links;
    links();seeds();

    const dialog=$("flow-box"), viewer=$("flow-view"), pick=$("flow-view-select");
    function open(title,options){
        $("flow-view-title").textContent=title;
        pick.replaceChildren(...options.map((item,i)=>new Option(item.label,String(i))));
        pick.disabled=options.length===1;
        $("flow-lock").checked=true;
        $("flow-lock").closest("label").hidden=pick.disabled;
        function draw(camera){
            const o=options[Number(pick.value)], keys=Object.keys(o.transforms);
            const record={title:tray.title,transforms:o.transforms,guide:false,description:o.label,
                fullHint:o.full?`Full detail is available with export --layout ${o.key}.`:
                    "Inspection copy only. Use the original scans for measurements.",
                eligible:keys.length,meaning:o.note,camera,
                layout:{key:o.key,label:o.label,trial:null,repeat:null,count:keys.length,scale:null},
                pieces:pieces.filter(p=>keys.includes(p.id)),omitted:pieces.filter(p=>!keys.includes(p.id)),
                display_check:{samples_each_way:2048,objects:Object.fromEntries(keys.map(k=>[k,pack.checks[k]]))}};
            const content=JSON.stringify(record).replace(/</g,"\\u003c").replace(/>/g,"\\u003e").replace(/&/g,"\\u0026");
            viewer.srcdoc=pack.viewer.replace("/*GLB*/",()=>pack.binary).replace("/*RECORD*/",()=>content);
        }
        pick.onchange=()=>{
            const last=viewer.contentWindow?.sherdView?.();
            const camera=last?{...last,selected:null,lock:$("flow-lock").checked}:null;
            draw(camera);
        };
        dialog.showModal();
        draw(null);
    }
    $("flow-done").onclick=()=>dialog.close();
    dialog.onclose=()=>{if(!dialog.open)viewer.removeAttribute("srcdoc")};
    root.onclick=e=>{
        const btn=e.target.closest("button");
        if(!btn)return;
        const d=btn.dataset;
        if(d.mode){
            $("flow-links").hidden=d.mode!=="links";
            $("flow-runs").hidden=d.mode!=="runs";
            for(const b of root.querySelectorAll("[data-mode]"))b.setAttribute("aria-pressed",String(b===btn));
        }
        if(!canTurn)return;
        if(d.compare!==undefined){
            const row=entries[+d.compare], id=row.a+"-"+row.b;
            const reference=pack.pairs[id], trial=row.state==="review";
            const options=[{label:trial?"Review position":"Fitted contact",transforms:reference.fit,
                key:trial?"flow-pair-"+(+d.compare+1):"contact-"+id,full:trial,
                note:trial?`One possible contact. This pair remains outside the assembled model. ${inspection(row)}`:
                    "Saved geometry fit. Check the contact in the join inspector."}];
            for(const name of names){
                const v=row.support[name];
                if(!reference[name])continue;
                const run=origin(row,name);
                const ref=run<0?"":`Run ${run+1} · ${contextName(evidence.observations[run].context,name)}. `;
                options.push({label:nameOf(name)+" · seed "+v.seed,transforms:reference[name],
                    key:"proposal-"+name+"-"+id+"-"+v.seed,full:false,
                    note:`${ref}Unverified prediction with ${row.a} held still. Difference from the fitted pose is ${v.mm.toFixed(2)} mm and ${v.degrees.toFixed(1)}°. Use Fit if the other piece is off screen.`});
            }
            if(trial&&reference.neighbours){
                const whole={label:"With neighbours",transforms:reference.neighbours,
                    key:"flow-context-"+(+d.compare+1),full:true,
                    note:`Trial only. Each attached section moves as one. ${inspection(row)}`};
                if(d.context!==undefined)options.unshift(whole);
                else options.push(whole);
            }
            open(row.a+" + "+row.b,options);
        }else if(d.flowRun!==undefined||d.origin!==undefined){
            const index=+(d.flowRun??d.origin), row=evidence.observations[index];
            const label=nameOf(row.method)+" · seed "+row.seed;
            open("Model run "+(index+1),[{label,transforms:pack.frames[index],key:"flow-draw-"+(index+1),
                full:true,note:row.context?.endsWith("-sections")?
                    "The internal joins were supplied to the model. Relative positions between sections are unverified.":
                    "Raw model suggestion only. Positions can overlap. Membership and contacts are unverified."}]);
        }else if(d.combined!==undefined){
            const i=+d.combined, row=evidence.combinations[i], key="flow-group-"+(i+1);
            const [before,after]=pack.combinations[i];
            const base=piece[row.start[0]].group;
            open("Combined trial "+(i+1),[
                {label:"Combined trial",transforms:after,key,full:true,
                 note:`For review only. Existing joins stay fixed. ${inspection(row)}`},
                {label:base?"Starting section":"Starting sherd",transforms:before,
                 key:base||"starting-sherd",full:Boolean(base),
                 note:"The other units are hidden. The camera can stay fixed for comparison."}]);
        }else if(d.seat!==undefined){
            const i=+d.seat, row=evidence.seats[i];
            const [before,after]=pack.seats[i];
            open("Try "+row.piece,[
                {label:"Proposed position",transforms:after,key:"flow-seat-"+(i+1),full:true,
                 note:`Review only. ${row.contacts.length} contacts locate the loose sherd provisionally. ${inspection(row)}`},
                {label:"Existing section",transforms:before,key:piece[row.section[0]].group,full:true,
                 note:"Section before the test. This is the position in the assembled model."}]);
        }
    };
}

// Offline reports can open directly at the same key used for 3D export.
function openFlowLink(){
    const match=/^#flow-(seat|group|pair|context|draw)-([1-9][0-9]*)$/.exec(location.hash);
    if(!tray.flow||(!match&&location.hash!=="#model-checks"))return;
    changePage("model-checks");
    const root=$("model-checks"), dialog=$("flow-box");
    if(dialog.open)dialog.close();
    if(!match)return;
    const kind=match[1], index=Number(match[2])-1;
    const items={seat:tray.flow.seats,group:tray.flow.combinations,pair:tray.flow.held,
        context:tray.flow.held,draw:tray.flow.observations}[kind];
    const row=items?.[index];
    if(!row||!Number.isSafeInteger(index)){
        toast("That inspection number is unavailable in this report.");
        return;
    }
    const run=kind==="draw";
    root.querySelector(run?'[data-mode="runs"]':'[data-mode="links"]').click();
    if(run){
        $("run-model").value=row.method;
        $("run-focus").value="";
        $("run-model").onchange();
        $("run-seed").value=String(row.seed);
        $("run-seed").onchange();
    }else if(kind==="pair"||kind==="context"){
        $("flow-filter").value="";
        $("flow-find").value="";
        $("flow-filter").onchange();
    }
    const button=root.querySelector({
        seat:`[data-seat="${index}"]`,
        group:`[data-combined="${index}"]`,
        pair:`[data-compare="${index}"]:not([data-context])`,
        context:`[data-compare="${index}"][data-context]`,
        draw:`[data-flow-run="${index}"]`
    }[kind]);
    if(!button){
        toast("This inspection view is unavailable. Check the comparison table.");
        return;
    }
    button.scrollIntoView({block:"center",inline:"nearest"});
    button.click();
}
window.addEventListener("DOMContentLoaded",openFlowLink);
window.addEventListener("hashchange",openFlowLink);
