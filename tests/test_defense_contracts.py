import unittest
from datetime import datetime, timezone

from rse.defense import (
    DecisionMode,
    EventBatch,
    Evidence,
    ObserveOnlyPolicy,
    PermittedAction,
    SecurityEvent,
)


NOW = datetime(2026, 12, 28, 12, 0, tzinfo=timezone.utc)


def event():
    return SecurityEvent(
        event_id="evt-001",
        observed_at=NOW,
        received_at=NOW,
        source="app-log",
        tenant_ref="tenant-hash-01",
        asset_ref="service-api",
        action="login_attempt",
        outcome="denied",
        route_template="/v1/login",
    )


class DefenseContractTests(unittest.TestCase):
    def test_event_contract_is_versioned_and_serializable(self):
        payload = event().to_dict()
        self.assertEqual(payload["schema_version"], "1.0")
        self.assertEqual(payload["event_id"], "evt-001")
        self.assertEqual(payload["observed_at"], NOW.isoformat())

    def test_rejects_unsupported_schema_versions(self):
        with self.assertRaisesRegex(ValueError, "unsupported event schema"):
            SecurityEvent(
                event_id="evt-v2",
                observed_at=NOW,
                received_at=NOW,
                source="app",
                tenant_ref="tenant-1",
                asset_ref="api",
                action="login",
                outcome="denied",
                schema_version="2.0",
            )
        with self.assertRaisesRegex(ValueError, "unsupported event batch schema"):
            EventBatch("batch-v2", NOW, (event(),), schema_version="2.0")

    def test_retains_observed_and_received_clock_skew(self):
        later = datetime(2026, 12, 28, 14, 0, tzinfo=timezone.utc)
        delayed = SecurityEvent(
            event_id="evt-delayed",
            observed_at=NOW,
            received_at=later,
            source="app",
            tenant_ref="tenant-1",
            asset_ref="api",
            action="request",
            outcome="ok",
        )
        self.assertEqual(delayed.to_dict()["observed_at"], NOW.isoformat())
        self.assertEqual(delayed.to_dict()["received_at"], later.isoformat())

    def test_rejects_naive_timestamps_and_unbounded_identifiers(self):
        with self.assertRaisesRegex(ValueError, "timezone-aware"):
            SecurityEvent(
                event_id="evt-1",
                observed_at=datetime(2026, 12, 28),
                received_at=NOW,
                source="app",
                tenant_ref="tenant-1",
                asset_ref="api",
                action="login",
                outcome="denied",
            )
        with self.assertRaisesRegex(ValueError, "opaque identifier"):
            SecurityEvent(
                event_id="../secret",
                observed_at=NOW,
                received_at=NOW,
                source="app",
                tenant_ref="tenant-1",
                asset_ref="api",
                action="login",
                outcome="denied",
            )

    def test_policy_is_deterministic_and_always_observe_only(self):
        policy = ObserveOnlyPolicy()
        evidence = (
            Evidence("ev-2", "evt-001", "rate_signal", "proxy", "rate elevated", NOW),
            Evidence("ev-1", "evt-001", "auth_signal", "auth", "failures observed", NOW),
        )
        first = policy.evaluate(event(), evidence)
        second = policy.evaluate(event(), tuple(reversed(evidence)))
        self.assertEqual(first.to_dict(), second.to_dict())
        self.assertEqual(first.mode, DecisionMode.OBSERVE_ONLY)
        self.assertEqual(first.action, PermittedAction.NONE)
        self.assertTrue(first.requires_human_review)
        self.assertEqual(first.evidence_ids, ("ev-1", "ev-2"))

    def test_missing_evidence_stays_observe_only_without_escalation(self):
        decision = ObserveOnlyPolicy().evaluate(event())
        self.assertEqual(decision.mode, DecisionMode.OBSERVE_ONLY)
        self.assertEqual(decision.action, PermittedAction.NONE)
        self.assertFalse(decision.requires_human_review)
        self.assertEqual(decision.reason_codes, ("NO_EVIDENCE",))

    def test_rejects_evidence_for_another_event_and_duplicate_ids(self):
        policy = ObserveOnlyPolicy()
        wrong = Evidence("ev-1", "evt-other", "signal", "proxy", "summary", NOW)
        with self.assertRaisesRegex(ValueError, "evaluation scope"):
            policy.evaluate(event(), (wrong,))
        duplicate = Evidence("ev-1", "evt-001", "signal", "proxy", "summary", NOW)
        with self.assertRaisesRegex(ValueError, "duplicate evidence_id"):
            policy.evaluate(event(), (duplicate, duplicate))

    def test_event_batch_is_canonical_and_rejects_duplicate_events(self):
        batch = EventBatch("batch-001", NOW, (event(),))
        self.assertEqual(batch.to_json(), EventBatch("batch-001", NOW, (event(),)).to_json())
        self.assertEqual(batch.to_dict()["events"][0]["event_id"], "evt-001")
        with self.assertRaisesRegex(ValueError, "duplicate event_id"):
            EventBatch("batch-dup", NOW, (event(), event()))

    def test_batch_policy_replay_is_deterministic_and_observe_only(self):
        second_event = SecurityEvent(
            event_id="evt-002",
            observed_at=NOW,
            received_at=NOW,
            source="app-log",
            tenant_ref="tenant-hash-01",
            asset_ref="service-api",
            action="logout",
            outcome="success",
        )
        batch = EventBatch("batch-002", NOW, (event(), second_event))
        evidence = (
            Evidence("ev-2", "evt-001", "rate_signal", "proxy", "rate elevated", NOW),
            Evidence("ev-1", "evt-002", "auth_signal", "auth", "auth observed", NOW),
        )
        policy = ObserveOnlyPolicy()
        first = policy.evaluate_batch(batch, evidence)
        second = policy.evaluate_batch(batch, tuple(reversed(evidence)))
        self.assertEqual([item.to_dict() for item in first], [item.to_dict() for item in second])
        self.assertTrue(all(item.mode == DecisionMode.OBSERVE_ONLY for item in first))
        self.assertTrue(all(item.action == PermittedAction.NONE for item in first))

    def test_batch_rejects_foreign_or_duplicate_evidence(self):
        batch = EventBatch("batch-003", NOW, (event(),))
        foreign = Evidence("ev-x", "evt-other", "signal", "proxy", "summary", NOW)
        with self.assertRaisesRegex(ValueError, "outside the evaluation scope"):
            ObserveOnlyPolicy().evaluate_batch(batch, (foreign,))
        duplicate = Evidence("ev-x", "evt-001", "signal", "proxy", "summary", NOW)
        with self.assertRaisesRegex(ValueError, "duplicate evidence_id"):
            ObserveOnlyPolicy().evaluate_batch(batch, (duplicate, duplicate))

    def test_batch_enforces_serialized_size_limit(self):
        long_value = "x" * 128
        large_events = tuple(
            SecurityEvent(
                event_id=f"evt-{index}",
                observed_at=NOW,
                received_at=NOW,
                source=long_value,
                tenant_ref=long_value,
                asset_ref=long_value,
                action=long_value,
                outcome="o" * 64,
                route_template="r" * 256,
            )
            for index in range(500)
        )
        with self.assertRaisesRegex(ValueError, "serialized bytes"):
            EventBatch("batch-bytes", NOW, large_events)

    def test_evidence_collection_is_bounded(self):
        many = tuple(
            Evidence(f"ev-{index}", "evt-001", "signal", "proxy", "summary", NOW)
            for index in range(501)
        )
        with self.assertRaisesRegex(ValueError, "exceeds 500 items"):
            ObserveOnlyPolicy().evaluate(event(), many)

    def test_batch_bounds_generator_consumption(self):
        visited = []

        def unbounded_events():
            for index in range(10000):
                visited.append(index)
                yield SecurityEvent(
                    event_id=f"evt-{index}",
                    observed_at=NOW,
                    received_at=NOW,
                    source="app",
                    tenant_ref="tenant-1",
                    asset_ref="api",
                    action="request",
                    outcome="ok",
                )

        with self.assertRaisesRegex(ValueError, "exceeds 500 events"):
            EventBatch("batch-generator", NOW, unbounded_events())
        self.assertEqual(len(visited), 501)

    def test_evidence_generator_consumption_is_bounded(self):
        visited = []

        def unbounded_evidence():
            for index in range(10000):
                visited.append(index)
                yield Evidence(f"ev-{index}", "evt-001", "signal", "proxy", "summary", NOW)

        with self.assertRaisesRegex(ValueError, "exceeds 500 items"):
            ObserveOnlyPolicy().evaluate(event(), unbounded_evidence())
        self.assertEqual(len(visited), 501)

    def test_batch_enforces_event_count_limit(self):
        events = tuple(
            SecurityEvent(
                event_id=f"evt-{index}",
                observed_at=NOW,
                received_at=NOW,
                source="app",
                tenant_ref="tenant-1",
                asset_ref="api",
                action="request",
                outcome="ok",
            )
            for index in range(501)
        )
        with self.assertRaisesRegex(ValueError, "exceeds 500 events"):
            EventBatch("batch-large", NOW, events)

    def test_evidence_serialization_redacts_secret_like_content(self):
        item = Evidence(
            "ev-3", "evt-001", "log_signal", "app-log",
            "authorization: Bearer abc.def.ghi", NOW,
        )
        self.assertNotIn("abc.def.ghi", item.to_dict()["summary"])


if __name__ == "__main__":
    unittest.main()
