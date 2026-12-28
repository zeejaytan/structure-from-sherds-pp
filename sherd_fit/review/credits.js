"use strict";

// Preview the existing wall evidence. No new pose or correspondence is proposed.
// The guide and observations are already in the page. Only keep one size decoded.
function createGuidePreview() {
  if(!G.contacts)return ()=>{};
  const chart=$("credit-overlay"), sizeMenu=$("credit-size"), choiceMenu=$("credit-select");
  const amber=$("credit-marked"), marks=$("credit-marks"), details=$("credit-details");
  let points=[], last, selection, perspective, snapshot, draft=false;
  const ticks=65535;
  function decode(row){
    const bytes=atob(row.xyz);
    const data=new Uint16Array(bytes.length/2);
    for(let i=0;i<data.length;i++)data[i]=bytes.charCodeAt(2*i)+256*bytes.charCodeAt(2*i+1);
    return data;
  }
  function selectSize(n){
    const previous=choiceMenu.value;
    last=n;
    sizeMenu.value=String(n);
    choiceMenu.replaceChildren(new Option("All mapped sherds",""));
    points=Object.entries(G.contacts[n]).map(([id,row])=>{
      const data=decode(row);
      const count=data.length/3;
      const section=R.scans[id].section;
      return {id,section,area:R.scans[id].skin_mm2,all:row.samples,firstMark:count-row.marked,data,count};
    });
    for(const p of points)choiceMenu.add(new Option(number(p.id)+"  ·  "+p.section,p.id));
    if(points.some(p=>p.id===previous))choiceMenu.value=previous;
    $("credit-file").disabled=!points.length;
    choiceMenu.disabled=!points.length;
  }
  function added(box){
    // Exclusions present in the saved fit are already accounted for. In
    // particular a contact right on a clipped boundary keeps its credit.
    return !(ref.regions?.boxes||[]).some(([lo,hi])=>
      lo.every((x,a)=>x<=box[0][a]&&hi[a]>=box[1][a]));
  }
  function outline(raw){
    const scaled=raw.map(p=>p.map(x=>x*ticks));
    return scaled.map((p,i)=>p.map(x=>{
      if(x===0||x===ticks)return [x,x,x];
      return [x,x+(i?-.5:.5),x+(i ? .5 : -.5)];
    }));
  }
  function inside(b,x,y,z,j){
    return x>=b[0][0][j]&&x<=b[1][0][j]&&y>=b[0][1][j]&&y<=b[1][1][j]&&z>=b[0][2][j]&&z<=b[1][2][j];
  }
  function score(all,view){
    const [w,h]=view.dims, [ax,ay]=view.axes;
    if(chart.width!==w||chart.height!==h){chart.width=w;chart.height=h}
    const ctx=chart.getContext("2d");
    ctx.clearRect(0,0,w,h);
    ctx.fillStyle="#af1539";
    const scale=R.trials[last].scale, ext=ref.extent_mm;
    const boxes=all.filter(added).map(outline), includeAmber=amber.checked;
    const groups=new Map(), rows=[];
    let edge=0, count=0, lost=0;
    for(const p of points){
      const show=marks.checked&&(!choiceMenu.value||choiceMenu.value===p.id);
      const data=p.data;
      let drop=0, low=0, high=0;
      for(let i=0;i<p.count;i++){
        const j=i*3, x=data[j],y=data[j+1],z=data[j+2];
        let sure=includeAmber&&i>=p.firstMark, hit=sure, possible=sure;
        if(!sure)for(const box of boxes){
          if(!inside(box,x,y,z,2))continue;
          possible=true;
          if(inside(box,x,y,z,0))hit=true;
          if(inside(box,x,y,z,1)){sure=true;break}
        }
        if(sure)low++;
        if(possible)high++;
        if(!hit)continue;
        drop++;
        if(show){
          const u=w/2+(data[j+ax]/ticks-.5)*ext[ax]*view.ppm;
          const v=h/2-(data[j+ay]/ticks-.5)*ext[ay]*view.ppm;
          ctx.fillRect(u-1.7,v-1.7,3.4,3.4);
        }
      }
      edge+=high-low;
      lost+=drop;
      count+=p.count;
      const before=p.count/p.all, after=(p.count-drop)/p.all;
      const g=groups.get(p.section)||{key:p.section,area:0,n:0,held:0,heldMin:0,heldMax:0,votes:0,minVotes:0,maxVotes:0};
      g.area+=p.area;
      g.n++;
      g.held+=p.area*after;
      g.heldMin+=p.area*((p.count-high)/p.all);
      g.heldMax+=p.area*((p.count-low)/p.all);
      g.votes+=Number(after>=.5);
      g.minVotes+=Number(2*(p.count-high)>=p.all);
      g.maxVotes+=Number(2*(p.count-low)>=p.all);
      groups.set(p.section,g);
      rows.push({id:p.id,before,after,drop,low,high,all:p.all,total:p.count,g});
    }
    let remain=0, min=0, max=0;
    for(const g of groups.values()){
      g.fraction=g.held/g.area;
      const pass=(support,votes)=>support>=2/3&&votes*2>g.n;
      g.ok=pass(g.fraction,g.votes);
      g.minimum=pass(g.heldMin/g.area,g.minVotes);
      g.maximum=pass(g.heldMax/g.area,g.maxVotes);
      if(g.ok)remain+=g.n;
      if(g.minimum)min+=g.n;
      if(g.maximum)max+=g.n;
    }
    rows.sort((a,b)=>(b.drop/b.all-a.drop/a.all)||a.id.localeCompare(b.id));
    return {scale,rows,lost,count,edge,remain,min,max};
  }

  function status(g){
    return g.minimum!==g.maximum?"At boundary":g.ok?"Yes":"No";
  }
  function paint(value,temporary){
    const {rows,count,lost,remain,min,max,edge,scale}=value;
    const intro=$("credit-summary");
    const all=rows.length;
    const kept=min===max?String(remain):min+"–"+max;
    const focus=rows.filter(p=>p.drop).slice(0,4).map(p=>number(p.id)).join(", ");
    const text=all?kept+" of "+all+" sherds stay in passing sections. "+lost.toLocaleString("en-AU")+
      " of "+count.toLocaleString("en-AU")+" matches set aside.":"No placed sherds at this size. Select another layout to check the wall.";
    intro.replaceChildren(document.createTextNode(text));
    if(focus)intro.append(node("span"," Most affected · "+focus));
    if(temporary||!details.open)return;
    const body=$("credit-rows");
    body.replaceChildren();
    for(const r of rows){
      const tr=node("tr");
      tr.dataset.member=r.id;
      if(choiceMenu.value===r.id)tr.className="current";
      const cells=[number(r.id),pct(r.before),pct(r.after),String(r.drop),r.g.key,pct(r.g.fraction),status(r.g)];
      cells.forEach((v,i)=>{
        const cell=node("td",v);
        if(i===2&&r.after<.5)cell.className="below";
        if(i===3)cell.append(node("b","of "+r.total));
        if(i===6&&!r.g.minimum)cell.className="below";
        tr.append(cell);
      });
      body.append(tr);
    }
    const mm=Math.max(...ref.extent_mm)*scale/(ticks*2);
    put("credit-precision","Positions are held fixed at "+percent(scale)+". Coordinates are rounded by at most "+
      (Math.ceil(mm*1000)/1000)+" mm per axis here. "+edge+" matches lie within that rounding distance of a selection boundary. "+
      "The preview counts their rounded positions. A fresh fit can move sections and produce a different result."+
      (ref.regions||ref.ignore_marked?" The saved map already excludes some surface. Clearing an old area cannot restore those matches here.":""));
  }
  function update(){
    if(last===undefined)return;
    snapshot=score(selection,perspective);
    paint(snapshot,draft);
  }
  function save(){
    if(!snapshot||draft||!snapshot.rows.length)return;
    const table=[["guide_sha256","units","size_percent","sherd","section","wall_tests","original_matches",
      "withheld_at_rounded_position","min_withheld","max_withheld","retained_fraction","section_fraction",
      "section_pass","withhold_amber","saved_fit_ignores_amber","selected_boxes","already_omitted_boxes"]];
    for(const r of snapshot.rows){
      table.push([ref.sha256,ref.units,percent(snapshot.scale).slice(0,-1),r.id,r.g.key,r.all,r.total,
          r.drop,r.low,r.high,r.after,r.g.fraction,status(r.g),amber.checked,!!ref.ignore_marked,
          JSON.stringify(selection),JSON.stringify(ref.regions?.boxes||[])]);
    }
    const quote=x=>'"'+String(x).replaceAll('"','""')+'"';
    const data=table.map(row=>row.map(quote).join(",")).join("\r\n")+"\r\n";
    const a=node("a");
    a.href=URL.createObjectURL(new Blob([data],{type:"text/csv;charset=utf-8"}));
    a.download="wall-check-"+ref.sha256.slice(0,10)+"-"+percent(snapshot.scale).slice(0,-1)+".csv";
    document.body.append(a);a.click();a.remove();
    setTimeout(()=>URL.revokeObjectURL(a.href),30000);
  }
  R.trials.forEach((t,i)=>sizeMenu.add(new Option(sizeText(i)+" · "+t.count+" mapped",i)));
  $("credit-marked-wrap").hidden=!ref.has_flags||!!ref.ignore_marked;
  $("credit-file").onclick=save;
  sizeMenu.onchange=()=>{selectSize(Number(sizeMenu.value));update()};
  choiceMenu.onchange=marks.onchange=amber.onchange=update;
  details.ontoggle=()=>{if(details.open)update()};
  $("area-preview").hidden=false;
  return (all,view,temporary,restart)=>{
    if(restart||last===undefined)selectSize(chosen);
    selection=all;
    perspective=view;
    draft=temporary;
    update();
  };
}
