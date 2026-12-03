import assert from 'node:assert/strict'
import {Stabilizer} from '../frontend/stability.mjs'
const s=new Stabilizer()
const hold=(label,start)=>Array.from({length:12},(_,i)=>s.update(label,1,start+i*100).append).filter(Boolean)
assert.deepEqual(hold('А',0),['А'])
assert.deepEqual(hold('А',1200),[])
s.update(null,1,2400);assert.deepEqual(hold('А',2500),[])
s.update(null,0,3800);s.update(null,0,4090)
assert.deepEqual(hold('А',4200),['А'])
assert.deepEqual(hold('Б',5500),['Б'])
import {Segment} from '../frontend/segment.mjs'
const seg=new Segment()
const movement=()=>{for(let i=0;i<10;i++)assert.equal(seg.update([{}],i/10),null)}
movement()
assert.equal(seg.update([],1),null)
assert.equal(seg.update([],1.3).length,10)
assert.equal(seg.update([],1.6),null)
movement()
assert.equal(seg.update([],1),null)
assert.equal(seg.update([{}],1.1),null)
assert.equal(seg.update([],1.2),null)
assert.equal(seg.update([],1.5).length,11)
