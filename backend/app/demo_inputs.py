"""Load the supplied packs with explicit input-bucket labels, never legal answers."""
import json
from pathlib import Path
from .models import MatterInput


def load_demo_matters(root: Path) -> list[MatterInput]:
    records = json.loads((root / 'matters.json').read_text())
    labels_path = root / 'data/input-buckets.json'
    labels = json.loads(labels_path.read_text()) if labels_path.exists() else {}
    for matter in records:
        matter.setdefault('metadata_source', f"matters.json: {matter['matter_id']}")
        for document in matter.get('documents', []):
            document.setdefault('bucket', labels.get(document['document_id'], 'other'))
    return [MatterInput.model_validate(matter) for matter in records]
