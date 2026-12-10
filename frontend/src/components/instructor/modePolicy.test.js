import test from 'node:test'
import assert from 'node:assert/strict'
import { effectiveMode, supportsInstructorModes, visibleCourseTabs } from './modePolicy.js'

test('modes apply to instructors/TAs, never students, guests or admins', () => {
  for (const role of ['instructor', 'ta']) assert.equal(supportsInstructorModes({ role }), true)
  for (const user of [null, { role: 'student' }, { role: 'guest' }, { role: 'admin' }, { role: 'instructor', is_admin: true }]) {
    assert.equal(supportsInstructorModes(user), false)
    assert.equal(effectiveMode(user, 'lecture'), 'editing')
  }
})
test('missing or invalid preferences preserve the existing editing UI', () => {
  for (const value of [null, undefined, 'admin', 'editing']) assert.equal(effectiveMode({ role: 'instructor' }, value), 'editing')
  assert.equal(effectiveMode({ role: 'instructor' }, 'lecture'), 'lecture')
})
test('lecture navigation keeps polls/lectures and removes every management tab without mutation', () => {
  const tabs = ['1', 'lectures', 'roster', 'staff', 'grades', 'activity', 'settings'].map((name) => ({ to: name === '1' ? '/courses/1' : `/courses/1/${name}` }))
  assert.deepEqual(visibleCourseTabs(tabs, true).map((tab) => tab.to), ['/courses/1', '/courses/1/lectures'])
  assert.equal(visibleCourseTabs(tabs, false), tabs)
  assert.equal(tabs.length, 7)
})
