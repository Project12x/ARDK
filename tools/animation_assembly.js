"use strict";

// Local preview data only. Neither image data nor the view layout is ROM
// input. Keep all names in Maps and never resolve external file paths.
function prepareAssembly(data) {
    const record=v=>v!==null&&typeof v==="object"&&!Array.isArray(v);
    const bounded=(v,max)=>Array.isArray(v)&&v.length>0&&v.length<=max;
    const direction=v=>Array.isArray(v)&&v.length===2&&v.every(n=>integer(n,-1,1));
    const required=(ok,why)=>{if(!ok)throw Error(why);};
    required(data.schema==="ardk-assembly-1"&&typeof data.filename==="string"&&
        /^[A-Za-z0-9_-]+[.]json$/i.test(data.filename),"Invalid assembly name or version");
    validate(data.document);
    required(record(data.images)&&integer(Object.keys(data.images).length,1,1024)&&
        bounded(data.views,32),"Expected indexed images and named views");
    const sources=new Map(Object.entries(data.images));
    let pixels=0;
    for(const [id,image] of sources){
        required(id.length>0&&id.length<=128&&record(image),"Invalid image ID");
        const {palette,rows}=image;
        required(bounded(palette,16)&&palette.every(c=>typeof c==="string"&&/^[0-9a-f]{6}$/i.test(c))&&
            bounded(rows,128)&&typeof rows[0]==="string"&&integer(rows[0].length,1,128),"Invalid palette or size for "+id);
        pixels+=rows.length*rows[0].length;
        required(pixels<=2097152,"Assembly exceeds two megapixels");
        for(const row of rows){
            required(typeof row==="string"&&row.length===rows[0].length&&/^[a-f0-9]+$/i.test(row),"Invalid pixel row in "+id);
            for(const pixel of row)required(parseInt(pixel,16)<palette.length,"Palette index outside "+id);
        }
    }
    const names=new Set(), tracks=new Set(), used=new Set();
    for(const s of data.document.states){
        for(const key of Object.keys(s.metadata.tracks||{}))tracks.add(key);
        for(const [pose] of s.metadata.frames)used.add(pose);
    }
    const views=data.views.map(view=>{
        required(record(view)&&typeof view.name==="string"&&view.name.trim()&&view.name.length<=96&&
            !names.has(view.name)&&direction(view.forward)&&record(view.poses),"Invalid assembly view");
        names.add(view.name);
        const {phases=1,period=1}=view;
        required(integer(phases,1,32)&&integer(period,1,255),"Invalid phase cycle");
        const poses=new Map();
        for(const [key,parts] of Object.entries(view.poses)){
            const pose=Number(key);
            required(integer(pose,0,65535)&&String(pose)===key&&bounded(parts,16),"Invalid pose "+key);
            for(const part of parts){
                required(record(part)&&sources.has(part.image)&&integer(part.x,-512,512)&&
                    integer(part.y,-512,512),"Invalid part in pose "+key);
                const {flipX=false,flipY=false,forward=view.forward,tracks:keys=[],require:on=0,forbid:off=0}=part;
                required(typeof flipX==="boolean"&&typeof flipY==="boolean"&&direction(forward)&&
                    Array.isArray(keys)&&keys.length<=4&&keys.every(k=>tracks.has(k))&&
                    integer(on,0,65535)&&integer(off,0,65535)&&!(on&off)&&
                    (part.phase===undefined||integer(part.phase,0,phases-1)),"Invalid part settings in "+key);
            }
            poses.set(pose,parts);
        }
        for(const pose of used)required(poses.has(pose),"Missing pose "+pose+" in "+view.name);
        return {name:view.name,forward:view.forward,poses,phases,period};
    });
    // Decode each indexed image only when actually viewed. Index zero is clear.
    const cache=new Map();
    function bitmap(id){
        if(cache.has(id))return cache.get(id);
        const {palette,rows}=sources.get(id);
        const surface=document.createElement("canvas");
        surface.width=rows[0].length;surface.height=rows.length;
        const ctx=surface.getContext("2d");
        for(let y=0;y<rows.length;y++)for(let x=0;x<surface.width;x++){
            const ink=parseInt(rows[y][x],16);
            if(ink){ctx.fillStyle="#"+palette[ink];ctx.fillRect(x,y,1,1);}
        }
        cache.set(id,surface);
        return surface;
    }
    return {views,bitmap};
}

// Estimate the whole actor in native pixels, independent of zoom and camera.
// A split every four tiles adds SAT entries vertically but leaves each
// covered scanline's horizontal demand unchanged, including clear pixels.
function actorBands(rectangles){
    let total=0, tiles=0;
    const bands=rectangles.map(({y,width,height})=>{
        const columns=Math.ceil(width/8), rows=Math.ceil(height/8);
        const sprites=Math.ceil(columns/4);
        total+=sprites*Math.ceil(rows/4);
        tiles+=columns*rows;
        return {top:y,bottom:y+rows*8,sprites,columns};
    });
    return {bands,total,tiles};
}

