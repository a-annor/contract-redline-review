"""One model connection for the two reasoning tasks. No tools or paid fallback."""
from collections import deque
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from functools import lru_cache
import hashlib
import json
import math
from pathlib import Path
import re
from threading import Lock
import time
import httpx
from .config import Settings

TEMPORARY_HTTP_STATUSES = {408, 500, 502, 503, 504}
MAX_RETRY_DELAY = 60
TOKEN_WINDOW_SECONDS = 60
GEMMA_TOKENIZER_REPO = 'google/gemma-4-31B-it'
GEMMA_TOKENIZER_REVISION = 'f9f0d37ca6118564faf96f6e3b7154841d074b4b'
_input_windows = {}
_input_window_lock = Lock()


class ModelError(RuntimeError):
    def __init__(self, message, status='failed', *, retry_delay: float | None = None,
                 http_status: int | None = None, quotas: tuple[str, ...] = ()):
        super().__init__(message)
        self.status = status
        self.retry_delay = retry_delay
        self.http_status = http_status
        self.quotas = quotas
        self.request_metrics: dict = {}


def _retry_delay(headers=None, *, rate_limited=False, retry_hint=None) -> float | None:
    headers = httpx.Headers(headers or {})
    now = datetime.now(timezone.utc)
    delays = [retry_hint] if retry_hint is not None else []
    if hint := headers.get('Retry-After'):
        try:
            delays.append(float(hint))
        except ValueError:
            try:
                retry_at = parsedate_to_datetime(hint)
                if retry_at.tzinfo is None:
                    retry_at = retry_at.replace(tzinfo=timezone.utc)
                delays.append((retry_at - now).total_seconds())
            except (TypeError, ValueError, OverflowError):
                pass
    if rate_limited and (reset := headers.get('X-RateLimit-Reset')):
        try:
            delays.append(float(reset) / 1000 - now.timestamp())
        except ValueError:
            pass
    default = TOKEN_WINDOW_SECONDS if rate_limited else 1.0
    delay = max((max(0.0, value) for value in delays if math.isfinite(value)), default=default)
    # Long waits leave the review available for a later manual retry.
    return delay if delay <= MAX_RETRY_DELAY else None


def _google_quota_details(error) -> tuple[float | None, tuple[str, ...]]:
    # Keep only timing and known quota categories. Provider descriptions can contain request data.
    details = error.details if isinstance(getattr(error, 'details', None), dict) else {}
    payload = details.get('error', details)
    hints, quotas = [], set()
    for item in (payload.get('details') or []) if isinstance(payload, dict) else ():
        if not isinstance(item, dict):
            continue
        kind = item.get('@type', '').rsplit('/', 1)[-1]
        if kind == 'google.rpc.RetryInfo':
            delay = item.get('retryDelay', '')
            if isinstance(delay, str) and re.fullmatch(r'\d+(?:\.\d+)?s', delay):
                hints.append(float(delay[:-1]))
        elif kind == 'google.rpc.QuotaFailure':
            for violation in item.get('violations') or []:
                if not isinstance(violation, dict):
                    continue
                identifiers = f"{violation.get('quotaId') or ''} {violation.get('quotaMetric') or ''}"
                quota = re.sub(r'[^a-z0-9]', '', identifiers.lower())
                if 'perday' in quota or 'daily' in quota:
                    quotas.add('daily')
                elif 'spend' in quota or 'billing' in quota:
                    quotas.add('spend')
                elif 'perminute' in quota and 'token' in quota:
                    quotas.add('tokens_per_minute')
                elif 'perminute' in quota and 'request' in quota:
                    quotas.add('requests_per_minute')
    return max(hints, default=None), tuple(sorted(quotas))


def _http_failure(code: int, headers, *, retry_hint: float | None = None,
                  quotas: tuple[str, ...] = ()) -> ModelError:
    if code == 429:
        delay = None if {'daily', 'spend'}.intersection(quotas) else _retry_delay(
            headers, rate_limited=True, retry_hint=retry_hint)
        return ModelError('The review service reached a limit. Your evidence is saved, so you can retry later.',
                          'rate_limited', retry_delay=delay, http_status=code, quotas=quotas)
    if code in {400, 401, 402, 403, 404}:
        return ModelError(f'Model access or request settings require attention (HTTP {code}).',
                          'needs_configuration', http_status=code)
    delay = _retry_delay(headers, retry_hint=retry_hint) if code in TEMPORARY_HTTP_STATUSES else None
    return ModelError(f'The review service returned HTTP {code}.', retry_delay=delay, http_status=code)


