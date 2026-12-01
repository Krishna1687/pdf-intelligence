"""Synthetic, isolated integration tests. Never touch the user's storage."""
import os
import tempfile
import unittest
import sqlite3
import json
import sys
import subprocess
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

TEST_ROOT = tempfile.TemporaryDirectory(prefix="pdf-intelligence-tests-", ignore_cleanup_errors=True)
os.environ["PDF_INTELLIGENCE_STORAGE"] = TEST_ROOT.name
# Start with a legacy database containing a real conversation and message.
legacy = sqlite3.connect(Path(TEST_ROOT.name) / "chat_history.db")
legacy.executescript("""
CREATE TABLE conversations (id TEXT PRIMARY KEY, title TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE messages (id INTEGER PRIMARY KEY AUTOINCREMENT, conversation_id TEXT NOT NULL, role TEXT NOT NULL, content TEXT NOT NULL, sources TEXT DEFAULT '[]', created_at TEXT NOT NULL, FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE CASCADE);
INSERT INTO conversations VALUES ('legacy', 'Legacy conversation', '2026', '2026');
INSERT INTO messages (conversation_id,role,content,created_at) VALUES ('legacy','user','Keep me','2026');
""")
legacy.close()

import pymupdf
import requests
from fastapi.testclient import TestClient
import main
import conversation_api
from services import chat_history as history
from services import document_manager as manager
from services import vector_store as vectors
from services import rag_engine as rag

client = TestClient(main.app, base_url='http://127.0.0.1')


def embedding(text, is_query=False):
    words = text.lower()
    return [1.0, float('python' in words), float('course' in words), 0.5]


def pdf_bytes(text):
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((60, 60), text)
    data = doc.tobytes()
    doc.close()
    return data


class IntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.embedding_patch = patch.object(vectors, 'generate_embedding', side_effect=embedding)
        cls.embedding_patch.start()
        cls.resume = cls.upload('resume.pdf', 'TECHNICAL SKILLS: Python, SQL\nSPOKEN LANGUAGES: English, Hindi\nCERTIFICATIONS: AWS Cloud Practitioner\nEXPERIENCE: Not stated')
        cls.course = cls.upload('course.pdf', 'COURSE BROCHURE\nCourse topics: Python, Kubernetes\nCompletion certificate offered. No employment is guaranteed.')

    @classmethod
    def tearDownClass(cls):
        cls.embedding_patch.stop()

    @staticmethod
    def upload(name, text):
        response = client.post('/api/documents/upload', files={'file': (name, pdf_bytes(text), 'application/pdf')})
        assert response.status_code == 200, response.text
        return response.json()['document']

    def create(self, documents=None):
        result = client.post('/api/conversations', json={'documents': documents})
        self.assertEqual(result.status_code, 200)
        return result.json()['id']

    def test_legacy_migration_idempotent_and_restart(self):
        history.initialize_database()
        history.initialize_database()
        self.assertEqual(history.get_messages('legacy')[0]['content'], 'Keep me')
        self.assertIsNone(history.get_conversation('legacy')['documents'])
        identifier = self.create([self.resume])
        # New clients and fresh DB connections see the persisted selection.
        restarted = TestClient(main.app, base_url='http://127.0.0.1')
        self.assertEqual(restarted.get('/api/conversations/' + identifier).json()['conversation']['documents'], [self.resume])
        connection = sqlite3.connect(history.DB_PATH)
        self.assertEqual(json.loads(connection.execute('SELECT documents FROM conversations WHERE id=?', (identifier,)).fetchone()[0]), [self.resume])
        connection.close()
        restarted_json = subprocess.check_output(
            [sys.executable, '-c', 'import json; from services.chat_history import get_conversation; print(json.dumps(get_conversation("' + identifier + '")))'],
            cwd=str(Path(__file__).resolve().parents[1]), env=os.environ.copy(), text=True)
        self.assertEqual(json.loads(restarted_json)['documents'], [self.resume])

    def test_upload_duplicate_and_invalid_files(self):
        content = pdf_bytes('Synthetic duplicate detection test')
        one = client.post('/api/documents/upload', files={'file': ('duplicate.pdf', content)}).json()
        two = client.post('/api/documents/upload', files={'file': ('renamed.pdf', content)}).json()
        self.assertEqual(two['status'], 'duplicate')
        self.assertEqual(one['document'], two['document'])
        self.assertEqual(client.post('/api/documents/upload', files={'file': ('bad.pdf', b'not pdf')}).status_code, 400)
        self.assertEqual(client.post('/api/documents/upload', files={'file': ('bad.txt', content)}).status_code, 400)

    def test_strict_single_and_comparison_retrieval(self):
        single = vectors.search_documents('Python', documents=[self.resume], top_k=8)
        self.assertEqual({m['document'] for m in single['metadatas'][0]}, {self.resume})
        multi = vectors.search_documents('Compare Python skills', documents=[self.resume, self.course])
        self.assertEqual({m['document'] for m in multi['metadatas'][0]}, {self.resume, self.course})
        self.assertIsNone(vectors.search_documents('Python', documents=[]))
        with self.assertRaises(ValueError):
            vectors.search_documents('Python', documents=['missing.pdf'])

    def test_selection_isolation_and_missing_documents(self):
        one, two = self.create([self.resume]), self.create([self.course])
        self.assertEqual(client.patch('/api/conversations/' + one, json={'documents': []}).status_code, 200)
        self.assertEqual(history.get_conversation(one)['documents'], [])
        self.assertEqual(history.get_conversation(two)['documents'], [self.course])
        self.assertEqual(client.patch('/api/conversations/' + one, json={'documents': ['../secret.pdf']}).status_code, 409)
        self.assertEqual(client.patch('/api/conversations/' + one, json={'documents': ['missing.pdf']}).status_code, 409)
        missing = self.upload('temporary.pdf', 'Synthetic temporary document')
        identifier = self.create([missing])
        self.assertEqual(client.delete('/api/documents/' + missing).status_code, 200)
        with patch.object(conversation_api, 'ask_question') as ask:
            response = client.post(f'/api/conversations/{identifier}/chat', json={'question': 'Find facts'})
            self.assertEqual(response.status_code, 409)
            ask.assert_not_called()
        self.assertEqual(history.get_conversation(identifier)['documents'], [missing])

    def test_crud_atomic_exchange_and_bounded_scoped_memory(self):
        identifier = self.create([self.resume])
        captured = []
        def answer(question, documents, history, **kwargs):
            captured.append((documents, history))
            return {'answer': 'Python is listed. [Source 1]', 'sources': [{'document': self.resume, 'page': 1, 'text': 'Python'}]}
        with patch.object(conversation_api, 'ask_question', side_effect=answer):
            for index in range(4):
                self.assertEqual(client.post(f'/api/conversations/{identifier}/chat', json={'question': f'Question {index}'}).status_code, 200)
            self.assertEqual(len(captured[-1][1]), 4)
            self.assertEqual(len(history.get_messages(identifier)), 8)
            self.assertEqual(history.get_conversation(identifier)['title'], 'Question 0')
            self.assertEqual(client.patch('/api/conversations/' + identifier, json={'documents': [self.course]}).status_code, 200)
            client.post(f'/api/conversations/{identifier}/chat', json={'question': 'Follow up'})
            self.assertEqual(captured[-1], ([self.course], []))
            other = self.create([self.resume])
            client.post(f'/api/conversations/{other}/chat', json={'question': 'Independent'})
            self.assertEqual(captured[-1][1], [])
        before = len(history.get_messages(identifier))
        with patch.object(conversation_api, 'ask_question', side_effect=requests.ConnectionError):
            self.assertEqual(client.post(f'/api/conversations/{identifier}/chat', json={'question': 'Fail'}).status_code, 503)
        self.assertEqual(len(history.get_messages(identifier)), before)
        chat = history.get_conversation(identifier)
        with self.assertRaises(ValueError):
            history.save_exchange(identifier, 'Invalid', {'answer': 'No', 'sources': []}, chat['scope_version'] + 1)
        self.assertEqual(len(history.get_messages(identifier)), before)
        self.assertEqual(client.patch('/api/conversations/' + identifier, json={'title': 'Renamed'}).status_code, 200)
        self.assertEqual(history.get_conversation(identifier)['title'], 'Renamed')
        self.assertEqual(client.patch('/api/conversations/' + identifier, json={'title': '   '}).status_code, 400)
        self.assertEqual(client.delete('/api/conversations/' + identifier).status_code, 200)
        self.assertEqual(history.get_messages(identifier), [])
        self.assertEqual(client.get('/api/conversations/' + identifier).status_code, 404)

    def test_grounding_and_citation_validation(self):
        structured = json.dumps({'answer': 'Python is a technical skill. [Source 1]', 'insufficient_evidence': False,
                                 'evidence': [{'source_id': 1, 'quote': 'Python, SQL'}]})
        with patch.object(rag, 'call_ollama', return_value=structured) as call:
            result = rag.ask_question('Explain the technical skill evidence', documents=[self.resume])
            self.assertEqual(len(result['sources']), 1)
            prompt = call.call_args.args[1]
            self.assertNotIn('COURSE BROCHURE', prompt)
            self.assertIn('SPOKEN LANGUAGES', prompt)
            self.assertIn('credential', call.call_args.args[0])
        with patch.object(rag, 'call_ollama', return_value='Invented assertion. [Source 99]'):
            result = rag.ask_question('Explain skill evidence', documents=[self.resume])
            self.assertIn('retrieved source excerpts', result['answer'])
        with patch.object(rag, 'call_ollama') as call:
            result = rag.ask_question('List skills', documents=[])
            call.assert_not_called()
            self.assertEqual(result['sources'], [])
        with patch.object(rag, 'search_documents', return_value=None):
            self.assertIn('No relevant information', rag.ask_question('Unknown', documents=[self.resume])['answer'])

    def test_literal_evidence_validation(self):
        sources = [{'text': 'TECHNICAL SKILLS: Python, SQL'}]
        payload = {'answer': 'Python is listed.', 'insufficient_evidence': False,
                   'evidence': [{'source_id': 1, 'quote': 'Python, SQL'}]}
        self.assertIn('[Source 1]', rag.validate_answer(json.dumps(payload), sources))
        payload['evidence'][0]['quote'] = 'English and Hindi are technical skills'
        self.assertIn('retrieved source excerpts', rag.validate_answer(json.dumps(payload), sources))
        payload['insufficient_evidence'] = True
        self.assertIn('could not establish', rag.validate_answer(json.dumps(payload), sources))

    def test_exact_skill_comparison_keeps_classifications_separate(self):
        with patch.object(rag, 'call_ollama') as call:
            result = rag.ask_question('Compare course topics against resume skills', documents=[self.resume, self.course])
            call.assert_not_called()
            self.assertIn('Python', result['answer'])
            self.assertIn('Kubernetes', result['answer'])
            self.assertNotIn('Hindi', result['answer'])
            self.assertNotIn('Cloud Practitioner', result['answer'])
            self.assertNotIn('Completion certificate', result['answer'])

    def test_atomic_rollback_after_first_insert(self):
        identifier = self.create([self.resume])
        with history.get_connection() as connection:
            connection.executescript("CREATE TRIGGER reject_test_answer BEFORE INSERT ON messages WHEN NEW.content = 'ROLLBACK_TEST' BEGIN SELECT RAISE(ABORT, 'test rollback'); END;")
        try:
            with self.assertRaises(sqlite3.IntegrityError):
                history.save_exchange(identifier, 'This must roll back', {'answer': 'ROLLBACK_TEST', 'sources': []}, history.get_conversation(identifier)['scope_version'])
            self.assertEqual(history.get_messages(identifier), [])
        finally:
            with history.get_connection() as connection:
                connection.execute('DROP TRIGGER reject_test_answer')

    def test_external_websites_cannot_write_and_host_is_local(self):
        self.assertEqual(client.post('/api/conversations', json={}, headers={'Origin': 'https://external.example'}).status_code, 403)
        self.assertEqual(client.get('/api/documents', headers={'Host': 'external.example'}).status_code, 400)
        self.assertEqual(client.post('/api/conversations', json={}, headers={'Origin': 'http://127.0.0.1:5173'}).status_code, 200)

    def test_rewrite_only_for_followups(self):
        past = [{'role': 'user', 'content': 'Explain Python'}]
        with patch.object(rag, 'call_ollama', return_value='Explain Python advantages') as call:
            self.assertEqual(rag.rewrite_question('Explain SQL indexes', past), 'Explain SQL indexes')
            call.assert_not_called()
            self.assertIn('Previous topic: Explain Python', rag.rewrite_question('What are its advantages?', past))
            call.assert_not_called()
        self.assertLess(len(rag.format_history([{'role': 'user', 'content': 'x' * 5000}] * 100)), 2500)

    def test_registered_pdf_only_and_original_name(self):
        response = client.get('/api/documents/' + self.resume + '/file')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers['content-type'], 'application/pdf')
        self.assertIn('resume.pdf', response.headers['content-disposition'])
        self.assertNotIn(self.resume, response.headers['content-disposition'])
        self.assertTrue(response.content.startswith(b'%PDF-'))
        self.assertEqual(client.get('/api/documents/missing.pdf/file').status_code, 404)
        for name in ('../secret.pdf', '..\\secret.pdf', 'chat_history.db', '/etc/passwd'):
            with self.assertRaises(ValueError):
                manager.registered_pdf(name)

    def test_inference_busy_rejected(self):
        identifier = self.create([self.resume])
        conversation_api.inference_lock.acquire()
        try:
            self.assertEqual(client.post(f'/api/conversations/{identifier}/chat', json={'question': 'Hello'}).status_code, 429)
        finally:
            conversation_api.inference_lock.release()

    def test_local_page_rendering_and_limits(self):
        info = client.get('/api/documents/' + self.resume + '/info')
        self.assertEqual(info.status_code, 200)
        self.assertEqual(info.json()['page_count'], 1)
        response = client.get('/api/documents/' + self.resume + '/pages/1?zoom=125')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers['content-type'], 'image/png')
        self.assertEqual(response.headers['cache-control'], 'no-store')
        pixmap = pymupdf.Pixmap(response.content)
        self.assertLessEqual(pixmap.width * pixmap.height, 4_010_000)
        self.assertLessEqual(max(pixmap.width, pixmap.height), 2401)
        self.assertEqual(client.get('/api/documents/' + self.resume + '/pages/0').status_code, 400)
        self.assertEqual(client.get('/api/documents/' + self.resume + '/pages/2').status_code, 400)
        self.assertEqual(client.get('/api/documents/' + self.resume + '/pages/1?zoom=999').status_code, 422)
        self.assertEqual(client.get('/api/documents/missing.pdf/info').status_code, 404)


