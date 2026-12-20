import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  Sparkles,
  Server,
  RefreshCw,
  AlertCircle,
  CheckCircle2,
  Settings,
  Printer,
  Clock,
  Lock,
  X,
  Database,
  AlertTriangle,
  Plus,
  Calendar,
} from 'lucide-react'
import { api } from './api'
import { downloadSampleCsv } from './sampleCsv'
import {
  buildSymmetricRivalMap,
  formatRelativeTime,
  validateClientMove,
} from './utils/validation'
import MetricsBar from './components/MetricsBar'
import FilterToolbar from './components/FilterToolbar'
import HallFloorPlan from './components/HallFloorPlan'
import TableInspectorModal from './components/TableInspectorModal'
import ControlPanel from './components/ControlPanel'
import AddFamilyModal from './components/AddFamilyModal'
import RsvpPreviewModal from './components/RsvpPreviewModal'
import DiffDrawer from './components/DiffDrawer'
import PrintExportModal from './components/PrintExportModal'
import GuestLookupView from './components/GuestLookupView'
import NewEventModal from './components/NewEventModal'

const DEFAULT_EVENT_ID = 'shaadi-2026'
const EVENT_STORAGE_KEY = 'shaadi_active_event_id'

function getInitialEventId() {
  try {
    return window.localStorage.getItem(EVENT_STORAGE_KEY) || DEFAULT_EVENT_ID
  } catch {
    return DEFAULT_EVENT_ID
  }
}

