"""Latency controls preserve source content and prevent stacked retries."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from rag.tests import test_generation as fixtures
from rag.src.config import RAGConfig
from rag.src.generation.gemini_client import GeminiClient
from rag.src.retrieval.hybrid import HybridRetriever
from rag.src.schemas import SearchHit
from rag.src.server import build_handler
from rag.tests.test_generation import (
    FakeBM25Store, FakeVectorStore, FakeLLMClient, FakeSDKInteractions,
    _sample_chunk,
)


class LatencyTests(unittest.TestCase):
    def test_config_latency_knobs(self):
        with TemporaryDirectory() as tmp:
            p=Path(tmp)/'.env'
            p.write_text('RAG_CANDIDATE_K=4\nRAG_USE_RERANK=false\nRAG_RERANK_MAX_CHARS=900\nGEMINI_TIMEOUT_SECONDS=25\n')
            with patch.dict('os.environ', {}, clear=True):
                cfg=RAGConfig.from_env(p)
        self.assertEqual(cfg.candidate_k,4)
        self.assertFalse(cfg.use_rerank)
        self.assertEqual(cfg.rerank_max_chars,900)
        self.assertEqual(cfg.gemini_timeout_seconds,25)

    def test_rerank_payload_is_bounded_but_full_chunks_survive(self):
        chunk=_sample_chunk('C1','TOPIC005','Title','Section','Nội dung gốc. '*700)
        client=SimpleNamespace(rerank=lambda q,texts:[{'index':0,'score':.8}])
        hit=SearchHit(chunk=chunk,score=.01,cosine=.7,mode='hybrid')
        r=HybridRetriever(None,client=client,rerank_max_chars=1200)
        with patch.object(client,'rerank',wraps=client.rerank) as call:
            out=r.rerank('Câu hỏi',[hit])
        sent=call.call_args.args[1][0]
        self.assertLessEqual(len(sent),1200)
        self.assertTrue(sent.startswith(chunk['breadcrumb']))
        self.assertIs(out[0].chunk,chunk)
        self.assertGreater(len(out[0].chunk['text']),1200)

    def test_sdk_internal_retries_disabled(self):
        with patch('google.genai.Client') as factory:
            GeminiClient(api_key='fake')._get_sdk_client()
        self.assertEqual(factory.call_args.kwargs['http_options']['retry_options']['attempts'],1)

    def test_default_wrapper_attempts_are_two(self):
        interactions=FakeSDKInteractions([TimeoutError('temporary'),TimeoutError('temporary')])
        c=GeminiClient(api_key='fake',sdk_client=SimpleNamespace(interactions=interactions))
        with patch('rag.src.generation.gemini_client.time.sleep'):
            with self.assertRaises(RuntimeError): c.generate('prompt')
        self.assertEqual(len(interactions.calls),2)
        self.assertLess(interactions.calls[1]['timeout'],interactions.calls[0]['timeout'])

    def test_no_retry_after_timeout_budget_consumed(self):
        interactions=FakeSDKInteractions([TimeoutError('timeout')])
        c=GeminiClient(api_key='fake',timeout=30,sdk_client=SimpleNamespace(interactions=interactions))
        with patch('rag.src.generation.gemini_client.time.monotonic',side_effect=[0,0,31]), patch('rag.src.generation.gemini_client.time.sleep') as sleep:
            with self.assertRaises(RuntimeError): c.generate('prompt')
        self.assertEqual(len(interactions.calls),1)
        sleep.assert_not_called()

    def test_http_env_disables_rerank_and_candidate_default_reaches_retriever(self):
        chunk=_sample_chunk('C1','TOPIC005','Bàu Dũ','Đời sống','Săn bắt và hái lượm.')
        cfg=RAGConfig(gemini_api_key='fake',use_rerank=False,candidate_k=5)
        llm=FakeLLMClient('Người xưa săn bắt và hái lượm.')
        handler=build_handler(cfg,pg_store=FakeBM25Store([]),qdrant_store=FakeVectorStore([]),
                              dut_client=SimpleNamespace(),gemini_client=llm)
        hit=SearchHit(chunk=chunk,score=.016,cosine=.7,mode='hybrid')
        invoke=fixtures.ServerAskEndpointTests()._invoke
        with patch.object(HybridRetriever,'retrieve',return_value=[hit]) as retrieve, patch.object(HybridRetriever,'rerank',side_effect=AssertionError('rerank must be skipped')):
            status,body=invoke(handler,'POST','/ask',{'question':'Bàu Dũ kiếm ăn thế nào?'})
            self.assertEqual(status,200)
            self.assertEqual(body['retrieval_mode'],'hybrid')
            self.assertEqual(retrieve.call_args.kwargs['candidate_k'],5)
            status,body=invoke(handler,'POST','/query',{'query':'Bàu Dũ'})
            self.assertEqual(status,200)
        with patch.object(HybridRetriever,'retrieve',return_value=[hit]), patch.object(HybridRetriever,'rerank',return_value=[hit]) as rerank:
            invoke(handler,'POST','/query',{'query':'Bàu Dũ','rerank':True})
            rerank.assert_called_once()


if __name__=='__main__': unittest.main()
