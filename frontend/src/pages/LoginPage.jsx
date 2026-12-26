import { useLayoutEffect } from 'react'
import { setLoginPage } from '../theme.js'
import { Navigate, useSearchParams } from 'react-router'
import LoginCard2 from '../components/LoginCard/LoginCard.jsx'
import { useAuth } from '../hooks.js'
import { usePageTitle } from '../title.js'

function safeNext(next) {
  return next && next.startsWith('/') && !next.startsWith('//') ? next : '/courses'
}

export default function LoginPage() {
  const { user } = useAuth()
  const [params] = useSearchParams()
  usePageTitle('Log in')
  const next = safeNext(params.get('next'))

  useLayoutEffect(() => {
    setLoginPage(true)
    return () => setLoginPage(false)
  }, [])

  if (user) return <Navigate to={next} replace />

  return (
    <main className="login-wrap">
      <LoginCard2 next={next} />
    </main>
  )
}
