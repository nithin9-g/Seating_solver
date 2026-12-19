import React, { useMemo, useState } from 'react'
import { Search, Sparkles, ArrowLeft, MapPin, Users, Crown, Flame, Accessibility } from 'lucide-react'

export default function GuestLookupView({ tables, guests, onBack }) {
  const [query, setQuery] = useState('')

  const tablesById = useMemo(() => {
    const map = {}
    ;(tables || []).forEach((t) => {
      map[t.tableId] = t
    })
    return map
  }, [tables])

  const matches = useMemo(() => {
    const q = query.trim().toLowerCase()
    if (!q) return []
    return (guests || [])
      .filter(
        (g) =>
          (g.name || '').toLowerCase().includes(q) ||
          (g.family_name || '').toLowerCase().includes(q) ||
          (g.guestId || '').toLowerCase().includes(q),
      )
      .slice(0, 30)
  }, [guests, query])

  const [selectedGuestId, setSelectedGuestId] = useState(null)
  const activeGuest =
    matches.find((g) => g.guestId === selectedGuestId) || (matches.length === 1 ? matches[0] : null)
  const activeTable = activeGuest ? tablesById[activeGuest.table_id] : null
  const tablemates = useMemo(() => {
    if (!activeTable) return []
    const gMap = {}
    ;(guests || []).forEach((g) => {
      gMap[g.guestId] = g
    })
    return (activeTable.seat_guest_ids || []).map((id) => gMap[id]).filter(Boolean)
  }, [activeTable, guests])

  return (
    <div className="min-h-screen bg-[#07090f] px-4 py-6 text-slate-100">
      <div className="mx-auto max-w-lg space-y-5">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-amber-400 to-orange-600 text-slate-950">
              <Sparkles className="h-5 w-5" />
            </div>
            <div>
              <h1 className="text-base font-bold text-slate-50">Find Your Table</h1>
              <p className="text-[11px] text-slate-400">Namaste! Welcome to the celebration</p>
            </div>
          </div>
          <button
            type="button"
            onClick={onBack}
            className="inline-flex items-center gap-1 rounded-full border border-slate-700 bg-slate-900 px-3 py-1.5 text-[11px] font-medium text-slate-300 hover:border-slate-500 hover:text-white"
          >
            <ArrowLeft className="h-3 w-3" />
            Planner
          </button>
        </div>

        {/* Guest Search Bar */}
        <div className="relative">
          <Search className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
          <input
            type="text"
            autoFocus
            value={query}
            onChange={(e) => {
              setQuery(e.target.value)
              setSelectedGuestId(null)
            }}
            placeholder="Type your name or family (e.g., Verma, Patel)..."
            className="w-full rounded-2xl border border-slate-700 bg-slate-900 py-3.5 pl-10 pr-4 text-sm text-slate-100 placeholder:text-slate-500 focus:border-amber-400 focus:outline-none focus:ring-2 focus:ring-amber-400/25"
          />
        </div>

        {/* Empty Prompt */}
        {!query.trim() && (
          <div className="rounded-2xl border border-dashed border-slate-800 bg-slate-900/40 px-6 py-10 text-center">
            <MapPin className="mx-auto h-8 w-8 text-amber-400/70" />
            <p className="mt-3 text-sm font-semibold text-slate-200">Search to see your table &amp; zone</p>
            <p className="mt-1 text-xs text-slate-400">
              {guests.length > 0
                ? `${guests.length} guests seated across ${tables.length} tables.`
                : 'Seating plan is not loaded yet.'}
            </p>
          </div>
        )}

        {/* Match Results List */}
        {query.trim() && matches.length === 0 && (
          <div className="rounded-2xl border border-slate-800 bg-slate-900/60 px-5 py-8 text-center text-xs text-slate-400">
            No guests found matching &ldquo;{query}&rdquo;. Please check spelling or ask an usher at the desk.
          </div>
        )}

        {matches.length > 1 && !activeGuest && (
          <div className="space-y-2">
            <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
              Select your name ({matches.length} matches)
            </p>
            {matches.map((g) => (
              <button
                key={g.guestId}
                type="button"
                onClick={() => setSelectedGuestId(g.guestId)}
                className="flex w-full items-center justify-between rounded-xl border border-slate-800 bg-slate-900/80 px-4 py-3 text-left transition-colors hover:border-amber-400/60"
              >
                <div>
                  <p className="text-sm font-semibold text-slate-100">{g.name}</p>
                  <p className="text-xs text-slate-400">{g.family_name}</p>
                </div>
                <span className="rounded-lg bg-amber-500/20 px-2.5 py-1 font-mono text-xs font-bold text-amber-200">
                  {g.table_id || 'Unseated'}
                </span>
              </button>
            ))}
          </div>
        )}

        {/* Selected Guest Card + Mini Locator Map */}
        {activeGuest && (
          <div className="space-y-4">
            {matches.length > 1 && (
              <button
                type="button"
                onClick={() => setSelectedGuestId(null)}
                className="text-xs font-medium text-cyan-300 hover:underline"
              >
                ← Back to {matches.length} matches
              </button>
            )}

            <div className="rounded-2xl border border-amber-400/50 bg-gradient-to-br from-amber-950/35 to-slate-900 p-5 shadow-xl">
              <p className="text-xs font-semibold uppercase tracking-wider text-amber-300">
                Your Table Assignment
              </p>
              <div className="mt-2 flex items-baseline justify-between gap-2">
                <div>
                  <h2 className="text-xl font-bold text-slate-50">{activeGuest.name}</h2>
                  <p className="text-xs text-slate-400">{activeGuest.family_name} Family</p>
                </div>
                <span className="rounded-2xl bg-amber-400 px-4 py-2 text-2xl font-black text-slate-950">
                  {activeGuest.table_id || '—'}
                </span>
              </div>

              {activeTable && (
                <div className="mt-3 flex flex-wrap items-center gap-2 text-xs">
                  <span className="inline-flex items-center gap-1 rounded-full border border-slate-700 bg-slate-900/90 px-2.5 py-1 font-medium text-slate-200">
                    <MapPin className="h-3 w-3 text-amber-400" />
                    {activeTable.zoneLabel}
                  </span>
                  {activeGuest.vip && (
                    <span className="inline-flex items-center gap-1 rounded-full bg-amber-500/20 px-2.5 py-1 font-semibold text-amber-200">
                      <Crown className="h-3 w-3" /> VIP
                    </span>
                  )}
                  {activeGuest.elderly && (
                    <span className="inline-flex items-center gap-1 rounded-full bg-orange-500/20 px-2.5 py-1 font-semibold text-orange-200">
                      <Flame className="h-3 w-3" /> Warm Zone
                    </span>
                  )}
                  {activeGuest.wheelchair && (
                    <span className="inline-flex items-center gap-1 rounded-full bg-cyan-500/20 px-2.5 py-1 font-semibold text-cyan-200">
                      <Accessibility className="h-3 w-3" /> Step-Free Access
                    </span>
                  )}
                </div>
              )}
            </div>

            {/* Table Companions */}
            {tablemates.length > 0 && (
              <div className="rounded-2xl border border-slate-800 bg-slate-900/75 p-4">
                <p className="mb-2 flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-slate-400">
                  <Users className="h-3.5 w-3.5" />
                  Also Seated at {activeTable?.tableId} ({tablemates.length})
                </p>
                <div className="flex flex-wrap gap-1.5">
                  {tablemates.map((tm) => (
                    <span
                      key={tm.guestId}
                      className={`rounded-full border px-2.5 py-1 text-[11px] ${
                        tm.guestId === activeGuest.guestId
                          ? 'border-amber-400/70 bg-amber-500/20 font-bold text-amber-200'
                          : 'border-slate-700 bg-slate-950/70 text-slate-300'
                      }`}
                    >
                      {tm.name}
                    </span>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  )
}
