import test from 'node:test'
import assert from 'node:assert/strict'
import { formatPageTitle } from '../src/title.js'

test('page titles use hyphen separators and end with the site name', () => {
  assert.equal(formatPageTitle('Polls', 'CSE 1010'), 'Polls - CSE 1010 - HuskyPoll')
  assert.equal(formatPageTitle('Q&A', null, '', '  '), 'Q&A - HuskyPoll')
  assert.equal(formatPageTitle(), 'HuskyPoll')
})
