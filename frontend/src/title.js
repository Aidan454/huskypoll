import { useEffect } from 'react'

export const SITE_NAME = 'HuskyPoll'

/** "Polls - CSE 1010 - HuskyPoll"; empty parts are skipped. */
export function formatPageTitle(...parts) {
  return [...parts, SITE_NAME]
    .filter((part) => part != null && String(part).trim())
    .map((part) => String(part).trim())
    .join(' - ')
}

/** Set the browser tab title for the page while it is mounted. */
export function usePageTitle(...parts) {
  const title = formatPageTitle(...parts)
  useEffect(() => {
    document.title = title
  }, [title])
  useEffect(() => () => {
    document.title = SITE_NAME
  }, [])
}
