import React from 'react'
import {
  Search,
  X,
  Flame,
  Crown,
  Accessibility,
  Sparkles,
  LayoutGrid,
  Undo2,
  Redo2,
} from 'lucide-react'

const FILTERS = [
  { id: 'all', label: 'All (40)', icon: LayoutGrid },
  { id: 'stage_view', label: 'Stage View / VIP', icon: Crown },
  { id: 'warm_zone', label: 'Warm Zone', icon: Flame },
  { id: 'accessible', label: 'Accessible', icon: Accessibility },
  { id: 'modified', label: 'Modified', icon: Sparkles },
]

export default function FilterToolbar({
  searchQuery,
  onSearchChange,
  activeFilter,
  onFilterChange,
  counts,
  matchCount,
  canUndo,
  canRedo,
  undoLabel,
  redoLabel,
  onUndo,
  onRedo,
}) {
  return (
    <div className="flex flex-col gap-2.5 rounded-xl border border-slate-800 bg-slate-900/75 p-3 backdrop-blur-sm">
      <div className="flex flex-col gap-2.5 sm:flex-row sm:items-center sm:justify-between">
        {/* Guest & Family Search */}
        <div className="relative flex-1 sm:max-w-sm">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
          <input
            type="text"
            value={searchQuery}
            onChange={(e) => onSearchChange(e.target.value)}
            placeholder='Search guest or family (e.g., "Verma", "Sharma")...'
            className="w-full rounded-lg border border-slate-700/80 bg-slate-950/90 py-2 pl-9 pr-16 text-xs text-slate-100 placeholder:text-slate-500 focus:border-cyan-400/70 focus:outline-none focus:ring-2 focus:ring-cyan-400/20"
          />
          {searchQuery && (
            <div className="absolute right-2 top-1/2 flex -translate-y-1/2 items-center gap-1.5">
              <span className="rounded bg-cyan-500/20 px-1.5 py-0.5 text-[10px] font-semibold text-cyan-300">
                {matchCount} tbl
              </span>
              <button
                type="button"
                onClick={() => onSearchChange('')}
                className="rounded p-0.5 text-slate-400 hover:bg-slate-800 hover:text-slate-200"
                aria-label="Clear search"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            </div>
          )}
        </div>

        {/* Undo / Redo */}
        <div className="inline-flex items-center gap-1 self-end sm:self-auto">
          <button
            type="button"
            disabled={!canUndo}
            onClick={onUndo}
            title={undoLabel ? `Undo: ${undoLabel} (Ctrl+Z)` : 'Undo last seating change (Ctrl+Z)'}
            className="inline-flex h-8 items-center gap-1 rounded-lg border border-slate-700/80 bg-slate-950/80 px-2.5 text-xs font-medium text-slate-300 transition-colors hover:border-slate-500 hover:text-white disabled:opacity-35"
          >
            <Undo2 className="h-3.5 w-3.5" />
            Undo
          </button>
          <button
            type="button"
            disabled={!canRedo}
            onClick={onRedo}
            title={redoLabel ? `Redo: ${redoLabel} (Ctrl+Shift+Z)` : 'Redo seating change (Ctrl+Shift+Z)'}
            className="inline-flex h-8 items-center gap-1 rounded-lg border border-slate-700/80 bg-slate-950/80 px-2.5 text-xs font-medium text-slate-300 transition-colors hover:border-slate-500 hover:text-white disabled:opacity-35"
          >
            <Redo2 className="h-3.5 w-3.5" />
            Redo
          </button>
        </div>
      </div>

      {/* Zone Filter Pills */}
      <div className="flex flex-wrap items-center gap-1.5">
        {FILTERS.map((f) => {
          const Icon = f.icon
          const active = activeFilter === f.id
          const count = counts?.[f.id]
          const isModified = f.id === 'modified'
          const label = f.id === 'all' ? `All (${count ?? 40})` : f.label

          return (
            <button
              key={f.id}
              type="button"
              onClick={() => onFilterChange(f.id)}
              className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-medium transition-all ${
                active
                  ? isModified
                    ? 'border-amber-400/70 bg-amber-500/20 text-amber-200 shadow-sm shadow-amber-500/20'
                    : 'border-cyan-400/60 bg-cyan-500/15 text-cyan-200 shadow-sm shadow-cyan-500/15'
                  : 'border-slate-700/70 bg-slate-950/60 text-slate-400 hover:border-slate-600 hover:text-slate-200'
              }`}
            >
              <Icon className="h-3.5 w-3.5" />
              <span>{label}</span>
              {typeof count === 'number' && f.id !== 'all' && (
                <span
                  className={`rounded-full px-1.5 py-0.5 text-[10px] font-semibold ${
                    isModified && count > 0
                      ? 'bg-amber-400/25 text-amber-200'
                      : 'bg-slate-800 text-slate-400'
                  }`}
                >
                  {count}
                </span>
              )}
            </button>
          )
        })}
      </div>
    </div>
  )
}
