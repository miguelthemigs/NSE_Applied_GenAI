import { test, expect, noHorizontalScroll } from './fixtures/api.js'
import { statusFixture } from './fixtures/stepper.js'

// US6: the same data and filters always give the same sub-themes, also for a
// small group. A filter counts the whole-survey sub-themes; it never asks the
// AI for new ones.

const THEME = 'Professional Practice'
const GROUP = '?jaar=2025&opleiding=B%20Pedagogiek'
const BASIS = { generated_at: '2026-11-27T10:00:00+00:00', comments: 65 }
const counts = (positive, negative, neutral, comments) => ({ positive, negative, neutral, unrated: 0, comments })

const row = (subtheme, mentions, percentage, sentiment) => ({
  subtheme, mentions, quote_count: mentions, percentage, doc_percentage: percentage,
  ...(sentiment ? { sentiment } : {}),
})

function themeInsight(filtered) {
  return {
    status: 'success', theme: THEME, query: THEME, frequency: filtered ? 27 : 7,
    vector_relevant_count: filtered ? 6 : 65,
    summary: 'Whole-survey summary.', positive_comments: [], critical_comments: [], student_suggestions: [],
    quotes: ['whole-survey comment'],
    filters_applied: {},
    subthemes: ['Internships', 'Guest speakers', 'Assignments'],
    subtheme_mentions: filtered
      ? [row('Internships', 2, 67, counts(2, 0, 0, 2)), row('Guest speakers', 0, 0, counts(0, 0, 0, 0)), row('Assignments', 1, 33)]
      : [row('Internships', 25, 52, counts(24, 1, 0, 25)), row('Guest speakers', 18, 38, counts(8, 10, 0, 18)), row('Assignments', 5, 10)],
    subthemes_fixed: true,
    subtheme_basis: BASIS,
    group_comments: filtered ? 6 : 65,
  }
}

const tone = (id, document, positive, negative) => ({
  evidence_id: id, document, positive, negative, neutral: !positive && !negative, rated: true,
})

const FILTERED_SUB = {
  status: 'success', theme: THEME, query: 'Internships', is_subtheme: true, subtheme_scope: 'filtered',
  summary: null, positive_comments: [], critical_comments: [], student_suggestions: [],
  subthemes: [], subtheme_mentions: [],
  quotes: ['Mijn stage was heel leerzaam.', 'Fijne stagebegeleider.'],
  quote_sentiments: [
    tone('E0001', 'Mijn stage was heel leerzaam.', true, false),
    tone('E0004', 'Fijne stagebegeleider.', true, false),
  ],
  sentiment_counts: counts(2, 0, 0, 2),
  group_comments: 2, subthemes_fixed: true, subtheme_basis: BASIS,
  filters_applied: { academic_year: '2025', programme: 'B Pedagogiek' },
}

const ROUTES = {
  '/api/pipeline/status': statusFixture('all-done'),
  '/api/filter-options': {
    status: 'success',
    options: { academic_years: ['2025'], locations: [], programmes: ['B Pedagogiek'], study_modes: ['voltijd'], cohorts: [], sectors: [], languages: [] },
  },
  '/api/themes-overview': (_route, request) => {
    const filtered = new URL(request.url()).searchParams.has('programme')
    return {
      status: 'success', filters_applied: {}, total_filtered_documents: filtered ? 22 : 900,
      themes: { [THEME]: themeInsight(filtered) },
    }
  },
  // The AI summary for a filtered theme takes minutes on a laptop: never answer,
  // so the page must show the counted sub-themes without it.
  'POST /api/theme-summary': async (route, request) => {
    const body = request.postDataJSON()
    if (body.query !== body.theme) return body.filters ? FILTERED_SUB : { status: 'not_cached' }
    if (!body.filters) return themeInsight(false)
    await new Promise(() => {})
  },
}

// Two groups for a filter change on the theme page: Pedagogiek's summary is
// ready, HBO-ICT's is still being written.
const SMALL = {
  ...themeInsight(true),
  vector_relevant_count: 3, group_comments: 3,
  subtheme_mentions: [row('Internships', 1, 33), row('Guest speakers', 1, 33), row('Assignments', 1, 33)],
}
const TWO_GROUPS = {
  ...ROUTES,
  '/api/filter-options': {
    status: 'success',
    options: { academic_years: ['2025'], locations: [], programmes: ['B Pedagogiek', 'B HBO-ICT'], study_modes: ['voltijd'], cohorts: [], sectors: [], languages: [] },
  },
  '/api/themes-overview': (_route, request) => {
    const programme = new URL(request.url()).searchParams.get('programme')
    const insight = programme === 'B HBO-ICT' ? SMALL : themeInsight(Boolean(programme))
    return { status: 'success', filters_applied: {}, total_filtered_documents: 22, themes: { [THEME]: insight } }
  },
  'POST /api/theme-summary': async (_route, request) => {
    const body = request.postDataJSON()
    if (body.filters?.programme === 'B Pedagogiek') return { ...themeInsight(true), summary: 'Pedagogiek summary.' }
    if (!body.filters) return themeInsight(false)
    await new Promise(() => {})
  },
}

