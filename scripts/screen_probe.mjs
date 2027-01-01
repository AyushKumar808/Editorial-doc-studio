// Executed in the QA browser. Re-draw without each image to estimate the actual
// contribution after cropping, transforms, globalAlpha and overpainting.
export function screenProbe({time, files, videoUrls = {}}) {
  const canvas = document.querySelector("#explainer-canvas") || document.querySelector("canvas");
  const mini = document.createElement("canvas");
  mini.width = 160; mini.height = 90;
  const ctx = mini.getContext("2d", {willReadFrequently:true});
  const proto = CanvasRenderingContext2D.prototype;
  const draw = proto.drawImage, fill = proto.fillText;
  const seen = new Set(), events = new Set(), labels = new Set();
  const lookup = new Map([
    ...Object.entries(files).map(([k,v]) => [new URL(v,location.href).href,k]),
    ...Object.entries(videoUrls).map(([k,v]) => [v,k]),
  ]);
  let disabled = null;
  const previous = window.__studioTrace;
  window.__studioTrace = (event, image) => {
    if (disabled) return;
    events.add(event);
    if(image) events.add(event+":"+lookup.get(image.currentSrc || image.src));
  };
  proto.drawImage = function(src,...args) {
    if (src instanceof HTMLImageElement) {
      const id = lookup.get(src.currentSrc || src.src) || "!UNREGISTERED";
      if (!disabled) seen.add(id);
      if (disabled === id) return;
    }
    return draw.call(this,src,...args);
  };
  proto.fillText = function(text,...args) {
    if (!disabled && this.canvas === canvas && this.globalAlpha > .25) labels.add(String(text));
    return fill.call(this,text,...args);
  };
  function sample() {
    window.seekTo(time);
    ctx.clearRect(0, 0, 160, 90);
    draw.call(ctx,canvas,0,0,160,90);
    return ctx.getImageData(0,0,160,90).data;
  }
  try {
    const full = sample(), visible = {}, luma = [];
    for (const id of seen) {
      disabled = id;
      const without = sample();
      let changed=0;
      for(let j=0;j<full.length;j+=4){
        const diff=Math.abs(full[j]-without[j])+Math.abs(full[j+1]-without[j+1])+Math.abs(full[j+2]-without[j+2]);
        if(diff>42) changed++;
      }
      visible[id]=changed/14400;
    }
    // Compare to a decoded 32x18 thumbnail at the same frame in the final file.
    for(let y=0;y<90;y+=5) for(let x=0;x<160;x+=5){
      let total=0;
      for(let v=y;v<y+5;v++) for(let u=x;u<x+5;u++){
        const j=(v*160+u)*4;
        total+=.299*full[j]+.587*full[j+1]+.114*full[j+2];
      }
      luma.push(Math.round(total/25));
    }
    return {time,visible,events:[...events],labels:[...labels],luma};
  } finally {
    proto.drawImage=draw; proto.fillText=fill;
    window.__studioTrace=previous;
    window.seekTo(time);
  }
}
