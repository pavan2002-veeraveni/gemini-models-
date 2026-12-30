import { useEffect, useState } from 'react';
import { Activity, ArrowUpRight, Check, ChevronDown, CircleHelp, Clock3, Code2, Database, Download, FileJson2, Image as ImageIcon, Layers3, LockKeyhole, Menu, Play, RefreshCw, ShieldCheck, Sparkles, Wrench } from 'lucide-react';

type Task = { id: string; title: string; description: string };
type Run = { id: string; task_type: string; status: string; created_at: string; duration_ms?: number; error_code?: string };
type Result = { run_id: string; task: string; status: string; result: any; error?: { code: string; message: string } | null; trace_summary?: { events: number } };
type Metrics = { total_runs: number; success_rate_pct: number; latency_ms: { avg: number | null; min: number | null; max: number | null }; tokens: { total_token_count: number; model_calls: number } };
const API = import.meta.env.VITE_API_URL ?? (
  typeof window !== 'undefined' && ['localhost', '127.0.0.1'].includes(window.location.hostname)
    ? 'http://localhost:8000'
    : ''
);
const taskIcons: Record<string, any> = { 'sdk-setup': Code2, 'function-calls': Wrench, 'response-schema': FileJson2, multimodal: ImageIcon, safety: ShieldCheck };
const names: Record<string, string> = { 'sdk-setup': 'SDK setup', 'function-calls': 'Function calls', 'response-schema': 'Response schema', multimodal: 'Multimodal', safety: 'Safety settings' };

async function request(url: string, init?: RequestInit) {
  const res = await fetch(`${API}${url}`, init);
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    const detail = Array.isArray(body.detail)
      ? body.detail.map((item: any) => item?.msg || JSON.stringify(item)).join('; ')
      : body.detail;
    throw new Error(detail || `Request failed (${res.status})`);
  }
  return res.json();
}

