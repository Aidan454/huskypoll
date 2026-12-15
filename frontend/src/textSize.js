/**
 * Course text size: picked in the course Settings tab, it makes the course's
 * pages bigger for its instructors and TAs (e.g. on a lecture projector).
 * Students always see the normal size (100%).
 */
import { isStaff } from './format.js'

export const TEXT_SIZES = [100, 125, 150, 200]
export const DEFAULT_TEXT_SIZE = 100

/**
 * Props for the element that wraps a course page. Staff get the course's size
 * as `data-text-size` (index.css zooms the element); students, and courses at
 * 100%, get nothing.
 */
export function courseTextSizeProps(course) {
  if (!course || !isStaff(course)) return {}
  const size = Number(course.text_size)
  return TEXT_SIZES.includes(size) && size !== DEFAULT_TEXT_SIZE ? { 'data-text-size': String(size) } : {}
}
