"""Quiz jobs share the existing local inference gate; sessions live in SQLite."""
from threading import RLock, Thread
from time import monotonic
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from conversation_api import inference_lock
from services import quiz, quiz_sessions as sessions
from services.document_manager import validate_documents, document_signature
from services.learning import generate_artifact
from services.semantic_learning import concept_candidates
from services.performance import Cancellation, Cancelled

router=APIRouter(prefix='/api/quiz',tags=['Quiz'])
jobs={}
lock=RLock()
TTL=900


class QuizRequest(BaseModel):
    documents:list[str]=Field(min_length=1,max_length=2)
    topics:list[str]=Field(default_factory=list,max_length=12)
    type:Literal['mcq','true_false','blank','short']='mcq'
    difficulty:Literal['beginner','intermediate','advanced']='beginner'
    count:Literal[5,10,15,20]=5
    mode:Literal['fast','deep']='fast'


class AnswerRequest(BaseModel):
    revision:int=Field(ge=0)
    current_index:int=Field(ge=0)
    question_id:str|None=Field(default=None,max_length=16)
    answer:str|None=Field(default=None,max_length=2000)
    skip:bool=False


class FinishRequest(BaseModel):
    revision:int=Field(ge=0)


class ReviewRequest(FinishRequest):
    question_id:str=Field(min_length=1,max_length=16)
    credit:Literal[0,0.5,1]


def invoke(action):
    try: return action()
    except KeyError as error: raise HTTPException(404,'Assessment not found.') from error
    except (ValueError,FileNotFoundError) as error: raise HTTPException(409,str(error)) from error


@router.post('/topics')
def topics(payload:QuizRequest):
    # Explicit, deterministic discovery. Never loads/calls a generation model.
    if not inference_lock.acquire(blocking=False): raise HTTPException(429,'Local processing is busy.')
    try:
        result=invoke(lambda:generate_artifact(payload.documents,'concepts','detailed'))
        return {'topics':concept_candidates(result['sources']),'generation_requests':0}
    finally: inference_lock.release()


@router.post('/jobs')
def start(payload:QuizRequest):
    documents=invoke(lambda:validate_documents(payload.documents))
    if any(not topic.strip() or len(topic)>100 for topic in payload.topics): raise HTTPException(422,'Invalid topic label.')
    signature=invoke(lambda:document_signature(documents))
    if not inference_lock.acquire(blocking=False): raise HTTPException(429,'Local processing is busy. Wait or cancel the active task.')
    identifier=str(uuid4()); cancel=Cancellation(600 if payload.mode=='deep' else 180)
    job={'id':identifier,'status':'running','stage':'Starting quiz generation','completed':0,'total':1,
         'updated':monotonic(),'cancel':cancel,'documents':documents,'signature':signature}
    with lock:
        for key in list(jobs):
            if jobs[key]['status']!='running' and monotonic()-jobs[key]['updated']>TTL: del jobs[key]
        while len(jobs)>=12:
            key=next((key for key in jobs if jobs[key]['status']!='running'),None)
            if key is None: break
            del jobs[key]
        jobs[identifier]=job
    def progress(stage,completed,total):
        cancel.check()
        with lock: job.update(stage=stage,completed=completed,total=total,updated=monotonic())
    def work():
        try:
            bank=quiz.generate_bank(payload.model_dump(),cancel,progress)
            with cancel.lock:
                cancel.check()
                if signature!=document_signature(documents): raise ValueError('Selected documents changed. Generate again.')
                if not bank['questions']: raise ValueError(bank['notice'])
                with lock: job.update(status='complete',stage='Ready to start',bank=bank,updated=monotonic())
                cancel.finalized=True
        except Cancelled:
            with lock: job.update(status='cancelled',stage='Cancelled',updated=monotonic())
        except (ValueError,FileNotFoundError,TimeoutError) as error:
            with lock: job.update(status='error',error=str(error),updated=monotonic())
        except Exception:
            with lock: job.update(status='error',error='Quiz generation failed. Check local Ollama for Deep mode, or retry Fast mode. No assessment was saved.',updated=monotonic())
        finally: inference_lock.release()
    try: Thread(target=work,daemon=True,name='pdf-quiz').start()
    except Exception:
        with lock: jobs.pop(identifier,None)
        inference_lock.release(); raise
    return {'id':identifier,'status':'running'}


def get_job(identifier):
    with lock:
        job=jobs.get(str(identifier))
        if not job or monotonic()-job['updated']>TTL: raise HTTPException(404,'Quiz generation expired. Generate again.')
        return job


@router.get('/jobs/{identifier}')
def status(identifier:UUID):
    job=get_job(identifier)
    with lock:
        response={key:job[key] for key in ('id','status','stage','completed','total')}
        if 'error' in job: response['error']=job['error']
        if job['status']=='complete':
            if invoke(lambda:document_signature(job['documents']))!=job['signature']: raise HTTPException(409,'Selected documents changed. Generate again.')
            bank=job['bank']
            response['result']={key:bank[key] for key in ('cached','elapsed_ms','generation_requests','batches','notice','candidate_count','eligible_count','performance','model_config')}
            response['result']['question_count']=len(bank['questions'])
    return response


@router.post('/jobs/{identifier}/cancel')
def cancel_job(identifier:UUID):
    return {'status':'stopping' if get_job(identifier)['cancel'].cancel() else 'already_completed'}


@router.post('/jobs/{identifier}/start')
def start_session(identifier:UUID):
    job=get_job(identifier)
    if job['status']!='complete': raise HTTPException(409,'Wait for successful generation before starting.')
    return invoke(lambda:sessions.public(sessions.create(job['bank'],str(identifier))))


@router.get('/sessions')
def list_sessions(): return {'sessions':sessions.listing()}


@router.get('/sessions/{identifier}')
def get_session(identifier:UUID): return invoke(lambda:sessions.public(sessions.load(identifier)))


@router.patch('/sessions/{identifier}')
def save_answer(identifier:UUID,payload:AnswerRequest):
    return invoke(lambda:sessions.public(sessions.update(identifier,payload.revision,payload.current_index,payload.question_id,payload.answer,payload.skip)))


@router.post('/sessions/{identifier}/finish')
def finish_session(identifier:UUID,payload:FinishRequest):
    return invoke(lambda:sessions.public(sessions.finish(identifier,payload.revision)))


@router.post('/sessions/{identifier}/review')
def review_answer(identifier:UUID,payload:ReviewRequest):
    return invoke(lambda:sessions.public(sessions.review(identifier,payload.revision,payload.question_id,payload.credit)))
