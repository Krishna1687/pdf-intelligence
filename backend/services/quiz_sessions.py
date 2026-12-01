"""Durable assessments in the existing SQLite database; additive schema only."""
import json
import time
from uuid import uuid4

from .chat_history import get_connection, timestamp
from .document_manager import document_signature
from .quiz import evaluate


def initialize():
    with get_connection() as connection:
        connection.execute('''CREATE TABLE IF NOT EXISTS quiz_sessions (
            id TEXT PRIMARY KEY, status TEXT NOT NULL, created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL, payload TEXT NOT NULL)''')


initialize()


def source_version(documents):
    signature=document_signature(documents)
    # RAM cache revision resets across processes; durable session versions must
    # depend on the selected files, not unrelated uploads or process restarts.
    return json.dumps((signature[0],signature[2]),sort_keys=True)


def checked(session):
    if session['version'] != source_version(session['config']['documents']):
        raise ValueError('Assessment sources changed or were removed. Generate a new assessment.')
    return session


def load(identifier):
    with get_connection() as connection:
        row=connection.execute('SELECT payload FROM quiz_sessions WHERE id=?',(str(identifier),)).fetchone()
    if row is None: raise KeyError('Assessment not found.')
    return checked(json.loads(row['payload']))


def write(connection, session):
    session['updated_at']=timestamp()
    connection.execute('UPDATE quiz_sessions SET status=?,updated_at=?,payload=? WHERE id=?',
                       (session['status'],session['updated_at'],json.dumps(session),session['id']))


def create(bank, identifier=None):
    if not bank['questions']: raise ValueError(bank['notice'] or 'No supported questions were generated.')
    documents=bank['config']['documents']
    signature=document_signature(documents)
    if bank['signature']!=signature:
        raise ValueError('Question bank expired after a document change. Generate again.')
    identifier=identifier or str(uuid4())
    now=timestamp()
    session={'id':identifier,'status':'active','created_at':now,'updated_at':now,
             'started_seconds':time.time(),'finished_seconds':None,'current_index':0,'revision':0,
             'version':source_version(documents),'config':bank['config'],'questions':bank['questions'],
             'answers':{},'notice':bank['notice'],'generation':{key:bank[key] for key in ('cached','elapsed_ms','generation_requests','batches')}}
    with get_connection() as connection:
        # Job start is idempotent: repeating a lost response returns the same
        # assessment rather than creating another private answer snapshot.
        row=connection.execute('SELECT payload FROM quiz_sessions WHERE id=?',(identifier,)).fetchone()
        if row: return checked(json.loads(row['payload']))
        connection.execute('INSERT INTO quiz_sessions VALUES (?,?,?,?,?)',
                           (identifier,'active',now,now,json.dumps(session)))
    return session


def update(identifier, revision, index, question_id=None, answer=None, skip=False):
    with get_connection() as connection:
        connection.execute('BEGIN IMMEDIATE')
        row=connection.execute('SELECT payload FROM quiz_sessions WHERE id=?',(str(identifier),)).fetchone()
        if not row: raise KeyError('Assessment not found.')
        session=checked(json.loads(row['payload']))
        if session['status']!='active': raise ValueError('This assessment has already finished.')
        if revision!=session['revision']: raise ValueError('Assessment changed in another tab. Reload before saving.')
        if not 0<=index<len(session['questions']): raise ValueError('Invalid question index.')
        if question_id is not None:
            question=next((item for item in session['questions'] if item['id']==question_id),None)
            if question is None: raise ValueError('Invalid question identifier.')
            answer='' if skip else str(answer or '').strip()
            if len(answer)>2000: raise ValueError('Answer exceeds 2,000 characters.')
            if question['options'] and answer and answer not in {item['id'] for item in question['options']}:
                raise ValueError('Select one of the supplied answer options.')
            session['answers'][question_id]={'value':answer,'skipped':skip}
        session['current_index']=index
        session['revision']+=1
        write(connection,session)
    return session


def finish(identifier, revision):
    with get_connection() as connection:
        connection.execute('BEGIN IMMEDIATE')
        row=connection.execute('SELECT payload FROM quiz_sessions WHERE id=?',(str(identifier),)).fetchone()
        if not row: raise KeyError('Assessment not found.')
        session=checked(json.loads(row['payload']))
        if session['status']=='complete': return session
        if revision!=session['revision']: raise ValueError('Assessment changed in another tab. Reload before finishing.')
        session['status']='complete'
        session['finished_seconds']=time.time()
        session['revision']+=1
        # Evaluate once inside the same transaction as completion.
        session['results']=results(session)
        write(connection,session)
    return session