# Turbo acceptance tests extend the same isolated synthetic fixture suite.
class TurboTests(unittest.TestCase):
    upload = staticmethod(IntegrationTests.upload)
    create = IntegrationTests.create

    @classmethod
    def setUpClass(cls):
        IntegrationTests.setUpClass.__func__(cls)

    @classmethod
    def tearDownClass(cls):
        IntegrationTests.tearDownClass.__func__(cls)
    def test_instant_extraction_no_ai_and_cache_scope(self):
        from services import cache
        cache.invalidate()
        with patch.object(rag, 'call_ollama') as generate, patch.object(vectors, 'generate_embedding') as embed:
            first = rag.ask_question('So what are the main applicable skills in the document?', documents=[self.resume], cache_namespace='chat-a')
            second = rag.ask_question('So what are the main applicable skills in the document?', documents=[self.resume], cache_namespace='chat-a')
            other = rag.ask_question('So what are the main applicable skills in the document?', documents=[self.resume], cache_namespace='chat-b')
            generate.assert_not_called()
            embed.assert_not_called()
        self.assertEqual(first['performance']['route'], 'instant_extraction')
        self.assertEqual(first['performance']['ai_requests'], 0)
        self.assertFalse(first['performance']['extraction_cached'])
        self.assertTrue(second['performance']['extraction_cached'])
        self.assertFalse(other['performance']['extraction_cached'])
        self.assertIn('Python', first['answer'])
        self.assertNotIn('Hindi', first['answer'])
        self.assertNotIn('Cloud Practitioner', first['answer'])
        self.assertTrue(all(source['document'] == self.resume for source in first['sources']))
        self.assertTrue(all(source['page'] == 1 for source in first['sources']))

    def test_categories_dates_modules_and_uncertain_layout(self):
        resume = self.upload('sections.pdf', 'TECHNICAL SKILLS\nRust, SQL\nSPOKEN LANGUAGES\nFrench\nCERTIFICATIONS\nExample Certificate\nEDUCATION\nExample Degree 2022\nPROFESSIONAL EXPERIENCE\nEngineer, Example Co, 2023-2025\nCONTACT INFORMATION\nhello@example.invalid')
        course = self.upload('module-list.pdf', 'COURSE MODULES\nNetworking fundamentals\nDeployment basics')
        for query, doc, expected in [('List certifications',resume,'Example Certificate'),
                                     ('Identify educational qualifications',resume,'Example Degree'),
                                     ('Extract professional experience',resume,'Engineer'),
                                     ('Extract contact information',resume,'hello@example.invalid'),
                                     ('Extract dates',resume,'2023-2025'),
                                     ('List course modules',course,'Networking fundamentals')]:
            with patch.object(rag, 'call_ollama') as call:
                result = rag.ask_question(query, documents=[doc])
                call.assert_not_called()
            self.assertIn(expected, result['answer'])
            self.assertEqual(result['performance']['route'], 'instant_extraction')
        unlabelled = self.upload('uncertain.pdf', 'A narrative mentions Rust programming without a labelled skills section.')
        with patch.object(rag, 'call_ollama', return_value='Rust is mentioned. [Source 1]') as call:
            result = rag.ask_question('List technical skills', documents=[unlabelled])
            call.assert_called_once()
        self.assertEqual(result['performance']['route'], 'standard_rag')

    def test_partial_validation_and_pdf_hyphenation(self):
        sources = [{'document':'a.pdf','page':1,'text':'Technical know-\nledge includes Python and SQL.'}]
        text = 'The source mentions "Technical knowledge". [Source 1]\n\nAn invented claim. [Source 9]'
        result = rag.validate_answer(text, sources)
        self.assertIn('Technical knowledge', result)
        self.assertNotIn('invented', result)
        bad_quote = rag.validate_answer('The source says "Certified surgeon". [Source 1]', sources)
        self.assertIn('retrieved source excerpts', bad_quote)
        paraphrase = rag.validate_answer('Python and SQL are mentioned. [Source 1]', sources)
        self.assertEqual(paraphrase, 'Python and SQL are mentioned. [Source 1]')
        malformed = rag.validate_answer('{broken JSON', sources)
        self.assertIn('[Source 1]', malformed)
        self.assertIn('know-', malformed)

    def test_compact_citations_and_incremental_json_preview(self):
        sources = [{'document':'a.pdf','page':1,'text':'Python and SQL are listed.'}]
        payload = json.dumps({'answer':'Python and SQL are listed.', 'source_ids':[1]})
        self.assertEqual(rag.validate_answer(payload, sources), 'Python and SQL are listed. [Source 1]')
        self.assertEqual(rag.partial_answer('{"answer":"Python'), 'Python')
        self.assertEqual(rag.partial_answer('{"answer":"Line 1\\nLine 2","source_ids":[1]}'), 'Line 1\nLine 2')
        self.assertNotIn('source_ids', rag.partial_answer(payload))
        self.assertIn('retrieved source excerpts', rag.validate_answer(json.dumps({'answer':'Unknown', 'source_ids':[99]}), sources))
        absence = 'Python is listed. No further Python experience is provided. [Source 1]'
        checked = rag.validate_answer(absence, sources)
        self.assertIn('Python is listed.', checked)
        self.assertNotIn('No further', checked)

    def test_retrieval_cache_and_upload_delete_invalidation(self):
        from services import cache
        cache.invalidate()
        with patch.object(rag, 'call_ollama', return_value='Python is mentioned. [Source 1]'):
            one = rag.ask_question('Describe the listed technology.', documents=[self.resume], cache_namespace='cache-chat')
            two = rag.ask_question('Describe the listed technology.', documents=[self.resume], cache_namespace='cache-chat')
            self.assertFalse(one['performance']['retrieval_cached'])
            self.assertTrue(two['performance']['retrieval_cached'])
            uploaded = self.upload('cache-new.pdf', 'Cache invalidation synthetic text')
            three = rag.ask_question('Describe the listed technology.', documents=[self.resume], cache_namespace='cache-chat')
            self.assertFalse(three['performance']['retrieval_cached'])
            client.delete('/api/documents/' + uploaded)
            four = rag.ask_question('Describe the listed technology.', documents=[self.resume], cache_namespace='cache-chat')
            self.assertFalse(four['performance']['retrieval_cached'])
        from services.cache import BoundedCache
        bounded = BoundedCache(entries=2, bytes_limit=1000)
        for index in range(5): bounded.put(index, {'value':index})
        self.assertEqual(len(bounded.data), 2)
        self.assertLessEqual(bounded.bytes, 1000)

    def test_stream_stages_finalization_modes_and_performance_persistence(self):
        identifier = self.create([self.resume])
        def answer(question, documents, history, **kwargs):
            kwargs['on_event']({'type':'stage','stage':'Searching selected documents'})
            kwargs['on_event']({'type':'token','text':'Provisional unsupported draft', 'provisional':True})
            kwargs['on_event']({'type':'stage','stage':'Validating sources'})
            return {'answer':'Python is listed. [Source 1]', 'sources':[{'document':self.resume,'page':1,'text':'Python'}],
                    'performance':{'route':'standard_rag','mode':kwargs['mode'],'ai_requests':1}}
        with patch.object(conversation_api, 'ask_question', side_effect=answer):
            response = client.post(f'/api/conversations/{identifier}/chat/stream', json={'question':'Describe skills','mode':'turbo'})
        self.assertEqual(response.status_code, 200)
        events = [json.loads(line) for line in response.text.splitlines()]
        self.assertEqual(events[0]['type'], 'started')
        self.assertEqual(events[-1]['type'], 'final')
        self.assertTrue(any(event['type'] == 'token' and event['provisional'] for event in events))
        messages = history.get_messages(identifier)
        self.assertEqual(len(messages), 2)
        self.assertNotIn('Provisional', messages[-1]['content'])
        self.assertEqual(messages[-1]['performance']['mode'], 'turbo')
        self.assertEqual(client.post(f'/api/conversations/{identifier}/chat/stream', json={'question':'x','mode':'invalid'}).status_code, 422)

    def test_stream_cancellation_and_duplicate_protection(self):
        from threading import Thread, Event
        from uuid import uuid4
        started = Event()
        identifier = self.create([self.resume])
        request_id = str(uuid4())
        output = []
        def blocked(question, **kwargs):
            started.set()
            kwargs['cancel'].event.wait(4)
            kwargs['cancel'].check()
            raise AssertionError('Cancellation did not reach the worker')
        with patch.object(conversation_api, 'ask_question', side_effect=blocked):
            worker = Thread(target=lambda: output.append(client.post(f'/api/conversations/{identifier}/chat/stream', json={'question':'Describe evidence','request_id':request_id})))
            worker.start()
            self.assertTrue(started.wait(3))
            self.assertEqual(client.post(f'/api/conversations/{identifier}/chat/stream', json={'question':'Duplicate'}).status_code, 429)
            self.assertEqual(client.post(f'/api/conversations/wrong/requests/{request_id}/cancel').status_code, 404)
            response = client.post(f'/api/conversations/{identifier}/requests/{request_id}/cancel')
            self.assertEqual(response.status_code, 200)
            worker.join(5)
            self.assertFalse(worker.is_alive())
        self.assertEqual(history.get_messages(identifier), [])
        self.assertFalse(conversation_api.inference_lock.locked())

    def test_stream_disconnect_error_never_persists(self):
        identifier = self.create([self.resume])
        with patch.object(conversation_api, 'ask_question', side_effect=requests.ConnectionError):
            response = client.post(f'/api/conversations/{identifier}/chat/stream', json={'question':'Describe evidence'})
        events = [json.loads(line) for line in response.text.splitlines()]
        self.assertEqual(events[-1]['type'], 'error')
        self.assertIn('Ollama disconnected', events[-1]['detail'])
        self.assertEqual(history.get_messages(identifier), [])


