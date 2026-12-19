import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {readReview} from '../src/lib/reviewData.ts'
const raw = JSON.parse(readFileSync(new URL('./reviewDemo.json', import.meta.url)))
const read = x => readReview(x, 'C001', '2026-11')
test('both response formats agree',()=>assert.deepEqual(read(raw),read({reconciliation:raw})))
test('taxable values',()=>{
  const r=read(raw)
  assert.deepEqual([r.books,r.twoB,r.variance,r.matched,r.exceptions],['23000.00','17500.00','5500.00',1,2])
})
test('missing and mismatched amounts differ',()=>{
  const rows=read(raw).findings
  assert.equal(rows.find(f=>f.invoice==='INV-002').difference,'500.00')
  assert.equal(rows.find(f=>f.invoice==='INV-003').difference,null)
})
for(const key of ['period','client_id','findings','run_id']) test('reject wrong '+key,()=>{
  assert.throws(()=>read({...raw,[key]:key==='run_id'?'':'wrong'}))
})
test('reject float',()=>assert.throws(()=>read({...raw,summary:{...raw.summary,difference:5500}})))
test('evidence retained', () => {
  const f=read(raw).findings[0]
  assert.equal(f.booksValue,'8000.00')
  assert.equal(f.twoBValue,'7500.00')
  assert.equal(f.sourceRow,3)
  assert.ok(f.explanation.includes('INV-002'))
  assert.ok(f.recommendedAction.includes('Verify'))
})
test('invalid wrappers and client scope rejected',()=>{
  assert.throws(()=>read({reconciliation:null}),/wrapper/)
  assert.throws(()=>read({...raw,client_id:' C001'}),/mismatch/)
  assert.throws(()=>read({...raw,findings:null}))
  assert.throws(()=>read({...raw,findings:undefined}))
})
test('status normalization, unknown and negative differences',()=>{
  const f=raw.findings[0]
  const r=read({...raw,summary:{...raw.summary,difference:'-10.20'},findings:[
    {...f,status:' missing_in_books ',difference:'-10.20'},
    {...f,finding_id:'F-OTHER',status:'FUTURE_STATUS'}
  ]})
  assert.equal(r.variance,'-10.20')
  assert.equal(r.findings[0].status,'MISSING_IN_BOOKS')
  assert.equal(r.findings[0].difference,'-10.20')
  assert.equal(r.findings[1].status,'FUTURE_STATUS')
})
test('duplicate IDs rejected',()=>assert.throws(()=>read({...raw,findings:[raw.findings[0],raw.findings[0]]})))
