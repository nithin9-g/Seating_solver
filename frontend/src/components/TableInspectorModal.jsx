import React, { useMemo, useState } from 'react'
import {
  X,
  Lock,
  Unlock,
  Flame,
  Crown,
  Accessibility,
  AlertTriangle,
  ArrowRight,
  UserPlus,
  Move,
  Users,
  GripVertical,
} from 'lucide-react'
import { validateClientMove } from '../utils/validation'

export default function TableInspectorModal({
  table,
  tables,
  tablesById,
  assignments,
  rivalMap,
  occupants,
  guestsById,
  lastDiff,
  hasWarmZoneAlert,
  isBusy,
  onClose,
  onToggleLock,
  onConvertToWarmZone,
  onStartMove,
  onDragCancel,
  onQuickMoveGuest,
}) {
  const [isDraggingGuest, setIsDraggingGuest] = useState(false)

  // Compute valid destination tables per guest for instant inline dropdown move
  const validTargetsByGuest = useMemo(() => {
    if (!table || !tables) return {}
    const map = {}
    occupants.forEach((g) => {
      map[g.guestId] = tables.filter((t) => {
        if (t.tableId === table.tableId) return false
        const res = validateClientMove({
          movingGuestIds: [g.guestId],
          targetTable: t,
          tablesById,
          guestsById,
          assignments,
          rivalMap,
        })
        return res.valid
      })
    })
    return map
  }, [table, tables, occupants, tablesById, guestsById, assignments, rivalMap])

  if (!table) return null

  const movedIn = (lastDiff?.moved_guests || []).reduce((acc, m) => {
    if (m.toTable === table.tableId) acc[m.guestId] = m
    return acc
  }, {})
  const movedOut = (lastDiff?.moved_guests || []).filter((m) => m.fromTable === table.tableId)
  const addedHere = new Set(
    (lastDiff?.newly_seated || [])
      .filter((n) => n.toTable === table.tableId)
      .map((n) => n.guestId),
  )

  const canConvertWarm = table.zone !== 'warm_zone'

  // Group family counts at this table for 1-click "Move whole family" buttons
  const familyGroups = Object.values(
    occupants.reduce((acc, g) => {
      const fid = g.family_id || g.guestId
      if (!acc[fid]) {
        acc[fid] = { familyId: fid, familyName: g.family_name || g.name, guestIds: [] }
      }
      acc[fid].guestIds.push(g.guestId)
      return acc
    }, {}),
  )

  const initiateGuestMove = (g) => {
    onStartMove?.({
      label: g.name,
      guestIds: [g.guestId],
      fromTableId: table.tableId,
      isFamily: false,
      source: 'click',
    })
    onClose()
  }

  const initiateFamilyMove = (fg) => {
    onStartMove?.({
      label: `${fg.familyName} (${fg.guestIds.length} guests)`,
      guestIds: fg.guestIds,
      fromTableId: table.tableId,
      isFamily: true,
      source: 'click',
    })
    onClose()
  }

  return (
    <div
      className={`fixed inset-0 z-50 flex items-center justify-center bg-slate-950/80 p-4 backdrop-blur-sm transition-opacity ${
        isDraggingGuest ? 'pointer-events-none opacity-0' : 'opacity-100'
      }`}
      onClick={onClose}
    >
      <div
        className="w-full max-w-2xl overflow-hidden rounded-2xl border border-slate-700/80 bg-[#0d111b] shadow-2xl shadow-black/60"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div className="flex items-start justify-between gap-3 border-b border-slate-800 bg-slate-900/70 px-5 py-4">
          <div>
            <div className="flex items-center gap-2">
              <h3 className="text-base font-bold text-slate-50">
                {table.tableId} · {table.name}
              </h3>
              <span className="rounded-full border border-slate-700 bg-slate-800 px-2.5 py-0.5 text-[11px] font-medium text-slate-200">
                {table.zoneLabel}
              </span>
              {table.portable_heater_added && (
                <span className="inline-flex items-center gap-1 rounded-full bg-orange-500/20 px-2 py-0.5 text-[11px] font-semibold text-orange-300">
                  <Flame className="h-3 w-3" /> Portable Heater
                </span>
              )}
            </div>
            <p className="mt-1 text-xs text-slate-400">
              Occupancy: <strong className="text-slate-200">{occupants.length}/{table.capacity}</strong> seats ·{' '}
              {table.is_locked ? (
                <span className="text-emerald-300">Locked against future re-solves</span>
              ) : (
                <span className="text-slate-400">Unlocked (available for optimization)</span>
              )}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-800 hover:text-slate-100"
            aria-label="Close inspector"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Actions */}
        <div className="flex flex-wrap items-center gap-2 border-b border-slate-800/80 bg-slate-950/50 px-5 py-3">
          <button
            type="button"
            disabled={isBusy}
            onClick={() => onToggleLock(table.tableId, !table.is_locked)}
            className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-semibold transition-colors disabled:opacity-50 ${
              table.is_locked
                ? 'border-emerald-500/50 bg-emerald-500/15 text-emerald-200 hover:bg-emerald-500/25'
                : 'border-slate-700 bg-slate-800 text-slate-200 hover:border-slate-500'
            }`}
          >
            {table.is_locked ? <Lock className="h-3.5 w-3.5" /> : <Unlock className="h-3.5 w-3.5" />}
            {table.is_locked ? 'Unlock Table' : 'Lock Table'}
          </button>

          {canConvertWarm && (
            <button
              type="button"
              disabled={isBusy}
              onClick={() => onConvertToWarmZone(table.tableId)}
              className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-semibold transition-colors disabled:opacity-50 ${
                hasWarmZoneAlert
                  ? 'border-orange-400/70 bg-orange-500/25 text-orange-100 hover:bg-orange-500/35'
                  : 'border-orange-500/30 bg-orange-500/10 text-orange-300 hover:bg-orange-500/20'
              }`}
            >
              <Flame className="h-3.5 w-3.5" />
              Convert to Warm Zone (Add Heater)
            </button>
          )}
        </div>

        {/* Quick Move Family Chips */}
        {familyGroups.length > 0 && !table.is_locked && (
          <div className="flex flex-wrap items-center gap-1.5 border-b border-slate-800/70 bg-slate-950/35 px-5 py-2.5">
            <span className="mr-1 inline-flex items-center gap-1 text-[10px] font-semibold uppercase tracking-wider text-slate-400">
              <Users className="h-3 w-3" /> Move family:
            </span>
            {familyGroups.map((fg) => (
              <button
                key={fg.familyId}
                type="button"
                disabled={isBusy}
                onClick={() => initiateFamilyMove(fg)}
                className="inline-flex items-center gap-1 rounded-full border border-cyan-500/35 bg-cyan-500/10 px-2.5 py-0.5 text-[11px] font-medium text-cyan-200 transition-colors hover:bg-cyan-500/20 disabled:opacity-40"
                title={`Click to pick up all ${fg.guestIds.length} member(s) of ${fg.familyName} and drop on another table`}
              >
                <Move className="h-2.5 w-2.5" />
                {fg.familyName} ({fg.guestIds.length})
              </button>
            ))}
          </div>
        )}

        {/* Guest list */}
        <div className="max-h-[420px] space-y-2 overflow-y-auto px-5 py-4">
          {occupants.length === 0 ? (
            <p className="py-6 text-center text-xs text-slate-500">No guests seated at this table yet.</p>
          ) : (
            occupants.map((g) => {
              const rivalFamilies = [
                ...new Set(
                  (g.avoid_guest_ids || [])
                    .map((rid) => guestsById[rid]?.family_name)
                    .filter(Boolean),
                ),
              ]
              const moved = movedIn[g.guestId]
              const isNew = addedHere.has(g.guestId)

              return (
                <div
                  key={g.guestId}
                  draggable={!table.is_locked && !g.is_locked && !isBusy}
                  onDragStart={(e) => {
                    e.dataTransfer.effectAllowed = 'move'
                    e.dataTransfer.setData('text/plain', g.guestId)
                    setIsDraggingGuest(true)
                    onStartMove?.({
                      label: g.name,
                      guestIds: [g.guestId],
                      fromTableId: table.tableId,
                      isFamily: false,
                      source: 'drag',
                    })
                  }}
                  onDragEnd={() => {
                    setIsDraggingGuest(false)
                    onDragCancel?.()
                  }}
                  className={`flex flex-wrap items-center justify-between gap-2 rounded-xl border px-3.5 py-2.5 ${
                    isNew
                      ? 'border-amber-400/60 bg-amber-950/25'
                      : moved
                        ? 'border-cyan-500/50 bg-cyan-950/20'
                        : 'border-slate-800 bg-slate-900/70'
                  } ${!table.is_locked && !g.is_locked ? 'cursor-grab active:cursor-grabbing' : ''}`}
                >
                  <div className="flex min-w-0 items-center gap-2">
                    {!table.is_locked && !g.is_locked && (
                      <GripVertical className="h-3.5 w-3.5 shrink-0 text-slate-600" />
                    )}
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span className="text-xs font-semibold text-slate-100">{g.name}</span>
                        <span className="rounded bg-slate-800 px-1.5 py-0.5 text-[10px] font-medium text-slate-300">
                          {g.family_name}
                        </span>
                        <span className="text-[10px] text-slate-500">{g.guestId}</span>
                        {isNew && (
                          <span className="inline-flex items-center gap-0.5 rounded bg-amber-400/25 px-1.5 py-0.5 text-[10px] font-semibold text-amber-200">
                            <UserPlus className="h-2.5 w-2.5" /> Late RSVP
                          </span>
                        )}
                        {moved && (
                          <span className="inline-flex items-center gap-1 rounded bg-cyan-500/20 px-1.5 py-0.5 text-[10px] font-semibold text-cyan-200">
                            {moved.fromTable} <ArrowRight className="h-2.5 w-2.5" /> {moved.toTable}
                          </span>
                        )}
                      </div>
                      <p className="mt-0.5 text-[11px] text-slate-400">
                        {g.relation}
                        {rivalFamilies.length > 0 && (
                          <span className="ml-2 text-rose-300">
                            · Avoid: {rivalFamilies.join(', ')}
                          </span>
                        )}
                      </p>
                    </div>
                  </div>

                  <div className="flex flex-wrap items-center gap-1.5">
                    {g.wheelchair && (
                      <span className="inline-flex items-center gap-0.5 rounded-md bg-cyan-500/15 px-2 py-0.5 text-[10px] font-semibold text-cyan-300">
                        <Accessibility className="h-3 w-3" /> WC
                      </span>
                    )}
                    {g.elderly && (
                      <span className="inline-flex items-center gap-0.5 rounded-md bg-orange-500/15 px-2 py-0.5 text-[10px] font-semibold text-orange-300">
                        <Flame className="h-3 w-3" /> Elder
                      </span>
                    )}
                    {g.vip && (
                      <span className="inline-flex items-center gap-0.5 rounded-md bg-amber-500/15 px-2 py-0.5 text-[10px] font-semibold text-amber-300">
                        <Crown className="h-3 w-3" /> VIP
                      </span>
                    )}
                    {!table.is_locked && !g.is_locked && (validTargetsByGuest[g.guestId] || []).length > 0 && (
                      <select
                        value=""
                        disabled={isBusy}
                        onChange={(e) => {
                          const dest = e.target.value
                          if (dest) onQuickMoveGuest?.(g, dest)
                        }}
                        aria-label={`Move ${g.name} to table`}
                        className="ml-1 rounded-lg border border-slate-700 bg-slate-950 px-2 py-1 text-[10px] font-medium text-slate-200 focus:border-cyan-400/70 focus:outline-none disabled:opacity-35"
                      >
                        <option value="">Move to…</option>
                        {(validTargetsByGuest[g.guestId] || []).map((t) => (
                          <option key={t.tableId} value={t.tableId}>
                            {t.tableId} ({t.seat_guest_ids?.length || 0}/{t.capacity || 10} · {t.zoneLabel})
                          </option>
                        ))}
                      </select>
                    )}
                    <button
                      type="button"
                      disabled={isBusy || table.is_locked || g.is_locked}
                      onClick={() => initiateGuestMove(g)}
                      title={
                        table.is_locked
                          ? 'Unlock this table first to move guests'
                          : `Pick up ${g.name} and drop on another table`
                      }
                      className="inline-flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-800/90 px-2 py-1 text-[10px] font-semibold text-slate-200 transition-colors hover:border-cyan-400/60 hover:text-cyan-200 disabled:opacity-35"
                    >
                      <Move className="h-3 w-3" />
                      Pick
                    </button>
                  </div>
                </div>
              )
            })
          )}

          {movedOut.length > 0 && (
            <div className="mt-3 rounded-xl border border-slate-700/70 bg-slate-950/60 p-3">
              <p className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-amber-300">
                <AlertTriangle className="h-3.5 w-3.5" /> Relocated Out During Latest Re-Solve
              </p>
              <ul className="mt-1.5 space-y-1 text-xs text-slate-300">
                {movedOut.map((m) => (
                  <li key={m.guestId} className="flex items-center gap-1.5">
                    <span>{m.name}:</span>
                    <span className="font-mono text-slate-400">{m.fromTable}</span>
                    <ArrowRight className="h-3 w-3 text-amber-400" />
                    <span className="font-mono font-semibold text-amber-300">{m.toTable}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
