"use strict";
// node tools/pipeline/tests/test_assembly_budget.cjs [preview/actor.assembly.json ...] [docs/warden-h40.json]
const assert=require("node:assert/strict");
const fs=require("node:fs"), path=require("node:path"), vm=require("node:vm");
const ctx={fillRect(){},save(){},translate(){},scale(){},drawImage(){},restore(){}};
const element=()=>({append(){},getContext:()=>ctx});
const editor=vm.createContext({window:{}, document:{
    getElementById:element,createElement:element,querySelectorAll:()=>[]
}});
for(const name of ["animation_preview","animation_assembly","animation_editor"]){
    vm.runInContext(fs.readFileSync(path.join(__dirname,"../..",name+".js"),"utf8"),editor);
}
const {actorH40,drawAssembly,prepareAssembly,prepareSceneH40,sceneH40}=editor;
const square={width:64,height:64,y:-32};
const limit=Array(5).fill(square);
assert.match(actorH40([{width:33,height:33,y:-64}]),
    /4\/80 sprites .*2\/20 sprites, 5\/40 columns .*25 tiles \(800 B\)/);
assert.doesNotMatch(actorH40(limit),/OVER/);
assert.match(actorH40([...limit,square]),/OVER LIMIT/);
const narrow={width:8,height:8,y:0}, wide={...narrow,width:40};
const twenty=[...Array(4).fill(wide),...Array(12).fill(narrow)];
assert.doesNotMatch(actorH40(twenty),/OVER/);
twenty[4]=wide;
assert.match(actorH40(twenty),/OVER LIMIT .*21\/20 sprites, 36\/40 columns/);
const tall=Array.from({length:6},(_,i)=>({width:128,height:128,y:i*128}));
assert.doesNotMatch(actorH40(tall.slice(0,5)),/OVER/);
assert.match(actorH40(tall),/OVER LIMIT .*96\/80 sprites .*4\/20 sprites, 16\/40 columns/);

// A projected one-pixel lift makes two padded rows intersect. The second
// piece must also pass the live window and phase gates to cost anything.
const view={poses:new Map([[0,[{x:0,y:0},{x:0,y:8,phase:1,tracks:["lift"],require:1}]]]),
    forward:[0,-1],phases:2};
const meta={frames:[[0,1,0]],tracks:{lift:[[0,0]]},windows:[1]};
const hint=phase=>drawAssembly(ctx,{bitmap:()=>({width:9,height:1})},view,phase,{metadata:meta},0,4);
assert.match(hint(1),/2\/80 sprites .*1\/20 sprites, 2\/40 columns/);
meta.tracks.lift[0][0]=1;
assert.match(hint(1),/2\/80 sprites .*2\/20 sprites, 4\/40 columns/);
assert.match(hint(0),/1\/80 sprites/);
meta.windows[0]=0;
assert.match(hint(1),/1\/80 sprites/);

// Static captures retain offscreen slots but only charge lines 0..223.
for(const invalid of [null,{},Array(1025).fill([0,1]),[null],[[0]],[[0,1,2]],
    [[-129,0]],[[384,0]],[[0,-1]],[[0,16]],[[false,1]],[[1.5,0]],[[0,"1"]]])
    assert.throws(()=>prepareSceneH40(invalid),/pairs|Entry/);
const edges=prepareSceneH40({top_y_size_nibble:[[-128,15],[383,15],[-7,12],[223,3]]});
assert.equal(edges.columns[0],4);
assert.equal(edges.columns[1],0);
assert.equal(edges.columns[223],1);
assert.match(sceneH40(edges,[narrow],-8),/5\/80 sprites .*1\/20 sprites, 4\/40 columns/);
assert.match(sceneH40(edges,[narrow],-7),/5\/80 sprites .*2\/20 sprites, 5\/40 columns/);
assert.match(sceneH40(edges,[narrow],NaN),/Enter an integer/);
assert.match(sceneH40(prepareSceneH40(Array(80).fill([224,0])),[narrow],224),
    /OVER LIMIT .*81\/80 sprites .*0\/20 sprites, 0\/40 columns/);
const full=prepareSceneH40(Array(10).fill([121,12]));
const sampleBank={scene:full,bitmap:()=>({width:9,height:1})};
const project=(phase,y)=>drawAssembly(ctx,sampleBank,view,phase,{metadata:meta},0,4,y);
meta.windows[0]=1;
assert.match(project(1,107),/Scene \+ actor .*OVER LIMIT .*12\/80 sprites .*11\/20 sprites, 42\/40 columns .*line 121/);
assert.doesNotMatch(project(0,107),/OVER LIMIT/);
assert.doesNotMatch(project(1,106),/OVER LIMIT/);
assert.equal(full.columns[121],40);

for(const file of process.argv.slice(2)){
    const data=JSON.parse(fs.readFileSync(file,"utf8"));
    if(data.top_y_size_nibble){
        const scene=prepareSceneH40(data);
        assert.equal(scene.total,data.audit_total);
        assert.equal(Math.max(...scene.entries),data.audit_peak_entries);
        assert.equal(Math.max(...scene.columns),data.audit_peak_columns);
        console.log(file,sceneH40(scene,[],0),sceneH40(scene,[square],144));
        continue;
    }
    const bank=prepareAssembly(data);
    let samples=0;
    for(const view of bank.views)for(const state of data.document.states){
        for(let i=0;i<state.metadata.frames.length;i++)for(let p=0;p<view.phases;p++){
            const text=drawAssembly(ctx,bank,view,p,state,i,4);
            assert.match(text,/H40 actor estimate .*Full upload \d+ tiles/);
            assert.doesNotMatch(text,/NaN|OVER LIMIT/);
            samples++;
        }
    }
    console.log(file,bank.views.length,"views",samples,"samples");
}