export default function App() {
  const [tasks, setTasks] = useState<Task[]>([]), [runs, setRuns] = useState<Run[]>([]);
  const [selected, setSelected] = useState('sdk-setup'), [prompt, setPrompt] = useState('Explain how Gemini function calling works in two concise bullet points.');
  const [file, setFile] = useState<File | null>(null), [result, setResult] = useState<Result | null>(null), [trace, setTrace] = useState<any[]>([]);
  const [loading, setLoading] = useState(false), [error, setError] = useState(''), [online, setOnline] = useState(false), [mobileOpen, setMobileOpen] = useState(false);
  const [modelName, setModelName] = useState('gemini-2.5-flash');
  const [metrics, setMetrics] = useState<Metrics | null>(null);
  const refresh = async () => { try { const [h, t, r, m] = await Promise.all([request('/api/health'), request('/api/tasks'), request('/api/runs?limit=12'), request('/api/metrics')]); if (h?.model) setModelName(h.model); setTasks(t); setRuns(r); setMetrics(m); setOnline(true); } catch { setOnline(false); } };
  useEffect(() => {
    let active = true;
    const poll = () => { if (active) void refresh(); };
    poll();
    const timer = setInterval(poll, 12000);
    return () => { active = false; clearInterval(timer); };
  }, []);
  const selectTask = (taskId: string) => { setSelected(taskId); setResult(null); setTrace([]); setError(''); setMobileOpen(false); };
  const run = async () => {
    setLoading(true); setError(''); setResult(null); setTrace([]);
    try {
      if (!prompt.trim()) throw new Error('Enter a non-empty prompt before running.');
      let r: Result;
      if (selected === 'multimodal') {
        if (!file) throw new Error('Choose an image to run multimodal extraction.');
        const form = new FormData(); form.append('prompt', prompt.trim()); form.append('image', file);
        r = await request('/api/runs/multimodal', { method: 'POST', body: form });
      } else r = await request(`/api/runs/${selected}`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ prompt: prompt.trim() }) });
      setResult(r); setTrace(await request(`/api/runs/${r.run_id}/trace`)); refresh();
    } catch (e) { setError(e instanceof Error ? e.message : 'Unable to run task.'); }
    finally { setLoading(false); }
  };
  const chosen = tasks.find(t => t.id === selected);
  return <div className="shell">
    <aside className={`sidebar ${mobileOpen ? 'open' : ''}`}>
      <div className="brand"><div className="brand-mark"><Sparkles size={19}/></div><div><b>Gemini Lab</b><small>ASSESSMENT WORKSPACE</small></div><button className="icon-button mobile-close" onClick={() => setMobileOpen(false)}><Menu size={18}/></button></div>
      <div className="nav-label">WORKSPACE</div>
      <button className="nav-item active"><Layers3 size={17}/> Assessment tasks <span className="count">05</span></button>
      <button className="nav-item" onClick={() => document.getElementById('runs')?.scrollIntoView({ behavior: 'smooth' })}><Clock3 size={17}/> Run history</button>
      <div className="nav-label section-label">TOPIC 15 · GEMINI MODELS</div>
      <div className="task-nav">{tasks.map((t, i) => { const Icon = taskIcons[t.id] || Code2; return <button key={t.id} className={`task-link ${selected === t.id ? 'chosen' : ''}`} onClick={() => selectTask(t.id)}><span className="task-number">0{i + 1}</span><Icon size={16}/><span>{t.title}</span>{selected === t.id && <span className="dot"/>}</button>; })}</div>
      <div className="sidebar-bottom"><div className="connection"><span className={`live-dot ${online ? '' : 'offline'}`}/><div><b>{online ? 'Backend connected' : 'Backend offline'}</b><small>{online ? 'Local API · ready' : 'Start the API to connect'}</small></div></div><div className="profile"><div className="avatar">A</div><div><b>Assessment mode</b><small>Local workspace</small></div><ChevronDown size={15}/></div></div>
    </aside>
    {mobileOpen && <div className="scrim" onClick={() => setMobileOpen(false)}/>}
    <main className="main">
      <header className="topbar"><button className="icon-button menu-button" onClick={() => setMobileOpen(true)}><Menu size={19}/></button><div className="breadcrumb">Assessment <span>/</span> <b>{chosen?.title || 'Loading tasks'}</b></div><div className="top-actions"><span className="secure"><LockKeyhole size={14}/> Credentials stay server-side</span><button className="icon-button" title="Refresh" onClick={refresh}><RefreshCw size={16}/></button></div></header>
      <div className="content"><div className="intro"><div className="eyebrow"><span className="eyebrow-line"/> HANDS-ON ASSESSMENT <span className="pill">TOPIC 15</span></div><h1>Gemini Models <em>in code.</em></h1><p>Five practical checkpoints. Real SDK calls, observable traces, and evidence you can reproduce.</p><div className="intro-meta"><span><Check size={14}/> 5 assessment modules</span><span><Activity size={14}/> Live execution traces</span><span><Database size={14}/> Persistent run history</span></div></div>
        <section className="task-grid">{tasks.map((t, i) => { const Icon = taskIcons[t.id] || Code2; const active = selected === t.id; return <button key={t.id} className={`task-card ${active ? 'selected' : ''}`} onClick={() => selectTask(t.id)}><div className="card-top"><span className="card-icon"><Icon size={18}/></span><span className="card-index">0{i + 1} / 05</span></div><h3>{t.title}</h3><p>{t.description}</p><div className="card-bottom"><span>{active ? 'Selected' : 'Open task'}</span><ArrowUpRight size={15}/></div></button>; })}</section>
        <div className="work-grid"><section className="panel run-panel"><div className="panel-heading"><div><div className="eyebrow small">TASK RUNNER</div><h2>{chosen?.title || 'Choose a task'}</h2></div><span className="ready-label"><span className={`live-dot ${online ? '' : 'offline'}`}/>{online ? 'Ready' : 'Waiting for API'}</span></div><p className="panel-description">{chosen?.description || 'Select one of the assessment tasks above.'}</p>
          <label className="field-label" htmlFor="prompt">INPUT PROMPT</label><textarea id="prompt" value={prompt} onChange={e => setPrompt(e.target.value)} onKeyDown={e => { if ((e.metaKey || e.ctrlKey) && e.key === 'Enter' && !loading && online) { e.preventDefault(); run(); } }} maxLength={12000} placeholder="Describe what you want Gemini to do..."/><div className="input-footer"><span>Input is budget checked before a model call.</span><span>{prompt.length.toLocaleString()} / 12,000</span></div>
          {selected === 'multimodal' && <label className="upload"><ImageIcon size={17}/><span>{file ? file.name : 'Choose a PNG, JPEG, WebP, or GIF image (max 8 MB)'}</span><input type="file" accept="image/png,image/jpeg,image/webp,image/gif" onChange={e => setFile(e.target.files?.[0] || null)}/></label>}
          <div className="run-footer"><span className="model"><span className="model-gem">✦</span> {modelName} <span className="model-tag">DEFAULT</span></span><button className="run-button" onClick={run} disabled={loading || !online}><Play size={15} fill="currentColor"/>{loading ? 'Running…' : 'Run assessment'}<span className="kbd">⌘ ↵</span></button></div>
          {error && <div className="error-box"><CircleHelp size={17}/><span>{error}</span></div>}
        </section>
        <section className="panel output-panel"><div className="panel-heading output-head"><div><div className="eyebrow small">EXECUTION OUTPUT</div><h2>{result ? result.status === 'succeeded' ? 'Run complete' : result.status === 'blocked' ? 'Blocked safely' : 'Run failed' : 'Ready when you are'}</h2></div>{result && <span className={`status ${result.status}`}>{result.status}</span>}</div>
          {result ? <><div className="result-box"><div className="result-label">{result.status === 'succeeded' ? 'VALIDATED RESULT' : 'SAFE FAILURE RESPONSE'}</div><pre>{JSON.stringify(result.result ?? result.error, null, 2)}</pre><div className="run-id">RUN ID <code>{result.run_id}</code><span>{result.trace_summary?.events ?? trace.length} trace events</span><a className="evidence-link" href={`${API}/api/runs/${result.run_id}/evidence`} download><Download size={12}/> Evidence</a></div></div><div className="trace-title"><span>TRACE EVENTS</span><span>{trace.length} events</span></div><div className="trace-list">{trace.map((event, i) => <div className="trace-row" key={event.sequence}><span className="trace-marker">{i === trace.length - 1 ? '●' : '○'}</span><b>{event.event_type.replaceAll('_', ' ')}</b><small>{event.timestamp ? new Date(event.timestamp).toLocaleTimeString() : ''}</small></div>)}</div></> : <div className="empty-output"><div className="empty-glyph"><Code2 size={25}/></div><b>Your output will appear here</b><p>Choose a task and run it to see the validated response, status, and structured execution trace.</p><div className="empty-rule"><span/><span/><span/></div></div>}
        </section></div>
        {metrics && <section className="metrics-strip" aria-label="Assessment metrics"><div className="metric-card"><small>TOTAL RUNS</small><b>{metrics.total_runs}</b></div><div className="metric-card"><small>SUCCESS RATE</small><b>{metrics.success_rate_pct}%</b></div><div className="metric-card"><small>AVG LATENCY</small><b>{metrics.latency_ms.avg == null ? '—' : `${metrics.latency_ms.avg} ms`}</b></div><div className="metric-card"><small>MODEL CALLS</small><b>{metrics.tokens.model_calls}</b></div><div className="metric-card"><small>TOTAL TOKENS</small><b>{metrics.tokens.total_token_count.toLocaleString()}</b></div></section>}
        <section className="panel history-panel" id="runs"><div className="panel-heading history-heading"><div><div className="eyebrow small">RECENT ACTIVITY</div><h2>Run history</h2></div><button className="text-button" onClick={refresh}>Refresh <RefreshCw size={14}/></button></div>{runs.length ? <div className="history-list">{runs.slice(0, 8).map(r => <button className="history-row" key={r.id} onClick={async () => { setError(''); try { const [detail, events] = await Promise.all([request(`/api/runs/${r.id}`), request(`/api/runs/${r.id}/trace`)]); setResult({ run_id: r.id, task: r.task_type, status: detail.status, result: detail.result, error: detail.error_code ? { code: detail.error_code, message: detail.error_code } : null, trace_summary: { events: events.length } }); setTrace(events); setSelected(r.task_type); } catch (e) { setError(e instanceof Error ? e.message : 'Unable to load run details.'); } }}><span className="history-icon">{(() => { const Icon = taskIcons[r.task_type] || Code2; return <Icon size={16}/>; })()}</span><span className="history-name"><b>{names[r.task_type] || r.task_type}</b><small>{new Date(r.created_at).toLocaleString()}</small></span><span className={`status ${r.status}`}>{r.status}</span><span className="duration">{r.duration_ms == null ? '—' : `${r.duration_ms} ms`}</span><ArrowUpRight size={15}/></button>)}</div> : <div className="history-empty"><Clock3 size={17}/> Runs will appear here once you execute an assessment task.</div>}</section>
        <footer><span>Gemini Assessment Lab <span className="footer-dot">·</span> Topic 15</span><span>Built for reproducible, observable AI work</span></footer>
      </div>
    </main>
  </div>;
}
