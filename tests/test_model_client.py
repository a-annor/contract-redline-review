"""Provider failure behaviour without sending any prompts or secrets over the network."""
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
import json
from types import SimpleNamespace

import httpx
import pytest
from google import genai
from tokenizers import Tokenizer
from tokenizers.models import WordLevel
from tokenizers.pre_tokenizers import Whitespace
from backend.app import model_client
from backend.app.config import Settings
from backend.app.model_client import generate, ModelError

class Config:
    root = None

    def __init__(self, **overrides):
        self.values={'provider':'google','key':'local-test-key','model':'gemma-4-31b-it',
                     'assessment_effort':'high','summary_effort':'low',**overrides}
        self.values.setdefault('summary_model', self.values['model'])
    def model_config(self): return self.values


@pytest.fixture(autouse=True)
def local_tokenizer(tmp_path, monkeypatch):
    # Use the production tokenizer library with a small offline fixture.
    path = tmp_path / model_client.GEMMA_TOKENIZER_PATH
    path.parent.mkdir(parents=True)
    tokenizer = Tokenizer(WordLevel({'[UNK]': 0}, unk_token='[UNK]'))
    tokenizer.pre_tokenizer = Whitespace()
    tokenizer.save(str(path))
    monkeypatch.setattr(Config, 'root', tmp_path)
    return path


def stub_gemma(monkeypatch, generate_content):
    monkeypatch.setattr(genai, 'Client', lambda **kwargs: SimpleNamespace(
        models=SimpleNamespace(generate_content=generate_content),
    ))


def google_error(status, headers=None):
    return genai.errors.APIError(status, {'error': {'message': 'Private request details.'}},
                                 response=httpx.Response(status, headers=headers))


def test_google_gemini_uses_native_schema(monkeypatch):
    observed = {}
    def create(**kwargs):
        observed.update(kwargs)
        return SimpleNamespace(output_text='{"text":"Fixture"}')

    monkeypatch.setattr(genai, 'Client', lambda **kwargs: SimpleNamespace(
        interactions=SimpleNamespace(create=create),
    ))
    schema = {'type': 'object', 'properties': {'text': {'type': 'string'}}, 'required': ['text']}
    model = 'gemini-test'
    body, trace = generate(Config(model=model), instructions='Summarise.', payload={'source': 'synthetic'},
                           schema=schema, task='summary')
    assert body == {'text': 'Fixture'}
    assert observed['response_format'] == {'type': 'text', 'mime_type': 'application/json', 'schema': schema}
    assert observed['system_instruction'] == 'Summarise.'
    assert observed['generation_config'] == {'thinking_level': 'low', 'max_output_tokens': 1600}
    assert 'tools' not in observed
    assert trace['model'] == model
    assert 'preflight_input_tokens' not in trace
    assert 'key' not in trace


def test_preflight_budget_includes_schema_and_stops_before_provider(monkeypatch):
    config = Config(assessment_token_budget='120')
    schema = {'type': 'object', 'description': 'Long schema instruction. ' * 40}
    monkeypatch.setattr(genai, 'Client', lambda **kwargs: pytest.fail('must stop before network'))
    with pytest.raises(ModelError, match='configured allowance is 120') as caught:
        generate(config, instructions='Review.', payload={'source': 'Short passage.'},
                 schema=schema, task='assessment')
    assert caught.value.status == 'needs_configuration'
    assert caught.value.retry_delay is None


def test_missing_gemma_tokenizer_reports_setup_before_network(monkeypatch, local_tokenizer):
    local_tokenizer.unlink()
    monkeypatch.setattr(genai, 'Client', lambda **kwargs: pytest.fail('must stop before network'))
    with pytest.raises(ModelError, match=r'Run \./scripts/setup\.sh') as caught:
        generate(Config(), instructions='Review.', payload={}, schema={}, task='assessment')
    assert caught.value.status == 'needs_configuration'


def test_gemini_rejects_limits_that_require_a_local_count(monkeypatch):
    monkeypatch.setattr(genai, 'Client', lambda **kwargs: pytest.fail('must stop before network'))
    config = Config(model='gemini-test', assessment_token_budget='120')
    with pytest.raises(ModelError, match='Local token limits require a Gemma 4 model') as caught:
        generate(config, instructions='Review.', payload={}, schema={}, task='assessment')
    assert caught.value.status == 'needs_configuration'