def _pace_input(provider: str, key: str, model: str, tokens: int, limit: int) -> float:
    """Reserve enough local quota for this request, including attempts that later fail."""
    identity = (provider, hashlib.sha256(key.encode()).digest(), model)
    started = time.monotonic()
    while True:
        with _input_window_lock:
            now = time.monotonic()
            recent = _input_windows.setdefault(identity, deque())
            while recent and recent[0][0] <= now - TOKEN_WINDOW_SECONDS:
                recent.popleft()
            used = sum(count for _, count in recent)
            if used + tokens <= limit:
                recent.append((now, tokens))
                return round(now - started, 3)
            for sent_at, count in recent:
                used -= count
                if used + tokens <= limit:
                    delay = sent_at + TOKEN_WINDOW_SECONDS - now
                    break
        time.sleep(delay)


def _json_instructions(instructions: str, schema: dict) -> str:
    schema_text = json.dumps(schema, ensure_ascii=False, separators=(',', ':'))
    return instructions + '\nReturn one raw JSON object matching this schema, with no surrounding prose:\n' + schema_text


def warm_gemma_tokenizer(state_dir: Path):
    from huggingface_hub import hf_hub_download
    hf_hub_download(GEMMA_TOKENIZER_REPO, 'tokenizer.json', revision=GEMMA_TOKENIZER_REVISION,
                    token=False, local_dir=state_dir / 'models' / 'gemma')


@lru_cache(maxsize=2)
def _gemma_tokenizer(path: Path):
    from tokenizers import Tokenizer
    if not path.is_file():
        raise FileNotFoundError(path)
    return Tokenizer.from_file(str(path))


def count_prompt(state_dir: Path | None, model: str, system: str, content: str,
                 native_schema: dict | None) -> tuple[int, str]:
    parts = [system, content]
    if native_schema is not None:
        parts.append(json.dumps(native_schema, ensure_ascii=False, separators=(',', ':')))
    # Count every prompt component and allow for chat framing. Providers report
    # their own billed count after generation because server-side framing can vary.
    framing = 16
    if state_dir is not None and model.removeprefix('google/').startswith('gemma-4-'):
        try:
            tokenizer = _gemma_tokenizer(state_dir / 'models' / 'gemma' / 'tokenizer.json')
        except FileNotFoundError:
            pass
        else:
            return framing + sum(len(tokens.ids) for tokens in tokenizer.encode_batch(
                parts, add_special_tokens=False)), 'gemma_tokenizer'
    return framing + sum(math.ceil(len(part.encode('utf-8')) / 3) for part in parts), 'byte_estimate'


def _input_limit(value: str | None, variable: str) -> int | None:
    if not value:
        return None
    if not value.isdecimal() or int(value) < 1:
        raise ModelError(f'Set {variable} to a positive whole number.', 'needs_configuration')
    return int(value)


def _request_limits(config: dict, task: str) -> tuple[int | None, int | None]:
    budget = _input_limit(config.get('assessment_token_budget'), 'ASSESSMENT_INPUT_TOKEN_BUDGET') if task == 'assessment' else None
    same_model = task == 'assessment' or config['summary_model'] == config['model']
    per_minute = _input_limit(config.get('assessment_tokens_per_minute'), 'ASSESSMENT_INPUT_TOKENS_PER_MINUTE') if same_model else None
    allowance = min((limit for limit in (budget, per_minute) if limit is not None), default=None)
    return allowance, per_minute


def assessment_allowance(settings: Settings) -> int | None:
    allowance, _ = _request_limits(settings.model_config(), 'assessment')
    return allowance


def _format_request(state_dir: Path | None, model: str, instructions: str, payload: dict, schema: dict):
    content = json.dumps(payload, ensure_ascii=False, separators=(',', ':'))
    is_gemma = model.removeprefix('google/').startswith('gemma-4-')
    system = _json_instructions(instructions, schema) if is_gemma else instructions
    tokens, method = count_prompt(state_dir, model, system, content, None if is_gemma else schema)
    return system, content, {'preflight_input_tokens': tokens, 'preflight_count_method': method}


def assessment_input_tokens(settings: Settings, *, instructions: str, payload: dict, schema: dict) -> int:
    model = settings.model_config()['model']
    _, _, metrics = _format_request(settings.state_dir, model, instructions, payload, schema)
    return metrics['preflight_input_tokens']


