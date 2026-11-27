import { motion } from 'framer-motion'
import { useI18n } from '../i18n/I18nProvider'
import { sentimentSplit } from '../utils/sentiment'

// US3: green / red / grey split of the opinions inside one sub-theme.
const TONE = {
  positive: { bar: 'bg-success', text: 'text-success', ring: 'border-success' },
  negative: { bar: 'bg-error', text: 'text-error', ring: 'border-error' },
  neutral: { bar: 'bg-outline', text: 'text-on-surface-variant', ring: 'border-outline' },
}

function Bar({ split, t, height = 'h-2' }) {
  const by = Object.fromEntries(split.segments.map((s) => [s.kind, s.count]))
  return (
    <div
      role="img"
      aria-label={t('detail.sentiment.aria', { pos: by.positive, neg: by.negative, neu: by.neutral })}
      className={`flex w-full ${height} rounded-full overflow-hidden bg-surface-container-high gap-px`}
    >
      {split.segments
        .filter((s) => s.count > 0)
        .map((s) => (
          <motion.span
            key={s.kind}
            data-kind={s.kind}
            className={`${TONE[s.kind].bar} h-full`}
            initial={{ width: 0 }}
            animate={{ width: `${s.pct}%` }}
            transition={{ duration: 0.6, ease: [0.16, 1, 0.3, 1] }}
          />
        ))}
    </div>
  )
}

/**
 * compact: read-only bar + one legend line (inside a sub-theme row, which is a button itself).
 * With onSelect: a panel with tone filter buttons above the comment list.
 */
export default function SentimentBar({ counts, compact = false, inverted = false, active = 'all', onSelect }) {
  const { t } = useI18n()
  const split = sentimentSplit(counts)
  if (!split) return null

  if (compact) {
    return (
      <div className="flex flex-col gap-1.5 w-full" data-testid="sentiment-compact">
        <Bar split={split} t={t} height="h-1.5" />
        <div className={`flex flex-wrap gap-x-3 gap-y-0.5 text-[11px] font-semibold ${inverted ? 'text-white/90' : ''}`}>
          {split.segments.map((s) => (
            <span key={s.kind} className={`inline-flex items-center gap-1 ${inverted ? '' : TONE[s.kind].text}`}>
              <span aria-hidden="true" className={`w-2 h-2 rounded-full ${TONE[s.kind].bar}`} />
              {t(`detail.sentiment.${s.kind}`, { n: s.count })}
            </span>
          ))}
        </div>
      </div>
    )
  }

  const chip = (kind, label) => {
    const isActive = active === kind
    const tone = TONE[kind]
    return (
      <button
        key={kind}
        type="button"
        aria-pressed={isActive}
        onClick={() => onSelect?.(isActive && kind !== 'all' ? 'all' : kind)}
        className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-xs font-bold transition-colors cursor-pointer ${
          isActive
            ? `${tone ? tone.ring : 'border-primary'} bg-surface-container-high text-on-surface`
            : 'border-outline-variant/30 bg-surface-container-lowest text-on-surface-variant hover:bg-surface-container-low'
        }`}
      >
        {tone && <span aria-hidden="true" className={`w-2.5 h-2.5 rounded-full ${tone.bar}`} />}
        {label}
      </button>
    )
  }

  return (
    <section
      aria-labelledby="sentiment-title"
      className="bg-surface-container-lowest rounded-2xl p-4 md:p-6 shadow-sm border border-outline-variant/10"
    >
      <div className="flex flex-wrap items-baseline justify-between gap-2 mb-3">
        <h2 id="sentiment-title" className="text-base md:text-lg font-bold font-headline text-on-surface m-0">
          {t('detail.sentiment.title')}
        </h2>
        <p className="text-xs text-on-surface-variant m-0">
          {t('detail.sentiment.opinions', { n: split.total, m: split.comments })}
          {split.unrated > 0 && <> · {t('detail.sentiment.unrated', { n: split.unrated })}</>}
        </p>
      </div>
      <Bar split={split} t={t} height="h-3" />
      <div className="flex flex-wrap gap-2 mt-4" role="group" aria-label={t('detail.sentiment.title')}>
        {chip('all', t('detail.sentiment.all', { n: split.comments }))}
        {split.segments.map((s) => chip(s.kind, `${t(`detail.sentiment.${s.kind}`, { n: s.count })} · ${s.pct}%`))}
      </div>
      <p className="text-[11px] text-on-surface-variant/80 mt-3 mb-0">{t('detail.sentiment.hint')}</p>
    </section>
  )
}
