import React, { useEffect, useMemo, useRef, useState } from 'react'
import {
  X,
  Users,
  Flame,
  Accessibility,
  Crown,
  ChevronDown,
  Check,
  Minus,
  Plus,
  Loader2,
  AlertTriangle,
} from 'lucide-react'

function Stepper({ label, icon: Icon, value, min, max, onChange, tone = 'slate' }) {
  const iconTone = {
    slate: 'text-slate-300',
    orange: 'text-orange-400',
    cyan: 'text-cyan-400',
  }[tone]

  return (
    <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-3">
      <div className="flex items-center justify-between gap-2">
        <span className="flex items-center gap-1.5 text-xs font-medium text-slate-300">
          {Icon && <Icon className={`h-3.5 w-3.5 ${iconTone}`} />}
          {label}
        </span>
        <span className="text-[10px] text-slate-500">max {max}</span>
      </div>
      <div className="mt-2 flex items-center justify-between gap-2">
        <button
          type="button"
          disabled={value <= min}
          onClick={() => onChange(Math.max(min, value - 1))}
          className="flex h-8 w-8 items-center justify-center rounded-lg border border-slate-700 bg-slate-900 text-slate-200 transition-colors hover:border-slate-500 disabled:opacity-35"
          aria-label={`Decrease ${label}`}
        >
          <Minus className="h-3.5 w-3.5" />
        </button>
        <span className="min-w-[2.5rem] text-center text-base font-bold tabular-nums text-slate-50">
          {value}
        </span>
        <button
          type="button"
          disabled={value >= max}
          onClick={() => onChange(Math.min(max, value + 1))}
          className="flex h-8 w-8 items-center justify-center rounded-lg border border-slate-700 bg-slate-900 text-slate-200 transition-colors hover:border-slate-500 disabled:opacity-35"
          aria-label={`Increase ${label}`}
        >
          <Plus className="h-3.5 w-3.5" />
        </button>
      </div>
    </div>
  )
}

