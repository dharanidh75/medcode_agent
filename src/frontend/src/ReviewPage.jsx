import { highlightParts, draftCodes, decisions, progress } from './review.mjs';
import { apiFetch } from './api.js';
import { useEffect, useState } from 'react';
import { useParams, useNavigate, Link } from 'react-router-dom';
import { supabase } from './supabaseClient';
import { ArrowLeft, Stethoscope, Scissors, Copy, Check } from 'lucide-react';

import ReviewHistory from './ReviewHistory';

export default function ReviewPage() {
  const { requestId } = useParams();
  return <Review key={requestId} requestId={requestId} />;
}

function Review({ requestId }) {
  const navigate = useNavigate();
  
  const [request, setRequest] = useState(null);
  const [localResults, setLocalResults] = useState([]);
  const [editor, setEditor] = useState(null);
  const [stale, setStale] = useState(false);
  const {resolved, flagged, complete} = progress(localResults);
  const dirty = editor !== null || localResults !== request?.results && localResults.length > 0;

  useEffect(() => {
    if (!dirty || saving) return;
    const warn = event => { event.preventDefault(); event.returnValue = true; };
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, [dirty, saving]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState(null);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    let active = true;
    apiFetch('/requests/' + requestId)
      .then(response => response.ok ? response.json() : Promise.reject())
      .then(data => {
        if (!active) return;
        setRequest(data);
        setLocalResults(data.results || []);
      })
      .catch(() => { if (active) setSaveError('Unable to load review. Please retry.'); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [requestId]);

  useEffect(() => {
    if (!request) return;
    const channel = supabase.channel('review-changes-' + requestId)
      .on('postgres_changes', { event: 'UPDATE', schema: 'public', table: 'requests', filter: 'request_id=eq.' + requestId }, ({new: row}) => {
        if (row.review_version > request.review_version) setStale(true);
        else if (request.status !== 'done' && row.status !== request.status) {
          setRequest(row);
          setLocalResults(row.results || []);
        }
      }).subscribe();
    return () => { supabase.removeChannel(channel); };
  }, [request, requestId]);

  const handleSave = async () => {
    setSaving(true);
    setSaveError(null);
    
    try {
      const response = await apiFetch(`/requests/${requestId}/corrections`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-Review-Version': String(request.review_version) },
        body: JSON.stringify(decisions(localResults))
      });
      
      if (response.status === 409) {
        setStale(true);
        setSaving(false);
        return;
      }
      if (response.status === 422) throw new Error('Check evidence and replacement code formats. Use Approve for an unchanged code.');
      if (!response.ok) throw new Error('Failed to save');
      

      navigate('/processed');
    } catch (err) {
      setSaveError(err.message || 'Save failed. Try again.');
      setSaving(false);
    }
  };

  function decide(index, status, code = null) {
    setLocalResults(rows => rows.map((row, i) => i !== index ? row :
      { ...row, status, corrected_code: code }));
    setEditor(null);
    setSaveError(null);
  }

  const handleCopyAll = () => {
    if (!localResults.length) return;
    
    const textToCopy = draftCodes(localResults);

    navigator.clipboard.writeText(textToCopy).then(() => {
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    });
  };

  const renderHighlightedText = () => {
    if (!request || !request.raw_input) return null;
    
    const parts = highlightParts(request.raw_input, localResults);
    return <div>{parts.map(({text, marked}, index) =>
      marked ? <mark className="highlight" key={index}>{text}</mark> : text
    )}</div>;
  };

  if (loading) return <div className="page-container"><p>Loading request details...</p></div>;
  if (!request) return <div className="page-container"><p>{saveError}</p></div>;

  return (
    <div className="page-container" style={{ maxWidth: '1200px' }}>
      <Link to="/processed" className="back-link" onClick={event => {
        if (dirty && !window.confirm('Discard unsaved decisions?')) event.preventDefault();
      }}>
        <ArrowLeft size={15} />
        Back to Processed Records
      </Link>
      <h1 className="page-title">Code Review</h1>
      <p className="page-subtitle">Verify each suggestion against the source before approval.</p>
      
      <p role="status">{resolved} of {localResults.length} suggestions reviewed · {flagged} flagged · Revision {request.review_version}</p>
      {request.review_version > 0 && <ReviewHistory requestId={requestId} />}
      {stale && <p role="alert">A newer review exists. Your draft is still here.
        <button className="btn-secondary" onClick={() => window.location.reload()}>Reload saved review</button>
      </p>}
      {!localResults.length && <p>{request.status === 'done' ? 'No suggestions available for review.' : 'Request status: ' + request.status}</p>}
      <div className="review-container">
        <div className="review-text-panel">
          <div className="form-group-title" style={{textAlign: 'left', marginBottom: '1.5rem'}}>Extracted Discharge Summary</div>
          {request.structured_text?.pages?.some(page => page.method === 'ocr') && (
            <p role="note">OCR was used. Check the extracted text against the original before approving codes.</p>
          )}
          {renderHighlightedText()}
          {request.structured_text?.withheld?.length > 0 && (
            <details>
              <summary>Withheld suggestions ({request.structured_text.withheld.length})</summary>
              <ul>{request.structured_text.withheld.map((item, index) => (
                <li key={index}>
                  <strong>{item.term}</strong> · {item.reason.replaceAll('_', ' ')}
                  <div>{item.source_span}</div>
                  <small>Pages {item.sources.map(source => source.page).join(', ')}</small>
                </li>
              ))}</ul>
            </details>
          )}
        </div>
        
        <div className="review-codes-panel">
          {localResults.map((res, i) => {
            const isProcedure = (res.category || '').toLowerCase().startsWith('proc');
            
            const alternatives = (res.candidates || []).filter(c => c.code !== res.matched_code);
            const supported = Boolean(res.source_span?.trim());
            const statusBadge = <strong>{res.status || 'unreviewed'}</strong>;

            return (
            <div key={i} className="code-card">
              <div className="code-card-header">
                <span className={`code-card-category ${isProcedure ? 'proc' : 'diag'}`}>
                  {isProcedure ? <Scissors size={13} /> : <Stethoscope size={13} />}
                  {res.code_system || res.category.toUpperCase()} · {res.concept}
                </span>
                <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                  {statusBadge}
                  <span className={`mini-code-badge ${isProcedure ? 'proc' : 'diag'}`}>{res.matched_code}</span>
                </div>
              </div>
              
              {res.ranking_version && res.ranking_version !== 'legacy' && (
                <small>Retrieval score {res.confidence_score.toFixed(2)} / 1 · {res.match_basis} · {res.ranking_version}
                  {' '}— ranking only, not clinical certainty</small>
              )}
              <div className="code-card-span">
                {res.sources?.length > 0 && <div><strong>{res.sources.map(source =>
                  `Page ${source.page} · ${source.method === 'ocr' ? 'OCR' : 'Text'}`
                ).join(', ')}</strong></div>}
                "{res.source_span || 'N/A'}"
              </div>
              
              <div style={{fontSize: '0.9rem', marginBottom: '1rem'}}>
                <strong>AI Description:</strong> {res.matched_description}
              </div>
              
              {res.status === 'corrected' && <p>Reviewer replacement · <strong>{res.corrected_code}</strong></p>}
              {!supported && <p>Missing source evidence. Flag for review.</p>}
              <fieldset disabled={saving || (editor !== null && editor.index !== i)}
                style={{border:0, padding:0, display:'flex', flexWrap:'wrap', gap:'0.5rem'}}>
                {editor?.index === i ? <>
                  <label>Replacement code
                    <input autoFocus maxLength={64} value={editor.value}
                      onChange={e => setEditor({index:i, value:e.target.value})} />
                  </label>
                  {alternatives.map(c => <button key={c.code} className="btn-secondary btn-small"
                    onClick={() => setEditor({index:i, value:c.code})}>{c.code} · {c.description}</button>)}
                  <small>Verify the code and evidence before applying. Format checks cannot confirm clinical accuracy.</small>
                  <button className="btn-primary btn-small" disabled={!editor.value.trim()}
                    onClick={() => decide(i, 'corrected', editor.value.trim().toUpperCase())}>Apply correction</button>
                  <button className="btn-secondary btn-small" onClick={() => setEditor(null)}>Cancel</button>
                </> : <>
                  {supported && res.status !== 'approved' && <button className="btn-secondary btn-small"
                    onClick={() => decide(i, 'approved')}>Approve original</button>}
                  {supported && <button className="btn-secondary btn-small"
                    onClick={() => setEditor({index:i, value:res.corrected_code || ''})}>Correct</button>}
                  {res.status !== 'flagged' && <button className="btn-secondary btn-small"
                    onClick={() => decide(i, 'flagged')}>Flag</button>}
                  {res.status !== 'unreviewed' && <button className="btn-secondary btn-small"
                    onClick={() => decide(i, 'unreviewed')}>Reopen</button>}
                  {res !== request.results[i] && <button className="btn-secondary btn-small"
                    onClick={() => setLocalResults(rows => rows.map((r,j) => i === j ? request.results[i] : r))}>Restore saved</button>}
                </>}
              </fieldset>
            </div>
            );
          })}
        </div>
      </div>
      
      {saveError && (
        <div style={{ marginTop: '1rem', padding: '0.75rem', backgroundColor: '#fee2e2', color: '#b91c1c', borderRadius: '4px', border: '1px solid #fecaca', fontSize: '0.9rem' }}>
          <strong>Error saving corrections:</strong> {saveError}
        </div>
      )}
      
      <div className="form-actions" style={{ marginTop: '1rem', display: 'flex', gap: '1rem' }}>
        <button className="btn-secondary" onClick={handleCopyAll} type="button">
          {copied ? <Check size={16} /> : <Copy size={16} />}
          {copied ? 'Copied!' : 'Copy Review Draft'}
        </button>
        <button className="btn-primary" onClick={handleSave} disabled={saving || stale || !!editor || !dirty || request.status !== 'done'}>
          {saving ? 'Saving...' : complete ? 'Save completed review' : 'Save partial review'}
        </button>
      </div>
    </div>
  );
}
