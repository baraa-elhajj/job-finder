export type BoardState = {
  id: string
  name: string
  status: 'searching' | 'done' | 'failed'
  count: number
  error: string | null
  warnings: string[]
}

type Props = {
  boards: BoardState[]
  hidden: Set<string>
  onToggle: (id: string) => void
}

function statusText(b: BoardState): string {
  if (b.status === 'searching') return 'searching'
  if (b.status === 'failed') return 'failed'
  return b.count === 1 ? '1 job' : `${b.count} jobs`
}

/**
 * One bar for the whole search: each board's share of the jobs, filling in as
 * boards answer. Pressing a board hides or shows its jobs.
 */
export function BoardBar({ boards, hidden, onToggle }: Props) {
  const total = boards.reduce((sum, b) => sum + b.count, 0)
  const notes = boards.flatMap((b) => [
    ...(b.error ? [{ board: b, text: b.error, kind: 'error' as const }] : []),
    ...b.warnings.map((text) => ({ board: b, text, kind: 'warning' as const })),
  ])

  return (
    <div className="board-bar">
      <div className="board-segments" role="group" aria-label="Jobs by board; press a board to hide or show its jobs">
        {boards.map((b) => (
          <button
            type="button"
            key={b.id}
            className={`segment ${b.status}`}
            style={{ flexGrow: b.status === 'done' && total > 0 ? Math.max(b.count / total, 0.04) * 100 : 4 }}
            aria-pressed={b.status === 'done' ? !hidden.has(b.id) : undefined}
            disabled={b.status !== 'done' || b.count === 0}
            onClick={() => onToggle(b.id)}
          >
            <span className="segment-fill" aria-hidden="true" />
            <span className="segment-label">
              <span className="segment-name">{b.name}</span>
              <span className="segment-count">{statusText(b)}</span>
            </span>
          </button>
        ))}
      </div>
      {notes.length > 0 && (
        <ul className="board-notes">
          {notes.map((n, i) => (
            <li key={i} className={n.kind}>
              <strong>{n.board.name}</strong>{' '}
              {n.kind === 'error' ? 'failed: ' : ''}
              {n.text}
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
