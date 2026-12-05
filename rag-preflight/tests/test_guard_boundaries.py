from contextlib import redirect_stderr, redirect_stdout
import io
import itertools
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import math
import unittest

from rag_preflight import AcceptancePolicy, UnsafePlanError, audit_ingestion, plan_update
from rag_preflight.cli import workflow_main
from test_ingestion import chunk, doc, receipt
from test_reingestion import snapshot


def corpus(active, retired=0, untouched=0):
    sizes = {'active': active, 'retired': retired, 'untouched': untouched}
    names = [name for name, count in sizes.items() if count]
    return snapshot(
        [chunk(f'chunk-{index}', document=name)
         for name in names for index in range(sizes[name])],
        [doc(name, pages=(1,)) for name in names],
        [receipt(name, pages=(1,)) for name in names],
    )


class GuardBoundaryTests(unittest.TestCase):
    def test_coverage_policy_promotes_only_unknown_inventory(self):
        documents = [doc(pages=None)]
        receipts = [receipt(pages=(1,))]
        chunks = [chunk()]
        default = audit_ingestion(documents, receipts, chunks)
        strict = audit_ingestion(documents, receipts, chunks,
                                 policy=AcceptancePolicy(require_coverage=True))
        self.assertTrue(default.passed)
        self.assertFalse(strict.passed)
        self.assertTrue(any(f.code == 'completeness_unverified' and f.severity == 'error'
                            for f in strict.findings))
        self.assertTrue(audit_ingestion([doc(pages=(1,))], receipts, chunks,
                                       policy=AcceptancePolicy(require_coverage=True)).passed)

    def test_cli_headroom_and_structured_guard_error(self):
        with TemporaryDirectory() as tmp:
            before = Path(tmp) / 'before.json'
            after = Path(tmp) / 'after.json'
            corpus(5).save(before)
            corpus(4).save(after)
            args = ['plan', str(before), str(after)]
            stdout, stderr = io.StringIO(), io.StringIO()
            with redirect_stdout(stdout), redirect_stderr(stderr):
                status = workflow_main(args + ['--headroom', '--max-corpus-delete-fraction', '.2'])
            self.assertEqual(status, 0)
            policy = json.loads(stdout.getvalue())['deletion_policy']
            self.assertEqual(policy['worst_document']['document_id'], 'active')
            self.assertEqual(policy['corpus_observed_fraction'], .2)
            self.assertIn('20.0%', stderr.getvalue())

            stderr = io.StringIO()
            with redirect_stderr(stderr):
                status = workflow_main(args + ['--error-json', '--max-delete-fraction', '.1'])
            self.assertEqual(status, 2)
            error = json.loads(stderr.getvalue())
            self.assertEqual(error['code'], 'per_document_deletion')
            self.assertEqual(error['metrics'],
                             dict(document_id='active', removed_chunks=1, committed_chunks=5,
                                  observed=.2, limit=.1))
    def test_fraction_boundaries_and_retirement_across_generated_sizes(self):
        for size, retired, untouched in itertools.product(range(2, 8), (1, 4), (0, 3)):
            previous = corpus(size, retired, untouched)
            for removed in range(1, size):
                with self.subTest(size=size, removed=removed, retired=retired, untouched=untouched):
                    candidate = corpus(size - removed)
                    document_limit = removed / size
                    corpus_limit = removed / (size + untouched)
                    plan = plan_update(previous, candidate, retire_documents=['retired'],
                                       max_delete_fraction=document_limit,
                                       max_corpus_delete_fraction=corpus_limit)
                    self.assertEqual(len(plan.removed), removed + retired)
                    for per_doc, total in (
                        (math.nextafter(document_limit, 0), corpus_limit),
                        (document_limit, math.nextafter(corpus_limit, 0)),
                        (document_limit / 2, corpus_limit / 2),
                    ):
                        with self.assertRaises(UnsafePlanError):
                            plan_update(previous, candidate, retire_documents=['retired'],
                                        max_delete_fraction=per_doc,
                                        max_corpus_delete_fraction=total)
