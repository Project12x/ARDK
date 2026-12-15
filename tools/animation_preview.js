// Use the same effective order for playback and the focused graph.
// A stable sort keeps local rules ahead of inherited ties.
function previewRules(d,index=new Map(d.states.map((s,i)=>[s.name,i]))) {
    return d.states.map(s=>{
        const chain=[], seen=new Set();
        for(let node=s;node;){
            if(seen.has(node))throw Error("Parent cycle at "+node.name);
            seen.add(node);
            chain.push(...node.transitions);
            if(chain.length>255)throw Error("Too many inherited rules");
            const parent=node.metadata.parent;
            if(parent==null)break;
            if(!index.has(parent))throw Error("Unknown parent "+parent);
            node=d.states[index.get(parent)];
        }
        if(s.loop && chain.some(e=>e.condition==="anim_complete"))throw Error("Loop inherits completion rule");
        return chain.sort((a,b)=>b.priority-a.priority);
    });
}

// Keep tick semantics in lockstep with Astral MD md_anim_step.
// Flags belong to the game. The simulator supplies scripted or manual inputs.
function compilePreview(d) {
    const index=new Map(d.states.map((s,i)=>[s.name,i]));
    const flags=d.metadata.flags;
    if(typeof flags!=="object"||Array.isArray(flags)||Object.keys(flags).length>16)
        throw Error("Expected up to 16 named flags");
    let used=0;
    for(const [key,bit] of Object.entries(flags)){
        if(!Number.isInteger(bit) || bit<1 || bit>65535 || (bit&(bit-1)) || (bit&used) ||
           ["true","anim_complete"].includes(key) || !/^[\p{ID_Start}_]\p{ID_Continue}*$/u.test(key)) throw Error("Invalid flag "+key);
        used|=bit;
    }
    const rules=previewRules(d,index);
    let state=index.get(d.initial_state), frame=0, left=0, updates=0;
    return mask=>{
        let enter=updates===0;
        const node=d.states[state];
        const done=!enter && !node.loop && !left && frame+1===node.metadata.frames.length;
        const edge=rules[state].find(({condition:c})=>{
            if(c==="true")return true;
            if(c==="anim_complete")return done;
            if(c.startsWith("!"))return !(mask & flags[c.slice(1)]);
            return !!(mask & flags[c]);
        });
        if(edge){
            state=index.get(edge.target);
            enter=true;
        }
        const frames=d.states[state].metadata.frames;
        if(enter)frame=0;
        else if(left)left--;
        else if(!done){frame=(frame+1)%frames.length;enter=true;}
        const [pose,hold,bits]=frames[frame];
        if(enter)left=hold-1;
        return {state,frame,left,pose,events:enter?bits:0,mask,update:++updates,edge:edge?.condition};
    };
}

function previewInputs(d, preview) {
    if(typeof preview.name!=="string" || !preview.name.trim() || !Array.isArray(preview.steps) ||
       !preview.steps.length || preview.steps.length>1200)throw Error("Invalid preview");
    const masks=[];
    for(const step of preview.steps){
        if(!Array.isArray(step)||step.length!==2)throw Error("Expected ticks and flags");
        const [ticks,keys]=step;
        if(!Number.isInteger(ticks)||ticks<1||ticks>255||masks.length+ticks>1200||
           !Array.isArray(keys)||keys.length>16)throw Error("Invalid preview duration or flags");
        let mask=0;
        for(const key of keys){
            if(typeof key!=="string"||!Object.hasOwn(d.metadata.flags,key))throw Error("Unknown preview flag "+key);
            mask|=d.metadata.flags[key];
        }
        for(let i=0;i<ticks;i++)masks.push(mask);
    }
    return masks;
}
