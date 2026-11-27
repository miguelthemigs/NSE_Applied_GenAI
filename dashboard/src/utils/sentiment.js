// US3: positive / negative / neutral split inside a sub-theme.
// Counts are opinions, not students: a mixed comment is one positive AND one negative.

export const SENTIMENT_KINDS = ['positive', 'negative', 'neutral']

/** Percentages that add up to exactly 100 (largest remainder). */
function percentages(counts, total) {
  const raw = counts.map((c) => (c / total) * 100)
  const floors = raw.map(Math.floor)
  let left = 100 - floors.reduce((a, b) => a + b, 0)
  const order = raw.map((r, i) => [r - floors[i], i]).sort((a, b) => b[0] - a[0])
  for (const [, i] of order) {
    if (left <= 0) break
    floors[i] += 1
    left -= 1
  }
  return floors
}

/** null when there's nothing to draw; otherwise the bar's segments in a fixed order. */
export function sentimentSplit(counts) {
  if (!counts || typeof counts !== 'object') return null
  const values = SENTIMENT_KINDS.map((k) => Math.max(0, Number(counts[k]) || 0))
  const total = values.reduce((a, b) => a + b, 0)
  if (total === 0) return null
  const pcts = percentages(values, total)
  return {
    total,
    comments: Math.max(0, Number(counts.comments) || 0),
    unrated: Math.max(0, Number(counts.unrated) || 0),
    segments: SENTIMENT_KINDS.map((kind, i) => ({ kind, count: values[i], pct: pcts[i] })),
  }
}

export function filterBySentiment(rows, kind) {
  if (!Array.isArray(rows)) return []
  if (!kind || kind === 'all') return rows
  return rows.filter((row) => row?.[kind] === true)
}

/** One label per comment card. */
export function sentimentKind(row) {
  if (!row?.rated) return 'unrated'
  if (row.positive && row.negative) return 'mixed'
  if (row.positive) return 'positive'
  if (row.negative) return 'negative'
  return 'neutral'
}
