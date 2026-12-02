"""Model selection, request limits and response handling for both generative tasks."""
from copy import deepcopy
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from functools import lru_cache
import json
import math
import time
import httpx
import tiktoken

from .config import Settings

TEMPORARY_HTTP_STATUSES = {408, 409, 500, 502, 503, 504}
MAX_RETRY_DELAY = 60
DEFAULT_RATE_LIMIT_DELAY = 60
RESPONSES_URL = 'https://api.openai.com/v1/responses'


class ModelError(RuntimeError):
    def __init__(self, message, status='failed', *, retry_delay: float | None = None,
                 http_status: int | None = None, quotas: tuple[str, ...] = ()):
        super().__init__(message)
        self.status = status
        self.retry_delay = retry_delay
        self.http_status = http_status
        self.quotas = quotas
        self.request_metrics: dict = {}


def _retry_delay(headers=None, *, default=1.0) -> float | None:
    headers = httpx.Headers(headers or {})
    now = datetime.now(timezone.utc)
    delays = []
    if milliseconds := headers.get("retry-after-ms"):
        try:
            delays.append(float(milliseconds) / 1000)
        except ValueError:
            pass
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
    delay = max((max(0.0, value) for value in delays if math.isfinite(value)), default=default)
    # Long waits leave the review available for a later manual retry.
    return delay if delay <= MAX_RETRY_DELAY else None


def _http_failure(code: int, headers, *, quotas: tuple[str, ...] = ()) -> ModelError:
    if code == 429:
        delay = None if {'daily', 'spend'}.intersection(quotas) else _retry_delay(
            headers, default=DEFAULT_RATE_LIMIT_DELAY)
        return ModelError('The review service reached a limit. Your evidence is saved, so you can retry later.',
                          'rate_limited', retry_delay=delay, http_status=code, quotas=quotas)
    if code in {400, 401, 402, 403, 404}:
        return ModelError(f'Model access or request settings require attention (HTTP {code}).',
                          'needs_configuration', http_status=code)
    # For an overload without a provider wait, the pipeline applies its own backoff.
    delay = (_retry_delay(headers, default=0.0 if code == 503 else 1.0)
             if code in TEMPORARY_HTTP_STATUSES else None)
    return ModelError(f'The review service returned HTTP {code}.', retry_delay=delay, http_status=code)


@lru_cache(maxsize=1)
def prompt_tokenizer():
    return tiktoken.get_encoding('o200k_base')


def count_prompt(system: str, content: str) -> int:
    # Local budgeting estimate includes schema and framing. API usage is authoritative.
    tokenizer = prompt_tokenizer()
    return 32 + sum(len(tokenizer.encode(text, disallowed_special=())) for text in (system, content))


def strict_schema(schema: dict) -> dict:
    """Close objects and require every property for Responses structured output."""
    result = deepcopy(schema)

    def close(node):
        if isinstance(node, dict):
            node.pop('default', None)
            if node.get('type') == 'object':
                node['additionalProperties'] = False
                node['required'] = list(node.get('properties', {}))
            for value in node.values():
                close(value)
        elif isinstance(node, list):
            for value in node:
                close(value)

    close(result)
    return result


def _input_limit(value: str | None, variable: str) -> int | None:
    if not value:
        return None
    if not value.isdecimal() or int(value) < 1:
        raise ModelError(f'Set {variable} to a positive whole number.', 'needs_configuration')
    return int(value)


def assessment_allowance(settings: Settings) -> int | None:
    return _input_limit(settings.model_config().get('assessment_token_budget'), 'ASSESSMENT_INPUT_TOKEN_BUDGET')


def _format_request(instructions: str, payload: dict, schema: dict) -> tuple[str, str]:
    content = json.dumps(payload, ensure_ascii=False, separators=(',', ':'))
    # Count the response schema as part of the complete request when planning batches.
    system = instructions + '\n' + json.dumps(strict_schema(schema), ensure_ascii=False, separators=(',', ':'))
    return system, content


