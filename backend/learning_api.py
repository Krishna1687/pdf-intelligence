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
from services.performance import Cancellation, Cancelled

router = APIRouter(prefix='/api/learning', tags=['Learning'])
jobs = {}
jobs_lock = RLock()
TTL = 900


class LearningRequest(BaseModel):
    documents: list[str] = Field(min_length=1, max_length=2)
    kind: Literal['summary','concepts','notes'] = 'summary'
    mode: Literal['quick','detailed','sections'] = 'quick'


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
    try:
        documents = validate_documents(payload.documents)
        signature = document_signature(documents)
    except (ValueError, FileNotFoundError) as error:
        raise HTTPException(409, str(error)) from error
    if not inference_lock.acquire(blocking=False):
        raise HTTPException(429, 'Local processing is busy. Wait or cancel the active request.')
    identifier = str(uuid4())
    cancel = Cancellation(180)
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
            result = generate_artifact(documents, payload.kind, payload.mode, cancel, progress)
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
        except Exception:
            with jobs_lock:
                job.update(status='error', error='Learning processing failed. No partial artifact was saved. Retry the task.', updated=monotonic())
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
