import React, { useState } from 'react'
import { Lock, Unlock, Flame, Crown, Accessibility, Users, AlertTriangle, GripVertical } from 'lucide-react'
import { getGuestPipMeta } from '../utils/validation'

const ZONE_SECTIONS = [
  {
    zone: 'stage_view',
    title: 'Stage View / VIP Zone',
    subtitle: 'Front stage priority seating',
    icon: Crown,
    accent: 'text-amber-300 border-amber-500/30 bg-amber-500/10',
  },
  {
    zone: 'warm_zone',
    title: 'Warm / Heater Zone',
    subtitle: 'Heated comfort seating for elders',
    icon: Flame,
    accent: 'text-orange-300 border-orange-500/30 bg-orange-500/10',
  },
  {
    zone: 'accessible',
    title: 'Wheelchair Accessible Zone',
    subtitle: 'Step-free ramp access (hard constraint)',
    icon: Accessibility,
    accent: 'text-cyan-300 border-cyan-500/30 bg-cyan-500/10',
  },
  {
    zone: 'general',
    title: 'General Hall',
    subtitle: 'Standard banquet seating',
    icon: Users,
    accent: 'text-slate-300 border-slate-700 bg-slate-800/70',
  },
]

export function SeatPipLegend() {
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 rounded-xl border border-slate-800/90 bg-slate-900/60 px-3 py-2 text-[11px] text-slate-300">
      <span className="font-semibold uppercase tracking-wider text-slate-400">Seat Key:</span>
      <span className="inline-flex items-center gap-1.5">
        <span className="inline-block h-2.5 w-2.5 rounded-[2px] bg-cyan-400 ring-1 ring-cyan-200/60" />
        Wheelchair
      </span>
      <span className="inline-flex items-center gap-1.5">
        <span className="inline-block h-2 w-2 rotate-45 rounded-[1px] bg-orange-400" />
        Elder
      </span>
      <span className="inline-flex items-center gap-1.5">
        <span className="inline-block h-2.5 w-2.5 rounded-full bg-amber-300 ring-1 ring-amber-100" />
        VIP
      </span>
      <span className="inline-flex items-center gap-1.5">
        <span className="inline-block h-2.5 w-2.5 rounded-full bg-emerald-400 ring-1 ring-emerald-200" />
        Late RSVP
      </span>
      <span className="inline-flex items-center gap-1.5">
        <span className="inline-block h-2.5 w-2.5 rounded-full bg-slate-400/80" />
        Standard
      </span>
      <span className="inline-flex items-center gap-1.5 text-slate-400">
        <span className="inline-block h-2.5 w-2.5 rounded-full border border-dashed border-slate-600 bg-slate-800" />
        Empty
      </span>
    </div>
  )
}

