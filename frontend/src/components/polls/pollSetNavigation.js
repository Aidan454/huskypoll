// Browsing changes only the selected question; activation is always explicit.
export function pollSetView(polls, from, questionId) {
  const all = [...polls].sort((a, b) => a.position - b.position)
  const first = all.findIndex((p, i) => p.status !== 'closed' || all.slice(i + 1).some((q) => q.status === 'draft'))
  const set = from !== null && Number.isFinite(Number(from))
    ? all.filter((p) => p.position >= Number(from)) : first === -1 ? all : all.slice(first)
  const current = set.find((p) => p.status === 'open')
  const shown = set.find((p) => String(p.id) === questionId) ?? current ?? [...set].reverse().find((p) => p.status === 'closed') ?? set[0]
  return { set, current, shown, index: set.indexOf(shown) }
}

export async function openSetQuestion(api, selected, polls) {
  for (const other of polls.filter((p) => p.status === 'open' && p.id !== selected.id)) {
    await api.post(`/polls/${other.id}/close`)
  }
  return api.post(`/polls/${selected.id}/${selected.status === 'draft' ? 'open' : 'reopen'}`)
}