def generate(settings: Settings, *, instructions: str, payload: dict, schema: dict, task: str):
    config = settings.model_config()
    model = config['summary_model'] if task == 'summary' else config['model']
    if not config['key']:
        variable = 'OPENROUTER_API_KEY' if config['provider'] == 'openrouter' else 'GEMINI_API_KEY'
        raise ModelError(f'Add {variable} to the local .env file, then retry.', 'needs_configuration')
    if config['provider'] not in {'google', 'openrouter'}:
        raise ModelError('Unknown model provider. Configure openrouter or google.', 'needs_configuration')
    if config['provider'] == 'openrouter' and not model.endswith(':free'):
        raise ModelError('This prototype requires an explicitly free OpenRouter endpoint. Choose a :free model.', 'needs_configuration')
    effort = config['assessment_effort'] if task == 'assessment' else config['summary_effort']
    output_limit = 16000 if task == 'assessment' else 1600
    google_gemma = config['provider'] == 'google' and model.startswith('gemma-4-')
    router_gemma = config['provider'] == 'openrouter' and model.startswith('google/gemma-4-')
    system, content, request_metrics = _format_request(settings.state_dir, model, instructions, payload, schema)
    prompt_tokens = request_metrics['preflight_input_tokens']
    allowance, per_minute = _request_limits(config, task)
    if allowance is not None and prompt_tokens > allowance:
        error = ModelError(f'This review needs about {prompt_tokens:,} input tokens. The configured allowance is '
                           f'{allowance:,}. Ask your Verity administrator to check the model limit.',
                           'needs_configuration')
        error.request_metrics = request_metrics
        raise error
    if per_minute is not None:
        wait = _pace_input(config['provider'], config['key'], model, prompt_tokens, per_minute)
        request_metrics['preflight_wait_seconds'] = wait
    start = time.monotonic()
    try:
        if config['provider'] == 'openrouter':
            response_format = {'type': 'json_schema', 'json_schema': {'name': task, 'strict': False, 'schema': schema}}
            routing = {'allow_fallbacks': False, 'max_price': {'prompt': 0, 'completion': 0}}
            if router_gemma:
                # The free Gemma routes support JSON mode. The task validates the schema locally.
                response_format = {'type': 'json_object'}
                routing['require_parameters'] = True
            response = httpx.post('https://openrouter.ai/api/v1/chat/completions',
                headers={'Authorization': f"Bearer {config['key']}", 'Content-Type': 'application/json'},
                json={'model': model, 'messages': [
                    {'role': 'system', 'content': system},
                    {'role': 'user', 'content': content}],
                    'response_format': response_format,
                    'reasoning': {'effort': effort, 'exclude': True},
                    'max_tokens': output_limit,
                    'provider': routing},
                timeout=240)
            if response.status_code >= 400:
                raise _http_failure(response.status_code, response.headers)
            body = response.json()
            text = body['choices'][0]['message'].get('content')
            usage = body.get('usage', {})
            actual_model = body.get('model', model)
        else:
            from google import genai
            client = genai.Client(enterprise=False, api_key=config['key'],
                                  http_options={'timeout': 240000, 'retry_options': {'attempts': 1}})
            if google_gemma:
                # Hosted Gemma accepts only high (thinking on) or minimal (off).
                effort = 'high' if effort == 'high' else 'minimal'
                response = client.models.generate_content(
                    model=model, contents=content,
                    config={'system_instruction': system,
                            'thinking_config': {'thinking_level': effort}, 'max_output_tokens': output_limit},
                )
                text = response.text
                usage_object = response.usage_metadata
                actual_model = response.model_version or model
            else:
                response = client.interactions.create(model=model, system_instruction=system,
                    input=content, generation_config={'thinking_level': effort, 'max_output_tokens': output_limit},
                    response_format={'type': 'text', 'mime_type': 'application/json', 'schema': schema})
                text = response.output_text
                usage_object = getattr(response, 'usage', None)
                actual_model = model
            usage = usage_object.model_dump(mode='json') if hasattr(usage_object, 'model_dump') else {}
        if not text or not text.strip():
            raise ModelError('The model returned no final answer.', 'review_required')
        if google_gemma:
            # Tolerate a single Markdown fence around the entire JSON object.
            fenced = re.fullmatch(r'```(?:json)?[ \t]*\r?\n(.*?)\r?\n```', text.strip(), re.DOTALL | re.IGNORECASE)
            if fenced:
                text = fenced[1]
        result = json.loads(text)
    except Exception as exc:
        code = getattr(exc, 'code', None)
        headers = getattr(getattr(exc, 'response', None), 'headers', None)
        if isinstance(exc, ModelError):
            exc.request_metrics = request_metrics
            raise
        if isinstance(exc, json.JSONDecodeError):
            error = ModelError('The model returned malformed JSON.', 'review_required')
        elif isinstance(exc, (httpx.TimeoutException, httpx.NetworkError, httpx.RemoteProtocolError)):
            error = ModelError('The model service could not be reached. Check connectivity and retry.', retry_delay=1.0)
        elif isinstance(code, int) and code >= 400:
            hint, quotas = _google_quota_details(exc)
            error = _http_failure(code, headers, retry_hint=hint, quotas=quotas)
        else:
            # Do not persist provider exception bodies: some clients include request details.
            error = ModelError(f'Model connection failed ({type(exc).__name__}). Check provider configuration.')
        error.request_metrics = request_metrics
        raise error from None
    return result, {'task': task, 'provider': config['provider'], 'model': actual_model, 'reasoning_effort': effort,
                    **request_metrics,
                    'duration_seconds': round(time.monotonic() - start, 3), 'usage': usage}
