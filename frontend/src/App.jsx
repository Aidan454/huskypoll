import { InstructorModeProvider, EditingOnly } from './components/instructor/InstructorMode.jsx'
import { createBrowserRouter, Link, Navigate, Outlet, RouterProvider, useOutletContext } from 'react-router'
import { AuthProvider, RequireLogin } from './components/AuthProvider.jsx'
import Layout from './components/Layout.jsx'
import { BASE_PATH } from './config.js'
import { isStaff } from './format.js'
import BankPage from './pages/BankPage.jsx'
import BanksPage from './pages/BanksPage.jsx'
import ActivityTab from './pages/course/ActivityTab.jsx'
import CourseHome from './pages/course/CourseHome.jsx'
import CourseLayout from './pages/course/CourseLayout.jsx'
import GradesTab from './pages/course/GradesTab.jsx'
import LecturesTab from './pages/course/LecturesTab.jsx'
import LiveTab from './pages/course/LiveTab.jsx'
import LectureQA from './pages/course/LectureQA.jsx'
import RosterTab from './pages/course/RosterTab.jsx'
import SettingsTab from './pages/course/SettingsTab.jsx'
import StaffTab from './pages/course/StaffTab.jsx'
import StudentHistory from './pages/course/StudentHistory.jsx'
import CoursesPage from './pages/CoursesPage.jsx'
import JoinPage from './pages/JoinPage.jsx'
import LoginPage from './pages/LoginPage.jsx'
import PollPage from './pages/PollPage.jsx'
import { usePageTitle } from './title.js'
import UsersPage from './pages/UsersPage.jsx'

function NotFound() {
  usePageTitle('Page not found')
  return (
    <main className="page">
      <h1>Page not found</h1>
      <Link to="/courses">Go to your courses</Link>
    </main>
  )
}

function Root() {
  return (
    <AuthProvider>
      <InstructorModeProvider><Outlet /></InstructorModeProvider>
    </AuthProvider>
  )
}

/** Old /qa link: staff still land on Lectures, students on their Polls page. */
function LegacyQaRedirect() {
  const { course } = useOutletContext()
  return <Navigate to={isStaff(course) ? '../lectures' : '../'} replace />
}

/** Students do not have a Lectures tab or lecture list. */
function LecturesRoute() {
  const { course } = useOutletContext()
  return isStaff(course) ? <LecturesTab /> : <Navigate to={`/courses/${course.id}`} replace />
}

const router = createBrowserRouter(
  [
    {
      element: <Root />,
      children: [
        { path: '/login', element: <LoginPage /> },
        {
          element: (
            <RequireLogin>
              <Layout />
            </RequireLogin>
          ),
          children: [
            { path: '/', element: <Navigate to="/courses" replace /> },
            { path: '/courses', element: <CoursesPage /> },
            {
              path: '/courses/:courseId',
              element: <CourseLayout />,
              children: [
                { index: true, element: <CourseHome /> },
                { path: 'history', element: <StudentHistory /> },
                { path: 'qa', element: <LegacyQaRedirect /> },
                { path: 'lectures/:sessionId/qa', element: <LectureQA /> },
                { path: 'live', element: <LiveTab />, handle: { hideHeader: true } },
                { path: 'lectures', element: <LecturesRoute /> },
                { path: 'roster', element: <RosterTab /> },
                { path: 'staff', element: <StaffTab /> },
                { path: 'grades', element: <GradesTab /> },
                { path: 'activity', element: <ActivityTab /> },
                { path: 'settings', element: <SettingsTab /> },
              ],
            },
            { path: '/polls/:pollId', element: <PollPage />, handle: { hideHeader: true } },
            { path: '/join', element: <JoinPage /> },
            { path: '/join/:code', element: <JoinPage /> },
            { path: '/banks', element: <EditingOnly><BanksPage /></EditingOnly> },
            { path: '/banks/:bankId', element: <EditingOnly><BankPage /></EditingOnly> },
            { path: '/admin/users', element: <UsersPage /> },
            { path: '*', element: <NotFound /> },
          ],
        },
      ],
    },
  ],
  { basename: BASE_PATH || undefined },
)

export default function App() {
  return <RouterProvider router={router} />
}
