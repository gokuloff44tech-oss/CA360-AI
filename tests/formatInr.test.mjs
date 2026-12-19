import {test} from 'node:test'
import assert from 'node:assert/strict'
import {formatInr} from '../src/components/gst/formatInr.ts'
test('Indian digit grouping and exact large amounts',()=>{
  assert.equal(formatInr('23000.00'),'₹23,000.00')
  assert.equal(formatInr('123456789012345678901.09'),'₹12,34,56,78,90,12,34,56,78,901.09')
  assert.equal(formatInr('-5000.25'),'−₹5,000.25')
  assert.equal(formatInr('0.00'),'₹0.00')
  assert.equal(formatInr(null),'Unavailable')
})
