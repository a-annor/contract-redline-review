"""Run the same evidence and review skills on an external matter manifest."""
import argparse
import json
from datetime import date
from pathlib import Path

from .config import Settings
from .models import MatterInput
from .pipeline import process_run
from .skills.document_intelligence import extract_matter
from .store import Store
from .workflow import detail


def main() -> None:
    parser = argparse.ArgumentParser(description='Extract or review an MSA matter')
    parser.add_argument('command', choices=['extract', 'review'])
    parser.add_argument('--manifest', type=Path, required=True)
    parser.add_argument('--input-root', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--matter-id', help='Select one record from an array manifest')
    parser.add_argument('--title', default='Imported matter review')
    parser.add_argument('--current-date')
    parser.add_argument('--baseline', type=Path)
    parser.add_argument('--playbook', type=Path)
    parser.add_argument('--state-dir', type=Path)
    args = parser.parse_args()

    manifest = json.loads(args.manifest.read_text())
    if isinstance(manifest, list):
        matches = (
            [matter for matter in manifest if matter.get('matter_id') == args.matter_id]
            if args.matter_id else manifest
        )
        if len(matches) != 1:
            parser.error('Select one matter with --matter-id when using an array manifest.')
        manifest = matches[0]

    matter = MatterInput.model_validate(manifest)
    if 'metadata_source' not in manifest:
        matter.metadata_source = f'{args.manifest.name}: {matter.matter_id}'
    settings = Settings(
        input_root=args.input_root,
        state_dir=args.state_dir,
        baseline_path=args.baseline,
        playbook_path=args.playbook,
    )
    if args.current_date:
        date.fromisoformat(args.current_date)
        settings.current_date = args.current_date

    if args.command == 'extract':
        result = extract_matter(
            matter,
            settings.input_root,
            settings.state_dir / 'extraction-cache',
        ).model_dump(mode='json')
    else:
        store = Store(settings.state_dir / 'reviews.sqlite3')
        run = store.create_run(
            args.title,
            matter.model_dump(mode='json'),
            current_date=settings.current_date,
        )
        process_run(settings, store, run['id'])
        result = detail(store.get(run['id']), store)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2))
    print(f'Wrote {args.command} result to {args.output}')
    if args.command == 'review' and result['status'] != 'ready':
        print(result['error'])
        raise SystemExit(1)


if __name__ == '__main__':
    main()
