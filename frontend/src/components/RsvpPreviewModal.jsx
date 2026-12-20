import React, { useEffect, useMemo, useRef, useState } from 'react'
import {
  X,
  ScanSearch,
  Users,
  Flame,
  Accessibility,
  Crown,
  Minus,
  Plus,
  Check,
  AlertTriangle,
  ChevronDown,
  Loader2,
} from 'lucide-react'

function MiniStepper({ label, icon: Icon, value, min, max, onChange, tone = 'text-slate-300' }) {
  return (
    <div className="rounded-xl border border-slate-800 bg-slate-950/75 p-2.5">
      <div className="flex items-center justify-between text-[11px] font-medium text-slate-300">
        <span className="flex items-center gap-1">
          <Icon className={`h-3.5 w-3.5 ${tone}`} />
          {label}
        </span>
        <span className="text-[10px] text-slate-500">max {max}</span>
      </div>
      <div className="mt-2 flex items-center justify-between">
        <button
          type="button"
          disabled={value <= min}
          onClick={() => onChange(Math.max(min, value - 1))}
          className="flex h-7 w-7 items-center justify-center rounded-lg border border-slate-700 bg-slate-900 text-slate-200 hover:border-slate-500 disabled:opacity-35"
          aria-label={`Decrease ${label}`}
        >
          <Minus className="h-3 w-3" />
        </button>
        <span className="min-w-[2rem] text-center text-sm font-bold tabular-nums text-slate-50">
          {value}
        </span>
        <button
          type="button"
          disabled={value >= max}
          onClick={() => onChange(Math.min(max, value + 1))}
          className="flex h-7 w-7 items-center justify-center rounded-lg border border-slate-700 bg-slate-900 text-slate-200 hover:border-slate-500 disabled:opacity-35"
          aria-label={`Increase ${label}`}
        >
          <Plus className="h-3 w-3" />
        </button>
      </div>
    </div>
  )
}

