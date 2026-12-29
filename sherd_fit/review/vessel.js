"use strict";
const {record:R,gallery:G}=JSON.parse(document.getElementById("payload").textContent);
const $=id=>document.getElementById(id);
const put=(id,t)=>{$(id).textContent=t};
const press=(id,yes)=>$(id).setAttribute("aria-pressed",String(yes));
const pct=f=>f>0&&f<.0005?"<0.1%":(100*f).toFixed(1)+"%";
const percent=f=>Number((100*f).toFixed(3))+"%";
const dim=v=>v.map(x=>(x/10).toFixed(1)).join(" × ")+" cm";
const cc=mm=>(mm>0&&mm<1000?"<1":Math.round(mm/1000).toLocaleString("en-AU"))+" cm³";
const number=id=>id.slice(1).replace(/^0(?=\d\d$)/,"");
const ids=unit=>unit.members.map(number).join("  ·  ");
const node=(tag,txt,cls)=>{
  const el=document.createElement(tag);
  if(txt!==undefined) el.textContent=txt;
  if(cls) el.className=cls;
  return el;
};
const names={proposed:"Possible position",ambiguous:"Several positions",overlap:"Review overlap",
  competing:"Competing for space",weak:"Limited agreement",insufficient:"Too little wall"};
const reasons={
  proposed:"One position stood out in this search. Other placements may still be possible.",
  ambiguous:"Several distinct positions give similar local agreement. Neighbours can rule some of them out.",
  overlap:"Two scans may intersect inside this section. It is shown separately and excluded from the layout.",
  competing:"There were possible positions, but other sections claimed that space.",
  weak:"No position met the wall comparison rule. A local design difference, the size or a proposed join could explain this.",
  insufficient:"The scan did not supply enough paired wall samples for this comparison."
};
const lookup=Object.fromEntries(R.sections.map(s=>[s.id,s]));
const best=R.preferred;
const turn=R.turn_check.preferred;
const inspectable=()=>chosen===best||chosen===turn;
const rows=()=>chosen===R.alternative?.preferred?R.alternative.sections:R.sections;
const keyFor=id=>chosen+":"+id;
const reading=x=>x===null?"—":pct(x);
const native=R.trials.findIndex(t=>t.scale===1);
const ref=R.reference;
const marked=ref.has_flags;
if(ref.ignore_marked||ref.regions){
  names.weak="Limited support";
  reasons.weak="No placement had enough support on the remaining areas. A missing part of the drawing, a different feature or a proposed join may explain this.";
}
let zoomed=false,magnify=1;
let chosen=best,part=null,choice=0,view="angle",layer="both",down=null;
const trial=()=>R.trials[chosen];
const frame=()=>G.frames[part ? keyFor(part.id)+"-"+choice : "size"+chosen];
const screens=()=>["angle",...Object.keys(frame().views).filter(k=>/^r\d+$/.test(k)),...G.basic.slice(1)];
const shortNames={angle:"Angle",plan:"Top",base:"Base",side:"Side",end:"End"};
const partTitle=p=>p.id.startsWith("A") ? "Section "+p.id : "Sherd "+number(p.id);
const sizeText=i=>percent(R.trials[i].scale);
const suspect=R.internal.suspected||[];
const caution=x=>"Check "+number(x.first)+" and "+number(x.second)+". "+
  (x.self_crossing?"A point appears inside both scans and is about "+x.clearance_mm.toFixed(2)+
   " mm from the nearer surface. A self-crossing prevents a solid measurement.":
   "The surfaces cross and a local test suggests a deeper clash. An open or inconsistent scan prevents a solid measurement.");
const warn=R.internal.found.map(x=>number(x.first)+" and "+number(x.second)+" overlap by a shared volume containing a "+(2*x.radius_mm).toFixed(2)+" mm ball.");
document.title=ref.file+" · Sherd Fit";
put("heading",ref.file);
put("source",R.title+"   /   "+(ref.regions?"Local exclusions":ref.ignore_marked?"Unmarked areas only":"Conservator’s guide"));
$("legend-region").hidden=!ref.regions;
put("version","Sherd Fit "+R.version+"   ·   Offline vessel study");
put("criteria","We sample the two surviving faces of the wall. Support requires a point within "+
  R.tolerance_mm.toFixed(1)+" mm of the model surface and surface directions within 35°. The closer check uses 2 mm. These thresholds describe agreement. Measurement accuracy is unknown. Wall support counts the share of all measured wall area in the active inventory that the chosen layout explains.");
put("samples","The footprint estimates the share of the reference surface near a similarly oriented scan wall. Each of "+
  R.trials[best].footprint.samples.toLocaleString("en-AU")+" samples counts once, even when two pieces are close. This includes the inside and outside. It is not a measurement of how much of the original vessel survived.");
put("sources","The scan unit is "+R.input_units+" and the model unit is "+ref.units+
  ". Distances are in millimetres. The model is scaled uniformly about its centre, including thickness. See vessel.json for positions, map.csv for scan readings and sizes.csv for all sizes.");
const folded=Object.entries(R.scans).filter(([,s])=>s.self_crossing_mm!=null).map(([id])=>number(id));
put("checks","Within existing sections, "+R.internal.tested+" pairs had closed, consistently wound surfaces for a winding check. "+
  R.internal.skipped+" pairs lacked those surfaces. "+
  (folded.length?"The surface crosses itself on "+folded.join(", ")+". These scans cannot certify a solid. ":"")+
  warn.concat(suspect.map(caution)).join(" "));
const clay=R.clay;
const problem=ref.self_crossing_mm!=null?"The guide crosses itself. Its solid volume is unreliable.":
  !clay.guide_usable?"This guide lacks a reliable closed volume.":clay.total_mm3===null?
  "An enclosure could not be measured for "+clay.unavailable.map(number).join(", ")+".":"";
