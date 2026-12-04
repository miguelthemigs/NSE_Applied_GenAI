// US6: a filter counts the whole-survey sub-themes; it never invents new ones.
// With very few comments every percentage jumps, so the page says so.

export const SMALL_GROUP_COMMENTS = 10

/** True for a filtered selection with 1–9 comments (0 has its own empty state). */
export function isSmallGroup(groupComments, hasFilters) {
  return Boolean(hasFilters) && typeof groupComments === 'number' && groupComments > 0 && groupComments < SMALL_GROUP_COMMENTS
}
