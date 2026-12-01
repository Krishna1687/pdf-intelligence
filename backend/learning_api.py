"""Bounded local learning jobs, with cancellation and atomic result publication."""
from threading import RLock, Thread
from time import monotonic
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from typing import Literal

from conversation_api import inference_lock
from services.document_manager import validate_documents, document_signature
from services.learning import generate_artifact
from services.semantic_learning import generate_semantic, concept_candidates
from services.performance import Cancellation, Cancelled

router = APIRouter(prefix='/api/learning', tags=['Learning'])
jobs = {}
jobs_lock = RLock()
TTL = 900


class LearningRequest(BaseModel):
    documents: list[str] = Field(min_length=1, max_length=2)
    kind: Literal['summary','concepts','notes','explain','relationships'] = 'summary'
    mode: Literal['quick','detailed','sections'] = 'quick'
    learning_mode: Literal['fast','deep'] = 'fast'
    level: Literal['beginner','intermediate','advanced'] = 'beginner'
    concept: str = Field(default='',max_length=100)


def cleanup():
    for identifier in list(jobs):
        job = jobs[identifier]
        if job['status'] != 'running' and monotonic() - job['updated'] > TTL:
            del jobs[identifier]
    while len(jobs) >= 12:
        finished = next((identifier for identifier, job in jobs.items() if job['status'] != 'running'), None)
        if finished is None:
            break
        del jobs[finished]


@router.post('/jobs')
def start_learning(payload: LearningRequest):
    if payload.learning_mode == 'fast' and payload.kind in {'explain','relationships'}:
        raise HTTPException(422,'Choose Deep Learning Mode for explanations or relationships.')
    if payload.kind == 'explain' and not payload.concept.strip():
        raise HTTPException(422,'Select an extracted concept first.')
    try:
        documents = validate_documents(payload.documents)
        signature = document_signature(documents)
    except (ValueError, FileNotFoundError) as error:
        raise HTTPException(409, str(error)) from error
    if not inference_lock.acquire(blocking=False):
        raise HTTPException(429, 'Local processing is busy. Wait or cancel the active request.')
    identifier = str(uuid4())
    cancel = Cancellation(600 if payload.learning_mode == 'deep' else 180)
    job = {'id':identifier, 'status':'running', 'stage':'Starting learning task', 'completed':0, 'total':1,
           'documents':list(documents), 'signature':signature, 'cancel':cancel, 'updated':monotonic()}
    with jobs_lock:
        cleanup()
        jobs[identifier] = job

    def progress(stage, completed, total):
        cancel.check()
        with jobs_lock:
            job.update(stage=stage, completed=completed, total=total, updated=monotonic())

    def work():
        try:
            if payload.learning_mode == 'deep' and payload.kind != 'concepts':
                result = generate_semantic(documents,payload.kind,payload.mode,payload.level,payload.concept.strip(),cancel,progress)
            else:
                result = generate_artifact(documents, payload.kind, payload.mode, cancel, progress)
                result = {**result,'learning_mode':'fast','concepts':concept_candidates(result['sources'])}
            with cancel.lock:
                cancel.check()
                if signature != document_signature(documents):
                    raise ValueError('Selected documents changed. Generate again.')
                with jobs_lock:
                    job.update(status='complete', stage='Complete', result=result, updated=monotonic())
                cancel.finalized = True
        except Cancelled:
            with jobs_lock:
                job.update(status='cancelled', stage='Cancelled', updated=monotonic())
        except (ValueError, FileNotFoundError, TimeoutError) as error:
            with jobs_lock:
                job.update(status='error', error=str(error), updated=monotonic())
        except Exception as error:
            import requests
            detail = ('Local AI is unavailable or timed out. Check Ollama and retry. No partial artifact was saved.'
                      if isinstance(error,requests.RequestException) else
                      'Learning processing failed. No partial artifact was saved. Retry the task.')
            with jobs_lock:
                job.update(status='error', error=detail, updated=monotonic())
        finally:
            inference_lock.release()
    try:
        Thread(target=work, daemon=True, name='pdf-learning').start()
    except Exception:
        with jobs_lock:
            jobs.pop(identifier, None)
        inference_lock.release()
        raise
    return {'id':identifier, 'status':'running'}


def get_job(identifier):
    with jobs_lock:
        job = jobs.get(str(identifier))
        if not job or monotonic() - job['updated'] > TTL:
            raise HTTPException(404, 'Learning task expired. Generate again.')
        return job


@router.get('/jobs/{identifier}')
def learning_status(identifier: UUID):
    job = get_job(identifier)
    if job['status'] == 'complete':
        try:
            if job['signature'] != document_signature(job['documents']):
                raise ValueError('Selected documents changed. Generate again.')
        except (ValueError, FileNotFoundError) as error:
            raise HTTPException(409, str(error)) from error
    with jobs_lock:
        return {key:value for key,value in job.items() if key not in {'cancel','signature','updated'}}


@router.post('/jobs/{identifier}/cancel')
def cancel_learning(identifier: UUID):
    job = get_job(identifier)
    stopped = job['cancel'].cancel()
    return {'status':'stopping' if stopped else 'already_completed'}
