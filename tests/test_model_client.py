"""Provider failure behaviour without sending any prompts or secrets over the network."""
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
import json
from types import SimpleNamespace

import httpx
import pytest
from google import genai
from backend.app import model_client
from backend.app.config import Settings
from backend.app.model_client import count_prompt, generate, ModelError

class Config:
    state_dir = None

    def __init__(self, **overrides):
        self.values={'provider':'openrouter','key':'local-test-key','model':'vendor/test:free',
                     'assessment_effort':'high','summary_effort':'low',**overrides}
        self.values.setdefault('summary_model', self.values['model'])
    def model_config(self): return self.values


def test_free_model_request_is_bounded_and_has_no_tools(monkeypatch):
    observed={}
    def post(url,**kwargs):
        observed.update(kwargs['json'])
        return httpx.Response(200,json={'model':'vendor/test:free','choices':[{'message':{'content':'{"text":"Fixture"}'}}], 'usage':{'prompt_tokens':4,'completion_tokens':2}})
    monkeypatch.setattr(httpx,'post',post)
    body,trace=generate(Config(),instructions='Fixture',payload={'source':'synthetic'},schema={'type':'object'},task='summary')
    assert body=={'text':'Fixture'}
    assert observed['provider']=={'allow_fallbacks':False,'max_price':{'prompt':0,'completion':0}}
    assert 'tools' not in observed
    assert observed['response_format']['type']=='json_schema'
    assert observed['reasoning']['effort']=='low'
    assert trace['model']=='vendor/test:free'
    assert trace['preflight_input_tokens'] > 0
    assert trace['preflight_count_method'] == 'byte_estimate'
    assert 'key' not in trace


def test_gemma_uses_json_mode_with_the_schema_in_the_prompt(monkeypatch):
    observed = {}
    def post(url, **kwargs):
        observed.update(kwargs['json'])
        return httpx.Response(200, json={'choices': [{'message': {'content': '{"text":"Fixture"}'}}]})
    monkeypatch.setattr(httpx, 'post', post)
    schema = {'type': 'object', 'properties': {'text': {'type': 'string'}}, 'required': ['text']}
    model = 'google/gemma-4-31b-it:free'
    body, trace = generate(Config(model=model), instructions='Summarise.', payload={'source': 'synthetic'},
                           schema=schema, task='summary')
    assert body == {'text': 'Fixture'}
    assert observed['response_format'] == {'type': 'json_object'}
    assert json.loads(observed['messages'][0]['content'].splitlines()[-1]) == schema
    assert observed['provider'] == {
        'require_parameters': True, 'allow_fallbacks': False, 'max_price': {'prompt': 0, 'completion': 0},
    }
    assert trace['model'] == model


def test_preflight_budget_includes_schema_and_stops_before_provider(monkeypatch):
    config = Config(model='google/gemma-4-31b-it:free', assessment_token_budget='120')
    schema = {'type': 'object', 'description': 'Long schema instruction. ' * 40}
    monkeypatch.setattr(httpx, 'post', lambda *args, **kwargs: pytest.fail('must stop before network'))
    with pytest.raises(ModelError, match='configured allowance is 120') as caught:
        generate(config, instructions='Review.', payload={'source': 'Short passage.'},
                 schema=schema, task='assessment')
    assert caught.value.status == 'needs_configuration'
    assert caught.value.retry_delay is None


def test_native_schema_is_included_in_preflight_count():
    plain, _ = count_prompt(None, 'vendor/test:free', 'Review.', 'Short passage.', None)
    with_schema, method = count_prompt(None, 'vendor/test:free', 'Review.', 'Short passage.',
                                       {'description': 'One more instruction.'})
    assert with_schema > plain
    assert method == 'byte_estimate'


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
    assert trace['usage']['prompt_token_count'] == 50


def test_google_uses_native_gemma_id_and_lightweight_summary_by_default(tmp_path, monkeypatch):
    monkeypatch.setenv('MODEL_PROVIDER', 'google')
    monkeypatch.setenv('LLM_MODEL', 'google/gemma-4-31b-it:free')
    monkeypatch.delenv('SUMMARY_MODEL', raising=False)
    config = Settings(root=tmp_path).model_config()
    assert config['model'] == 'gemma-4-31b-it'
    assert config['summary_model'] == 'gemma-4-26b-a4b-it'


