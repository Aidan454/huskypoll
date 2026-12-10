import { useState } from 'react'
import { Link } from 'react-router'
import { useAuth } from '../../hooks.js'
import { effectiveMode, supportsInstructorModes } from './modePolicy.js'
import { InstructorModeContext, useInstructorMode } from './modeContext.js'

/** Per-account, per-tab UI preference. No API requests or route changes on switch. */
export function InstructorModeProvider({ children }) {
  const { user } = useAuth()
  const key = `huskypoll:instructor-mode:${user?.id}`
  const [preferences, setPreferences] = useState({})
  let stored = 'editing'
  try { stored = sessionStorage.getItem(key) } catch { /* Storage may be unavailable. */ }
  const mode = effectiveMode(user, preferences[key] ?? stored)
  function switchMode(next) {
    if (!supportsInstructorModes(user) || !['lecture', 'editing'].includes(next)) return
    setPreferences((previous) => ({ ...previous, [key]: next }))
    try { sessionStorage.setItem(key, next) } catch { /* In-memory switching still works. */ }
  }
  return <InstructorModeContext.Provider value={{ mode, lecture: mode === 'lecture', enabled: supportsInstructorModes(user), switchMode }}>
    {children}
  </InstructorModeContext.Provider>
}

export function InstructorModeSwitch() {
  const { mode, enabled, switchMode } = useInstructorMode()
  if (!enabled) return null
  return <div className="instructor-mode" role="group" aria-label="Instructor mode">
    {['lecture', 'editing'].map((value) => <button key={value} type="button" className={`btn btn-sm${mode === value ? ' btn-primary' : ''}`} aria-pressed={mode === value} onClick={() => switchMode(value)}>
      {value === 'lecture' ? 'Lecture Mode' : 'Editing Mode'}
    </button>)}
  </div>
}

/** Keep a mounted management form's state when switching, but hide its controls. */
export function EditingOnly({ children, courseId }) {
  const { lecture, switchMode } = useInstructorMode()
  return <>
    {lecture && <div className="card mode-notice" role="status">
      <h2>Available in Editing Mode</h2>
      <p>Use Editing Mode to prepare questions or manage your course. Switching modes keeps your current course and does not stop live polls.</p>
      <div className="row">
        <button type="button" className="btn btn-primary" onClick={() => switchMode('editing')}>Switch to Editing Mode</button>
        <Link className="btn" to={courseId ? `/courses/${courseId}` : '/courses'}>Go to polls</Link>
      </div>
    </div>}
    <div hidden={lecture}>{children}</div>
  </>
}