const margins=clay.margins||[];
let assumption=-1;
const exceedsAt=i=>assumption<0?clay.sizes[i].exceeds_enclosures:clay.sizes[i].exceeds_bands[assumption];
if(!problem&&margins.length){
  const selects=[$("map-margin"),$("table-margin")];
  for(const picker of selects){
    picker.parentElement.hidden=false;
    picker.add(new Option("Full extent in each enclosure","-1"));
    margins.forEach(({margin_mm},i)=>picker.add(new Option("Every surface within "+margin_mm+" mm",String(i))));
    picker.onchange=()=>{
      assumption=Number(picker.value);
      for(const other of selects)other.value=picker.value;
      stats();
    };
  }
}
const span=R.span;
let spanIndex=chosen;
const spanRecord=()=>span.measurements[span[$("span-source").value]];
const tipLoss=()=>2*Number($("span-margin").value);
const minimumSpan=()=>Math.max(0,spanRecord().measured_mm-tipLoss());
function tooShort(i){
  if(!span)return false;
  const upper=span.guide.upper_mm*R.trials[i].scale;
  return minimumSpan()>upper+1.e-8*Math.max(1,upper,minimumSpan());
}
function spanReading(){
  if(!span)return;
  const i=spanIndex, candidate=R.trials[i], tips=spanRecord(), rigid=tips.members.length>1;
  const a=number(tips.tips[0]), b=number(tips.tips[1]);
  const tag=rigid?"Section "+tips.id+" · "+a+" to "+b:"Sherd "+a;
  const short=tooShort(i), width=minimumSpan(), ceiling=span.guide.upper_mm*candidate.scale;
  const enough=short?"This exact drawing is too short.":"This distance alone leaves the fit open.";
  const loss=tipLoss()?" after the tip allowance":"";
  const mm=x=>x.toFixed(1)+" mm";
  const down=x=>mm(Math.floor(10*x)/10), up=x=>mm(Math.ceil(10*x)/10);
  const left=G.spans?.[tips.id], right=G.spans?.guide;
  $("span-size").value=String(i);
  $("span-check").classList.toggle("short",short);
  $("span-inline").classList.toggle("short",tooShort(chosen));
  put("span-brief",tag+" spans "+mm(tips.measured_mm)+". "+(tooShort(chosen)?
    "The drawing at "+sizeText(chosen)+" is too short for these tips"+loss+".":
    "Check the minimum size before inferring a complete vessel."));
  put("span-summary","The measured clay requires at least "+down(width)+loss+
    ". At "+sizeText(i)+", the drawing spans at most "+up(ceiling)+". "+enough);
  put("span-start",tag+" · "+mm(tips.measured_mm));
  put("span-finish","Full drawing at "+sizeText(i)+" · "+mm(span.guide.measured_mm*candidate.scale));
  $("span-figures").hidden=!(left&&right);
  if(left&&right){
    const common=Math.min(left.ppm,right.ppm/candidate.scale);
    document.querySelectorAll("#span-figures figure").forEach((el,j)=>{
      const photo=j?right:left;
      const factor=common*(j?candidate.scale:1)/photo.ppm;
      const layer=el.querySelector(".span-frame");
      layer.style.transform="scale("+factor+")";
      const img=layer.querySelector("img");
      if(img.src!==photo.image)img.src=photo.image;
      const line=layer.querySelector("i"),[lo,hi]=photo.tips;
      line.style.left=100*lo[0]+"%";
      line.style.top=100*lo[1]+"%";
      line.style.width=100*(hi[0]-lo[0])+"%";
    });
  }
  put("span-caption","Straight distances in space, independent of the placements on the guide. "+
    (rigid?"These tips depend on the proposed joins. Switch to single sherds to test that assumption. ":
      "This distance requires no joins. ")+
    (tipLoss()?"The pictures show the original tips. ":"")+
    (span.guide.upper_mm-span.guide.measured_mm>.001?"The drawing could span more than the line shown. ":"")+
    "Check the units and the tips for scan artefacts.");
  const minimum=width/span.guide.upper_mm;
  const bound=margins[assumption]?.upper_mm3??clay.total_mm3;
  const maximum=problem?null:Math.cbrt(bound/ref.volume_mm3);
  const lower=Math.floor(1000*minimum)/10+"%", upper=Math.ceil(1000*maximum)/10+"%";
  const gap=maximum!==null&&minimum>maximum+1.e-8*Math.max(1,minimum);
  const fits=R.trials.filter((v,n)=>!tooShort(n)&&exceedsAt(n)===false);
  const list=fits.map(v=>percent(v.scale)).join(", ");
  put("span-range","Keeping the model’s proportions, the span requires at least "+lower+" of the supplied size. "+
    (maximum===null?"There is no reliable material limit for a complete shell here.":
      "To fill that exact shell, the clay check allows at most "+upper+" under the selected scan assumption. "+
      (gap?"No uniform size meets both conditions.":
       fits.length?list+" passed both initial checks. A match to the shape is still unproven.":
       "No tested size passes both checks. Sizes in between may remain possible.")+
      " A vessel with missing clay can exceed the material limit."));
  put("span-held","All distinct sherds are checked individually, including loose pieces."+
    (span.held.length?" Sections on hold ("+span.held.join(", ")+") contribute single sherds only.":"")+
    " A mixed tray can include pieces that belong elsewhere. Neither check changes the placements.");
}
if(span){
  $("span-check").hidden=false;
  $("span-inline").hidden=false;
  R.trials.forEach((t,i)=>$("span-size").add(new Option(sizeText(i),String(i))));
  if(span.single===span.strongest){
    $("span-source").value="single";
    $("span-source").parentElement.hidden=true;
  }
  $("span-size").onchange=()=>{spanIndex=Number($("span-size").value);spanReading()};
  $("span-source").onchange=$("span-margin").onchange=stats;
  $("span-open").onclick=()=>{size(spanIndex);window.scrollTo(0,0)};
  $("span-compare").onclick=()=>{
    spanIndex=chosen;
    spanReading();
    setPage(true);
    $("span-heading").focus({preventScroll:true});
    $("span-check").scrollIntoView({block:"center"});
  };
}
function inventory(t){
  const exceeds=exceedsAt(chosen);
  const item=margins[assumption];
  const limit=item?item.upper_mm3:clay.total_mm3;
  const premise=item?"Every point on the real surface of every sherd, including its breaks, must lie within "+
    item.margin_mm+" mm of a scan triangle. Check for missing scan areas. This is an assumption about the scans, separate from wall fit.":
    "Each physical sherd must lie entirely inside its scan’s convex enclosure.";
  const detail=item?"Wrapping "+clay.bands+" bands on each of the "+R.eligible+" active scans gives a combined upper limit of "+
    cc(limit)+".":"The combined convex enclosures of all "+R.eligible+" active scans hold "+cc(limit)+", including empty space across hollows.";
  const observed=R.eligible+" active scans give a rough clay estimate of "+cc(R.scan_volume_mm3)+
    ". "+R.unclosed+" failed the edge closure or orientation check. "+
    (folded.length?folded.length+" other scans have self-crossings. ":"");
  put("material",observed+(problem?problem:detail+" "+premise+" The comparison assumes a valid solid guide, with thickness scaled too."));
  $("clay").classList.toggle("short",exceeds===true);
  put("clay-reading",problem||("The guide at "+percent(t.scale)+" needs "+cc(t.volume_mm3)+" of clay. "+detail));
  put("clay-assumption",problem?"Check units and the original surfaces before drawing conclusions.":
    premise+(exceeds?" Under this assumption there is too little clay for this exact solid model. A thinner wall, different shape or smaller size can change the result.":
    " The guide is within this limit. Completeness and common origin remain unresolved."));
}
const separate=R.separate_preferred;
const score=x=>x==null?"—":x>0&&x<.0005?"<0.001":x.toFixed(3);
const split=separate!=null&&separate!==best;
$("spacing").hidden=separate==null;
if(separate!=null){
  const span=R.trials[best].scale>R.trials[separate].scale;
  const detail=R.trials.length===1?"Only one size was tested. ":
    split?"Considered separately, the sections favour "+sizeText(separate)+". Together they favour "+
      sizeText(best)+". "+(span?"The larger drawing may simply allow them more room. ":""):
    "The sections favour "+sizeText(best)+" both separately and together. ";
  put("space-summary",detail+"Positions can repeat at the wrong size or on the wrong side of a vessel.");
  $("score-detail").open=split;
  $("spacing").classList.toggle("difference",split);
}
put("score-note","Wall fit favours agreement in a simultaneous layout. "+
  (R.comparable.length?"Other sizes within 5% of its score are "+R.comparable.map(percent).join(", ")+". ":"")+
  (R.scale_edge?"The highest score is at the end of the tested range. ":"")+
  "A different form can explain a local departure. A size marked here is a working hypothesis.");
