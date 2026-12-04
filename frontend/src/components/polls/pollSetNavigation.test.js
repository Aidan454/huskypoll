import test from 'node:test'
import assert from 'node:assert/strict'
import { pollSetView, openSetQuestion } from './pollSetNavigation.js'

const polls = [{ id: 10, position: 0, status: 'closed' }, { id: 11, position: 1, status: 'open' },
  { id: 12, position: 2, status: 'draft' }, { id: 13, position: 3, status: 'draft' }]

test('browsing selects a draft without changing the live question or mutating data', () => {
  const before = JSON.stringify(polls)
  const view = pollSetView(polls, '1', '12')
  assert.deepEqual(view.set.map((p) => p.id), [11, 12, 13])
  assert.equal(view.current.id, 11)
  assert.equal(view.shown.id, 12)
  assert.equal(view.index, 1)
  assert.equal(JSON.stringify(polls), before)
})

test('completed sets preserve the boundary and selected previous question after reload', () => {
  const closed = polls.map((p) => ({ ...p, status: 'closed' }))
  const view = pollSetView(closed, '1', '11')
  assert.equal(view.shown.id, 11)
  assert.equal(view.set.length, 3)
  assert.equal(view.current, undefined)
})

test('invalid or removed selection falls back to the live question; empty set is safe', () => {
  assert.equal(pollSetView(polls, '1', '999').shown.id, 11)
  assert.equal(pollSetView([], '0', null).shown, undefined)
})

test('opening a draft closes other live questions first, without deleting answers', async () => {
  const calls = []
  const api = { post: async (path) => { calls.push(path); return { id: 12, status: 'open' } } }
  const result = await openSetQuestion(api, polls[2], polls)
  assert.deepEqual(calls, ['/polls/11/close', '/polls/12/open'])
  assert.equal(result.id, 12)
})

test('revisiting a closed question reopens it after closing the live one', async () => {
  const calls = []
  await openSetQuestion({ post: async (path) => calls.push(path) }, polls[0], polls)
  assert.deepEqual(calls, ['/polls/11/close', '/polls/10/reopen'])
})

test('failed close prevents opening another question', async () => {
  const calls = []
  await assert.rejects(openSetQuestion({ post: async (path) => { calls.push(path); throw Error('Offline') } }, polls[2], polls), /Offline/)
  assert.deepEqual(calls, ['/polls/11/close'])
})
