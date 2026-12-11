import sqlite3
import tempfile
import unittest
from contextlib import closing
from dataclasses import replace
from pathlib import Path

from rag_preflight import (
    Snapshot, SQLiteSnapshotStore, UnsafePlanError, audit_plan_embeddings,
    build_snapshot, plan_update, stable_chunk_id,
)
from test_review_fixes import document, shrink, snap


class ProductionRegressionTests(unittest.TestCase):
    def test_headroom_is_immutable_and_default_metrics_omit_document_identity(self):
        plan = plan_update(snap(document(), document('other')), snap(shrink('d', 4, 3)))
        original_hash = hash(plan)
        plan.to_dict()['deletion_policy']['worst_document']['observed'] = 0
        self.assertEqual(plan.to_dict()['deletion_policy']['worst_document']['observed'], .25)
        self.assertEqual(hash(plan), original_hash)
        self.assertNotIn('document_id', plan.metrics()['deletion_policy']['worst_document'])

    def test_verify_detects_accidental_row_loss(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'ledger.db'
            with SQLiteSnapshotStore(path) as store:
                store.commit(store.plan(snap(document(), document('other'))))
                self.assertTrue(store.verify().passed)
            with closing(sqlite3.connect(path)) as db, db:
                db.execute('DELETE FROM documents WHERE document_id=?', ('other',))
            with SQLiteSnapshotStore(path) as store:
                report = store.verify()
                self.assertFalse(report.passed)
                self.assertIn('ledger_commit_mismatch', {finding.code for finding in report.findings})

    def test_late_worker_cannot_plan_with_an_old_source_expectation(self):
        doc, receipt, rows = document()
        for row in rows:
            row['metadata']['source_version'] = 'v2'
        newer = snap((replace(doc, source_version='v2'), replace(receipt, source_version='v2'), rows))
        older = snap(document())
        with SQLiteSnapshotStore(':memory:') as store:
            store.commit(store.plan(older, expected_source_versions={'d': None}))
            store.commit(store.plan(newer, expected_source_versions={'d': 'v1'}))
            with self.assertRaises(UnsafePlanError) as error:
                store.plan(older, expected_source_versions={'d': 'v1'})
            self.assertEqual(error.exception.code, 'source_version_mismatch')
            self.assertEqual(store.load_documents(['d']).documents[0].source_version, 'v2')

    def test_partial_listing_cannot_retire_a_document_missing_from_next_page(self):
        committed = snap(document('first-page'), document('second-page'))
        candidate = snap(document('first-page'))
        with self.assertRaises(UnsafePlanError) as error:
            plan_update(committed, candidate, retire_documents=['second-page'],
                        source_inventory_complete=False)
        self.assertEqual(error.exception.code, 'incomplete_source_inventory')
        plan = plan_update(committed, candidate, source_inventory_complete=False)
        self.assertEqual(plan.preserved_documents, ('second-page',))

    def test_total_budget_includes_scoped_shrink_and_retirement(self):
        committed = snap(document('d'), document('retired'))
        candidate = snap(shrink('d', 4, 3))
        options = dict(allow_shrink={'d': .25}, retire_documents=['retired'], max_removed_chunks=0)
        with self.assertRaises(UnsafePlanError) as error:
            plan_update(committed, candidate, max_total_removed_chunks=4, **options)
        self.assertEqual(error.exception.code, 'max_total_removed_chunks')
        self.assertEqual(len(plan_update(committed, candidate, max_total_removed_chunks=5, **options).removed), 5)

    def test_changed_embedding_input_reembeds_and_round_trips_through_ledger(self):
        doc, receipt, rows = document(count=1)
        chunk_id = stable_chunk_id('n', 'd', '0')
        def build(title):
            return build_snapshot([doc], [receipt], rows, namespace='n', pipeline_id='p',
                                  embedding_model='m', embedding_inputs={chunk_id: f'{title} {rows[0]["text"]}'})

        before, after = build('Old title'), build('New title')
        legacy = snap(document(count=1))
        self.assertEqual(legacy.to_dict()['schema_version'], 1)
        self.assertEqual(Snapshot.from_dict(legacy.to_dict()), legacy)
        self.assertEqual(after.to_dict()['schema_version'], 2)
        self.assertEqual(Snapshot.from_dict(after.to_dict()), after)
        with SQLiteSnapshotStore(':memory:') as store:
            store.commit(store.plan(before))
            stored = store.plan(after)
            self.assertEqual(stored.update.embed_ids, (chunk_id,))
            record = dict(chunk_id=chunk_id, vector=[1., 2.], embedding_model='m',
                          pipeline_id='p', input_hash=after.chunks[0].input_hash)
            self.assertTrue(audit_plan_embeddings(stored.update, [record], dimensions=2).passed)
            record['input_hash'] = after.chunks[0].text_hash
            self.assertFalse(audit_plan_embeddings(stored.update, [record], dimensions=2).passed)
            store.commit(stored)
            self.assertEqual(store.load_documents(['d']), after)
