"use strict";
const el = id => document.getElementById(id);
const make = (tag, text="") => Object.assign(document.createElement(tag), {textContent:text});
const message = text => el("status").textContent = text;
let fileName, selectedTrack, placing=false;
let doc, si=0, fi=0, tick=0, timer, sheet, historyStack=[], changed=false;
const grid = {width:32, height:32, start:0, zoom:4};
const state = () => doc.states[si];
const frames = () => state().metadata.frames;
const first = i => frames().slice(0,i).reduce((a,f)=>a+f[1],0);
const total = () => first(frames().length);
const integer = (x,a,b) => Number.isInteger(x) && x>=a && x<=b;
const cueName = key => /^[A-Za-z][A-Za-z0-9_]{0,63}$/.test(key);
function validateCues(d) {
    const {cues={},pose_events:poses}=d.metadata;
    if(!cues||typeof cues!=="object"||Array.isArray(cues))throw Error("Invalid cue names");
    let used=0;
    const symbols=new Set();
    for(const [key,bit] of Object.entries(cues)){
        if(!cueName(key)||!integer(bit,1,65535)||(bit&(bit-1))||(used&bit))throw Error("Invalid cue "+key);
        used|=bit;
        symbols.add("cue_"+key);
    }
    if(poses!==undefined){
        if(!Array.isArray(poses)||!integer(poses.length,1,256)||poses.some(v=>!integer(v,0,65535)))
            throw Error("Expected 1 to 256 pose masks");
        symbols.add("pose_events");symbols.add("pose_events_masks");
    }
    for(const s of d.states){
        const windowMasks=s.metadata.windows;
        if(windowMasks===undefined)continue;
        if(!Array.isArray(windowMasks)||windowMasks.length!==s.metadata.frames.length||
           windowMasks.some(v=>!integer(v,0,65535)))throw Error("Invalid windows in "+s.name);
        symbols.add("windows");symbols.add("windows_masks");
    }
    for(const s of d.states)for(const key of Object.keys(s.metadata.tracks||{})){
        if(symbols.has(key)||symbols.has(key+"_samples"))throw Error("Cue symbol conflicts with "+key);
    }
}
function validate(d) {
    if (!Array.isArray(d.states) || !integer(d.states.length,1,256) ||
        typeof d.name!=="string" || !/^[A-Za-z][A-Za-z0-9_]{0,63}$/.test(d.name) || !d.metadata.flags) throw Error("Expected an ARDK tree");
    if(Object.keys(d.metadata.flags).length>16)throw Error("Expected up to 16 flags");
    const names = new Set(d.states.map(s=>s.name));
    if (!names.has(d.initial_state) || names.size!==d.states.length) throw Error("Check initial and unique states");
    for (const s of d.states) {
        if (typeof s.name!=="string" || !s.name || typeof s.loop!=="boolean") throw Error("Invalid state");
        const fs = s.metadata.frames;
        if (!Array.isArray(fs) || !integer(fs.length,1,255) || !fs.every(f=>Array.isArray(f) && f.length===3 &&
            integer(f[0],0,65535) && integer(f[1],1,255) && integer(f[2],0,65535))) throw Error("Invalid frames in "+s.name);
        for (const pts of Object.values(s.metadata.tracks || {}))
            if (!Array.isArray(pts) || pts.length!==fs.length || !pts.every(p=>Array.isArray(p) && p.length===2 &&
                p.every(v=>integer(v,-128,127)))) throw Error("Invalid track in "+s.name);
        if (!Array.isArray(s.transitions) || s.transitions.length>255 || !s.transitions.every(e=>
            names.has(e.target) && conditions(s).includes(e.condition) && Number.isSafeInteger(e.priority)))
            throw Error("Check transitions in "+s.name);
    }
    validateCues(d);
    const previews=d.metadata.previews??[];
    if(!Array.isArray(previews)||previews.length>32)throw Error("Expected up to 32 previews");
    compilePreview(d);
    for(const take of previews)previewInputs(d,take);
    function conditions(s) {
        return ["true",...(s.loop?[]:["anim_complete"]), ...Object.keys(d.metadata.flags).flatMap(k=>[k,"!"+k])];
    }
}
function stop() {clearInterval(timer); timer=null; el("play").textContent="Play";}
let simulate, sequence, cursor, held, pulse, lastActive;
function leavePreview(){
    stop();
    el("mode").selectedIndex=0;
    el("inputs").replaceChildren();
    el("trace").textContent="";
    el("history").hidden=true;
    simulate=null;
}
function restart(){
    stop();
    if(currentView()&&el("cycle").checked){el("phase").selectedIndex=0;phaseTick=0;}
    const mode=el("mode").selectedIndex;
    if(!mode){seek(0);return;}
    try {
        validate(doc);
        simulate=compilePreview(doc);
        sequence=mode>1?previewInputs(doc,doc.metadata.previews[mode-2]):null;
    }catch(error){leavePreview();message(error.message);return;}
    cursor=held=pulse=lastActive=0;
    el("history").hidden=false;
    el("cueHistory").replaceChildren();
    el("history").querySelector("summary").textContent="Recent cues";
    placing=false;
    si=doc.states.findIndex(s=>s.name===doc.initial_state);
    tick=fi=0;
    el("trace").textContent="Ready · Step or play from "+state().name;
    const inputs=el("inputs");
    inputs.replaceChildren();
    if(!sequence)for(const [key,bit] of Object.entries(doc.metadata.flags)){
        for(const once of [false,true]){
            const button=make("button",(once?"Pulse ":"Hold ")+key);
            button.setAttribute("aria-pressed",false);
            if(once)button.className="pulse";
            button.onclick=()=>{
                if(once)pulse^=bit;
                else held^=bit;
                button.setAttribute("aria-pressed",!!((once?pulse:held)&bit));
            };
            inputs.append(button);
        }
    }
    render();
}
function advance(){
    if(!simulate){
        if(tick===total()-1&&!state().loop){stop();return;}
        stepPhase();
        seek((tick+1)%total());
        return;
    }
    if(cursor)stepPhase();
    const result=simulate(sequence?sequence[cursor]:held|pulse);
    cursor++;
    if(pulse){
        pulse=0;
        for(const b of el("inputs").querySelectorAll(".pulse"))b.setAttribute("aria-pressed",false);
    }
    const redraw=si!==result.state||fi!==result.frame;
    si=result.state;fi=result.frame;
    tick=first(fi)+frames()[fi][1]-1-result.left;
    if(redraw)render();else draw();
    const active=state().metadata.windows?.[fi]||0;
    if(result.events||active!==lastActive){
        const history=el("cueHistory");
        const changes=[];
        if(result.events)changes.push("Entry "+maskLabel(result.events));
        if(active&~lastActive)changes.push("On "+maskLabel(active&~lastActive));
        if(lastActive&~active)changes.push("Off "+maskLabel(lastActive&~active));
        const line="Tick "+cursor+" · "+state().name+" · "+changes.join(" · ");
        el("history").querySelector("summary").textContent="Recent cues · "+line;
        history.prepend(make("div",line));
        if(history.childElementCount>8)history.lastChild.remove();
        lastActive=active;
    }
    const keys=Object.keys(doc.metadata.flags).filter(k=>doc.metadata.flags[k]&result.mask);
    el("trace").textContent="Tick "+cursor+(sequence?" / "+sequence.length:"")+
        " · "+(keys.join(" + ")||"No flags")+" · "+(result.edge?result.edge+" → ":"")+
        state().name+" · Entry "+maskLabel(result.events)+" · Active "+maskLabel(active)+" · Events "+result.events;
    if(cursor===sequence?.length)stop();
}
el("mode").onchange=()=>{
    if(el("mode").selectedIndex)restart();
    else {leavePreview();render();}
};
el("reset").onclick=restart;
el("step").onclick=()=>{
    stop();
    if(sequence&&simulate&&cursor===sequence.length)restart();
    advance();
};
function commit(op) {
    leavePreview();
    historyStack.push([JSON.stringify(doc),si,fi]);
    if(historyStack.length>24) historyStack.shift();
    op(); changed=true; tick=first(fi); render(); message("Edited in memory. Download a copy to keep changes.");
}
function control(parent,label,value,min,max,apply,options) {
    const l=make("label",label), input=make(options?"select":"input");
    if(options) for(const v of options) input.append(new Option(v,v));
    else Object.assign(input,{type:"number",min,max,step:1});
    input.value=value;
    input.onchange=()=>{
        const n=options?input.value:input.valueAsNumber;
        if(!options && !integer(n,min,max)) {input.value=value; message("Enter an integer from "+min+" to "+max);return;}
        apply(n);
    };
    l.append(input); parent.append(l);
}
let assembly, phaseTick=0;
const currentView=()=>assembly?.views[el("view").selectedIndex-1];
function selectView(){
    const view=currentView();
    phaseTick=0;
    el("phase").replaceChildren();
    el("phaseBox").hidden=el("autoBox").hidden=!(view?.phases>1);
    for(let i=0;i<(view?.phases||1);i++)el("phase").append(new Option(String(i)));
    el("scenePanel").hidden=!view;
    el("rawBar").hidden=!!view;
    if(view)placing=false;
}
el("view").onchange=()=>{stop();selectView();render();};
el("phase").onchange=()=>{
    stop();phaseTick=0;el("cycle").checked=false;draw();
};
// Scene captures are preview-only and scoped to the open assembly.
let sceneRead=0;
function resetScene(text=""){
    sceneRead++;
    if(assembly)delete assembly.scene;
    el("sceneStatus").textContent=text;
    el("clearScene").disabled=true;
}
el("openScene").onclick=()=>el("sceneFile").click();
el("clearScene").onclick=()=>{resetScene();draw();};
el("sceneY").oninput=()=>{if(assembly?.scene)draw();};
el("sceneFile").onchange=async e=>{
    const file=e.target.files[0];e.target.value="";
    if(!file||!assembly)return;
    resetScene("Reading scene…");
    const request=sceneRead;
    draw();
    try{
        if(file.size>131072)throw Error("Use a scene up to 128 KiB");
        const text=await file.text();
        if(request!==sceneRead)return;
        assembly.scene=prepareSceneH40(JSON.parse(text));
        el("sceneStatus").textContent=file.name+" · "+assembly.scene.total+" captured sprites · All retained";
        el("clearScene").disabled=false;
    }catch(error){
        if(request!==sceneRead)return;
        resetScene("Cannot load scene. "+error.message);
    }
    draw();
};
function stepPhase(){
    const view=currentView();
    if(!view||view.phases<2||!el("cycle").checked)return;
    const parts=view.poses.get(frames()[fi][0]);
    if(!parts?.some(p=>p.phase!==undefined))return;
    if(++phaseTick>=view.period){
        phaseTick=0;
        el("phase").selectedIndex=(el("phase").selectedIndex+1)%view.phases;
    }
}
function draw() {
    const c=el("canvas"), ctx=c.getContext("2d"), {width:w,height:h,zoom:z,start}=grid;
    ctx.clearRect(0,0,c.width,c.height);
    ctx.imageSmoothingEnabled=false;
    const pose=frames()[fi][0], tracks=Object.entries(state().metadata.tracks||{});
    const current=tracks.find(([key])=>key===selectedTrack);
    const [x,y]=current?.[1][fi]||[0,0];
    // Place points in authoring coordinates. A vertical projection loses
    // information, so a click there cannot uniquely recover reach and lift.
    const [fx,fy]=placing?[1,0]:el("heading").value.split(",").map(Number);
    const px=x*fx,py=y+x*fy;
    const anchor=placing||el("placement").selectedIndex===1;
    // Some sockets are relative to a moving body, others to a fixed foot.
    // Avoid adding the same displacement twice when inspecting the body.
    const origin=el("origin").value;
    const [u,v]=anchor&&!placing&&origin!==selectedTrack?
        (state().metadata.tracks?.[origin]?.[fi]||[0,0]):[0,0];
    const bx=u*fx,by=v+u*fy;
    const dx=192+(anchor?bx:px)*z,dy=144+(anchor?by:py)*z;
    if(currentView()){
        el("hint").textContent=drawAssembly(ctx,assembly,currentView(),el("phase").selectedIndex,state(),fi,z,el("sceneY").valueAsNumber);
        el("seek").value=tick;
        el("clock").textContent="Tick "+(tick+1)+" / "+total()+" · Frame "+(fi+1);
        return;
    }
    ctx.fillStyle="#3c3e42";ctx.fillRect(192,0,1,288);ctx.fillRect(0,144,384,1);
    let valid=false;
    if(sheet) {
        const cols=Math.floor(sheet.width/w), id=pose+start;
        if(cols && id<cols*Math.floor(sheet.height/h)) {
            ctx.drawImage(sheet,(id%cols)*w,Math.floor(id/cols)*h,w,h,dx-w*z/2,dy-h*z/2,w*z,h*z);
            valid=true;
        }
    }
    if(!valid) {
        ctx.strokeStyle="#b1b4ba";ctx.strokeRect(dx-40,dy-32,80,64);
        ctx.fillStyle="#e3e2dd";ctx.font="16px Consolas";ctx.textAlign="center";ctx.fillText("Cel "+pose,dx,dy+5);
    }
    if(anchor && current){
        const ox=dx+px*z,oy=dy+py*z;
        ctx.fillStyle="#17181a";ctx.fillRect(ox-5,oy-5,11,11);
        ctx.fillStyle="#e6e6e3";ctx.fillRect(ox-4,oy,9,1);ctx.fillRect(ox,oy-4,1,9);
    }
    el("hint").textContent=(valid?"Grid preview":sheet?"Cel outside grid":"Load a PNG grid for pixel preview")+
        (current?" · "+current[0]+" ("+x+", "+y+") → ("+px+", "+py+") px":
         selectedTrack?" · "+selectedTrack+" absent · neutral":"")+
        (anchor&&!placing&&origin?(origin===selectedTrack?" · Same track, using fixed origin":
         " · From "+origin+" → ("+(bx+px)+", "+(by+py)+") px"):"")+" · Raw cel before game mapping";
    el("seek").value=tick;
    el("clock").textContent="Tick "+(tick+1)+" / "+total()+" · Frame "+(fi+1);
}
let resolvedPose=0;
function maskLabel(mask){
    const names=[];
    for(const [key,bit] of Object.entries(doc.metadata.cues||{})){
        if(mask&bit)names.push(key);
        mask&=~bit;
    }
    if(mask)names.push(String(mask));
    return names.join(" + ")||"none";
}
function renderCues(){
    const panel=el("cueRows"), m=state().metadata;
    panel.replaceChildren();
    function row(title,value,apply){
        const bar=make("div");bar.className="bar";panel.append(bar);
        if(title==="Pose")control(bar,"Index",resolvedPose,0,255,v=>{
            stop();resolvedPose=v;renderCues();
        });
        control(bar,title,value,0,65535,apply);
        for(const [name,bit] of Object.entries(doc.metadata.cues||{})){
            const button=make("button",name);
            button.setAttribute("aria-pressed",!!(value&bit));
            button.title=title+" bit "+bit;
            button.onclick=()=>apply(value^bit);
            bar.append(button);
        }
    }
    row("Entry",frames()[fi][2],v=>commit(()=>frames()[fi][2]=v));
    row("Active",m.windows?.[fi]||0,v=>commit(()=>{
        m.windows??=Array(frames().length).fill(0);
        m.windows[fi]=v;
    }));
    row("Pose",doc.metadata.pose_events?.[resolvedPose]||0,v=>commit(()=>{
        const poses=doc.metadata.pose_events??=[];
        while(poses.length<=resolvedPose)poses.push(0);
        poses[resolvedPose]=v;
    }));
    const bound=[];
    doc.metadata.pose_events?.forEach((mask,i)=>{if(mask)bound.push(i+" "+maskLabel(mask));});
    if(bound.length)panel.append(make("small",bound.join(" · ")));
}
el("addCue").onclick=()=>{
    stop();
    const key=prompt("Cue name for the generated C constant");
    if(!key)return;
    const cues=doc.metadata.cues||{};
    if(!cueName(key)||Object.hasOwn(cues,key))return message("Choose a new simple C name.");
    const bit=Number(prompt("Unused bit value (1, 2, 4 … 32768)"));
    if(!integer(bit,1,65535)||(bit&(bit-1))||Object.values(cues).includes(bit))
        return message("Choose an unused power of two from 1 to 32768.");
    commit(()=>doc.metadata.cues={...cues,[key]:bit});
};
function inspectState(i){
    leavePreview();
    si=i;fi=tick=0;placing=false;
    render();
}
let graphState;
function renderGraph(){
    const graph=el("graph");
    el("map").hidden=false;
    if(!el("map").open){graphState=null;return;}
    if(simulate&&graphState===state())return;
    graphState=state();
    graph.replaceChildren();
    let rules;
    try {rules=previewRules(doc);}
    catch(error){graph.textContent=error.message;return;}
    const owners=new Map();
    doc.states.forEach((s,i)=>s.transitions.forEach(edge=>owners.set(edge,i)));
    const incoming=make("div"), outgoing=make("div");
    incoming.className=outgoing.className="links";
    const here=state().name, ids=new Map(doc.states.map((s,i)=>[s.name,i]));
    function link(name,label){
        const b=make("button",label);
        b.onclick=()=>inspectState(ids.get(name));
        return b;
    }
    for(const [i,edges] of rules.entries()){
        if(!edges.some(e=>e.target===here))continue;
        const name=doc.states[i].name;
        incoming.append(link(name,name+" →"));
    }
    for(const edge of rules[si]){
        const row=make("div");
        row.className="branch";
        const condition=make("button",edge.condition+" · "+edge.priority);
        const owner=owners.get(edge);
        condition.title="Edit rule in "+doc.states[owner].name;
        if(owner!==si)condition.textContent+=" ("+doc.states[owner].name+")";
        condition.onclick=()=>{
            const index=doc.states[owner].transitions.indexOf(edge);
            inspectState(owner);
            el("edges").children[index].querySelector("select").focus();
        };
        row.append(condition,link(edge.target,(edge.target===here?"↻ ":"→ ")+edge.target));
        outgoing.append(row);
    }
    if(!incoming.childElementCount)incoming.append(make("small","No incoming rules"));
    if(!outgoing.childElementCount)outgoing.append(make("small","No exits"));
    graph.append(incoming,make("strong",here),outgoing);
}
el("map").ontoggle=()=>{if(doc)renderGraph();};
function render(){
    const active=!!doc;
    for(const id of ["save","addCue","origin","placement","heading","mode","step","reset","play","seek","duplicate","remove","add","art","track","aim"]) el(id).disabled=!active;
    el("undo").disabled=!historyStack.length;
    if(!active)return;
    const s=state(), fs=frames(), f=fs[fi];
    el("title").textContent=doc.name;
    el("clip").textContent=s.name+(s.loop?" · Loop":" · Once");
    el("flags").textContent="Initial state · "+doc.initial_state+(s.metadata.parent?" / Parent · "+s.metadata.parent:"");
    el("seek").max=total()-1;
    el("remove").disabled=fs.length===1;
    el("duplicate").disabled=fs.length===255;
    el("add").disabled=s.transitions.length===255;
    for(const id of ["states","strip","frame","tracks","edges"]) el(id).replaceChildren();
    doc.states.forEach((item,i)=>{
        const b=make("button",item.name);
        b.setAttribute("aria-pressed",i===si);
        b.onclick=()=>inspectState(i);
        el("states").append(b);
    });
    fs.forEach(([pose,t],i)=>{
        const b=make("button","Cel "+pose+"\n"+t+" t"+
            (fs[i][2]?"\nEntry "+maskLabel(fs[i][2]):"")+
            (s.metadata.windows?.[i]?"\nActive "+maskLabel(s.metadata.windows[i]):""));
        b.style.flexGrow=t; b.setAttribute("aria-pressed",i===fi);
        b.onclick=()=>{leavePreview();seek(first(i));}; el("strip").append(b);
    });
    renderCues();
    ["Pose","Ticks"].forEach((name,i)=>control(el("frame"),name,f[i],i===1?1:0,i===1?255:65535,
        v=>commit(()=>f[i]=v)));
    const trackNames=Object.keys(s.metadata.tracks||{});
    // A missing track compiles as zero. Never silently substitute another
    // attachment while stepping through states in a preview.
    if(!selectedTrack||(!simulate&&!trackNames.includes(selectedTrack)))selectedTrack=trackNames[0];
    const present=trackNames.includes(selectedTrack);
    if(!present)placing=false;
    const origin=el("origin");
    if(!simulate){
        const previous=origin.value;
        const names=new Set(doc.states.flatMap(s=>Object.keys(s.metadata.tracks||{})));
        origin.replaceChildren(new Option("Fixed",""));
        for(const key of names)origin.append(new Option(key,key));
        if(names.has(previous))origin.value=previous;
    }
    el("heading").disabled=el("placement").disabled=placing;
    origin.disabled=placing||!el("placement").selectedIndex;
    el("aim").disabled=!present||!!currentView();
    el("aim").title=currentView()?"Switch to Raw cel to place a point":"";
    el("aim").setAttribute("aria-pressed",placing);
    el("canvas").style.cursor=placing?"crosshair":"default";
    el("guide").textContent=currentView()?"Assembly uses its own offsets. Edit coordinates here or choose Raw cel to place a point.":placing?"Editing unprojected offsets. Click relative to center. Right is forward, down is positive Y.":"Forward projects the track only. The source art keeps its original facing.";
    for(const [name,pts] of Object.entries(s.metadata.tracks||{})) {
        const row=make("div"); row.className="bar"; el("tracks").append(row);
        const choose=make("button",name);
        choose.setAttribute("aria-pressed",selectedTrack===name);
        choose.onclick=()=>{stop();selectedTrack=name;render();};
        row.append(choose);
        ["X","Y"].forEach((axis,i)=>control(row,axis,pts[fi][i],-128,127,v=>commit(()=>pts[fi][i]=v)));
    }
    const opts=["true",...(s.loop?[]:["anim_complete"]),...Object.keys(doc.metadata.flags).flatMap(k=>[k,"!"+k])];
    s.transitions.forEach((edge,i)=>{
        const row=make("div");el("edges").append(row);
        control(row,"When",edge.condition,0,0,v=>commit(()=>edge.condition=v),opts);
        control(row,"Go to",edge.target,0,0,v=>commit(()=>edge.target=v),doc.states.map(n=>n.name));
        control(row,"Priority",edge.priority,-32768,32767,v=>commit(()=>edge.priority=v));
        const b=make("button","Remove"); b.onclick=()=>commit(()=>s.transitions.splice(i,1)); row.append(b);
    });
    renderGraph();
    draw();
}
function seek(n) {
    tick=n;
    let next=0, remaining=tick;
    while(remaining>=frames()[next][1]) remaining-=frames()[next++][1];
    if(next===fi)draw(); else {fi=next;render();}
}
function editFrame(copy) {
    commit(()=>{
        for(const seq of [frames(), ...Object.values(state().metadata.tracks||{})])
            if(copy) seq.splice(fi+1,0,seq[fi].slice()); else seq.splice(fi,1);
        const masks=state().metadata.windows;
        if(masks){
            if(copy)masks.splice(fi+1,0,masks[fi]);
            else masks.splice(fi,1);
        }
        fi=copy?fi+1:Math.min(fi,frames().length-1);
    });
}
el("track").onclick=()=>{
    stop();
    const key=prompt("Track name (letters, digits and underscores)");
    if(!key)return;
    const keys=new Set(doc.states.flatMap(s=>Object.keys(s.metadata.tracks||{})));
    if(!/^[A-Za-z][A-Za-z0-9_]{0,63}$/.test(key) || ["nodes","cels","edges"].includes(key)
       || key.endsWith("_samples") || Object.hasOwn(state().metadata.tracks||{},key)
       || (!keys.has(key) && keys.size>=16))return message("Choose a new valid name. Maximum 16 tracks per document.");
    commit(()=>{
        const m=state().metadata;
        m.tracks={...m.tracks,[key]:frames().map(()=>[0,0])};
        selectedTrack=key;
    });
};
el("aim").onclick=()=>{stop();placing=!placing;render();};
el("canvas").onclick=e=>{
    if(!placing || !selectedTrack)return;
    const x=Math.round((e.offsetX-192)/grid.zoom),y=Math.round((e.offsetY-144)/grid.zoom);
    if(!integer(x,-128,127)||!integer(y,-128,127))return message("Point outside signed byte range.");
    commit(()=>state().metadata.tracks[selectedTrack][fi]=[x,y]);
};
el("duplicate").onclick=()=>editFrame(true);
el("remove").onclick=()=>editFrame(false);
el("add").onclick=()=>commit(()=>state().transitions.push({condition:"true",target:doc.initial_state,priority:0}));
el("undo").onclick=()=>{
    leavePreview();const [s,i,j]=historyStack.pop();doc=JSON.parse(s);si=i;fi=j;tick=first(fi);changed=true;render();
};
el("seek").oninput=()=>{leavePreview();seek(+el("seek").value);};
el("play").onclick=()=>{
    if(timer){stop();return;}
    if(simulate&&sequence&&cursor===sequence.length)restart();
    if(!simulate&&tick===total()-1)seek(0);
    el("play").textContent="Pause";
    timer=setInterval(advance,1000/+el("hz").value);
};
el("hz").onchange=stop;
el("heading").onchange=el("origin").onchange=draw;
el("placement").onchange=()=>{
    el("origin").disabled=!el("placement").selectedIndex;
    draw();
};
for(const key of Object.keys(grid)) control(el("grid"),key,grid[key],key==="start"?0:1,
    key==="start"?65535:key==="zoom"?12:512,v=>{grid[key]=v;if(doc)draw();});
