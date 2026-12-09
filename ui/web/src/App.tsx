import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { exportJobs, getOptions, search, type ExportFormat, type Job, type Options } from './api'
import { BoardBar, type BoardState } from './BoardBar'
import { filterWords, jobKey, yearlyPay } from './format'
import { JobDetail } from './JobDetail'
import { defaults, forgetRecent, loadRecent, payload, remember, type Params } from './params'
import { Results, type Sort } from './Results'
import { SearchForm } from './SearchForm'

type Run = {
  searchId: string | null
  boards: BoardState[]
  jobs: Job[]
  descriptionFormat: string
  finished: boolean
}

const text = (job: Job) =>
  [job.title, job.company, job.location, job.description].filter(Boolean).join('\n').toLowerCase()

function compare(a: Job, b: Job, sort: Sort): number {
  const by = (x?: string, y?: string) => (x ?? '').localeCompare(y ?? '', undefined, { sensitivity: 'base' })
  switch (sort.key) {
    case 'title':
      return by(a.title, b.title)
    case 'company':
      return by(a.company, b.company)
    case 'location':
      return by(a.location, b.location)
    case 'site':
      return by(a.site, b.site)
    case 'date':
      return by(a.date_posted, b.date_posted)
    case 'pay':
      return yearlyPay(a) - yearlyPay(b)
    default:
      return 0
  }
}

/** Jobs without the sorted value go last whichever way the sort runs. */
function missing(job: Job, sort: Sort): boolean {
  if (sort.key === 'pay') return !yearlyPay(job)
  if (sort.key === 'date') return !job.date_posted
  if (sort.key === 'location') return !job.location
  return false
}

