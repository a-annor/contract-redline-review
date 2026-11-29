"""Provider failure behaviour without sending any prompts or secrets over the network."""
import httpx
import pytest
from backend.app.model_client import generate, ModelError

class Config:
    def __init__(self, **overrides):
        self.values={'provider':'openrouter','key':'local-test-key','model':'vendor/test:free',
                     'assessment_effort':'high','summary_effort':'low',**overrides}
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
    assert observed['reasoning']['effort']=='low'
    assert trace['model']=='vendor/test:free'
    assert 'key' not in trace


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
