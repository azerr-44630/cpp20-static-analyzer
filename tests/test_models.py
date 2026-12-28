import json
import unittest

from rse.models import Finding, FindingStatus, Severity


class FindingSerializationTests(unittest.TestCase):
    def test_json_finding_schema_and_enum_values_remain_stable(self):
        finding = Finding(
            id='RSE-TEST-001', title='Synthetic test finding', severity=Severity.LOW,
            confidence=0.5, category='test', location='sample.py:1',
            evidence='example()', impact='Synthetic only.', preconditions='Synthetic only.',
            recommendation='No action.', validation='Covered by unit test.',
        )
        payload = finding.to_dict()
        self.assertEqual(list(payload), [
            'id', 'title', 'severity', 'confidence', 'category', 'location',
            'evidence', 'impact', 'preconditions', 'recommendation', 'validation', 'status',
        ])
        self.assertEqual(payload['severity'], 'Low')
        self.assertEqual(payload['status'], 'New')
        self.assertIsInstance(payload['severity'], str)
        self.assertIsInstance(payload['status'], str)
        self.assertEqual(json.loads(json.dumps(payload))['confidence'], 0.5)


    def test_non_default_status_serializes_as_its_public_label(self):
        finding = Finding(
            id='RSE-TEST-002', title='Status serialization', severity=Severity.INFO,
            confidence=0.1, category='test', location='sample.py:2',
            evidence='example()', impact='Synthetic only.', preconditions='Synthetic only.',
            recommendation='No action.', validation='Covered by unit test.',
            status=FindingStatus.FALSE_POSITIVE,
        )
        self.assertEqual(finding.to_dict()['status'], 'False Positive')


if __name__ == '__main__':
    unittest.main()
