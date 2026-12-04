// A server-relative duration, anchored when received, avoids comparing server/client clocks.
export function remainingSeconds(seconds, receivedAt, now = performance.now()) {
  if (seconds === null || seconds === undefined) return null
  return Math.max(0, seconds - Math.floor(Math.max(0, now - receivedAt) / 1000))
}
