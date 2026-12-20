import React, { useRef, useState } from 'react'
import {
  Database,
  Wand2,
  MessageSquarePlus,
  Flame,
  AlertTriangle,
  Copy,
  Check,
  ArrowRight,
  UserPlus,
  Loader2,
  ShieldAlert,
  Upload,
  Download,
  Plus,
  ScanSearch,
  GitCompareArrows,
  RotateCcw,
} from 'lucide-react'
import { buildWhatsAppUpdateText } from '../utils/validation'

const EXAMPLE_RSVP =
  'Sharma ji + 5 extra family members arriving late (6 total), 2 elders need heater, keep away from Verma ji'

export default function ControlPanel({
  metrics,
  lastDiff,
  rsvpMessage,
  familyCount,
  hasPreviousSnapshot,
  onRsvpChange,
  onRequestSeed,
  onSolve,
  onParsePreviewRsvp,
  onConvertZone,
  onImportCsv,
  onDownloadSampleCsv,
  onOpenAddFamily,
  onOpenDiff,
  onRevertDiff,
  busyAction,
  hasData,
  hasCustomCsv,
  sourceFileName,
}) {
  const [copied, setCopied] = useState(false)
  const fileInputRef = useRef(null)
  const m = metrics || {}
  const seated = m.seatedCount ?? 0
  const totalGuests = m.totalGuests ?? 0
  const capacity = m.totalCapacity ?? 0
  const fillPct = capacity > 0 ? Math.min(100, Math.round((Math.max(seated, totalGuests) / capacity) * 100)) : 0

  const conflictAlerts = m.conflictAlerts || []
  const movedGuests = lastDiff?.moved_guests || []
  const newlySeated = lastDiff?.newly_seated || []
  const violationDetails = m.violationDetails || []
  const onboardingWarnings =
    lastDiff?.import_summary?.warnings || lastDiff?.added_family?.warnings || []

  const handleFileChange = async (e) => {
    const file = e.target.files?.[0]
    e.target.value = ''
    if (!file) return
    const text = await file.text()
    onImportCsv(text, file.name)
  }

  const handleCopyMessages = async () => {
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
    <aside className="flex flex-col gap-3.5">
      {/* 1. Dataset & Capacity Card */}
      <div className="rounded-2xl border border-slate-800 bg-slate-900/80 p-4 backdrop-blur-sm">
        <div className="flex items-center justify-between">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-200">
            1. Guest List & Solver
          </h2>
          <span className="text-[11px] font-semibold tabular-nums text-amber-300">
            {totalGuests} / {capacity} seats
          </span>
        </div>

        {/* Capacity meter */}
        <div className="mt-2.5 h-2 w-full overflow-hidden rounded-full bg-slate-800">
          <div
            className={`h-full rounded-full transition-all duration-500 ${
              fillPct > 98
                ? 'bg-rose-500'
                : fillPct >= 95
                  ? 'bg-amber-400'
                  : 'bg-emerald-400'
            }`}
            style={{ width: `${fillPct}%` }}
          />
        </div>
        <p className="mt-1.5 flex items-center justify-between text-[11px] text-slate-400">
          <span>{hasData ? `${familyCount || 0} families loaded` : 'No guest data loaded'}</span>
          <span className="font-medium text-slate-300">{capacity - totalGuests} buffer</span>
        </p>

        {/* Compact Family-Level Guest Input */}
        <div className="mt-3 rounded-xl border border-slate-800/90 bg-slate-950/60 p-2.5">
          <div className="mb-2 flex items-center justify-between">
            <span className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
              Guest Input (By Family)
            </span>
            <button
              type="button"
              onClick={onDownloadSampleCsv}
              className="inline-flex items-center gap-1 text-[10px] font-semibold text-cyan-300 transition-colors hover:text-cyan-200"
            >
              <Download className="h-3 w-3" />
              Download Sample CSV
            </button>
          </div>

          <input
            ref={fileInputRef}
            type="file"
            accept=".csv,text/csv"
            onChange={handleFileChange}
            className="hidden"
          />

          <div className="grid grid-cols-2 gap-1.5">
            <button
              type="button"
              disabled={!!busyAction}
              onClick={() => fileInputRef.current?.click()}
              className="inline-flex items-center justify-center gap-1.5 rounded-lg border border-cyan-500/40 bg-cyan-500/10 px-2.5 py-2 text-[11px] font-semibold text-cyan-200 transition-colors hover:bg-cyan-500/20 disabled:opacity-50"
            >
              {busyAction === 'csv' ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <Upload className="h-3.5 w-3.5" />
              )}
              Upload CSV
            </button>
            <button
              type="button"
              disabled={!!busyAction}
              onClick={onOpenAddFamily}
              className="inline-flex items-center justify-center gap-1.5 rounded-lg border border-emerald-500/40 bg-emerald-500/10 px-2.5 py-2 text-[11px] font-semibold text-emerald-200 transition-colors hover:bg-emerald-500/20 disabled:opacity-50"
            >
              {busyAction === 'add-family' ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <Plus className="h-3.5 w-3.5" />
              )}
              Add Family
            </button>
          </div>

          {hasCustomCsv && (
            <p className="mt-2 truncate text-[10px] text-cyan-300/90" title={sourceFileName || 'Uploaded CSV'}>
              CSV saved: <span className="font-semibold">{sourceFileName || 'Uploaded CSV'}</span>{' '}
              (reloads on Load guest data)
            </p>
          )}

          {onboardingWarnings.length > 0 && (
            <div className="mt-2 rounded-lg border border-amber-500/35 bg-amber-950/25 px-2.5 py-1.5 text-[10px] text-amber-200">
              {onboardingWarnings.map((w, i) => (
                <p key={i}>⚠ {w}</p>
              ))}
            </div>
          )}
        </div>

        <div className="mt-2.5 grid grid-cols-1 gap-2">
          <button
            type="button"
            disabled={!!busyAction}
            onClick={onRequestSeed}
            className="inline-flex w-full items-center justify-center gap-2 rounded-xl border border-slate-700 bg-slate-950/75 px-3.5 py-2 text-[11px] font-semibold text-slate-200 transition-colors hover:border-amber-400/50 hover:text-amber-200 disabled:opacity-50"
          >
            {busyAction === 'seed' ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <Database className="h-3.5 w-3.5 text-amber-300" />
            )}
            Load guest data
          </button>

          {hasData && seated === 0 && (
            <p className="rounded-lg border border-amber-500/30 bg-amber-950/25 px-2.5 py-1.5 text-[11px] text-amber-200">
              {totalGuests} guests staged on empty tables ({seated}/{capacity}). Press{' '}
              <strong>Run Auto-Solver</strong> to arrange guests.
            </p>
          )}

          <button
            type="button"
            disabled={!!busyAction || !hasData}
            onClick={onSolve}
            className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-amber-500 to-orange-500 px-3.5 py-2.5 text-xs font-bold text-slate-950 shadow-lg shadow-amber-500/20 transition-all hover:from-amber-400 hover:to-orange-400 disabled:opacity-40"
          >
            {busyAction === 'solve' ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <Wand2 className="h-4 w-4" />
            )}
            Run Auto-Solver
          </button>
        </div>
      </div>

      {/* 2. WhatsApp Late RSVP Box */}
      <div className="rounded-2xl border border-slate-800 bg-slate-900/80 p-4 backdrop-blur-sm">
        <div className="flex items-center justify-between gap-2">
          <h2 className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-slate-200">
            <MessageSquarePlus className="h-3.5 w-3.5 text-emerald-400" />
            2. WhatsApp Late RSVP
          </h2>
          <button
            type="button"
            onClick={() => onRsvpChange(EXAMPLE_RSVP)}
            className="rounded-full border border-slate-700 bg-slate-800/80 px-2 py-0.5 text-[10px] font-medium text-cyan-300 transition-colors hover:border-cyan-400/50 hover:text-cyan-200"
          >
            Try example
          </button>
        </div>

        <textarea
          rows={3}
          value={rsvpMessage}
          onChange={(e) => onRsvpChange(e.target.value)}
          className="mt-2.5 w-full resize-none rounded-xl border border-slate-700/80 bg-slate-950/90 p-2.5 text-xs leading-relaxed text-slate-100 placeholder:text-slate-500 focus:border-amber-400/70 focus:outline-none focus:ring-2 focus:ring-amber-400/20"
          placeholder='e.g. "Sharma ji + 5 extra family members (6 total), 2 elders need heater, keep away from Verma ji"'
        />

        <button
          type="button"
          disabled={!!busyAction || seated === 0 || !rsvpMessage.trim()}
          onClick={onParsePreviewRsvp}
          className="mt-2.5 inline-flex w-full items-center justify-center gap-2 rounded-xl border border-amber-400/60 bg-amber-500/20 px-3.5 py-2.5 text-xs font-bold text-amber-200 transition-colors hover:bg-amber-500/30 disabled:opacity-40"
        >
          {busyAction === 'parse' ? (
            <Loader2 className="h-4 w-4 animate-spin" />
          ) : busyAction === 'late' ? (
            <UserPlus className="h-4 w-4 animate-pulse" />
          ) : (
            <ScanSearch className="h-4 w-4" />
          )}
          Parse &amp; Preview RSVP
        </button>

        {lastDiff?.parsed_summary && (
          <div className="mt-2.5 rounded-lg border border-slate-800 bg-slate-950/70 p-2 text-[11px] text-slate-300">
            <p className="font-semibold text-emerald-300">
              Parsed ({lastDiff.parsed_summary.parser_engine}):
            </p>
            <p className="mt-0.5 text-slate-400">
              {lastDiff.parsed_summary.primary_family} (+{lastDiff.parsed_summary.total_guests}) ·{' '}
              Elders: {lastDiff.parsed_summary.elderly_count} · Avoid:{' '}
              {lastDiff.parsed_summary.matched_rival_families?.join(', ') || 'None'}
            </p>
          </div>
        )}
      </div>

      {/* 3. Conflict Alerts & Quick Actions */}
      {conflictAlerts.length > 0 && (
        <div className="space-y-2">
          {conflictAlerts.map((alert) => {
            const isError = alert.severity === 'error'
            return (
              <div
                key={alert.id}
                className={`rounded-2xl border p-3.5 ${
                  isError
                    ? 'border-rose-500/50 bg-rose-950/35'
                    : 'border-orange-500/50 bg-orange-950/30'
                }`}
              >
                <div className="flex items-start gap-2.5">
                  {isError ? (
                    <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-rose-400" />
                  ) : (
                    <Flame className="mt-0.5 h-4 w-4 shrink-0 text-orange-400" />
                  )}
                  <div className="min-w-0 flex-1">
                    <p
                      className={`text-xs font-bold uppercase tracking-wider ${
                        isError ? 'text-rose-200' : 'text-orange-200'
                      }`}
                    >
                      {isError ? 'Hard Conflict Alert' : 'Conflict Alert · Portable Heater'}
                    </p>
                    <p className="mt-1 text-xs leading-relaxed text-slate-200">{alert.message}</p>
                    {alert.recommendedTableId && (
                      <button
                        type="button"
                        disabled={!!busyAction}
                        onClick={() => onConvertZone(alert.recommendedTableId)}
                        className="mt-2.5 inline-flex items-center gap-1.5 rounded-lg border border-orange-400/60 bg-orange-500/25 px-3 py-1.5 text-[11px] font-bold text-orange-100 transition-colors hover:bg-orange-500/35 disabled:opacity-50"
                      >
                        <Flame className="h-3.5 w-3.5" />
                        {alert.actionLabel || `Convert ${alert.recommendedTableId} to Warm Zone`}
                      </button>
                    )}
                  </div>
                </div>
              </div>
            )
          })}
        </div>
      )}

      {/* Explicit hard violations list if impossible locks triggered */}
      {violationDetails.length > 0 && (
        <div className="rounded-2xl border border-rose-500/40 bg-rose-950/25 p-3">
          <p className="flex items-center gap-1.5 text-[11px] font-semibold text-rose-200">
            <AlertTriangle className="h-3.5 w-3.5" /> Violation Details
          </p>
          <ul className="mt-1.5 max-h-28 space-y-1 overflow-y-auto text-[11px] text-rose-100/90">
            {violationDetails.map((v, i) => (
              <li key={i}>• {v.message}</li>
            ))}
          </ul>
        </div>
      )}

      {/* 4. Move Diff & WhatsApp Alert Panel */}
      <div className="rounded-2xl border border-slate-800 bg-slate-900/80 p-4 backdrop-blur-sm">
        <div className="flex items-center justify-between gap-2">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-200">
            3. Move Diff &amp; Updates
          </h2>
          <button
            type="button"
            disabled={movedGuests.length === 0 && newlySeated.length === 0}
            onClick={handleCopyMessages}
            className="inline-flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-800 px-2.5 py-1 text-[11px] font-semibold text-slate-200 transition-colors hover:border-cyan-400/60 hover:text-cyan-200 disabled:opacity-40"
          >
            {copied ? (
              <>
                <Check className="h-3 w-3 text-emerald-400" /> Copied
              </>
            ) : (
              <>
                <Copy className="h-3 w-3" /> Copy Messages
              </>
            )}
          </button>
        </div>

        {(hasPreviousSnapshot || movedGuests.length > 0 || newlySeated.length > 0) && (
          <div className="mt-2 flex items-center gap-1.5">
            <button
              type="button"
              onClick={onOpenDiff}
              className="inline-flex flex-1 items-center justify-center gap-1.5 rounded-lg border border-cyan-500/35 bg-cyan-500/10 px-2.5 py-1.5 text-[11px] font-semibold text-cyan-200 transition-colors hover:bg-cyan-500/20"
            >
              <GitCompareArrows className="h-3.5 w-3.5" />
              Before / After Diff
            </button>
            {hasPreviousSnapshot && (
              <button
                type="button"
                disabled={!!busyAction}
                onClick={onRevertDiff}
                className="inline-flex items-center justify-center gap-1 rounded-lg border border-rose-500/40 bg-rose-500/10 px-2.5 py-1.5 text-[11px] font-semibold text-rose-200 transition-colors hover:bg-rose-500/20 disabled:opacity-40"
                title="Revert the most recent solve or late RSVP"
              >
                <RotateCcw className="h-3 w-3" />
                Revert
              </button>
            )}
          </div>
        )}

        <div className="mt-2.5 max-h-56 space-y-1.5 overflow-y-auto pr-1">
          {newlySeated.length === 0 && movedGuests.length === 0 ? (
            <p className="py-4 text-center text-[11px] text-slate-500">
              Move diffs and WhatsApp update messages will appear here after running a Late RSVP re-solve.
            </p>
          ) : (
            <>
              {movedGuests.map((item) => (
                <div
                  key={item.guestId}
                  className="flex items-center justify-between gap-2 rounded-lg border border-amber-500/30 bg-amber-950/20 px-2.5 py-1.5 text-[11px]"
                >
                  <span className="truncate font-medium text-slate-100">{item.name}</span>
                  <span className="flex shrink-0 items-center gap-1 font-mono text-amber-200">
                    {item.fromTable}
                    <ArrowRight className="h-3 w-3" />
                    <strong>{item.toTable}</strong>
                  </span>
                </div>
              ))}
              {newlySeated.map((item) => (
                <div
                  key={item.guestId}
                  className="flex items-center justify-between gap-2 rounded-lg border border-emerald-500/30 bg-emerald-950/20 px-2.5 py-1.5 text-[11px]"
                >
                  <span className="truncate font-medium text-slate-100">{item.name}</span>
                  <span className="shrink-0 rounded bg-emerald-500/20 px-1.5 py-0.5 font-mono font-semibold text-emerald-200">
                    NEW → {item.toTable}
                  </span>
                </div>
              ))}
            </>
          )}
        </div>
      </div>
    </aside>
  )
}
