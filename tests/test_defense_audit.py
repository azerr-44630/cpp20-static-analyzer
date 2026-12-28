import unittest
from dataclasses import replace
from datetime import datetime, timezone

from rse.defense import Evidence, ObserveOnlyPolicy, SecurityEvent
from rse.defense_audit import AuditEnvelope, GENESIS_HASH, verify_audit_chain


NOW = datetime(2026, 12, 28, 12, 0, tzinfo=timezone.utc)


def make_event(event_id="evt-001"):
    return SecurityEvent(
        event_id=event_id,
        observed_at=NOW,
        received_at=NOW,
        source="app-log",
        tenant_ref="tenant-hash-01",
        asset_ref="service-api",
        action="login_attempt",
        outcome="denied",
    )


class AuditChainTests(unittest.TestCase):
    def test_creates_and_verifies_linked_audit_records(self):
        policy = ObserveOnlyPolicy()
        first_event = make_event()
        first_evidence = (Evidence("ev-1", "evt-001", "auth_signal", "auth", "login denied", NOW),)
        first_decision = policy.evaluate(first_event, first_evidence)
        first = AuditEnvelope.create(1, GENESIS_HASH, first_event, first_evidence, first_decision)

        second_event = make_event("evt-002")
        second_decision = policy.evaluate(second_event)
        second = AuditEnvelope.create(2, first.record_hash, second_event, (), second_decision)

        self.assertTrue(verify_audit_chain((first, second)))
        self.assertTrue(verify_audit_chain((first, second), expected_last_hash=second.record_hash))
        self.assertEqual(first.to_dict()["record_hash"], first.record_hash)

    def test_detects_content_tampering_and_record_reordering(self):
        policy = ObserveOnlyPolicy()
        first_event = make_event()
        first_decision = policy.evaluate(first_event)
        first = AuditEnvelope.create(1, GENESIS_HASH, first_event, (), first_decision)

        second_event = make_event("evt-002")
        second_decision = policy.evaluate(second_event)
        second = AuditEnvelope.create(2, first.record_hash, second_event, (), second_decision)

        changed_event = replace(first_event, action="privilege_escalation")
        tampered = replace(first, event=changed_event)
        self.assertFalse(verify_audit_chain((tampered, second)))
        self.assertFalse(verify_audit_chain((second, first)))
        self.assertFalse(verify_audit_chain((first,), expected_last_hash=second.record_hash))

    def test_trusted_anchor_detects_rewritten_chain_head(self):
        event = make_event()
        decision = ObserveOnlyPolicy().evaluate(event)
        record = AuditEnvelope.create(1, GENESIS_HASH, event, (), decision)
        self.assertFalse(verify_audit_chain((record,), expected_last_hash="f" * 64))

    def test_rejects_mismatched_evidence_and_non_observe_decision(self):
        event = make_event()
        wrong = Evidence("ev-x", "evt-other", "signal", "proxy", "summary", NOW)
        decision = ObserveOnlyPolicy().evaluate(event)
        with self.assertRaisesRegex(ValueError, "outside the evaluation scope"):
            AuditEnvelope.create(1, GENESIS_HASH, event, (wrong,), decision)

    def test_rejects_decision_review_state_that_disagrees_with_evidence(self):
        event = make_event()
        evidence = (Evidence("ev-1", "evt-001", "signal", "proxy", "summary", NOW),)
        decision = ObserveOnlyPolicy().evaluate(event, evidence)
        inconsistent = replace(decision, requires_human_review=False)
        with self.assertRaisesRegex(ValueError, "review state"):
            AuditEnvelope.create(1, GENESIS_HASH, event, evidence, inconsistent)

    def test_rejects_invalid_sequence_and_hash(self):
        event = make_event()
        decision = ObserveOnlyPolicy().evaluate(event)
        with self.assertRaisesRegex(ValueError, "positive integer"):
            AuditEnvelope.create(0, GENESIS_HASH, event, (), decision)
        with self.assertRaisesRegex(ValueError, "previous_hash"):
            AuditEnvelope.create(1, "not-a-hash", event, (), decision)

    def test_verifier_is_bounded(self):
        visited = []

        def unbounded_records():
            for index in range(10001):
                visited.append(index)
                yield None

        self.assertFalse(verify_audit_chain(unbounded_records()))
        self.assertEqual(len(visited), 10001)


if __name__ == "__main__":
    unittest.main()
