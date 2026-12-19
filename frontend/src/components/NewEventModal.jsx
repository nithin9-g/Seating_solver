import React, { useEffect, useMemo, useState } from 'react'
import { X, CalendarPlus, Loader2, LayoutGrid, Users } from 'lucide-react'

function previewZoneCounts(tableCount) {
  const total = Math.max(1, Number(tableCount) || 1)
  if (total === 40) {
    return { stage_view: 8, warm_zone: 7, accessible: 4, general: 21 }
  }
  let stage = Math.max(total >= 2 ? 1 : 0, Math.round(total * 0.2))
  let warm = Math.max(total >= 3 ? 1 : 0, Math.round(total * 0.175))
  let acc = Math.max(total >= 4 ? 1 : 0, Math.round(total * 0.1))
  while (stage + warm + acc > total) {
    if (acc > (total >= 4 ? 1 : 0)) acc -= 1
    else if (warm > (total >= 3 ? 1 : 0)) warm -= 1
    else if (stage > 0) stage -= 1
    else break
  }
  const general = Math.max(0, total - stage - warm - acc)
  return { stage_view: stage, warm_zone: warm, accessible: acc, general }
}

export default function NewEventModal({ isOpen, isBusy, onClose, onSubmit }) {
  const [name, setName] = useState('')
  const [tableCount, setTableCount] = useState(20)
  const [seatsPerTable, setSeatsPerTable] = useState(10)
  const [localError, setLocalError] = useState('')

  useEffect(() => {
    if (isOpen) {
      setName('')
      setTableCount(20)
      setSeatsPerTable(10)
      setLocalError('')
    }
  }, [isOpen])

  const parsedTables = Number(tableCount)
  const parsedSeats = Number(seatsPerTable)
  const totalSeats =
    Number.isFinite(parsedTables) && Number.isFinite(parsedSeats) && parsedTables > 0 && parsedSeats > 0
      ? Math.floor(parsedTables) * Math.floor(parsedSeats)
      : 0

  const zonePreview = useMemo(
    () => previewZoneCounts(Number.isFinite(parsedTables) && parsedTables >= 1 ? Math.floor(parsedTables) : 1),
    [parsedTables],
  )

  if (!isOpen) return null

  const handleSubmit = async (e) => {
    e.preventDefault()
    const trimmed = name.trim()
    if (!trimmed) {
      setLocalError('Please enter an event name.')
      return
    }
    if (!Number.isInteger(parsedTables) || parsedTables < 1 || parsedTables > 200) {
      setLocalError('Tables must be a whole number between 1 and 200.')
      return
    }
    if (!Number.isInteger(parsedSeats) || parsedSeats < 2 || parsedSeats > 24) {
      setLocalError('Seats/Table must be a whole number between 2 and 24.')
      return
    }
    setLocalError('')
    const ok = await onSubmit({
      name: trimmed,
      tableCount: parsedTables,
      seatsPerTable: parsedSeats,
    })
    if (ok) onClose()
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/80 p-4 backdrop-blur-sm"
      onClick={onClose}
    >
      <div
        className="w-full max-w-md overflow-hidden rounded-2xl border border-slate-700/80 bg-[#0d111b] shadow-2xl shadow-black/60"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-start justify-between gap-3 border-b border-slate-800 bg-slate-900/70 px-5 py-4">
          <div>
            <h3 className="flex items-center gap-2 text-base font-bold text-slate-50">
              <CalendarPlus className="h-4 w-4 text-amber-400" />
              New Event
            </h3>
            <p className="mt-0.5 text-xs text-slate-400">
              Creates an isolated floor plan with proportionally distributed zones.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-800 hover:text-slate-100"
            aria-label="Close modal"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="space-y-4 px-5 py-4">
          {localError && (
            <div className="rounded-lg border border-rose-500/40 bg-rose-950/35 px-3 py-2 text-xs text-rose-200">
              {localError}
            </div>
          )}

          <div>
            <label
              htmlFor="new-event-name"
              className="mb-1.5 block text-xs font-medium text-slate-300"
            >
              Event Name <span className="text-rose-400">*</span>
            </label>
            <input
              id="new-event-name"
              type="text"
              autoFocus
              maxLength={80}
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder='e.g., "Sangeet Night" or "Reception"'
              className="w-full rounded-xl border border-slate-700 bg-slate-950/90 px-3 py-2.5 text-xs text-slate-100 placeholder:text-slate-500 focus:border-amber-400/70 focus:outline-none focus:ring-2 focus:ring-amber-400/20"
            />
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label
                htmlFor="new-event-tables"
                className="mb-1.5 flex items-center gap-1.5 text-xs font-medium text-slate-300"
              >
                <LayoutGrid className="h-3.5 w-3.5 text-cyan-400" />
                Tables
              </label>
              <input
                id="new-event-tables"
                type="number"
                min={1}
                max={200}
                step={1}
                value={tableCount}
                onChange={(e) => setTableCount(e.target.value)}
                className="w-full rounded-xl border border-slate-700 bg-slate-950/90 px-3 py-2.5 text-xs font-semibold tabular-nums text-slate-100 focus:border-amber-400/70 focus:outline-none focus:ring-2 focus:ring-amber-400/20"
              />
            </div>

            <div>
              <label
                htmlFor="new-event-seats"
                className="mb-1.5 flex items-center gap-1.5 text-xs font-medium text-slate-300"
              >
                <Users className="h-3.5 w-3.5 text-amber-400" />
                Seats/Table
              </label>
              <input
                id="new-event-seats"
                type="number"
                min={2}
                max={24}
                step={1}
                value={seatsPerTable}
                onChange={(e) => setSeatsPerTable(e.target.value)}
                className="w-full rounded-xl border border-slate-700 bg-slate-950/90 px-3 py-2.5 text-xs font-semibold tabular-nums text-slate-100 focus:border-amber-400/70 focus:outline-none focus:ring-2 focus:ring-amber-400/20"
              />
            </div>
          </div>

          <div className="rounded-xl border border-slate-800 bg-slate-950/70 px-3 py-2.5 text-[11px] text-slate-300">
            <div className="flex items-center justify-between">
              <span className="text-slate-400">Total Capacity</span>
              <span className="font-bold tabular-nums text-amber-300">{totalSeats} seats</span>
            </div>
            <div className="mt-1.5 flex flex-wrap gap-1.5 text-[10px] text-slate-400">
              <span className="rounded bg-amber-500/15 px-1.5 py-0.5 text-amber-200">
                VIP: {zonePreview.stage_view}
              </span>
              <span className="rounded bg-orange-500/15 px-1.5 py-0.5 text-orange-200">
                Warm: {zonePreview.warm_zone}
              </span>
              <span className="rounded bg-cyan-500/15 px-1.5 py-0.5 text-cyan-200">
                Access: {zonePreview.accessible}
              </span>
              <span className="rounded bg-slate-800 px-1.5 py-0.5 text-slate-300">
                General: {zonePreview.general}
              </span>
            </div>
          </div>

          <div className="flex items-center justify-end gap-2 border-t border-slate-800 pt-3">
            <button
              type="button"
              onClick={onClose}
              disabled={isBusy}
              className="rounded-xl border border-slate-700 bg-slate-800 px-4 py-2 text-xs font-semibold text-slate-200 hover:bg-slate-700 disabled:opacity-50"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={isBusy}
              className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-amber-500 to-orange-500 px-4 py-2 text-xs font-bold text-slate-950 shadow-lg shadow-amber-500/20 hover:from-amber-400 hover:to-orange-400 disabled:opacity-50"
            >
              {isBusy && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
              Create Event
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}
