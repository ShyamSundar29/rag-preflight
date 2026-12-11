import hashlib
import json
import sqlite3
from contextlib import closing
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory
import unittest

from rag_preflight import Snapshot, SQLiteSnapshotStore


class ReleaseCompatibilityTests(unittest.TestCase):
    def test_published_010_snapshot_and_ledger_agree(self):
        root = Path(__file__).parent / 'fixtures' / 'pypi-0.1.0'
        # Preserve artifacts emitted by the published wheel, even if a new writer uses the same schema.
        self.assertEqual(hashlib.sha256((root / 'snapshot.json').read_bytes()).hexdigest(),
                         'e852a25bc2400a35528721da373c7f45af4fc9a6025ca1950e6396ab48041054')
        self.assertEqual(hashlib.sha256((root / 'ledger.db').read_bytes()).hexdigest(),
                         '5da14ad51e96d5b46bd2c3482755e4f0e7487a569db5b5621fb331cd97d2a328')
        self.assertEqual(json.loads((root / 'snapshot.json').read_text())['schema_version'], 1)
        snapshot = Snapshot.load(root / 'snapshot.json')
        self.assertEqual(snapshot.namespace, 'release-fixture')
        self.assertEqual(snapshot.pipeline_id, 'fixture-v1')
        self.assertEqual({chunk.chunk_id for chunk in snapshot.chunks}, {
            '1e758a7c15bf71aed66f6279065dc31af13fefb3256ee8445fccd5c6bdc489c1',
            'e8d06f881302f44555b61a2175d00ce7e78dff3a578a569a60228f8b058234e4',
        })
        with TemporaryDirectory() as tmp:
            ledger_path = Path(tmp) / 'ledger.db'
            copyfile(root / 'ledger.db', ledger_path)
            with closing(sqlite3.connect(ledger_path)) as database:
                self.assertEqual(database.execute('PRAGMA user_version').fetchone()[0], 2)
            with SQLiteSnapshotStore(ledger_path) as ledger:
                self.assertTrue(ledger.verify().passed)
                self.assertEqual(ledger.document_ids(), ('manual',))
                self.assertEqual(ledger.load_documents(['manual']), snapshot)

    def test_published_010_deletion_history_and_final_ids(self):
        source = Path(__file__).parent / 'fixtures' / 'pypi-0.1.0' / 'history.db'
        self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(),
                         'ad8694a722b6edb9654a2b5c0fd1899cf4f3b053c0c6075f9398202c822aa3d8')
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'history.db'
            copyfile(source, path)
            with closing(sqlite3.connect(path)) as database:
                self.assertEqual(database.execute('PRAGMA user_version').fetchone()[0], 2)
            with SQLiteSnapshotStore(path) as ledger:
                self.assertTrue(ledger.verify().passed)
                self.assertEqual(len(ledger.commit_history()), 4)
                summary = ledger.deletion_summary(last_commits=10)
                expected = dict(baseline_basis='after_initial_population', window_adjusted=True,
                                history_complete=True, initial_commits_excluded=1,
                                commits_considered=3, start_chunks=11, end_chunks=6,
                                chunks_removed=5, ordinary_removed_chunks=1,
                                allowance_removed_chunks=2, retirement_removed_chunks=2)
                self.assertEqual({key: summary[key] for key in expected}, expected)
                # These literal IDs protect existing ledgers from identity changes.
                self.assertEqual(sorted(ledger.chunk_ids()), [
                    '4462f971b7b0c407acf066ca316bbdea9ef3ff5a66c5db94ab7e2ff823dffbfc',
                    '5a7cefec894ff99a168a0c22d3577e6fa19a0afedd051770447cab478c4f7b6e',
                    '79a3ece2144e0fa6eabdd6293aa17e2bd558e2268628dad74ce403cb9a2f7ba0',
                    'c52464da52eaade7233f8dcdd6e2737828faf0ad9f5bfc536a340a01b63b36bd',
                    'ddbc0842f0c3e5404506b866d380c658fcd75d8c6a670cae72b3bde3161e899f',
                    'f40114b9f6d2b5e714598fbf19b12f485b3d3e40d725f6792fdea7cf49213e34',
                ])
