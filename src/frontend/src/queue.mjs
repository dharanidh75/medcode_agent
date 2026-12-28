export function mergeQueue(previous, rows, dismissed) {
  const byId = new Map(previous.map(item => [item.requestId, item]));
  const seen = new Set();
  const saved = [];
  for (const row of rows) {
    const id = row.request_id;
    if (dismissed.has(id) || seen.has(id)) continue;
    seen.add(id);
    const old = byId.get(id);
    saved.push({
      localId: old?.localId ?? id, requestId: id, name: row.filename || 'Document',
      size: old?.size || 0, status: row.status, error: row.error_message,
      stalled: row.stalled, count: row.count
    });
  }
  return [...previous.filter(item => !seen.has(item.requestId)), ...saved];
}
