// Create one viewer at a time from the same set of reduced meshes.
(() => {
    "use strict";
    const pack=G.models;
    if(!pack)return;
    const room=$("model-room"), launch=$("model-open"), menu=$("model-choice");
    const frame=$("model-frame"), note=$("model-note"), lock=$("model-lock");
    if(pack.notice){
        note.hidden=false;note.textContent=pack.notice;
        $("alert").after(note);
        return;
    }
    const layouts=pack.layouts;
    const itemFor=key=>layouts.find(x=>x.layout.key===key);
    for(const item of layouts)menu.add(new Option(item.description,item.layout.key));
    launch.hidden=false;
    lock.disabled=menu.disabled=layouts.length===1;
    // All matrices here act on column vectors in the source millimetre frame.
    // Painting may change frames. Saved GLB and OBJ files stay in their study frame.
    const I=[[1,0,0,0],[0,1,0,0],[0,0,1,0]];
    const xyz=[0,1,2], xyzt=[0,1,2,3];
    function compose(a,b){
        return xyz.map(i=>xyzt.map(j=>a[i][0]*b[0][j]+a[i][1]*b[1][j]+a[i][2]*b[2][j]+(j===3?a[i][3]:0)));
    }
    function inverse(t){
        return xyz.map(i=>[t[0][i],t[1][i],t[2][i],
            -t[0][i]*t[0][3]-t[1][i]*t[1][3]-t[2][i]*t[2][3]]);
    }
    function motion(a,b,stats){
        const rotation=compose(a,inverse(b));
        const sine=Math.hypot(rotation[0][1]-rotation[1][0],rotation[0][2]-rotation[2][0],rotation[1][2]-rotation[2][1]);
        const cosine=rotation[0][0]+rotation[1][1]+rotation[2][2]-1;
        const angle=Math.atan2(sine,cosine)*180/Math.PI;
        if(!stats)return {angle,mm:null};
        let sum=0;
        for(const i of xyz){
            const d=xyzt.map(j=>a[i][j]-b[i][j]);
            let mean=d[3];
            for(const j of xyz){
                mean+=d[j]*stats.mean_mm[j];
                for(const k of xyz)sum+=d[j]*d[k]*stats.covariance_mm2[j][k];
            }
            sum+=mean*mean;
        }
        return {angle,mm:Math.sqrt(Math.max(0,sum)),points:stats.count};
    }
    function poses(item){
        const {trial,repeat}=item.layout;
        return repeat===null ? R.layouts[trial] : R.stability[trial].repeats[repeat].poses;
    }
    const compare=$("model-compare"), against=$("model-against"), hold=$("model-hold");
    const compareRow=$("model-baseline");
    compare.closest("label").hidden=layouts.length<2 || !pack.wall_moments || !R.layouts;
    for(const item of layouts)against.add(new Option(item.description,item.layout.key));
    const groups=new Map(R.sections.map(s=>[s.id,s.members]));
    const unitName=k=>k[0]==="A"?k+" · "+groups.get(k).length+" sherds":k;
    let requestedHold="", requestedShow=null;
    function comparison(item) {
        compareRow.hidden=!compare.checked;
        if(!compare.checked)return null;
        const ref=itemFor(against.value);
        const a=poses(item),b=poses(ref);
        const common=Object.keys(a).filter(k=>Object.hasOwn(b,k)).sort();
        const keys=Object.keys(a).concat(Object.keys(b).filter(k=>!Object.hasOwn(a,k)));
        const options=Array.from(new Set(keys)).sort();
        hold.replaceChildren(new Option("Guide axes",""));
        for(const k of options){
            const opt=new Option(unitName(k),k);
            opt.disabled=!common.includes(k);
            if(opt.disabled)opt.text+=" · absent";
            hold.add(opt);
        }
        const fixed=common.includes(requestedHold)?requestedHold:"";
        hold.value=fixed;
        const viewing=fixed?compose(b[fixed],inverse(a[fixed])):I;
        const rows=common.map(k=>{
            const relation=compose(b[k],inverse(a[k]));
            const moved=compose(viewing,a[k]);
            return {k,name:unitName(k),relation,...motion(moved,b[k],pack.wall_moments[k])};
        });
        const only=t=>Object.keys(t).filter(k=>!common.includes(k)).flatMap(k=>groups.get(k));
        return {reference:ref.description,key:ref.layout.key,fixed,viewing,rows,
            onlyHere:only(a),onlyThere:only(b),missing:requestedHold && !fixed?requestedHold:""};
    }
    let nextCamera=null;
    function present(item){
        const keys=Object.keys(item.transforms);
        const diff=comparison(item);
        const record={...item,diff,show:requestedShow,title:R.title,eligible:R.eligible,guide:pack.guide,
            vessel_sha256:pack.study_sha256,reference:R.reference,camera:nextCamera,
            pieces:pack.inventory.filter(p=>keys.includes(p.id)),
            omitted:pack.inventory.filter(p=>!keys.includes(p.id)),
            display_check:{samples_each_way:2048,objects:Object.fromEntries(keys.map(k=>[k,pack.checks[k]]))}};
        const json=JSON.stringify(record).replace(/</g,"\\u003c").replace(/>/g,"\\u003e").replace(/&/g,"\\u0026");
        frame.srcdoc=pack.viewer.replace("/*GLB*/",()=>pack.binary).replace("/*RECORD*/",()=>json);
        requestedShow=null;
        menu.value=item.layout.key;
        const notices=[];
        if(!pack.guide)notices.push("The guide could not be reduced to a compact overlay. Displaying scans only.");
        if(diff?.missing)notices.push(diff.missing+" is absent from one layout. Using guide axes for this comparison.");
        if(nextCamera?.lock && !diff)notices.push("Same camera and scale. Use Fit if a larger layout extends beyond the view.");
        note.hidden=!notices.length;
        note.textContent=notices.join(" ");
    }
    function change(keep=true){
        const view=frame.contentWindow.sherdView?.();
        if(view)nextCamera=view;
        if(nextCamera)nextCamera.lock=lock.checked;
        if(!keep && nextCamera)nextCamera.selected=null;
        present(itemFor(menu.value));
    }
    menu.onchange=()=>change(compare.checked);
    compare.onchange=()=>{
        if(compare.checked){
            const current=itemFor(menu.value);
            const same=layouts.filter(x=>x!==current && x.layout.trial===current.layout.trial);
            const other=same.sort((x,y)=>y.layout.count-x.layout.count)[0] || layouts.find(x=>x!==current);
            against.value=other.layout.key;
        }
        requestedHold="";
        change();
    };
    hold.onchange=()=>{requestedHold=hold.value;change();};
    against.onchange=()=>change();
    function open(item,opts=new URLSearchParams()){
        nextCamera=null;
        requestedShow=opts.has("show") ? opts.get("show").split(",") : null;
        requestedHold=opts.get("hold") || "";
        const ref=itemFor(opts.get("against"));
        compare.checked=Boolean(ref && !compare.closest("label").hidden);
        if(compare.checked)against.value=ref.layout.key;
        if(!room.open)room.showModal();
        present(item);
    }
    launch.onclick=()=>{
        const item=layouts.find(x=>x.layout.trial===chosen && x.layout.repeat===null);
        if(!item){
            open(layouts[0]);
            note.hidden=false;
            note.textContent="This size has no mapped pieces. Showing "+layouts[0].description+" instead.";
        }else open(item);
    };
    $("model-close").onclick=()=>room.close();
    room.addEventListener("close",()=>{
        nextCamera=null;frame.removeAttribute("srcdoc");
    });
    function linked(){
        const prefix="#3d-";
        if(location.hash.startsWith(prefix)){
            const [key,params]=location.hash.slice(prefix.length).split("?");
            const item=itemFor(key);
            if(item)open(item,new URLSearchParams(params));
        }else if(room.open)room.close();
    }
    window.addEventListener("hashchange",linked);
    linked();
})();
