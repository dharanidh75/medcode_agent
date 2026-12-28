import { mergeQueue } from './queue.mjs';
import { apiFetch } from './api.js';
import { useEffect, useRef, useState, useCallback } from 'react';
import { Link } from 'react-router-dom';
import { supabase } from './supabaseClient';
import {
  Paperclip, FileText, FileImage, X, RotateCw, ArrowUpRight, SendHorizontal,
  Loader2, Clock, CheckCircle2, XCircle, Stethoscope
} from 'lucide-react';

const ACCEPTED = '.jpg,.jpeg,.webp,.png,.pdf,.txt,.md,.csv';

const STATUS_META = {
  uploading: { label: 'Uploading', icon: Loader2, spin: true, cls: 'pending' },
  pending: { label: 'Queued', icon: Clock, spin: false, cls: 'pending' },
  processing: { label: 'Extracting codes', icon: Loader2, spin: true, cls: 'processing' },
  done: { label: 'Done', icon: CheckCircle2, spin: false, cls: 'done' },
  failed: { label: 'Failed', icon: XCircle, spin: false, cls: 'failed' },
};

function fileTypeIcon(file) {
  if (file?.type?.startsWith('image/')) return FileImage;
  return FileText;
}

function formatSize(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function makeId() {
  return `q_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`;
}

function makeStagedId() {
  return `s_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`;
}

export default function UploadPage({ owner }) {
  const fileInputRef = useRef(null);
  const [isDragging, setIsDragging] = useState(false);
  const [staged, setStaged] = useState([]); // files attached but not yet submitted
  const [queue, setQueue] = useState([]); // session upload queue (submitted)

  const dismissed = useRef(new Set());
  const [queueError, setQueueError] = useState('');
  const [refresh, setRefresh] = useState(0);
  const active = queue.some(item => ['pending', 'processing'].includes(item.status) && !item.stalled);

  useEffect(() => {
    let timer;
    const controller = new AbortController();
    async function sync() {
      try {
        const response = await apiFetch('/queue', { signal: controller.signal });
        if (!response.ok) throw new Error();
        const rows = await response.json();
        if (controller.signal.aborted) return;
        setQueue(prev => mergeQueue(prev, rows, dismissed.current));
        setQueueError('');
      } catch {
        if (!controller.signal.aborted) setQueueError('Queue unavailable. Refresh to retry.');
      } finally {
        if (active && !controller.signal.aborted) timer = setTimeout(sync, 10000);
      }
    }
    sync();
    return () => { controller.abort(); clearTimeout(timer); };
  }, [active, refresh]);

  const uploadOne = useCallback(async (file) => {
    const localId = makeId();

    setQueue((prev) => [
      { localId, file, name: file.name, size: file.size, status: 'uploading', requestId: null, error: null, count: 0 },
      ...prev,
    ]);

    try {
      const body = new FormData();
      body.append('file', file);

      const response = await apiFetch(`/upload`, {
        method: 'POST',
        body,
      });

      if (!response.ok) {
        const errData = await response.json().catch(() => ({}));
        throw new Error(errData.detail || 'Upload failed');
      }

      const data = await response.json();
      const requestId = data.request_id || data.id;

      setQueue((prev) => {
        // Handle race condition: if realtime listener already added this request_id
        const alreadyExists = prev.some(item => item.requestId === requestId && item.localId !== localId);
        if (alreadyExists) {
           return prev.map(item => {
               if (item.requestId === requestId) {
                   return { ...item, size: file.size, name: file.name };
               }
               return item;
           }).filter(item => item.localId !== localId);
        }
        
        return prev.map((item) => (
          item.localId === localId
            ? { ...item, file: null, requestId, status: data.status || 'pending' }
            : item
        ));
      });
    } catch (err) {
      setQueue((prev) => prev.map((item) => (
        item.localId === localId
          ? { ...item, status: 'failed', error: err.message }
          : item
      )));
    }
  }, []);

  const handleFiles = (fileList) => {
    const files = Array.from(fileList || []);
    if (files.length === 0) return;
    setStaged((prev) => [
      ...prev,
      ...files.map((file) => ({ stagedId: makeStagedId(), file, name: file.name, size: file.size })),
    ]);
  };

  const removeStagedFile = (stagedId) => {
    setStaged((prev) => prev.filter((f) => f.stagedId !== stagedId));
  };

  const handleSubmit = () => {
    if (staged.length === 0) return;
    staged.forEach((item) => uploadOne(item.file));
    setStaged([]);
  };

  const retryItem = async (item) => {
    if (!item.requestId) {
      if (item.file) {
        setQueue(prev => prev.filter(q => q.localId !== item.localId));
        uploadOne(item.file);
      }
      return;
    }
    try {
      const response = await apiFetch('/requests/' + encodeURIComponent(item.requestId) + '/retry', { method: 'POST' });
      if (!response.ok) {
        setQueueError(response.status === 409 ? 'Refresh the queue. If the original page data is missing, upload the file again.' : 'Retry unavailable. Refresh to check status.');
        return;
      }
      setRefresh(n => n+1);
    } catch {
      setQueueError('Retry status unknown. Refresh before retrying.');
    }
  };

  const dismissItem = (item) => {
    if (item.requestId) dismissed.current.add(item.requestId);
    setQueue(prev => prev.filter(q => q.localId !== item.localId));
  };

  useEffect(() => {
    let timer;
    const channel = supabase.channel('upload-queue-changes')
      .on('postgres_changes', { event: '*', schema: 'public', table: 'requests', filter: `owner_id=eq.${owner}` }, () => {
        clearTimeout(timer);
        timer = setTimeout(() => setRefresh(n => n+1), 250);
      }).subscribe();
    return () => { clearTimeout(timer); supabase.removeChannel(channel); };
  }, [owner]);

  const activeCount = queue.filter((q) => ['uploading', 'pending', 'processing'].includes(q.status) && !q.stalled).length;

  return (
    <div className="page-container">
      <div className="page-header">
        <h1 className="page-title">Upload Discharge Documents</h1>
        <p className="page-subtitle">Attach a chart, discharge summary, or scanned note, then submit — codes are extracted automatically.</p>
      </div>

      <div
        className={`composer ${isDragging ? 'is-dragging' : ''}`}
        onDragOver={(e) => { e.preventDefault(); setIsDragging(true); }}
        onDragLeave={() => setIsDragging(false)}
        onDrop={(e) => {
          e.preventDefault();
          setIsDragging(false);
          handleFiles(e.dataTransfer.files);
        }}
      >
        {staged.length > 0 && (
          <div className="composer-attachments">
            {staged.map((item) => {
              const FileIcon = fileTypeIcon(item.file);
              return (
                <div key={item.stagedId} className="composer-chip">
                  <FileIcon size={14} />
                  <span className="composer-chip-name">{item.name}</span>
                  <span className="composer-chip-size">{formatSize(item.size)}</span>
                  <button
                    className="composer-chip-remove"
                    type="button"
                    title="Remove"
                    onClick={() => removeStagedFile(item.stagedId)}
                  >
                    <X size={12} />
                  </button>
                </div>
              );
            })}
          </div>
        )}

        <div className="composer-row">
          <button className="icon-btn composer-attach-btn" type="button" title="Attach files" onClick={() => fileInputRef.current?.click()}>
            <Paperclip size={18} />
          </button>
          <div className="composer-placeholder">
            {staged.length > 0
              ? `${staged.length} file${staged.length !== 1 ? 's' : ''} attached — add more or submit for coding`
              : 'PDF, JPEG, PNG, WebP, TXT, CSV or Markdown · 10 MiB per file · 40 PDF pages'}
          </div>
          <button
            className="composer-submit-btn"
            type="button"
            title="Submit for coding"
            disabled={staged.length === 0}
            onClick={handleSubmit}
          >
            <SendHorizontal size={17} />
          </button>
        </div>

        <input
          ref={fileInputRef}
          type="file"
          accept={ACCEPTED}
          hidden
          multiple
          onChange={(e) => {
            handleFiles(e.target.files);
            e.target.value = '';
          }}
        />
      </div>

      <div className="queue-section-header">
        <h2 className="section-heading">Upload Queue</h2>
        {activeCount > 0 && (
          <span className="section-heading-badge">{activeCount} in progress</span>
        )}
      </div>

      <button className="btn-secondary btn-small" onClick={() => setRefresh(n => n+1)}>Refresh queue</button>
      {queueError && <p role="alert">{queueError}</p>}
      {queue.length === 0 ? (
        <div className="empty-state upload-empty-state">
          <Stethoscope size={28} />
          <p>{queueError ? 'Status unknown' : 'No recent uploads.'}</p>
        </div>
      ) : (
        <div className="upload-queue-list">
          {queue.map((item) => {
            const meta = STATUS_META[item.status] || STATUS_META.pending;
            const StatusIcon = meta.icon;
            const FileIcon = fileTypeIcon(item.file);
            return (
              <div key={item.localId} className="upload-queue-item">
                <div className="upload-queue-file-icon">
                  <FileIcon size={17} />
                </div>

                <div className="upload-queue-info">
                  <div className="upload-queue-name">{item.name}</div>
                  <div className="upload-queue-meta">
                    {item.size > 0 && <span>{formatSize(item.size)}</span>}
                    {item.requestId && (
                      <span className="upload-queue-reqid">{item.size > 0 ? ' · ' : ''}{item.requestId}</span>
                    )}
                  </div>
                  {item.status === 'failed' && item.error && (
                    <div className="upload-queue-error">{item.error}</div>
                  )}
                </div>

                <div className={`badge ${meta.cls} upload-queue-badge`}>
                  <StatusIcon size={12} className={meta.spin && !item.stalled ? 'spin' : ''} />
                  {item.stalled ? 'Interrupted' : meta.label}
                </div>

                {item.status === 'done' && (
                  <div className="upload-queue-result">
                    {item.count} code{item.count !== 1 ? 's' : ''} found
                  </div>
                )}

                <div className="upload-queue-actions">
                  {item.status === 'done' && item.requestId && (
                    <Link className="icon-btn" to={`/review/${item.requestId}`} title="View codes">
                      <ArrowUpRight size={16} />
                    </Link>
                  )}
                  {(item.status === 'failed' || item.stalled) && (
                    <button className="icon-btn" type="button" title="Retry" onClick={() => retryItem(item)}>
                      <RotateCw size={15} />
                    </button>
                  )}
                  <button className="icon-btn" type="button" title="Remove" onClick={() => dismissItem(item)}>
                    <X size={15} />
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      )}

      {queue.some((q) => q.status === 'done') && (
        <div className="upload-queue-footer">
          <Link className="btn-secondary" to="/processed">
            View all in Processed Records
            <ArrowUpRight size={15} />
          </Link>
        </div>
      )}
    </div>
  );
}
