export type Board = { id: string; name: string; region: string | null }

export type Options = {
  version: string
  boards: Board[]
  default_boards: string[]
  job_types: string[]
  countries: string[]
  description_formats: string[]
}

/** One job, as job-finder's records give it: fields a board didn't give are absent. */
export type Job = {
  id?: string
  site: string
  job_url: string
  job_url_direct?: string
  title: string
  company?: string
  location?: string
  date_posted?: string
  job_type?: string
  salary_source?: 'direct_data' | 'description' | 'estimated'
  interval?: 'yearly' | 'monthly' | 'weekly' | 'daily' | 'hourly'
  min_amount?: number
  max_amount?: number
  currency?: string
  is_remote?: boolean
  job_level?: string
  job_function?: string
  listing_type?: string
  emails?: string
  description?: string
  company_industry?: string
  company_url?: string
  company_logo?: string
  company_url_direct?: string
  company_addresses?: string
  company_num_employees?: string
  company_revenue?: string
  company_description?: string
  experience_range?: string
  company_rating?: number
  company_reviews_count?: number
  vacancy_count?: number
  work_from_home_type?: string
}

export type SearchEvent =
  | { type: 'start'; search_id: string; boards: string[] }
  | { type: 'board'; board: string; jobs: Job[]; error: string | null; warnings: string[] }
  | { type: 'invalid'; message: string }
  | { type: 'done'; search_id: string }

async function failure(response: Response): Promise<Error> {
  try {
    const body = await response.json()
    return new Error(body.error ?? `The server answered ${response.status}.`)
  } catch {
    return new Error(`The server answered ${response.status}.`)
  }
}

export async function getOptions(): Promise<Options> {
  const response = await fetch('/api/options')
  if (!response.ok) throw await failure(response)
  return response.json()
}

/** Runs a search and yields each event as the server streams it. */
export async function* search(
  payload: Record<string, unknown>,
  signal: AbortSignal,
): AsyncGenerator<SearchEvent> {
  const response = await fetch('/api/search', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
    signal,
  })
  if (!response.ok || !response.body) throw await failure(response)
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader()
  let buffer = ''
  for (;;) {
    const { value, done } = await reader.read()
    if (done) break
    buffer += value
    const lines = buffer.split('\n')
    buffer = lines.pop() ?? ''
    for (const line of lines) if (line.trim()) yield JSON.parse(line)
  }
}

export type ExportFormat = 'csv' | 'json' | 'jsonl'

export async function exportJobs(
  searchId: string,
  format: ExportFormat,
  urls: string[],
): Promise<void> {
  const response = await fetch(`/api/searches/${encodeURIComponent(searchId)}/export`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ format, urls }),
  })
  if (!response.ok) throw await failure(response)
  const link = document.createElement('a')
  link.href = URL.createObjectURL(await response.blob())
  link.download = `jobs.${format}`
  link.click()
  setTimeout(() => URL.revokeObjectURL(link.href), 1000)
}
