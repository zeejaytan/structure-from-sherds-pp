// Camera-locked comparison across guide sizes. All placements are saved.
(() => {
    "use strict";
    const data=R.size_shifts;
    if (!data || R.trials.length<2 || !R.trials[best].count) return;
    const changes=data.trials;
    const options=changes.map((_,i)=>i).filter(i=>i!==best);
    const unit=$("motion-part"), models=$("motion-size"), camera=$("motion-view");
    const groupKeys=c=>[...Object.keys(c.groups),...c.added,...c.missing];
    const jump=$("motion-jump");
    const greatest=c=>Math.max(0,...Object.values(c.groups).map(m=>m.shift_mm));
    const rank=i=>changes[i].comparable && changes[i].changed_count ? 4 :
        changes[i].comparable ? 3 : changes[i].shared_count ? 2 : R.trials[i].count ? 1 : 0;
    const near=i=>Math.abs(R.trials[i].scale-R.trials[best].scale);
    // Surface the strongest change among close-scoring alternatives first.
    const start=options.slice().sort((a,b)=>rank(b)-rank(a) ||
        (rank(a)===4 ? greatest(changes[b])-greatest(changes[a]) : 0) || near(a)-near(b))[0];
    const flag=changes[start];
    $("movement").hidden=false;
    $("motion-compare").style.setProperty("--ratio",G.dims[0]+"/"+G.dims[1]);
    for (const i of options) {
        models.add(new Option(sizeText(i)+(changes[i].comparable?" · similar score":""),String(i)));
    }
    for (const key of G.basic) camera.add(new Option(shortNames[key]||key,key));
    models.value=String(start);
    if(ref.extent_mm[2]<.5*Math.max(ref.extent_mm[0],ref.extent_mm[1]))camera.value="plan";
    const mm=d=>d.toFixed(1)+" mm";
    function drawPair(){
        const i=Number(models.value), key=camera.value, shown=unit.value;
        const section=shown && lookup[shown] ? lookup[shown] : null;
        const single=shown && !section ? R.scans[shown] : null;
        const cases=[[best,"left"],[i,"right"]];
        const ppm=n=>G.frames["size"+n].views[key]?.ppm||G.cameras[key][2];
        const common=Math.min(ppm(best),ppm(i));
        let labelled=0;
        for (const [n,side] of cases){
            const box=$("motion-"+side), f=G.frames["size"+n].views[key];
            const ratio=common/ppm(n);
            box.replaceChildren();
            put("motion-"+side+"-title",(n===best?"Wall fit":"Comparison")+" · "+sizeText(n)+
                " · "+R.trials[n].count+" mapped");
            for(const [url,alt] of [[f?.background||G.backgrounds[key],"Hypothetical guide at "+sizeText(n)],
                    [f?.image,"Placed sherds at "+sizeText(n)]]){
                if(!url)continue;
                const pic=node("img");
                pic.src=url;pic.alt=alt;pic.style.transform="scale("+ratio+")";
                box.append(pic);
            }
            if (!f || !shown) continue;
            for (const [k,x,y] of f.labels){
                if(single?k!==shown:R.scans[k].section!==shown)continue;
                const label=node("span",number(k));
                label.style.left=(50+100*ratio*(x/G.dims[0]-.5))+"%";
                label.style.top=(50+100*ratio*(y/G.dims[1]-.5))+"%";
                label.title=R.scans[k].file;
                box.append(label);
                labelled++;
            }
        }
        const title=single?"Sherd "+number(shown)+" in "+single.section:
            section?partTitle(section)+(section.members.length===1?"":section.members.length>12?
                " · "+section.members.length+" pieces":" · "+ids(section)):"";
        const hint=!shown?"Choose a section or sherd to see its visible numbers.":title+". "+
            (labelled?"Numbers identify visible sherds.":"No visible labels here. Try another view.");
        put("motion-note","One camera. The drawing has the same screen size in both views. "+hint);
    }
    function display(){
        const c=changes[Number(models.value)],rows=$("motion-rows");
        const text=c.shared_count ? c.changed_count+" of "+c.shared_count+" sherds mapped at both sizes move more than "+
            data.radius_mm+" mm beyond guide resizing." : "No sherds are mapped at both sizes.";
        put("motion-summary",text+" "+c.missing_count+" appear only at "+sizeText(best)+" and "+
            c.added_count+" only at "+sizeText(Number(models.value))+".");
        const keys=groupKeys(c).sort((a,b)=>(c.groups[b]?.shift_mm??-1)-(c.groups[a]?.shift_mm??-1)||a.localeCompare(b));
        unit.replaceChildren(new Option("No labels",""));
        rows.replaceChildren();
        for(const k of keys){
            const g=lookup[k], rec=c.groups[k], row=node("tr");
            unit.add(new Option(partTitle(g),k));
            row.dataset.group=k;
            const button=node("button",partTitle(g));
            button.title="Locate "+partTitle(g);
            button.onclick=()=>{unit.value=k;select();$("motion-compare").scrollIntoView({block:"nearest"})};
            const cell=node("td");cell.append(button);
            row.append(cell,node("td",g.members.length),
                node("td",rec?"Both":c.missing.includes(k)?"Wall fit only":"Comparison only"),
                node("td",rec?mm(rec.rms_mm):"—"),
                node("td",rec?mm(rec.shift_mm):"—",c.changed.includes(k)?"moved":""),
                node("td",rec?rec.rotation_deg.toFixed(1)+"°":"—"));
            rows.append(row);
        }
        for(const k of keys){
            if(lookup[k].members.length<2)continue;
            const block=node("optgroup");
            block.label="Within "+k;
            for(const id of lookup[k].members)block.append(new Option("Sherd "+number(id)+" · "+k,id));
            unit.append(block);
        }
        if (keys.length)unit.value=lookup[keys[0]].members.length>12?"":keys[0];
        select();
    }
    function select(){
        for (const r of $("motion-rows").children)r.classList.toggle("current",r.dataset.group===(lookup[unit.value]?unit.value:R.scans[unit.value]?.section));
        drawPair();
    }
    function open(i){
        models.value=String(i);
        display();
        setPage(true);
        $("motion-title").focus({preventScroll:true});
        $("movement").scrollIntoView({block:"start"});
    }
    jump.hidden=false;
    jump.textContent=(flag.comparable && flag.changed_count ?
        "Similar score at "+sizeText(start)+" · up to "+mm(greatest(flag))+" beyond resizing. " :
        "")+"Compare positions across sizes →";
    jump.onclick=()=>open(chosen===best?start:chosen);
    models.onchange=display;unit.onchange=select;camera.onchange=drawPair;
    $("motion-open").onclick=()=>{size(Number(models.value));window.scrollTo(0,0)};
    $("motion-save").onclick=()=>{
        const lines=[["wall_fit_percent","compared_percent","similar_score","section","sherds","mapped",
            "movement_rms_mm","beyond_resize_mm","centre_change_mm","rotation_deg","above_limit","limit_mm"]];
        for(const i of options){
            const c=changes[i];
            for(const k of groupKeys(c)){
                const m=c.groups[k];
                lines.push([sizeText(best).slice(0,-1),sizeText(i).slice(0,-1),+c.comparable,k,lookup[k].members.length,
                    m?"both":c.added.includes(k)?"comparison":"wall fit",m?.rms_mm,m?.shift_mm,m?.centre_shift_mm,
                    m?.rotation_deg,m?+c.changed.includes(k):"",data.radius_mm]);
            }
        }
        const url=URL.createObjectURL(new Blob([lines.map(v=>v.join(",")).join("\r\n")+"\r\n"],{type:"text/csv"}));
        const a=node("a");a.href=url;a.download="placement-by-size.csv";a.click();
        setTimeout(()=>URL.revokeObjectURL(url),30000);
    };
    function linked(){
        if(!location.hash.startsWith("#movement"))return;
        const i=options.find(n=>"#movement-"+sizeText(n).slice(0,-1)===location.hash);
        open(i??start);
    }
    display();
    window.addEventListener("hashchange",linked);
    linked();
})();
