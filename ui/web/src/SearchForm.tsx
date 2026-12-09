import { useId, useState, type FormEvent, type ReactNode } from 'react'
import type { Board, Options } from './api'
import { country, jobType, posted } from './format'
import { changedAdvanced, type Params, type Recent } from './params'

type Props = {
  options: Options
  params: Params
  onChange: (params: Params) => void
  onSearch: () => void
  onStop: () => void
  searching: boolean
  recent: Recent[]
  onRecent: (params: Params) => void
  onClearRecent: () => void
}

const POSTED = [
  ['', 'Any time'],
  ['24', 'Past 24 hours'],
  ['72', 'Past 3 days'],
  ['168', 'Past week'],
  ['336', 'Past 2 weeks'],
  ['720', 'Past month'],
]

/** A text input that grows with what's typed, to sit inside the sentence. */
function SentenceInput(props: {
  label: string
  value: string
  placeholder: string
  onChange: (value: string) => void
  autoFocus?: boolean
}) {
  return (
    <span className="sentence-field" data-value={props.value || props.placeholder}>
      <input
        aria-label={props.label}
        value={props.value}
        placeholder={props.placeholder}
        onChange={(e) => props.onChange(e.target.value)}
        autoFocus={props.autoFocus}
        spellCheck={false}
        autoComplete="off"
        size={1}
      />
    </span>
  )
}

function Field(props: { label: string; hint?: string; children: ReactNode; wide?: boolean }) {
  return (
    <label className={props.wide ? 'field wide' : 'field'}>
      <span className="field-label">{props.label}</span>
      {props.children}
      {props.hint && <span className="field-hint">{props.hint}</span>}
    </label>
  )
}

function Check(props: { label: string; checked: boolean; onChange: (v: boolean) => void; hint?: string }) {
  return (
    <label className="check">
      <input type="checkbox" checked={props.checked} onChange={(e) => props.onChange(e.target.checked)} />
      <span>
        {props.label}
        {props.hint && <span className="field-hint">{props.hint}</span>}
      </span>
    </label>
  )
}

function searched(at: string): string {
  const when = posted(at.slice(0, 10))
  if (when === 'Today' || when === 'Yesterday') return when.toLowerCase()
  return /ago$/.test(when) ? when : `on ${when}`
}

function describe(params: Params, options: Options): string {
  const names = new Map(options.boards.map((b) => [b.id, b.name]))
  return params.boards.map((id) => names.get(id) ?? id).join(', ')
}

