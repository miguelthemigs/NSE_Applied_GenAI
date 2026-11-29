import { test, expect, noHorizontalScroll } from './fixtures/api.js'
import { statusFixture } from './fixtures/stepper.js'

// US3: the QA officer sees the positive / negative / neutral split inside each
// sub-theme and can open the exact comments behind each colour.

const THEME = 'Professional Practice'
const counts = (positive, negative, neutral, comments) => ({ positive, negative, neutral, unrated: 0, comments })

const MAIN = {
  status: 'success',
  theme: THEME,
  query: THEME,
  summary: 'Students value their internships but feel left alone by school.',
  positive_comments: [],
  critical_comments: [],
  student_suggestions: [],
  subthemes: ['Internship support', 'Workload', 'Guidance'],
  subtheme_mentions: [
    { subtheme: 'Internship support', mentions: 6, percentage: 55, sentiment: counts(3, 3, 1, 6) },
    // The keyword count (4) differs from the 3 labelled comments: the row shows 3.
    { subtheme: 'Workload', mentions: 4, percentage: 27, sentiment: counts(0, 3, 0, 3) },
    // Cached before US3: no counts, so no bar.
    { subtheme: 'Guidance', mentions: 2, percentage: 18 },
  ],
  quotes: ['q1', 'q2'],
}

const row = (id, document, positive, negative) => ({
  evidence_id: id, document, positive, negative, neutral: !positive && !negative, rated: true,
})

const SUBS = {
  'Internship support': {
    status: 'success', theme: THEME, query: 'Internship support', is_subtheme: true,
    summary: 'Mixed.', positive_comments: [], critical_comments: [], student_suggestions: [],
    subthemes: [], subtheme_mentions: [],
    quotes: [],
    sentiment_counts: counts(3, 3, 1, 6),
    quote_sentiments: [
      row('E0001', 'My supervisor at the company helped me every week.', true, false),
      row('E0002', 'Great internship, I learned a lot.', true, false),
      row('E0003', 'Nice company, but school never checked in on me.', true, true),
      row('E0004', 'Finding an internship was impossible.', false, true),
      row('E0005', 'Nobody from school answered my emails during the internship.', false, true),
      row('E0006', 'The internship lasts 20 weeks.', false, false),
    ],
  },
  Workload: {
    status: 'success', theme: THEME, query: 'Workload', is_subtheme: true,
    summary: 'Too much.', positive_comments: [], critical_comments: [], student_suggestions: [],
    subthemes: [], subtheme_mentions: [], quotes: [],
    sentiment_counts: counts(0, 3, 0, 3),
    quote_sentiments: [
      row('E0007', 'Too many reports next to a full-time internship.', false, true),
      row('E0008', 'Deadlines all in the same week.', false, true),
      row('E0009', 'I worked every weekend.', false, true),
    ],
  },
  Guidance: {
    status: 'success', theme: THEME, query: 'Guidance', is_subtheme: true,
    summary: 'Old cache.', positive_comments: [], critical_comments: [], student_suggestions: [],
    subthemes: [], subtheme_mentions: [], quotes: ['Old comment one.', 'Old comment two.'],
  },
}

const ROUTES = {
  '/api/pipeline/status': statusFixture('all-done'),
  '/api/filter-options': {
    status: 'success',
    options: { academic_years: ['2026'], locations: [], programmes: ['B HBO-ICT'], study_modes: ['voltijd'], cohorts: [], sectors: [], languages: ['English'] },
  },
  'POST /api/theme-summary': (_route, request) => {
    const body = request.postDataJSON()
    return body.query === body.theme ? MAIN : SUBS[body.query] ?? { status: 'not_cached' }
  },
}

const subthemeUrl = (name) => `/thema/link_practice/subtheme/${encodeURIComponent(name)}`
const comments = (page) => page.locator('#subtheme-comments blockquote')

test.describe('US3: sentiment split per sub-theme', () => {
  test('each sub-theme row shows its split; an old row without counts shows none', async ({ page, mockApi }) => {
    await mockApi(ROUTES)
    await page.goto('/thema/link_practice')

    const support = page.getByRole('button', { name: /Internship support/ })
    await expect(support).toContainText('3 positief')
    await expect(support).toContainText('3 negatief')
    await expect(support).toContainText('1 neutraal')
    await expect(page.getByRole('img', { name: 'Toon: 3 positief, 3 negatief, 1 neutraal' })).toBeVisible()
    await expect(page.getByRole('button', { name: /Workload/ })).toContainText('3 negatief')
    await expect(page.getByRole('button', { name: /Workload/ })).toContainText('3 reacties')
    await expect(page.getByTestId('sentiment-compact')).toHaveCount(2)
    await expect(page.getByRole('button', { name: /Guidance/ }).getByTestId('sentiment-compact')).toHaveCount(0)
    await noHorizontalScroll(page)
  })

  test('clicking a tone shows only those comments; a mixed comment is in both', async ({ page, mockApi }) => {
    await mockApi(ROUTES)
    await page.goto(subthemeUrl('Internship support'))

    await expect(page.getByRole('heading', { name: 'Toon van de reacties' })).toBeVisible()
    await expect(page.getByText('7 meningen in 6 reacties')).toBeVisible()
    await expect(page.getByRole('button', { name: 'Alle (6)' })).toHaveAttribute('aria-pressed', 'true')
    await expect(comments(page)).toHaveCount(6)

    await page.getByRole('button', { name: /3 negatief · 43%/ }).click()
    await expect(page.getByRole('button', { name: /3 negatief/ })).toHaveAttribute('aria-pressed', 'true')
    await expect(comments(page)).toHaveCount(3)
    await expect(page.locator('#subtheme-comments')).toContainText('Nice company, but school never checked in on me.')
    await expect(page.locator('#subtheme-comments')).not.toContainText('Great internship')
    await expect(page.locator('#subtheme-comments [data-sentiment="mixed"]')).toHaveText('Positief en negatief')
    await expect(page.getByText('3 reacties bij dit subthema')).toBeVisible()

    await page.getByRole('button', { name: /3 positief · 43%/ }).click()
    await expect(comments(page)).toHaveCount(3)
    await expect(page.locator('#subtheme-comments')).toContainText('Nice company, but school never checked in on me.')

    // Clicking the active tone again goes back to all comments.
    await page.getByRole('button', { name: /3 positief · 43%/ }).click()
    await expect(comments(page)).toHaveCount(6)
    await noHorizontalScroll(page)
  })

  test('switching sub-theme starts again at all comments', async ({ page, mockApi }) => {
    await mockApi(ROUTES)
    await page.goto(subthemeUrl('Internship support'))
    await page.getByRole('button', { name: /1 neutraal/ }).click()
    await expect(comments(page)).toHaveCount(1)

    await page.goto(subthemeUrl('Workload'))
    await expect(page.getByRole('button', { name: 'Alle (3)' })).toHaveAttribute('aria-pressed', 'true')
    await expect(comments(page)).toHaveCount(3)
  })

  test('a sub-theme cached before US3 still shows its comments, without a tone panel', async ({ page, mockApi }) => {
    await mockApi(ROUTES)
    await page.goto(subthemeUrl('Guidance'))
    await expect(page.getByText('Old comment one.')).toBeVisible()
    await expect(page.getByRole('heading', { name: 'Toon van de reacties' })).toHaveCount(0)
    await expect(page.locator('[data-sentiment]')).toHaveCount(0)
  })
})