const check=R.turn_check;
$("turns").hidden=turn===null||turn===best;
put("turn-method","For each section we sample "+check.draws.toLocaleString("en-AU")+" pairs, weighted by wall area. We keep points at least "+
  check.min_mm+" mm apart whose surface directions differ by more than "+check.angle_deg+
  "°, even allowing either face of the wall. These account for "+pct(check.prevalence)+
  " of the area-weighted draws. Unplaced sections still count towards that total.");
put("extra-export",R.alternative?"Wall fit at "+sizeText(best)+" uses map.csv and models/. Wall turns at "+
  sizeText(turn)+" uses turns.csv and turns/models/. Both are recorded in vessel.json.":"The detailed layout uses map.csv and models/.");
put("chosen",(turn===best?"Wall fit & turns · ":"Wall fit · ")+sizeText(best));
if(turn!==null)put("turns","Wall turns · "+sizeText(turn));
const excluded=Object.entries(R.scans).filter(([,s])=>!s.section);
put("exclude",excluded.length?"Outside this study  ·  "+excluded.map(([k,s])=>number(k)+" ("+s.status+")").join(", "):
  "The study includes every active file. No original positions were changed.");
$("stage").style.setProperty("--wide",G.dims[0]+"/"+G.dims[1]);
$("legend-guess").hidden=!marked;

