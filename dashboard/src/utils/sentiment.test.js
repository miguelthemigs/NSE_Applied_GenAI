import { filterBySentiment, sentimentKind, sentimentSplit } from './sentiment'

describe('sentimentSplit', () => {
  it('counts opinions (a mixed comment is one of each), percentages add up to 100', () => {
    const split = sentimentSplit({ positive: 10, negative: 9, neutral: 5, unrated: 0, comments: 22 })
    expect(split.total).toBe(24)
    expect(split.comments).toBe(22)
    expect(split.segments.map((s) => [s.kind, s.count])).toEqual([
      ['positive', 10],
      ['negative', 9],
      ['neutral', 5],
    ])
    expect(split.segments.reduce((sum, s) => sum + s.pct, 0)).toBe(100)
  })

  it('rounds so a 1/1/1 split still adds up to 100', () => {
    const split = sentimentSplit({ positive: 1, negative: 1, neutral: 1, comments: 3 })
    expect(split.segments.map((s) => s.pct).sort()).toEqual([33, 33, 34])
  })

  it('no counts, or no opinions at all, gives null (no bar is drawn)', () => {
    expect(sentimentSplit(null)).toBeNull()
    expect(sentimentSplit(undefined)).toBeNull()
    expect(sentimentSplit({ positive: 0, negative: 0, neutral: 0, unrated: 2, comments: 2 })).toBeNull()
  })

  it('keeps the unrated count so the UI can say so', () => {
    expect(sentimentSplit({ positive: 3, negative: 0, neutral: 0, unrated: 2, comments: 5 }).unrated).toBe(2)
  })
})

describe('filterBySentiment', () => {
  const rows = [
    { evidence_id: 'E1', document: 'good', positive: true, negative: false, neutral: false, rated: true },
    { evidence_id: 'E2', document: 'mixed', positive: true, negative: true, neutral: false, rated: true },
    { evidence_id: 'E3', document: 'fact', positive: false, negative: false, neutral: true, rated: true },
    { evidence_id: 'E4', document: 'skipped', positive: false, negative: false, neutral: false, rated: false },
  ]

  it('a mixed comment shows under both positive and negative', () => {
    expect(filterBySentiment(rows, 'positive').map((r) => r.evidence_id)).toEqual(['E1', 'E2'])
    expect(filterBySentiment(rows, 'negative').map((r) => r.evidence_id)).toEqual(['E2'])
    expect(filterBySentiment(rows, 'neutral').map((r) => r.evidence_id)).toEqual(['E3'])
  })

  it("'all' keeps every comment, unrated ones too", () => {
    expect(filterBySentiment(rows, 'all')).toHaveLength(4)
  })

  it('names one label per comment', () => {
    expect(rows.map(sentimentKind)).toEqual(['positive', 'mixed', 'neutral', 'unrated'])
  })
})
