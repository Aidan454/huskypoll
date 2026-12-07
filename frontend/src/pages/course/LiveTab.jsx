// Multi-question presentation: reuse the exact frame and controls of a quick poll.
import { useEffect, useState } from 'react'
import { Link, useOutletContext, useSearchParams } from 'react-router'
import { api } from '../../api.js'
import { pollSetView, openSetQuestion } from '../../components/polls/pollSetNavigation.js'
import { InstructorPoll, PollFrame } from '../../components/polls/InstructorPollDisplay.jsx'
import { ErrorBox, Loading } from '../../components/ui.jsx'
import { snippet } from '../../format.js'
import { useAction, useApi } from '../../hooks.js'
import { connectCourse } from '../../live.js'
import { courseTextSizeProps } from '../../textSize.js'

export default function LiveTab() {
  const { course } = useOutletContext()
  const [params, setParams] = useSearchParams()
  const sessionId = params.get('session')
  const staff = ['owner', 'instructor', 'ta'].includes(course.my_role)
  const polls = useApi(sessionId && staff ? `/courses/${course.id}/polls?session_id=${sessionId}` : null)
  const { reload, setData } = polls
  const [starting, setStarting] = useState(false)

  useEffect(() => connectCourse(course.id, (msg) => {
    if (['poll_opened', 'poll_closed', 'poll_extended', 'results', 'results_hidden'].includes(msg.type)) reload()
  }), [course.id, reload])

  const [remove, removing, removeError] = useAction(async (poll) => {
    await api.delete(`/polls/${poll.id}`)
    const next = new URLSearchParams(params)
    next.delete('question')
    setParams(next, { replace: true })
    reload()
  })

  const nav = <nav className="crumbs poll-nav" aria-label="Breadcrumb">
    <Link to="/courses">Courses</Link> / <Link to={`/courses/${course.id}`}>{course.subject} {course.catalog}</Link> / Poll
  </nav>
  if (!staff) return <PollFrame nav={nav} textSize={courseTextSizeProps(course)}><ErrorBox error={new Error('Only course instructors can present this poll.')} /></PollFrame>
  if (!sessionId) return <PollFrame nav={nav} textSize={courseTextSizeProps(course)}><p>Choose a poll from the <Link to={`/courses/${course.id}`}>Polls tab</Link>.</p></PollFrame>
  if (polls.error) return <PollFrame nav={nav} textSize={courseTextSizeProps(course)}><ErrorBox error={polls.error} /></PollFrame>
  if (!polls.data) return <PollFrame nav={nav} textSize={courseTextSizeProps(course)}><Loading /></PollFrame>

  const { set, current, shown, index } = pollSetView(polls.data, params.get('from'), params.get('question'))

  function select(poll) {
    const next = new URLSearchParams(params)
    // Keep the set boundary stable even after every question is closed.
    if (set[0]) next.set('from', String(set[0].position))
    next.set('question', String(poll.id))
    setParams(next, { replace: true })
  }

  async function openSelected() {
    setStarting(true)
    try {
      return await openSetQuestion(api, shown, set)
    } finally {
      setStarting(false)
      reload()
    }
  }

  return <PollFrame nav={nav} textSize={courseTextSizeProps(course)}>
    <ErrorBox error={removeError} />
    {!shown ? <div className="card empty">No questions remain in this poll. <Link to={`/courses/${course.id}`}>Back to all polls</Link></div> : <>
      <nav className="card poll-set-navigation" aria-label="Poll questions">
        <button type="button" className="btn" aria-label="Previous question" disabled={index <= 0 || starting || removing} onClick={() => select(set[index - 1])}>← Previous</button>
        <label className="grow">Question {index + 1} of {set.length}
          <select value={shown.id} disabled={starting || removing} onChange={(e) => select(set.find((p) => String(p.id) === e.target.value))}>
            {set.map((p, i) => <option key={p.id} value={p.id}>{i + 1}. {snippet(p.question.body_md, 70) || 'Image question'} — {p.status}</option>)}
          </select>
        </label>
        <button type="button" className="btn" aria-label="Next question" disabled={index >= set.length - 1 || starting || removing} onClick={() => select(set[index + 1])}>Next →</button>
      </nav>
      <div className="poll-set-hint small muted" role="status">
        {shown.status === 'draft' && <span>This question has not started. Use “Open poll” to start it. </span>}
        {current && current.id !== shown.id && <span>Question {set.indexOf(current) + 1} is still accepting answers. Opening this question closes it and keeps its answers. <button type="button" className="linkbtn" disabled={starting} onClick={() => select(current)}>Return to live question</button></span>}
        {!current && set.every((p) => p.status === 'closed') && <span>All {set.length} questions are closed. Use the arrows to review their results.</span>}
        {shown.status === 'draft' && <button type="button" className="linkbtn" disabled={starting || removing} onClick={() => remove(shown)}>Remove this queued question</button>}
      </div>
      <InstructorPoll key={shown.id} poll={shown} reloadPoll={reload} externalBusy={starting || removing} receivedAt={shown.countdownReceivedAt ?? polls.receivedAt}
        setPoll={(updated) => setData((list) => list.map((p) => p.id === updated.id ? { ...updated, countdownReceivedAt: performance.now() } : p))} onOpen={openSelected} />
    </>}
  </PollFrame>
}
