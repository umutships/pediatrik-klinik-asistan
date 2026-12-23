import unittest

import Proje


class FaithfulnessAuditTests(unittest.TestCase):
    def test_records_preserve_unit_original_and_duplicate_semantics(self):
        records = Proje.extract_mg_value_records('100–200 mg; 10 mg/kg; 0.1 g')
        self.assertEqual([(r['value'], r['unit'], r['original']) for r in records], [
            (100.0, 'mg', '100–200 mg'), (200.0, 'mg', '100–200 mg'),
            (10.0, 'mg/kg', '10 mg/kg'), (0.1, 'g', '0.1 g'),
        ])
        self.assertEqual(Proje.extract_mg_values('100 mg; 100 mg; 10 mg/kg; 10 mg/kg'),
                         [100.0, 10.0, 10.0])

    def test_categories_are_independent_and_have_priority(self):
        result = Proje.classify_faithfulness_value(
            {'value': 100.0, 'unit': 'mg'}, {100.0})
        self.assertTrue(result['categories']['exact_match'])
        self.assertTrue(result['categories']['tolerance_match'])
        self.assertEqual(result['primary_category'], 'exact_match')
        self.assertEqual(result['category_match_count'], 2)

    def test_fixed_rule_does_not_cross_units(self):
        allowed = {100.0}
        mgkg = Proje.classify_faithfulness_value(
            {'value': 10.0, 'unit': 'mg/kg'}, allowed)
        mg = Proje.classify_faithfulness_value(
            {'value': 10.0, 'unit': 'mg'}, allowed)
        self.assertEqual(mgkg['primary_category'], 'fixed_mg_per_kg_rule_match')
        self.assertEqual(mg['primary_category'], 'unmatched')
        self.assertTrue(mg['legacy_accepted'])

    def test_grams_compare_as_mass_with_legacy_conversion(self):
        result = Proje.classify_faithfulness_value(
            {'value': 0.1, 'legacy_value': 100.0, 'unit': 'g'}, {100.0})
        self.assertEqual(result['primary_category'], 'exact_match')
        self.assertTrue(result['legacy_accepted'])


if __name__ == '__main__':
    unittest.main()
