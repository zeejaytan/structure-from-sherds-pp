"use strict";
(() => {
  const views=G.region_views;
  if(!views?.length) return;
  const button=$("areas-open"), editor=$("guide-areas"), bounds=$("area-bounds");
  const select=$("area-select"), save=$("area-save"), stage=$("area-canvas");
  const span=ref.extent_mm, axes=["Left → right","Front → back","Base → top"];
  const copy=x=>JSON.parse(JSON.stringify(x));
  const whole=()=>[[0,0,0],[1,1,1]];
  const clamp=x=>Math.max(0,Math.min(1,x));
  const mm=x=>Number(x.toFixed(4));
  const size=v=>v.map((x,i)=>x>1e-7?mm(x):"0").join(" × ")+" mm";
  const history=[];
  let boxes=copy(ref.regions?.boxes||[]), active=boxes.length?0:-1, index=0;
  let drag=null, invalid=false;
  const message=(s,bad=false)=>{
    put("area-message",s);
    $("area-message").classList.toggle("error",bad);
  };
  const preview=createGuidePreview();
  let refreshSize=false;
  const controls=[];
  const angles=[], previews=[];
  const dimensions=b=>span.map((d,i)=>d*(b[1][i]-b[0][i]));
  const remember=()=>{
    history.push({active,boxes:copy(boxes)});
    if(history.length>60) history.shift();
  };
  const place=(el,left,top,width,height)=>{
    Object.assign(el.style,{left:left*100+"%",top:top*100+"%",
                            width:width*100+"%",height:height*100+"%"});
  };
  function rectangles(overlay,view,all,selected){
    const [x,y]=view.axes,[w,h]=view.dims;
    const width=span[x]*view.ppm/w,height=span[y]*view.ppm/h;
    place(overlay,(1-width)/2,(1-height)/2,width,height);
    overlay.replaceChildren();
    all.forEach(([lo,hi],i)=>{
      const r=node("div",undefined,i===selected?"region active":"region");
      r.dataset.label=String(i+1);
      place(r,lo[x],1-hi[y],hi[x]-lo[x],hi[y]-lo[y]);
      overlay.append(r);
    });
  }
  function draw(all=boxes,selected=active){
    rectangles(bounds,views[index],all,selected);
    views.forEach((v,i)=>rectangles(previews[i].overlay,v,all,selected));
    preview(all,views[index],!!drag,refreshSize);
    refreshSize=false;
  }
  function view(i){
    index=i;
    const v=views[i];
    $("area-image").src=v.image;
    $("area-image").alt=v.name+" of the guide, "+v.axes.map(a=>axes[a]).join(", ");
    stage.style.maxWidth="min(100%, "+52*v.dims[0]/v.dims[1]+"vh)";
    stage.style.aspectRatio=v.dims.join(" / ");
    for(let k=0;k<angles.length;k++){
      for(const e of [angles[k],previews[k].button])e.setAttribute("aria-pressed",String(i===k));
    }
    draw();
  }
  function refresh(note){
    invalid=false;
    const b=boxes[active];
    select.replaceChildren();
    boxes.forEach((item,i)=>select.add(new Option("Area "+(i+1)+" · "+size(dimensions(item)),i)));
    if(!boxes.length)select.add(new Option("No areas marked yet","-1"));
    select.value=String(active);
    select.disabled=!boxes.length;
    $("area-remove").disabled=!b;
    $("area-add").disabled=boxes.length>=12;
    $("area-undo").disabled=!history.length;
    for(const {field,axis,side} of controls){
      field.disabled=!b||span[axis]<1e-7;
      field.value=b?String(mm(b[side][axis]*span[axis])):"";
      field.removeAttribute("aria-invalid");
    }
    save.disabled=!boxes.length;
    draw();
    message(note||(b?"Area "+(active+1)+" · "+size(dimensions(b))+". Limits start at the low edge of each axis at 100%.":"Drag on the drawing or choose Add area to begin."));
  }
  function limits(){
    if(active<0)return;
    const next=whole();
    invalid=false;
    for(const {field,axis,side} of controls){
      if(field.disabled)continue;
      const value=field.valueAsNumber;
      const valid=Number.isFinite(value)&&value>=0&&value<=mm(span[axis]);
      field.setAttribute("aria-invalid",String(!valid));
      invalid||=!valid;
      const prior=boxes[active][side][axis];
      next[side][axis]=value===mm(prior*span[axis])?prior:
        value===mm(span[axis])?1:clamp(value/span[axis]);
    }
    for(let a=0;a<3;a++)if(next[0][a]>=next[1][a]){
      invalid=true;
      for(const x of controls)if(x.axis===a)x.field.setAttribute("aria-invalid","true");
    }
    save.disabled=invalid;
    if(invalid){
      message("Enter increasing limits from zero to "+size(span)+" on their respective axes.",true);
      return;
    }
    if(JSON.stringify(next)!==JSON.stringify(boxes[active])){
      remember();
      boxes[active]=next;
    }
    refresh();
  }
  function makeEditors(){
    const fields=$("area-edits");
    for(const s of ["Limits","From, mm","To, mm"])fields.append(node("span",s));
    axes.forEach((name,axis)=>{
      fields.append(node("span",name));
      for(const side of [0,1]){
        const field=node("input");
        field.type="number";field.step="any";field.min=0;field.max=mm(span[axis]);
        field.inputMode="decimal";
        field.setAttribute("aria-label",name+(side?" upper":" lower")+" limit, millimetres");
        field.onchange=limits;
        field.oninput=()=>{
          save.disabled=controls.some(c=>!c.field.disabled&&!Number.isFinite(c.field.valueAsNumber));
        };
        field.onkeydown=e=>{
          if(e.key==="Enter"){e.preventDefault();limits()}
        };
        fields.append(field);
        controls.push({field,axis,side});
      }
    });
    views.forEach((v,i)=>{
      const angle=node("button",v.name),small=node("button");
      angle.onclick=small.onclick=()=>view(i);
      $("area-angles").append(angle);
      angles.push(angle);
      const container=node("div",undefined,"area-thumb"),overlay=node("div",undefined,"area-veil");
      const img=node("img");
      img.alt="";img.src=v.image;
      container.style.maxWidth=(82*v.dims[0]/v.dims[1])+"px";
      container.append(img,overlay);small.append(container,node("span",v.name));
      $("area-minis").append(small);
      previews.push({overlay,button:small});
    });
  }
  function point(e){
    const r=bounds.getBoundingClientRect();
    return [clamp((e.clientX-r.left)/r.width),clamp(1-(e.clientY-r.top)/r.height)];
  }
  function draft(e){
    const v=views[index], end=point(e), next=copy(boxes[active]||whole());
    v.axes.forEach((a,i)=>{
      next[0][a]=Math.min(drag.start[i],end[i]);
      next[1][a]=Math.max(drag.start[i],end[i]);
    });
    return next;
  }
  stage.onpointerdown=e=>{
    if(drag||!e.isPrimary||e.button!==0)return;
    stage.setPointerCapture(e.pointerId);
    drag={id:e.pointerId,start:point(e),x:e.clientX,y:e.clientY};
  };
  stage.onpointermove=e=>{
    if(drag?.id!==e.pointerId)return;
    const temp=boxes.slice(), i=active<0?0:active;
    temp[i]=draft(e);
    draw(temp,i);
    message("Selection · "+size(dimensions(temp[i])));
  };
  stage.onpointerup=e=>{
    if(drag?.id!==e.pointerId)return;
    const next=draft(e);
    const ok=Math.min(Math.abs(e.clientX-drag.x),Math.abs(e.clientY-drag.y))>=3&&
      next[0].every((lo,a)=>lo<next[1][a]);
    drag=null;
    if(!ok){
      draw();
      message("Drag across the feature to draw a rectangle.",true);
      return;
    }
    remember();
    if(active<0)active=0;
    boxes[active]=next;
    refresh();
  };
  stage.onpointercancel=stage.onlostpointercapture=e=>{
    if(drag?.id===e.pointerId){drag=null;refresh()}
  };
  select.onchange=()=>{active=Number(select.value);refresh()};
  $("area-add").onclick=()=>{
    if(boxes.length>=12)return;
    remember();
    const next=whole();
    for(const a of views[index].axes){next[0][a]=.25;next[1][a]=.75}
    active=boxes.length;
    boxes.push(next);
    refresh("New area "+boxes.length+" starts in the middle. Drag to replace it or enter its limits.");
  };
  $("area-remove").onclick=()=>{
    if(active<0)return;
    remember();boxes.splice(active,1);active=Math.min(active,boxes.length-1);refresh();
  };
  $("area-undo").onclick=()=>{
    const old=history.pop();
    if(old){boxes=old.boxes;active=old.active;refresh()}
  };
  const schema="sherd-fit/regions-1";
  const picker=$("area-file");
  $("area-load").onclick=()=>picker.click();
  picker.onchange=async()=>{
    const file=picker.files[0];
    if(!file)return;
    picker.value="";
    try{
      if(file.size>16384)throw new Error();
      const r=JSON.parse(await file.text());
      const vector=p=>Array.isArray(p)&&p.length===3&&p.every(d=>Number.isFinite(d)&&d>=0&&d<=1);
      if(!r||Object.keys(r).length!==4||r.schema!==schema||!Array.isArray(r.boxes)||!r.boxes.length||r.boxes.length>12||
        !r.boxes.every(b=>Array.isArray(b)&&b.length===2&&b.every(vector)&&b[0].every((x,i)=>x<b[1][i])))
        throw new Error();
      if(r.guide_sha256!==ref.sha256||r.units!==ref.units){
        message("The saved areas use a different guide file or different units. The current areas are unchanged.",true);
        return;
      }
      remember();boxes=r.boxes;active=0;refresh("Loaded "+boxes.length+" saved areas. Check the views before using them.");
    }catch{
      message("Choose a valid areas JSON saved from a vessel map. The current areas are unchanged.",true);
    }
  };
  save.onclick=()=>{
    if(active<0)return;
    limits();
    if(invalid||!boxes.length)return;
    if(boxes.some(b=>b[0].every((x,i)=>x===0&&b[1][i]===1))){
      message("A box covers the entire drawing. Leave some of the surface for fitting.",true);return;
    }
    const data={schema,guide_sha256:ref.sha256,units:ref.units,boxes};
    const link=node("a");
    link.href=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)+"\n"],{type:"application/json"}));
    link.download="guide-areas-"+ref.sha256.slice(0,10)+".json";
    document.body.append(link);link.click();link.remove();
    setTimeout(()=>URL.revokeObjectURL(link.href),30000);
    message("Use "+link.download+" in Map to vessel → Load areas… to run a new fit.");
  };
  makeEditors();
  button.hidden=false;
  button.onclick=()=>{
    if(!editor.open)editor.showModal();
    refreshSize=true;
    editor.scrollTop=0;
    put("area-dimensions","100% · "+size(span)+" · "+ref.sha256.slice(0,8));
    view(index);refresh();
  };
  $("areas-close").onclick=()=>editor.close();
  editor.addEventListener("close",()=>{drag=null});
  function linked(){
    if(location.hash==="#guide-areas"||location.hash.startsWith("#guide-areas-"))button.click();
  }
  window.addEventListener("hashchange",linked);
  linked();
})();
