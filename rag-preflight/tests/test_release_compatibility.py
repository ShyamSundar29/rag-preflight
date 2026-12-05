import hashlib
import json
import sqlite3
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
            with sqlite3.connect(ledger_path) as database:
                self.assertEqual(database.execute('PRAGMA user_version').fetchone()[0], 2)
            with SQLiteSnapshotStore(ledger_path) as ledger:
                self.assertTrue(ledger.verify().passed)
                self.assertEqual(ledger.document_ids(), ('manual',))
                self.assertEqual(ledger.load_documents(['manual']), snapshot)