function setPage(sizes,repeats=false){
  $("repeat-page").hidden=!repeats;
  press("repeat-tab",repeats);
  $("sizes").hidden=!sizes;
  $("map").hidden=sizes||repeats;
  press("size-tab",sizes);
  press("main-tab",!sizes&&!repeats);
}
function turnBasis(t){
  const data=R.sections.map(s=>({s,weight:s.skin_mm2*check.population[s.id]}))
    .filter(x=>x.weight>0).sort((a,b)=>b.weight-a.weight);
  const total=data.reduce((a,x)=>a+x.weight,0);
  $("turn-basis").hidden=!total;
  if(!total)return;
  let placed=0,held=0;
  const table=$("turn-rows");
  table.replaceChildren();
  for(const {s,weight} of data){
    const on=s.id in t.selected;
    const withheld=t.states[s.id]==="overlap";
    if(on)placed+=weight;
    if(withheld)held+=weight;
    const tr=node("tr"),first=node("td");
    if(inspectable()&&rows().find(p=>p.id===s.id)?.offers.length){
      const button=node("button",partTitle(s));
      button.onclick=()=>{chooseUnit(s.id);$("map").scrollIntoView({block:"start"})};
      first.append(button);
    }else first.textContent=partTitle(s);
    tr.append(first,node("td",on?"Mapped":withheld?"Held for review":"Off guide",withheld?"warn":""));
    for(const value of [weight/total,t.turns.sections[s.id]?.share||0]){
      const td=node("td",pct(value)),bar=node("i");
      bar.style.width=(100*value)+"%";
      td.append(bar);
      tr.append(td);
    }
    table.append(tr);
  }
  put("turn-limit","The mapped sections contain "+pct(placed/total)+" of all measured turn pairs by weight. "+
    (held?pct(held/total)+" are in sections held for possible clashes. ":"")+
    "A low reading can reflect which sections are absent, even when individual walls fit.");
}
function stats(){
  const t=trial();
  inventory(t);
  spanReading();
  put("scale",percent(t.scale));
  put("dimensions",dim(t.extent_mm));
  put("mapped",t.count+" / "+R.eligible);
  put("uncertain",t.ambiguous_count+" with alternative positions");
  put("supported",pct(t.observed_support));
  put("close",pct(t.close_support)+" within 2 mm");
  put("area",pct(t.footprint.fraction));
  put("unused",pct(1-t.footprint.fraction)+" left open");
  const notes=[];
  const recheck=R.stability?.[String(chosen)];
  $("repeat-tab").hidden=!recheck;
  if(recheck)notes.push(recheck.consistent_count+" of "+t.count+" stayed within "+recheck.radius_mm+" mm in all "+recheck.repeats.length+" repeats.");
  if(t.count&&R.size_shifts){
    const moves=R.size_shifts,rows=moves.trials;
    const other=chosen===best?rows.filter(r=>r.comparable&&r.changed_count):[rows[chosen]];
    if(other.some(r=>r.changed_count)){
      const n=Math.max(...other.map(r=>r.changed_count));
      const label=n+" sherd"+(n===1?" moves":"s move")+" more than "+moves.radius_mm+" mm beyond resizing";
      notes.push(chosen===best?"At a similar wall score, "+label+". Compare positions across sizes.":label+" from the wall fit.");
    }
  }
  press("chosen",chosen===best);
  press("turns",chosen===turn);
  press("native",chosen===native&&chosen!==best&&chosen!==turn);
  if(!inspectable()) notes.push("Comparison size. Open Wall fit"+(turn!==null?" or Wall turns":"")+" to inspect individual positions.");
  else if(!t.count) notes.push("No positions qualified. Inspect individual trials or compare a different guide.");
  else if(chosen===turn && turn!==best){
    notes.push("This size best follows changes in direction.");
    if(R.turn_check.comparable.length)notes.push("Similar readings at "+R.turn_check.comparable.map(percent).join(", ")+".");
  }else if(R.comparable.length) notes.push("Similar wall support at "+R.comparable.map(percent).join(", ")+".");
  if((chosen===best&&R.scale_edge)||(chosen===turn&&R.trials.length>1&&(turn===0||turn===R.trials.length-1)))notes.push("Highest score at a range limit.");
  if(split)notes.push("The sections favour "+sizeText(separate)+" when tested separately. See Compare sizes.");
  const off=Object.values(t.departures).flat();
  if(off.length) notes.push("Local differences on "+off.map(number).join(", ")+".");
  if(ref.ignore_marked) notes.unshift("Only unmarked areas guided the search. Amber areas remain visible. The footprint and clay check use the full drawing.");
  if(ref.regions) notes.unshift("Violet areas cover "+pct(ref.region_share)+" of the guide and were excluded. "+
    pct(ref.fit_share)+" of the whole drawing was available for fitting. Size, volume and footprint use the full drawing.");
  if(ref.self_crossing_mm!=null) notes.push("The drawing crosses itself. Its material volume is unavailable.");
  if(R.internal.found.length) notes.push("Review the overlap between "+R.internal.found.map(v=>number(v.first)+" + "+number(v.second)).join(", ")+".");
  if(suspect.length) notes.push("Check possible clashes on "+suspect.map(v=>number(v.first)+" + "+number(v.second)).join(", ")+".");
  put("layout-check",t.overlap.surface_pairs+" pairs across separate sections or loose sherds were screened for crossings. "+
    t.overlap.tested+" pairs also had a winding check. This cannot establish full clearance.");
  if(!notes.length) notes.push("A possible layout. Uncovered areas remain open.");
  put("alert",notes.join(" "));
  const check=t.sensitivity,tw=t.turns;
  $("directions").hidden=tw.fraction===null;
  if(tw.fraction!==null){
    turnBasis(t);
    put("turn-reading",pct(tw.fraction)+" of the sampled pairs that turn agree at both ends. "+
      (marked&&!ref.ignore_marked?pct(tw.unmarked)+" agree with both ends outside marked reconstruction. ":"")+
      pct(tw.close)+" agree at 2 mm. "+(tw.score==null?"":"Closeness at both ends gives a turn score of "+score(tw.score)+" out of 1."));
    const contributors=Object.entries(tw.sections).sort((a,b)=>b[1].share-a[1].share)
      .filter(([,r])=>r.share>=.005).map(([id])=>partTitle(lookup[id]));
    put("turn-sections",(contributors.length?"Main contributions from "+contributors.join(", ")+". ":"")+
      "Before fitting, "+pct(R.turn_check.prevalence)+" of the area-weighted pairs changed direction enough to count.");
  }
  $("sensitivity").hidden=!t.count;
  $("flag-check").hidden=!marked||!!ref.ignore_marked;
  if(marked&&t.count){
    put("flag-check",pct(check.marked_share)+" of the agreement comes from marked reconstruction. "+
      "With those matches withheld, "+check.without_marked.count+" of "+t.count+" mapped sherds still belong to sections that pass.");
  }
  put("close-check","At 2 mm, "+check.at_2mm.count+" of "+t.count+" mapped sherds remain in passing sections. Positions are held fixed."+
    (part?" Counts refer to the whole layout.":""));
  $("rows").replaceChildren();
  $("score-rows").replaceChildren();
  R.trials.forEach((v,i)=>{
    const tr=node("tr");
    if(i===chosen)tr.classList.add("current");
    if(i===best)tr.classList.add("suggested");
    const values=[sizeText(i)+(i===best?" · wall fit":"")+(i===turn?" · turns":"")+(i===native?" · original":""),
      dim(v.extent_mm),v.count,v.ambiguous_count,pct(v.observed_support),reading(v.turns.fraction),pct(v.footprint.fraction),v.sensitivity.at_2mm.count,
      marked?v.sensitivity.without_marked.count:"Unmarked",clay.guide_usable?cc(v.volume_mm3):"Unavailable",
      exceedsAt(i)===null?"—":exceedsAt(i)?"Yes":"No",span?(tooShort(i)?"Yes":"Open"):"—"];
    values.forEach((val,n)=>{
      const td=node("td",String(val));
      if(n===11&&tooShort(i))td.classList.add("too-short");
      if(n===4){
        const bar=node("i");
        bar.style.width=100*v.observed_support+"%";
        td.append(bar);
      }
      tr.append(td);
    });
    const cell=node("td"), b=node("button","View");
    b.setAttribute("aria-label","View size "+sizeText(i));
    b.onclick=()=>{size(i);window.scrollTo(0,0)};
    cell.append(b);tr.append(cell);$("rows").append(tr);
    if(separate!=null){
      const line=node("tr"),first=node("th",sizeText(i));
      first.scope="row";
      line.append(first);
      if(i===chosen)line.classList.add("current");
      for(const [value,lead] of [[v.separate_fit,i===separate],[v.objective,i===best],
           [Math.max(0,v.separate_fit-v.objective),false],[v.turns.score,i===turn]]){
        const cell=node("td",score(value));
        if(lead)cell.append(node("strong"," • best"));
        line.append(cell);
      }
      const link=node("td"),open=node("button","View");
      open.setAttribute("aria-label","See layout at "+sizeText(i));
      open.onclick=()=>{size(i);window.scrollTo(0,0)};
      link.append(open);line.append(link);$("score-rows").append(line);
    }
  });
}
function chooseUnit(key){
  if(!inspectable())size(best);
  const p=rows().find(x=>x.id===key);
  if(!p) return;
  if(!p.offers.length){
    put("detailnote",partTitle(p)+". "+reasons.insufficient);
    return;
  }
  zoomed=true;
  part=p; choice=G.proposals[keyFor(p.id)][0];layer="both";
  if(!screens().includes(view))view="angle";
  refresh();
  if(window.innerWidth<981)$("map").scrollIntoView({block:"start"});
}
function list(){
  const t=trial();
  $("list").replaceChildren();
  put("detailnote",inspectable()?"Choose a row to see that piece or section on its own.":"Rows open individual trials at the wall fit size of "+sizeText(best)+".");
  for(const mapped of [true,false]){
    const sections=rows().filter(p=>(p.id in t.selected)===mapped);
    if(!sections.length)continue;
    $("list").append(node("div",mapped?"On the guide":"Inspect separately","list-heading"));
    sections.forEach(p=>{
      const b=node("button",undefined,"unit");
      b.onclick=()=>chooseUnit(p.id);
      const title=node("div");
      title.append(node("b",partTitle(p)));
      if(p.members.length>1)title.append(node("span",ids(p)));
      const state=t.states[p.id], bad=t.departures[p.id];
      const status=node("span",bad?"Local difference":names[state], "state"+(bad||state==="overlap"?" warn":""));
      b.append(title,status,node("strong","›"));
      $("list").append(b);
    });
  }
}

