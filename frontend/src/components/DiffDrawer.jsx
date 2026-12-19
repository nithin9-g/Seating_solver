import React, { useState } from 'react'
import {
  X,
  GitCompareArrows,
  ArrowRight,
  RotateCcw,
  Copy,
  Check,
  UserPlus,
  Loader2,
} from 'lucide-react'
import { buildWhatsAppUpdateText } from '../utils/validation'

function DeltaStat({ label, before, after, suffix = '', invert = false }) {
  const b = Number(before ?? 0)
  const a = Number(after ?? 0)
  const diff = +(a - b).toFixed(1)
  const good = invert ? diff <= 0 : diff >= 0
  const tone =
    diff === 0
      ? 'text-slate-400'
      : good
        ? 'text-emerald-300'
        : 'text-rose-300'

  return (
    <div className="rounded-xl border border-slate-800 bg-slate-950/70 px-3 py-2.5">
      <p className="text-[10px] font-semibold uppercase tracking-wider text-slate-500">{label}</p>
      <div className="mt-1 flex items-center gap-1.5 text-xs font-semibold tabular-nums">
        <span className="text-slate-400">
          {before ?? '—'}
          {suffix}
        </span>
        <ArrowRight className="h-3 w-3 text-slate-600" />
        <span className="text-slate-50">
          {after ?? '—'}
          {suffix}
        </span>
        {diff !== 0 && (
          <span className={`ml-auto text-[10px] font-bold ${tone}`}>
            {diff > 0 ? `+${diff}` : diff}
          </span>
        )}
      </div>
    </div>
  )
}