const subthemeList = (page) => page.getByRole('heading', { name: 'Belangrijkste subthema\'s' }).locator('xpath=../..')

test.describe('US6: same filters, same sub-themes', () => {
  test('the overview keeps the whole-survey sub-themes under a filter', async ({ page, mockApi }) => {
    await mockApi(ROUTES)
    await page.goto('/' + GROUP)
    await expect(page.getByRole('link', { name: /Internships/ })).toBeVisible()
    await expect(page.getByText('Nog geen subthema\'s voor deze filters')).toHaveCount(0)
  })

  test('a small group shows the counted sub-themes, where they come from and a warning, without waiting for the AI', async ({ page, mockApi }) => {
    await mockApi(ROUTES)
    await page.goto('/thema/link_practice' + GROUP)

    const list = subthemeList(page)
    await expect(list.getByRole('button', { name: /Internships/ })).toContainText('2 reacties')
    await expect(list.getByRole('button', { name: /Guest speakers/ })).toContainText('0 reacties')
    await expect(list.getByRole('button', { name: /Assignments/ })).toContainText('1 reacties')
    await expect(list).toContainText('Dezelfde subthema\'s bij elk filter')
    await expect(list).toContainText('uit alle 65 reacties')
    await expect(page.getByRole('status').filter({ hasText: 'Kleine groep' })).toContainText('6 reacties')
    // Comment count of the selection, not 0 while the AI summary is still being written.
    await expect(page.getByTestId('stat-comments')).toHaveText('6')
    await noHorizontalScroll(page)
  })

  test('the whole survey shows no small-group warning', async ({ page, mockApi }) => {
    await mockApi(ROUTES)
    await page.goto('/thema/link_practice')
    await expect(subthemeList(page).getByRole('button', { name: /Internships/ })).toContainText('25 reacties')
    await expect(page.getByText('Kleine groep')).toHaveCount(0)
  })

  test('a filtered sub-theme shows only the selection, and says the AI summary is about all students', async ({ page, mockApi }) => {
    await mockApi(ROUTES)
    await page.goto('/thema/link_practice/subtheme/Internships' + GROUP)

    await expect(page.getByText('Alleen jouw selectie')).toBeVisible()
    await expect(page.getByRole('button', { name: 'Alle (2)' })).toHaveAttribute('aria-pressed', 'true')
    await expect(page.locator('#subtheme-comments blockquote')).toHaveCount(2)
    await expect(page.getByText('Top 3 positieve punten')).toHaveCount(0)
    await expect(page.getByRole('status').filter({ hasText: 'Kleine groep' })).toContainText('2 reacties')
  })

  test('changing the filter on the theme page shows the new group straight away, not the old one', async ({ page, mockApi }) => {
    await mockApi(TWO_GROUPS)
    await page.goto('/thema/link_practice?opleiding=B%20Pedagogiek')
    const list = subthemeList(page)
    await expect(list.getByRole('button', { name: /Internships/ })).toContainText('2 reacties')

    await page.getByRole('button', { name: /Opleiding/ }).click()
    await page.getByRole('button', { name: 'B HBO-ICT' }).click()

    await expect(list.getByRole('button', { name: /Internships/ })).toContainText('1 reacties')
    await expect(page.getByRole('status').filter({ hasText: 'Kleine groep' })).toContainText('3 reacties')
    await expect(page.getByTestId('stat-comments')).toHaveText('3')
  })

  test('a selection whose comments belong to no sub-theme says so, without sending you to step 4', async ({ page, mockApi }) => {
    const zero = { ...themeInsight(true), subtheme_mentions: [row('Internships', 0, 0), row('Guest speakers', 0, 0), row('Assignments', 0, 0)] }
    await mockApi({
      ...ROUTES,
      '/api/themes-overview': { status: 'success', filters_applied: {}, total_filtered_documents: 4, themes: { [THEME]: zero } },
    })
    await page.goto('/' + GROUP)
    await expect(page.getByText('Geen gekoppelde reacties in deze selectie')).toBeVisible()
    await expect(page.getByText('Nog geen subthema\'s voor deze filters')).toHaveCount(0)
    await expect(page.getByText(/stap 4/)).toHaveCount(0)
  })

  test('opening the same filters twice gives the same rows', async ({ page, mockApi }) => {
    await mockApi(ROUTES)
    await page.goto('/thema/link_practice' + GROUP)
    await expect(subthemeList(page).getByRole('button', { name: /Internships/ })).toBeVisible()
    const first = await subthemeList(page).innerText()
    await page.reload()
    await expect(subthemeList(page).getByRole('button', { name: /Internships/ })).toBeVisible()
    expect(await subthemeList(page).innerText()).toBe(first)
  })
})
