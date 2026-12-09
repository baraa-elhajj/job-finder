import { Fragment, useState } from 'react'
import type { ExportFormat, Job } from './api'
import { filterWords, jobKey, pay, posted } from './format'

export type SortKey = 'relevance' | 'title' | 'company' | 'location' | 'pay' | 'date' | 'site'
export type Sort = { key: SortKey; descending: boolean }

type Props = {
  jobs: Job[]
  total: number
  boardNames: Map<string, string>
  selected: string | null
  onSelect: (key: string) => void
  filter: string
  onFilter: (text: string) => void
  remoteOnly: boolean
  onRemoteOnly: (v: boolean) => void
  paidOnly: boolean
  onPaidOnly: (v: boolean) => void
  sort: Sort
  onSort: (sort: Sort) => void
  canExport: boolean
  onExport: (format: ExportFormat) => Promise<void>
}

const COLUMNS: { key: SortKey; label: string; className: string; firstDescending?: boolean }[] = [
  { key: 'title', label: 'Job', className: 'col-job' },
  { key: 'location', label: 'Place', className: 'col-place' },
  { key: 'pay', label: 'Pay', className: 'col-pay', firstDescending: true },
  { key: 'date', label: 'Posted', className: 'col-date', firstDescending: true },
  { key: 'site', label: 'Board', className: 'col-site' },
]

/** Marks the words of the filter where they appear in the text. */
function Marked({ text, words }: { text: string; words: string[] }) {
  if (!words.length) return <>{text}</>
  const escaped = words.map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'))
  const parts = text.split(new RegExp(`(${escaped.join('|')})`, 'gi'))
  return (
    <>
      {parts.map((part, i) =>
        i % 2 ? (
          <mark key={i} className="match">
            {part}
          </mark>
        ) : (
          <Fragment key={i}>{part}</Fragment>
        ),
      )}
    </>
  )
}

export function Results(props: Props) {
  const { jobs, sort } = props
  const [exporting, setExporting] = useState<ExportFormat | null>(null)
  const [exportError, setExportError] = useState<string | null>(null)
  const words = filterWords(props.filter)

  const sortBy = (key: SortKey, firstDescending = false) =>
    props.onSort(
      sort.key === key ? { key, descending: !sort.descending } : { key, descending: firstDescending },
    )
  const runExport = async (format: ExportFormat) => {
    setExporting(format)
    setExportError(null)
    try {
      await props.onExport(format)
    } catch (error) {
      setExportError((error as Error).message)
    } finally {
      setExporting(null)
    }
  }

  return (
    <section className="results" aria-label="Jobs">
      <div className="toolbar">
        <input
          type="search"
          className="filter"
          placeholder="Filter these jobs"
          aria-label="Filter these jobs by words"
          value={props.filter}
          onChange={(e) => props.onFilter(e.target.value)}
        />
        <label className="check-inline">
          <input type="checkbox" checked={props.remoteOnly} onChange={(e) => props.onRemoteOnly(e.target.checked)} />
          <span>Remote</span>
        </label>
        <label className="check-inline">
          <input type="checkbox" checked={props.paidOnly} onChange={(e) => props.onPaidOnly(e.target.checked)} />
          <span>Shows pay</span>
        </label>
        <span className="toolbar-spacer" />
        <div className="export" role="group" aria-label={`Export ${jobs.length} jobs`}>
          <span className="export-label">
            Export {jobs.length === props.total ? 'all' : jobs.length}
          </span>
          {(['csv', 'json', 'jsonl'] as const).map((format) => (
            <button
              type="button"
              key={format}
              disabled={!props.canExport || jobs.length === 0 || exporting !== null}
              onClick={() => runExport(format)}
              title={props.canExport ? `Save these jobs as .${format}` : 'Export is ready when the search finishes'}
            >
              {exporting === format ? 'Saving' : `.${format}`}
            </button>
          ))}
        </div>
      </div>
      {exportError && (
        <p className="inline-error" role="alert">
          Couldn't export: {exportError}
        </p>
      )}

      <p className="count" aria-live="polite">
        {jobs.length === props.total
          ? `${props.total} ${props.total === 1 ? 'job' : 'jobs'}`
          : `${jobs.length} of ${props.total} jobs`}
      </p>

      <div className="table" role="table" aria-label="Jobs" aria-rowcount={jobs.length}>
        <div className="row head" role="row">
          {COLUMNS.map((c) => (
            <span
              key={c.key}
              role="columnheader"
              className={c.className}
              aria-sort={sort.key === c.key ? (sort.descending ? 'descending' : 'ascending') : 'none'}
            >
              <button type="button" onClick={() => sortBy(c.key, c.firstDescending)}>
                {c.label}
                <span className="sort-mark" aria-hidden="true">
                  {sort.key === c.key ? (sort.descending ? '↓' : '↑') : ''}
                </span>
              </button>
            </span>
          ))}
        </div>
        {jobs.map((job) => {
          const key = jobKey(job)
          const isSelected = key === props.selected
          const amount = pay(job)
          return (
            <div
              key={key}
              role="row"
              className={isSelected ? 'row job selected' : 'row job'}
              aria-selected={isSelected}
              tabIndex={0}
              onClick={() => props.onSelect(key)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' || e.key === ' ') {
                  e.preventDefault()
                  props.onSelect(key)
                }
              }}
            >
              <span role="cell" className="col-job">
                <span className="job-title">
                  <span className="highlight">
                    <Marked text={job.title} words={words} />
                  </span>
                </span>
                {job.company && (
                  <span className="job-company">
                    <Marked text={job.company} words={words} />
                  </span>
                )}
              </span>
              <span role="cell" className="col-place">
                {job.location && <Marked text={job.location} words={words} />}
                {job.is_remote && <span className="tag">Remote</span>}
              </span>
              <span role="cell" className="col-pay">
                {amount}
                {amount && job.salary_source === 'estimated' && (
                  <span className="pay-note" title="Glassdoor's estimate, not from the employer">
                    est.
                  </span>
                )}
              </span>
              <span role="cell" className="col-date">
                {posted(job.date_posted)}
              </span>
              <span role="cell" className="col-site">
                {props.boardNames.get(job.site) ?? job.site}
              </span>
            </div>
          )
        })}
      </div>
    </section>
  )
}