def assessment_input_tokens(settings: Settings, *, instructions: str, payload: dict, schema: dict) -> int:
    system, content = _format_request(instructions, payload, schema)
    return count_prompt(system, content)


def _json_response(text):
    if not text or not text.strip():
        raise ModelError('The model returned no final answer.', 'review_required')
    try:
        return json.loads(text, object_pairs_hook=_unique_object)
    except json.JSONDecodeError:
        raise ModelError('The model returned malformed JSON. Return one complete JSON object.',
                         'review_required') from None


def _unique_object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ModelError('The model repeated a JSON field. Return each field exactly once.', 'review_required')
    return result


def generate(settings: Settings, *, instructions: str, payload: dict, schema: dict, task: str):
    config = settings.model_config()
    if not config['key']:
        raise ModelError('Add OPENAI_API_KEY to the local .env file, then retry.', 'needs_configuration')
    model = config['summary_model'] if task == 'summary' else config['model']
    effort = config['summary_effort'] if task == 'summary' else config['assessment_effort']
    system, content = _format_request(instructions, payload, schema)
    prompt_tokens = count_prompt(system, content)
    metrics = {'preflight_input_tokens': prompt_tokens, 'preflight_count_method': 'tiktoken_estimate'}
    allowance = assessment_allowance(settings) if task == 'assessment' else None
    if allowance is not None and prompt_tokens > allowance:
        error = ModelError(f'This review needs about {prompt_tokens:,} input tokens. The configured allowance is '
                           f'{allowance:,}. Ask your Verity administrator to check the model limit.',
                           'needs_configuration')
        error.request_metrics = metrics
        raise error
    request = {
        'model': model, 'instructions': instructions, 'input': content,
        'reasoning': {'effort': effort}, 'store': False,
        'max_output_tokens': 16000 if task == 'assessment' else 8000,
        'text': {'format': {'type': 'json_schema', 'name': 'redline_' + task,
                            'strict': True, 'schema': strict_schema(schema)}},
    }
    started = time.monotonic()
    try:
        # The pipeline owns retries. httpx sends one request per attempt.
        with httpx.Client(timeout=240.0) as client:
            response = client.post(RESPONSES_URL, headers={
                'Authorization': 'Bearer ' + config['key'],
            }, json=request)
        if response.is_error:
            quotas = ()
            if response.status_code == 429:
                try:
                    code = response.json().get('error', {}).get('code')
                except (ValueError, AttributeError):
                    code = None
                if code in {'insufficient_quota', 'billing_hard_limit_reached'}:
                    quotas = ('spend',)
            raise _http_failure(response.status_code, response.headers, quotas=quotas)
        data = response.json()
        if not isinstance(data, dict):
            raise ModelError('The model service returned an unreadable response.', 'review_required')
        metrics['usage'] = data.get('usage') or {}
        if data.get('status') != 'completed':
            raise ModelError('The model stopped before completing its response. Retry or review the sources.',
                             'review_required')
        parts = [part for item in data.get('output', []) if item.get('type') == 'message'
                 for part in item.get('content', [])]
        if any(part.get('type') == 'refusal' for part in parts):
            raise ModelError('The model could not assess this request. Review the sources.', 'review_required')
        text = ''.join(part.get('text', '') for part in parts if part.get('type') == 'output_text')
        result = _json_response(text)
        if not isinstance(result, dict):
            raise ModelError('The model returned an invalid review structure.', 'review_required')
    except (ModelError, httpx.RequestError, ValueError) as exc:
        if isinstance(exc, ModelError):
            error = exc
        elif isinstance(exc, httpx.RequestError):
            error = ModelError('The model service could not be reached. Check connectivity and retry.', retry_delay=1.0)
        else:
            error = ModelError('The model service returned an unreadable response.', 'review_required')
        error.request_metrics = metrics
        raise error from None
    return result, {
        'task': task, 'provider': 'openai', 'model': data.get('model') or model,
        'reasoning_effort': effort, **metrics,
        'duration_seconds': round(time.monotonic() - started, 3), 'usage': data.get('usage') or {},
    }
