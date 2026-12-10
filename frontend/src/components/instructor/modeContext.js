import { createContext, useContext } from 'react'
export const InstructorModeContext = createContext({ mode: 'editing', lecture: false, enabled: false, switchMode: () => {} })
export function useInstructorMode() {
  return useContext(InstructorModeContext)
}