function TableCard({
  table,
  occupants,
  isModified,
  isSearchMatch,
  isDimmed,
  hasViolation,
  isRecommendedConvert,
  dropState,
  onSelect,
  onToggleLock,
  onStartMove,
  onDragCancel,
  onDropOnTable,
  isDragActive,
}) {
  const [hovered, setHovered] = useState(false)
  const fill = occupants.length
  const cap = table.capacity || 10
  const elderlyCount = occupants.filter((g) => g.elderly).length
  const wcCount = occupants.filter((g) => g.wheelchair).length
  const vipCount = occupants.filter((g) => g.vip).length

  // Group occupants by family so users can drag families directly between table cards
  const familyChips = Object.values(
    occupants.reduce((acc, g) => {
      const fid = g.family_id || g.guestId
      if (!acc[fid]) {
        acc[fid] = { familyId: fid, familyName: g.family_name || g.name, guestIds: [] }
      }
      acc[fid].guestIds.push(g.guestId)
      return acc
    }, {}),
  )

  let cardStyle = 'border-slate-800 bg-slate-900/90 hover:border-slate-600'
  if (isDragActive && dropState) {
    if (dropState.isSameTable) {
      cardStyle = 'border-slate-600 bg-slate-900/70 opacity-60'
    } else if (dropState.valid) {
      cardStyle = hovered
        ? 'border-emerald-300 bg-emerald-950/45 shadow-[0_0_0_2px_rgba(52,211,153,0.95),0_0_22px_rgba(16,185,129,0.45)]'
        : 'border-emerald-500/70 bg-emerald-950/25'
    } else {
      cardStyle = hovered
        ? 'border-rose-400 bg-rose-950/45 shadow-glow-rose'
        : 'border-rose-500/50 bg-rose-950/20'
    }
  } else if (hasViolation) {
    cardStyle = 'border-rose-500/80 bg-rose-950/35 shadow-glow-rose'
  } else if (isSearchMatch) {
    cardStyle = 'border-cyan-400 bg-cyan-950/30 shadow-glow-cyan'
  } else if (isModified) {
    cardStyle = 'border-amber-400/90 bg-amber-950/25 shadow-glow-gold'
  } else if (table.is_locked) {
    cardStyle = 'border-emerald-500/50 bg-emerald-950/15 hover:border-emerald-400/70'
  }

  const handleDragOver = (e) => {
    if (!isDragActive || !dropState) return
    e.preventDefault()
    e.dataTransfer.dropEffect = dropState.valid ? 'move' : 'none'
    if (!hovered) setHovered(true)
  }

  const handleDragLeave = () => {
    if (hovered) setHovered(false)
  }

  const handleDrop = (e) => {
    if (!isDragActive) return
    e.preventDefault()
    setHovered(false)
    onDropOnTable?.(table.tableId)
  }

  return (
    <div
      role="button"
      tabIndex={0}
      onClick={() => (isDragActive ? onDropOnTable?.(table.tableId) : onSelect(table.tableId))}
      onDragOver={handleDragOver}
      onDragLeave={handleDragLeave}
      onDrop={handleDrop}
      onMouseEnter={() => isDragActive && setHovered(true)}
      onMouseLeave={() => hovered && setHovered(false)}
      onKeyDown={(e) => {
        if (e.key === 'Enter' || e.key === ' ') {
          e.preventDefault()
          if (isDragActive) onDropOnTable?.(table.tableId)
          else onSelect(table.tableId)
        }
      }}
      title={
        isDragActive && dropState && !dropState.valid
          ? dropState.reasons.join(' • ')
          : `${table.tableId} (${fill}/${cap})`
      }
      className={`group relative flex cursor-pointer flex-col rounded-xl border p-2.5 text-left transition-all duration-200 ${cardStyle} ${
        isDimmed && !isDragActive ? 'opacity-25 saturate-50' : 'opacity-100'
      }`}
    >
      {/* Top row: Table ID + fill + lock */}
      <div className="flex items-center justify-between gap-1">
        <div className="flex items-center gap-1.5">
          <span className="text-xs font-bold tracking-tight text-slate-100">{table.tableId}</span>
          {table.portable_heater_added && (
            <span
              title="Converted with portable heater"
              className="inline-flex items-center gap-0.5 rounded bg-orange-500/20 px-1 py-0.5 text-[9px] font-semibold text-orange-300"
            >
              <Flame className="h-2.5 w-2.5" />+H
            </span>
          )}
          {isModified && (
            <span className="rounded bg-amber-400/25 px-1 py-0.5 text-[9px] font-bold uppercase text-amber-200">
              Mod
            </span>
          )}
          {hasViolation && (
            <AlertTriangle className="h-3.5 w-3.5 text-rose-400" title="Hard constraint conflict" />
          )}
        </div>

        <div className="flex items-center gap-1">
          <span
            className={`text-[10px] font-semibold tabular-nums ${
              fill === cap
                ? 'text-slate-200'
                : fill === 0
                  ? 'text-slate-500'
                  : 'text-emerald-300'
            }`}
          >
            {fill}/{cap}
          </span>
          <button
            type="button"
            onClick={(e) => {
              e.stopPropagation()
              onToggleLock(table.tableId, !table.is_locked)
            }}
            title={table.is_locked ? 'Unlock table' : 'Lock table (protect from re-solves)'}
            className={`rounded-md p-1 transition-colors ${
              table.is_locked
                ? 'bg-emerald-500/20 text-emerald-300 hover:bg-emerald-500/30'
                : 'text-slate-500 hover:bg-slate-800 hover:text-slate-200'
            }`}
          >
            {table.is_locked ? <Lock className="h-3 w-3" /> : <Unlock className="h-3 w-3" />}
          </button>
        </div>
      </div>

      {/* 10 seat pips colored & shaped by guest attribute (not zone) */}
      <div className="mt-2 grid grid-cols-5 place-items-center gap-y-1.5 gap-x-1">
        {Array.from({ length: cap }).map((_, idx) => {
          const g = occupants[idx]
          const meta = getGuestPipMeta(g)
          const tip = g
            ? `${g.name} (${g.family_name}) · ${meta.label}`
            : `Empty seat ${idx + 1}`
          return (
            <span
              key={idx}
              title={tip}
              className={`h-2 w-2 transition-colors ${meta.shapeClass}`}
            />
          )
        })}
      </div>

      {/* Draggable family chips — drag directly to another card, or click card to move individual guests */}
      <div className="mt-2 flex min-h-[20px] flex-wrap items-center gap-1">
        {familyChips.length === 0 ? (
          <span className="text-[10px] text-slate-500">Unassigned</span>
        ) : (
          <>
            {familyChips.slice(0, 3).map((fc) => {
              const canDrag = !table.is_locked && !isDragActive
              return (
                <span
                  key={fc.familyId}
                  draggable={canDrag}
                  onDragStart={(e) => {
                    if (!canDrag) {
                      e.preventDefault()
                      return
                    }
                    e.stopPropagation()
                    e.dataTransfer.effectAllowed = 'move'
                    e.dataTransfer.setData('text/plain', fc.guestIds.join(','))
                    onStartMove?.({
                      label: `${fc.familyName} (${fc.guestIds.length})`,
                      guestIds: fc.guestIds,
                      fromTableId: table.tableId,
                      isFamily: true,
                      source: 'drag',
                    })
                  }}
                  onDragEnd={() => onDragCancel?.()}
                  onClick={(e) => {
                    if (isDragActive) return
                    e.stopPropagation()
                    onSelect(table.tableId)
                  }}
                  title={
                    table.is_locked
                      ? `${table.tableId} is locked — unlock to move ${fc.familyName}`
                      : `Drag ${fc.familyName} (${fc.guestIds.length}) to another table, or click to inspect guests`
                  }
                  className={`inline-flex max-w-full items-center gap-0.5 rounded border border-slate-700/80 bg-slate-950/70 px-1.5 py-0.5 text-[10px] text-slate-300 transition-colors ${
                    canDrag ? 'cursor-grab hover:border-cyan-400/60 hover:text-cyan-200 active:cursor-grabbing' : ''
                  }`}
                >
                  {canDrag && <GripVertical className="h-2.5 w-2.5 shrink-0 text-slate-500" />}
                  <span className="truncate">{fc.familyName}</span>
                  <span className="text-[9px] text-slate-500">({fc.guestIds.length})</span>
                </span>
              )
            })}
            {familyChips.length > 3 && (
              <span className="text-[9px] text-slate-500">+{familyChips.length - 3} more</span>
            )}
          </>
        )}
      </div>

      {/* Tiny attribute tags */}
      <div className="mt-1 flex flex-wrap items-center gap-1">
        {elderlyCount > 0 && (
          <span className="rounded bg-orange-500/15 px-1 py-0.5 text-[9px] font-medium text-orange-300">
            E:{elderlyCount}
          </span>
        )}
        {wcCount > 0 && (
          <span className="rounded bg-cyan-500/15 px-1 py-0.5 text-[9px] font-medium text-cyan-300">
            WC:{wcCount}
          </span>
        )}
        {vipCount > 0 && (
          <span className="rounded bg-amber-500/15 px-1 py-0.5 text-[9px] font-medium text-amber-300">
            VIP:{vipCount}
          </span>
        )}
        {isRecommendedConvert && (
          <span className="rounded bg-orange-400/25 px-1 py-0.5 text-[9px] font-semibold text-orange-200">
            Add Heater
          </span>
        )}
      </div>

      {/* Hover reason badge during drag / tap-to-move */}
      {isDragActive && hovered && dropState && !dropState.isSameTable && (
        <div
          className={`pointer-events-none absolute -top-2 left-1/2 z-20 w-max max-w-[200px] -translate-x-1/2 -translate-y-full rounded-lg border px-2 py-1 text-[10px] font-semibold shadow-xl ${
            dropState.valid
              ? 'border-emerald-400/70 bg-emerald-950 text-emerald-100'
              : 'border-rose-400/70 bg-rose-950 text-rose-100'
          }`}
        >
          {dropState.valid ? `Drop to move to ${table.tableId}` : dropState.reasons[0]}
        </div>
      )}
    </div>
  )
}