@pytest.mark.parametrize('task, level, limit', [('assessment', 'high', 16000), ('summary', 'minimal', 1600)])
def test_google_ai_studio_gemma_uses_generate_content(monkeypatch, task, level, limit):
    schema = {'type': 'object', 'properties': {'text': {'type': 'string'}}, 'required': ['text']}
    observed = []
    model = 'gemma-4-31b-it' if task == 'assessment' else 'gemma-4-26b-a4b-it'

    def respond(request):
        observed.append(request)
        return httpx.Response(200, json={
            'candidates': [{'content': {'role': 'model', 'parts': [{'text': '```json\n{"text":"Fixture"}\n```'}]}}],
            'modelVersion': model, 'usageMetadata': {'promptTokenCount': 50},
        })

    create_client = genai.Client
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        monkeypatch.setattr(genai, 'Client', lambda *, http_options, **kwargs:
                            create_client(http_options={**http_options, 'httpx_client': client}, **kwargs))
        result, trace = generate(Config(provider='google', model='gemma-4-31b-it', summary_model='gemma-4-26b-a4b-it'), instructions='Review the source.',
                                 payload={'source': 'synthetic'}, schema=schema, task=task)
    request, = observed
    assert request.url.host == 'generativelanguage.googleapis.com'
    assert request.url.path.endswith(f'/models/{model}:generateContent')
    assert request.headers['x-goog-api-key'] == 'local-test-key'
    body = json.loads(request.content)
    assert json.loads(body['contents'][0]['parts'][0]['text']) == {'source': 'synthetic'}
    assert json.loads(body['systemInstruction']['parts'][0]['text'].splitlines()[-1]) == schema
    assert body['generationConfig'] == {'maxOutputTokens': limit, 'thinkingConfig': {'thinking_level': level.upper()}}
    assert result == {'text': 'Fixture'}
    assert trace['provider'] == 'google'
    assert trace['model'] == model
    assert trace['reasoning_effort'] == level
    assert trace['preflight_input_tokens'] > 0
    assert trace['preflight_count_method'] == 'gemma_tokenizer'
    assert trace['usage']['prompt_token_count'] == 50


def test_google_defaults_use_native_gemma_models(tmp_path, monkeypatch):
    monkeypatch.delenv('LLM_MODEL', raising=False)
    monkeypatch.delenv('SUMMARY_MODEL', raising=False)
    monkeypatch.setenv('GEMINI_API_KEY', 'test-key')
    config = Settings(root=tmp_path).model_config()
    assert config['provider'] == 'google'
    assert config['key'] == 'test-key'
    assert config['model'] == 'gemma-4-31b-it'
    assert config['summary_model'] == 'gemma-4-26b-a4b-it'


def test_missing_google_key_is_reported_before_network(monkeypatch):
    monkeypatch.setattr(genai, 'Client', lambda **kwargs: pytest.fail('must stop before network'))
    with pytest.raises(ModelError, match='GEMINI_API_KEY') as caught:
        generate(Config(key=''), instructions='', payload={}, schema={}, task='assessment')
    assert caught.value.status == 'needs_configuration'


@pytest.mark.parametrize('status,expected',[(429,'rate_limited'),(401,'needs_configuration'),(402,'needs_configuration'),(503,'failed')])
def test_provider_error_stays_visible_without_fallback(monkeypatch,status,expected):
    calls=[]
    def fail_request(**kwargs):
        calls.append(1)
        raise google_error(status)
    stub_gemma(monkeypatch, fail_request)
    with pytest.raises(ModelError) as caught:
        generate(Config(),instructions='',payload={},schema={},task='assessment')
    assert caught.value.status==expected
    assert 'local-test-key' not in str(caught.value)
    assert 'Private request details.' not in str(caught.value)
    assert len(calls)==1


def test_malformed_output_is_not_fabricated(monkeypatch):
    stub_gemma(monkeypatch, lambda **kwargs: SimpleNamespace(
        text='not json', usage_metadata=None, model_version=None,
    ))
    with pytest.raises(ModelError,match='malformed JSON'):
        generate(Config(),instructions='',payload={},schema={},task='assessment')


@pytest.mark.parametrize('status, headers, expected', [
    (503, {}, 1.0),
    (503, {'Retry-After': '7'}, 7.0),
    (429, {'Retry-After': '61'}, None),
    (404, {'Retry-After': '3'}, None),
])
def test_only_temporary_failures_get_a_short_retry_delay(monkeypatch, status, headers, expected):
    def fail_request(**kwargs):
        raise google_error(status, headers)

    stub_gemma(monkeypatch, fail_request)
    with pytest.raises(ModelError) as caught:
        generate(Config(), instructions='', payload={}, schema={}, task='assessment')
    assert caught.value.retry_delay == expected


