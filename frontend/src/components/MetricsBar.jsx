import React from 'react'
import {
  Users,
  Sparkles,
  ShieldCheck,
  ShieldAlert,
  AlertTriangle,
  ArrowLeftRight,
  Info,
} from 'lucide-react'

function MetricCard({ label, value, sub, tooltip, icon: Icon, tone = 'slate', badge, onClick }) {
  const toneClasses = {
    slate: 'border-slate-800 bg-slate-900/80 text-slate-100',
    emerald: 'border-emerald-500/30 bg-emerald-950/25 text-emerald-300',
    amber: 'border-amber-500/35 bg-amber-950/25 text-amber-300',
    rose: 'border-rose-500/40 bg-rose-950/30 text-rose-300',
    cyan: 'border-cyan-500/30 bg-cyan-950/25 text-cyan-300',
  }

  const iconTone = {
    slate: 'text-slate-400 bg-slate-800/80',
    emerald: 'text-emerald-400 bg-emerald-500/15',
    amber: 'text-amber-400 bg-amber-500/15',
    rose: 'text-rose-400 bg-rose-500/15',
    cyan: 'text-cyan-400 bg-cyan-500/15',
  }

  const Comp = onClick ? 'button' : 'div'

  return (
    <Comp
      type={onClick ? 'button' : undefined}
      onClick={onClick}
      title={tooltip}
      className={`w-full rounded-xl border px-3.5 py-3 text-left backdrop-blur-sm transition-colors ${toneClasses[tone]} ${
        onClick ? 'cursor-pointer hover:border-amber-400/60 hover:bg-slate-900' : ''
      }`}
    >
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="flex items-center gap-1 text-[11px] font-medium uppercase tracking-wider text-slate-400">
            {label}
            {tooltip && <Info className="h-3 w-3 shrink-0 text-slate-500" />}
          </p>
          <div className="mt-1 flex items-baseline gap-2">
            <span className="text-xl font-bold tracking-tight text-slate-50">{value}</span>
            {badge && (
              <span className="rounded-full border border-slate-700 bg-slate-800/90 px-2 py-0.5 text-[10px] font-semibold text-slate-300">
                {badge}
              </span>
            )}
          </div>
          {sub && <p className="mt-0.5 truncate text-[11px] text-slate-400">{sub}</p>}
        </div>
        <div className={`rounded-lg p-2 ${iconTone[tone]}`}>
          <Icon className="h-4 w-4" />
        </div>
      </div>
    </Comp>
  )
}

export default function MetricsBar({ metrics, canOpenDiff, onOpenDiff }) {
  const m = metrics || {}
  const seated = m.seatedCount ?? 0
  const cap = m.totalCapacity ?? 0
  const buffer = m.bufferSeats ?? Math.max(0, cap - seated)
  const harmony = Number(m.harmonyScore ?? 0)
  const hardViolations = m.hardViolations ?? 0
  const softAlerts = m.softAlerts ?? 0
  const moves = m.lastResolveMoves ?? 0
  const added = m.lastResolveAdded ?? 0
  const conflictCount = seated > 0 ? (m.conflictAlerts || []).length : 0

  const elderlyTotal = m.elderlyCount || 0
  const elderlyAtWarm = m.elderlyAtWarm ?? Math.max(0, elderlyTotal - (m.elderlyUnwarmed || 0))
  const warmSeats = m.warmZoneSeats ?? 0
  const vipTotal = m.vipCount || 0
  const vipAtStage = m.vipAtStage ?? Math.max(0, vipTotal - (m.vipUnstaged || 0))
  const stageSeats = m.stageViewSeats ?? 0

  const harmonyTone = harmony >= 85 ? 'emerald' : harmony >= 65 ? 'amber' : 'rose'
  const hardTone = hardViolations === 0 ? 'emerald' : 'rose'
  const alertTone = conflictCount > 0 ? 'amber' : 'slate'

  return (
    <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
      <MetricCard
        label="Seated"
        value={`${seated}/${cap}`}
        badge={`${buffer} buffer`}
        sub={
          m.totalGuests
            ? `${m.totalGuests} total RSVPs · ${m.lockedTablesCount || 0} locked`
            : 'Load guest data or upload CSV'
        }
        tooltip={`${seated} of ${m.totalGuests || 0} guests seated across ${cap} hall seats (${buffer} open buffer seats).`}
        icon={Users}
        tone={seated > 0 ? 'cyan' : 'slate'}
      />
      <MetricCard
        label="Harmony Score"
        value={seated > 0 ? `${harmony.toFixed(1)}/100` : '—'}
        sub={
          seated > 0
            ? `${elderlyAtWarm}/${elderlyTotal} elders warm · ${vipAtStage}/${vipTotal} VIPs stage`
            : 'Run Auto-Solver to score'
        }
        tooltip={`Warm Zone: ${elderlyAtWarm} of ${elderlyTotal} elderly guests seated in ${warmSeats} heated seats. Stage View: ${vipAtStage} of ${vipTotal} VIP guests seated in ${stageSeats} front-stage seats. Penalty breakdown: split families ${m.penaltySplit ?? 0}, warm ${m.penaltyWarm ?? 0}, VIP ${m.penaltyVip ?? 0}.`}
        icon={Sparkles}
        tone={seated > 0 ? harmonyTone : 'slate'}
      />
      <MetricCard
        label="Hard Violations"
        value={hardViolations}
        sub={hardViolations === 0 ? 'Rivals & wheelchair clear' : 'Review conflict panel'}
        tooltip="Hard constraints: zero rival pairs at the same table, all wheelchair guests at accessible tables, and table capacity not exceeded."
        icon={hardViolations === 0 ? ShieldCheck : ShieldAlert}
        tone={hardTone}
      />
      <MetricCard
        label="Soft Alerts"
        value={softAlerts}
        sub={
          seated === 0
            ? 'Run Auto-Solver to evaluate'
            : conflictCount > 0
              ? `${conflictCount} action alert(s) active`
              : `${m.splitFamilies || 0} split · ${m.vipUnstaged || 0} VIP unstaged`
        }
        tooltip={`Elders outside warm zone: ${m.elderlyUnwarmed || 0}. VIPs outside stage view: ${m.vipUnstaged || 0}. Extra family table splits (beyond minimum needed for >10 clans): ${m.extraFamilySplits || 0}.`}
        icon={AlertTriangle}
        tone={alertTone}
      />
      <MetricCard
        label="Last Re-Solve Moves"
        value={moves}
        badge={added > 0 ? `+${added} new` : undefined}
        sub={
          canOpenDiff
            ? 'Click to compare Before / After'
            : moves === 0 && added === 0
              ? 'No late re-solve yet'
              : 'Minimal disruption mode'
        }
        tooltip="Click to view the Before / After diff and revert the latest re-solve."
        icon={ArrowLeftRight}
        tone={moves > 0 || added > 0 ? 'amber' : 'slate'}
        onClick={canOpenDiff ? onOpenDiff : undefined}
      />
    </div>
  )
}
