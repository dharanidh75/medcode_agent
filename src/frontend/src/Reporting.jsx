import { useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { apiFetch } from './api';
import './reporting.css';

function Snapshot({ path, children }) {
  const [snapshot, setSnapshot] = useState(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    async function load() {
      try {
        const response = await apiFetch(path, { signal: controller.signal });
        const data = response.ok ? await response.json() : null;
        if (!controller.signal.aborted) setSnapshot({ data, status: response.status });
      } catch {
        if (!controller.signal.aborted) setSnapshot({ status: 0 });
      }
    }
    load();
    return () => controller.abort();
  }, [path, attempt]);

  function refresh() {
    setSnapshot(null);
    setAttempt(n => n + 1);
  }

  if (!snapshot) return <p role="status">Loading…</p>;
  return <main className="page-container reporting">
    <div className="report-tools">
      <Link to="/processed" className="back-link">Processed records</Link>
      <button className="btn-secondary btn-small" onClick={refresh}>Refresh</button>
    </div>
    {snapshot.data ? children(snapshot.data) : <p role="alert">
      {snapshot.status === 409 ? 'Report unavailable. Verify the saved decisions and source evidence.' : 'Unable to load this view. Refresh to retry.'}
    </p>}
  </main>;
}

const labels = { reviewed: 'Reviewed', partial: 'Review in progress', unreviewed: 'No saved review',
  pending: 'Queued', processing: 'Processing', failed: 'Failed' };

export function Dashboard() {
  const [limit, setLimit] = useState(100);
  return <Snapshot key={limit} path={'/dashboard?limit=' + limit}>{({ total, counts }) => <>
    <h1 className="page-title">Review dashboard</h1>
    <label>Latest <select value={limit} onChange={e => setLimit(Number(e.target.value))}>
      {[25,100,500].map(n => <option key={n}>{n}</option>)}
    </select> requests</label>
    <p className="page-subtitle">{total} records in this snapshot. Review progress measures workflow, not coding accuracy.</p>
    <div className="stats-row">{Object.entries(labels).map(([key, label]) =>
      <div className="stat-card" key={key}>
        <span className="stat-label">{label}</span>
        <span className="stat-value">{counts[key] || 0}</span>
        <progress aria-label={label} max={total || 1} value={counts[key] || 0} />
      </div>)}</div>
    <Link className="btn-primary" to="/processed">Open review queue</Link>
  </>}</Snapshot>;
}

export function ReportPage() {
  const { requestId } = useParams();
  return <Snapshot key={requestId} path={'/requests/' + encodeURIComponent(requestId) + '/report'}>{report => <ReportView report={report} />}</Snapshot>;
}

export function ReportView({ report }) {
  return <>
    <h1 className="page-title">Reviewed coding report</h1>
    <p>Request {report.request_id} · Revision {report.revision}</p>
    <p>{report.entries.length} reviewed codes · {report.entries.filter(e => e.decision === 'corrected').length} corrected · {report.withheld} findings withheld</p>
    <p className="page-subtitle">Confidential review snapshot. Evidence quotes may contain patient information. Verify against the original before use.</p>
    <div className="report-tools">
      <Link className="btn-secondary" to={'/review/' + report.request_id}>View evidence and history</Link>
      <button className="btn-primary" onClick={() => window.print()}>Print / Save PDF</button>
    </div>
    {report.entries.map(entry => <article className="stat-card" key={entry.position}>
      <h3>{entry.position}. {entry.system} · {entry.code}</h3>
      <p>{entry.decision === 'corrected' ? 'Reviewer correction from ' + entry.original : 'Approved suggestion'}</p>
      <small>Source evidence {entry.pages.length > 0 && '· Page ' + entry.pages.join(', ')}</small>
      <blockquote>{entry.evidence}</blockquote>
    </article>)}
  </>;
}
