// One local file. The model is a known indexed GLB subset written by portable.py.
(() => {
"use strict";
const $ = id => document.getElementById(id);
const set = (id, value) => { $(id).textContent = value; };
const record = JSON.parse($("record").textContent);
const info = record.layout;
const singular = n => n === 1 ? " sherd" : " sherds";
const caption = n => n.toLocaleString("en") + singular(n);
const scaleText = info.scale === null ? "" : Number((info.scale * 100).toFixed(3)) + "%";
document.title = record.title + " · " + info.label + " · Sherd Fit";
set("title", record.title);
set("kind", info.trial === null ? info.label : info.label + "   /   " + scaleText);
const headline = info.trial === null ? caption(info.count) :
    info.count + " of " + record.eligible + " sherds";
set("headline", headline);
set("meaning", record.meaning);
if (info.ambiguous || info.repeat !== null) {
    $("uncertain").hidden = false;
    set("uncertain", info.repeat !== null ? "This is a repeat search. Other searches can put pieces elsewhere." :
        "In the full layout, " + caption(info.ambiguous) +
        (info.ambiguous === 1 ? " has" : " have") + " other plausible positions.");
}
if (record.notice) {
    $("notice").hidden = false;
    set("notice", record.notice);
}
const stats = Object.entries(record.display_check.objects).filter(([k]) => k !== "Reference_guide").map(([, x]) => x);
const total = name => stats.reduce((n, x) => n + x[name], 0).toLocaleString("en");
set("quality", total("source_faces") + " source triangles in the sherds. " + total("display_faces") +
    " triangles in the display copy.");
const errors = stats.flatMap(x => [x.source_to_copy, x.copy_to_source]);
const up = n => (Math.ceil(n * 100) / 100).toFixed(2);
set("accuracy", "Across " + record.display_check.samples_each_way.toLocaleString("en") +
    " samples per sherd in each direction, 95% on every piece were within " +
    up(Math.max(...errors.map(x => x.p95_mm))) + " mm of the other surface. Largest sampled distance " +
    up(Math.max(...errors.map(x => x.max_mm))) + " mm. Unsampled areas can differ more.");
set("full", record.fullHint || (record.transforms ? "For original triangles, use Export 3D with layout "+info.key+"." : Object.keys(record.models).join("\n")));
set("omitted-label", "Omitted from this model · " + record.omitted.length);
set("omitted", record.omitted.map(p => p.id + "   " + p.file +
    (p.status === "placed" ? "" : " (" + p.status + ")")).join("\n") || "No scans omitted.");
$("omitted").style.whiteSpace = "pre-line";
if (!$("binary").textContent.trim()) {
    set("loading", record.notice || "Use the full model files in the export folder.");
    $("controls").hidden = $("inventory").hidden = true;
    document.querySelectorAll(".viewbar, #zoom, .scale, #keys, canvas").forEach(x => { x.hidden = true; });
    return;
}

const raw = Uint8Array.from(atob($("binary").textContent.trim()), x => x.charCodeAt(0));
const header = new DataView(raw.buffer);
const docSize = header.getUint32(12, true);
const doc = JSON.parse(new TextDecoder().decode(raw.subarray(20, 20 + docSize)));
const bin = 28 + docSize;
function readArray(index) {
    const a = doc.accessors[index], v = doc.bufferViews[a.bufferView];
    const Type = {5126: Float32Array, 5125: Uint32Array, 5123: Uint16Array}[a.componentType];
    return new Type(raw.buffer, bin + v.byteOffset, v.byteLength / Type.BYTES_PER_ELEMENT);
}
function frame(arr, scale) {
    const out = new Float32Array(arr.length);
    for (let j = 0; j < arr.length; j += 3) {
        out[j] = arr[j] * scale;
        out[j+1] = -arr[j+2] * scale;
        out[j+2] = arr[j+1] * scale;
    }
    return out;
}
// The study holds one centred mesh per scan. Bake the selected rigid
// placement into a fresh copy. The source buffer remains in the parent.
function place(index, transform, position) {
    const values=readArray(index);
    const lo=[Infinity,Infinity,Infinity], hi=lo.map(v=>-v);
    for(let i=0; i<values.length; i+=3){
        const x=values[i],y=values[i+1],z=values[i+2];
        for(let j=0;j<3;j++){
            const t=transform[j];
            const val=t[0]*x+t[1]*y+t[2]*z+(position?t[3]:0);
            values[i+j]=val;
            if(position){
                lo[j]=Math.min(lo[j],values[i+j]);
                hi[j]=Math.max(hi[j],values[i+j]);
            }
        }
    }
    if(position)Object.assign(doc.accessors[index],{min:lo,max:hi});
}
const arrangement=record.transforms;
if(arrangement){
    const scale=info.scale;
    const scaleGuide=[[scale,0,0,0],[0,scale,0,0],[0,0,scale,0]];
    doc.nodes=doc.nodes.filter(n=>n.extras.role==="hypothesis" || Object.hasOwn(arrangement,n.name));
    for(const node of doc.nodes){
        const attrs=doc.meshes[node.mesh].primitives[0].attributes;
        const ref=node.extras.role==="hypothesis";
        const transform=ref?scaleGuide:arrangement[node.name];
        place(attrs.POSITION,transform,true);
        if(!ref)place(attrs.NORMAL,transform,false);
    }
    const count=doc.nodes.filter(n=>n.extras.role!=="hypothesis").length;
    if(count!==info.count)throw new Error("The displayed inventory differs from the saved layout.");
    Object.assign(doc.asset.extras,{study_sha256:record.vessel_sha256,guide_scale:scale,
        layout:info.key,meaning:record.meaning});
}
const models = doc.nodes.map((node, i) => {
    const part = doc.meshes[node.mesh].primitives[0];
    const v = frame(readArray(part.attributes.POSITION), 1000);
    const normal = frame(readArray(part.attributes.NORMAL), 1);
    const hex = node.extras.colour;
    const rgb = [1,3,5].map(offset => parseInt(hex.slice(offset, offset+2), 16));
    return {i, name: node.name, group: node.extras.section || "", v, normal, hex, rgb,
        f: readArray(part.indices), projected: new Float32Array(4*v.length/3),
        guide: node.extras.role === "hypothesis"};
});
// These copies are for the canvas alone. The GLB arrays and the OBJ
// coordinates in models always carry the unaligned saved arrangement.
const diff=record.diff, drawBefore=$("draw-before");
const shownChanges=new Map(), baseline=new Map();
function changedDisplay(m,pose) {
    function apply(values,offset){
        const out=new Float32Array(values.length);
        for(let i=0;i<values.length;i+=3){
            const x=values[i],y=values[i+1],z=values[i+2];
            for(let j=0;j<3;j++){
                const a=pose[j];
                out[i+j]=a[0]*x+a[1]*y+a[2]*z+(offset?a[3]:0);
            }
        }
        return out;
    }
    return {...m,v:apply(m.v,true),normal:apply(m.normal,false)};
}
const onCanvas=m=>shownChanges.get(m.name) || m;
if(diff){
    const matched=new Map(diff.rows.map(x=>[x.k,x]));
    for(const m of models){
        if(diff.fixed)shownChanges.set(m.name,changedDisplay(m,diff.viewing));
        const item=matched.get(m.group || m.name);
        if(item && item.k!==diff.fixed && (item.mm===null || item.mm>1.e-6))baseline.set(m.name,changedDisplay(m,item.relation));
    }
}
function outlines(){
    if(!diff || !drawBefore.checked)return [];
    return visible().map(m=>baseline.get(m.name)).filter(Boolean);
}
function paintOutlines(pixels,labels,w,h,ratio){
    const thick=Math.max(1,Math.round(ratio*1.45));
    for(let y=thick;y<h-thick;y++){
        const end=(y+1)*w-thick;
        for(let i=y*w+thick;i<end;i++){
            const label=labels[i];
            if(!label)continue;
            const edge=labels[i-thick]!==label || labels[i+thick]!==label ||
                       labels[i-thick*w]!==label || labels[i+thick*w]!==label;
            const at=i*4;
            if(edge){
                pixels[at]=11;pixels[at+1]=82;pixels[at+2]=164;pixels[at+3]=246;
            } else if(!owner[i]){
                pixels[at]=38;pixels[at+1]=134;pixels[at+2]=200;
                pixels[at+3]=Math.max(pixels[at+3],42);
            }
        }
    }
}
const guide = models.find(m => m.guide);
const pieces = models.filter(m => !m.guide);
const items = new Map(record.pieces.map(p => [p.id, p]));
const scope = $("scope");
const sections = Array.from(new Set(pieces.map(m => m.group).filter(Boolean))).sort();
const board = info.key === "sections" || record.links_separated;
const included = new Set(pieces.map(m => m.name));
const visible = () => pieces.filter(m => included.has(m.name));
const withGuide = () => Boolean(guide && $("guide").checked);
const shown = () => withGuide() ? visible().concat(guide) : visible();
const canvas = $("surface");
const ctx = canvas.getContext("2d", {alpha:true});
const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
let yaw, pitch, centre, pixels, panX, panY, focused = null, owner, lastView;
const views = {home: board ? [0, 60] : [14, 37], top:[0,90], front:[0,0], side:[90,0], below:[0,-90]};
function axes() {
    const a = yaw * Math.PI/180, b = pitch * Math.PI/180;
    const ca = Math.cos(a), sa = Math.sin(a), cb = Math.cos(b), sb = Math.sin(b);
    return [[ca,sa,0],[sa*sb,-ca*sb,-cb],[sa*cb,-ca*cb,sb]];
}
function orient(key) {
    lastView = key;
    document.querySelectorAll("[data-view]").forEach(b => {
        b.setAttribute("aria-pressed", String(b.dataset.view === key));
    });
    if (key) [yaw, pitch] = views[key];
}
function fit() {
    const basis = axes(), lo = [Infinity,Infinity,Infinity], hi = lo.map(v => -v);
    // Leave space for a guide when switching between a map and its overlay.
    const target = !included.size || (included.size === pieces.length && guide) ? models : shown();
    for (const {v} of target.map(onCanvas).concat(outlines())) {
        for (let k = 0; k < 3; k++) {
            const r = basis[k];
            for (let i = 0; i < v.length; i += 3) {
                const x = v[i]*r[0] + v[i+1]*r[1] + v[i+2]*r[2];
                if (x < lo[k]) lo[k] = x;
                if (x > hi[k]) hi[k] = x;
            }
        }
    }
    const mid = lo.map((x,i) => (x + hi[i])/2);
    centre = [0,1,2].map(i => mid[0]*basis[0][i] + mid[1]*basis[1][i] + mid[2]*basis[2][i]);
    pixels = Math.min(canvas.clientWidth*.86/Math.max(.01, hi[0]-lo[0]),
        (canvas.clientHeight-106)*.91/Math.max(.01, hi[1]-lo[1]));
    panX = 0;
    panY = 5;
    redraw();
}

// Orthographic triangle rasterisation with depth testing, including on
// workstations with WebGL disabled. The guide has a second depth buffer.
function drawMesh(m, target, basis, w, h, s, tx, ty) {
    const {v, normal:n, projected:p, f} = m;
    const [u,d,t] = basis;
    const {depth, labels, light} = target;
    for (let i = 0, j = 0; i < v.length; i+=3, j+=4) {
        const x = v[i]-centre[0], y = v[i+1]-centre[1], z = v[i+2]-centre[2];
        p[j] = (u[0]*x+u[1]*y+u[2]*z)*s+tx;
        p[j+1] = (d[0]*x+d[1]*y+d[2]*z)*s+ty;
        p[j+2] = (t[0]*x+t[1]*y+t[2]*z)*s;
        const nx = n[i]*u[0]+n[i+1]*u[1]+n[i+2]*u[2];
        const ny = n[i]*d[0]+n[i+1]*d[1]+n[i+2]*d[2];
        const nz = n[i]*t[0]+n[i+1]*t[1]+n[i+2]*t[2];
        const lum = (nz < 0 ? -1 : 1)*(-.4*nx-.52*ny+.745*nz);
        p[j+3] = .65 + .39*Math.max(0,lum) + .07*Math.abs(nz);
    }
    for (let i = 0; i < f.length; i+=3) {
        const a = f[i]*4, b = f[i+1]*4, c = f[i+2]*4;
        const ax = p[a], ay = p[a+1], az = p[a+2], al = p[a+3];
        const bx = p[b], by = p[b+1], cx = p[c], cy = p[c+1];
        const x0 = Math.max(0,Math.ceil(Math.min(ax,bx,cx)));
        const x1 = Math.min(w-1,Math.floor(Math.max(ax,bx,cx)));
        const y0 = Math.max(0,Math.ceil(Math.min(ay,by,cy)));
        const y1 = Math.min(h-1,Math.floor(Math.max(ay,by,cy)));
        if (x0 > x1 || y0 > y1) continue;
        const dx = bx-ax, dy = by-ay, ex = cx-ax, ey = cy-ay;
        const det = dx*ey-dy*ex;
        if (Math.abs(det)<1e-9) continue;
        const du = ey/det, dv = -dy/det, dz = p[b+2]-az, ez = p[c+2]-az;
        const dl = p[b+3]-al, el = p[c+3]-al;
        for (let y=y0; y<=y1; y++) {
            let u=(x0-ax)*du-(y-ay)*ex/det;
            let v=(x0-ax)*dv+(y-ay)*dx/det;
            let j=y*w+x0;
            for (let x=x0; x<=x1; x++,j++,u+=du,v+=dv) {
                if (u < -1e-6 || v < -1e-6 || u+v > 1.000001) continue;
                const z=az+u*dz+v*ez;
                if (z>depth[j]) {
                    depth[j]=z;
                    light[j]=al+u*dl+v*el;
                    labels[j]=m.i+1;
                }
            }
        }
    }
}
// Anchor each tag to a visible pixel of its own sherd. The projected
// centre alone can fall in a hole or on another piece of the assembly.
const tags = pieces.map(m => {
    const b=document.createElement("button");
    b.type="button";
    b.textContent=m.name;
    b.dataset.id=m.name;
    b.hidden=true;
    b.setAttribute("aria-label","Inspect "+m.name);
    b.onclick=()=>select(m);
    $("tags").append(b);
    return b;
});
function placeTags(w,h,ratio,fast) {
    const hide=fast || !$("labels").checked;
    $("tags").hidden=hide;
    if (hide) return;
    const bins=tags.map((el,i) => ({el,i,x:0,y:0,n:0,cost:Infinity}));
    const step=Math.max(2,Math.ceil(2*ratio));
    for (let y=0;y<h;y+=step) for (let x=0;x<w;x+=step) {
        const o=bins[owner[y*w+x]-1];
        if (o) {o.x+=x;o.y+=y;o.n++;}
    }
    const off=Math.round(10*ratio), side=Math.round(20*ratio);
    for (const o of bins) if (o.n) {o.x/=o.n;o.y/=o.n;}
    for (let y=off;y<h-off;y+=step) for (let x=side;x<w-side;x+=step) {
        const k=y*w+x, label=owner[k], o=bins[label-1];
        if (!o) continue;
        const cost=(x-o.x)**2+(y-o.y)**2 +
            (owner[k-side]!==label || owner[k+side]!==label ? side*side : 0) +
            (owner[k-off*w]!==label || owner[k+off*w]!==label ? off*off : 0);
        if (cost<o.cost) {o.cost=cost;o.u=x/ratio;o.v=y/ratio;}
    }
    const placed=[];
    const cw=w/ratio,ch=h/ratio;
    for (const o of bins.sort((a,b)=>b.n-a.n)) {
        const {u,v,el}=o;
        el.hidden=!isFinite(o.cost) || o.n<6 || v<55 || v>ch-28 ||
            (v>ch-154 && u>cw-90) || (v>ch-76 && u<146) ||
            placed.some(p=>Math.abs(u-p.u)<48 && Math.abs(v-p.v)<25);
        if (el.hidden) continue;
        el.style.left=u+"px";el.style.top=v+"px";
        el.setAttribute("aria-pressed",String(o.i===focused?.i));
        placed.push(o);
    }
}
const buffer = len => ({depth:new Float32Array(len).fill(-Infinity), labels:new Uint16Array(len),
    light:new Float32Array(len)});
function paint(fast) {
    const cw=canvas.clientWidth, ch=canvas.clientHeight;
    if (cw < 1 || ch < 1 || !centre) return;
    const ratio=Math.min(fast ? .72 : Math.max(1.45,devicePixelRatio),
        Math.sqrt((fast ? 390000 : 3300000)/(cw*ch)));
    const w=Math.max(1,Math.round(cw*ratio)),h=Math.max(1,Math.round(ch*ratio));
    if (canvas.width !== w) canvas.width=w;
    if (canvas.height !== h) canvas.height=h;
    const s=pixels*ratio, tx=w/2+panX*ratio, ty=h/2+panY*ratio, basis=axes();
    const clay=buffer(w*h), overlay=withGuide() ? buffer(w*h) : null;
    for (const m of shown()) drawMesh(onCanvas(m), m.guide ? overlay : clay, basis,w,h,s,tx,ty);
    owner=clay.labels;
    const pic=ctx.createImageData(w,h), rgba=pic.data, z=clay.depth;
    const palette=models.map(displayColour);
    const opacity=Number($("alpha").value)/100;
    const stride=Math.max(2,Math.round(3.4*ratio));
    for (let i=0,j=0;i<owner.length;i++,j+=4) {
        const id=owner[i];
        if (id) {
            let l=clay.light[i];
            if (owner[i-1] !== id || owner[i-w] !== id) l*=.7;
            if (!fast) {
                const shadow=Math.max(0,z[i-stride]-z[i],z[i-w*stride]-z[i],
                    z[i+stride]-z[i],z[i+w*stride]-z[i]);
                if (shadow>1) l*=1-.21*Math.min(1,(shadow-1)/(stride*2));
            }
            if (focused && focused.i+1 !== id) l*=.62;
            const c=palette[id-1];
            rgba[j]=l*c[0];rgba[j+1]=l*c[1];rgba[j+2]=l*c[2];rgba[j+3]=255;
        }
        if (overlay && overlay.labels[i] && overlay.depth[i]>z[i]) {
            const a=id ? opacity*.84 : 1, b=1-a;
            const c=palette[guide.i], l=overlay.light[i];
            for(let k=0;k<3;k++) rgba[j+k]=b*rgba[j+k]+a*l*c[k];
            if (!id) rgba[j+3]=255*opacity;
        }
    }
    const previous=outlines();
    if(previous.length){
        const ghost=buffer(w*h);
        for(const m of previous)drawMesh(m,ghost,basis,w,h,s,tx,ty);
        paintOutlines(rgba,ghost.labels,w,h,ratio);
    }
    ctx.putImageData(pic,0,0);
    placeTags(w,h,ratio,fast);
    pin(basis,s,tx,ty,w,h,ratio);
    const want=Math.min(98,cw*.21)/pixels;
    const step=10**Math.floor(Math.log10(want));
    const mm=step*(want>=5*step?5:want>=2*step?2:1);
    $("mark").style.width=mm*pixels+"px";
    set("distance",Number(mm.toPrecision(5))+" mm");
    $("loading").hidden=true;
}
let frameId=0, settle;
function redraw(fast=false) {
    if (frameId) cancelAnimationFrame(frameId);
    clearTimeout(settle);
    frameId=requestAnimationFrame(() => {frameId=0;paint(fast);});
    if (fast) settle=setTimeout(() => redraw(),135);
}

// A partial download rebuilds the scene and binary ranges. Hidden pieces
// are absent from the file, even in an editor that shows unreferenced nodes.
function saveGLB(parts) {
    if (!arrangement && parts.length===models.length) return raw;
    const n=parts.filter(m=>!m.guide).length;
    const sceneName=info.trial===null ? info.label : n===info.count ? record.description :
        [info.label,scaleText,caption(n)].join(" · ");
    const tree={asset:doc.asset,scene:0,scenes:[{name:sceneName,nodes:[]}],nodes:[],
        meshes:[],materials:[],bufferViews:[],accessors:[],buffers:[]};
    const blocks=[];
    let length=0;
    function include(index) {
        const a=doc.accessors[index], view=doc.bufferViews[a.bufferView];
        const id=tree.accessors.length;
        tree.accessors.push({...a,bufferView:id});
        tree.bufferViews.push({...view,byteOffset:length});
        const size=(view.byteLength+3)&~3;
        blocks.push(raw.subarray(bin+view.byteOffset,bin+view.byteOffset+size));
        length+=size;
        return id;
    }
    parts.forEach((part,k) => {
        const node=doc.nodes[part.i], mesh=doc.meshes[node.mesh], p=mesh.primitives[0];
        tree.scenes[0].nodes.push(k);
        tree.nodes.push({...node,mesh:k});
        tree.materials.push(doc.materials[p.material]);
        const attributes={POSITION:include(p.attributes.POSITION),NORMAL:include(p.attributes.NORMAL)};
        tree.meshes.push({...mesh,primitives:[{...p,material:k,attributes,indices:include(p.indices)}]});
    });
    tree.buffers.push({byteLength:length});
    const json=new TextEncoder().encode(JSON.stringify(tree)), size=(json.length+3)&~3;
    const out=new Uint8Array(28+size+length);
    const meta=new DataView(out.buffer);
    [0x46546c67,2,out.length,size,0x4e4f534a].forEach((x,i) => meta.setUint32(i*4,x,true));
    out.fill(32,20,20+size);
    out.set(json,20);
    meta.setUint32(20+size,length,true);
    meta.setUint32(24+size,0x004e4942,true);
    let offset=28+size;
    for (const block of blocks) {out.set(block,offset);offset+=block.length;}
    return out;
}
function saveOBJ(parts) {
    const text=["# Sherd Fit. Display copy. Millimetres, Z up. Gaps left open."];
    const source=doc.asset.extras;
    if (source.meaning) text.push("# "+source.meaning.replaceAll("°"," degrees").replace(/[^\x20-\x7e]/g," "), "# Placement SHA256 "+source.placement_sha256);
    if (record.fullHint) text.push("# Layout "+source.layout, "# "+record.meaning);
    if (source.study_sha256) text.push("# Study SHA256 "+source.study_sha256,
        "# Layout "+source.layout+" at "+Number((100*source.guide_scale).toFixed(4))+" percent of the drawing");
    let offset=1;
    for (const {name,v,f,guide} of parts) {
        if (guide) text.push("# Hypothetical reference only");
        text.push("o "+name,"g "+name);
        for (let i=0;i<v.length;i+=3) {
            text.push("v "+v[i].toFixed(6)+" "+v[i+1].toFixed(6)+" "+v[i+2].toFixed(6));
        }
        for (let i=0;i<f.length;i+=3) text.push("f "+(offset+f[i])+" "+(offset+f[i+1])+" "+(offset+f[i+2]));
        offset+=v.length/3;
    }
    return text.join("\n")+"\n";
}
function download(ext) {
    if (!included.size) return;
    const nodes=shown();
    const file=new Blob([ext==="glb" ? saveGLB(nodes) : saveOBJ(nodes)],
        {type:ext==="glb" ? "model/gltf-binary" : "model/obj"});
    const slug=record.title.replace(/[^a-zA-Z0-9_-]+/g,"-").slice(0,55).replace(/^-+|-+$/g,"");
    const selection=scope.value==="custom" ? "selected-"+included.size : scope.value;
    const source=doc.asset.extras.study_sha256;
    const study=source ? scaleText.slice(0,-1)+"pct-"+source.slice(0,8) : "";
    const name=[slug || "Sherd-Fit",info.key,study,selection,withGuide()?"with-guide":"","preview"]
        .filter(Boolean).join("-")+"."+ext;
    // Treat a save as a top-level download. Firefox can interpret a
    // link in srcdoc as a blocked attempt to navigate the model frame.
    const host=arrangement ? window.parent : window;
    const a=host.document.createElement("a");
    const url=host.URL.createObjectURL(file);
    a.href=url;a.download=name;
    host.document.body.append(a);a.click();a.remove();
    host.setTimeout(() => host.URL.revokeObjectURL(url),45000);
    $("saved").hidden=false;
    set("saved","Download prepared · "+name);
}
$("glb").onclick=() => download("glb");
$("obj").onclick=() => download("obj");

function addChoice(name,label,group=scope) {
    const option=document.createElement("option");
    option.value=name;option.textContent=label;
    group.append(option);
}
function category(label) {
    const group=document.createElement("optgroup");
    group.label=label;scope.append(group);
    return group;
}
addChoice("", "All "+caption(pieces.length));
if (sections.length>1 || (sections.length && pieces.some(m => !m.group))) {
    const group=category("Joined sections");
    for (const key of sections) addChoice(key, key+" · "+caption(pieces.filter(m => m.group===key).length),group);
}
const custom = document.createElement("option");
custom.disabled=true;custom.value="custom";custom.hidden=true;
scope.append(custom);
const singles=category("Individual sherds");
const checks=[], buttons=[];
for (const m of pieces) addChoice(m.name,m.name+" · "+items.get(m.name).file,singles);
function box(group, members, label) {
    const input=document.createElement("input");
    input.type="checkbox";input.checked=true;
    input.setAttribute("aria-label","Include "+label);
    input.onchange=() => {
        for (const m of members) {
            if (input.checked) included.add(m.name);else included.delete(m.name);
        }
        showSelection(input.checked);
    };
    group.append(input);
    checks.push({input,members});
}
for (const key of [...sections, ""]) {
    const members=pieces.filter(m=>m.group===key);
    if (!members.length) continue;
    if (members.length>1 && (sections.length>1 || members.length<pieces.length)) {
        const heading=document.createElement("label");
        const name=key || (record.links_separated?"Shown individually":"Loose sherds");
        box(heading,members,name);
        heading.append(name+" · "+caption(members.length));
        $("list").append(heading);
    }
    for (const m of members) {
        const row=document.createElement("div");
        const b=document.createElement("button"), dot=document.createElement("i"), title=document.createElement("span");
        box(row,[m],m.name);
        b.dataset.piece=m.name;
        b.type="button";
        dot.style.backgroundColor=m.hex;
        title.textContent=m.name+" · "+items.get(m.name).file;
        b.append(dot,title);
        b.onclick=() => {
            if (!included.has(m.name)) {
                included.add(m.name);
                showSelection(true);
            }
            select(m);
        };
        buttons.push(b);
        row.append(b);
        $("list").append(row);
    }
}
function select(m) {
    focused=focused === m ? null : m;
    $("pick").hidden=!focused;
    if (focused) {
        $("swatch").style.backgroundColor="rgb("+displayColour(m).join(",")+")";
        set("selected",m.name+" · "+items.get(m.name).file+(m.group ? " · "+m.group : ""));
        $("only").hidden=$("hide").hidden=included.size<2;
    }
    for (const button of buttons) {
        button.setAttribute("aria-pressed",String(button.dataset.piece===focused?.name));
    }
    redraw();
}
function update() {
    const count=included.size;
    set("headline",count===pieces.length ? headline : count+" of "+pieces.length+" shown");
    set("summary",count ? caption(count)+(withGuide() ? " + guide" : " · no guide") :
        "Choose at least one sherd.");
    $("level").hidden=!withGuide();
    $("saved").hidden=true;
    $("glb").disabled=$("obj").disabled=!count;
    $("empty").hidden=Boolean(count);
    $("restore").hidden=count===pieces.length;
    for (const {input,members} of checks) {
        const n=members.filter(m=>included.has(m.name)).length;
        input.checked=n===members.length;
        input.indeterminate=n>0 && n<members.length;
    }
}
function showSelection(refit,keep=false) {
    if(!keep)wish=null;
    reflectSelection();
    const parts=visible();
    let name="custom";
    if (included.size===pieces.length) name="";
    else if (included.size===1) name=parts[0].name;
    else if (parts.length && parts[0].group &&
        pieces.every(m => included.has(m.name)===(m.group===parts[0].group))) name=parts[0].group;
    custom.textContent="Custom · "+caption(parts.length);
    custom.hidden=name!=="custom";
    scope.value=name;
    select(null);update();
    if (refit || !included.size) fit();
}
function changeScope(value) {
    included.clear();
    for (const m of pieces) if (!value || m.name===value || m.group===value) included.add(m.name);
    showSelection(true);
}
$("all").onclick=$("restore").onclick=()=>changeScope("");
$("none").onclick=()=>{included.clear();showSelection(true);};
$("hide").onclick=()=>{if (focused) {included.delete(focused.name);showSelection(false);} };
$("only").onclick=() => {if (focused) changeScope(focused.name);};
$("clear").onclick=() => select(null);
scope.onchange=() => changeScope(scope.value);
$("clay").onchange=$("labels").onchange=() => {
    if(focused)$("swatch").style.backgroundColor="rgb("+displayColour(focused).join(",")+")";
    redraw();
};
$("guide-box").hidden=!guide;
if (guide) {
    const ref=record.reference;
    const note=ref.ignore_marked || ref.regions ?
        " The overlay includes areas omitted from the fit." : "";
    set("guide-caption",ref.file+" · "+scaleText+" · separate object."+note);
    $("guide").onchange=() => {update();if (scope.value) fit();else redraw();};
    $("alpha").oninput=() => {set("amount",$("alpha").value+"%");redraw(true);};
}
function zoom(f,x=0,y=0) {
    const next=clamp(pixels*f,.0001,100000);
    panX=x+(panX-x)*next/pixels;panY=y+(panY-y)*next/pixels;
    pixels=next;
    redraw(true);
}
function rotate(x,y) {
    if (lastView) orient(null);
    yaw-=x;pitch=clamp(pitch+y,-90,90);
    redraw(true);
}
function view(key) {orient(key);fit();}
document.querySelectorAll("[data-view]").forEach(b => {b.onclick=() => view(b.dataset.view);});
$("plus").onclick=() => zoom(1.26);
$("minus").onclick=() => zoom(1/1.26);
$("fit").onclick=fit;
canvas.addEventListener("wheel",e => {
    e.preventDefault();
    const r=canvas.getBoundingClientRect();
    const delta=e.deltaY*(e.deltaMode===1 ? 16 : e.deltaMode===2 ? r.height : 1);
    zoom(Math.exp(clamp(-delta*.0016,-.45,.45)), e.clientX-r.left-r.width/2, e.clientY-r.top-r.height/2);
},{passive:false});
canvas.onkeydown=e => {
    const action={
        ArrowLeft:()=>rotate(-8,0),ArrowRight:()=>rotate(8,0),
        ArrowUp:()=>rotate(0,8),ArrowDown:()=>rotate(0,-8),
        "+":()=>zoom(1.18),"=":()=>zoom(1.18),"-":()=>zoom(1/1.18),
        Home:()=>view("home"),Escape:()=>select(null)
    }[e.key];
    if (action) {e.preventDefault();action();}
};
const pointers=new Map();
let click=null;
function pair() {
    const [a,b]=Array.from(pointers.values());
    return [(a.x+b.x)*.5,(a.y+b.y)*.5,Math.hypot(a.x-b.x,a.y-b.y)];
}
canvas.oncontextmenu=e=>e.preventDefault();
canvas.onpointerdown=e => {
    canvas.setPointerCapture(e.pointerId);
    pointers.set(e.pointerId,{x:e.clientX,y:e.clientY});
    click=pointers.size===1 && e.button===0 ? [e.clientX,e.clientY] : null;
};
canvas.onpointermove=e => {
    if (!pointers.has(e.pointerId)) return;
    const old=pointers.get(e.pointerId), before=pointers.size===2 ? pair() : null;
    const dx=e.clientX-old.x,dy=e.clientY-old.y;
    if (click && Math.hypot(e.clientX-click[0],e.clientY-click[1])<3) return;
    click=null;
    pointers.set(e.pointerId,{x:e.clientX,y:e.clientY});
    if (before) {
        const [x,y,s]=pair();
        panX+=x-before[0];panY+=y-before[1];
        const r=canvas.getBoundingClientRect();
        zoom(clamp(s/Math.max(before[2],1),.7,1.5),x-r.left-r.width/2,y-r.top-r.height/2);
    } else if (e.shiftKey || (e.buttons&6)) {
        panX+=dx;panY+=dy;redraw(true);
    } else rotate(dx*.42,dy*.42);
};
canvas.onpointerup=e => {
    if (click && owner) {
        const rect=canvas.getBoundingClientRect();
        const x=Math.floor((e.clientX-rect.left)*canvas.width/rect.width);
        const y=Math.floor((e.clientY-rect.top)*canvas.height/rect.height);
        select(models[owner[y*canvas.width+x]-1] || null);
    }
    click=null;pointers.delete(e.pointerId);redraw();
};
canvas.onlostpointercapture=canvas.onpointercancel=e => {
    if (pointers.delete(e.pointerId)) {click=null;redraw();}
};
canvas.ondblclick=fit;
// The pin follows the three-dimensional position even when hidden under
// a wall. The cut uses the source triangles, independent of the preview.
const screen=record.overlaps;
const alerts=screen?.warnings || [];
const panel=$("overlaps"), pairs=$("overlap-choice");
let warning=null, planeIndex=0;
function displayColour(m) {
    if($("clay").checked && !m.guide)return [200,138,99];
    if(panel.open && warning) {
        if(m.name===warning.first)return [55,145,194];
        if(m.name===warning.second)return [208,105,55];
        return [181,175,158];
    }
    return m.rgb;
}
function pin(basis,scale,dx,dy,w,h,ratio) {
    const mark=$("target");
    mark.hidden=true;
    if (!warning || !panel.open || !included.has(warning.first) || !included.has(warning.second)) return;
    const d=warning.model_point_mm.map((x,i)=>x-centre[i]);
    const at=row=>row[0]*d[0]+row[1]*d[1]+row[2]*d[2];
    const x=dx+scale*at(basis[0]), y=dy+scale*at(basis[1]);
    if(x<0 || y<0 || x>w || y>h)return;
    mark.style.left=x/ratio+"px";mark.style.top=y/ratio+"px";
    mark.hidden=false;
}
function plotCut(index) {
    planeIndex=index;
    const svg=$("cross"), cut=warning.cut;
    $("overlap-cut").hidden=!cut;
    if(!cut)return;
    $("through").setAttribute("aria-pressed",String(!index));
    $("across").setAttribute("aria-pressed",String(!!index));
    const side=300, mid=side/2, scale=mid/cut.radius_mm;
    svg.setAttribute("viewBox","0 0 300 300");
    svg.replaceChildren();
    function add(type,attrs) {
        const el=document.createElementNS("http://www.w3.org/2000/svg",type);
        for(const [k,v] of Object.entries(attrs))el.setAttribute(k,v);
        svg.append(el);
        return el;
    }
    const colours=["#075985","#a23c10"];
    const bar=cut.radius_mm>10?5:2;
    for(let i=-Math.floor(cut.radius_mm/bar);i<=cut.radius_mm/bar;i++) {
        const j=mid+i*scale*bar;
        add("path",{d:"M0 "+j+"H300M"+j+" 0V300",stroke:"#e3dfd2"});
    }
    cut.views[index].lines.forEach((a,k)=>{
        const commands=[];
        for(let i=0;i<a.length;i+=4) {
            commands.push("M"+(mid+a[i]*scale/1000)+" "+(mid-a[i+1]*scale/1000)
                +"L"+(mid+a[i+2]*scale/1000)+" "+(mid-a[i+3]*scale/1000));
        }
        add("path",{d:commands.join(""),fill:"none",stroke:colours[k],"stroke-width":2.1,"stroke-linecap":"round"});
    });
    if(!index)cut.feet_mm.forEach(([x,y],i)=>{
        const cx=mid+x*scale, cy=mid-y*scale;
        add("line",{x1:mid,y1:mid,x2:cx,y2:cy,stroke:colours[i],"stroke-width":1.5,"stroke-dasharray":"2 3"});
        add("circle",{cx,cy,r:3.6,fill:colours[i],stroke:"white","stroke-width":1.2});
    });
    add("circle",{cx:mid,cy:mid,r:4.1,stroke:"#30261f","stroke-width":2,fill:"white"});
    add("rect",{x:7,y:265,width:bar*scale+57,height:26,rx:4,fill:"#fffefa",opacity:.95});
    add("path",{d:"M14 274v7h"+bar*scale+"v-7",stroke:"#23433c","stroke-width":1.5,fill:"none"});
    add("text",{x:20+bar*scale,y:282,fill:"#23433c","font-size":12}).textContent=bar+" mm";
}
function inspect(hit,chain=false) {
    warning=hit;
    panel.open=true;
    pairs.value=hit.first+"-"+hit.second;
    const {first,second,path,surfaces,open_scans}=hit;
    $("overlap-path").hidden=path.length<3;
    set("overlap-relation",path.length===2?"A proposed join connects these sherds.":
        path.length>2?"Connected through "+path.slice(1,-1).join(" → ")+". No direct join.":"No saved join path.");
    set("overlap-scan",open_scans.length?"Open or inconsistent scan geometry on "+open_scans.join(" and ")+". Inspect the clay.":
        hit.self_crossing?.length?"Folded triangles on "+hit.self_crossing.join(" and ")+". Inspect the clay.":
        "The point tested inside both scans. Check the fit against the clay.");
    const labels=$("nearby").children;
    [first,second].forEach((k,i)=>labels[i].textContent=k+" · "+surfaces[i].distance.toFixed(2)+" mm");
    included.clear();
    for(const k of chain && path.length>2?path:[first,second]) included.add(k);
    $("labels").checked=true;
    $("clay").checked=false;
    plotCut(planeIndex);
    showSelection(true);
}
if(screen) {
    panel.hidden=false;
    panel.classList.toggle("empty",!alerts.length);
    set("overlap-title",alerts.length?"Inspect possible overlaps ("+alerts.length+")":"How overlaps were checked");
    set("overlap-counts","Checked "+(screen.tested+screen.skipped)+" pairs within sections. Found "+
        screen.crossings+" surface crossings, including small ones. "+screen.skipped+
        " pairs lacked two closed, consistently wound surfaces. A clean screen cannot establish clearance.");
    if(alerts.length) {
        $("overlap-panel").hidden=false;
        for(const hit of alerts) pairs.add(new Option(hit.section+" · "+hit.first+" + "+hit.second,hit.first+"-"+hit.second));
        $("overlap-show").onclick=pairs.onchange=()=>inspect(alerts[pairs.selectedIndex]);
        $("overlap-path").onclick=()=>inspect(alerts[pairs.selectedIndex],true);
        $("overlap-finish").onclick=()=>{
            panel.open=false;
            warning=null;
            changeScope("");
            panel.querySelector("summary").focus();
        };
        $("through").onclick=()=>plotCut(0);
        $("across").onclick=()=>plotCut(1);
        panel.ontoggle=()=>{
            if(panel.open && !warning)inspect(alerts[0]);
            else {
                if(focused)$("swatch").style.backgroundColor="rgb("+displayColour(focused).join(",")+")";
                redraw();
            }
        };
    }
}

function preset() {
    const query=new URLSearchParams(location.hash.slice(1));
    const key=query.get("inspect");
    const hit=alerts.find(x=>x.first+"-"+x.second===key);
    if(hit){
        inspect(hit,query.get("path")==="1");
        return;
    }
    panel.open=false;
    warning=null;
    const ids=(query.get("show") || "").split(",").filter(Boolean);
    const valid=ids.every(k => pieces.some(m=>m.name===k || m.group===k));
    included.clear();
    for (const m of pieces) {
        if (!valid || !ids.length || ids.includes(m.name) || ids.includes(m.group)) included.add(m.name);
    }
    $("labels").checked=query.get("labels")==="1";
    $("guide").checked=Boolean(guide && query.get("guide")==="1");
    showSelection(true);
}
if (record.unchecked_links?.length) {
    $("held").hidden=false;
    const held=new Set(record.held_links || (record.links_separated ? record.unchecked_links : []));
    const mixed=held.size>0 && held.size<record.unchecked_links.length;
    set("held-title",mixed?"Separated and retained joins":held.size?"Shown apart":"Check these joins");
    for (const key of record.unchecked_links) {
        const b=document.createElement("button");
        b.type="button";
        b.textContent=key.replace("-"," + ")+(mixed?(held.has(key)?" · apart":" · retained"):"");
        b.onclick=()=>{
            const ids=key.split("-");
            const sections=pieces.filter(m=>ids.includes(m.name) && m.group).map(m=>m.group);
            included.clear();
            for (const m of pieces) if (ids.includes(m.name) || sections.includes(m.group)) included.add(m.name);
            $("labels").checked=true;
            showSelection(true);
        };
        $("links").append(b);
    }
}
const deltaRows=[];
let wish=null;
function reflectSelection() {
    if(!diff)return;
    for(const {button,members} of deltaRows)button.setAttribute("aria-pressed",
        String(members.length===included.size && members.every(k=>included.has(k))));
    const missing=wish?.filter(k=>!included.has(k)) || [];
    $("selection-note").hidden=missing.length===0;
    if(missing.length)set("selection-note",missing.length+(missing.length===1?" selected sherd is":" selected sherds are")+
        " absent from this layout. Use Restore all for the current layout.");
}
function comparing() {
    if(!diff)return;
    $("relative").hidden=false;
    const changeCount=diff.rows.length;
    const start=diff.fixed?"Holding "+diff.fixed+" still. ":"Both layouts use the guide axes. ";
    set("changes",start+(changeCount?"Select a row to isolate it. Select again for all.":"No sherd occurs in both layouts."));
    set("differences","Only in the active layout · "+(diff.onlyHere.join(", ")||"none")+
        ". Only in the comparison · "+(diff.onlyThere.join(", ")||"none")+".");
    drawBefore.disabled=!changeCount;
    drawBefore.onchange=()=>redraw();
    const group=m=>m.group || m.name;
    for(const row of diff.rows) {
        const button=document.createElement("button"),value=document.createElement("span");
        const members=pieces.filter(m=>[diff.fixed,row.k].includes(group(m))).map(m=>m.name);
        button.type="button";
        button.dataset.section=row.k;
        button.textContent=row.k;
        button.title=row.name+(row.points?" · "+row.points.toLocaleString("en")+" wall points":"");
        value.textContent=row.k===diff.fixed?"Held still":
            (row.mm===null?"":row.mm.toFixed(1)+" mm · ")+row.angle.toFixed(1)+"°";
        button.append(value);
        button.onclick=()=>{
            if(button.getAttribute("aria-pressed")==="true")changeScope("");
            else {
                included.clear();for (const k of members)included.add(k);
                showSelection(true);
            }
        };
        deltaRows.push({button,members});
        $("deltas").append(button);
    }
}
function restoreSelection() {
    const ids=record.show || record.camera?.selected;
    if(!ids || !ids.length)return;
    const selected=pieces.filter(m=>ids.includes(m.name) || ids.includes(m.group));
    if(!selected.length && !diff)return;
    included.clear();
    for(const m of selected)included.add(m.name);
    wish=record.show ? [...included] : ids;
    showSelection(true,true);
}
comparing();
orient("home");
preset();
restoreSelection();
window.addEventListener("hashchange",preset);
// A comparison can keep both the camera and the scale in pixels per mm.
const start=record.camera;
if(arrangement){
    window.sherdView=()=>({yaw,pitch,centre,pixels,panX,panY,lastView,guide:withGuide(),
        selected:wish || (included.size===pieces.length ? null : Array.from(included)),
        outline:drawBefore.checked,opacity:$("alpha").value,clay:$("clay").checked,labels:$("labels").checked});
    if(start){
        drawBefore.checked=start.outline!==false;
        $("labels").checked=start.labels;
        $("clay").checked=start.clay;
        $("guide").checked=Boolean(guide && start.guide);
        $("alpha").value=start.opacity;
        set("amount",$("alpha").value+"%");
        update();
        orient(start.lastView);
        yaw=start.yaw;pitch=start.pitch;
        if(start.lock){
            centre=start.centre;pixels=start.pixels;panX=start.panX;panY=start.panY;
            redraw();
        }else fit();
    }
}
let width=canvas.clientWidth,height=canvas.clientHeight;
new ResizeObserver(() => {
    if(width!==canvas.clientWidth || height!==canvas.clientHeight){
        width=canvas.clientWidth;height=canvas.clientHeight;
        if(width && height)fit();
    }
}).observe($("stage"));
})();
