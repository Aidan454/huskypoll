import { useInstructorMode } from '../../components/instructor/modeContext.js'
import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router'
import { api } from '../../api.js'
import OpenFromBank from '../../components/polls/OpenFromBank.jsx'
import QuickPoll from '../../components/polls/QuickPoll.jsx'
import LecturePollGroups from '../../components/polls/LecturePollGroups.jsx'
import ActivePolls from '../../components/polls/ActivePolls.jsx'
import { ErrorBox, Loading, Modal, SortSelect } from '../../components/ui.jsx'
import { snippet } from '../../format.js'
import { useAction, useApi, useSortOrder } from '../../hooks.js'
import { connectCourse } from '../../live.js'



export default function InstructorPolls({ course }) {
  const { lecture } = useInstructorMode()
  const navigate = useNavigate()
  const polls = useApi(`/courses/${course.id}/polls`)
  const sessions = useApi(`/courses/${course.id}/sessions`)
  const [modal, setModal] = useState(null) // 'bank' | 'quick'
  const [order, setOrder] = useSortOrder('polls')
  const [savedNotice, setSavedNotice] = useState('')
  const [savingPollId, setSavingPollId] = useState(null)
  const { reload: reloadPolls } = polls
  const { reload: reloadSessions } = sessions

  useEffect(
    () =>
      connectCourse(course.id, (msg) => {
        if (msg.type === 'poll_opened' || msg.type === 'poll_closed') {
          reloadPolls()
          reloadSessions()
        }
        if (msg.type === 'poll_extended') reloadPolls()
      }),
    [course.id, reloadPolls, reloadSessions],
  )

  const [closePoll, , closeError] = useAction(async (poll) => {
    await api.post(`/polls/${poll.id}/close`)
    reloadPolls()
  })
  const [reopenPoll, , reopenError] = useAction(async (poll) => {
    await api.post(`/polls/${poll.id}/reopen`)
    navigate(`/polls/${poll.id}`)
  })
  const [extendPoll, extending, extendError] = useAction(async (pollId, seconds) => {
    await api.post(`/polls/${pollId}/extend`, { seconds })
    reloadPolls()
  })
  const [saveToBank, , saveToBankError] = useAction(async (poll) => {
    setSavingPollId(poll.id)
    try {
      await api.post(`/polls/${poll.id}/save-to-bank`, {})
      setSavedNotice(`Saved "${snippet(poll.question.body_md, 60)}" to your question bank.`)
      reloadPolls()
    } finally {
      setSavingPollId(null)
    }
  })

  function opened(list) {
    setModal(null)
    navigate(list.length === 1 ? `/polls/${list[0].id}` : `/courses/${course.id}/live?session=${list[0].session_id}&from=${list[0].position}`)
  }

  if (polls.error || sessions.error) return <ErrorBox error={polls.error || sessions.error} />
  if (!polls.data || !sessions.data) return <Loading />

  // a lecture with queued questions is a poll in progress: link to its step-through screen
  const running = [...new Set(polls.data.filter((p) => p.status === 'draft').map((p) => p.session_id))]
  const live = polls.data.filter((p) => p.status === 'open' && !running.includes(p.session_id))
  const bySession = new Map(sessions.data.map((s) => [s.id, { session: s, polls: [] }]))
  for (const p of polls.data) bySession.get(p.session_id)?.polls.push(p)
  // sessions arrive newest lecture first; "oldest" flips both the lectures and the polls inside each
  const groups = [...bySession.values()].filter((g) => g.polls.length)
  if (order === 'oldest') groups.reverse()

  return (
    <>
      <div className="card">
        <div className="card-head">
          <h2>Start a poll</h2>
          <div className="row">
            <button type="button" className="btn btn-primary" onClick={() => setModal('bank')} disabled={Boolean(course.archived_at)}>
              Open from question bank
            </button>
            <button type="button" className="btn" onClick={() => setModal('quick')} disabled={Boolean(course.archived_at)}>
              Quick poll
            </button>
          </div>
        </div>
        {course.archived_at && <p className="small muted">This course is archived. Unarchive it in Settings to run polls.</p>}
        <ActivePolls course={course} polls={polls.data} running={running} live={live} closePoll={closePoll} extendPoll={extendPoll} extending={extending} />

        <ErrorBox error={closeError || reopenError || extendError} />

      </div>

      <div className="card-head">
        <h2>All polls</h2>
        {groups.length > 0 && <SortSelect value={order} onChange={setOrder} />}
      </div>
      {savedNotice && !lecture && (
        <div className="alert alert-success" role="status">
          {savedNotice} <Link to="/banks">View question bank</Link>
        </div>
      )}
      <ErrorBox error={saveToBankError} />
      {groups.length === 0 && <div className="card empty">No polls yet.</div>}
      <LecturePollGroups groups={groups} course={course} reopenPoll={reopenPoll} saveToBank={saveToBank}
        savingPollId={savingPollId} order={order} allowManagement={!lecture} />

      <Modal open={modal === 'bank'} onClose={() => setModal(null)} title="Open a poll" wide>
        <OpenFromBank course={course} sessions={sessions.data} onOpened={opened} onCancel={() => setModal(null)} />
      </Modal>
      <Modal open={modal === 'quick'} onClose={() => setModal(null)} title="Quick poll" wide>
        <QuickPoll course={course} sessions={sessions.data} onOpened={opened} onCancel={() => setModal(null)} />
      </Modal>
    </>
  )
}
