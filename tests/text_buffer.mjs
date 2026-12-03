import assert from 'node:assert/strict'
import {TextBuffer} from '../frontend/text_buffer.mjs'
const b=new TextBuffer()
b.edit(0,0,'с',{event_id:'1'});b.edit(1,1,'н',{event_id:'2'})
b.accept(0,2,'сайн ','abbreviation');assert.equal(b.raw,'сн')
b.edit(2,2,'б',{event_id:'3'});assert.equal(b.enhanced,'сайн б')
assert.deepEqual(Object.keys(b.mappedEvidence()),['5'])
b.edit(0,1,'т',null,true);assert.equal(b.enhanced,'тнб')
assert.deepEqual(Object.keys(b.evidence),['1','2'])
b.edit(0,0,'А',null,true);assert.equal(b.evidence[3].event_id,'3')
b.edit(0,b.raw.length,'');assert.equal(b.enhanced,'')
