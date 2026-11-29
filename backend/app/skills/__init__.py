"""Reusable review skills; the pipeline owns run state and human controls."""
from pathlib import Path


def load_instructions(name: str) -> str:
    """Read the selected skill body without sending discovery metadata to the model."""
    text = (Path(__file__).parent / name / 'SKILL.md').read_text()
    if not text.startswith('---\n'):
        raise ValueError(f'Skill {name} is missing frontmatter.')
    _, separator, body = text[4:].partition('\n---\n')
    if not separator or not body.strip():
        raise ValueError(f'Skill {name} needs frontmatter and instructions.')
    return body.strip()