function actorH40(rectangles){
    const {bands,total,tiles}=actorBands(rectangles);
    let peakSprites=0, peakColumns=0;
    // Demand can rise only at a top edge. Poses contain at most 16 parts.
    for(const {top} of bands){
        let sprites=0, columns=0;
        for(const band of bands){
            if(top>=band.top&&top<band.bottom){
                sprites+=band.sprites;
                columns+=band.columns;
            }
        }
        peakSprites=Math.max(peakSprites,sprites);
        peakColumns=Math.max(peakColumns,columns);
    }
    const over=total>80||peakSprites>20||peakColumns>40;
    return "H40 actor estimate"+(over?" · OVER LIMIT":"")+" · "+total+"/80 sprites"+
        " · Line peaks "+peakSprites+"/20 sprites, "+peakColumns+"/40 columns"+
        " · Full upload "+tiles+" tiles ("+tiles*32+" B)";
}

// Astral md_sat_audit.audit_h40 uses signed screen tops and size nibbles.
// Offscreen entries still consume SAT slots. X never discounts sprite width.
function chargeH40(lines,top,bottom,sprites,columns){
    for(let y=Math.max(0,top);y<Math.min(224,bottom);y++){
        lines.entries[y]+=sprites;
        lines.columns[y]+=columns;
    }
}

function prepareSceneH40(data){
    const pairs=Array.isArray(data)?data:data?.top_y_size_nibble;
    if(!Array.isArray(pairs)||pairs.length>1024)throw Error("Expected up to 1024 [screen Y, size] pairs");
    const scene={total:pairs.length,entries:new Uint16Array(224),columns:new Uint16Array(224)};
    for(const [i,pair] of pairs.entries()){
        if(!Array.isArray(pair)||pair.length!==2||!integer(pair[0],-128,383)||!integer(pair[1],0,15))
            throw Error("Entry "+(i+1)+" needs integer Y from -128 to 383 and size from 0 to 15");
        const [y,size]=pair;
        chargeH40(scene,y,y+8*((size&3)+1),1,1+(size>>2));
    }
    return scene;
}

function sceneH40(scene,rectangles,originY){
    if(!integer(originY,-128,383))return "Enter an integer origin Y from -128 to 383";
    const lines={entries:scene.entries.slice(),columns:scene.columns.slice()};
    const actor=actorBands(rectangles);
    for(const band of actor.bands)
        chargeH40(lines,originY+band.top,originY+band.bottom,band.sprites,band.columns);
    const total=scene.total+actor.total;
    const first=lines.entries.findIndex((count,y)=>count>20||lines.columns[y]>40);
    return "Scene + actor (all captured sprites retained)"+(total>80||first>=0?" · OVER LIMIT":"")+" · "+total+"/80 sprites"+
        " · Line peaks "+Math.max(...lines.entries)+"/20 sprites, "+Math.max(...lines.columns)+"/40 columns"+
        (first>=0?" · First over line "+first:"");
}

function drawAssembly(ctx,bank,view,phase,state,frame,z,originY){
    const pose=state.metadata.frames[frame][0], active=state.metadata.windows?.[frame]||0;
    const parts=view.poses.get(pose);
    if(!parts)return "No mapping for pose "+pose;
    // The camera stays put when a shoe plants or an effect briefly widens
    // the silhouette. Frame the whole view, not just this tick's pieces.
    if(!view.bounds){
        const bounds=[0,0,0,0];
        for(const group of view.poses.values())for(const p of group){
            const img=bank.bitmap(p.image);
            bounds[0]=Math.min(bounds[0],p.x);
            bounds[1]=Math.min(bounds[1],p.y);
            bounds[2]=Math.max(bounds[2],p.x+img.width);
            bounds[3]=Math.max(bounds[3],p.y+img.height);
        }
        view.bounds=bounds;
    }
    const [left,top,right,bottom]=view.bounds;
    const origin=(half,min,max)=>Math.max(8-min*z,Math.min(half,half*2-8-max*z));
    const cx=(right-left)*z<=368?origin(192,left,right):192-Math.round((left+right)*z/2);
    const cy=(bottom-top)*z<=272?origin(144,top,bottom):144-Math.round((top+bottom)*z/2);
    ctx.fillStyle="#3c3e42";ctx.fillRect(cx,0,1,288);ctx.fillRect(0,cy,384,1);
    const rectangles=[];
    let clipped=false;
    for(const part of parts){
        if((part.phase!==undefined&&phase!==part.phase)||(active&part.forbid)||
           (active&part.require)!==(part.require||0))continue;
        const [fx,fy]=part.forward||view.forward;
        let {x,y}=part;
        for(const key of part.tracks||[]){
            const [u,v]=state.metadata.tracks?.[key]?.[frame]||[0,0];
            x+=fx*u;y+=fy*u+v;
        }
        const image=bank.bitmap(part.image);
        if(cx+x*z<0||cy+y*z<0||cx+(x+image.width)*z>384||cy+(y+image.height)*z>288)clipped=true;
        ctx.save();
        ctx.translate(cx+z*(x+(part.flipX?image.width:0)),cy+z*(y+(part.flipY?image.height:0)));
        ctx.scale(part.flipX?-z:z,part.flipY?-z:z);
        ctx.drawImage(image,0,0);
        ctx.restore();
        rectangles.push({y,width:image.width,height:image.height});
    }
    return view.name+" · Pose "+pose+" · "+rectangles.length+" visible parts"+
        (view.phases>1?" · Phase "+phase:"")+(clipped?" · Reduce zoom to see all parts":"")+" · "+actorH40(rectangles)+
        (bank.scene?" · "+sceneH40(bank.scene,rectangles,originY):"");
}
