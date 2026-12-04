import test from 'node:test'
import assert from 'node:assert/strict'
import { remainingSeconds } from './countdownTime.js'

test('returning to a question uses time since the server snapshot, not the original duration', () => {
  assert.equal(remainingSeconds(30, 1000, 1000), 30)
  assert.equal(remainingSeconds(30, 1000, 16000), 15)
  assert.equal(remainingSeconds(30, 1000, 21000), 10)
})

test('repeated remounts cannot restart the same snapshot or show time after expiry', () => {
  for (const elapsed of [15, 20, 30, 45]) {
    assert.equal(remainingSeconds(30, 1000, 1000 + elapsed * 1000), Math.max(0, 30 - elapsed))
  }
})

test('fresh extension or reopening snapshots start from the new server remainder', () => {
  assert.equal(remainingSeconds(30, 1000, 31000), 0)
  assert.equal(remainingSeconds(30, 31000, 31000), 30)
  assert.equal(remainingSeconds(45, 31000, 36000), 40)
})

test('untimed polls stay untimed and delayed browser ticks catch up', () => {
  assert.equal(remainingSeconds(null, 1000, 15000), null)
  assert.equal(remainingSeconds(undefined, 1000, 15000), null)
  assert.equal(remainingSeconds(60, 1000, 41900), 20)
})
