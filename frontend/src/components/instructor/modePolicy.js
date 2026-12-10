// Interface preferences never grant account or course permissions.
export function supportsInstructorModes(user) {
  return !user?.is_admin && ['instructor', 'ta'].includes(user?.role)
}

export function effectiveMode(user, preference) {
  return supportsInstructorModes(user) && preference === 'lecture' ? 'lecture' : 'editing'
}

export const MANAGEMENT_TABS = ['roster', 'staff', 'grades', 'activity', 'settings']

export function visibleCourseTabs(tabs, lecture) {
  return lecture ? tabs.filter((tab) => !MANAGEMENT_TABS.includes(tab.to.split('/').at(-1))) : tabs
}
