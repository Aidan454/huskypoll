import { useInstructorMode } from '../instructor/modeContext.js'
// Shared by single/quick polls and the multi-question presentation screen.
import { createContext, useContext, useEffect, useState } from 'react'
import { createPortal } from 'react-dom'
import { Link } from 'react-router'
import { api } from '../../api.js'
import PollControls from '../PollControls/PollControls.jsx'
import { AnswerKey, PollCountdown, QuestionBody, ResultsView } from '../PollParts.jsx'
import QuestionEditor from '../QuestionEditor.jsx'
import { ErrorBox, Modal } from '../ui.jsx'
import { useAction, useApi } from '../../hooks.js'
import { connectCourse } from '../../live.js'

// The instructor's sidebar content lives in InstructorPoll (it needs the live
// results and actions), so it portals into the rail rendered by PollFrame.
const PollSidebar = createContext(null)

// Back arrow to the course page, shown at the top of the instructor rail (and
// above the poll on phones).
export function PollBackLink({ course }) {
  const label = `Back to ${course.subject} ${course.catalog}`
  return (
    <Link to={`/courses/${course.id}`} className="poll-back" aria-label={label} title={label}>
      <span className="poll-back-icon" aria-hidden="true" />
    </Link>
  )
}

// Fixed navy rail on wide screens; stacks above the poll on smaller screens. `nav` (the back link)
// sits at the top of the rail and falls back to the top of the page on phones.
export function PollFrame({ nav, textSize, children }) {
  const [sidebarSlot, setSidebarSlot] = useState(null)
  return (
    <PollSidebar.Provider value={sidebarSlot}>
      <div className="poll-shell" {...textSize}>
        <div className="poll-sidebar">
          {nav}
          <div className="poll-sidebar-slot" ref={setSidebarSlot} />
        </div>
        <main className="page">
          {nav && <div className="poll-mobile-nav">{nav}</div>}
          {children}
        </main>
      </div>
    </PollSidebar.Provider>
  )
}