def results(session):
    reviews=[]
    for question in session['questions']:
        response=session['answers'].get(question['id'],{}).get('value','')
        evaluation=evaluate(question,response)
        manual=session.get('manual_grades',{}).get(question['id'])
        if manual is not None:
            evaluation={**evaluation,'manual_review':False,'manually_graded':True,'credit':manual,
                        'status':'correct' if manual==1 else 'partial' if manual else 'incorrect',
                        'reason':'Explicit manual self-review against the cited source.'}
        reviews.append({**question,'response':response,**evaluation})
    counts={status:sum(item['status']==status for item in reviews) for status in ('correct','incorrect','unanswered','partial','review')}
    credit=sum(item['credit'] or 0 for item in reviews)
    resolved=len(reviews)-counts['review']
    attempted_resolved=sum(item['status'] in {'correct','incorrect','partial'} for item in reviews)
    def breakdown(field):
        output=[]
        for label in dict.fromkeys(item[field] for item in reviews):
            items=[item for item in reviews if item[field]==label]
            output.append({'label':label,'total':len(items),'correct':sum(item['status']=='correct' for item in items),
                           'partial':sum(item['status']=='partial' for item in items),'pending_review':sum(item['manual_review'] for item in items),
                           'earned':round(sum(item['credit'] or 0 for item in items),4)})
        return output
    weak=list(dict.fromkeys(item['topic'] for item in reviews if item['status'] in {'incorrect','partial'}))
    return {'total':len(reviews),**counts,'earned_points':round(credit,4),'possible_points':len(reviews),
            'score_percent':round(100*credit/len(reviews),2) if not counts['review'] else None,
            'resolved_score_percent':round(100*credit/resolved,2) if resolved else None,
            'accuracy_percent':round(100*counts['correct']/attempted_resolved,2) if attempted_resolved else None,
            'score_provisional':bool(counts['review']),
            'time_seconds':round(max(0,session['finished_seconds']-session['started_seconds']),1),
            'topic_performance':breakdown('topic'),'difficulty_performance':breakdown('difficulty'),
            'weak_concepts':weak,'recommended_revision_topics':weak,
            'recommendation_basis':'Inferred from incorrect/partial answers in this assessment only; not a diagnosis of ability.',
            'reviews':reviews}


def review(identifier,revision,question_id,credit):
    with get_connection() as connection:
        connection.execute('BEGIN IMMEDIATE')
        row=connection.execute('SELECT payload FROM quiz_sessions WHERE id=?',(str(identifier),)).fetchone()
        if not row: raise KeyError('Assessment not found.')
        session=checked(json.loads(row['payload']))
        if session['status']!='complete': raise ValueError('Finish before reviewing answers.')
        if session['revision']!=revision: raise ValueError('Assessment changed in another tab. Reload before reviewing.')
        question=next((q for q in session['questions'] if q['id']==question_id),None)
        if question is None or not evaluate(question,session['answers'].get(question_id,{}).get('value',''))['manual_review']:
            raise ValueError('This answer does not require manual review.')
        if credit not in (0,0.5,1): raise ValueError('Choose zero, half or full credit.')
        session.setdefault('manual_grades',{})[question_id]=credit
        session['revision']+=1
        session['results']=results(session)
        write(connection,session)
    return session


def public(session):
    """Explicit allowlist: never serialize private bank fields before finish."""
    result={key:session[key] for key in ('id','status','created_at','updated_at','current_index','revision','config','answers','notice','generation')}
    result['questions']=[{key:question[key] for key in ('id','type','difficulty','topic','prompt','options')} for question in session['questions']]
    result['answered_count']=sum(bool(item['value']) for item in session['answers'].values())
    if session['status']=='complete': result['results']=session['results']
    return result


def listing():
    with get_connection() as connection:
        rows=connection.execute('SELECT payload FROM quiz_sessions ORDER BY updated_at DESC LIMIT 100').fetchall()
    # Metadata only. No question banks or answer keys, including completed ones.
    output=[]
    for row in rows:
        item=json.loads(row['payload'])
        output.append({key:item[key] for key in ('id','status','created_at','updated_at','config')})
    return output