export default function App() {
  const [routeHash, setRouteHash] = useState(() =>
    typeof window !== 'undefined' ? window.location.hash : '',
  )

  const [events, setEvents] = useState([])
  const [activeEventId, setActiveEventId] = useState(getInitialEventId)
  const [newEventOpen, setNewEventOpen] = useState(false)
  const skipNextFetchRef = useRef(null)

  const [state, setState] = useState(null)
  const [loading, setLoading] = useState(true)
  const [busyAction, setBusyAction] = useState(null)
  const [error, setError] = useState('')
  const [isConflictError, setIsConflictError] = useState(false)
  const [toast, setToast] = useState(null) // { message, actionLabel?, onAction? }
  const toastTimerRef = useRef(null)

  const [searchQuery, setSearchQuery] = useState('')
  const [activeFilter, setActiveFilter] = useState('all')
  const [selectedTableId, setSelectedTableId] = useState(null)
  const [addFamilyOpen, setAddFamilyOpen] = useState(false)
  const [settingsOpen, setSettingsOpen] = useState(false)
  const [confirmSeedOpen, setConfirmSeedOpen] = useState(false)
  const [diffOpen, setDiffOpen] = useState(false)
  const [printOpen, setPrintOpen] = useState(false)

  // WhatsApp RSVP starts empty (example shown as placeholder + "Try example" chip)
  const [rsvpMessage, setRsvpMessage] = useState('')
  const [parsedPreview, setParsedPreview] = useState(null)

  // Manual move (drag-and-drop or tap-to-move) state
  const [pendingMove, setPendingMove] = useState(null) // { label, guestIds, fromTableId, isFamily }

  // Undo / Redo assignment snapshots stack
  const [undoStack, setUndoStack] = useState([])
  const [redoStack, setRedoStack] = useState([])

  // Relative timestamp ticker ("Saved 2 min ago")
  const [nowMs, setNowMs] = useState(() => Date.now())

  useEffect(() => {
    const onHashChange = () => setRouteHash(window.location.hash)
    window.addEventListener('hashchange', onHashChange)
    return () => window.removeEventListener('hashchange', onHashChange)
  }, [])

  useEffect(() => {
    const timer = setInterval(() => setNowMs(Date.now()), 30000)
    return () => clearInterval(timer)
  }, [])

  const showToast = useCallback((message, action = null) => {
    if (toastTimerRef.current) clearTimeout(toastTimerRef.current)
    setToast({ message, action })
    toastTimerRef.current = setTimeout(() => setToast(null), action ? 5500 : 3400)
  }, [])

  const handleApiError = useCallback((err, prefix = '') => {
    if (err?.status === 409 || err?.errorCode === 'VERSION_CONFLICT') {
      setIsConflictError(true)
      setError('Someone else just updated this seating plan. Reload to review the latest version?')
    } else {
      setIsConflictError(false)
      setError(`${prefix}${err?.message || 'Unexpected error'}`)
    }
  }, [])

  const refreshEventsList = useCallback(async () => {
    try {
      const data = await api.listEvents()
      setEvents(Array.isArray(data?.events) ? data.events : [])
    } catch {
      // Non-blocking: dropdown still shows the active event fallback
    }
  }, [])

  const syncEventSummary = useCallback((nextState) => {
    if (!nextState?.eventId) return
    const tablesList = nextState.tables || []
    const summary = {
      eventId: nextState.eventId,
      name: nextState.name || (nextState.eventId === DEFAULT_EVENT_ID ? 'Shaadi 2026' : nextState.eventId),
      tableCount: nextState.tableCount ?? tablesList.length,
      seatsPerTable: nextState.seatsPerTable ?? (tablesList[0]?.capacity || 10),
      seatedCount: nextState.metrics?.seatedCount ?? Object.keys(nextState.assignments || {}).length,
      harmonyScore: Number(nextState.metrics?.harmonyScore ?? 0),
      updatedAt: nextState.updatedAt || null,
    }
    setEvents((prev) => {
      const idx = prev.findIndex((ev) => ev.eventId === summary.eventId)
      if (idx === -1) return [summary, ...prev]
      const copy = prev.slice()
      copy[idx] = { ...copy[idx], ...summary }
      return copy
    })
  }, [])

  const persistActiveEventId = useCallback((eventId) => {
    try {
      window.localStorage.setItem(EVENT_STORAGE_KEY, eventId)
    } catch {
      // Ignore storage quota / privacy mode errors
    }
  }, [])

  const resetFloorPlanView = useCallback(() => {
    setUndoStack([])
    setRedoStack([])
    setPendingMove(null)
    setSelectedTableId(null)
    setSearchQuery('')
    setActiveFilter('all')
    setParsedPreview(null)
    setDiffOpen(false)
  }, [])

  const resetViewStateForEventSwitch = useCallback(() => {
    resetFloorPlanView()
    setRsvpMessage('')
    setConfirmSeedOpen(false)
    setError('')
    setIsConflictError(false)
  }, [resetFloorPlanView])

  const fetchState = useCallback(
    async (targetEventId = activeEventId) => {
      setLoading(true)
      setError('')
      setIsConflictError(false)
      try {
        const data = await api.getState(targetEventId)
        setState(data)
        syncEventSummary(data)
      } catch (err) {
        handleApiError(err, 'Unable to reach the server: ')
      } finally {
        setLoading(false)
      }
    },
    [activeEventId, handleApiError, syncEventSummary],
  )

  useEffect(() => {
    refreshEventsList()
  }, [refreshEventsList])

  useEffect(() => {
    if (skipNextFetchRef.current === activeEventId) {
      skipNextFetchRef.current = null
      return
    }
    fetchState(activeEventId)
  }, [activeEventId, fetchState])

  const handleSwitchEvent = useCallback(
    (nextEventId) => {
      if (!nextEventId || nextEventId === activeEventId) return
      resetViewStateForEventSwitch()
      persistActiveEventId(nextEventId)
      setActiveEventId(nextEventId)
    },
    [activeEventId, persistActiveEventId, resetViewStateForEventSwitch],
  )

  const handleCreateEvent = useCallback(
    async ({ name, tableCount, seatsPerTable }) => {
      setBusyAction('create-event')
      setError('')
      setIsConflictError(false)
      try {
        const created = await api.createEvent({ name, tableCount, seatsPerTable })
        resetViewStateForEventSwitch()
        skipNextFetchRef.current = created.eventId
        persistActiveEventId(created.eventId)
        setActiveEventId(created.eventId)
        setState(created)
        syncEventSummary(created)
        refreshEventsList()
        showToast(
          `Created "${created.name}" (${created.tableCount} tables × ${created.seatsPerTable} seats = ${created.metrics?.totalCapacity ?? created.tableCount * created.seatsPerTable} seats).`,
        )
        return true
      } catch (err) {
        handleApiError(err)
        return false
      } finally {
        setBusyAction(null)
      }
    },
    [handleApiError, persistActiveEventId, refreshEventsList, resetViewStateForEventSwitch, showToast, syncEventSummary],
  )

  const tables = state?.tables || []
  const guests = state?.guests || []
  const metrics = state?.metrics || {}
  const lastDiff = state?.lastDiff || {}
  const hasPreviousSnapshot = Boolean(state?.previousSnapshot?.assignments)

  const guestsById = useMemo(() => {
    const map = {}
    guests.forEach((g) => {
      map[g.guestId] = g
    })
    return map
  }, [guests])

  const tablesById = useMemo(() => {
    const map = {}
    tables.forEach((t) => {
      map[t.tableId] = t
    })
    return map
  }, [tables])

  const rivalMap = useMemo(() => buildSymmetricRivalMap(guests), [guests])

  const existingFamilies = useMemo(() => {
    const names = [...new Set(guests.map((g) => g.family_name).filter(Boolean))]
    return names.sort((a, b) => a.localeCompare(b))
  }, [guests])

  const modifiedTableIds = useMemo(
    () => new Set(lastDiff?.modified_table_ids || []),
    [lastDiff],
  )

  const violationTableIds = useMemo(() => {
    const set = new Set()
    ;(metrics?.violationDetails || []).forEach((v) => {
      if (v.tableId) set.add(v.tableId)
    })
    return set
  }, [metrics])

  const recommendedHeaterTableId = useMemo(() => {
    const warmAlert = (metrics?.conflictAlerts || []).find(
      (a) => a.type === 'warm_zone_capacity' && a.recommendedTableId,
    )
    return warmAlert?.recommendedTableId || null
  }, [metrics])

  const matchingTableIds = useMemo(() => {
    const q = searchQuery.trim().toLowerCase()
    if (!q) return new Set()
    const hits = new Set()
    tables.forEach((t) => {
      if (
        (t.tableId || '').toLowerCase().includes(q) ||
        (t.zoneLabel || '').toLowerCase().includes(q)
      ) {
        hits.add(t.tableId)
        return
      }
      const matchedGuest = (t.seat_guest_ids || []).some((gid) => {
        const g = guestsById[gid]
        if (!g) return false
        return (
          (g.name || '').toLowerCase().includes(q) ||
          (g.family_name || '').toLowerCase().includes(q) ||
          (g.guestId || '').toLowerCase().includes(q)
        )
      })
      if (matchedGuest) hits.add(t.tableId)
    })
    return hits
  }, [searchQuery, tables, guestsById])

  const filterCounts = useMemo(
    () => ({
      all: tables.length,
      stage_view: tables.filter((t) => t.zone === 'stage_view').length,
      warm_zone: tables.filter((t) => t.zone === 'warm_zone').length,
      accessible: tables.filter((t) => t.zone === 'accessible').length,
      modified: modifiedTableIds.size,
    }),
    [tables, modifiedTableIds],
  )

  const selectedTable = useMemo(
    () => tables.find((t) => t.tableId === selectedTableId) || null,
    [tables, selectedTableId],
  )

  const selectedOccupants = useMemo(() => {
    if (!selectedTable) return []
    return (selectedTable.seat_guest_ids || []).map((gid) => guestsById[gid]).filter(Boolean)
  }, [selectedTable, guestsById])

  // Live validation across all 40 tables when dragging / tap-moving a guest or family
  const dropValidationByTable = useMemo(() => {
    if (!pendingMove) return null
    const map = {}
    tables.forEach((t) => {
      map[t.tableId] = validateClientMove({
        movingGuestIds: pendingMove.guestIds,
        targetTable: t,
        tablesById,
        guestsById,
        assignments: state?.assignments || {},
        rivalMap,
      })
    })
    return map
  }, [pendingMove, tables, tablesById, guestsById, state?.assignments, rivalMap])

  const runAction = useCallback(
    async (actionName, fn, successMessage, { pushUndo = false, undoMeta = null } = {}) => {
      setBusyAction(actionName)
      setError('')
      setIsConflictError(false)
      const prevAssignments = pushUndo && state?.assignments ? { ...state.assignments } : null
      try {
        const nextState = await fn()
        if (pushUndo) {
          if (undoMeta?.type === 'revert_diff') {
            setUndoStack((stack) => [...stack.slice(-19), { type: 'revert_diff', label: undoMeta.label }])
          } else if (prevAssignments) {
            setUndoStack((stack) => [
              ...stack.slice(-19),
              {
                type: 'snapshot',
                assignments: prevAssignments,
                tableLocks: undoMeta?.tableLocks || null,
                label: undoMeta?.label || actionName,
              },
            ])
          }
          setRedoStack([])
        }
        setState(nextState)
        syncEventSummary(nextState)
        if (successMessage) {
          const msgOrObj = successMessage(nextState)
          if (typeof msgOrObj === 'string') showToast(msgOrObj)
          else if (msgOrObj) showToast(msgOrObj.message, msgOrObj.action)
        }
        return nextState
      } catch (err) {
        handleApiError(err)
        return null
      } finally {
        setBusyAction(null)
      }
    },
    [state?.assignments, showToast, handleApiError, syncEventSummary],
  )

  const handleRequestSeed = () => {
    if (!state?.hasCustomCsv && activeEventId !== DEFAULT_EVENT_ID) {
      handleConfirmSeed()
      return
    }
    if (guests.length > 0) setConfirmSeedOpen(true)
    else handleConfirmSeed()
  }

  const handleConfirmSeed = async () => {
    setConfirmSeedOpen(false)
    const nextState = await runAction(
      'seed',
      () => api.seedEvent(activeEventId),
      (s) =>
        s.dataSource === 'csv'
          ? `Reloaded ${s.sourceFileName || 'CSV guest data'} (${s.metrics.totalGuests} guests) onto ${s.tables.length} empty tables (${s.metrics.seatedCount}/${s.metrics.totalCapacity}) — press Run Auto-Solver to arrange guests.`
          : `Loaded guest data (${s.metrics.totalGuests} guests) onto ${s.tables.length} empty tables (${s.metrics.seatedCount}/${s.metrics.totalCapacity}) — press Run Auto-Solver to arrange guests.`,
    )
    if (nextState) resetFloorPlanView()
  }

  const handleSolve = () =>
    runAction(
      'solve',
      () => api.runSolve('FULL', {}, activeEventId),
      (s) =>
        `Seated ${s.metrics.seatedCount}/${s.metrics.totalCapacity} · Harmony ${s.metrics.harmonyScore.toFixed(1)}/100 · ${s.metrics.hardViolations} hard violations.`,
      {
        pushUndo: (state?.metrics?.seatedCount || 0) > 0,
        undoMeta: { label: 'Auto-Solver' },
      },
    )

  const handleParsePreviewRsvp = async () => {
    if (!rsvpMessage.trim()) return
    setBusyAction('parse')
    setError('')
    setIsConflictError(false)
    try {
      const parsed = await api.parseRsvp(rsvpMessage.trim(), activeEventId)
      setParsedPreview(parsed)
    } catch (err) {
      handleApiError(err)
    } finally {
      setBusyAction(null)
    }
  }

  const handleConfirmLateRsvp = async ({ message, parsed }) => {
    const nextState = await runAction(
      'late',
      () => api.submitLateRsvp({ message, parsed }, activeEventId),
      (s) => ({
        message: `Added ${parsed.primary_family} (+${parsed.total_guests}) with ${s.metrics.lastResolveMoves} guest move(s).`,
        action: { label: 'View Diff', onClick: () => setDiffOpen(true) },
      }),
      {
        pushUndo: true,
        undoMeta: { type: 'revert_diff', label: `Late RSVP (${parsed.primary_family})` },
      },
    )
    if (nextState) {
      setRsvpMessage('')
      setParsedPreview(null)
      return true
    }
    return false
  }

  const handleToggleLock = (tableId, nextLocked) => {
    const prevLocked = Boolean(tablesById[tableId]?.is_locked)
    return runAction(
      'lock',
      () => api.toggleLock(tableId, nextLocked, activeEventId),
      () => `${tableId} ${nextLocked ? 'locked' : 'unlocked'}.`,
      {
        pushUndo: true,
        undoMeta: {
          label: `${nextLocked ? 'Lock' : 'Unlock'} ${tableId}`,
          tableLocks: { [tableId]: prevLocked },
        },
      },
    )
  }

  const handleConvertZone = (tableId) =>
    runAction(
      'convert',
      () => api.convertZone(tableId, 'warm_zone', activeEventId),
      (s) =>
        `Converted ${tableId} to Warm Zone (portable heater added). Warm seats: ${s.metrics.warmZoneSeats}.`,
    )

  const handleDragCancel = useCallback(() => {
    setPendingMove((cur) => (cur?.source === 'drag' ? null : cur))
  }, [])

  const handleQuickMoveGuest = async (guest, toTableId) => {
    if (!guest || !toTableId) return
    await runAction(
      'move',
      () => api.moveGuest({ guestIds: [guest.guestId], toTableId }, activeEventId),
      () => ({
        message: `Moved ${guest.name} to ${toTableId}.`,
        action: {
          label: `Lock ${toTableId}`,
          onClick: () => handleToggleLock(toTableId, true),
        },
      }),
      { pushUndo: true, undoMeta: { label: `Move ${guest.name} → ${toTableId}` } },
    )
  }

  const handleDropOnTable = async (toTableId) => {
    if (!pendingMove) return
    const check = dropValidationByTable?.[toTableId]
    if (!check || check.isSameTable) {
      setPendingMove(null)
      return
    }
    if (!check.valid) {
      setError(`Cannot move ${pendingMove.label} to ${toTableId}: ${check.reasons.join(' · ')}`)
      setPendingMove(null)
      return
    }
    const moveSpec = pendingMove
    setPendingMove(null)
    setSelectedTableId(null)
    await runAction(
      'move',
      () => api.moveGuest({ guestIds: moveSpec.guestIds, toTableId }, activeEventId),
      () => ({
        message: `Moved ${moveSpec.label} to ${toTableId}.`,
        action: {
          label: `Lock ${toTableId}`,
          onClick: () => handleToggleLock(toTableId, true),
        },
      }),
      { pushUndo: true, undoMeta: { label: `Move ${moveSpec.label} → ${toTableId}` } },
    )
  }

  const handleUndo = useCallback(async () => {
    if (undoStack.length === 0 || busyAction) return
    const prevSnap = undoStack[undoStack.length - 1]
    setBusyAction('undo')
    setError('')
    setIsConflictError(false)
    try {
      if (prevSnap.type === 'revert_diff') {
        const nextState = await api.revertDiff(activeEventId)
        setState(nextState)
        syncEventSummary(nextState)
        setUndoStack((s) => s.slice(0, -1))
        setRedoStack([])
        showToast(`Undid ${prevSnap.label}.`)
      } else {
        const currentLocks = prevSnap.tableLocks
          ? Object.fromEntries(
              Object.keys(prevSnap.tableLocks).map((tid) => [
                tid,
                Boolean(tablesById[tid]?.is_locked),
              ]),
            )
          : null
        const currentSnap = {
          type: 'snapshot',
          assignments: { ...(state?.assignments || {}) },
          tableLocks: currentLocks,
          label: prevSnap.label,
        }
        const nextState = await api.restoreSnapshot(
          {
            assignments: prevSnap.assignments,
            tableLocks: prevSnap.tableLocks || null,
          },
          activeEventId,
        )
        setState(nextState)
        syncEventSummary(nextState)
        setUndoStack((s) => s.slice(0, -1))
        setRedoStack((s) => [...s.slice(-19), currentSnap])
        showToast(`Undid: ${prevSnap.label}.`)
      }
    } catch (err) {
      handleApiError(err)
    } finally {
      setBusyAction(null)
    }
  }, [undoStack, busyAction, state?.assignments, tablesById, showToast, handleApiError, activeEventId, syncEventSummary])

  const handleRedo = useCallback(async () => {
    if (redoStack.length === 0 || busyAction) return
    const nextSnap = redoStack[redoStack.length - 1]
    const currentLocks = nextSnap.tableLocks
      ? Object.fromEntries(
          Object.keys(nextSnap.tableLocks).map((tid) => [
            tid,
            Boolean(tablesById[tid]?.is_locked),
          ]),
        )
      : null
    const currentSnap = {
      type: 'snapshot',
      assignments: { ...(state?.assignments || {}) },
      tableLocks: currentLocks,
      label: nextSnap.label,
    }
    setBusyAction('redo')
    setError('')
    setIsConflictError(false)
    try {
      const nextState = await api.restoreSnapshot(
        {
          assignments: nextSnap.assignments,
          tableLocks: nextSnap.tableLocks || null,
        },
        activeEventId,
      )
      setState(nextState)
      syncEventSummary(nextState)
      setRedoStack((s) => s.slice(0, -1))
      setUndoStack((s) => [...s.slice(-19), currentSnap])
      showToast(`Redid: ${nextSnap.label}.`)
    } catch (err) {
      handleApiError(err)
    } finally {
      setBusyAction(null)
    }
  }, [redoStack, busyAction, state?.assignments, tablesById, showToast, handleApiError, activeEventId, syncEventSummary])

  const handleRevertDiff = async () => {
    const nextState = await runAction(
      'revert',
      () => api.revertDiff(activeEventId),
      () => 'Reverted the latest re-solve back to the previous seating plan.',
    )
    if (nextState) {
      setUndoStack([])
      setRedoStack([])
      return true
    }
    return false
  }

  // Keyboard shortcuts: Ctrl+Z / Ctrl+Shift+Z / Escape
  useEffect(() => {
    const onKeyDown = (e) => {
      if (e.key === 'Escape' && pendingMove) {
        setPendingMove(null)
        return
      }
      const tag = document.activeElement?.tagName
      if (tag === 'INPUT' || tag === 'TEXTAREA') return
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'z') {
        e.preventDefault()
        if (e.shiftKey) handleRedo()
        else handleUndo()
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [pendingMove, handleUndo, handleRedo])

  const handleImportCsv = async (csvText, fileName = null) => {
    setBusyAction('csv')
    setError('')
    setIsConflictError(false)
    try {
      const nextState = await api.importCsv(csvText, activeEventId, fileName)
      setState(nextState)
      syncEventSummary(nextState)
      resetFloorPlanView()
      const summary = nextState.importSummary || {}
      const warnSuffix =
        summary.warnings?.length > 0 ? ` (${summary.warnings.length} rival warning(s))` : ''
      const sourceLabel = nextState.sourceFileName || fileName || 'CSV'
      showToast(
        `Loaded ${summary.families_count ?? 0} families (${summary.guests_count ?? 0} guests) from ${sourceLabel} onto empty tables (${nextState.metrics.seatedCount}/${nextState.metrics.totalCapacity}) — press Run Auto-Solver to arrange guests${warnSuffix}.`,
      )
    } catch (err) {
      handleApiError(err)
    } finally {
      setBusyAction(null)
    }
  }

  const handleAddFamily = async (familyPayload) => {
    setBusyAction('add-family')
    setError('')
    setIsConflictError(false)
    try {
      const nextState = await api.addFamily(familyPayload, activeEventId)
      setState(nextState)
      syncEventSummary(nextState)
      const added = nextState.addedFamily || {}
      if (added.mode === 'LATE_RSVP') {
        setUndoStack((s) => [...s.slice(-19), { type: 'revert_diff', label: `Add ${added.family_name}` }])
        setRedoStack([])
      }
      const warnSuffix =
        added.warnings?.length > 0 ? ` (${added.warnings.length} rival warning(s))` : ''
      const modeLabel =
        added.mode === 'LATE_RSVP'
          ? `re-solved with ${nextState.metrics.lastResolveMoves} move(s)`
          : 'seated with initial solve'
      showToast(
        `Added ${added.family_name} (+${added.total_guests} guests) — ${modeLabel}${warnSuffix}.`,
        added.mode === 'LATE_RSVP'
          ? { label: 'View Diff', onClick: () => setDiffOpen(true) }
          : null,
      )
      return true
    } catch (err) {
      handleApiError(err)
      return false
    } finally {
      setBusyAction(null)
    }
  }

  const handleDownloadSampleCsv = () => {
    downloadSampleCsv()
    showToast('Downloaded shaadi_families_sample.csv (20 families, 141 guests).')
  }

  const openGuestLookupRoute = () => {
    setPrintOpen(false)
    window.location.hash = '#/find'
  }

  // Dedicated mobile-first QR Guest Lookup route
  if (routeHash === '#/find') {
    return (
      <GuestLookupView
        tables={tables}
        guests={guests}
        onBack={() => {
          window.location.hash = ''
        }}
      />
    )
  }

  const savedLabel = loading ? 'Loading...' : formatRelativeTime(state?.updatedAt, nowMs)
  const eventCapacity = metrics.totalCapacity ?? tables.reduce((acc, t) => acc + (t.capacity || 10), 0)
  const dropdownEvents = useMemo(() => {
    const hasActive = events.some((ev) => ev.eventId === activeEventId)
    if (hasActive) return events
    return [
      {
        eventId: activeEventId,
        name: state?.name || (activeEventId === DEFAULT_EVENT_ID ? 'Shaadi 2026' : activeEventId),
        tableCount: tables.length,
        seatsPerTable: tables[0]?.capacity || 10,
        seatedCount: metrics.seatedCount ?? 0,
        harmonyScore: Number(metrics.harmonyScore ?? 0),
      },
      ...events,
    ]
  }, [events, activeEventId, state?.name, tables, metrics.seatedCount, metrics.harmonyScore])

  return (
    <div className="min-h-screen text-slate-100">
      {/* Main App Shell (hidden during PDF/print export) */}
      <div className={printOpen ? 'print-hidden' : ''}>
        {/* Top Command Header */}
        <header className="sticky top-0 z-30 border-b border-slate-800/80 bg-[#07090f]/90 backdrop-blur-md">
          <div className="mx-auto flex max-w-[1600px] flex-wrap items-center justify-between gap-3 px-4 py-3 sm:px-6">
            <div className="flex items-center gap-3">
              <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-amber-400 to-orange-600 text-slate-950 shadow-lg shadow-amber-500/25">
                <Sparkles className="h-5 w-5" />
              </div>
              <div>
                <h1 className="text-sm font-bold tracking-tight text-slate-50 sm:text-base">
                  Shaadi Seating Solver
                </h1>
                <p className="text-[11px] text-slate-400">
                  {eventCapacity}-Seat Command Center · Hybrid Bin Packing + Simulated Annealing
                </p>
              </div>
            </div>

            <div className="relative flex flex-wrap items-center gap-2 text-[11px]">
              {/* Multi-Event Switcher */}
              <div className="flex items-center gap-1.5 rounded-full border border-slate-700/90 bg-slate-900/95 pl-2.5 pr-1 py-0.5">
                <Calendar className="h-3 w-3 shrink-0 text-amber-400" />
                <select
                  id="event-switcher-select"
                  name="eventId"
                  aria-label="Select event"
                  value={activeEventId}
                  disabled={!!busyAction}
                  onChange={(e) => handleSwitchEvent(e.target.value)}
                  className="max-w-[200px] cursor-pointer bg-transparent py-0.5 pr-1 text-[11px] font-semibold text-slate-100 focus:outline-none disabled:opacity-50"
                >
                  {dropdownEvents.map((ev) => (
                    <option key={ev.eventId} value={ev.eventId} className="bg-slate-900 text-slate-100">
                      {ev.name} ({ev.seatedCount ?? 0}/{(ev.tableCount || 0) * (ev.seatsPerTable || 10)})
                    </option>
                  ))}
                </select>
                <button
                  type="button"
                  disabled={!!busyAction}
                  onClick={() => setNewEventOpen(true)}
                  className="inline-flex items-center gap-1 rounded-full bg-amber-500/20 px-2.5 py-0.5 font-semibold text-amber-200 transition-colors hover:bg-amber-500/35 disabled:opacity-40"
                >
                  <Plus className="h-3 w-3" />
                  New Event
                </button>
              </div>

              <span className="inline-flex items-center gap-1.5 rounded-full border border-slate-800 bg-slate-900/90 px-2.5 py-1 text-slate-300">
                <Clock className="h-3 w-3 text-emerald-400" />
                {savedLabel}
              </span>

              <button
                type="button"
                disabled={tables.length === 0}
                onClick={() => setPrintOpen(true)}
                className="inline-flex items-center gap-1.5 rounded-full border border-amber-400/45 bg-amber-500/15 px-3 py-1 font-semibold text-amber-200 transition-colors hover:bg-amber-500/25 disabled:opacity-40"
              >
                <Printer className="h-3 w-3" />
                Export / QR
              </button>

              <button
                type="button"
                onClick={() => setSettingsOpen((o) => !o)}
                className={`inline-flex h-7 w-7 items-center justify-center rounded-full border transition-colors ${
                  settingsOpen
                    ? 'border-cyan-400/60 bg-cyan-500/15 text-cyan-200'
                    : 'border-slate-700 bg-slate-900 text-slate-300 hover:border-slate-500 hover:text-white'
                }`}
                title="Settings & System Info"
                aria-label="Settings and system info"
              >
                <Settings className="h-3.5 w-3.5" />
              </button>

              {settingsOpen && (
                <div className="absolute right-0 top-9 z-40 w-64 rounded-2xl border border-slate-700 bg-[#0d111b] p-3.5 shadow-2xl">
                  <div className="mb-2 flex items-center justify-between">
                    <span className="text-[11px] font-bold uppercase tracking-wider text-slate-300">
                      System &amp; Storage
                    </span>
                    <button
                      type="button"
                      onClick={() => setSettingsOpen(false)}
                      className="rounded p-0.5 text-slate-400 hover:bg-slate-800 hover:text-slate-100"
                    >
                      <X className="h-3 w-3" />
                    </button>
                  </div>
                  <div className="space-y-2 text-[11px] text-slate-400">
                    <div className="flex items-center justify-between rounded-lg bg-slate-950/70 px-2.5 py-1.5">
                      <span className="inline-flex items-center gap-1.5">
                        <Server className="h-3 w-3 text-emerald-400" />
                        Backend
                      </span>
                      <span className="font-mono text-slate-200">
                        {state?.storageBackend || 'connecting'}
                      </span>
                    </div>
                    <div className="flex items-center justify-between rounded-lg bg-slate-950/70 px-2.5 py-1.5">
                      <span>Revision</span>
                      <span className="font-mono text-slate-200">v{state?.version ?? 0}</span>
                    </div>
                    <button
                      type="button"
                      onClick={() => {
                        setSettingsOpen(false)
                        refreshEventsList()
                        fetchState(activeEventId)
                      }}
                      disabled={loading || !!busyAction}
                      className="inline-flex w-full items-center justify-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800 px-2.5 py-1.5 font-semibold text-slate-200 hover:border-slate-500 disabled:opacity-50"
                    >
                      <RefreshCw className={`h-3 w-3 ${loading ? 'animate-spin' : ''}`} />
                      Force Sync State
                    </button>
                  </div>
                </div>
              )}
            </div>
          </div>
        </header>

        <main className="mx-auto max-w-[1600px] space-y-4 px-4 py-4 sm:px-6">
          {/* Notifications */}
          {error && (
            <div
              className={`flex flex-wrap items-center justify-between gap-2 rounded-xl border px-4 py-2.5 text-xs ${
                isConflictError
                  ? 'border-amber-400/60 bg-amber-950/35 text-amber-100'
                  : 'border-rose-500/40 bg-rose-950/35 text-rose-200'
              }`}
            >
              <span className="flex items-center gap-2">
                <AlertCircle className={`h-4 w-4 shrink-0 ${isConflictError ? 'text-amber-300' : 'text-rose-400'}`} />
                {error}
              </span>
              <div className="flex items-center gap-2">
                {isConflictError && (
                  <button
                    type="button"
                    onClick={() => fetchState(activeEventId)}
                    className="inline-flex items-center gap-1 rounded-lg bg-amber-400 px-2.5 py-1 text-[11px] font-bold text-slate-950 hover:bg-amber-300"
                  >
                    <RefreshCw className="h-3 w-3" /> Reload
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => {
                    setError('')
                    setIsConflictError(false)
                  }}
                  className="rounded p-0.5 text-slate-300 hover:bg-slate-800"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              </div>
            </div>
          )}

          {toast && (
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-emerald-500/40 bg-emerald-950/35 px-4 py-2.5 text-xs text-emerald-200">
              <span className="flex items-center gap-2">
                <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-400" />
                {toast.message}
              </span>
              {toast.action && (
                <button
                  type="button"
                  onClick={toast.action.onClick}
                  className="inline-flex items-center gap-1 rounded-lg border border-emerald-400/50 bg-emerald-500/20 px-2.5 py-1 text-[11px] font-semibold text-emerald-100 hover:bg-emerald-500/30"
                >
                  {toast.action.label.startsWith('Lock') && <Lock className="h-3 w-3" />}
                  {toast.action.label}
                </button>
              )}
            </div>
          )}

          {/* Metrics Row */}
          <MetricsBar
            metrics={metrics}
            canOpenDiff={
              hasPreviousSnapshot ||
              (lastDiff?.moved_guests?.length || 0) > 0 ||
              (lastDiff?.newly_seated?.length || 0) > 0
            }
            onOpenDiff={() => setDiffOpen(true)}
          />

          {/* Main 2-column Command Layout */}
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-[minmax(0,1fr)_360px]">
            <div className="space-y-4">
              <FilterToolbar
                searchQuery={searchQuery}
                onSearchChange={setSearchQuery}
                activeFilter={activeFilter}
                onFilterChange={setActiveFilter}
                counts={filterCounts}
                matchCount={matchingTableIds.size}
                canUndo={undoStack.length > 0 && !busyAction}
                canRedo={redoStack.length > 0 && !busyAction}
                undoLabel={undoStack[undoStack.length - 1]?.label}
                redoLabel={redoStack[redoStack.length - 1]?.label}
                onUndo={handleUndo}
                onRedo={handleRedo}
              />

              <div className="space-y-3">
                {pendingMove && (
                  <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-cyan-400/60 bg-cyan-950/35 px-3.5 py-2 text-xs text-cyan-100">
                    <span>
                      Moving <strong>{pendingMove.label}</strong> — click or drop on a{' '}
                      <span className="font-semibold text-emerald-300">green table</span>. Red
                      tables show the conflict reason on hover.
                    </span>
                    <button
                      type="button"
                      onClick={() => setPendingMove(null)}
                      className="inline-flex items-center gap-1 rounded-lg border border-cyan-400/40 bg-slate-900/80 px-2 py-1 text-[11px] font-semibold text-cyan-100 hover:bg-slate-800"
                    >
                      <X className="h-3 w-3" /> Cancel
                    </button>
                  </div>
                )}
                <HallFloorPlan
                  tables={tables}
                  guestsById={guestsById}
                  totalGuests={guests.length}
                  seatedCount={metrics.seatedCount ?? 0}
                  totalCapacity={eventCapacity}
                  modifiedTableIds={modifiedTableIds}
                  searchQuery={searchQuery}
                  matchingTableIds={matchingTableIds}
                  activeFilter={activeFilter}
                  violationTableIds={violationTableIds}
                  recommendedHeaterTableId={recommendedHeaterTableId}
                  dropValidationByTable={dropValidationByTable}
                  isDragActive={Boolean(pendingMove)}
                  onStartMove={(moveSpec) => setPendingMove(moveSpec)}
                  onDragCancel={handleDragCancel}
                  onDropOnTable={handleDropOnTable}
                  onSelectTable={setSelectedTableId}
                  onToggleLock={handleToggleLock}
                />
              </div>
            </div>

            <ControlPanel
              metrics={metrics}
              lastDiff={lastDiff}
              rsvpMessage={rsvpMessage}
              familyCount={existingFamilies.length}
              hasPreviousSnapshot={hasPreviousSnapshot}
              onRsvpChange={setRsvpMessage}
              onRequestSeed={handleRequestSeed}
              onSolve={handleSolve}
              onParsePreviewRsvp={handleParsePreviewRsvp}
              onConvertZone={handleConvertZone}
              onImportCsv={handleImportCsv}
              onDownloadSampleCsv={handleDownloadSampleCsv}
              onOpenAddFamily={() => setAddFamilyOpen(true)}
              onOpenDiff={() => setDiffOpen(true)}
              onRevertDiff={handleRevertDiff}
              busyAction={busyAction}
              hasData={tables.length > 0 && guests.length > 0}
              hasCustomCsv={Boolean(state?.hasCustomCsv)}
              sourceFileName={state?.sourceFileName || ''}
            />
          </div>
        </main>
      </div>

      {/* Confirm Load Guest Data Modal */}
      {confirmSeedOpen && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/80 p-4 backdrop-blur-sm"
          onClick={() => setConfirmSeedOpen(false)}
        >
          <div
            className="w-full max-w-md rounded-2xl border border-slate-700 bg-[#0d111b] p-5 shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-start gap-3">
              <div className="rounded-xl bg-amber-500/15 p-2.5 text-amber-400">
                <AlertTriangle className="h-5 w-5" />
              </div>
              <div>
                <h3 className="text-sm font-bold text-slate-50">
                  {state?.hasCustomCsv
                    ? 'Reload guest data from CSV?'
                    : 'Load Shaadi 2026 guest data?'}
                </h3>
                <p className="mt-1 text-xs leading-relaxed text-slate-400">
                  {state?.hasCustomCsv ? (
                    <>
                      This will clear current seating and table locks, reset all tables to empty (
                      <strong>0/{eventCapacity}</strong>), and reload{' '}
                      <strong>{state.sourceFileName || 'your uploaded CSV'}</strong> ready for{' '}
                      <strong>Run Auto-Solver</strong>.
                    </>
                  ) : (
                    <>
                      This will replace your current <strong>{guests.length} guests</strong> and
                      table locks, arrange empty tables (<strong>0/{eventCapacity}</strong>), and
                      load the built-in 385-guest dataset ready for{' '}
                      <strong>Run Auto-Solver</strong>.
                    </>
                  )}
                </p>
              </div>
            </div>
            <div className="mt-5 flex items-center justify-end gap-2">
              <button
                type="button"
                onClick={() => setConfirmSeedOpen(false)}
                className="rounded-xl border border-slate-700 bg-slate-800 px-3.5 py-2 text-xs font-semibold text-slate-200 hover:bg-slate-700"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={handleConfirmSeed}
                className="inline-flex items-center gap-1.5 rounded-xl bg-amber-500 px-3.5 py-2 text-xs font-bold text-slate-950 hover:bg-amber-400"
              >
                <Database className="h-3.5 w-3.5" />
                Load guest data
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Table Inspector Modal */}
      <TableInspectorModal
        table={selectedTable}
        tables={tables}
        tablesById={tablesById}
        assignments={state?.assignments || {}}
        rivalMap={rivalMap}
        occupants={selectedOccupants}
        guestsById={guestsById}
        lastDiff={lastDiff}
        hasWarmZoneAlert={Boolean(recommendedHeaterTableId)}
        isBusy={!!busyAction}
        onClose={() => setSelectedTableId(null)}
        onToggleLock={handleToggleLock}
        onConvertToWarmZone={handleConvertZone}
        onStartMove={(moveSpec) => setPendingMove(moveSpec)}
        onDragCancel={handleDragCancel}
        onQuickMoveGuest={handleQuickMoveGuest}
      />

      {/* Add Family Onboarding Modal */}
      <AddFamilyModal
        isOpen={addFamilyOpen}
        existingFamilies={existingFamilies}
        hasExistingSeating={(metrics.seatedCount || 0) > 0}
        isBusy={busyAction === 'add-family'}
        onClose={() => setAddFamilyOpen(false)}
        onSubmit={handleAddFamily}
      />

      {/* Parse -> Preview -> Confirm RSVP Modal */}
      <RsvpPreviewModal
        isOpen={Boolean(parsedPreview)}
        parsedData={parsedPreview}
        existingFamilies={existingFamilies}
        isBusy={busyAction === 'late'}
        onClose={() => setParsedPreview(null)}
        onConfirm={handleConfirmLateRsvp}
      />

      {/* Before / After Diff Drawer */}
      <DiffDrawer
        isOpen={diffOpen}
        lastDiff={lastDiff}
        hasPreviousSnapshot={hasPreviousSnapshot}
        previousSnapshotSummary={state?.previousSnapshot?.metricsSummary}
        currentMetrics={metrics}
        isBusy={busyAction === 'revert'}
        onClose={() => setDiffOpen(false)}
        onRevert={handleRevertDiff}
      />

      {/* Printable PDF Export & QR Guest Lookup Modal */}
      <PrintExportModal
        isOpen={printOpen}
        tables={tables}
        guests={guests}
        guestsById={guestsById}
        onClose={() => setPrintOpen(false)}
        onOpenLookup={openGuestLookupRoute}
      />

      {/* New Event Modal */}
      <NewEventModal
        isOpen={newEventOpen}
        isBusy={busyAction === 'create-event'}
        onClose={() => setNewEventOpen(false)}
        onSubmit={handleCreateEvent}
      />
    </div>
  )
}