export function InstructorPoll({ poll, setPoll, reloadPoll, onOpen, externalBusy = false, receivedAt, stepper = null }) {
  const { lecture } = useInstructorMode()
  const sidebarEl = useContext(PollSidebar)
  const results = useApi(`/polls/${poll.id}/results`)
  const { setData: setResults } = results
  const [editingKey, setEditingKey] = useState(false)
  const [showAnswer, setShowAnswer] = useState(false)
  const [notice, setNotice] = useState(null)
  const q = poll.question

  useEffect(
    () =>
      connectCourse(poll.course_id, (msg) => {
        if (msg.type === 'results' && msg.results.poll_id === poll.id) setResults(msg.results)
        if (msg.type === 'poll_closed' && msg.poll_id === poll.id) reloadPoll()
        if (msg.type === 'poll_extended' && msg.poll_id === poll.id) reloadPoll()
        if (msg.type === 'poll_opened' && msg.poll.id === poll.id) reloadPoll()
      }),
    [poll.course_id, poll.id, setResults, reloadPoll],
  )

  const [toggleShare, sharing, shareError] = useAction(async () => {
    setPoll(await api.patch(`/polls/${poll.id}`, { show_results: !poll.show_results }))
  })
  const [close, closing, closeError] = useAction(async () => {
    setPoll(await api.post(`/polls/${poll.id}/close`))
    results.reload()
  })
  const [reopen, reopening, reopenError] = useAction(async () => {
    setPoll(onOpen ? await onOpen() : await api.post(`/polls/${poll.id}/reopen`))
    setNotice(null)
    results.reload()
  })
  const [addTime, addingTime, addTimeError] = useAction(async (seconds) => {
    setPoll(await api.post(`/polls/${poll.id}/extend`, { seconds }))
    results.reload()
  })
  const [saveKey, savingKey, keyError] = useAction(async (body) => {
    const r = await api.patch(`/questions/${q.id}`, body)
    setEditingKey(false)
    setNotice(`Answer key saved. ${r.responses_regraded} answers re-marked.`)
    reloadPoll()
    results.reload()
  })

  const r = results.data
  const open = poll.status === 'open'
  const hasKey =
    q.options.some((o) => o.is_correct) ||
    (q.type === 'free_text' && Boolean(q.text_answer)) ||
    (q.type === 'numeric' && q.numeric_answer !== null && q.numeric_answer !== undefined)

  // Timer at the top, then the join code/QR. The add-time button, step-through
  // buttons and PollControls stay pinned to the bottom so the QR can't move them.
  const sidebar = (
    <>
      <div className="poll-sidebar-info">
        {(poll.seconds_remaining !== null || poll.duration_seconds !== null) && (
          <div className="poll-sidebar-summary">
            <PollCountdown seconds={poll.seconds_remaining} receivedAt={receivedAt} />
          </div>
        )}
        {open && poll.access_code && (
          <div className="poll-sidebar-code">
            <img className="qr" src={api.qrUrl(poll.id)} alt={`QR code for ${poll.join_url}`} />
            <div className="code-big">{poll.access_code}</div>
          </div>
        )}
      </div>
      <div className="poll-sidebar-actions">
        {poll.duration_seconds !== null && poll.status !== 'draft' && (
          <div className="poll-sidebar-add-time">
            <AddTimeButton
              onClick={() => addTime(30)}
              busy={addingTime}
              title={poll.status === 'closed' ? 'Reopen with 30 more seconds' : 'Add 30 seconds'}
            />
          </div>
        )}
        {stepper && <div className="poll-sidebar-stepper">{stepper}</div>}
        <div className="poll-sidebar-controls">
          <PollControls
            showResults={poll.show_results}
            onToggleResults={() => toggleShare()}
            isOpen={open}
            onToggleOpen={() => (open ? close() : reopen())}
            busy={externalBusy || sharing || closing || reopening}
            onAddTime={poll.duration_seconds !== null && poll.status !== 'draft' ? () => addTime(30) : undefined}
            addTimeBusy={addingTime}
            addTimeTitle={poll.status === 'closed' ? 'Reopen with 30 more seconds' : 'Add 30 seconds'}
          />
        </div>
      </div>
    </>
  )

  return (
    <>
      {sidebarEl && createPortal(sidebar, sidebarEl)}
      <div className="present">
        <div className="present-stat">
          <div className="stat">{r?.responses ?? '–'}</div>
          <div className="stat-label">Answers</div>
        </div>
        <div>
          <ErrorBox error={shareError || closeError || reopenError || addTimeError} />
          <QuestionBody question={q} />
          {poll.show_results && (
            <>
              <h3 style={{ marginTop: 8 }}>Results</h3>
              {results.error ? (
                <ErrorBox error={results.error} />
              ) : (
                <ResultsView question={q} results={r} revealCorrect={showAnswer} />
              )}
            </>
          )}
          {!open && !lecture && (
            <div style={{ marginTop: 16 }}>
              {notice && <div className="alert alert-success">{notice}</div>}
              {poll.status === 'closed' && showAnswer && <AnswerKey question={q} />}
              <button type="button" className="btn btn-sm" onClick={() => setEditingKey(true)}>
                Edit answer key / explanation
              </button>
            </div>
          )}
          {hasKey && poll.status === 'closed' && (
            <div className="row" style={{ marginTop: 16 }}>
              <button type="button" className="btn btn-sm" onClick={() => setShowAnswer((v) => !v)}>
                {showAnswer ? 'Hide answer' : 'Show answer'}
              </button>
            </div>
          )}
        </div>
      </div>

      <Modal open={editingKey} onClose={() => setEditingKey(false)} title="Answer key" wide>
        <QuestionEditor
          question={q}
          onSubmit={saveKey}
          busy={savingKey}
          error={keyError}
          submitLabel="Save and re-mark"
          onCancel={() => setEditingKey(false)}
        />
      </Modal>
    </>
  )
}
