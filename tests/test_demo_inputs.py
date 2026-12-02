"""Demo tags organise inputs; assessment does not depend on dataset identities."""
import json
from pathlib import Path
from backend.app.demo_inputs import load_demo_matters

ROOT = Path(__file__).resolve().parents[1]


def test_all_supplied_files_have_explicit_bucket_labels():
    labels = json.loads((ROOT / 'data/input-buckets.json').read_text())
    matters = load_demo_matters(ROOT)
    documents = [document for matter in matters for document in matter.documents]
    assert len(matters) == 8 and len(documents) == 20
    assert {document.document_id for document in documents} == set(labels)
    assert all(document.bucket is not None for document in documents)
    assert all(document.bucket == 'redlines' for document in documents if document.type == 'docx')


def test_loader_preserves_explicit_purpose_and_leaves_unknown_files_in_other(tmp_path):
    (tmp_path / 'matters.json').write_text(json.dumps([{
        'matter_id': 'NEW', 'merchant': {'legal_name': 'New merchant'}, 'deal': {},
        'documents': [
            {'document_id': 'fresh', 'filename': 'renamed.docx', 'type': 'docx', 'bucket': 'supporting'},
            {'document_id': 'unlabelled', 'filename': 'random.pdf', 'type': 'pdf'},
        ],
    }]))
    docs = load_demo_matters(tmp_path)[0].documents
    assert [document.bucket for document in docs] == ['supporting', 'other']
