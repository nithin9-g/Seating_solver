/**
 * Instant client-side hard-constraint validator mirroring backend/solver.py rules.
 * Used during drag-and-drop & tap-to-move to highlight drop targets emerald (valid)
 * or rose (invalid) with clear hover/tooltip reasons at 60fps.
 */

export function tableHasTag(table, tag) {
  if (!table) return false
  return table.zone === tag || (Array.isArray(table.tags) && table.tags.includes(tag))
}

export function buildSymmetricRivalMap(guests) {
  const map = {}
  const list = guests || []
  const validIds = new Set(list.map((g) => g.guestId))
  list.forEach((g) => {
    const gid = g.guestId
    if (!map[gid]) map[gid] = new Set()
    ;(g.avoid_guest_ids || []).forEach((rid) => {
      if (validIds.has(rid) && rid !== gid) {
        map[gid].add(rid)
        if (!map[rid]) map[rid] = new Set()
        map[rid].add(gid)
      }
    })
  })
  return map
}

export function validateClientMove({
  movingGuestIds,
  targetTable,
  tablesById,
  guestsById,
  assignments,
  rivalMap,
}) {
  const reasons = []
  if (!movingGuestIds || movingGuestIds.length === 0) {
    return { valid: false, reasons: ['Select a guest or family to move'] }
  }
  if (!targetTable) {
    return { valid: false, reasons: ['Target table not found'] }
  }

  const targetId = targetTable.tableId
  const movingGuests = movingGuestIds.map((gid) => guestsById[gid]).filter(Boolean)
  if (movingGuests.length === 0) {
    return { valid: false, reasons: ['Guest not found'] }
  }

  if (movingGuests.every((g) => assignments?.[g.guestId] === targetId)) {
    return { valid: false, isSameTable: true, reasons: [`Already at ${targetId}`] }
  }

  if (targetTable.is_locked) {
    reasons.push(`${targetId} is locked`)
  }

  const checkedSourceLocks = new Set()
  movingGuests.forEach((g) => {
    if (g.is_locked) reasons.push(`${g.name} is pinned`)
    const srcTid = assignments?.[g.guestId]
    if (srcTid && !checkedSourceLocks.has(srcTid) && tablesById?.[srcTid]?.is_locked) {
      checkedSourceLocks.add(srcTid)
      reasons.push(`Source table ${srcTid} is locked`)
    }
  })

  const movingSet = new Set(movingGuestIds)
  const incoming = movingGuests.filter((g) => assignments?.[g.guestId] !== targetId)
  const existingAtTarget = (targetTable.seat_guest_ids || []).filter((gid) => !movingSet.has(gid))
  const cap = Number(targetTable.capacity || 10)

  if (existingAtTarget.length + incoming.length > cap) {
    const open = Math.max(0, cap - existingAtTarget.length)
    reasons.push(`Full / low capacity (${open} open, need ${incoming.length})`)
  }

  incoming.forEach((g) => {
    if (g.wheelchair && !tableHasTag(targetTable, 'accessible')) {
      reasons.push(`${g.name} needs wheelchair access`)
    }
    const rSet = rivalMap?.[g.guestId]
    if (rSet) {
      const hitId = existingAtTarget.find((oid) => rSet.has(oid))
      if (hitId) {
        const hitGuest = guestsById[hitId]
        reasons.push(`Rival conflict: ${hitGuest?.family_name || hitGuest?.name || hitId} at ${targetId}`)
      }
    }
  })

  const deduped = [...new Set(reasons)]
  return { valid: deduped.length === 0, reasons: deduped }
}

export function formatRelativeTime(isoString, nowMs = Date.now()) {
  if (!isoString) return 'Not saved yet'
  const ts = Date.parse(isoString)
  if (Number.isNaN(ts)) return 'Saved recently'
  const diffSec = Math.max(0, Math.floor((nowMs - ts) / 1000))
  if (diffSec < 10) return 'Saved just now'
  if (diffSec < 60) return `Saved ${diffSec}s ago`
  const diffMin = Math.floor(diffSec / 60)
  if (diffMin < 60) return `Saved ${diffMin} min ago`
  const diffHr = Math.floor(diffMin / 60)
  if (diffHr < 24) return `Saved ${diffHr}h ago`
  const diffDay = Math.floor(diffHr / 24)
  return `Saved ${diffDay}d ago`
}

export function getGuestPipMeta(guest) {
  if (!guest) {
    return {
      key: 'empty',
      label: 'Empty seat',
      shapeClass: 'rounded-full bg-slate-800 border border-dashed border-slate-700/80',
    }
  }
  if (guest.is_late_rsvp) {
    return {
      key: 'late',
      label: 'Late RSVP',
      shapeClass: 'rounded-full bg-emerald-400 ring-1 ring-emerald-200',
    }
  }
  if (guest.wheelchair) {
    return {
      key: 'wheelchair',
      label: 'Wheelchair',
      shapeClass: 'rounded-[2px] bg-cyan-400 ring-1 ring-cyan-200/60',
    }
  }
  if (guest.elderly) {
    return {
      key: 'elderly',
      label: 'Elder',
      shapeClass: 'rotate-45 rounded-[1px] bg-orange-400',
    }
  }
  if (guest.vip) {
    return {
      key: 'vip',
      label: 'VIP',
      shapeClass: 'rounded-full bg-amber-300 ring-1 ring-amber-100',
    }
  }
  return {
    key: 'standard',
    label: 'Standard guest',
    shapeClass: 'rounded-full bg-slate-400/80',
  }
}

export function buildWhatsAppUpdateText(lastDiff) {
  const lines = ['Namaste! Updated Shaadi Seating Assignments:']
  const moved = lastDiff?.moved_guests || []
  const added = lastDiff?.newly_seated || []

  if (added.length > 0) {
    lines.push('')
    lines.push('New Late RSVP Guests Seated:')
    added.forEach((g) => {
      lines.push(`- ${g.name}: Welcome to ${g.toTable}`)
    })
  }
  if (moved.length > 0) {
    lines.push('')
    lines.push('Updated Table Shifts:')
    moved.forEach((m) => {
      lines.push(`- ${m.name}: Moved from ${m.fromTable} -> ${m.toTable}`)
    })
  }
  if (added.length === 0 && moved.length === 0) {
    lines.push('All guests remain at their assigned tables.')
  }
  return lines.join('\n')
}