function load(d,bank=null) {
    validate(d);leavePreview();doc=d;
    resetScene();
    assembly=bank;
    el("assemblyBar").hidden=!bank;
    el("view").replaceChildren(new Option("Raw cel"));
    if(bank){
        for(const view of bank.views)el("view").append(new Option(view.name));
        el("view").selectedIndex=1;
    }
    el("cycle").checked=true;
    selectView();
    el("mode").replaceChildren(new Option("Selected clip"),new Option("Live flags"));
    for(const take of d.metadata.previews||[])el("mode").append(new Option(take.name));
    el("origin").selectedIndex=el("heading").selectedIndex=el("placement").selectedIndex=0;
    si=d.states.findIndex(s=>s.name===d.initial_state);
    resolvedPose=0;tick=fi=0;selectedTrack=null;placing=false;historyStack=[];changed=false;sheet=null;render();message("Opened "+d.name+" · "+d.states.length+" states");
}
function openAssembly(data){
    const bank=prepareAssembly(data);
    load(data.document,bank);
    fileName=data.filename;
    message("Assembly · "+data.filename+" · Download saves the graph only");
}
el("open").onclick=()=>{if(!changed || confirm("Discard unsaved changes?"))el("doc").click();};
el("doc").onchange=async e=>{
    const f=e.target.files[0];e.target.value="";if(!f)return;
    try {
        if(f.size>8388608)throw Error("File exceeds 8 MiB");
        const data=JSON.parse(await f.text());
        if(data.schema==="ardk-assembly-1"){
            openAssembly(data);
        }else{
            if(f.size>2097152)throw Error("Document exceeds 2 MiB");
            load(data);
            fileName=/^[a-zA-Z0-9_-]+[.]json$/i.test(f.name)?f.name:null;
        }
        el("library").selectedIndex=0;previousActor=0;
    }
    catch(error){message("Cannot open document. "+error.message);}
};
el("art").onclick=()=>el("sheet").click();
el("sheet").onchange=async e=>{
    const f=e.target.files[0];e.target.value="";if(!f)return;
    const url=URL.createObjectURL(f);
    try {
        if(f.type!=="image/png" || f.size>8388608 || f.size<24)throw Error("Use a PNG up to 8 MiB");
        const head=new DataView(await f.slice(0,24).arrayBuffer());
        if(head.getUint32(0)!==0x89504e47 || head.getUint32(4)!==0x0d0a1a0a ||
           head.getUint32(12)!==0x49484452 || head.getUint32(16)>4096 || head.getUint32(20)>4096)
            throw Error("Use a PNG sheet up to 4096 × 4096");
        const img=new Image();img.src=url;await img.decode();sheet=img;el("view").selectedIndex=0;selectView();render();
    }catch(error){message(error.message);}finally{URL.revokeObjectURL(url);}
};
el("save").onclick=()=>{
    try {validate(doc);}catch(error){message(error.message);return;}
    const link=make("a");
    link.href=URL.createObjectURL(new Blob([JSON.stringify(doc,null,2)+"\n"],{type:"application/json"}));
    link.download=fileName||doc.name+".json";link.click();setTimeout(()=>URL.revokeObjectURL(link.href),5000);
    message("Download requested. Compile the saved JSON before replacing your game document.");
};
window.onbeforeunload=e=>{if(changed){e.preventDefault();e.returnValue=true;}};
render();


// The optional local shelf is inert JSON. Reparse the selected entry on
// each switch so edits never mutate the snapshot or a second actor.
let previousActor=0;
const shelf=Array.from(document.querySelectorAll("script[data-actor]"));
if(shelf.length){
    const menu=el("library");
    menu.hidden=false;
    for(const item of shelf)menu.append(new Option(item.dataset.actor));
    menu.onchange=()=>{
        const index=menu.selectedIndex;
        if(!index||(changed&&!confirm("Discard unsaved changes?"))){
            menu.selectedIndex=previousActor;
            return;
        }
        try{
            openAssembly(JSON.parse(shelf[index-1].textContent));
            previousActor=index;
            if(el("mode").options.length>2){
                el("mode").selectedIndex=2;
                restart();
                message("Press Play or Step for "+el("mode").selectedOptions[0].textContent+
                    ". Download saves "+fileName+" only.");
            }
        }catch(error){
            menu.selectedIndex=previousActor;
            message("Cannot open assembly. "+error.message);
        }
    };
    menu.selectedIndex=1;
    menu.onchange();
}
