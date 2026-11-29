"""Local configuration. Secret values never enter run records or browser responses."""
from dataclasses import dataclass
from pathlib import Path
import os
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]

@dataclass
class Settings:
    root: Path = ROOT
    input_root: Path | None = None
    state_dir: Path | None = None
    baseline_path: Path | None = None
    playbook_path: Path | None = None
    current_date: str = '2026-11-04'

    def __post_init__(self):
        self.root = Path(self.root).resolve()
        self.input_root = Path(self.input_root or self.root).resolve()
        self.state_dir = Path(self.state_dir or self.root / 'var').resolve()
        self.baseline_path = Path(self.baseline_path or self.root / 'msa_standard.md').resolve()
        self.playbook_path = Path(self.playbook_path or self.root / 'playbook.md').resolve()
        self.state_dir.mkdir(parents=True, exist_ok=True)
        load_dotenv(self.root / '.env', override=False)
        self.current_date = os.environ.get('CURRENT_DATE', self.current_date)

    def model_config(self) -> dict:
        # Reload the local file so adding a key does not require a server restart.
        load_dotenv(self.root / '.env', override=True)
        provider = os.environ.get('MODEL_PROVIDER', 'openrouter')
        default_model = 'openai/gpt-oss-120b:free' if provider == 'openrouter' else 'gemini-4-hydrogen'
        return {
            'provider': provider,
            'key': os.environ.get('OPENROUTER_API_KEY' if provider == 'openrouter' else 'GEMINI_API_KEY', ''),
            'model': os.environ.get('LLM_MODEL', default_model),
            'assessment_effort': os.environ.get('ASSESSMENT_REASONING', 'high'),
            'summary_effort': os.environ.get('SUMMARY_REASONING', 'low'),
        }
