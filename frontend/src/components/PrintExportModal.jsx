import React, { useMemo, useState } from 'react'
import { QRCodeSVG } from 'qrcode.react'
import {
  X,
  Printer,
  QrCode,
  FileText,
  CreditCard,
  ListOrdered,
  LayoutGrid,
  ExternalLink,
  Copy,
  Check,
} from 'lucide-react'

const TABS = [
  { id: 'master', label: 'Master Chart', icon: LayoutGrid },
  { id: 'tents', label: 'Table Tents', icon: FileText },
  { id: 'place_cards', label: 'Place Cards', icon: CreditCard },
  { id: 'directory', label: 'Alpha Lookup', icon: ListOrdered },
  { id: 'qr', label: 'QR Poster', icon: QrCode },
]

export default function PrintExportModal({
  isOpen,
  tables,
  guests,
  guestsById,
  onClose,
  onOpenLookup,
}) {
  const [tab, setTab] = useState('master')
  const [copiedUrl, setCopiedUrl] = useState(false)

  const lookupUrl = useMemo(() => {
    if (typeof window === 'undefined') return '#/find'
    return `${window.location.origin}${window.location.pathname}#/find`
  }, [])

  const sortedGuests = useMemo(() => {
    return [...(guests || [])].sort((a, b) => a.name.localeCompare(b.name))
  }, [guests])

  const tablesById = useMemo(() => {
    const map = {}
    ;(tables || []).forEach((t) => {
      map[t.tableId] = t
    })
    return map
  }, [tables])

  if (!isOpen) return null

  const handleCopyLink = async () => {
    try {
      await navigator.clipboard.writeText(lookupUrl)
    } catch {
      const ta = document.createElement('textarea')
      ta.value = lookupUrl
      document.body.appendChild(ta)
      ta.select()
      document.execCommand('copy')
      document.body.removeChild(ta)
    }
    setCopiedUrl(true)
    setTimeout(() => setCopiedUrl(false), 2000)
  }

  const handlePrint = () => {
    window.print()
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/85 p-3 backdrop-blur-sm sm:p-5 print:static print:inset-auto print:block print:bg-white print:p-0"
      onClick={onClose}
    >
      <div
        className="flex max-h-[92vh] w-full max-w-5xl flex-col overflow-hidden rounded-2xl border border-slate-700/80 bg-[#0d111b] shadow-2xl print:max-h-none print:max-w-none print:rounded-none print:border-0 print:bg-white print:shadow-none"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Modal Header (hidden in print) */}
        <div className="print-hidden flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 bg-slate-900/80 px-5 py-3.5">
          <div>
            <h3 className="flex items-center gap-2 text-base font-bold text-slate-50">
              <Printer className="h-4 w-4 text-amber-400" />
              Print, PDF Export &amp; QR Guest Lookup
            </h3>
            <p className="mt-0.5 text-xs text-slate-400">
              Vector print layouts ready for Save as PDF, reception desk binders, and entrance QR posters.
            </p>
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={handlePrint}
              className="inline-flex items-center gap-1.5 rounded-xl bg-gradient-to-r from-amber-500 to-orange-500 px-3.5 py-2 text-xs font-bold text-slate-950 hover:from-amber-400 hover:to-orange-400"
            >
              <Printer className="h-3.5 w-3.5" />
              Print / Save as PDF
            </button>
            <button
              type="button"
              onClick={onClose}
              className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-800 hover:text-slate-100"
              aria-label="Close export modal"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        </div>

        {/* Tabs (hidden in print) */}
        <div className="print-hidden flex flex-wrap items-center gap-1.5 border-b border-slate-800 bg-slate-950/60 px-5 py-2.5">
          {TABS.map((t) => {
            const Icon = t.icon
            const active = tab === t.id
            return (
              <button
                key={t.id}
                type="button"
                onClick={() => setTab(t.id)}
                className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-semibold transition-colors ${
                  active
                    ? 'border-amber-400/60 bg-amber-500/20 text-amber-200'
                    : 'border-slate-800 bg-slate-900/70 text-slate-400 hover:border-slate-700 hover:text-slate-200'
                }`}
              >
                <Icon className="h-3.5 w-3.5" />
                {t.label}
              </button>
            )
          })}
        </div>

        {/* Printable Sheet Preview */}
        <div className="print-sheet flex-1 overflow-y-auto bg-white p-6 text-slate-900 sm:p-8 print:overflow-visible print:p-4">
          {tab === 'master' && (
            <div>
              <div className="mb-5 flex flex-wrap items-center justify-between gap-4 border-b-2 border-slate-900 pb-4">
                <div>
                  <h2 className="text-2xl font-bold tracking-tight text-slate-900">
                    Shaadi Master Seating Chart
                  </h2>
                  <p className="text-xs text-slate-600">
                    {tables.length} Tables · {guests.length} Guests · Generated via Shaadi Seating Solver
                  </p>
                </div>
                <div className="flex items-center gap-3 rounded-lg border border-slate-300 bg-slate-50 px-3 py-2">
                  <QRCodeSVG value={lookupUrl} size={56} level="M" />
                  <div className="text-[11px] leading-tight">
                    <p className="font-bold text-slate-900">Find Your Table</p>
                    <p className="text-slate-600">Scan on phone</p>
                  </div>
                </div>
              </div>

              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3 print:grid-cols-3">
                {tables.map((t) => {
                  const occ = (t.seat_guest_ids || []).map((gid) => guestsById[gid]).filter(Boolean)
                  return (
                    <div
                      key={t.tableId}
                      className="break-inside-avoid rounded-lg border border-slate-300 p-3"
                    >
                      <div className="flex items-center justify-between border-b border-slate-200 pb-1.5">
                        <div>
                          <span className="text-sm font-bold text-slate-900">{t.tableId}</span>
                          <span className="ml-1.5 text-[10px] font-medium text-slate-500">
                            {t.zoneLabel}
                          </span>
                        </div>
                        <span className="text-[10px] font-semibold text-slate-600">
                          {occ.length}/{t.capacity || 10}
                        </span>
                      </div>
                      <ul className="mt-1.5 space-y-0.5 text-[11px] text-slate-800">
                        {occ.length === 0 ? (
                          <li className="italic text-slate-400">Empty table</li>
                        ) : (
                          occ.map((g) => (
                            <li key={g.guestId} className="flex items-center justify-between gap-2">
                              <span className="truncate">{g.name}</span>
                              <span className="shrink-0 text-[9px] font-semibold uppercase text-slate-500">
                                {[g.wheelchair && 'WC', g.elderly && 'ELD', g.vip && 'VIP']
                                  .filter(Boolean)
                                  .join('·')}
                              </span>
                            </li>
                          ))
                        )}
                      </ul>
                    </div>
                  )
                })}
              </div>
            </div>
          )}

          {tab === 'tents' && (
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 print:grid-cols-2">
              {tables.map((t) => {
                const occ = (t.seat_guest_ids || []).map((gid) => guestsById[gid]).filter(Boolean)
                const families = [...new Set(occ.map((g) => g.family_name).filter(Boolean))]
                return (
                  <div
                    key={t.tableId}
                    className="break-inside-avoid rounded-xl border-2 border-dashed border-slate-400 p-5 text-center"
                  >
                    <p className="text-[10px] font-semibold uppercase tracking-[0.2em] text-amber-700">
                      {t.zoneLabel}
                    </p>
                    <p className="mt-1 text-4xl font-black tracking-tight text-slate-900">
                      {t.tableId}
                    </p>
                    <p className="mt-2 text-xs font-semibold text-slate-700">
                      {families.length > 0 ? families.join(' · ') : 'Reserved / Open Table'}
                    </p>
                    <p className="mt-1 text-[10px] text-slate-500">
                      {occ.length} guests seated
                      {t.portable_heater_added ? ' · Heated Table' : ''}
                    </p>
                  </div>
                )
              })}
            </div>
          )}

          {tab === 'place_cards' && (
            <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-3 print:grid-cols-3">
              {sortedGuests.map((g) => (
                <div
                  key={g.guestId}
                  className="break-inside-avoid rounded-lg border border-dashed border-slate-400 px-3 py-4 text-center"
                >
                  <p className="text-[9px] font-semibold uppercase tracking-widest text-amber-700">
                    Welcome
                  </p>
                  <p className="mt-1 truncate text-sm font-bold text-slate-900">{g.name}</p>
                  <p className="text-[10px] text-slate-500">{g.family_name}</p>
                  <div className="mt-2 inline-flex items-center gap-1 rounded-full bg-slate-900 px-2.5 py-0.5 text-[10px] font-bold text-white">
                    {g.table_id || 'Unseated'}
                  </div>
                  {(g.wheelchair || g.elderly || g.vip) && (
                    <p className="mt-1 text-[9px] font-semibold uppercase text-slate-600">
                      {[g.wheelchair && 'Accessible', g.elderly && 'Elder', g.vip && 'VIP']
                        .filter(Boolean)
                        .join(' · ')}
                    </p>
                  )}
                </div>
              ))}
            </div>
          )}

          {tab === 'directory' && (
            <div>
              <h2 className="mb-3 border-b-2 border-slate-900 pb-2 text-lg font-bold text-slate-900">
                Alphabetical Guest Directory ({sortedGuests.length} Guests)
              </h2>
              <table className="w-full border-collapse text-left text-xs">
                <thead>
                  <tr className="border-b border-slate-400 bg-slate-100 text-[10px] uppercase tracking-wider text-slate-700">
                    <th className="px-2 py-1.5">Guest Name</th>
                    <th className="px-2 py-1.5">Family</th>
                    <th className="px-2 py-1.5">Table</th>
                    <th className="px-2 py-1.5">Zone</th>
                    <th className="px-2 py-1.5">Notes</th>
                  </tr>
                </thead>
                <tbody>
                  {sortedGuests.map((g) => {
                    const tbl = tablesById[g.table_id]
                    return (
                      <tr key={g.guestId} className="border-b border-slate-200">
                        <td className="px-2 py-1 font-medium text-slate-900">{g.name}</td>
                        <td className="px-2 py-1 text-slate-700">{g.family_name}</td>
                        <td className="px-2 py-1 font-mono font-bold text-slate-900">
                          {g.table_id || '—'}
                        </td>
                        <td className="px-2 py-1 text-slate-600">{tbl?.zoneLabel || '—'}</td>
                        <td className="px-2 py-1 text-[10px] text-slate-500">
                          {[g.wheelchair && 'Wheelchair', g.elderly && 'Elder', g.vip && 'VIP', g.is_late_rsvp && 'Late RSVP']
                            .filter(Boolean)
                            .join(', ')}
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          )}

          {tab === 'qr' && (
            <div className="mx-auto flex max-w-md flex-col items-center justify-center rounded-2xl border-4 border-double border-amber-700/70 bg-amber-50/40 px-8 py-10 text-center">
              <p className="text-xs font-bold uppercase tracking-[0.25em] text-amber-800">
                Welcome to the Celebration
              </p>
              <h2 className="mt-2 text-3xl font-black tracking-tight text-slate-900">
                Find Your Table
              </h2>
              <p className="mt-2 text-xs leading-relaxed text-slate-600">
                Scan the QR code below with your phone camera and type your name or family surname
                to see your table and zone instantly.
              </p>
              <div className="my-6 rounded-2xl border-2 border-slate-900 bg-white p-5 shadow-md">
                <QRCodeSVG value={lookupUrl} size={200} level="H" />
              </div>
              <p className="break-all font-mono text-[11px] text-slate-700">{lookupUrl}</p>

              <div className="print-hidden mt-5 flex flex-wrap items-center justify-center gap-2">
                <button
                  type="button"
                  onClick={handleCopyLink}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-800 hover:bg-slate-100"
                >
                  {copiedUrl ? <Check className="h-3.5 w-3.5 text-emerald-600" /> : <Copy className="h-3.5 w-3.5" />}
                  {copiedUrl ? 'Link Copied' : 'Copy Link'}
                </button>
                <button
                  type="button"
                  onClick={onOpenLookup}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-semibold text-white hover:bg-slate-800"
                >
                  <ExternalLink className="h-3.5 w-3.5" />
                  Preview Lookup Page
                </button>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
