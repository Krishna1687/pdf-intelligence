import {useEffect, useRef, useState} from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';

export default function LearningWorkspace({api, documents, selected, selectDocuments, openSource, setBusy, busy, revisionTopic}) {
  const [mode, setMode] = useState('quick');
  const [learningMode,setLearningMode] = useState('fast');
  const [level,setLevel] = useState('beginner');
  const [concept,setConcept] = useState('');
  const [conceptPool,setConceptPool] = useState({scope:'',items:[]});
  const [result, setResult] = useState(null);
  const [status, setStatus] = useState(null);
  const [error, setError] = useState('');
  const [running, setRunning] = useState(false);
  const [copied, setCopied] = useState(false);
  const active = useRef(null);
  const scope = JSON.stringify(selected);
  const previousScope = useRef(scope);
  const mounted = useRef(true);
  const request = async (path, options = {}) => {
    const response = await fetch(api + path, {...options, signal:AbortSignal.timeout(15000)});
    const data = await response.json();
    if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Learning request failed.');
    return data;
  };
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      if (active.current?.id) fetch(api + `/api/learning/jobs/${active.current.id}/cancel`, {method:'POST'}).catch(() => {});
      if (active.current?.timer) clearTimeout(active.current.timer);
      active.current = null;
    };
  }, [api]);
  useEffect(() => {
    if (previousScope.current !== scope) {
      previousScope.current = scope;
      setResult(null);
      setStatus(null);
      setError('');
      setConcept('');
      setConceptPool({scope:'',items:[]});
    }
  }, [scope]);
  const missing = (selected || []).some(name => !documents.some(doc => doc.document === name && doc.status === 'indexed'));
  const conceptOptions = conceptPool.scope === scope ? conceptPool.items : [];

  async function generate(kind) {
    if (active.current || busy || !selected?.length || missing) return;
    const task = {id:null, timer:null, cancelRequested:false, scope};
    active.current = task;
    setRunning(true);
    setBusy(true);
    setError('');
    setCopied(false);
    setResult(null);
    setStatus({stage:'Starting learning task', completed:0, total:1});
    function finish() {
      if (active.current === task) active.current = null;
      if (mounted.current) {setRunning(false); setBusy(false);}
    }
    async function poll() {
      if (!mounted.current || active.current !== task) return;
      try {
        const state = await request(`/api/learning/jobs/${task.id}`);
        if (!mounted.current || active.current !== task) return;
        setStatus(state);
        if (state.status === 'complete') {
          setResult({...state.result, scope:task.scope});
          if (state.result.concepts) {
            setConceptPool({scope:task.scope,items:state.result.concepts});
            setConcept(previous => state.result.concepts.some(item => item.label === previous) ? previous : state.result.concepts[0]?.label || '');
          }
          finish();
        }
        else if (state.status === 'error') {setError(state.error); finish();}
        else if (state.status === 'cancelled') {setError('Learning task cancelled. No partial artifact was displayed.'); finish();}
        else task.timer = setTimeout(poll, 250);
      } catch (failure) {
        if (task.id) fetch(api + `/api/learning/jobs/${task.id}/cancel`, {method:'POST'}).catch(() => {});
        if (mounted.current) setError(failure.message);
        finish();
      }
    }
    try {
      const created = await request('/api/learning/jobs', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({documents:selected, kind, mode, learning_mode:kind === 'concepts' ? 'fast' : learningMode, level, concept})});
      task.id = created.id;
      if (task.cancelRequested) await request(`/api/learning/jobs/${task.id}/cancel`, {method:'POST'});
      if (!mounted.current) {
        fetch(api + `/api/learning/jobs/${task.id}/cancel`, {method:'POST'}).catch(() => {});
        finish();
        return;
      }
      await poll();
    } catch (failure) {if (mounted.current) setError(failure.message); finish();}
  }

  async function cancel() {
    if (!active.current) return;
    active.current.cancelRequested = true;
    if (!active.current.id) return;
    try {await request(`/api/learning/jobs/${active.current.id}/cancel`, {method:'POST'});}
    catch (failure) {setError(failure.message);}
  }

  async function copy() {
    try {await navigator.clipboard.writeText(result.answer); setCopied(true);}
    catch {setError('Clipboard is unavailable. Select and copy the content below.');}
  }

  return <section className="learning-workspace" aria-label="Learning workspace">
    <h1>Learning</h1>
    {revisionTopic && <p role="status">Revision topic: <strong>{revisionTopic}</strong>. Generate concepts or notes from the selected assessment documents to review the evidence.</p>}
    <p>Build a grounded overview, explore concepts, and organize study notes from your selected PDFs.</p>
    <div className="learning-controls">
      <fieldset disabled={busy}><legend>Documents · select up to two</legend>
        {documents.filter(doc => doc.status === 'indexed').map(doc => <label key={doc.document}>
          <input type="checkbox" aria-label={`Learn from ${doc.original_filename}`} checked={(selected || []).includes(doc.document)}
            onChange={event => {
              const next = event.target.checked ? [...(selected || []), doc.document] : selected.filter(name => name !== doc.document);
              if (next.length <= 2) selectDocuments(next);
              else setError('Select a maximum of two documents.');
            }} />{doc.original_filename}
        </label>)}
      </fieldset>
      {!selected?.length && <p role="status">Choose one or two documents. Learning uses an explicit selection.</p>}
      {missing && <p role="alert">A selected PDF is unavailable. Update the document selection.</p>}
      <label>Learning mode <select aria-label="Learning mode" value={learningMode} disabled={busy} onChange={event => setLearningMode(event.target.value)}>
        <option value="fast">Fast Mode</option><option value="deep">Deep Learning Mode</option>
      </select></label>
      <p>{learningMode === 'fast' ? 'Direct extraction · no model generation.' : 'Local AI runs only when you choose an action. Deep tasks can take several minutes; facts and explanatory interpretations are labeled separately.'}</p>
      <label>Explanation level <select aria-label="Explanation level" value={level} disabled={busy || learningMode === 'fast'} onChange={event => setLevel(event.target.value)}>
        <option value="beginner">Beginner</option><option value="intermediate">Intermediate</option><option value="advanced">Advanced</option>
      </select></label>
      <label>Summary mode <select aria-label="Summary mode" value={mode} disabled={busy} onChange={event => setMode(event.target.value)}>
        <option value="quick">Quick overview</option><option value="detailed">Detailed summary</option><option value="sections">Section-wise summary</option>
      </select></label>
      <div className="learning-actions">
        <button disabled={busy || !selected?.length || missing} onClick={() => generate('summary')}>{learningMode === 'deep' ? 'Semantic Summary' : 'Generate Summary'}</button>
        <button disabled={busy || !selected?.length || missing} onClick={() => generate('concepts')}>Extract Key Concepts</button>
        <button disabled={busy || !selected?.length || missing} onClick={() => generate('notes')}>{learningMode === 'deep' ? 'Intelligent Study Notes' : 'Generate Study Notes'}</button>
        {learningMode === 'deep' && <button disabled={busy || !selected?.length || missing} onClick={() => generate('relationships')}>Concept Relationships</button>}
      </div>
      <label>Extracted concept <select aria-label="Extracted concept" value={conceptOptions.some(item => item.label === concept) ? concept : ''} disabled={busy || !conceptOptions.length} onChange={event => setConcept(event.target.value)}>
        <option value="">Extract key concepts first</option>
        {conceptOptions.map(item => <option key={item.label} value={item.label}>{item.label}</option>)}
      </select></label>
      <button className="citation" disabled={busy || learningMode !== 'deep' || !conceptOptions.some(item => item.label === concept) || missing} onClick={() => generate('explain')}>Explain Concept</button>
    </div>
    {running && <div className="learning-progress" role="status">
      <span>{status?.stage} · {status?.completed || 0}/{status?.total || 1}</span>
      <progress max={status?.total || 1} value={status?.completed || 0} />
      <button className="stop-generation" onClick={cancel}>Cancel learning task</button>
    </div>}
    {error && <p className="scope-warning" role="alert">{error}</p>}
    {result && result.scope === scope && !missing && <article className="learning-result">
      <div className="learning-result-toolbar"><span>{result.learning_mode === 'deep' ? 'Deep Learning' : 'Fast Mode'} · {result.level || 'extractive'} · {result.kind} · {result.mode} · {result.cached ? 'Cached' : 'Generated'} · {(result.elapsed_ms/1000).toFixed(2)} s · {result.sections} source sections · {result.generation_requests} generation calls</span>
        <button onClick={copy}>{copied ? 'Copied' : 'Copy content'}</button></div>
      <div className="markdown"><ReactMarkdown remarkPlugins={[remarkGfm]} components={{img:() => null,
        a:({href,children}) => {
          const match = /^#source-(\d+)$/.exec(href || '');
          const source = match && result.sources[Number(match[1])-1];
          return source ? <button className="citation" onClick={() => openSource(source)}>{children}</button> : <span>{children}</span>;
        }}}>{result.answer.replace(/\[Source (\d+)\]/g, (label, n) => result.sources[Number(n)-1] ? `[Source ${n}](#source-${n})` : label)}</ReactMarkdown></div>
    </article>}
  </section>;
}
