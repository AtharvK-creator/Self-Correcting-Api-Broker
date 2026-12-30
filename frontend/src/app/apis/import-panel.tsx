'use client';

import { useEffect, useState } from 'react';
import { scopedFetch } from '@/lib/api';
import styles from './import-panel.module.css';

type Summary = {
  api_name?: string;
  error?: string;
  endpoints_discovered: number;
  schemas_parsed: number;
  warnings: string[];
  name_conflict?: boolean;
  catalog: { apis: { name: string; operations: { method: string; path: string }[] }[] };
  apis: { name: string; base_url: string; endpoints: number }[];
};

type Entry = {
  import_id: string;
  imported_at: string;
  status: string;
  spec_type: string;
  summary: Summary | null;
};

const messages: Record<string, string> = {
  name_conflict: 'An API with this name already exists in this environment.',
  base_url_required: 'Supply the base URL for this specification.',
  invalid_base_url: 'Provide an absolute HTTP or HTTPS server URL without credentials.',
  external_reference: 'Only references inside this file are supported.',
  circular_reference: 'Circular schema reference',
  invalid_syntax: 'Check the document syntax and UTF-8 encoding.',
  max_depth: 'Documents may nest up to 20 levels.',
  expected_openapi_3: 'Choose an OpenAPI 3.x specification.',
  expected_postman_2_1: 'Choose a Postman Collection 2.1 export.',
};

export default function ImportPanel({ onRegistered }: { onRegistered: () => Promise<void> }) {
  const [kind, setKind] = useState('openapi');
  const [file, setFile] = useState<File>();
  const [base, setBase] = useState('');
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const [preview, setPreview] = useState<Summary>();
  const [history, setHistory] = useState<Entry[]>([]);
  const [historyError, setHistoryError] = useState(false);

  async function refresh() {
    try {
      const res = await scopedFetch('/api/v1/integrations/imports?limit=5');
      if (!res.ok) throw new Error();
      setHistory(await res.json());
      setHistoryError(false);
    } catch {
      setHistoryError(true);
    }
  }

  useEffect(() => { void refresh(); }, []);

  function reset() {
    setPreview(undefined);
    setMessage('');
  }

  async function submit() {
    if (!file || busy) return;
    if (file.size > 5 * 1024 * 1024) {
      setMessage('Choose a file no larger than 5 MiB.');
      return;
    }
    const body = new FormData();
    body.append('file', file);
    body.append('dry_run', String(!preview));
    if (base.trim()) body.append('base_url', base.trim());
    setBusy(true);
    setMessage('');
    try {
      const res = await scopedFetch('/api/v1/integrations/import/' + kind, { method: 'POST', body });
      const data = await res.json();
      if (!res.ok) {
        const code = data.detail?.code;
        const reason = messages[code] || (code ? code.replaceAll('_', ' ') :
          res.status === 403 ? 'Only developers and administrators can import.' : 'Check your file and settings.');
        setMessage(reason + (data.detail?.path ? ' at ' + data.detail.path : ''));
        setPreview(undefined);
        return;
      }
      if (data.status === 'PREVIEW') {
        setPreview(data);
      } else {
        setMessage('Registered ' + data.api_name + ' in this environment.');
        setPreview(undefined);
        await onRegistered();
      }
    } catch {
      setMessage('Import interrupted. Check the history before retrying.');
    } finally {
      if (preview) await refresh();
      setBusy(false);
    }
  }

  return <section className={styles.panel} aria-labelledby="catalog-import">
    <h2 id="catalog-import">Import an API</h2>
    <p>Preview the endpoints before registration. SCAB won’t run requests or scripts.</p>
    <form onSubmit={e => { e.preventDefault(); void submit(); }}>
      <fieldset disabled={busy}>
        <label>Format
          <select value={kind} onChange={e => { reset(); setKind(e.target.value); }}>
            <option value="openapi">OpenAPI 3.x</option>
            <option value="postman">Postman 2.1</option>
          </select>
        </label>
        <label>Specification · up to 5 MiB
          <input type="file" accept={kind === 'openapi' ? '.json,.yaml,.yml' : '.json'}
            onChange={e => { reset(); setFile(e.target.files?.[0]); }} />
        </label>
        <label>{kind === 'openapi' ? 'Server override (optional)' : 'Base URL for variables (optional)'}
          <input type="url" value={base} placeholder="https://api.example.org"
            onChange={e => { reset(); setBase(e.target.value); }} />
        </label>
      </fieldset>
      <div aria-live="polite">
        {preview && <div className={styles.preview}>
          <strong>{preview.endpoints_discovered} endpoint{preview.endpoints_discovered === 1 ? '' : 's'} · {preview.schemas_parsed} named schema{preview.schemas_parsed === 1 ? '' : 's'}</strong>
          {preview.apis.map(a => <p key={a.name}>{a.name} · {a.base_url} · {a.endpoints} endpoint{a.endpoints === 1 ? '' : 's'}</p>)}
          <details>
            <summary>Review methods and paths</summary>
            {preview.catalog.apis.map(a => <div key={a.name}>
              <strong>{a.name}</strong>
              {a.operations.map(op => <p key={op.method + op.path}><code>{op.method} {op.path}</code></p>)}
            </div>)}
          </details>
          {preview.warnings.map(w => <p key={w}>{w === '[REDACTED_IMPORT_SECRET]' ? 'Sensitive values were removed.' : w}</p>)}
          {preview.name_conflict && <p>{messages.name_conflict}</p>}
        </div>}
        {message && <p role="status">{message}</p>}
      </div>
      <button type="submit" disabled={!file || busy || preview?.name_conflict}>
        {busy ? 'Processing…' : preview ? 'Register endpoints' : 'Preview import'}
      </button>
      {preview && <button className={styles.cancel} type="button" disabled={busy} onClick={reset}>Cancel</button>}
    </form>
    <h3>Recent imports</h3>
    {historyError ? <p>Couldn’t load import history.</p> : !history.length && <p>No imports in this environment.</p>}
    {history.map(entry => <div key={entry.import_id} className={styles.row}>
      <span>{entry.summary?.api_name || entry.summary?.error?.replaceAll('_',' ') || 'Import'}</span>
      <span>{entry.spec_type === 'OPENAPI_3' ? 'OpenAPI' : 'Postman'}</span>
      <span>{entry.status}</span>
      <time dateTime={entry.imported_at}>{new Date(entry.imported_at).toLocaleString()}</time>
    </div>)}
  </section>;
}
