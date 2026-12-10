import { InstructorModeSwitch } from '../instructor/InstructorMode.jsx'
import { useInstructorMode } from '../instructor/modeContext.js'
// Shared by single/quick polls and the multi-question presentation screen.
import { createContext, useContext, useEffect, useState } from 'react'
import { createPortal } from 'react-dom'
import { Link } from 'react-router'
import { api } from '../../api.js'
import PollControls from '../PollControls/PollControls.jsx'
import { AddTimeButton, AnswerKey, PollCountdown, QuestionBody, ResultsView } from '../PollParts.jsx'
import QuestionEditor from '../QuestionEditor.jsx'
import { ErrorBox, Loaded, Modal } from '../ui.jsx'
import { answerText, formatDateTime, pct } from '../../format.js'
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

function ResponsesTable({ poll }) {
  const rows = useApi(`/polls/${poll.id}/responses`)
  return (
    <Loaded state={rows}>
      {(list) =>
        list.length === 0 ? (
          <p className="muted">No answers yet.</p>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Student</th>
                  <th>Answer</th>
                  <th>Mark</th>
                  <th>Time</th>
                </tr>
              </thead>
              <tbody>
                {list.map((r) => (
                  <tr key={r.user.id}>
                    <td>
                      {r.user.display_name} <span className="muted small">{r.user.net_id}</span>{' '}
                      {!r.on_roster && (
                        <span className="badge badge-amber" title="Joined with the code; not counted in grades">
                          Not on roster
                        </span>
                      )}
                    </td>
                    <td>{String(answerText(poll.question, r))}</td>
                    <td>{r.is_correct === null ? <span className="muted">—</span> : r.is_correct ? '✓' : '✗'}</td>
                    <td className="small">{formatDateTime(r.updated_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )
      }
    </Loaded>
  )
}

export function InstructorPoll({ poll, setPoll, reloadPoll, onOpen, externalBusy = false, receivedAt }) {
  const { lecture } = useInstructorMode()
  const sidebarEl = useContext(PollSidebar)
  const results = useApi(`/polls/${poll.id}/results`)
  const { setData: setResults } = results
  const [showResponses, setShowResponses] = useState(false)
  const [editingKey, setEditingKey] = useState(false)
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

  // Live answer count, join code/QR and the timer; PollControls sit at the bottom.
  const sidebar = (
    <>
      <InstructorModeSwitch />
      <div className="poll-sidebar-info">
        <div>
          <div className="stat">{r?.responses ?? '–'}</div>
          <div className="stat-label">Answers</div>
        </div>
        {open && poll.access_code && (
          <div className="poll-sidebar-code">
            <img className="qr" src={api.qrUrl(poll.id)} alt={`QR code for ${poll.join_url}`} />
            <div className="code-big">{poll.access_code}</div>
          </div>
        )}
        {(poll.seconds_remaining !== null || poll.duration_seconds !== null) && (
          <div className="poll-sidebar-timer">
            <PollCountdown seconds={poll.seconds_remaining} receivedAt={receivedAt} />
            {poll.duration_seconds !== null && poll.status !== 'draft' && (
              <AddTimeButton
                onClick={() => addTime(30)}
                busy={addingTime}
                title={poll.status === 'closed' ? 'Reopen with 30 more seconds' : 'Add 30 seconds'}
              />
            )}
          </div>
        )}
      </div>
      <div className="poll-sidebar-controls">
        <PollControls
          showResults={poll.show_results}
          onToggleResults={() => toggleShare()}
          isOpen={open}
          onToggleOpen={() => (open ? close() : reopen())}
          busy={externalBusy || sharing || closing || reopening}
        />
      </div>
    </>
  )

  return (
    <>
      {sidebarEl && createPortal(sidebar, sidebarEl)}
      <div className="present">
        <div>
          <div className="card-head">
            {hasKey && (
              <div className="row">
                <button type="button" className="btn btn-sm" onClick={() => toggleShare()} disabled={externalBusy || sharing}>
                  {poll.show_results ? 'Hide answer' : 'Show answer'}
                </button>
              </div>
            )}
          </div>
          <ErrorBox error={shareError || closeError || reopenError || addTimeError} />
          <QuestionBody question={q} />
          <h3 style={{ marginTop: 8 }}>Results</h3>
          {results.error ? (
            <ErrorBox error={results.error} />
          ) : (
            <ResultsView question={q} results={r} revealCorrect={poll.show_results} />
          )}
          {!open && !lecture && (
            <div style={{ marginTop: 16 }}>
              {notice && <div className="alert alert-success">{notice}</div>}
              {poll.status === 'closed' && poll.show_results && <AnswerKey question={q} />}
              <button type="button" className="btn btn-sm" onClick={() => setEditingKey(true)}>
                Edit answer key / explanation
              </button>
            </div>
          )}
        </div>

        <div>
          <div className="stats">
            <div className="card">
              <div className="stat">{r && hasKey ? `${pct(r.correct, r.responses)}%` : '–'}</div>
              <div className="stat-label">{hasKey ? 'Correct' : 'No answer key'}</div>
            </div>
          </div>
          <p className="small muted" style={{ marginTop: 12 }}>
            {poll.opened_at ? <>Opened {formatDateTime(poll.opened_at)}
              {poll.closed_at && <> · closed {formatDateTime(poll.closed_at)}</>}</> : 'Not started yet'}
          </p>
        </div>
      </div>

      <div className="card poll-individual-answers">
        <div className="card-head">
          <h2>Individual answers</h2>
          <button type="button" className="btn btn-sm" onClick={() => setShowResponses(!showResponses)}>
            {showResponses ? 'Hide' : 'Show'}
          </button>
        </div>
        {showResponses && <ResponsesTable key={`${r?.responses}-${poll.status}`} poll={poll} />}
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
