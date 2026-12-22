"""Offline regression tests for academic RAG evidence gating."""
import unittest
from unittest.mock import patch

import Proje


class ResearchEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.query = 'Pediatrik ilaç doz hataları bilgisayarlı istem sistemleri'
        self.relevant = {
            'score': 0.42, 'title': 'Pediatric medication dose errors',
            'text': 'Pediatrik ilaç doz hataları ve bilgisayarlı istem sistemleri incelendi.',
            'source': 'research.pdf', 'page': 1,
        }

    def assert_blocked_without_api(self, evidence, query=None):
        with patch.object(Proje, 'gemini_generate') as generate:
            result = Proje.answer_research_with_gemini(
                self.query if query is None else query, evidence)
        self.assertEqual(result, Proje.NO_EVIDENCE)
        generate.assert_not_called()

    def test_empty_evidence_returns_no_evidence(self):
        self.assert_blocked_without_api([])

    def test_low_score_returns_no_evidence(self):
        hit = dict(self.relevant, score=0.12)
        self.assert_blocked_without_api([hit])

    def test_relevant_sufficient_evidence_calls_gemini(self):
        with patch.object(Proje, 'gemini_generate') as generate:
            generate.return_value.text = 'Yanıt [1]'
            result = Proje.answer_research_with_gemini(self.query, [self.relevant])
        self.assertEqual(result, 'Yanıt [1]')
        generate.assert_called_once()

    def test_irrelevant_high_score_is_blocked(self):
        unrelated = dict(self.relevant, score=0.91,
                         title='Ocean climate', text='Marine temperature and coral reefs.')
        self.assert_blocked_without_api([unrelated])

    def test_stopword_only_query_is_blocked(self):
        self.assert_blocked_without_api([self.relevant], 've ile için')

    def test_empty_query_is_blocked(self):
        self.assert_blocked_without_api([self.relevant], '')

    def test_terms_split_across_unrelated_sources_are_blocked(self):
        first = dict(self.relevant, score=0.90, title='pediatrik',
                     text='Pediatrik bakım ve çocuk sağlığı.')
        second = dict(self.relevant, score=0.88, title='Sistemler',
                      text='Bilgisayarlı istem yazılımları yetişkinlerde incelendi.')
        self.assert_blocked_without_api([first, second], 'pediatrik sistemler')

    def test_single_relevant_source_with_turkish_inflections_is_accepted(self):
        query = 'Pediatrik ilaç dozu hatası sistem'
        hit = dict(self.relevant, score=0.42, title='Klinik çalışma',
                   text='Pediatrik ilaç doz hataları bilgisayarlı istem sistemleri.')
        with patch.object(Proje, 'gemini_generate') as generate:
            generate.return_value.text = 'İlgili yanıt [1]'
            result = Proje.answer_research_with_gemini(query, [hit])
        self.assertEqual(result, 'İlgili yanıt [1]')
        generate.assert_called_once()

    def test_multiple_hits_are_assessed_together(self):
        weak = dict(self.relevant, score=0.10,
                    title='Other', text='Genel araştırma yöntemi.')
        second_relevant = dict(self.relevant, score=0.31,
                               text='Bilgisayarlı istem sistemlerinde ilaç doz hataları pediatrik.')
        with patch.object(Proje, 'gemini_generate') as generate:
            generate.return_value.text = 'Yanıt [1], [2]'
            result = Proje.answer_research_with_gemini(self.query, [weak, second_relevant])
        self.assertTrue(result.startswith('Yanıt'))
        generate.assert_called_once()

    def test_dose_gate_keeps_existing_threshold_and_blocks_api(self):
        with patch.object(Proje, 'gemini_generate') as generate:
            result = Proje.explain_dose_with_gemini('q', {}, {},
                [dict(self.relevant, score=0.24)], {'single_dose_mg': {'min': 1, 'max': 2}})
        self.assertTrue(result.startswith(Proje.NO_EVIDENCE))
        generate.assert_not_called()

    def test_labeled_metrics_report_actual_scored_denominators(self):
        with patch.object(Proje, 'dense_search', return_value=[{'pmcid': 'PMC10459115', 'score': 0.8}]), \
             patch.object(Proje, 'clinical_docs', []), patch.object(Proje, 'clinical_embeddings', None):
            result = Proje.run_labeled_test(verbose=False)
        self.assertEqual(result['n_total'], len(Proje.LABELED_TEST_SET))
        self.assertEqual(result['n_scored'], 18)
        self.assertEqual(result['n_unscored'], 2)
        self.assertEqual(result['language_counts']['tr'], {'total': 11, 'scored': 10})
        self.assertEqual(result['language_counts']['en'], {'total': 9, 'scored': 8})
        self.assertEqual(len(result['unscored']), 2)


if __name__ == '__main__':
    unittest.main()
