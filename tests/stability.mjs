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
