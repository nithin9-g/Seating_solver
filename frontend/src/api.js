const API_BASE = (import.meta.env.VITE_API_URL || 'http://localhost:8000').replace(/\/$/, '')

async function request(path, options = {}) {
  const res = await fetch(`${API_BASE}${path}`, {
    headers: {
      'Content-Type': 'application/json',
      ...(options.headers || {}),
    },
    ...options,
  })
  let data = null
  try {
    data = await res.json()
  } catch {
    data = null
  }
  if (!res.ok) {
    let errMsg = data?.error || `Request failed (${res.status})`
    if (res.status === 404 && /Route not found/i.test(errMsg)) {
      errMsg = `${errMsg} — your deployed backend appears outdated. Redeploy shaadi-backend.zip to AWS Lambda (or set VITE_API_URL=http://localhost:8000 for local dev).`
    }
    const err = new Error(errMsg)
    err.status = res.status
    err.errorCode = data?.errorCode || null
    err.reasons = data?.reasons || null
    throw err
  }
  return data
}

const withEventId = (payload = {}, eventId = null) =>
  eventId ? { ...payload, eventId } : payload

export const api = {
  baseUrl: API_BASE,
  listEvents: () => request('/events'),
  createEvent: ({ name, tableCount, seatsPerTable }) =>
    request('/events', {
      method: 'POST',
      body: JSON.stringify({ name, tableCount, seatsPerTable }),
    }),
  getState: (eventId = null) =>
    request(eventId ? `/state?eventId=${encodeURIComponent(eventId)}` : '/state'),
  seedEvent: (eventId = null) =>
    request('/seed', {
      method: 'POST',
      body: JSON.stringify(withEventId({}, eventId)),
    }),
  runSolve: (mode = 'FULL', options = {}, eventId = null) =>
    request('/solve', {
      method: 'POST',
      body: JSON.stringify(withEventId({ mode, ...options }, eventId)),
    }),
  parseRsvp: (message, eventId = null) =>
    request('/parse-rsvp', {
      method: 'POST',
      body: JSON.stringify(withEventId({ message }, eventId)),
    }),
  submitLateRsvp: ({ message = '', parsed = null } = {}, eventId = null) =>
    request('/late-rsvp', {
      method: 'POST',
      body: JSON.stringify(withEventId(parsed ? { message, parsed } : { message }, eventId)),
    }),
  moveGuest: (payload, eventId = null) =>
    request('/move-guest', {
      method: 'POST',
      body: JSON.stringify(withEventId(payload, eventId)),
    }),
  restoreSnapshot: ({ assignments, removedGuestIds = [], tableLocks = null }, eventId = null) =>
    request('/restore-snapshot', {
      method: 'POST',
      body: JSON.stringify(withEventId({ assignments, removedGuestIds, tableLocks }, eventId)),
    }),
  revertDiff: (eventId = null) =>
    request('/revert-diff', {
      method: 'POST',
      body: JSON.stringify(withEventId({}, eventId)),
    }),
  toggleLock: (tableId, isLocked, eventId = null) =>
    request('/toggle-lock', {
      method: 'POST',
      body: JSON.stringify(withEventId({ tableId, is_locked: isLocked }, eventId)),
    }),
  convertZone: (tableId, zone = 'warm_zone', eventId = null) =>
    request('/convert-zone', {
      method: 'POST',
      body: JSON.stringify(withEventId({ tableId, zone }, eventId)),
    }),
  importCsv: (csvText, eventId = null, fileName = null) =>
    request('/import-csv', {
      method: 'POST',
      body: JSON.stringify(
        withEventId(fileName ? { csv: csvText, fileName } : { csv: csvText }, eventId),
      ),
    }),
  addFamily: (family, eventId = null) =>
    request('/add-family', {
      method: 'POST',
      body: JSON.stringify(withEventId(family, eventId)),
    }),
}
