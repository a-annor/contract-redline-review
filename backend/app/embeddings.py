"""Local BGE embeddings with a content-addressed SQLite cache."""
from collections import defaultdict
from contextlib import closing
from functools import lru_cache
import hashlib
from pathlib import Path
import sqlite3

import numpy as np

MODEL = 'BAAI/bge-small-en-v1.5'
REVISION = '5c38ec7c405ec4b44b94cc5a9bb96e735b38267a'
QUERY_PREFIX = 'Represent this sentence for searching relevant passages: '


def model_cache(state_dir: Path) -> Path:
    return state_dir / 'models' / 'huggingface' / 'hub'


def warm_embeddings(state_dir: Path):
    from huggingface_hub import snapshot_download
    snapshot_download(MODEL, revision=REVISION, token=False, cache_dir=model_cache(state_dir),
                      allow_patterns=['config.json', 'model.safetensors', 'tokenizer.json',
                                      'tokenizer_config.json', 'special_tokens_map.json', 'vocab.txt'])


@lru_cache(maxsize=2)
def _encoder(cache: Path):
    from huggingface_hub import try_to_load_from_cache
    if not isinstance(try_to_load_from_cache(MODEL, 'model.safetensors', cache_dir=cache, revision=REVISION), str):
        raise OSError('The local embedding model is not installed.')
    from transformers import AutoModel, AutoTokenizer
    options = {'cache_dir': cache, 'revision': REVISION, 'local_files_only': True, 'token': False}
    tokenizer = AutoTokenizer.from_pretrained(MODEL, **options)
    model = AutoModel.from_pretrained(MODEL, use_safetensors=True, **options).eval()
    return tokenizer, model


def _encode(texts, tokenizer, model):
    import torch
    vectors = []
    with torch.inference_mode():
        for offset in range(0, len(texts), 16):
            batch = tokenizer(texts[offset:offset + 16], padding=True, truncation=True,
                              max_length=512, return_tensors='pt')
            # BGE's model card specifies the normalized first-token vector.
            hidden = model(**batch).last_hidden_state[:, 0]
            vectors.extend(torch.nn.functional.normalize(hidden, dim=1).numpy())
    return np.asarray(vectors, dtype=np.float32)


def similarity_scores(queries: list[str], passages: dict[str, str], state_dir: Path) -> list[dict[str, float]] | None:
    """Return cosine scores by original evidence ID, or None until weights are installed."""
    if not passages or not queries:
        return None
    try:
        tokenizer, model = _encoder(model_cache(state_dir))
    except OSError:
        return None
    texts = {}
    windows = defaultdict(list)
    for evidence_id, text in passages.items():
        words = text.split()
        for start in range(0, len(words), 200):
            window = ' '.join(words[start:start + 240])
            key = hashlib.sha256(window.encode()).hexdigest()
            texts[key] = window
            windows[evidence_id].append(key)

    cache = state_dir / 'extraction-cache'
    cache.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(cache / f'bge-small-en-v1.5-{REVISION[:8]}.sqlite3')) as db:
        db.execute('CREATE TABLE IF NOT EXISTS vectors (key TEXT PRIMARY KEY, vector BLOB NOT NULL)')
        stored = {}
        for key in texts:
            row = db.execute('SELECT vector FROM vectors WHERE key = ?', (key,)).fetchone()
            if row:
                stored[key] = np.frombuffer(row[0], dtype=np.float32)
        missing = [key for key in texts if key not in stored]
        if missing:
            stored.update(zip(missing, _encode([texts[key] for key in missing], tokenizer, model)))
            with db:
                db.executemany('INSERT OR IGNORE INTO vectors VALUES (?, ?)',
                               ((key, stored[key].tobytes()) for key in missing))

    ordered_keys = list(texts)
    key_index = {key: index for index, key in enumerate(ordered_keys)}
    queries_encoded = _encode([QUERY_PREFIX + query for query in queries], tokenizer, model)
    similarity = queries_encoded @ np.stack([stored[key] for key in ordered_keys]).T
    return [{eid: float(max(row[key_index[key]] for key in keys)) for eid, keys in windows.items()}
            for row in similarity]
