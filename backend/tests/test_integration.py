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
        def answer(question, documents, history):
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
            result = rag.ask_question('List technical skills', documents=[self.resume])
            self.assertEqual(len(result['sources']), 1)
            prompt = call.call_args.args[1]
            self.assertNotIn('COURSE BROCHURE', prompt)
            self.assertIn('SPOKEN LANGUAGES', prompt)
            self.assertIn('credential', call.call_args.args[0])
        with patch.object(rag, 'call_ollama', return_value='Invented assertion. [Source 99]'):
            result = rag.ask_question('List skills', documents=[self.resume])
            self.assertIn('could not be validated', result['answer'])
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
        self.assertIn('could not be validated', rag.validate_answer(json.dumps(payload), sources))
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
            self.assertEqual(rag.rewrite_question('What are its advantages?', past), 'Explain Python advantages')
            call.assert_called_once()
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


if __name__ == '__main__':
    unittest.main()