export default function AddFamilyModal({
  isOpen,
  existingFamilies,
  hasExistingSeating,
  isBusy,
  onClose,
  onSubmit,
}) {
  const [familyName, setFamilyName] = useState('')
  const [totalGuests, setTotalGuests] = useState(4)
  const [elderlyCount, setElderlyCount] = useState(0)
  const [wheelchairCount, setWheelchairCount] = useState(0)
  const [isVip, setIsVip] = useState(false)
  const [avoidFamilies, setAvoidFamilies] = useState([])
  const [dropdownOpen, setDropdownOpen] = useState(false)
  const [familySearch, setFamilySearch] = useState('')
  const [localError, setLocalError] = useState('')
  const dropdownPanelRef = useRef(null)

  useEffect(() => {
    if (isOpen) {
      setFamilyName('')
      setTotalGuests(4)
      setElderlyCount(0)
      setWheelchairCount(0)
      setIsVip(false)
      setAvoidFamilies([])
      setDropdownOpen(false)
      setFamilySearch('')
      setLocalError('')
    }
  }, [isOpen])

  useEffect(() => {
    if (dropdownOpen && dropdownPanelRef.current) {
      dropdownPanelRef.current.scrollIntoView({ block: 'nearest', behavior: 'smooth' })
    }
  }, [dropdownOpen])

  const filteredFamilies = useMemo(() => {
    const q = familySearch.trim().toLowerCase()
    const list = existingFamilies || []
    if (!q) return list
    return list.filter((name) => name.toLowerCase().includes(q))
  }, [existingFamilies, familySearch])

  if (!isOpen) return null

  const handleTotalChange = (next) => {
    setTotalGuests(next)
    if (elderlyCount > next) setElderlyCount(next)
    if (wheelchairCount > next) setWheelchairCount(next)
  }

  const toggleAvoid = (name) => {
    setAvoidFamilies((prev) =>
      prev.includes(name) ? prev.filter((item) => item !== name) : [...prev, name],
    )
  }

  const overlapCount = Math.max(0, elderlyCount + wheelchairCount - totalGuests)

  const handleSubmit = async (e) => {
    e.preventDefault()
    const trimmed = familyName.trim()
    if (!trimmed) {
      setLocalError('Please enter a family name.')
      return
    }
    setLocalError('')
    const ok = await onSubmit({
      family_name: trimmed,
      total_guests: totalGuests,
      elderly_count: elderlyCount,
      wheelchair_count: wheelchairCount,
      is_vip: isVip,
      avoid_families: avoidFamilies,
    })
    if (ok) onClose()
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/80 p-4 backdrop-blur-sm"
      onClick={onClose}
    >
      <div
        className="flex max-h-[90vh] w-full max-w-lg flex-col overflow-hidden rounded-2xl border border-slate-700/80 bg-[#0d111b] shadow-2xl shadow-black/60"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex shrink-0 items-start justify-between gap-3 border-b border-slate-800 bg-slate-900/70 px-5 py-4">
          <div>
            <h3 className="flex items-center gap-2 text-base font-bold text-slate-50">
              <Users className="h-4 w-4 text-amber-400" />
              Add Family Group
            </h3>
            <p className="mt-0.5 text-xs text-slate-400">
              {hasExistingSeating
                ? 'Runs minimal-disruption re-solve and highlights affected tables.'
                : 'Expands into guests and runs initial full seating solve.'}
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

        <form onSubmit={handleSubmit} className="flex-1 space-y-4 overflow-y-auto px-5 py-4">
          {localError && (
            <div className="rounded-lg border border-rose-500/40 bg-rose-950/35 px-3 py-2 text-xs text-rose-200">
              {localError}
            </div>
          )}

          {/* Family Name */}
          <div>
            <label className="mb-1.5 block text-xs font-medium text-slate-300">
              Family Name <span className="text-rose-400">*</span>
            </label>
            <input
              type="text"
              autoFocus
              value={familyName}
              onChange={(e) => setFamilyName(e.target.value)}
              placeholder='e.g., "Trivedi Family" or "Kulkarni"'
              className="w-full rounded-xl border border-slate-700 bg-slate-950/90 px-3 py-2.5 text-xs text-slate-100 placeholder:text-slate-500 focus:border-amber-400/70 focus:outline-none focus:ring-2 focus:ring-amber-400/20"
            />
          </div>

          {/* Counters */}
          <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-3">
            <Stepper
              label="Total Guests"
              icon={Users}
              value={totalGuests}
              min={1}
              max={20}
              onChange={handleTotalChange}
              tone="slate"
            />
            <Stepper
              label="Elderly"
              icon={Flame}
              value={elderlyCount}
              min={0}
              max={totalGuests}
              onChange={setElderlyCount}
              tone="orange"
            />
            <Stepper
              label="Wheelchair"
              icon={Accessibility}
              value={wheelchairCount}
              min={0}
              max={totalGuests}
              onChange={setWheelchairCount}
              tone="cyan"
            />
          </div>

          {overlapCount > 0 && (
            <p className="flex items-center gap-1.5 rounded-lg border border-amber-500/30 bg-amber-950/20 px-3 py-1.5 text-[11px] text-amber-200">
              <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-amber-400" />
              {overlapCount} guest(s) will be tagged as both elderly and wheelchair (seated in accessible zone).
            </p>
          )}

          {/* VIP Toggle */}
          <button
            type="button"
            onClick={() => setIsVip((v) => !v)}
            className={`flex w-full items-center justify-between rounded-xl border px-3.5 py-2.5 text-left transition-colors ${
              isVip
                ? 'border-amber-400/60 bg-amber-500/15 text-amber-100'
                : 'border-slate-800 bg-slate-950/70 text-slate-300 hover:border-slate-700'
            }`}
          >
            <span className="flex items-center gap-2 text-xs font-semibold">
              <Crown className={`h-4 w-4 ${isVip ? 'text-amber-300' : 'text-slate-500'}`} />
              VIP Family (Stage View priority for all members)
            </span>
            <span
              className={`h-5 w-9 rounded-full p-0.5 transition-colors ${
                isVip ? 'bg-amber-400' : 'bg-slate-700'
              }`}
            >
              <span
                className={`block h-4 w-4 rounded-full bg-slate-950 transition-transform ${
                  isVip ? 'translate-x-4' : 'translate-x-0'
                }`}
              />
            </span>
          </button>

          {/* Keep Away From Multi-Select */}
          <div className="relative">
            <label className="mb-1.5 block text-xs font-medium text-slate-300">
              Keep Away From (symmetric rival constraint)
            </label>
            <button
              type="button"
              onClick={() => setDropdownOpen((o) => !o)}
              className="flex w-full items-center justify-between rounded-xl border border-slate-700 bg-slate-950/90 px-3 py-2.5 text-xs text-slate-200 hover:border-slate-500"
            >
              <span className="truncate">
                {avoidFamilies.length === 0
                  ? existingFamilies.length === 0
                    ? 'No existing families yet'
                    : 'Select rival families (optional)...'
                  : avoidFamilies.join(', ')}
              </span>
              <ChevronDown
                className={`h-4 w-4 shrink-0 text-slate-400 transition-transform ${
                  dropdownOpen ? 'rotate-180' : ''
                }`}
              />
            </button>

            {avoidFamilies.length > 0 && (
              <div className="mt-1.5 flex flex-wrap gap-1.5">
                {avoidFamilies.map((name) => (
                  <button
                    key={name}
                    type="button"
                    onClick={() => toggleAvoid(name)}
                    className="inline-flex items-center gap-1 rounded-full border border-rose-500/40 bg-rose-950/30 px-2 py-0.5 text-[10px] font-medium text-rose-200 hover:bg-rose-900/40"
                  >
                    {name}
                    <X className="h-2.5 w-2.5" />
                  </button>
                ))}
              </div>
            )}

            {dropdownOpen && (
              <div
                ref={dropdownPanelRef}
                className="mt-1.5 rounded-xl border border-slate-700 bg-slate-900 p-2 shadow-2xl"
              >
                <input
                  type="text"
                  value={familySearch}
                  onChange={(e) => setFamilySearch(e.target.value)}
                  placeholder="Filter existing families..."
                  className="mb-2 w-full rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-100 placeholder:text-slate-500 focus:border-cyan-400/70 focus:outline-none"
                />
                <div className="max-h-48 space-y-0.5 overflow-y-auto pr-1">
                  {filteredFamilies.length === 0 ? (
                    <p className="py-3 text-center text-[11px] text-slate-500">
                      No matching families found.
                    </p>
                  ) : (
                    filteredFamilies.map((name) => {
                      const checked = avoidFamilies.includes(name)
                      return (
                        <button
                          key={name}
                          type="button"
                          onClick={() => toggleAvoid(name)}
                          className={`flex w-full items-center justify-between rounded-lg px-2.5 py-1.5 text-left text-xs transition-colors ${
                            checked
                              ? 'bg-rose-500/15 text-rose-200'
                              : 'text-slate-300 hover:bg-slate-800'
                          }`}
                        >
                          <span>{name}</span>
                          {checked && <Check className="h-3.5 w-3.5 text-rose-300" />}
                        </button>
                      )
                    })
                  )}
                </div>
              </div>
            )}
          </div>

          {/* Actions */}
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
              Add Family & Re-Solve
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}
