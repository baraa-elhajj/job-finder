import type { Job } from './api'

const PER: Record<string, string> = {
  yearly: 'a year',
  monthly: 'a month',
  weekly: 'a week',
  daily: 'a day',
  hourly: 'an hour',
}
const PER_SHORT: Record<string, string> = {
  yearly: '/yr',
  monthly: '/mo',
  weekly: '/wk',
  daily: '/day',
  hourly: '/hr',
}
const ANNUAL: Record<string, number> = {
  hourly: 2080,
  daily: 260,
  weekly: 52,
  monthly: 12,
  yearly: 1,
}

function money(amount: number, currency: string | undefined, compact: boolean) {
  const options: Intl.NumberFormatOptions = {
    maximumFractionDigits: amount < 100 ? 2 : 0,
    notation: compact && amount >= 10000 ? 'compact' : 'standard',
  }
  try {
    if (currency)
      return new Intl.NumberFormat(undefined, {
        ...options,
        style: 'currency',
        currency,
      }).format(amount)
  } catch {
    // Not an ISO currency code: show it after the number.
  }
  const text = new Intl.NumberFormat(undefined, options).format(amount)
  return currency ? `${text} ${currency}` : text
}

/** "$150K–$200K /yr" in the list, "$150,000–$200,000 a year" in the detail. */
export function pay(job: Job, long = false): string | null {
  const { min_amount: min, max_amount: max, currency, interval } = job
  if (!min && !max) return null
  const compact = !long
  const amounts =
    min && max && min !== max
      ? `${money(min, currency, compact)}–${money(max, currency, compact)}`
      : money((max || min)!, currency, compact)
  if (!interval) return amounts
  return `${amounts} ${(long ? PER : PER_SHORT)[interval]}`
}

/** Yearly pay, for sorting jobs paid by different intervals. */
export function yearlyPay(job: Job): number {
  const amount = job.max_amount || job.min_amount || 0
  return amount * (ANNUAL[job.interval ?? 'yearly'] ?? 1)
}

export const PAY_SOURCE: Record<string, string> = {
  direct_data: 'Given by the board',
  description: 'Read from the description',
  estimated: "Glassdoor's estimate",
}

export function posted(date: string | undefined): string {
  if (!date) return ''
  const then = new Date(`${date}T00:00:00`)
  const today = new Date()
  today.setHours(0, 0, 0, 0)
  const days = Math.round((today.getTime() - then.getTime()) / 86400000)
  if (days <= 0) return 'Today'
  if (days === 1) return 'Yesterday'
  if (days < 7) return `${days} days ago`
  return then.toLocaleDateString(undefined, {
    day: 'numeric',
    month: 'short',
    year: then.getFullYear() === today.getFullYear() ? undefined : 'numeric',
  })
}

const JOB_TYPES: Record<string, string> = {
  fulltime: 'Full-time',
  parttime: 'Part-time',
  contract: 'Contract',
  temporary: 'Temporary',
  internship: 'Internship',
  perdiem: 'Per diem',
  other: 'Other',
  volunteer: 'Volunteer',
}

export const jobType = (value: string) =>
  value
    .split(', ')
    .map((t) => JOB_TYPES[t] ?? t)
    .join(', ')

export const titleCase = (text: string) =>
  text.replace(/\b\p{L}/gu, (letter) => letter.toUpperCase())

export const country = (value: string) =>
  ['usa', 'uk'].includes(value) ? value.toUpperCase() : titleCase(value)

export const jobKey = (job: Job) => `${job.site}\n${job.job_url}`

export const filterWords = (filter: string) => filter.trim().split(/\s+/).filter(Boolean)
