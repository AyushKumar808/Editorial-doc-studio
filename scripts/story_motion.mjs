// Optional, seekable drawing primitives. All positions use the supplied scene time.
const clamp = x => Math.max(0,Math.min(1,x));
const mix = (a,b,u) => a+(b-a)*u;
export function progress(t,from,to) {
  if (!(to>from)) throw new RangeError("Expected a positive duration");
  const x=clamp((t-from)/(to-from));
  return x*x*x*(x*(x*6-15)+10); // zero velocity and acceleration at both ends
}

// Damped response for light objects. Use progress() for precise data reveals.
export function settle(t,start,frequency=2,damping=.8) {
  if (!(frequency>0 && damping>0 && damping<=1)) throw new RangeError("Invalid spring");
  const u=Math.max(0,t-start)*2*Math.PI*frequency;
  if(damping===1) return 1-(1+u)*Math.exp(-u);
  const b=Math.sqrt(1-damping*damping);
  return 1-Math.exp(-damping*u)*(Math.cos(b*u)+damping*Math.sin(b*u)/b);
}

// Build once per route. Distance-based travel avoids speeding up at sparse map vertices.
export function route(vertices) {
  const pts=[], lengths=[];
  let total=0;
  for(const [x,y] of vertices) {
    const prev=pts.at(-1);
    const step=prev ? Math.hypot(x-prev.x,y-prev.y) : 0;
    if(prev && !step) continue;
    total+=step; pts.push({x,y}); lengths.push(total);
  }
  if(!total) throw new RangeError("Expected distinct points");
  return (u,ctx=null)=>{
    const d=clamp(u)*total;
    let i=1;
    while(i<pts.length-1 && lengths[i]<d) i++;
    const f=(d-lengths[i-1])/(lengths[i]-lengths[i-1]),a=pts[i-1],b=pts[i];
    const p={x:mix(a.x,b.x,f),y:mix(a.y,b.y,f),heading:Math.atan2(b.y-a.y,b.x-a.x)};
    if(ctx) {
      ctx.beginPath(); ctx.moveTo(pts[0].x,pts[0].y);
      for(let j=1;j<i;j++) ctx.lineTo(pts[j].x,pts[j].y);
      ctx.lineTo(p.x,p.y); ctx.stroke();
    }
    return p;
  };
}

// Match a table cell to a chart, or a map region to an archive crop.
export function bridgeBox(a,b,u) {
  const box={};
  for(const k of ["x","y","w","h"]) box[k]=mix(a[k],b[k],clamp(u));
  return box;
}

export function camera(ctx,viewport,from,to,u,paint) {
  u=clamp(u);
  const zoom=from.zoom*(to.zoom/from.zoom)**clamp(u);
  if(!(zoom>0)) throw new RangeError("Camera must stay in front of plane");
  ctx.save();
  try {
    ctx.translate(viewport.w/2,viewport.h/2);
    ctx.scale(zoom,zoom);
    ctx.translate(-mix(from.x,to.x,u),-mix(from.y,to.y,u));
    paint(ctx,zoom);
  } finally {ctx.restore()}
}

// Perspective projection for separated cutouts and 3D geometry with camera-space depth.
export function project({x,y,z},{x:cx,y:cy,z:cz,focal,ox,oy}) {
  if(z<=cz || focal<=0) return null;
  const scale=focal/(z-cz);
  return {x:ox+(x-cx)*scale,y:oy+(y-cy)*scale,scale};
}

// Use one domain for every series. Negative bars grow on the other side of zero.
export function bar(value,[lo,hi],[left,right],reveal=1) {
  if(!(lo<=0 && hi>=0 && hi>lo && value>=lo && value<=hi)) throw new RangeError("Invalid shared scale");
  const factor=(right-left)/(hi-lo), zero=left-lo*factor;
  const tip=zero+value*factor*clamp(reveal);
  return {zero,tip,x:Math.min(zero,tip),width:Math.abs(tip-zero)};
}