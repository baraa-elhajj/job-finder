import DOMPurify from 'dompurify'
import { useEffect, useRef, type ReactNode } from 'react'
import Markdown from 'react-markdown'
import type { Job } from './api'
import { jobType, PAY_SOURCE, pay, posted } from './format'

type Props = {
  job: Job | null
  boardName: string
  descriptionFormat: string
  onClose: () => void
}

function Fact({ label, children }: { label: string; children: ReactNode }) {
  if (children === undefined || children === null || children === '') return null
  return (
    <div className="fact">
      <dt>{label}</dt>
      <dd>{children}</dd>
    </div>
  )
}

const external = { target: '_blank', rel: 'noopener noreferrer' }

function Description({ text, format }: { text: string; format: string }) {
  if (format === 'html')
    return (
      <div
        className="prose"
        dangerouslySetInnerHTML={{ __html: DOMPurify.sanitize(text, { FORBID_TAGS: ['img', 'style', 'form'] }) }}
      />
    )
  if (format === 'plain') return <div className="prose plain">{text}</div>
  return (
    <div className="prose">
      <Markdown
        components={{ a: ({ node: _node, ...rest }) => <a {...rest} {...external} />, img: () => null }}
      >
        {text}
      </Markdown>
    </div>
  )
}

function host(url: string): string {
  try {
    return new URL(url).hostname.replace(/^www\./, '')
  } catch {
    return url
  }
}

export function JobDetail({ job, boardName, descriptionFormat, onClose }: Props) {
  const top = useRef<HTMLDivElement>(null)
  useEffect(() => {
    top.current?.scrollTo({ top: 0 })
    if (job && window.matchMedia('(max-width: 900px)').matches) top.current?.focus()
  }, [job])

  if (!job)
    return (
      <aside className="detail empty" aria-label="Job details">
        <p>Choose a job to read it here.</p>
      </aside>
    )

  const amount = pay(job, true)
  const remote =
    job.work_from_home_type ?? (job.is_remote === true ? 'Remote' : job.is_remote === false ? 'On site' : undefined)
  const hasCompany =
    job.company_description ||
    job.company_industry ||
    job.company_num_employees ||
    job.company_revenue ||
    job.company_addresses ||
    job.company_rating ||
    job.company_url_direct

  return (
    <aside className="detail" aria-label={`${job.title} details`} ref={top} tabIndex={-1}>
      <button type="button" className="back" onClick={onClose}>
        Back to jobs
      </button>
      <header className="detail-head">
        {job.company_logo && (
          <img
            key={job.company_logo}
            className="logo"
            src={job.company_logo}
            alt=""
            referrerPolicy="no-referrer"
            onError={(e) => (e.currentTarget.hidden = true)}
          />
        )}
        <h2>{job.title}</h2>
        <p className="detail-company">
          {job.company_url ? (
            <a href={job.company_url} {...external}>
              {job.company ?? host(job.company_url)}
            </a>
          ) : (
            job.company
          )}
          {job.location && <span className="detail-place">{job.location}</span>}
        </p>
        <div className="actions">
          <a className="go" href={job.job_url} {...external}>
            Open on {boardName}
          </a>
          {job.job_url_direct && job.job_url_direct !== job.job_url && (
            <a className="secondary" href={job.job_url_direct} {...external}>
              Apply on {host(job.job_url_direct)}
            </a>
          )}
        </div>
      </header>

      <dl className="facts">
        {amount && (
          <Fact label="Pay">
            <span className="pay">{amount}</span>
            {job.salary_source && <span className="fact-note">{PAY_SOURCE[job.salary_source]}</span>}
          </Fact>
        )}
        <Fact label="Posted">{job.date_posted && `${posted(job.date_posted)}`}</Fact>
        <Fact label="Type">{job.job_type && jobType(job.job_type)}</Fact>
        <Fact label="Where">{remote}</Fact>
        <Fact label="Level">{job.job_level}</Fact>
        <Fact label="Function">{job.job_function}</Fact>
        <Fact label="Experience">{job.experience_range}</Fact>
        <Fact label="Openings">{job.vacancy_count}</Fact>
        <Fact label="Listing">{job.listing_type}</Fact>
        <Fact label="Email">
          {job.emails?.split(', ').map((email) => (
            <a key={email} href={`mailto:${email}`} className="email">
              {email}
            </a>
          ))}
        </Fact>
      </dl>

      {job.description ? (
        <Description text={job.description} format={descriptionFormat} />
      ) : (
        <p className="no-description">
          {boardName} didn't send a description with the search. Turn on <em>Fetch each job's page</em> under More
          options and search again, or open the job on {boardName}.
        </p>
      )}

      {hasCompany && (
        <section className="company">
          <h3>About {job.company ?? 'the company'}</h3>
          <dl className="facts">
            <Fact label="Industry">{job.company_industry}</Fact>
            <Fact label="Size">{job.company_num_employees}</Fact>
            <Fact label="Revenue">{job.company_revenue}</Fact>
            <Fact label="Rating">
              {job.company_rating &&
                `${job.company_rating} out of 5${
                  job.company_reviews_count ? `, ${job.company_reviews_count.toLocaleString()} reviews` : ''
                }`}
            </Fact>
            <Fact label="Address">{job.company_addresses}</Fact>
            <Fact label="Website">
              {job.company_url_direct && (
                <a href={job.company_url_direct} {...external}>
                  {host(job.company_url_direct)}
                </a>
              )}
            </Fact>
          </dl>
          {job.company_description && <p className="company-about">{job.company_description}</p>}
        </section>
      )}
    </aside>
  )
}
