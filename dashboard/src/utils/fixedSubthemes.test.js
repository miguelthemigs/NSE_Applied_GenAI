import { describe, expect, it } from 'vitest'
import { SMALL_GROUP_COMMENTS, isSmallGroup } from './fixedSubthemes'
import { buildRealTheme } from '../constants/realThemes'

// US6: the same data and filters always give the same sub-themes.

describe('isSmallGroup', () => {
  it('flags a filtered selection with fewer than 10 comments', () => {
    expect(SMALL_GROUP_COMMENTS).toBe(10)
    expect(isSmallGroup(9, true)).toBe(true)
    expect(isSmallGroup(1, true)).toBe(true)
  })

  it('does not flag 10 or more, no filters, nothing, or an empty selection', () => {
    expect(isSmallGroup(10, true)).toBe(false)
    expect(isSmallGroup(6, false)).toBe(false)
    expect(isSmallGroup(null, true)).toBe(false)
    expect(isSmallGroup(undefined, true)).toBe(false)
    // 0 comments already has its own empty state.
    expect(isSmallGroup(0, true)).toBe(false)
  })
})

describe('buildRealTheme with fixed sub-themes', () => {
  const rows = [
    { subtheme: 'Internships', mentions: 2, percentage: 67 },
    { subtheme: 'Guest speakers', mentions: 1, percentage: 33 },
  ]
  const insight = {
    frequency: 7,
    vector_relevant_count: 6,
    summary: 'Whole survey summary.',
    quotes: ['a whole-survey comment'],
    subthemes: ['Internships', 'Guest speakers'],
    subtheme_mentions: rows,
    subthemes_fixed: true,
    subtheme_basis: { generated_at: '2026-11-27T10:00:00+00:00', comments: 65 },
    group_comments: 6,
    filters_applied: {},
  }

  it('keeps the counted sub-theme rows when the summary is for another filter', () => {
    const theme = buildRealTheme('Professional Practice', insight, { includeInsightDetails: false })
    expect(theme.subthemes).toEqual(['Internships', 'Guest speakers'])
    expect(theme.subtheme_mentions).toEqual(rows)
    expect(theme.subtheme_basis).toEqual({ generated_at: '2026-11-27T10:00:00+00:00', comments: 65 })
    expect(theme.group_comments).toBe(6)
    // The AI text describes all students, so it still stays hidden.
    expect(theme.aiSummary).toBe('')
    expect(theme.quotes).toEqual([])
  })

  it('still hides sub-themes that were not counted for this selection', () => {
    const theme = buildRealTheme('Professional Practice', { ...insight, subthemes_fixed: false }, { includeInsightDetails: false })
    expect(theme.subthemes).toEqual([])
    expect(theme.subtheme_mentions).toEqual([])
  })
})
