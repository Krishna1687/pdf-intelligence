import {useCallback, useEffect, useRef, useState} from 'react';
import {draftKey, recoverDraft, rememberDraft, clearDraft} from './quizState';

const ACTIVE = 'pdf-intelligence-active-quiz';
const names = {mcq:'Multiple choice',true_false:'True or false',blank:'Fill in the blank',short:'Short answer'};

export default function QuizWorkspace({api,documents,selected,openSource,setBusy,busy:externalBusy,revise}) {
  const [initialLoading,setInitialLoading]=useState(true);
  const busy=externalBusy || initialLoading;
  const [config,setConfig]=useState({documents:selected || [],topics:[],type:'mcq',difficulty:'beginner',count:5,mode:'fast'});
  const [topics,setTopics]=useState([]);
  const [session,setSession]=useState(null);
  const [history,setHistory]=useState([]);
  const [job,setJob]=useState(null);
  const [ready,setReady]=useState(null);
  const [draft,setDraft]=useState('');
  const [error,setError]=useState('');
  const [saving,setSaving]=useState(false);
  const [readingTopics,setReadingTopics]=useState(false);
  const [saved,setSaved]=useState('');
  const mounted=useRef(true);
  const task=useRef(null);
  const sessionRef=useRef(null);
  const draftRef=useRef('');
  const savingRef=useRef(false);
  const storage=localStorage;
  const question=session?.questions[session.current_index];

  const request=useCallback(async (path,body,method='POST') => {
    const response=await fetch(api+'/api/quiz'+path,{method:body===undefined ? 'GET' : method,
      headers:{'Content-Type':'application/json'},body:body===undefined ? undefined : JSON.stringify(body),signal:AbortSignal.timeout(15000)});
    const data=await response.json();
    if (!response.ok) throw new Error(typeof data.detail==='string' ? data.detail : 'Quiz request failed.');
    return data;
  },[api]);
  const show=useCallback(value => {
    sessionRef.current=value;
    setSession(value);
    const q=value.questions[value.current_index];
    const answer=value.status==='active' ? recoverDraft(storage,value.id,q.id,value.answers[q.id]?.value) : '';
    draftRef.current=answer; setDraft(answer);
    storage.setItem(ACTIVE,value.id);
    setReady(null); setError(''); setSaved('');
  },[storage]);
  async function refreshHistory() {
    const data=await request('/sessions');
    if (mounted.current) setHistory(data.sessions);
  }
  async function resume(id) {
    setBusy(true);
    try { const data=await request('/sessions/'+id); if (mounted.current) show(data); }
    catch (failure) { if (mounted.current) setError(failure.message); }
    finally {if(mounted.current) setBusy(false);}
  }
  useEffect(()=>{
    mounted.current=true;
    let cancelled=false;
    async function load() {
      try {
        const data=await request('/sessions');
        if (cancelled) return;
        setHistory(data.sessions);
        const id=storage.getItem(ACTIVE);
        if(id) {const value=await request('/sessions/'+id); if(!cancelled) show(value);}
      } catch(failure) {if(!cancelled) setError(failure.message);}
      finally {if(!cancelled) setInitialLoading(false);}
    }
    load();
    return ()=>{
      mounted.current=false;
      cancelled=true;
      const active=task.current;
      if (active?.timer) clearTimeout(active.timer);
      if (active?.id) fetch(api+`/api/quiz/jobs/${active.id}/cancel`,{method:'POST',keepalive:true}).catch(()=>{});
      task.current=null;
    };
  },[api,request,show,storage]);
  // Warn only while an unacknowledged draft exists. The draft is already in
  // local storage, so refresh/restart can recover even if the request is lost.
  useEffect(()=>{
    const warn=event=>{
      const value=sessionRef.current;
      if (!value || value.status!=='active') return;
      const q=value.questions[value.current_index];
      if (storage.getItem(draftKey(value.id,q.id))!==null) {event.preventDefault(); event.returnValue='';}
    };
    window.addEventListener('beforeunload',warn);
    return ()=>window.removeEventListener('beforeunload',warn);
  },[storage]);

  function change(field,value) {
    setConfig(previous=>({...previous,[field]:value,...(field==='documents' ? {topics:[]} : {})}));
    if (field==='documents') setTopics([]);
    setReady(null);
  }
  async function extractTopics() {
    setBusy(true); setReadingTopics(true); setError('');
    try { const result=await request('/topics',config); setTopics(result.topics); }
    catch(failure) {setError(failure.message);} finally {setBusy(false); setReadingTopics(false);}
  }
  async function generate() {
    if (busy || task.current) return;
    const active={id:null,timer:null,cancel:false}; task.current=active;
    setBusy(true); setReady(null); setError(''); setJob({stage:'Starting quiz generation',completed:0,total:1});
    function done() {task.current=null; if(mounted.current) {setBusy(false); setJob(null);}}
    async function poll() {
      if (!mounted.current || task.current!==active) return;
      try {
        const value=await request(`/jobs/${active.id}`);
        if (!mounted.current || task.current!==active) return;
        setJob(value);
        if (value.status==='complete') {setReady({...value.result,id:active.id}); done();}
        else if (value.status==='error' || value.status==='cancelled') {setError(value.error || 'Quiz generation cancelled.'); done();}
        else active.timer=setTimeout(poll,300);
      } catch(failure) {
        fetch(api+`/api/quiz/jobs/${active.id}/cancel`,{method:'POST'}).catch(()=>{});
        if (mounted.current) setError(failure.message); done();
      }
    }
    try {
      const created=await request('/jobs',config); active.id=created.id;
      if (!mounted.current || active.cancel) await request(`/jobs/${active.id}/cancel`,{});
      if (mounted.current) await poll();
    } catch(failure) {if(mounted.current) setError(failure.message); done();}
  }
  async function cancel() {
    if (!task.current) return;
    task.current.cancel=true;
    try {if(task.current.id) await request(`/jobs/${task.current.id}/cancel`,{});}
    catch(failure) {setError(failure.message);}
  }
  async function start() {
    setBusy(true);
    try {show(await request(`/jobs/${ready.id}/start`,{})); await refreshHistory();}
    catch(failure) {setError(failure.message);} finally {setBusy(false);}
  }
  function edit(value) {
    try {rememberDraft(storage,session.id,question.id,value);}
    catch {setError('Browser storage is unavailable. Save this answer before leaving.');}
    draftRef.current=value; setDraft(value); setSaved('Draft kept on this device; choose Save or Next to submit.');
  }
  async function save(index=session.current_index,skip=false,finish=false) {
    if (savingRef.current) return;
    savingRef.current=true; setSaving(true); setBusy(true); setError('');
    const current=sessionRef.current;
    const q=current.questions[current.current_index];
    const answer=skip ? '' : draftRef.current;
    try {
      let data=await request(`/sessions/${current.id}`,{revision:current.revision,current_index:index,question_id:q.id,answer,skip},'PATCH');
      if(skip) clearDraft(storage,current.id,q.id,draftRef.current,draftRef.current);
      else clearDraft(storage,current.id,q.id,answer,draftRef.current);
      show(data);
      if(finish) {data=await request(`/sessions/${current.id}/finish`,{revision:data.revision}); show(data);}
      setSaved(finish ? 'Assessment completed.' : 'Answer saved.');
      if(finish) await refreshHistory();
      return true;
    } catch(failure) {setError(failure.message+' Submitted answers remain saved; unsent device drafts are retained.'); return false;}
    finally {savingRef.current=false; setSaving(false); setBusy(false);}
  }
  async function leave() {
    if (session?.status==='active') {
      if (!await save()) return;
      if (storage.getItem(draftKey(session.id,question.id))!==null) return;
    }
    storage.removeItem(ACTIVE); sessionRef.current=null; setSession(null); setError('');
    refreshHistory().catch(failure=>setError(failure.message));
  }
  async function manualReview(id,credit) {
    setBusy(true); setError('');
    try {show(await request(`/sessions/${session.id}/review`,{revision:session.revision,question_id:id,credit}));}
    catch(failure) {setError(failure.message);} finally {setBusy(false);}
  }
  const missing=config.documents.some(name=>!documents.some(doc=>doc.document===name && doc.status==='indexed'));
  const result=session?.results;
  return <section className="learning-workspace quiz-workspace" aria-label="Quiz workspace">
    <h1>Quiz &amp; Assessment</h1>
    {initialLoading && <p role="status">Loading saved assessments…</p>}
    <p>Practice only from your selected PDFs. Fast mode extracts facts; Deep mode explicitly asks local AI to plan evidence-grounded questions.</p>
    {error && <p role="alert" className="scope-warning">{error}</p>}
    {!session && <>
      <div className="learning-controls">
        <fieldset disabled={busy}><legend>Selected documents (up to two)</legend>
          {documents.filter(doc=>doc.status==='indexed').map(doc=><label key={doc.document}><input type="checkbox" checked={config.documents.includes(doc.document)}
            disabled={!config.documents.includes(doc.document) && config.documents.length>=2} onChange={()=>change('documents',config.documents.includes(doc.document) ? config.documents.filter(id=>id!==doc.document) : [...config.documents,doc.document])}/>{doc.original_filename}</label>)}
        </fieldset>
        <button className="citation" disabled={busy || !config.documents.length || missing} onClick={extractTopics}>{readingTopics ? 'Reading document topics…' : 'Load document topics'}</button>
        <fieldset disabled={busy}><legend>Topics · none selected means entire document</legend>
          {topics.map(item=><label key={item.label}><input type="checkbox" checked={config.topics.includes(item.label)} disabled={!config.topics.includes(item.label) && config.topics.length>=12}
            onChange={()=>change('topics',config.topics.includes(item.label) ? config.topics.filter(value=>value!==item.label) : [...config.topics,item.label])}/>{item.label}</label>)}
        </fieldset>
        <label>Generation mode <select value={config.mode} disabled={busy} onChange={event=>change('mode',event.target.value)}><option value="fast">Fast Quiz · no generation</option><option value="deep">Deep Quiz · local AI planning</option></select></label>
        <label>Question type <select value={config.type} disabled={busy} onChange={event=>change('type',event.target.value)}>{Object.entries(names).map(([value,label])=><option key={value} value={value}>{label}</option>)}</select></label>
        <label>Difficulty <select value={config.difficulty} disabled={busy} onChange={event=>change('difficulty',event.target.value)}><option value="beginner">Beginner · definitions</option><option value="intermediate">Intermediate · relationships</option><option value="advanced">Advanced · source scenarios</option></select></label>
        <label>Questions <select value={config.count} disabled={busy} onChange={event=>change('count',Number(event.target.value))}>{[5,10,15,20].map(value=><option key={value}>{value}</option>)}</select></label>
        <p>Fewer questions are returned when evidence is insufficient. Advanced questions require explicit source conditions; Deep generation can take several minutes.</p>
        <div className="learning-actions"><button disabled={busy || !config.documents.length || missing} onClick={generate}>Generate Quiz</button></div>
      </div>
      {job && <div className="learning-progress" role="status"><span>{job.stage} · {job.completed}/{job.total}</span><progress value={job.completed} max={Math.max(1,job.total)}/><button className="citation" onClick={cancel}>Cancel generation</button></div>}
      {ready && <div className="quiz-card"><h2>{ready.question_count} supported questions ready</h2><p>{ready.notice}</p><p>{ready.cached ? 'Cached bank' : 'Generated bank'} · {(ready.elapsed_ms/1000).toFixed(2)} s · {ready.generation_requests} generation calls</p><button className="citation" disabled={busy} onClick={start}>Start assessment</button></div>}
      <h2>Saved assessments</h2><div className="quiz-history">{history.length===0 && <p>No assessments yet.</p>}{history.map(item=><button className="citation" key={item.id} disabled={busy} onClick={()=>resume(item.id)}>{item.status==='active' ? 'Resume' : 'Review'} · {names[item.config.type]} · {item.config.difficulty} · {new Date(item.created_at).toLocaleString()}</button>)}</div>
    </>}
    {session?.status==='active' && <>
      <div className="learning-result-toolbar"><span>Question {session.current_index+1}/{session.questions.length} · {session.answered_count} submitted · {question.difficulty} · {question.topic}</span><button disabled={busy} onClick={leave}>Save &amp; return</button></div>
      {session.notice && <p>{session.notice}</p>}
      <progress aria-label="Assessment progress" value={session.answered_count} max={session.questions.length}/>
      <article className="quiz-card"><h2>{names[question.type]}</h2><p className="quiz-prompt">{question.prompt}</p>
        {question.options.length>0 ? <fieldset disabled={saving}><legend>Your answer</legend>{question.options.map(option=><label className="quiz-option" key={option.id}><input type="radio" name={'answer-'+question.id} value={option.id} checked={draft===option.id} onChange={()=>edit(option.id)}/>{option.text}</label>)}</fieldset> :
          <label>Your answer<textarea aria-label="Your answer" value={draft} maxLength={2000} disabled={saving} rows={question.type==='short' ? 5 : 2} onChange={event=>edit(event.target.value)}/></label>}
        <p role="status">{saving ? 'Saving answer…' : saved}</p>
        <div className="learning-actions"><button disabled={busy || session.current_index===0} onClick={()=>save(session.current_index-1)}>Previous</button><button disabled={busy} onClick={()=>save()}>Save answer</button><button disabled={busy} onClick={()=>save(Math.min(session.questions.length-1,session.current_index+1),true)}>Skip</button><button disabled={busy || session.current_index===session.questions.length-1} onClick={()=>save(session.current_index+1)}>Next</button><button disabled={busy} onClick={()=>save(session.current_index,false,true)}>Finish assessment</button></div>
      </article>
      <nav className="quiz-question-nav" aria-label="Question navigation">{session.questions.map((q,index)=><button className="citation" key={q.id} disabled={busy} aria-current={index===session.current_index ? 'step' : undefined} onClick={()=>save(index)}>{index+1}{session.answers[q.id]?.value ? ' ✓' : ''}</button>)}</nav>
    </>}
    {result && <>
      <div className="learning-result-toolbar"><h2>Results &amp; review</h2><button disabled={busy} onClick={leave}>New assessment</button></div>
      <dl className="quiz-metrics">{Object.entries({'Questions':result.total,'Correct':result.correct,'Incorrect':result.incorrect,'Unanswered':result.unanswered,'Partial credit':result.partial,'Pending manual review':result.review,'Earned points':result.earned_points,'Overall score':result.score_percent===null ? 'Pending review' : result.score_percent+'%','Accuracy (resolved attempts)':result.accuracy_percent===null ? '—' : result.accuracy_percent+'%','Elapsed time':result.time_seconds+' s (includes time away)'}).map(([label,value])=><div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>
      {result.score_provisional && <p role="status">Overall score is pending manual review. No automatic penalty is applied to uncertain wording. Resolved-question score: {result.resolved_score_percent ?? '—'}%.</p>}
      {['topic_performance','difficulty_performance'].map(field=><div key={field}><h3>{field==='topic_performance' ? 'Topic-wise performance' : 'Difficulty-wise performance'}</h3><div className="quiz-table"><table><thead><tr><th>Group</th><th>Questions</th><th>Correct</th><th>Partial</th><th>Review</th><th>Points</th></tr></thead><tbody>{result[field].map(row=><tr key={row.label}><td>{row.label}</td><td>{row.total}</td><td>{row.correct}</td><td>{row.partial}</td><td>{row.pending_review}</td><td>{row.earned}</td></tr>)}</tbody></table></div></div>)}
      <h3>Revision suggestions (inferred)</h3><p>{result.recommendation_basis}</p><p>Weak concepts measured by incorrect/partial responses: {result.weak_concepts.join(', ') || 'None identified from resolved answers.'}</p>
      <div className="learning-actions">{result.recommended_revision_topics.map(topic=><button key={topic} disabled={busy} onClick={()=>revise(session.config.documents,topic)}>Review {topic} in Learning</button>)}</div>
      {result.reviews.map(item=><article className="quiz-card" key={item.id}><h3>Question {item.id} · {item.status.replace('_',' ')}</h3><p className="quiz-prompt">{item.prompt}</p><p><strong>Your answer:</strong> {item.options.find(option=>option.id===item.response)?.text || item.response || 'Unanswered'}</p><p><strong>Source answer:</strong> {item.answer_text || item.answer}</p><p><strong>Evidence:</strong> {item.explanation}</p>{item.reason && <p>{item.reason}</p>}<p>Credit: {item.credit===null ? 'Pending manual review' : item.credit+'/1'}{item.manually_graded ? ' · manually self-reviewed' : ''}</p><button className="citation" onClick={()=>openSource(item.source)}>{item.source.original_filename} · page {item.source.page}</button>{item.manual_review && <div className="learning-actions"><p>After reviewing the source, record your manual self-assessment:</p>{[0,0.5,1].map(credit=><button key={credit} disabled={busy} onClick={()=>manualReview(item.id,credit)}>{credit===1 ? 'Full credit' : credit===0 ? 'No credit' : 'Half credit'}</button>)}</div>}</article>)}
    </>}
  </section>;
}
