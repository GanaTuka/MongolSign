export class Stabilizer {
  constructor(){this.reset()}
  reset(){this.frames=[];this.held=null;this.release=null;this.last=-Infinity;this.previous=-Infinity}
  update(label,hands,time,cooldown=500){
    if(time-this.previous>900){this.frames=[];this.release=null}
    this.previous=time
    if(!hands){
      this.release??=time
      if(time-this.release>=250)this.held=null
    }else this.release=null
    this.frames=this.frames.filter(f=>time-f.time<=850)
    this.frames.push({label,time})
    const same=this.frames.filter(f=>label&&f.label===label)
    const ratio=same.length/this.frames.length
    const ready=label&&same.length>=3&&ratio>=.8&&time-same[0].time>=350
    if(ready&&this.held!==label&&time-this.last>=cooldown){
      this.held=label;this.last=time
      return {append:label,ratio}
    }
    return {append:null,ratio}
  }
}