function details(){
  $("all").hidden=Boolean(part);
  $("detail").hidden=!part;
  const cut=frame().section;
  $("cross").hidden=!cut;
  if(!part) return;
  const row=part.offers[choice];
  put("part-title",partTitle(part)+" · "+names[part.status]);
  const warnings=suspect.filter(x=>x.units.includes(part.id)).map(caution);
  put("part-state",reasons[part.status]+(warnings.length?" "+warnings.join(" "):""));
  $("choices").replaceChildren();
  G.proposals[keyFor(part.id)].forEach((i,n)=>{
    const btn=node("button",String(n+1)+(part.choice===i?" · mapped":""));
    btn.setAttribute("aria-pressed",String(i===choice));
    btn.onclick=()=>{choice=i;refresh()};
    $("choices").append(btn);
  });
  put("choice-note",pct(row.support)+" of this section’s wall agrees. "+
    (part.choice===choice?"This position is in the layout.":"This position is shown separately. It may overlap another section."));
  const repeated=R.stability?.[String(chosen)],entry=repeated?.groups[part.id];
  $("part-repeat").hidden=!entry;
  if(entry){
    put("part-repeat",(part.choice===null?"On guide in "+entry.seen:"Same placement in "+entry.returned)+
      " of "+repeated.repeats.length+" repeats ›");
  }
  $("measure").replaceChildren();
  for(const k of part.members){
    const v=row.members[k],flag=v.fraction<.5;
    const block=node("div");
    block.append(node("b","Sherd "+number(k)),node("b",pct(v.fraction),flag?"warn":""));
    if(flag)block.append(node("span","Local difference","warn"));
    block.append(node("span",pct(v.close)+" within 2 mm. Half the sampled wall lies within "+v.distance_mm.toFixed(1)+
      " mm and 90% within "+v.p90_mm.toFixed(1)+" mm of the guide."));
    if(marked&&v.on_guess>0)block.append(node("span",pct(v.on_guess)+" agrees on reconstructed parts of the guide."));
    $("measure").append(block);
  }
  if(cut){
    $("cut").src=cut.image;
    put("crossnote","Green traces the scan. Grey and amber trace the guide. Each square spans "+cut.grid+
      " mm. This vertical cut passes near the middle of the section and can miss some of its sherds.");
  }
  put("inspect-tip","Distances use sampled points on either face of the wall. A scan can be close and still face the wrong way. The four figures above refer to the complete layout.");
}
function scaleBar(){
  const width=$("stage").getBoundingClientRect().width;
  const px=magnify*(frame().views[view]?.ppm||G.cameras[view][2])/trial().scale*width/G.dims[0];
  if(!(px>0))return;
  const unit=Math.pow(10,Math.floor(Math.log10(width*.16/px)));
  const length=([5,2,1].find(n=>n*unit*px<=width*.16)||1)*unit;
  $("bar").firstElementChild.style.width=length*px+"px";
  $("bar").lastElementChild.textContent=Number(length.toPrecision(4))+" mm";
}
let areaView="angle";
function areaCheck(id,record){
  const info=record.surface;
  $("area-check").hidden=!info||!G.areas?.[areaView]?.[id];
  if($("area-check").hidden)return;
  const dots=[...document.querySelectorAll("#areas .area-dots")];
  const category=i=>pct(info.counts[i]/info.samples);
  put("area-intro","For each of "+info.samples.toLocaleString("en-AU")+" fixed points on the drawing, we checked the nearest measured wall in all "+
    info.layouts+" layouts. The wall must lie within "+R.tolerance_mm+" mm and face the same way to within 35°.");
  put("area-empty",category(0));
  const near=info.counts[2]+info.counts[3];
  const flagged=info.on_marked[2]+info.on_marked[3];
  put("area-note",pct(near/info.samples)+" of the drawing is near clay in every layout."+
    (marked&&near?" Of those points, "+pct(flagged/near)+" lie on marked reconstruction.":"")+
    " The same sherd can slide over a point between searches. A recurring point cannot confirm a position.");
  const owners=Object.entries(info.nearest||{}).sort((a,b)=>b[1].points-a[1].points);
  $("area-owners").hidden=!owners.length;
  $("area-links").replaceChildren();
  for(const [key,row] of owners){
    const text="Sherd "+number(key)+" · "+row.points.toLocaleString("en-AU")+
      (marked?" ("+row.on_marked.toLocaleString("en-AU")+" on marked)":"");
    const b=node("button",text);
    b.onclick=()=>{
      const select=$("follow");
      select.value=R.scans[key].section;
      select.onchange();
      select.focus({preventScroll:true});
      select.scrollIntoView({block:"start"});
    };
    $("area-links").append(b);
  }
  for(const b of document.querySelectorAll("[data-area-view]")){
    b.setAttribute("aria-pressed",String(b.dataset.areaView===areaView));
    b.onclick=()=>{areaView=b.dataset.areaView;areaCheck(id,record)};
  }
  $("area-model").src=G.backgrounds[areaView];
  for(const [i,label] of [...$("area-key").querySelectorAll("label")].entries()){
    const input=label.querySelector("input");
    label.querySelector("b").textContent=category(i+1);
    dots[i].src=G.areas[areaView][id][i];
    input.onchange=()=>{dots[i].hidden=!input.checked};
    dots[i].hidden=!input.checked;
  }
}
let pairView="angle";
function pairCheck(id,reading){
  const pair=reading.pair;
  $("pair-check").hidden=!pair;
  if(!pair)return;
  const [a,b]=pair.sections,orders=["First map",...reading.repeats.map((_,j)=>"Repeat "+(j+1))];
  const n=pair.relative_mm.filter(x=>x!=null).length;
  put("pair-title","Can "+a+" and "+b+" fit together?");
  put("pair-reading","Both appeared in "+n+" of "+orders.length+" original layouts at this size. "+
    "With the other sections set aside we can compare "+pair.counts[a]+" qualifying positions for "+a+" and "+
    pair.counts[b]+" for "+b+". These are separate tests of the drawing.");
  $("pair-motion").hidden=n<2;
  put("pair-origin","Hold "+a+" still and follow "+b);
  $("pair-shifts").replaceChildren();
  pair.relative_mm.forEach((value,j)=>{
    const box=node("span",orders[j]);
    box.append(node("b",value==null?"Pair absent":value.toFixed(1)+" mm"));
    $("pair-shifts").append(box);
  });
  function picture(lane,name){
    const r=pair[lane],choice=r.choice;
    const box=node("figure");
    box.append(node("h3",name));
    const checked=r.wall_conflicts+r.tested;
    let result="Checked "+checked+" of "+r.count+" combinations. "+
      r.wall_conflicts+" ruled out for competing for space, "+r.surface_conflicts+" for a scan conflict.";
    if(r.status==="limited")result+=" Stopped at "+pair.surface_limit+" surface tests. Other combinations remain unchecked.";
    if(!choice){
      box.append(node("b",!r.count?"No eligible combination":r.status==="limited"?"Search limit reached":"No pair passed both checks"));
    }else{
      const stage=node("div",undefined,"replica");
      stage.style.aspectRatio=G.dims[0]+"/"+G.dims[1];
      const f=G.frames["pair"+id+"-"+lane].views[pairView];
      const add=(src,alt)=>{
        const img=node("img");img.src=src;img.alt=alt;stage.append(img);
      };
      add(f.background||G.backgrounds[pairView],"");
      add(f.image,a+" and "+b+" together, "+pairView+" view");
      if($("pair-test").checked)add(f.dots,"Visible surface agreement");
      if($("pair-numbers").checked){
        for(const [key,x,y] of f.labels){
          const pin=node("span",number(key));
          pin.style.left=100*x/G.dims[0]+"%";
          pin.style.top=100*y/G.dims[1]+"%";
          stage.append(pin);
        }
      }
      const info=node("div",undefined,"pair-data");
      const sources=k=>choice[k].sources.map(row=>row[0]);
      const shared=sources(a).find(i=>sources(b).includes(i));
      for(const k of pair.sections){
        const row=choice[k],slot=shared??sources(k)[0];
        const d=node("div"),low=Object.entries(row.members).sort((u,v)=>u[1].fraction-v[1].fraction)[0];
        d.append(node("b",k+" · "+orders[slot]),node("span",pct(row.support)+" wall support"),
          node("span","Weakest · "+number(low[0])+" at "+pct(low[1].fraction),low[1].fraction<.5?"warn":""));
        info.append(d);
      }
      box.append(stage,info);
      result+=(r.all_members?" Every sherd reaches half support.":" Some sherds fall below half support.");
    }
    if(r.count)box.append(node("p",result));
    return box;
  }
  function paint(){
    const visible=pair.same.choice||pair.mixed.choice;
    $("pair-check").querySelector(".pair-controls").hidden=!visible;
    $("pair-key").hidden=!visible||!$("pair-test").checked;
    for(const btn of document.querySelectorAll("[data-pair-view]")){
      btn.setAttribute("aria-pressed",String(btn.dataset.pairView===pairView));
      btn.onclick=()=>{pairView=btn.dataset.pairView;paint()};
    }
    $("pair-comparison").replaceChildren(picture("same","Within one search"),picture("mixed","Across different searches"));
  }
  $("pair-test").onchange=$("pair-numbers").onchange=paint;
  paint();
}