export function SearchForm(props: Props) {
  const { options, params, onChange, searching } = props
  const [open, setOpen] = useState<'more' | 'recent' | null>(null)
  const set = <K extends keyof Params>(key: K, value: Params[K]) =>
    onChange({ ...params, [key]: value })
  const toggleBoard = (id: string) =>
    set(
      'boards',
      params.boards.includes(id)
        ? params.boards.filter((b) => b !== id)
        : options.boards.map((b) => b.id).filter((b) => b === id || params.boards.includes(b)),
    )
  const submit = (e: FormEvent) => {
    e.preventDefault()
    if (searching) props.onStop()
    else props.onSearch()
  }
  const changed = changedAdvanced(params)
  const moreId = useId()
  const recentId = useId()
  // The boards selected by default come first, the rest after the divider.
  const main = options.boards.filter((b) => options.default_boards.includes(b.id))
  const others = options.boards.filter((b) => !options.default_boards.includes(b.id))
  const chip = (b: Board) => (
    <button
      type="button"
      key={b.id}
      className="board-chip"
      aria-pressed={params.boards.includes(b.id)}
      onClick={() => toggleBoard(b.id)}
      title={b.region ?? 'Searches worldwide'}
    >
      {b.name}
      {b.region && (
        <>
          {' '}
          <span className="board-region">{b.region}</span>
        </>
      )}
    </button>
  )

  return (
    <form className="search" onSubmit={submit}>
      <h1 className="sentence">
        <span className="sentence-word">Find</span>{' '}
        <SentenceInput
          label="Job title or keywords"
          placeholder="any job"
          value={params.search_term}
          onChange={(v) => set('search_term', v)}
          autoFocus
        />{' '}
        <span className="sentence-word">in</span>{' '}
        <SentenceInput
          label="Location"
          placeholder="anywhere"
          value={params.location}
          onChange={(v) => set('location', v)}
        />
      </h1>

      <div className="search-row">
        <fieldset className="boards">
          <legend className="visually-hidden">Boards to search</legend>
          {main.map(chip)}
          <span className="boards-gap" aria-hidden="true" />
          {others.map(chip)}
        </fieldset>
        <button
          type="submit"
          className={searching ? 'go stop' : 'go'}
          disabled={!searching && params.boards.length === 0}
        >
          {searching ? 'Stop' : 'Search'}
        </button>
      </div>
      {params.boards.length === 0 && <p className="form-note">Pick at least one board to search.</p>}

      <div className="quick">
        <label className="quick-field">
          <span>Job type</span>
          <select value={params.job_type} onChange={(e) => set('job_type', e.target.value)}>
            <option value="">Any</option>
            {options.job_types.map((t) => (
              <option key={t} value={t}>
                {jobType(t)}
              </option>
            ))}
          </select>
        </label>
        <label className="quick-field">
          <span>Posted</span>
          <select value={params.hours_old} onChange={(e) => set('hours_old', e.target.value)}>
            {POSTED.map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
            {!POSTED.some(([value]) => value === params.hours_old) && (
              <option value={params.hours_old}>Past {params.hours_old} hours</option>
            )}
          </select>
        </label>
        <label className="quick-field">
          <span>Jobs per board</span>
          <input
            type="number"
            min={1}
            max={1000}
            className="narrow"
            value={params.results_wanted}
            onChange={(e) => set('results_wanted', e.target.value)}
          />
        </label>
        <label className="quick-field check-inline">
          <input type="checkbox" checked={params.is_remote} onChange={(e) => set('is_remote', e.target.checked)} />
          <span>Remote only</span>
        </label>

        <span className="quick-spacer" />
        <button
          type="button"
          className="disclosure"
          aria-expanded={open === 'more'}
          aria-controls={moreId}
          onClick={() => setOpen(open === 'more' ? null : 'more')}
        >
          More options{changed > 0 && <span className="badge">{changed} set</span>}
        </button>
        {props.recent.length > 0 && (
          <button
            type="button"
            className="disclosure"
            aria-expanded={open === 'recent'}
            aria-controls={recentId}
            onClick={() => setOpen(open === 'recent' ? null : 'recent')}
          >
            Recent searches
          </button>
        )}
      </div>

      {open === 'more' && (
        <div className="drawer" id={moreId}>
          <section className="drawer-group">
            <h2>Where</h2>
            <Field label="Distance" hint="Miles around the location. Boards use 50 if left empty.">
              <input
                type="number"
                min={0}
                value={params.distance}
                placeholder="50"
                onChange={(e) => set('distance', e.target.value)}
              />
            </Field>
            <Field label="Country" hint="The site Indeed, Glassdoor and SEEK search. SEEK needs one of its own countries.">
              <select value={params.country} onChange={(e) => set('country', e.target.value)}>
                {options.countries.map((c) => (
                  <option key={c} value={c}>
                    {country(c)}
                  </option>
                ))}
              </select>
            </Field>
          </section>
          <section className="drawer-group">
            <h2>Which jobs</h2>
            <Field label="Skip the first" hint="Jobs per board, to see the ones after them.">
              <input
                type="number"
                min={0}
                value={params.offset}
                placeholder="0"
                onChange={(e) => set('offset', e.target.value)}
              />
            </Field>
            <Field label="LinkedIn company ids" hint="Comma-separated. Limits LinkedIn to these companies.">
              <input
                value={params.linkedin_company_ids}
                inputMode="numeric"
                placeholder="1441, 1035"
                onChange={(e) => set('linkedin_company_ids', e.target.value)}
              />
            </Field>
            <Check
              label="Easy apply only"
              hint="Jobs you apply for on the board itself."
              checked={params.easy_apply}
              onChange={(v) => set('easy_apply', v)}
            />
          </section>
          <section className="drawer-group">
            <h2>Details</h2>
            <Check
              label="Fetch each job's page"
              hint="Gets descriptions from boards that leave them out of search results. One more request per job: slower and blocked sooner."
              checked={params.fetch_description}
              onChange={(v) => set('fetch_description', v)}
            />
            <Check
              label="Show pay per year"
              hint="Converts hourly, daily, weekly and monthly pay."
              checked={params.enforce_annual_salary}
              onChange={(v) => set('enforce_annual_salary', v)}
            />
            <Field label="Description format">
              <select
                value={params.description_format}
                onChange={(e) => set('description_format', e.target.value)}
              >
                {options.description_formats.map((f) => (
                  <option key={f} value={f}>
                    {{ markdown: 'Markdown', html: 'HTML', plain: 'Plain text' }[f] ?? f}
                  </option>
                ))}
              </select>
            </Field>
          </section>
          <section className="drawer-group">
            <h2>Connection</h2>
            <Field
              label="Proxies"
              hint="One per line, like user:pass@host:port. Boards take turns through them. Not saved in recent searches."
              wide
            >
              <textarea
                rows={3}
                value={params.proxies}
                spellCheck={false}
                onChange={(e) => set('proxies', e.target.value)}
              />
            </Field>
            <Field label="CA certificate" hint="Path to a CA bundle file for the proxy.">
              <input
                value={params.ca_cert}
                spellCheck={false}
                placeholder="/path/to/ca.pem"
                onChange={(e) => set('ca_cert', e.target.value)}
              />
            </Field>
            <Field label="User agent" hint="Replaces the browser name boards see.">
              <input
                value={params.user_agent}
                spellCheck={false}
                onChange={(e) => set('user_agent', e.target.value)}
              />
            </Field>
          </section>
        </div>
      )}

      {open === 'recent' && (
        <div className="drawer recent" id={recentId}>
          <ul>
            {props.recent.map((r) => (
              <li key={r.at}>
                <button
                  type="button"
                  onClick={() => {
                    setOpen(null)
                    props.onRecent(r.params)
                  }}
                >
                  <span className="recent-what">
                    {r.params.search_term || 'Any job'}
                    {r.params.location && <> in {r.params.location}</>}
                    {r.params.is_remote && <>, remote</>}
                  </span>
                  <span className="recent-meta">
                    {describe(r.params, options)}. Searched {searched(r.at)}.
                  </span>
                </button>
              </li>
            ))}
          </ul>
          <button type="button" className="text-button" onClick={props.onClearRecent}>
            Clear recent searches
          </button>
        </div>
      )}
    </form>
  )
}
