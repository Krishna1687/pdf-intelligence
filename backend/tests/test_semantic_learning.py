import json
import re
import unittest
from unittest.mock import patch

from test_integration import client, manager, vectors, embedding, pdf_bytes
import test_learning as learning_tests
from services import semantic_learning as semantic, cache
from services.learning import generate_artifact
from services.performance import Cancellation, Cancelled, current
upload=learning_tests.upload


def generated(system,prompt,**kwargs):
    metrics=current.get()
    if metrics:
        metrics.values['generation_requests']+=1
    entries=[]
    for line in prompt.splitlines():
        match=re.match(r'\[Source (\d+)\] .*? \| page \d+ \| (.*)',line)
        if match and len(match[2])>=8:
            entries.append({'kind':'fact','text':match[2],'source_id':int(match[1]),'quote':match[2]})
    return json.dumps({'items':entries[:4]})


class SemanticTests(unittest.TestCase):
    wait = learning_tests.LearningTests.wait

    @classmethod
    def setUpClass(cls):
        cls.embed=patch.object(vectors,'generate_embedding',side_effect=embedding)
        cls.embed.start()
        cls.doc=upload('semantic-report.pdf',[
            'OVERVIEW\nCedar is a local telemetry system.\nARCHITECTURE\nThe collector uses Rust and SQLite.\nA queue is defined as an ordered event buffer.\nFor example, a sensor sends an event to the queue.',
            'RETENTION\nEvents are retained for 72 hours.\nRECOVERY\nThe final recovery objective is 45 seconds.'])
        cls.other=upload('semantic-other.pdf',['OTHER PROJECT\nBirch retains data for 14 days.'])

    @classmethod
    def tearDownClass(cls):
        cls.embed.stop()

    def setUp(self):
        cache.invalidate()

    def test_fast_has_no_generation_and_api_defaults_stay_fast(self):
        with patch.object(semantic.rag,'call_ollama') as call:
            direct=generate_artifact([self.doc])
            response=client.post('/api/learning/jobs',json={'documents':[self.doc],'kind':'concepts'})
            result=self.wait(response.json()['id'])['result']
            call.assert_not_called()
        self.assertEqual(direct['generation_requests'],0)
        self.assertEqual(result['learning_mode'],'fast')
        labels={item['label'] for item in result['concepts']}
        self.assertIn('queue',labels)
        self.assertIn('Rust',labels)
        self.assertEqual(client.post('/api/learning/jobs',json={'documents':[self.doc],'kind':'explain','concept':'queue'}).status_code,422)

    def test_levels_and_configuration_have_isolated_caches(self):
        with patch.object(semantic.rag,'call_ollama',side_effect=generated) as call:
            for level in ['beginner','intermediate','advanced']:
                first=semantic.generate_semantic([self.doc],kind='explain',concept='queue',level=level)
                second=semantic.generate_semantic([self.doc],kind='explain',concept='queue',level=level)
                self.assertFalse(first['cached'])
                self.assertTrue(second['cached'])
                self.assertEqual(second['generation_requests'],0)
                self.assertIn('Document facts',first['answer'])
                self.assertEqual(first['level'],level)
            self.assertEqual(call.call_count,3)
            with patch.dict('os.environ',{'PDF_AI_THREADS':'2'}):
                changed=semantic.generate_semantic([self.doc],kind='explain',concept='queue')
                self.assertFalse(changed['cached'])
                self.assertEqual(changed['model_config']['options']['num_thread'],2)
            self.assertEqual(call.call_count,4)

    def test_summary_modes_notes_relationships_and_document_scope(self):
        with patch.object(semantic.rag,'call_ollama',side_effect=generated):
            for mode in ['quick','detailed','sections']:
                result=semantic.generate_semantic([self.doc],mode=mode)
                self.assertEqual(set(result['semantic_coverage']['source_ids']),set(range(1,len(result['sources'])+1)))
                self.assertTrue(all(source['document']==self.doc for source in result['sources']))
                self.assertNotIn('14 days',result['answer'])
                self.assertIn('45 seconds',result['answer'])
            notes=semantic.generate_semantic([self.doc],kind='notes')
            self.assertIn('Explicit source relationships',notes['answer'])
            self.assertIn('collector uses Rust',notes['answer'])
            pair=semantic.generate_semantic([self.doc,self.other])
            self.assertEqual({source['document'] for source in pair['sources']},{self.doc,self.other})
            other=semantic.generate_semantic([self.other])
            self.assertIn('14 days',other['answer'])
            self.assertNotIn('72 hours',other['answer'])

    def test_validation_rejects_bad_quotes_ids_units_numbers_and_examples(self):
        sources=[{'text':'The queue retains events for 72 hours.','document':'test.pdf','page':1}]
        quote=sources[0]['text']
        valid={'kind':'fact','text':quote,'quote':quote,'source_id':1}
        for changes in [{'source_id':99},{'quote':'An invented quotation.'},{'text':'The queue retains events for 90 hours.'},
                        {'text':'The queue retains events for 72 days.'},{'kind':'example'},{'text':'A medical diagnosis is certain.'},
                        {'text':'The queue does not retain events for 72 hours.'}]:
            self.assertEqual(semantic.checked_items(json.dumps({'items':[{**valid,**changes}]}),sources,{1},[(1,quote)]),[])
        for changes in [{'kind':[]},{'text':'The queue requires events for 72 hours.'}]:
            self.assertEqual(semantic.checked_items(json.dumps({'items':[{**valid,**changes}]}),sources,{1},[(1,quote)]),[])
        arrival={**valid,'kind':'interpretation','text':'The queue stores events in the order they arrive.'}
        self.assertEqual(semantic.checked_items(json.dumps({'items':[arrival]}),sources,{1},[(1,quote)]),[])
        received={**valid,'kind':'interpretation','text':'Events form a queue in the order they are received.'}
        self.assertEqual(semantic.checked_items(json.dumps({'items':[received]}),sources,{1},[(1,quote)]),[])
        ensured={**valid,'text':'The queue ensures events are retained for 72 hours.'}
        self.assertEqual(semantic.checked_items(json.dumps({'items':[ensured]}),sources,{1},[(1,quote)]),[])
        changed_number={**valid,'text':'The queue retains events for ninety hours.'}
        self.assertEqual(semantic.checked_items(json.dumps({'items':[changed_number]}),sources,{1},[(1,quote)]),[])
        invented_tool={**valid,'text':'The queue uses PostgreSQL and retains events for 72 hours.'}
        self.assertEqual(semantic.checked_items(json.dumps({'items':[invented_tool]}),sources,{1},[(1,quote)]),[])
        wrong_identity={**valid,'text':'Birch retains queue events for 72 hours.'}
        self.assertEqual(semantic.checked_items(json.dumps({'items':[wrong_identity]}),sources,{1},[(1,quote)]),[])
        relation_quote='The queue uses SQLite for durable storage.'
        relation_sources=[{'text':relation_quote,'document':'test.pdf','page':1}]
        self_relation={'kind':'fact','text':'SQLite uses SQLite for durable storage.','quote':relation_quote,'source_id':1}
        self.assertEqual(semantic.checked_items(json.dumps({'items':[self_relation]}),relation_sources,{1},[(1,relation_quote)]),[])
        reverse_quote='The collector sends events to the queue.'
        reversed_relation={'kind':'fact','text':'The queue sends events to the collector.','quote':reverse_quote,'source_id':1}
        self.assertEqual(semantic.checked_items(json.dumps({'items':[reversed_relation]}),[{'text':reverse_quote}],{1},[(1,reverse_quote)]),[])
        checked=semantic.checked_items(json.dumps({'items':[valid,{**valid,'kind':'interpretation'}]}),sources,{1},[(1,quote)])
        self.assertEqual(len(checked),2)
        fixed={key:{'text':quote,'quote':quote,'source_id':1} for key in ['fact','interpretation','takeaway']}
        self.assertEqual([item['kind'] for item in semantic.checked_items(json.dumps(fixed),sources,{1},[(1,quote)])],['fact','interpretation','takeaway'])
        self.assertEqual(semantic.checked_items('{broken',sources,{1},[(1,quote)]),[])

    def test_malformed_model_output_falls_back_to_original_mapped_sources(self):
        with patch.object(semantic.rag,'call_ollama',return_value='{broken'):
            result=semantic.generate_semantic([self.doc])
        self.assertGreater(result['validation_fallback_groups'],0)
        self.assertIn('Original mapped evidence',result['answer'])
        self.assertIn('45 seconds',result['answer'])

    def test_long_document_maps_final_page_and_rejects_excess_before_model_calls(self):
        doc=upload('semantic-long.pdf',[f'SECTION {n}\nMarker CEDAR-{n:03d} identifies archive unit {n}.' for n in range(1,41)])
        with patch.object(semantic.rag,'call_ollama',side_effect=generated) as call:
            result=semantic.generate_semantic([doc])
        self.assertIn(40,{source['page'] for index,source in enumerate(result['sources'],1) if index in result['semantic_coverage']['source_ids']})
        self.assertIn('CEDAR-040',result['answer'])
        self.assertLessEqual(call.call_count,semantic.MAX_CALLS)
        with patch.object(semantic.rag,'call_ollama',side_effect=generated) as sections_call:
            sectioned=semantic.generate_semantic([doc],mode='sections')
        self.assertLessEqual(sections_call.call_count,semantic.MAX_CALLS)
        self.assertIn('CEDAR-040',sectioned['answer'])
        self.assertIn('**SECTION 40**',sectioned['answer'])
        cache.invalidate()
        with patch.object(semantic,'MAX_CALLS',1), patch.object(semantic.rag,'call_ollama') as call:
            with self.assertRaisesRegex(ValueError,'No model call'):
                semantic.generate_semantic([doc],mode='sections')
            call.assert_not_called()

    def test_cancellation_mutation_and_deletion_never_reuse_semantic_results(self):
        cancel=Cancellation()
        def stop(*args,**kwargs):
            cancel.cancel()
            cancel.check()
        with patch.object(semantic.rag,'call_ollama',side_effect=stop), self.assertRaises(Cancelled):
            semantic.generate_semantic([self.doc],cancel=cancel)
        self.assertEqual(len(cache.semantic_learning.data),0)
        def changed(*args,**kwargs):
            cache.invalidate()
            return generated(*args,**kwargs)
        with patch.object(semantic.rag,'call_ollama',side_effect=changed), self.assertRaisesRegex(ValueError,'changed'):
            semantic.generate_semantic([self.doc])
        self.assertEqual(len(cache.semantic_learning.data),0)
        with patch.object(semantic.rag,'call_ollama',side_effect=generated):
            semantic.generate_semantic([self.doc])
            path=manager.UPLOAD_DIR/self.doc
            original=path.read_bytes()
            try:
                path.write_bytes(pdf_bytes('Changed document'))
                with self.assertRaisesRegex(ValueError,'changed'):
                    semantic.generate_semantic([self.doc])
            finally:
                path.write_bytes(original)
            disposable=upload('semantic-delete.pdf',['CONTENT\nTemporary queue uses local storage.'])
            semantic.generate_semantic([disposable])
            manager.delete_document(disposable)
            with self.assertRaises(FileNotFoundError):
                semantic.generate_semantic([disposable])

    def test_explicit_relationships_are_source_text_not_invented_edges(self):
        sources=[{'text':'Alpha and Beta are mentioned.','page':1},
                 {'text':'The collector uses Rust.','page':2}]
        relationships=semantic.explicit_relationships(sources)
        self.assertEqual(relationships,[{'text':'The collector uses Rust.','source_id':2}])

    def test_api_semantic_error_recovery_and_input_validation(self):
        for extra in [{'level':'expert'},{'learning_mode':'automatic'},{'kind':'explain','learning_mode':'deep'}]:
            self.assertEqual(client.post('/api/learning/jobs',json={'documents':[self.doc],**extra}).status_code,422)
        import requests
        with patch.object(semantic.rag,'call_ollama',side_effect=requests.ConnectionError):
            job=client.post('/api/learning/jobs',json={'documents':[self.doc],'learning_mode':'deep'}).json()['id']
            self.assertEqual(self.wait(job)['status'],'error')
        with patch.object(semantic.rag,'call_ollama',side_effect=generated):
            job=client.post('/api/learning/jobs',json={'documents':[self.doc],'learning_mode':'deep','kind':'explain','concept':'queue'}).json()['id']
            result=self.wait(job)
            self.assertEqual(result['status'],'complete')
            self.assertEqual(result['result']['learning_mode'],'deep')
