/** The search form's values, kept as the inputs hold them. */
export type Params = {
  search_term: string
  location: string
  boards: string[]
  job_type: string
  hours_old: string
  results_wanted: string
  is_remote: boolean
  distance: string
  country: string
  offset: string
  easy_apply: boolean
  linkedin_company_ids: string
  fetch_description: boolean
  description_format: string
  enforce_annual_salary: boolean
  proxies: string
  ca_cert: string
  user_agent: string
}

export const defaults = (boards: string[]): Params => ({
  search_term: '',
  location: '',
  boards,
  job_type: '',
  hours_old: '',
  results_wanted: '15',
  is_remote: false,
  distance: '',
  country: 'usa',
  offset: '',
  easy_apply: false,
  linkedin_company_ids: '',
  fetch_description: false,
  description_format: 'markdown',
  enforce_annual_salary: false,
  proxies: '',
  ca_cert: '',
  user_agent: '',
})

const list = (text: string) =>
  text
    .split(/[\n,]/)
    .map((part) => part.trim())
    .filter(Boolean)

const number = (text: string) => (text.trim() === '' ? undefined : Number(text))

/** Turns form values into scrape_jobs arguments; the server validates them. */
export function payload(p: Params): Record<string, unknown> {
  return {
    boards: p.boards,
    search_term: p.search_term.trim(),
    location: p.location.trim(),
    job_type: p.job_type,
    hours_old: number(p.hours_old),
    results_wanted: number(p.results_wanted),
    is_remote: p.is_remote,
    distance: number(p.distance),
    country: p.country,
    offset: number(p.offset),
    easy_apply: p.easy_apply || undefined,
    linkedin_company_ids: list(p.linkedin_company_ids).map(Number),
    fetch_description: p.fetch_description,
    description_format: p.description_format,
    enforce_annual_salary: p.enforce_annual_salary,
    proxies: list(p.proxies),
    ca_cert: p.ca_cert.trim(),
    user_agent: p.user_agent.trim(),
  }
}

/** How many options under "More options" differ from the defaults. */
export function changedAdvanced(p: Params): number {
  const d = defaults(p.boards)
  const keys: (keyof Params)[] = [
    'distance',
    'country',
    'offset',
    'easy_apply',
    'linkedin_company_ids',
    'fetch_description',
    'description_format',
    'enforce_annual_salary',
    'proxies',
    'ca_cert',
    'user_agent',
  ]
  return keys.filter((key) => p[key] !== d[key]).length
}

const RECENT_KEY = 'job-finder-ui:recent'
const RECENT_MAX = 8

export type Recent = { params: Params; at: string }

/** A search saved before 2.0 names the country country_indeed. */
function upgrade(recent: Recent): Recent {
  const { country_indeed, ...params } = recent.params as Params & { country_indeed?: string }
  if (country_indeed === undefined) return recent
  return { ...recent, params: { ...params, country: params.country ?? country_indeed } }
}

export function loadRecent(): Recent[] {
  try {
    const saved = JSON.parse(localStorage.getItem(RECENT_KEY) ?? '[]')
    return Array.isArray(saved) ? saved.map(upgrade) : []
  } catch {
    return []
  }
}

/** Remembers a search; proxies are left out, as they can hold passwords. */
export function remember(params: Params): Recent[] {
  const kept = { ...params, proxies: '' }
  const key = JSON.stringify(kept)
  const recent = [
    { params: kept, at: new Date().toISOString() },
    ...loadRecent().filter((r) => JSON.stringify(r.params) !== key),
  ].slice(0, RECENT_MAX)
  localStorage.setItem(RECENT_KEY, JSON.stringify(recent))
  return recent
}

export function forgetRecent(): Recent[] {
  localStorage.removeItem(RECENT_KEY)
  return []
}
