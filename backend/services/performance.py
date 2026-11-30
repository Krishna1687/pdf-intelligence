"""Per-request numeric diagnostics and cooperative cancellation."""
from contextvars import ContextVar
from dataclasses import dataclass, field
from threading import Event, RLock
from time import perf_counter

current = ContextVar('pdf_request_metrics', default=None)
cache_scope = ContextVar('pdf_cache_scope', default='stateless')


class Cancelled(Exception):
    pass


class Cancellation:
    def __init__(self, timeout=180):
        self.event = Event()
        self.deadline = perf_counter() + timeout
        self.lock = RLock()
        self.response = None
        self.abort = None
        self.finalized = False

    def check(self):
        if self.finalized:
            return
        if self.event.is_set():
            raise Cancelled('Generation stopped. No new messages were saved.')
        if perf_counter() > self.deadline:
            raise TimeoutError('The request exceeded its time limit. Try Turbo mode or a narrower question.')

    def cancel(self):
        with self.lock:
            if self.finalized:
                return False
            self.event.set()
            response = self.response
            abort = self.abort
        if abort is not None:
            try: abort()
            except RuntimeError: pass  # The request may have just completed.
        if response is not None:
            try: response.close()
            except Exception: pass
        return True


@dataclass
class Metrics:
    started: float = field(default_factory=perf_counter)
    values: dict = field(default_factory=lambda: {
        'route': 'standard_rag', 'mode': 'balanced', 'ai_requests': 0, 'generation_requests': 0,
        'embedding_requests': 0, 'retry_count': 0, 'embedding_ms': 0, 'retrieval_ms': 0,
        'rewrite_ms': 0, 'generation_ms': 0, 'validation_ms': 0, 'model_load_ms': 0,
        'prompt_eval_ms': 0, 'prompt_tokens': 0, 'generated_tokens': 0,
        'token_generation_ms': 0, 'ttft_ms': None, 'retrieval_cached': False,
        'embedding_cached': False, 'extraction_cached': False, 'ollama_requests': []
    })

    def ollama(self, payload, kind, elapsed):
        record = {'kind': kind, 'wall_ms': round(elapsed * 1000, 3)}
        for key in ('total_duration', 'load_duration', 'prompt_eval_duration', 'eval_duration', 'prompt_eval_count', 'eval_count'):
            if key in payload:
                record[key] = payload[key]
        self.values['ollama_requests'].append(record)
        self.values['model_load_ms'] += payload.get('load_duration', 0) / 1e6
        self.values['prompt_eval_ms'] += payload.get('prompt_eval_duration', 0) / 1e6
        self.values['prompt_tokens'] += payload.get('prompt_eval_count', 0)
        self.values['generated_tokens'] += payload.get('eval_count', 0)
        self.values['token_generation_ms'] += payload.get('eval_duration', 0) / 1e6

    def finish(self):
        self.values['total_ms'] = (perf_counter() - self.started) * 1000
        duration = self.values['token_generation_ms'] / 1000
        self.values['tokens_per_second'] = self.values['generated_tokens'] / duration if duration else None
        return {key: round(value, 3) if isinstance(value, float) else value for key, value in self.values.items()}
