// Explicit release delimits the entire performance when dynamic templates are enabled.
export class Segment {
  constructor(){this.reset()}
  reset(){this.frames=[];this.release=null;this.invalid=false}
  update(hands,time){
    if(hands.length){
      this.release=null
      if(this.frames.length&&(time-this.frames[0].t>8||time-this.frames.at(-1).t>.45))this.invalid=true
      if(this.frames.length>=160)this.invalid=true
      if(!this.invalid)this.frames.push({t:time,hands})
    }else if(this.frames.length){
      this.release??=time
      if(time-this.release>=.25){
        const frames=this.invalid?[]:this.frames
        this.reset();return frames
      }
    }
    return null
  }
}
