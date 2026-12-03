// Each displayed character points to the raw interval that produced it.
export class TextBuffer {
  raw=''; chars=[]; evidence={}; actions=[]; manual=false
  get enhanced(){return this.chars.map(c=>c.ch).join('')}
  edit(start,end,insert,event=null,typed=false){
    // A raw edit inside an approved substitution restores the surviving raw letters.
    const expanded=[],seen=new Set()
    for(const c of this.chars){
      const overlap=c.generated && c.start<c.end && (start<c.end && end>c.start || start===end && start>c.start && start<c.end)
      if(!overlap){expanded.push(c);continue}
      const key=c.start+'-'+c.end
      if(seen.has(key))continue
      seen.add(key)
      for(let i=c.start;i<c.end;i++)expanded.push({ch:this.raw[i],start:i,end:i+1})
    }
    this.chars=expanded
    const before=this.chars.filter(c=>c.end<=start)
    const after=this.chars.filter(c=>c.start>=end&&!before.includes(c))
    const shift=insert.length-(end-start), kept={}
    for(const [p,e] of Object.entries(this.evidence)){
      if(+p<start)kept[p]=e
      else if(+p>=end)kept[+p+shift]=e
    }
    if(event)kept[start]=event
    this.evidence=kept
    this.chars=[...before,...insert.split('').map((ch,i)=>({ch,start:start+i,end:start+i+1})),
      ...after.map(c=>({...c,start:c.start+shift,end:c.end+shift}))]
    this.raw=this.raw.slice(0,start)+insert+this.raw.slice(end)
    this.manual=this.manual||typed
    if(!this.raw){this.manual=false;this.actions=[];this.chars=[]}
  }
  accept(start,end,replacement,kind){
    const a=this.chars[start]?.start??this.raw.length,b=this.chars[end-1]?.end??a
    this.chars.splice(start,end-start,...replacement.split('').map(ch=>({ch,start:a,end:Math.max(a,b),generated:true})))
    this.actions.push({kind,accepted:true,start:a,end:b,replacement})
  }
  mappedEvidence(){
    return Object.fromEntries(this.chars.flatMap((c,i)=>!c.generated&&this.evidence[c.start]?[[i,this.evidence[c.start]]]:[]))
  }
}