def test_retry_after_supports_http_dates(monkeypatch):
    retry_at = datetime.now(timezone.utc) + timedelta(seconds=12)
    headers = {'Retry-After': format_datetime(retry_at, usegmt=True)}
    def fail_request(**kwargs):
        raise google_error(503, headers)

    stub_gemma(monkeypatch, fail_request)
    with pytest.raises(ModelError) as caught:
        generate(Config(), instructions='', payload={}, schema={}, task='summary')
    assert 10 <= caught.value.retry_delay <= 12


def test_google_quota_wait_uses_retry_info_when_longer_than_header(monkeypatch):
    error = genai.errors.ClientError(429, {'error': {'details': [
        {'@type': 'type.googleapis.com/google.rpc.RetryInfo', 'retryDelay': '30s'},
    ]}}, response=httpx.Response(429, headers={'Retry-After': '3'}))

    def reject(*args, **kwargs):
        raise error

    monkeypatch.setattr(genai, 'Client', reject)
    with pytest.raises(ModelError) as caught:
        generate(Config(provider='google', model='gemma-4-31b-it'), instructions='', payload={},
                 schema={}, task='assessment')
    assert caught.value.status == 'rate_limited'
    assert caught.value.retry_delay == 30


@pytest.mark.parametrize('quota_id, category, delay', [
    ('GenerateContentInputTokensPerModelPerMinute-FreeTier', 'tokens_per_minute', 7),
    ('GenerateRequestsPerMinutePerProjectPerModel-FreeTier', 'requests_per_minute', 7),
    ('GenerateRequestsPerDayPerProjectPerModel-FreeTier', 'daily', None),
    ('UnclassifiedLimit', None, 7),
])
def test_google_reports_quota_category_without_provider_messages(monkeypatch, quota_id, category, delay):
    def reject(*args, **kwargs):
        raise genai.errors.ClientError(429, {'error': {'details': [
            {'@type': 'type.googleapis.com/google.rpc.QuotaFailure', 'violations': [
                {'quotaId': quota_id, 'description': 'Private request details.'},
            ]},
            {'@type': 'type.googleapis.com/google.rpc.RetryInfo', 'retryDelay': '7s'},
        ]}})

    monkeypatch.setattr(genai, 'Client', reject)
    with pytest.raises(ModelError) as caught:
        generate(Config(provider='google', model='gemma-4-31b-it'), instructions='', payload={},
                 schema={}, task='assessment')
    error = caught.value
    assert error.quotas == ((category,) if category else ())
    assert error.http_status == 429
    assert error.retry_delay == delay
    assert error.request_metrics['preflight_input_tokens'] > 0
    assert 'Private request' not in str(error)


def test_large_retry_waits_for_the_local_token_window_even_after_503(monkeypatch):
    now, sent = [0], []
    def sleep(seconds):
        now[0] += seconds

    def generate_content(**kwargs):
        sent.append(now[0])
        if len(sent) == 1:
            raise google_error(503)
        return SimpleNamespace(text='{}', usage_metadata=None, model_version=None)

    monkeypatch.setattr(model_client, '_input_windows', {})
    monkeypatch.setattr(model_client, 'time', SimpleNamespace(monotonic=lambda: now[0], sleep=sleep))
    monkeypatch.setattr(model_client, 'count_prompt', lambda *args: 12_827)
    stub_gemma(monkeypatch, generate_content)
    config = Config(assessment_tokens_per_minute='16000')
    with pytest.raises(ModelError) as caught:
        generate(config, instructions='', payload={}, schema={}, task='assessment')
    now[0] += caught.value.retry_delay
    _, metrics = generate(config, instructions='', payload={}, schema={}, task='assessment')
    assert sent == [0, 60]
    assert metrics['preflight_wait_seconds'] == 59


def test_unexplained_rate_limit_waits_a_minute(monkeypatch):
    def fail_request(**kwargs):
        raise google_error(429)

    stub_gemma(monkeypatch, fail_request)
    with pytest.raises(ModelError) as caught:
        generate(Config(), instructions='', payload={}, schema={}, task='assessment')
    assert caught.value.retry_delay == 60
