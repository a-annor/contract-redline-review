"""Local configuration. Secret values never enter run records or browser responses."""
from dataclasses import dataclass
from pathlib import Path
import os
from dotenv import dotenv_values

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
        self.current_date = os.environ.get('CURRENT_DATE', self._file_settings().get('CURRENT_DATE', self.current_date))

    def _file_settings(self) -> dict[str, str]:
        return {name: value for name, value in dotenv_values(self.root / '.env').items() if value is not None}

    def model_config(self) -> dict:
        # Read the file on each call so deleting a setting also takes effect without a restart.
        values = {**os.environ, **self._file_settings()}
        return {
            'provider': 'openai',
            'key': values.get('OPENAI_API_KEY', ''),
            'model': values.get('LLM_MODEL') or 'gpt-6.2-sol',
            'summary_model': values.get('SUMMARY_MODEL') or 'gpt-6.1-terra',
            'assessment_effort': values.get('ASSESSMENT_REASONING') or 'medium',
            'summary_effort': values.get('SUMMARY_REASONING') or 'medium',
            'assessment_token_budget': values.get('ASSESSMENT_INPUT_TOKEN_BUDGET', '').strip() or '100000',
        }