function repeatView(){
  const id=inspectable()?chosen:best;
  const reading=R.stability[String(id)];
  if(!reading)return;
  setPage(false,true);
  areaCheck(id,reading);
  pairCheck(id,reading);
  const total=reading.repeats.length;
  put("repeat-title","Repeat check · "+sizeText(id));
  put("repeat-explain","The search was repeated "+total+" times with the same sherds, joins, model and size. A position can recur on the wrong side or at the wrong size. Only the order of the model triangles and sampled wall points changed. "+
    reading.consistent_count+" of "+R.trials[id].count+" mapped sherds stayed within "+reading.radius_mm+
    " mm in every repeat. Similar or repeating features can give different positions. Repetition alone cannot confirm them.");
  const names=R.sections.filter(s=>(s.id in R.trials[id].selected)||reading.groups[s.id].seen);
  const select=$("follow");
  select.replaceChildren(new Option("All visible numbers",""));
  for(const item of names) select.append(new Option(partTitle(item),item.id));
  select.value=part&&names.some(x=>x.id===part.id)?part.id:"";
  const heads=node("tr");
  for(const v of ["Section","First map","On guide","Same place",...reading.repeats.map((r,i)=>"Repeat "+(i+1))])heads.append(node("th",v));
  $("repeat-head").replaceChildren(heads);
  $("repeat-rows").replaceChildren();
  const marks=[];
  for(const item of names){
    const key=item.id,row=reading.groups[key],here=key in R.trials[id].selected;
    const tr=node("tr"),cell=node("td"),b=node("button",partTitle(item));
    b.onclick=()=>{select.value=key;select.onchange();$("follow").scrollIntoView({block:"nearest"})};
    cell.append(b);tr.append(cell);
    marks.push([key,tr]);
    tr.append(node("td",here?"Yes":"No"),node("td",row.seen+" / "+total),
      node("td",here?row.returned+" / "+total:"—"));
    for(let j=0;j<total;j++){
      const v=row.rms_mm[j];
      const td=node("td",v==null?"—":v.toFixed(Math.abs(v-reading.radius_mm)<.1?3:1)+" mm",v!=null&&v>reading.radius_mm?"warn":"");
      const z=row.z_rms_mm[j];
      if(z!=null)td.append(node("span","Z · "+z.toFixed(1)+" mm"));
      tr.append(td);
    }
    $("repeat-rows").append(tr);
  }
  const items=["size"+id,...reading.repeats.map((_,i)=>"repeat"+id+"-"+i)];
  const trials=[R.trials[id],...reading.repeats];
  const scenes=[];
  $("replicas").replaceChildren();
  items.forEach((key,j)=>{
    const f=G.frames[key].views.plan;
    const block=node("figure"),stage=node("div",undefined,"replica");
    stage.style.aspectRatio=G.dims[0]+"/"+G.dims[1];
    const guide=node("img");
    guide.src=f?.background||G.backgrounds.plan;
    guide.alt="";
    stage.append(guide);
    if(f){
      const clay=node("img");
      clay.alt="Top view of sherd positions";
      clay.src=f.image;stage.append(clay);
    }
    const caption=node("figcaption");
    block.append(stage,caption);
    scenes.push({f,stage,caption});
    $("replicas").append(block);
  });
  select.onchange=()=>{
    const follow=select.value;
    for(const [key,tr] of marks)tr.classList.toggle("current",key===follow);
    scenes.forEach(({f,stage,caption},j)=>{
      stage.querySelectorAll("span").forEach(el=>el.remove());
      const present=follow in (trials[j].poses||trials[j].selected);
      let shown=0;
      for(const [id,x,y] of f?.labels||[]){
        if(follow && R.scans[id].section!==follow)continue;
        const badge=node("span",number(id),follow?"tracked":"");
        badge.style.left=100*x/G.dims[0]+"%";
        badge.style.top=100*y/G.dims[1]+"%";
        stage.append(badge);
        shown++;
      }
      caption.textContent=(j?"Repeat "+j:"First map")+" · "+trials[j].count+" sherds"+
        (!follow?"":!present?" · Absent":!shown?" · Hidden in this view":" · Present");
    });
    put("repeat-reading",follow?partTitle(lookup[follow])+" · "+ids(lookup[follow])+
      ". Only its visible numbers are highlighted.":"Numbers follow the visible sherds. Pick a row to follow that section in all the views.");
  };
  select.onchange();
}

