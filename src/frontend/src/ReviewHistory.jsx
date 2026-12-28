import { useState } from 'react';
import { apiFetch } from './api.js';

export default function ReviewHistory({ requestId }) {
  const [versions, setVersions] = useState([]);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const last = versions.at(-1)?.review_version;

  async function load() {
    setBusy(true);
    setFailed(false);
    try {
      const query = last ? '?before=' + last : '';
      const response = await apiFetch('/requests/' + requestId + '/reviews' + query);
      if (!response.ok) throw new Error();
      const page = await response.json();
      setVersions(prev => [...prev, ...page]);
    } catch {
      setFailed(true);
    } finally {
      setBusy(false);
    }
  }

  return <section aria-label="Review history">
    {versions.map(v => <details key={v.review_version}>
      <summary>Revision {v.review_version} · {new Date(v.recorded_at).toLocaleString()}</summary>
      <ol>{v.decisions.map(d => <li key={d.position} value={d.position}>
        {d.model_code} · {d.status} {d.corrected_code && '→ ' + d.corrected_code}
      </li>)}</ol>
    </details>)}
    {failed && <p role="alert">Could not load history. Try again.</p>}
    {last !== 1 && <button className="btn-secondary btn-small" disabled={busy} onClick={load}>
      {busy ? 'Loading…' : last ? 'Older revisions' : 'View review history'}
    </button>}
  </section>;
}