export default function HallFloorPlan({
  tables,
  guestsById,
  totalGuests = 0,
  seatedCount = 0,
  totalCapacity = 0,
  modifiedTableIds,
  searchQuery,
  matchingTableIds,
  activeFilter,
  violationTableIds,
  recommendedHeaterTableId,
  dropValidationByTable,
  isDragActive,
  onStartMove,
  onDragCancel,
  onDropOnTable,
  onSelectTable,
  onToggleLock,
}) {
  const hasSearch = searchQuery.trim().length > 0

  if (!tables || tables.length === 0) {
    return (
      <div className="flex h-80 flex-col items-center justify-center rounded-2xl border border-dashed border-slate-700/80 bg-slate-900/40 p-8 text-center">
        <Users className="h-10 w-10 text-slate-600" />
        <h3 className="mt-3 text-sm font-semibold text-slate-200">Hall Blueprint Ready</h3>
        <p className="mt-1 max-w-md text-xs text-slate-400">
          Upload a family CSV, add families manually, or click{' '}
          <span className="font-semibold text-amber-300">Load guest data</span> to arrange the
          banquet tables.
        </p>
      </div>
    )
  }

  return (
    <div className="space-y-3">
      <SeatPipLegend />

      {totalGuests > 0 && seatedCount === 0 && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-amber-500/35 bg-amber-950/25 px-3.5 py-2 text-xs text-amber-100">
          <span>
            <strong>{tables.length} empty tables arranged</strong> ({seatedCount}/
            {totalCapacity || tables.reduce((acc, t) => acc + (t.capacity || 10), 0)} seated) ·{' '}
            {totalGuests} guests loaded. Press <strong>Run Auto-Solver</strong> to arrange guests.
          </span>
        </div>
      )}

      {ZONE_SECTIONS.map((section) => {
        const Icon = section.icon
        let zoneTables = tables.filter((t) => t.zone === section.zone)

        if (activeFilter === 'modified') {
          zoneTables = zoneTables.filter((t) => modifiedTableIds.has(t.tableId))
        } else if (activeFilter !== 'all') {
          if (section.zone !== activeFilter) return null
        }

        if (zoneTables.length === 0) return null

        const totalSeats = zoneTables.reduce((acc, t) => acc + (t.capacity || 10), 0)
        const filledSeats = zoneTables.reduce((acc, t) => acc + (t.seat_guest_ids?.length || 0), 0)

        return (
          <section
            key={section.zone}
            className="rounded-2xl border border-slate-800/90 bg-slate-900/55 p-3.5 backdrop-blur-sm"
          >
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2.5">
                <div className={`rounded-lg border p-1.5 ${section.accent}`}>
                  <Icon className="h-4 w-4" />
                </div>
                <div>
                  <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-100">
                    {section.title}
                  </h2>
                  <p className="text-[11px] text-slate-400">{section.subtitle}</p>
                </div>
              </div>
              <div className="flex items-center gap-2 text-[11px] text-slate-400">
                <span className="rounded-full border border-slate-700 bg-slate-950/70 px-2.5 py-0.5 font-medium text-slate-300">
                  {zoneTables.length} tables
                </span>
                <span className="rounded-full border border-slate-700 bg-slate-950/70 px-2.5 py-0.5 font-semibold text-slate-200 tabular-nums">
                  {filledSeats}/{totalSeats} seats
                </span>
              </div>
            </div>

            <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-3 md:grid-cols-4 xl:grid-cols-5">
              {zoneTables.map((table) => {
                const occupants = (table.seat_guest_ids || [])
                  .map((gid) => guestsById[gid])
                  .filter(Boolean)
                const isSearchMatch = hasSearch && matchingTableIds.has(table.tableId)
                const isDimmed = hasSearch && !matchingTableIds.has(table.tableId)
                const isModified = modifiedTableIds.has(table.tableId)
                const hasViolation = violationTableIds.has(table.tableId)
                const isRecommendedConvert = recommendedHeaterTableId === table.tableId

                return (
                  <TableCard
                    key={table.tableId}
                    table={table}
                    occupants={occupants}
                    isModified={isModified}
                    isSearchMatch={isSearchMatch}
                    isDimmed={isDimmed}
                    hasViolation={hasViolation}
                    isRecommendedConvert={isRecommendedConvert}
                    dropState={dropValidationByTable?.[table.tableId]}
                    isDragActive={isDragActive}
                    onStartMove={onStartMove}
                    onDragCancel={onDragCancel}
                    onDropOnTable={onDropOnTable}
                    onSelect={onSelectTable}
                    onToggleLock={onToggleLock}
                  />
                )
              })}
            </div>
          </section>
        )
      })}

      {activeFilter === 'modified' && modifiedTableIds.size === 0 && (
        <div className="rounded-2xl border border-dashed border-slate-700 bg-slate-900/40 p-10 text-center">
          <p className="text-sm font-medium text-slate-300">No modified tables yet</p>
          <p className="mt-1 text-xs text-slate-500">
            Process a Late RSVP or move a guest to highlight only touched tables.
          </p>
        </div>
      )}
    </div>
  )
}