def test_paid_model_is_rejected_before_network(monkeypatch):
    monkeypatch.setattr(httpx,'post',lambda *a,**k:pytest.fail('must not call network'))
    with pytest.raises(ModelError,match='explicitly free'):
        generate(Config(model='vendor/paid'),instructions='',payload={},schema={},task='assessment')


@pytest.mark.parametrize('status,expected',[(429,'rate_limited'),(401,'needs_configuration'),(402,'needs_configuration'),(503,'failed')])
def test_provider_error_stays_visible_without_fallback(monkeypatch,status,expected):
    calls=[]
    def post(*args,**kwargs):
        calls.append(1)
        return httpx.Response(status,json={'error':{'message':'Do not log provider bodies or local-test-key'}})
    monkeypatch.setattr(httpx,'post',post)
    with pytest.raises(ModelError) as caught:
        generate(Config(),instructions='',payload={},schema={},task='assessment')
    assert caught.value.status==expected
    assert 'local-test-key' not in str(caught.value)
    assert len(calls)==1


def test_malformed_output_is_not_fabricated(monkeypatch):
    monkeypatch.setattr(httpx,'post',lambda *a,**k:httpx.Response(200,json={'choices':[{'message':{'content':'not json'}}]}))
    with pytest.raises(ModelError,match='malformed JSON'):
        generate(Config(),instructions='',payload={},schema={},task='assessment')


@pytest.mark.parametrize('status, headers, expected', [
    (503, {}, 1.0),
    (503, {'Retry-After': '7'}, 7.0),
    (429, {'Retry-After': '61'}, None),
    (404, {'Retry-After': '3'}, None),
])
def test_only_temporary_failures_get_a_short_retry_delay(monkeypatch, status, headers, expected):
    monkeypatch.setattr(httpx, 'post', lambda *a, **k: httpx.Response(status, headers=headers))
    with pytest.raises(ModelError) as caught:
        generate(Config(), instructions='', payload={}, schema={}, task='assessment')
    assert caught.value.retry_delay == expected


def test_rate_limit_reset_prevents_early_retry(monkeypatch):
    reset = datetime.now(timezone.utc) + timedelta(hours=1)
    headers = {'Retry-After': '2', 'X-RateLimit-Reset': str(int(reset.timestamp() * 1000))}
    monkeypatch.setattr(httpx, 'post', lambda *a, **k: httpx.Response(429, headers=headers))
    with pytest.raises(ModelError) as caught:
        generate(Config(), instructions='', payload={}, schema={}, task='summary')
    assert caught.value.status == 'rate_limited'
    assert caught.value.retry_delay is None


def test_retry_after_supports_http_dates(monkeypatch):
    retry_at = datetime.now(timezone.utc) + timedelta(seconds=12)
    headers = {'Retry-After': format_datetime(retry_at, usegmt=True)}
    monkeypatch.setattr(httpx, 'post', lambda *a, **k: httpx.Response(503, headers=headers))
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

    def post(*args, **kwargs):
        sent.append(now[0])
        if len(sent) == 1:
            return httpx.Response(503)
        return httpx.Response(200, json={'choices': [{'message': {'content': '{}'}}]})

    monkeypatch.setattr(model_client, '_input_windows', {})
    monkeypatch.setattr(model_client, 'time', SimpleNamespace(monotonic=lambda: now[0], sleep=sleep))
    monkeypatch.setattr(model_client, 'count_prompt', lambda *args: (12_827, 'fixture'))
    monkeypatch.setattr(httpx, 'post', post)
    config = Config(assessment_tokens_per_minute='16000')
    with pytest.raises(ModelError) as caught:
        generate(config, instructions='', payload={}, schema={}, task='assessment')
    now[0] += caught.value.retry_delay
    _, metrics = generate(config, instructions='', payload={}, schema={}, task='assessment')
    assert sent == [0, 60]
    assert metrics['preflight_wait_seconds'] == 59


def test_unexplained_rate_limit_waits_a_minute(monkeypatch):
    monkeypatch.setattr(httpx, 'post', lambda *args, **kwargs: httpx.Response(429))
    with pytest.raises(ModelError) as caught:
        generate(Config(), instructions='', payload={}, schema={}, task='assessment')
    assert caught.value.retry_delay == 60
