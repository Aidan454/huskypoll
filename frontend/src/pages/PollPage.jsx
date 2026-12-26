// One poll. Instructors get the classroom view (code, QR, live results, close);
// students get the answer form, or their mark once it's closed.
import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router'
import { PollFrame, InstructorPoll, PollBackLink } from '../components/polls/InstructorPollDisplay.jsx'
import { AnswerForm, AnswerKey, Mark, PollCountdown, QuestionBody } from '../components/PollParts.jsx'
import { ErrorBox, Loading, StatusBadge } from '../components/ui.jsx'
import { answerText } from '../format.js'
import { useApi } from '../hooks.js'
import { connectCourse } from '../live.js'
import { courseTextSizeProps } from '../textSize.js'
import { usePageTitle } from '../title.js'

function StudentPoll({ poll, reloadPoll }) {
  const q = poll.question
  const [results, setResults] = useState(null)
  const [expired, setExpired] = useState(false)

  // The instructor may close, reopen, extend or share this poll while the student is here.
  useEffect(
    () =>
      connectCourse(poll.course_id, (msg) => {
        if (msg.type === 'poll_extended' && msg.poll_id === poll.id) {
          setExpired(false)
          reloadPoll()
        }
        if (msg.type === 'poll_closed' && msg.poll_id === poll.id) {
          if (msg.reason === 'timeout') setExpired(true)
          reloadPoll()
        }
        if (msg.type === 'poll_opened' && msg.poll.id === poll.id) reloadPoll()
        if (msg.type === 'results' && msg.results.poll_id === poll.id) setResults(msg.results)
        if (msg.type === 'results_hidden' && msg.poll_id === poll.id) {
          setResults(null)
          reloadPoll()
        }
      }),
    [poll.course_id, poll.id, reloadPoll],
  )

  if (poll.status === 'open') {
    return (
      <div className="page-narrow" style={{ margin: '0 auto' }}>
        <div className="card-head">
          <StatusBadge status={poll.status} />
          <PollCountdown seconds={poll.seconds_remaining} onExpire={() => setExpired(true)} />
        </div>
        <AnswerForm poll={poll} results={results} expired={expired} />
      </div>
    )
  }
  return (
    <div className="page-narrow" style={{ margin: '0 auto' }}>
      <div className="card-head">
        <StatusBadge status={poll.status} />
        <Mark response={poll.my_response} />
      </div>
      <QuestionBody question={q} />
      {poll.my_response && (
        <p>
          Your answer: <strong>{String(answerText(q, poll.my_response))}</strong>
        </p>
      )}
      <AnswerKey question={q} />
    </div>
  )
}

export default function PollPage() {
  const { pollId } = useParams()
  const poll = useApi(`/polls/${pollId}`)
  const course = useApi(poll.data ? `/courses/${poll.data.course_id}` : null)
  usePageTitle('Poll', course.data ? `${course.data.subject} ${course.data.catalog}` : null)

  if (poll.error) {
    return (
      <PollFrame>
        <ErrorBox error={poll.error} />
      </PollFrame>
    )
  }
  if (!poll.data || !course.data) {
    return (
      <PollFrame>
        <ErrorBox error={course.error} />
        {!course.error && <Loading />}
      </PollFrame>
    )
  }
  const c = course.data
  const staff = ['owner', 'instructor', 'ta'].includes(c.my_role)
  const nav = staff ? (
    <PollBackLink course={c} />
  ) : (
    <nav className="crumbs poll-nav" aria-label="Breadcrumb">
      <Link to="/courses">Courses</Link> / <Link to={`/courses/${c.id}`}>{`${c.subject} ${c.catalog}`}</Link> / Poll
    </nav>
  )
  return (
    <PollFrame nav={nav} textSize={courseTextSizeProps(c)}>
      {staff ? (
        <InstructorPoll receivedAt={poll.receivedAt} poll={poll.data} setPoll={poll.setData} reloadPoll={poll.reload} />
      ) : (
        <StudentPoll poll={poll.data} reloadPoll={poll.reload} />
      )}
    </PollFrame>
  )
}
