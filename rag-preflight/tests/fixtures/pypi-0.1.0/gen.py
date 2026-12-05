"""Generate compatibility artifacts with the verified PyPI 0.1.0 wheel."""
import argparse
from importlib.metadata import version
from pathlib import Path

from rag_preflight import DocumentSpec, ExtractionReceipt, SQLiteSnapshotStore, build_snapshot


def snapshot(*documents):
    specs, receipts, chunks = [], [], []
    for name, pages in documents:
        units = tuple(page for page, _ in pages)
        specs.append(DocumentSpec(name, 'v1', units))
        receipts.append(ExtractionReceipt(name, 'v1', units, completed=True))
        for page, content in pages:
            chunks.append({'chunk_key': f'p{page}', 'text': content, 'metadata': {
                'source': f'{name}.pdf', 'document_id': name, 'source_version': 'v1',
                'pages': [page]}})
    return build_snapshot(specs, receipts, chunks, namespace='release-fixture',
                          pipeline_id='fixture-v1', embedding_model='fixture/no-provider')


def pages(count):
    return tuple((i, f'Page {i}') for i in range(1, count + 1))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path, help='New directory for the artifacts')
    args = parser.parse_args()
    if version('rag-ingestion-preflight') != '0.1.0':
        parser.error('Install the published rag-ingestion-preflight==0.1.0 wheel first')
    args.output.mkdir(parents=True, exist_ok=False)
    basic = snapshot(('manual', ((1, 'First page'), (2, 'Second page'))))
    basic.save(args.output / 'snapshot.json')
    with SQLiteSnapshotStore(args.output / 'ledger.db') as ledger:
        ledger.commit(ledger.plan(basic))
    with SQLiteSnapshotStore(args.output / 'history.db') as ledger:
        ledger.commit(ledger.plan(snapshot(('ordinary', pages(5)), ('scoped', pages(4)),
                                           ('retired', pages(2)))))
        ledger.commit(ledger.plan(snapshot(('ordinary', pages(4)))))
        ledger.commit(ledger.plan(snapshot(('scoped', pages(2))), allow_shrink={'scoped': .5}))
        ledger.commit(ledger.plan(snapshot(('ordinary', pages(4))), retire_documents=['retired']))
        print(ledger.deletion_summary(last_commits=10))
        print(sorted(ledger.chunk_ids()))


if __name__ == '__main__':
    main()
