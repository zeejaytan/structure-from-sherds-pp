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
    let nextCamera=null;
    function present(item){
        const keys=Object.keys(item.transforms);
        const record={...item,title:R.title,eligible:R.eligible,guide:pack.guide,
            vessel_sha256:pack.study_sha256,reference:R.reference,camera:nextCamera,
            pieces:pack.inventory.filter(p=>keys.includes(p.id)),
            omitted:pack.inventory.filter(p=>!keys.includes(p.id)),
            display_check:{samples_each_way:2048,objects:Object.fromEntries(keys.map(k=>[k,pack.checks[k]]))}};
        const json=JSON.stringify(record).replace(/</g,"\\u003c").replace(/>/g,"\\u003e").replace(/&/g,"\\u0026");
        frame.srcdoc=pack.viewer.replace("/*GLB*/",()=>pack.binary).replace("/*RECORD*/",()=>json);
        menu.value=item.layout.key;
        const notices=[];
        if(!pack.guide)notices.push("The guide could not be reduced to a compact overlay. Displaying scans only.");
        if(nextCamera?.lock)notices.push("Same camera and scale. Use Fit if a larger layout extends beyond the view.");
        note.hidden=!notices.length;
        note.textContent=notices.join(" ");
    }
    menu.onchange=()=>{
        const view=frame.contentWindow.sherdView?.();
        if(view)nextCamera=view;
        if(nextCamera)nextCamera.lock=lock.checked;
        present(itemFor(menu.value));
    };
    function open(item){
        nextCamera=null;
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
            const item=itemFor(location.hash.slice(prefix.length));
            if(item)open(item);
        }else if(room.open)room.close();
    }
    window.addEventListener("hashchange",linked);
    linked();
})();
