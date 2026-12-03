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
import {webcrypto} from 'node:crypto'
if(!globalThis.crypto)globalThis.crypto=webcrypto
import {DiagnosticTrace,reasons} from '../frontend/segment.mjs'
const trace=new DiagnosticTrace()
for(let i=0;i<500;i++)trace.add(i/10,[],{leading:null,reason:'NO_HAND'})
assert.ok(trace.frames.length<=121)
assert.equal(reasons[trace.frames.at(-1).decision.reason],'Гар илрээгүй')
trace.reset();assert.equal(trace.frames.length,0)