export default function RsvpPreviewModal({
  isOpen,
  parsedData,
  existingFamilies,
  isBusy,
  onClose,
  onConfirm,
}) {
  const [familyName, setFamilyName] = useState('')
  const [totalGuests, setTotalGuests] = useState(1)
  const [elderlyCount, setElderlyCount] = useState(0)
  const [wheelchairCount, setWheelchairCount] = useState(0)
  const [vipCount, setVipCount] = useState(0)
  const [avoidFamilies, setAvoidFamilies] = useState([])
  const [dropdownOpen, setDropdownOpen] = useState(false)
  const [familyFilter, setFamilyFilter] = useState('')
  const [localError, setLocalError] = useState('')
  const dropdownPanelRef = useRef(null)

  useEffect(() => {
    if (dropdownOpen && dropdownPanelRef.current) {
      dropdownPanelRef.current.scrollIntoView({ block: 'nearest', behavior: 'smooth' })
    }
  }, [dropdownOpen])

  useEffect(() => {
    if (isOpen && parsedData) {
      setFamilyName(parsedData.primary_family || '')
      setTotalGuests(Math.max(1, Number(parsedData.total_guests || 1)))
      setElderlyCount(Math.max(0, Number(parsedData.elderly_count || 0)))
      setWheelchairCount(Math.max(0, Number(parsedData.wheelchair_count || 0)))
      setVipCount(Math.max(0, Number(parsedData.vip_count || 0)))
      setAvoidFamilies(Array.isArray(parsedData.matched_rival_families) ? parsedData.matched_rival_families : [])
      setDropdownOpen(false)
      setFamilyFilter('')
      setLocalError('')
    }
  }, [isOpen, parsedData])

  const filteredFamilies = useMemo(() => {
    const q = familyFilter.trim().toLowerCase()
    const list = existingFamilies || []
    if (!q) return list
    return list.filter((n) => n.toLowerCase().includes(q))
  }, [existingFamilies, familyFilter])

  if (!isOpen || !parsedData) return null

  const handleTotalChange = (next) => {
    setTotalGuests(next)
    if (elderlyCount > next) setElderlyCount(next)
    if (wheelchairCount > next) setWheelchairCount(next)
    if (vipCount > next) setVipCount(next)
  }

  const toggleAvoid = (name) => {
    setAvoidFamilies((prev) =>
      prev.includes(name) ? prev.filter((item) => item !== name) : [...prev, name],
    )
  }

  const overlapCount = Math.max(0, elderlyCount + wheelchairCount - totalGuests)
  const unmatchedNames = parsedData.unmatched_avoid_names || []

  const handleSubmit = async (e) => {
    e.preventDefault()
    const trimmed = familyName.trim()
    if (!trimmed) {
      setLocalError('Family name is required.')
      return
    }
    setLocalError('')
    const ok = await onConfirm({
      message: parsedData.message || '',
      parsed: {
        parser_engine: parsedData.parser_engine || 'preview-confirmed',
        primary_family: trimmed,
        total_guests: totalGuests,
        elderly_count: elderlyCount,
        wheelchair_count: wheelchairCount,
        vip_count: vipCount,
        avoid_families: avoidFamilies,
      },
    })
    if (ok) onClose()
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/80 p-4 backdrop-blur-sm"
      onClick={onClose}
    >
      <div
        className="w-full max-w-lg overflow-hidden rounded-2xl border border-slate-700/80 bg-[#0d111b] shadow-2xl shadow-black/60"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-start justify-between gap-3 border-b border-slate-800 bg-slate-900/70 px-5 py-4">
          <div>
            <h3 className="flex items-center gap-2 text-base font-bold text-slate-50">
              <ScanSearch className="h-4 w-4 text-amber-400" />
              Confirm Parsed WhatsApp RSVP
            </h3>
            <p className="mt-0.5 text-xs text-slate-400">
              Review and edit what the parser extracted before re-solving.
            </p>
          </div>
          <span className="rounded-full border border-emerald-500/35 bg-emerald-500/10 px-2 py-0.5 text-[10px] font-semibold text-emerald-300">
            {parsedData.parser_engine || 'nlp'}
          </span>
        </div>

        <form onSubmit={handleSubmit} className="max-h-[78vh] space-y-4 overflow-y-auto px-5 py-4">
          {localError && (
            <div className="rounded-lg border border-rose-500/40 bg-rose-950/35 px-3 py-2 text-xs text-rose-200">
              {localError}
            </div>
          )}

          {/* Original Message */}
          <div className="rounded-xl border border-slate-800 bg-slate-950/70 px-3 py-2">
            <p className="text-[10px] font-semibold uppercase tracking-wider text-slate-500">
              Original Message
            </p>
            <p className="mt-1 text-xs leading-relaxed text-slate-300">&ldquo;{parsedData.message}&rdquo;</p>
          </div>

          {unmatchedNames.length > 0 && (
            <div className="flex items-start gap-2 rounded-xl border border-amber-500/40 bg-amber-950/25 px-3 py-2 text-[11px] text-amber-200">
              <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-400" />
              <span>
                Could not match rival name(s): <strong>{unmatchedNames.join(', ')}</strong>. You
                can select matching families manually below.
              </span>
            </div>
          )}

          {/* Family Name */}
          <div>
            <label className="mb-1.5 block text-xs font-medium text-slate-300">
              Family Name <span className="text-rose-400">*</span>
            </label>
            <input
              type="text"
              value={familyName}
              onChange={(e) => setFamilyName(e.target.value)}
              className="w-full rounded-xl border border-slate-700 bg-slate-950/90 px-3 py-2 text-xs text-slate-100 focus:border-amber-400/70 focus:outline-none focus:ring-2 focus:ring-amber-400/20"
            />
          </div>

          {/* Numeric Counts */}
          <div className="grid grid-cols-2 gap-2.5">
            <MiniStepper
              label="Total Guests"
              icon={Users}
              value={totalGuests}
              min={1}
              max={30}
              onChange={handleTotalChange}
              tone="text-slate-300"
            />
            <MiniStepper
              label="Elders"
              icon={Flame}
              value={elderlyCount}
              min={0}
              max={totalGuests}
              onChange={setElderlyCount}
              tone="text-orange-400"
            />
            <MiniStepper
              label="Wheelchair"
              icon={Accessibility}
              value={wheelchairCount}
              min={0}
              max={totalGuests}
              onChange={setWheelchairCount}
              tone="text-cyan-400"
            />
            <MiniStepper
              label="VIPs"
              icon={Crown}
              value={vipCount}
              min={0}
              max={totalGuests}
              onChange={setVipCount}
              tone="text-amber-300"
            />
          </div>

          {overlapCount > 0 && (
            <p className="flex items-center gap-1.5 rounded-lg border border-amber-500/30 bg-amber-950/20 px-3 py-1.5 text-[11px] text-amber-200">
              <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-amber-400" />
              {overlapCount} guest(s) will be tagged as both elderly and wheelchair (seated in
              accessible zone).
            </p>
          )}

          {/* Avoid Families Multi-Select */}
          <div className="relative">
            <label className="mb-1.5 block text-xs font-medium text-slate-300">
              Keep Away From (symmetric rival constraint)
            </label>
            <button
              type="button"
              onClick={() => setDropdownOpen((o) => !o)}
              className="flex w-full items-center justify-between rounded-xl border border-slate-700 bg-slate-950/90 px-3 py-2 text-xs text-slate-200 hover:border-slate-500"
            >
              <span className="truncate">
                {avoidFamilies.length === 0 ? 'None selected (optional)' : avoidFamilies.join(', ')}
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
                  value={familyFilter}
                  onChange={(e) => setFamilyFilter(e.target.value)}
                  placeholder="Filter existing families..."
                  className="mb-2 w-full rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-100 placeholder:text-slate-500 focus:border-cyan-400/70 focus:outline-none"
                />
                <div className="max-h-48 space-y-0.5 overflow-y-auto pr-1">
                  {filteredFamilies.map((name) => {
                    const checked = avoidFamilies.includes(name)
                    return (
                      <button
                        key={name}
                        type="button"
                        onClick={() => toggleAvoid(name)}
                        className={`flex w-full items-center justify-between rounded-lg px-2.5 py-1.5 text-left text-xs ${
                          checked
                            ? 'bg-rose-500/15 text-rose-200'
                            : 'text-slate-300 hover:bg-slate-800'
                        }`}
                      >
                        <span>{name}</span>
                        {checked && <Check className="h-3.5 w-3.5 text-rose-300" />}
                      </button>
                    )
                  })}
                </div>
              </div>
            )}
          </div>

          <div className="flex items-center justify-end gap-2 border-t border-slate-800 pt-3">
            <button
              type="button"
              disabled={isBusy}
              onClick={onClose}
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
              Confirm &amp; Re-Solve (+{totalGuests})
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}