export default function DiffDrawer({
  isOpen,
  lastDiff,
  hasPreviousSnapshot,
  previousSnapshotSummary,
  currentMetrics,
  isBusy,
  onClose,
  onRevert,
}) {
  const [copied, setCopied] = useState(false)

  if (!isOpen) return null

  const moved = lastDiff?.moved_guests || []
  const added = lastDiff?.newly_seated || []
  const modTables = lastDiff?.modified_table_ids || []
  const prevM = lastDiff?.previous_metrics || previousSnapshotSummary || {}
  const nextM = lastDiff?.new_metrics || currentMetrics || {}

  const handleCopy = async () => {
    const text = buildWhatsAppUpdateText(lastDiff)
    try {
      await navigator.clipboard.writeText(text)
    } catch {
      const ta = document.createElement('textarea')
      ta.value = text
      document.body.appendChild(ta)
      ta.select()
      document.execCommand('copy')
      document.body.removeChild(ta)
    }
    setCopied(true)
    setTimeout(() => setCopied(false), 2000)
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/80 p-4 backdrop-blur-sm"
      onClick={onClose}
    >
      <div
        className="w-full max-w-2xl overflow-hidden rounded-2xl border border-slate-700/80 bg-[#0d111b] shadow-2xl shadow-black/60"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-start justify-between gap-3 border-b border-slate-800 bg-slate-900/70 px-5 py-4">
          <div>
            <h3 className="flex items-center gap-2 text-base font-bold text-slate-50">
              <GitCompareArrows className="h-4 w-4 text-cyan-400" />
              Before / After Seating Diff
            </h3>
            <p className="mt-0.5 text-xs text-slate-400">
              Mode: <strong className="text-slate-200">{lastDiff?.mode || 'NONE'}</strong> ·{' '}
              {modTables.length} table(s) touched
              {modTables.length > 0 && ` (${modTables.slice(0, 8).join(', ')}${modTables.length > 8 ? '…' : ''})`}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-800 hover:text-slate-100"
            aria-label="Close diff"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="max-h-[75vh] space-y-4 overflow-y-auto px-5 py-4">
          {/* Before / After KPI Comparison */}
          <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-4">
            <DeltaStat
              label="Harmony"
              before={prevM.harmonyScore}
              after={nextM.harmonyScore}
            />
            <DeltaStat
              label="Seated"
              before={prevM.seatedCount}
              after={nextM.seatedCount}
            />
            <DeltaStat
              label="Split Families"
              before={prevM.splitFamilies}
              after={nextM.splitFamilies}
              invert
            />
            <DeltaStat
              label="Hard Violations"
              before={prevM.hardViolations}
              after={nextM.hardViolations}
              invert
            />
          </div>

          {/* Split Columns: Moved Guests vs Newly Seated */}
          <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
            <div className="rounded-xl border border-amber-500/25 bg-amber-950/15 p-3">
              <p className="mb-2 text-[11px] font-bold uppercase tracking-wider text-amber-200">
                Moved Guests ({moved.length})
              </p>
              {moved.length === 0 ? (
                <p className="py-4 text-center text-xs text-slate-500">No existing guests shifted.</p>
              ) : (
                <div className="max-h-56 space-y-1.5 overflow-y-auto pr-1">
                  {moved.map((m) => (
                    <div
                      key={`${m.guestId}-${m.toTable}`}
                      className="flex items-center justify-between gap-2 rounded-lg border border-amber-500/25 bg-slate-950/70 px-2.5 py-1.5 text-xs"
                    >
                      <span className="truncate text-slate-100">{m.name}</span>
                      <span className="flex shrink-0 items-center gap-1 font-mono text-[11px]">
                        <span className="text-slate-400">{m.fromTable}</span>
                        <ArrowRight className="h-3 w-3 text-amber-400" />
                        <strong className="text-amber-200">{m.toTable}</strong>
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div className="rounded-xl border border-emerald-500/25 bg-emerald-950/15 p-3">
              <p className="mb-2 flex items-center gap-1 text-[11px] font-bold uppercase tracking-wider text-emerald-200">
                <UserPlus className="h-3.5 w-3.5" />
                Newly Seated ({added.length})
              </p>
              {added.length === 0 ? (
                <p className="py-4 text-center text-xs text-slate-500">No new guests added.</p>
              ) : (
                <div className="max-h-56 space-y-1.5 overflow-y-auto pr-1">
                  {added.map((g) => (
                    <div
                      key={g.guestId}
                      className="flex items-center justify-between gap-2 rounded-lg border border-emerald-500/25 bg-slate-950/70 px-2.5 py-1.5 text-xs"
                    >
                      <span className="truncate text-slate-100">{g.name}</span>
                      <span className="shrink-0 rounded bg-emerald-500/20 px-1.5 py-0.5 font-mono text-[11px] font-semibold text-emerald-200">
                        {g.toTable}
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-800 pt-3">
            <button
              type="button"
              disabled={moved.length === 0 && added.length === 0}
              onClick={handleCopy}
              className="inline-flex items-center gap-1.5 rounded-xl border border-slate-700 bg-slate-800 px-3.5 py-2 text-xs font-semibold text-slate-200 hover:border-cyan-400/50 hover:text-cyan-200 disabled:opacity-40"
            >
              {copied ? <Check className="h-3.5 w-3.5 text-emerald-400" /> : <Copy className="h-3.5 w-3.5" />}
              {copied ? 'Copied WhatsApp Text' : 'Copy WhatsApp Updates'}
            </button>

            <div className="flex items-center gap-2">
              {hasPreviousSnapshot && (
                <button
                  type="button"
                  disabled={isBusy}
                  onClick={async () => {
                    const ok = await onRevert()
                    if (ok) onClose()
                  }}
                  className="inline-flex items-center gap-1.5 rounded-xl border border-rose-500/50 bg-rose-500/15 px-3.5 py-2 text-xs font-bold text-rose-200 hover:bg-rose-500/25 disabled:opacity-40"
                >
                  {isBusy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <RotateCcw className="h-3.5 w-3.5" />}
                  Revert this re-solve
                </button>
              )}
              <button
                type="button"
                onClick={onClose}
                className="rounded-xl bg-slate-100 px-4 py-2 text-xs font-bold text-slate-950 hover:bg-white"
              >
                Done
              </button>
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}