class StabilityTests(unittest.TestCase):
    upload = staticmethod(IntegrationTests.upload)
    setUpClass = classmethod(IntegrationTests.setUpClass.__func__)
    tearDownClass = classmethod(IntegrationTests.tearDownClass.__func__)

    def test_qualified_extraction_does_not_answer_a_different_question(self):
        from services.extraction import extract_answer
        doc = self.upload('qualified.pdf', 'TECHNICAL SKILLS\nPython, SQL\nCONTACT INFORMATION\nhello@example.invalid')
        for question in ["What is the phone number?", "Which skills are programming languages?",
                         "What skills are missing?", "List skills from the course only",
                         "What skills were used in 2024?"]:
            with self.subTest(question=question):
                self.assertIsNone(extract_answer(question, [doc], 'qualified', manager.document_signature([doc])))
        email = extract_answer('What is the email address?', [doc], 'qualified', manager.document_signature([doc]))
        self.assertIn('hello@example.invalid', email['answer'])
        contact = self.upload('phone-fields.pdf', 'CONTACT INFORMATION\nhello@example.invalid\nReference: 1234567890\nPhone: +91 98765 43210')
        phone = extract_answer('What is the phone number?', [contact], 'qualified', manager.document_signature([contact]))
        self.assertIn('+91 98765 43210', phone['answer'])
        self.assertNotIn('1234567890', phone['answer'])
        both = extract_answer('List email and phone number', [contact], 'qualified', manager.document_signature([contact]))
        self.assertIn('hello@example.invalid', both['answer'])
        self.assertIn('+91 98765 43210', both['answer'])

    def test_changed_pdf_never_returns_old_index_or_cached_answer(self):
        doc = self.upload('changed.pdf', 'TECHNICAL SKILLS\nPython, SQL')
        rag.ask_question('List skills', documents=[doc])
        path = manager.UPLOAD_DIR / doc
        original = path.read_bytes()
        try:
            path.write_bytes(pdf_bytes('TECHNICAL SKILLS\nRust only'))
            for scope in ([doc], None):
                with self.subTest(scope=scope), patch.object(rag, 'call_ollama') as generate:
                    with self.assertRaisesRegex(ValueError, 'changed'):
                        rag.ask_question('List skills', documents=scope)
                    generate.assert_not_called()
        finally:
            path.write_bytes(original)

    def test_named_document_extraction_keeps_every_skill_and_only_its_sources(self):
        with patch.object(rag, 'call_ollama') as generate:
            result = rag.ask_question('What technical skills are listed in the resume only?', documents=[self.resume, self.course])
        generate.assert_not_called()
        self.assertIn('Python', result['answer'])
        self.assertIn('SQL', result['answer'])
        self.assertNotIn('Kubernetes', result['answer'])
        self.assertEqual({source['document'] for source in result['sources']}, {self.resume})

    def test_grouped_citations_validate_each_id(self):
        sources = [{'document':'a.pdf', 'page':1, 'text':'Python and SQL are listed.'},
                   {'document':'b.pdf', 'page':2, 'text':'Rust is listed.'}]
        valid = rag.validate_answer('Python and Rust are listed. [Source 1, Source 2]', sources)
        self.assertIn('[Source 1] [Source 2]', valid)
        invalid = rag.validate_answer('Invented fact. [Source 1, Source 99]', sources)
        self.assertIn('retrieved source excerpts', invalid)
        self.assertNotIn('Invented fact', invalid)

    def test_concurrent_identical_uploads_are_atomic(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        content = pdf_bytes('Concurrent duplicate ingestion stability fixture')
        barrier = Barrier(2)
        def upload():
            barrier.wait(timeout=5)
            return manager.upload_document('concurrent.pdf', content)
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: upload(), range(2)))
        self.assertEqual(sorted(result['status'] for result in results), ['duplicate', 'success'])
        self.assertEqual(results[0]['document'], results[1]['document'])
        self.assertTrue(manager.registered_pdf(results[0]['document']).is_file())

    def test_unreadable_pdf_errors_roll_back(self):
        document = pymupdf.open()
        document.new_page()
        blank = document.tobytes()
        document.close()
        for name, data in [('scan.pdf', blank), ('malformed.pdf', b'%PDF-1.7\nbroken')]:
            with self.subTest(name=name):
                response = client.post('/api/documents/upload', files={'file': (name, data)})
                self.assertEqual(response.status_code, 400, response.text)
                self.assertFalse(any(file.name.endswith('_' + name) for file in manager.UPLOAD_DIR.iterdir()))

    def test_partial_ingestion_cannot_be_queried_and_failure_preserves_library(self):
        from threading import Event, Thread
        entered, release = Event(), Event()
        previous = set(vectors.collection.get(include=[])['ids'])
        errors = []
        original_store = manager.store_chunks
        def partial(chunks):
            original_store(chunks[:1])
            entered.set()
            release.wait(5)
            raise requests.ConnectionError('Synthetic embedding outage')
        def upload():
            try:
                manager.upload_document('partial.pdf', pdf_bytes('Partial ingestion rollback marker'))
            except requests.ConnectionError:
                errors.append('rolled back')
        with patch.object(manager, 'store_chunks', side_effect=partial):
            worker = Thread(target=upload)
            worker.start()
            try:
                self.assertTrue(entered.wait(3))
                with self.assertRaisesRegex(ValueError, 'being updated'):
                    rag.ask_question('List skills', documents=None)
                self.assertEqual(client.get('/api/documents').status_code, 200)
            finally:
                release.set()
                worker.join(5)
        self.assertFalse(worker.is_alive())
        self.assertEqual(errors, ['rolled back'])
        self.assertEqual(set(vectors.collection.get(include=[])['ids']), previous)
        self.assertFalse(any(file.name.endswith('_partial.pdf') for file in manager.UPLOAD_DIR.iterdir()))

    def test_new_version_preserves_original_and_isolates_cached_extraction(self):
        old = self.upload('versioned.pdf', 'TECHNICAL SKILLS\nPython')
        first = rag.ask_question('List skills', documents=[old], cache_namespace='versioned')
        new = self.upload('versioned.pdf', 'TECHNICAL SKILLS\nRust')
        second = rag.ask_question('List skills', documents=[new], cache_namespace='versioned')
        restored = rag.ask_question('List skills', documents=[old], cache_namespace='versioned')
        self.assertNotEqual(old, new)
        self.assertIn('Python', first['answer'])
        self.assertIn('Rust', second['answer'])
        self.assertNotIn('Python', second['answer'])
        self.assertIn('Python', restored['answer'])
        self.assertTrue(manager.registered_pdf(old).is_file())

    def test_oversized_section_scan_falls_back_without_unbounded_extraction(self):
        from services.extraction import structured_document
        with pymupdf.open() as document:
            for number in range(129):
                document.new_page().insert_text((60, 60), f'TECHNICAL SKILLS\nPython page {number + 1}')
            content = document.tobytes()
        response = client.post('/api/documents/upload', files={'file': ('129-pages.pdf', content)})
        self.assertEqual(response.status_code, 200)
        doc = response.json()['document']
        self.assertEqual(response.json()['pages_with_text'], 129)
        self.assertIsNone(structured_document(doc))
        with patch.object(rag, 'call_ollama', return_value='Python is mentioned. [Source 1]') as generate:
            result = rag.ask_question('List skills', documents=[doc])
        generate.assert_called_once()
        self.assertEqual(result['performance']['route'], 'standard_rag')


if __name__ == '__main__':
    unittest.main()
