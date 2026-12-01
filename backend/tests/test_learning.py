"""Learning tests reuse the existing suite's synthetic temporary storage."""
import re
import time
import unittest
from threading import Event
from unittest.mock import patch

from test_integration import client, manager, vectors, embedding, pdf_bytes
import pymupdf
import learning_api
from services import learning, cache
from services.performance import Cancellation, Cancelled


def upload(name, pages):
    with pymupdf.open() as pdf:
        for text in pages:
            pdf.new_page().insert_text((50, 50), text)
        return manager.upload_document(name, pdf.tobytes())['document']


class LearningTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.embed = patch.object(vectors, 'generate_embedding', side_effect=embedding)
        cls.embed.start()
        cls.doc = upload('learning-technical.pdf', [
            'OVERVIEW\nCedar is a local telemetry system.\nARCHITECTURE\nThe collector uses Rust and SQLite.\nA queue is defined as an ordered event buffer.',
            'BENCHMARKS\nScenario       Events per second\nNormal         180\nPeak           225\nEXAMPLES\nFor example, a sensor sends an event to the queue.',
            'RETENTION\nEvents are retained for 72 hours.\nRECOVERY\nThe final recovery objective is 45 seconds.'])
        cls.other = upload('learning-other.pdf', ['OTHER PROJECT\nBirch retains events for 14 days.'])

    @classmethod
    def tearDownClass(cls):
        cls.embed.stop()

    def test_all_summary_modes_cover_every_section_and_final_page(self):
        for mode in ['quick','detailed','sections']:
            with self.subTest(mode=mode):
                result = learning.generate_artifact([self.doc], mode=mode)
                self.assertEqual(result['coverage'][0]['readable_pages'], [1,2,3])
                self.assertEqual({source['page'] for source in result['sources']}, {1,2,3})
                for term in ['OVERVIEW','ARCHITECTURE','BENCHMARKS','RETENTION','RECOVERY','45 seconds']:
                    self.assertIn(term, result['answer'])
                self.assertEqual(result['generation_requests'], 0)
                self.assertNotIn('14 days', result['answer'])
                for number in re.findall(r'\[Source (\d+)\]', result['answer']):
                    self.assertEqual(result['sources'][int(number)-1]['document'], self.doc)

    def test_notes_and_concepts_keep_definitions_examples_tools_and_table(self):
        concepts = learning.generate_artifact([self.doc], kind='concepts')
        notes = learning.generate_artifact([self.doc], kind='notes')
        for result in [concepts, notes]:
            self.assertIn('ordered event buffer', result['answer'])
            self.assertIn('SQLite', result['answer'])
            self.assertIn('225', result['answer'])
            self.assertIn('For example, a sensor', result['answer'])
            self.assertIn('72 hours', result['answer'])
        self.assertIn('Technical terms', concepts['answer'])
        self.assertIn('Key takeaway', notes['answer'])
        uppercase = upload('learning-uppercase.pdf', ['TECHNOLOGIES\nAWS, SQL, HTTP\nBENCHMARKS\nCPU 225\nRAM 512'])
        listed = learning.generate_artifact([uppercase], kind='concepts')
        self.assertIn('Technologies and tools mentioned', listed['answer'])
        self.assertIn('AWS, SQL, HTTP', listed['answer'])
        self.assertIn('CPU 225', listed['answer'])
        self.assertIn('RAM 512', listed['answer'])

    def test_long_document_hierarchy_has_no_retrieval_blind_spot(self):
        long_doc = upload('learning-long.pdf', [f'SECTION {n}\nUnique concept MARKER{n:03d} is defined as archive unit {n}.' for n in range(1,41)])
        result = learning.generate_artifact([long_doc])
        self.assertEqual(result['strategy'], 'hierarchical_extractive')
        self.assertEqual(len(result['coverage'][0]['readable_pages']), 40)
        for number in range(1,41):
            self.assertIn(f'MARKER{number:03d}', result['answer'])
        self.assertEqual(len(result['sources']), 40)

    def test_cache_scope_kind_mode_and_content_invalidation(self):
        cache.invalidate()
        first = learning.generate_artifact([self.doc])
        cached = learning.generate_artifact([self.doc])
        other = learning.generate_artifact([self.other])
        pair = learning.generate_artifact([self.doc,self.other])
        detailed = learning.generate_artifact([self.doc], mode='detailed')
        self.assertFalse(first['cached'])
        self.assertTrue(cached['cached'])
        self.assertFalse(other['cached'])
        self.assertFalse(detailed['cached'])
        self.assertIn('14 days', other['answer'])
        self.assertNotIn('72 hours', other['answer'])
        self.assertEqual({source['document'] for source in pair['sources']}, {self.doc,self.other})
        path = manager.UPLOAD_DIR/self.doc
        original = path.read_bytes()
        try:
            path.write_bytes(pdf_bytes('Changed source'))
            with self.assertRaisesRegex(ValueError,'changed'):
                learning.generate_artifact([self.doc])
        finally:
            path.write_bytes(original)
        cache.invalidate()
        self.assertFalse(learning.generate_artifact([self.doc])['cached'])

    def test_empty_missing_duplicate_and_over_limit_selection(self):
        for selected in [[], ['missing.pdf'], [self.doc,self.doc], [self.doc,self.other,self.doc]]:
            with self.subTest(selected=selected), self.assertRaises((ValueError,FileNotFoundError)):
                learning.generate_artifact(selected)
        with patch.object(learning,'MAX_PAGES',2), self.assertRaisesRegex(ValueError,'at most'):
            learning.generate_artifact([self.doc], kind='notes', mode='sections')
        self.assertEqual(client.post('/api/learning/jobs', json={'documents':[]}).status_code,422)
        self.assertEqual(client.post('/api/learning/jobs', json={'documents':[self.doc], 'kind':'quiz'}).status_code,422)

    def test_blank_pages_count_and_empty_document_failure(self):
        doc = upload('learning-blank-page.pdf',['ONE\nOne readable source fact.',''])
        result = learning.generate_artifact([doc])
        self.assertEqual(result['coverage'][0]['blank_or_image_pages'],1)
        with patch.object(learning, 'read_blocks', return_value=([],[])), self.assertRaisesRegex(ValueError,'No readable'):
            learning.generate_artifact([self.other], kind='notes', mode='sections')

    def test_text_section_and_output_budgets_fail_without_partial_cache(self):
        for constant, limit, message in [('MAX_CHARACTERS',10,'characters'), ('MAX_BLOCKS',1,'source sections'),
                                         ('MAX_OUTPUT',10,'display limit')]:
            cache.invalidate()
            with self.subTest(budget=constant), patch.object(learning,constant,limit):
                with self.assertRaisesRegex(ValueError,message):
                    learning.generate_artifact([self.doc])
                self.assertEqual(len(learning.artifact_cache.data),0)

    def test_cancelled_or_changed_job_cannot_publish_artifact(self):
        cache.invalidate()
        cancelled = Cancellation()
        def progress(stage, completed, total):
            if stage == 'Mapping source sections':
                cancelled.cancel()
        with self.assertRaises(Cancelled):
            learning.generate_artifact([self.doc], cancel=cancelled, progress=progress)
        self.assertEqual(len(learning.artifact_cache.data),0)
        def mutate(stage, completed, total):
            if stage == 'Assembling grounded content' and completed == 1:
                cache.invalidate()
        with self.assertRaisesRegex(ValueError,'changed'):
            learning.generate_artifact([self.doc], mode='detailed', progress=mutate)
        self.assertEqual(len(learning.artifact_cache.data),0)

    def wait(self, identifier):
        for _ in range(100):
            response = client.get('/api/learning/jobs/'+identifier)
            self.assertEqual(response.status_code,200,response.text)
            if response.json()['status'] != 'running':
                return response.json()
            time.sleep(.02)
        self.fail('Learning job did not complete')

    def test_background_job_progress_cancel_duplicate_failure_recovery(self):
        entered, release = Event(), Event()
        original = learning_api.generate_artifact
        def blocked(*args, **kwargs):
            entered.set()
            release.wait(3)
            return original(*args, **kwargs)
        with patch.object(learning_api, 'generate_artifact', side_effect=blocked):
            response = client.post('/api/learning/jobs', json={'documents':[self.doc]})
            self.assertEqual(response.status_code,200)
            identifier = response.json()['id']
            self.assertTrue(entered.wait(2))
            self.assertEqual(client.post('/api/learning/jobs',json={'documents':[self.doc]}).status_code,429)
            self.assertEqual(client.get('/api/health').status_code,200)
            self.assertEqual(client.post('/api/learning/jobs/'+identifier+'/cancel').status_code,200)
            release.set()
            self.assertEqual(self.wait(identifier)['status'],'cancelled')
        with patch.object(learning_api,'generate_artifact',side_effect=RuntimeError('test failure')):
            failed = client.post('/api/learning/jobs',json={'documents':[self.doc]}).json()['id']
            self.assertEqual(self.wait(failed)['status'],'error')
        fresh = client.post('/api/learning/jobs',json={'documents':[self.doc]}).json()['id']
        state = self.wait(fresh)
        self.assertEqual(state['status'],'complete')
        self.assertIn('45 seconds',state['result']['answer'])
        with patch.object(learning_api,'document_signature',return_value='changed'):
            self.assertEqual(client.get('/api/learning/jobs/'+fresh).status_code,409)

    def test_delete_invalidates_finished_jobs_and_cache(self):
        doc = upload('learning-delete.pdf',['DISPOSABLE\nTemporary knowledge.'])
        identifier = client.post('/api/learning/jobs',json={'documents':[doc]}).json()['id']
        self.assertEqual(self.wait(identifier)['status'],'complete')
        manager.delete_document(doc)
        self.assertEqual(client.get('/api/learning/jobs/'+identifier).status_code,409)
        with self.assertRaises(FileNotFoundError):
            learning.generate_artifact([doc])
