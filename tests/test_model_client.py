"""Direct OpenAI requests, structured responses and failure handling without live calls."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
import json

import httpx
import pytest

from backend.app import model_client
from backend.app.config import Settings
from backend.app.model_client import generate, ModelError
from backend.app.skills.matter_assessment import AssessmentSelection
from backend.app.skills.attachment_sections import AttachmentFindings
from backend.app.models import SummaryOutput


class Config:
    root = None

    def __init__(self, **overrides):
        self.values = {
            'provider': 'openai', 'key': 'local-test-key', 'model': 'gpt-6.2-sol',
            'summary_model': 'gpt-6.1-terra', 'assessment_effort': 'medium',
            'summary_effort': 'medium', **overrides,
        }

    def model_config(self):
        return self.values


@pytest.fixture
def transport(monkeypatch):
    observed = []
    reply = {'status': 200, 'headers': {}, 'body': {
        'status': 'completed', 'model': 'fixture-model',
        'output': [{'type': 'reasoning', 'summary': []}, {'type': 'message', 'content': [
            {'type': 'output_text', 'text': '{"text":"Fixture"}'},
        ]}],
        'usage': {'input_tokens': 50, 'output_tokens': 20,
                  'output_tokens_details': {'reasoning_tokens': 10}},
    }}

    def respond(request):
        observed.append(request)
        return httpx.Response(reply['status'], json=reply['body'], headers=reply['headers'])

    client_type = httpx.Client
    monkeypatch.setattr(model_client.httpx, 'Client', lambda **kwargs: client_type(
        **kwargs, transport=httpx.MockTransport(respond)))
    return observed, reply


@pytest.mark.parametrize('task,model,limit', [
    ('assessment', 'gpt-6.2-sol', 16000), ('summary', 'gpt-6.1-terra', 8000),
])
def test_direct_responses_request_uses_configured_model_and_medium_reasoning(transport, task, model, limit):
    requests, _ = transport
    schema = SummaryOutput.model_json_schema()
    original = deepcopy(schema)
    body, trace = generate(Config(), instructions='Review the evidence.', payload={'source': 'synthetic'},
                           schema=schema, task=task)
    request, = requests
    assert str(request.url) == 'https://api.openai.com/v1/responses'
    assert request.headers['authorization'] == 'Bearer local-test-key'
    sent = json.loads(request.content)
    assert sent['model'] == model
    assert sent['reasoning'] == {'effort': 'medium'}
    assert sent['max_output_tokens'] == limit
    assert sent['store'] is False
    assert sent['instructions'] == 'Review the evidence.'
    assert json.loads(sent['input']) == {'source': 'synthetic'}
    assert sent['text']['format']['strict'] is True
    assert sent['text']['format']['type'] == 'json_schema'
    assert schema == original
    assert body == {'text': 'Fixture'}
    assert trace['provider'] == 'openai'
    assert trace['reasoning_effort'] == 'medium'
    assert trace['model'] == 'fixture-model'
    assert trace['usage']['output_tokens_details']['reasoning_tokens'] == 10
    assert trace['preflight_count_method'] == 'tiktoken_estimate'
    assert 'local-test-key' not in json.dumps(trace)


@pytest.mark.parametrize('output', [AssessmentSelection, AttachmentFindings, SummaryOutput])
def test_every_task_schema_closes_objects_and_preserves_nullable_fields(output):
    original = output.model_json_schema()
    converted = model_client.strict_schema(original)

    def check(node):
        if isinstance(node, dict):
            assert 'default' not in node
            if node.get('type') == 'object':
                assert node['additionalProperties'] is False
                assert node['required'] == list(node.get('properties', {}))
            for child in node.values():
                check(child)
        elif isinstance(node, list):
            for child in node:
                check(child)

    check(converted)
    if output is AssessmentSelection:
        condition = converted['$defs']['Condition']['properties']['met']
        assert {'type': 'null'} in condition['anyOf']
    assert original == output.model_json_schema()


def test_defaults_and_live_file_settings(tmp_path, monkeypatch):
    for name in ('LLM_MODEL', 'SUMMARY_MODEL', 'ASSESSMENT_REASONING', 'SUMMARY_REASONING'):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv('OPENAI_API_KEY', 'fixture')
    settings = Settings(root=tmp_path)
    config = settings.model_config()
    assert config['provider'] == 'openai'
    assert config['key'] == 'fixture'
    assert config['model'] == 'gpt-6.2-sol'
    assert config['summary_model'] == 'gpt-6.1-terra'
    assert config['assessment_effort'] == config['summary_effort'] == 'medium'
    env = tmp_path / '.env'
    env.write_text('LLM_MODEL=replacement\nSUMMARY_REASONING=low\n')
    assert settings.model_config()['model'] == 'replacement'
    assert settings.model_config()['summary_effort'] == 'low'
    env.write_text('')
    assert settings.model_config()['model'] == 'gpt-6.2-sol'


def test_missing_key_stops_before_network(transport):
    requests, _ = transport
    with pytest.raises(ModelError, match='OPENAI_API_KEY') as caught:
        generate(Config(key=''), instructions='', payload={}, schema={}, task='assessment')
    assert caught.value.status == 'needs_configuration'
    assert not requests


def test_budget_counts_schema_and_stops_before_network(transport):
    requests, _ = transport
    with pytest.raises(ModelError, match='configured allowance is 120'):
        generate(Config(assessment_token_budget='120'), instructions='Review.', payload={},
                 schema={'type': 'object', 'description': 'Long schema instruction. ' * 100}, task='assessment')
    assert not requests


@pytest.mark.parametrize('status,expected', [
    (400, 'needs_configuration'), (401, 'needs_configuration'), (403, 'needs_configuration'),
    (404, 'needs_configuration'), (429, 'rate_limited'), (503, 'failed'),
])
def test_provider_errors_are_sanitized_and_send_once(transport, status, expected):
    requests, reply = transport
    reply.update(status=status, body={'error': {'message': 'Private request details.'}})
    with pytest.raises(ModelError) as caught:
        generate(Config(), instructions='', payload={}, schema={}, task='assessment')
    assert len(requests) == 1
    assert caught.value.status == expected
    assert caught.value.http_status == status
    assert caught.value.request_metrics['preflight_input_tokens'] > 0
    assert 'Private request' not in str(caught.value)
    assert 'local-test-key' not in str(caught.value)


@pytest.mark.parametrize('status,headers,expected', [
    (503, {}, 0.0), (503, {'Retry-After': '7'}, 7.0),
    (429, {'retry-after-ms': '1500'}, 1.5), (409, {}, 1.0),
    (429, {'Retry-After': '61'}, None), (404, {'Retry-After': '3'}, None), (429, {}, 60),
])
def test_temporary_failures_respect_retry_after(transport, status, headers, expected):
    _, reply = transport
    reply.update(status=status, headers=headers)
    with pytest.raises(ModelError) as caught:
        generate(Config(), instructions='', payload={}, schema={}, task='summary')
    assert caught.value.retry_delay == expected


def test_exhausted_credit_is_not_retried(transport):
    _, reply = transport
    reply.update(status=429, headers={'Retry-After': '2'}, body={
        'error': {'code': 'insufficient_quota', 'message': 'Private account details.'},
    })
    with pytest.raises(ModelError) as caught:
        generate(Config(), instructions='', payload={}, schema={}, task='assessment')
    assert caught.value.quotas == ('spend',)
    assert caught.value.retry_delay is None


def test_retry_after_supports_http_dates(transport):
    _, reply = transport
    retry_at = datetime.now(timezone.utc) + timedelta(seconds=12)
    reply.update(status=503, headers={'Retry-After': format_datetime(retry_at, usegmt=True)})
    with pytest.raises(ModelError) as caught:
        generate(Config(), instructions='', payload={}, schema={}, task='summary')
    assert 10 <= caught.value.retry_delay <= 12


@pytest.mark.parametrize('kind', ['incomplete', 'refusal', 'missing', 'malformed', 'array', 'repeated_key'])
def test_unusable_output_cannot_become_an_assessment(transport, kind):
    _, reply = transport
    data = reply['body']
    if kind == 'incomplete':
        data['status'] = 'incomplete'
    elif kind == 'refusal':
        data['output'][1]['content'] = [{'type': 'refusal', 'refusal': 'Private text.'}]
    elif kind == 'missing':
        data['output'] = []
    elif kind == 'repeated_key':
        data['output'][1]['content'][0]['text'] = '{"clauses":{"amendment":{},"amendment":{}}}'
    else:
        data['output'][1]['content'][0]['text'] = 'not json' if kind == 'malformed' else '[]'
    with pytest.raises(ModelError) as caught:
        generate(Config(), instructions='', payload={}, schema={}, task='assessment')
    assert caught.value.status == 'review_required'
    assert caught.value.request_metrics['usage']['input_tokens'] == 50
    assert 'Private text' not in str(caught.value)
    if kind == 'repeated_key':
        assert 'repeated a JSON field' in str(caught.value)


def test_connection_timeout_is_retryable_without_request_details(monkeypatch):
    def fail(*args, **kwargs):
        raise httpx.ReadTimeout('Private request details.')
    monkeypatch.setattr(model_client.httpx, 'Client', fail)
    with pytest.raises(ModelError) as caught:
        generate(Config(), instructions='', payload={}, schema={}, task='assessment')
    assert caught.value.retry_delay == 1
    assert 'Private request' not in str(caught.value)