function draw(){
  const shots=screens(),photo=frame().views[view],both=layer==="both";
  const test=layer==="evidence";
  $("sample-key").hidden=!test;
  $("scan-key").hidden=test;
  $("marked-key").hidden=!marked||!!ref.ignore_marked;
  $("dots").hidden=!test||!photo;
  $("foreground").classList.toggle("checked",test);
  if(test&&photo)$("dots").src=photo.dots;
  let left=0,top=0;
  magnify=1;
  if(zoomed&&photo){
    const [[a,b],[c,d]]=photo.bounds;
    magnify=Math.max(1,Math.min(4,.83/Math.max(c-a,d-b)));
    left=.5-.5*(a+c)*magnify;
    top=.5-.5*(b+d)*magnify;
  }
  $("zoom").disabled=!photo;
  press("zoom",Boolean(zoomed&&photo));
  put("zoom",zoomed&&photo?"Full view":"Zoom");
  for(const id of ["background","foreground","dots"]){
    $(id).style.transform="translate("+100*left+"%,"+100*top+"%) scale("+magnify+")";
  }
  $("background").src=photo?.background||G.backgrounds[view];
  $("background").hidden=layer==="only"||test;
  if(photo)$("foreground").src=photo.image;
  $("foreground").hidden=!photo||layer==="guide";
  $("empty").hidden=Boolean(photo)||layer==="guide";
  for(const x of ["both","only","guide","evidence"])press(x,x===layer);
  document.querySelectorAll("[data-view]").forEach(b=>b.setAttribute("aria-pressed",String(view===b.dataset.view)));
  put("counter",(shots.indexOf(view)+1)+" / "+shots.length);
  const angle=shortNames[view]||Number(G.cameras[view][0].toFixed(1))+"°";
  put("mode",part?(part.choice===choice?"In layout":"Separate trial"):"Possible layout");
  put("view-title",(part?partTitle(part):sizeText(chosen))+"  ·  "+angle);
  const differences=new Set(part?part.members.filter(k=>part.offers[choice].members[k].fraction<.5):
    Object.values(trial().departures).flat());
  const zone=$("numbers");
  zone.replaceChildren();
  if(photo&&layer!=="guide"&&$("labels").checked){
    for(const [k,x,y] of photo.labels){
      const id=R.scans[k].section;
      const b=node("button",number(k),differences.has(k)?"diff":"");
      b.style.left=100*(left+magnify*x/G.dims[0])+"%";
      b.style.top=100*(top+magnify*y/G.dims[1])+"%";
      b.title=R.scans[k].file+" · "+partTitle(lookup[id])+(differences.has(k)?" · Local difference":"");
      b.setAttribute("aria-label",b.title);
      b.onclick=()=>{
        if(!part)chooseUnit(id);
        else $("measure").children[part.members.indexOf(k)].scrollIntoView({block:"nearest"});
      };
      zone.append(b);
    }
  }
  put("projection",(photo?.ppm?"View widened to include projecting clay. ":"")+
    (test?"Dots are sampled on the visible wall. Grey areas have no visible reading.":both?"Sherds show through the guide. See the cut on each section to check depth.":
      layer==="only"?"Scans only. Empty areas have been left open.":"The whole guide is hypothetical.")+
    " Drag or use the arrows to change view.");
  scaleBar();
}
function refresh(){
  setPage(false);
  stats();
  if(!part)list();
  details();
  draw();
}
function size(i){
  zoomed=false;
  chosen=i;
  spanIndex=i;
  part=null;
  if(!screens().includes(view))view="angle";
  layer="both";
  refresh();
}
function rotate(step){
  const shots=screens();
  view=shots[(shots.indexOf(view)+step+shots.length)%shots.length];
  draw();
}
$("stage").style.maxWidth=(68*G.dims[0]/G.dims[1])+"vh";
$("stage").onkeydown=e=>{
  if(["ArrowLeft","ArrowRight"].includes(e.key)){
    e.preventDefault();rotate(e.key==="ArrowLeft"?-1:1);
  }
};
$("stage").onpointerdown=e=>{
  if(e.target.closest("button"))return;
  down=e.clientX;
  $("stage").setPointerCapture(e.pointerId);
};
$("stage").onpointermove=e=>{
  if(down!==null&&Math.abs(e.clientX-down)>38){
    rotate(e.clientX>down?1:-1);
    down=e.clientX;
  }
};
$("stage").onlostpointercapture=$("stage").onpointercancel=$("stage").onpointerup=()=>{down=null};
$("labels").onchange=draw;
$("zoom").onclick=()=>{zoomed=!zoomed;draw()};
$("prev").onclick=()=>rotate(-1);
$("next").onclick=()=>rotate(1);
$("chosen").onclick=()=>size(best);
$("turns").onclick=()=>{if(turn!==null)size(turn)};
$("native").onclick=()=>size(native);
$("back").onclick=()=>size(chosen);
$("size-tab").onclick=()=>setPage(true);
$("repeat-tab").onclick=$("part-repeat").onclick=repeatView;
$("main-tab").onclick=$("back-map").onclick=$("map-return").onclick=()=>{setPage(false);scaleBar()};
$("help").onclick=()=>$("method").showModal();
document.querySelector(".close").onclick=e=>{e.preventDefault();$("method").close()};
document.querySelectorAll("[data-view]").forEach(b=>b.onclick=()=>{view=b.dataset.view;draw()});
for(const x of ["both","only","guide","evidence"])$(x).onclick=()=>{layer=x;draw()};
window.addEventListener("resize",scaleBar);
function openLinkedSize(){
  const repeats=location.hash.startsWith("#repeats-");
  const pair=location.hash.startsWith("#pair-");
  const prefix=repeats?"#repeats-":pair?"#pair-":location.hash.startsWith("#guide-areas-")?"#guide-areas-":"#size-";
  const index=R.trials.findIndex(t=>prefix+percent(t.scale).slice(0,-1)===location.hash);
  size(index>=0?index:location.hash==="#turns"&&turn!==null?turn:best);
  if((repeats||pair)&&R.stability?.[String(index)]){
    repeatView();
    if(pair&&!$("pair-check").hidden)$("pair-check").scrollIntoView();
  }
}
window.addEventListener("hashchange",openLinkedSize);
openLinkedSize();