export function App() {
  const [options, setOptions] = useState<Options | null>(null)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [params, setParams] = useState<Params | null>(null)
  const [run, setRun] = useState<Run | null>(null)
  const [searchError, setSearchError] = useState<string | null>(null)
  const [recent, setRecent] = useState(loadRecent)
  const [selected, setSelected] = useState<string | null>(null)
  const [filter, setFilter] = useState('')
  const [remoteOnly, setRemoteOnly] = useState(false)
  const [paidOnly, setPaidOnly] = useState(false)
  const [hidden, setHidden] = useState<Set<string>>(new Set())
  const [sort, setSort] = useState<Sort>({ key: 'relevance', descending: false })
  const abort = useRef<AbortController | null>(null)

  useEffect(() => {
    getOptions()
      .then((o) => {
        setOptions(o)
        setParams(defaults(o.default_boards))
      })
      .catch((error: Error) => setLoadError(error.message))
  }, [])

  const boardNames = useMemo(() => new Map(options?.boards.map((b) => [b.id, b.name])), [options])

  const start = useCallback(
    async (p: Params) => {
      if (!options) return
      abort.current?.abort()
      const controller = new AbortController()
      abort.current = controller
      setRecent(remember(p))
      setSearchError(null)
      setSelected(null)
      setHidden(new Set())
      setRun({
        searchId: null,
        boards: p.boards.map((id) => ({
          id,
          name: boardNames.get(id) ?? id,
          status: 'searching',
          count: 0,
          error: null,
          warnings: [],
        })),
        jobs: [],
        descriptionFormat: p.description_format,
        finished: false,
      })
      const update = (change: (run: Run) => Run) => {
        if (abort.current === controller) setRun((r) => r && change(r))
      }
      try {
        for await (const event of search(payload(p), controller.signal)) {
          if (event.type === 'invalid') {
            setSearchError(event.message)
            update((r) => ({ ...r, finished: true, boards: [] }))
          } else if (event.type === 'board') {
            update((r) => ({
              ...r,
              jobs: [...r.jobs, ...event.jobs],
              boards: r.boards.map((b) =>
                b.id === event.board
                  ? {
                      ...b,
                      status: event.error && !event.jobs.length ? 'failed' : 'done',
                      count: event.jobs.length,
                      error: event.error,
                      warnings: event.warnings,
                    }
                  : b,
              ),
            }))
          } else if (event.type === 'done') {
            update((r) => ({ ...r, searchId: event.search_id, finished: true }))
          }
        }
      } catch (error) {
        if ((error as Error).name === 'AbortError') return
        setSearchError(`The search stopped: ${(error as Error).message}. Check that job-finder-ui is still running.`)
        update((r) => ({ ...r, finished: true }))
      } finally {
        if (abort.current === controller) abort.current = null
      }
    },
    [options, boardNames],
  )

  const stop = () => {
    abort.current?.abort()
    abort.current = null
    setRun(
      (r) =>
        r && {
          ...r,
          finished: true,
          boards: r.boards.filter((b) => b.status !== 'searching'),
        },
    )
  }

  const shown = useMemo(() => {
    if (!run) return []
    const words = filterWords(filter.toLowerCase())
    const jobs = run.jobs.filter(
      (job) =>
        !hidden.has(job.site) &&
        (!remoteOnly || job.is_remote) &&
        (!paidOnly || job.min_amount || job.max_amount) &&
        words.every((w) => text(job).includes(w)),
    )
    if (sort.key === 'relevance') return jobs
    return jobs
      .map((job, index) => ({ job, index }))
      .sort((a, b) => {
        const gap = Number(missing(a.job, sort)) - Number(missing(b.job, sort))
        if (gap) return gap
        const order = compare(a.job, b.job, sort) * (sort.descending ? -1 : 1)
        return order || a.index - b.index
      })
      .map(({ job }) => job)
  }, [run, filter, remoteOnly, paidOnly, hidden, sort])

  const selectedJob = useMemo(
    () => run?.jobs.find((job) => jobKey(job) === selected) ?? null,
    [run, selected],
  )

  useEffect(() => {
    if (!selected) return
    const close = (e: KeyboardEvent) => e.key === 'Escape' && setSelected(null)
    window.addEventListener('keydown', close)
    return () => window.removeEventListener('keydown', close)
  }, [selected])

  const onExport = async (format: ExportFormat) => {
    if (!run?.searchId) return
    await exportJobs(
      run.searchId,
      format,
      shown.map((job) => job.job_url),
    )
  }

  const toggleBoard = (id: string) =>
    setHidden((h) => {
      const next = new Set(h)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })

  if (loadError)
    return (
      <main className="fatal">
        <h1>JobFinder can't reach its server</h1>
        <p>{loadError}</p>
        <p>
          Start it with <code>job-finder-ui</code> and reload this page.
        </p>
      </main>
    )
  if (!options || !params) return <main className="loading" aria-busy="true" />

  const searching = run !== null && !run.finished

  return (
    <div className={selectedJob ? 'app reading' : 'app'}>
      <header className="masthead">
        <span className="wordmark">JobFinder</span>
        <span className="version">{options.version}</span>
      </header>

      <SearchForm
        options={options}
        params={params}
        onChange={setParams}
        onSearch={() => start(params)}
        onStop={stop}
        searching={searching}
        recent={recent}
        onRecent={(p) => {
          // A search saved before a board was removed may still name it.
          const boards = p.boards.filter((b) => options.boards.some((o) => o.id === b))
          const merged = {
            ...defaults(options.default_boards),
            ...p,
            boards: boards.length ? boards : options.default_boards,
            proxies: params.proxies,
          }
          setParams(merged)
          start(merged)
        }}
        onClearRecent={() => setRecent(forgetRecent())}
      />

      {searchError && (
        <p className="search-error" role="alert">
          {searchError}
        </p>
      )}

      {run && run.boards.length > 0 && (
        <>
          <BoardBar boards={run.boards} hidden={hidden} onToggle={toggleBoard} />
          {run.jobs.length > 0 ? (
            <div className="workspace">
              <Results
                jobs={shown}
                total={run.jobs.length}
                boardNames={boardNames}
                selected={selected}
                onSelect={setSelected}
                filter={filter}
                onFilter={setFilter}
                remoteOnly={remoteOnly}
                onRemoteOnly={setRemoteOnly}
                paidOnly={paidOnly}
                onPaidOnly={setPaidOnly}
                sort={sort}
                onSort={setSort}
                canExport={run.searchId !== null}
                onExport={onExport}
              />
              <JobDetail
                job={selectedJob}
                boardName={selectedJob ? (boardNames.get(selectedJob.site) ?? selectedJob.site) : ''}
                descriptionFormat={run.descriptionFormat}
                onClose={() => setSelected(null)}
              />
            </div>
          ) : (
            run.finished && (
              <p className="nothing">
                No jobs came back. Try fewer words, a wider place or another board
                {run.boards.some((b) => b.status === 'failed') ? ', or a proxy for the boards that failed' : ''}.
              </p>
            )
          )}
        </>
      )}

      {!run && (
        <p className="start-hint">
          Type a job and a place, pick the boards, and search. Each board answers on its own, so jobs appear as they
          arrive.
        </p>
      )}
    </div>
  )
}
