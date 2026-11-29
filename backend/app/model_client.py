"""One model connection for the two reasoning tasks. No tools or paid fallback."""
import json
import time
import httpx
from .config import Settings

class ModelError(RuntimeError):
    def __init__(self, message, status='failed'):
        super().__init__(message)
        self.status = status


def generate(settings: Settings, *, instructions: str, payload: dict, schema: dict, task: str):
    config = settings.model_config()
    if not config['key']:
        variable = 'OPENROUTER_API_KEY' if config['provider'] == 'openrouter' else 'GEMINI_API_KEY'
        raise ModelError(f'Add {variable} to the local .env file, then retry.', 'needs_configuration')
    content = json.dumps(payload, ensure_ascii=False)
    if len(content) > 360_000:
        raise ModelError('Evidence exceeds the configured context budget. Review the input size; no source was silently omitted.', 'review_required')
    effort = config['assessment_effort'] if task == 'assessment' else config['summary_effort']
    start = time.monotonic()
    try:
        if config['provider'] == 'openrouter':
            if not config['model'].endswith(':free'):
                raise ModelError('This prototype requires an explicitly free OpenRouter endpoint. Choose a :free model.', 'needs_configuration')
            response = httpx.post('https://openrouter.ai/api/v1/chat/completions',
                headers={'Authorization': f"Bearer {config['key']}", 'Content-Type': 'application/json'},
                json={'model': config['model'], 'messages': [
                    {'role': 'system', 'content': instructions},
                    {'role': 'user', 'content': content}],
                    'response_format': {'type': 'json_schema', 'json_schema': {'name': task, 'strict': False, 'schema': schema}},
                    'reasoning': {'effort': effort, 'exclude': True},
                    'max_tokens': 16000 if task == 'assessment' else 1600,
                    'provider': {'allow_fallbacks': False, 'max_price': {'prompt': 0, 'completion': 0}}},
                timeout=240)
            if response.status_code == 429:
                raise ModelError('The model rate limit was reached. Wait for the provider reset, then retry; saved evidence is retained.', 'rate_limited')
            if response.status_code in {401, 402, 403}:
                raise ModelError(f'Model access requires attention (HTTP {response.status_code}). Check the selected free endpoint and API key.', 'needs_configuration')
            if response.status_code >= 400:
                raise ModelError(f'The selected model request failed (HTTP {response.status_code}). Check provider availability and supported output settings.')
            body = response.json()
            text = body['choices'][0]['message'].get('content')
            if not text:
                raise ModelError('The model returned no final structured answer. No assessment was fabricated.', 'review_required')
            usage = body.get('usage', {})
            actual_model = body.get('model', config['model'])
        elif config['provider'] == 'google':
            from google import genai
            client = genai.Client(api_key=config['key'], http_options={'timeout': 240000})
            response = client.interactions.create(model=config['model'], system_instruction=instructions,
                input=content, generation_config={'thinking_level': effort, 'max_output_tokens': 16000 if task == 'assessment' else 1600},
                response_format={'type': 'text', 'mime_type': 'application/json', 'schema': schema})
            text = response.output_text
            usage_object = getattr(response, 'usage', None)
            usage = usage_object.model_dump(mode='json') if hasattr(usage_object, 'model_dump') else {}
            actual_model = config['model']
        else:
            raise ModelError('Unknown model provider. Configure openrouter or google.', 'needs_configuration')
        result = json.loads(text)
    except ModelError:
        raise
    except json.JSONDecodeError:
        raise ModelError('The model returned malformed JSON.', 'review_required') from None
    except httpx.TransportError:
        raise ModelError('The model service could not be reached. Check connectivity and retry.') from None
    except Exception as exc:
        code = getattr(exc, 'code', None)
        if code == 429:
            raise ModelError('The model quota was reached. Retry after the provider reset.', 'rate_limited') from None
        # Do not persist provider exception bodies: some clients include request details.
        raise ModelError(f'Model connection failed ({type(exc).__name__}). Check provider configuration.') from None
    return result, {'task': task, 'provider': config['provider'], 'model': actual_model, 'reasoning_effort': effort,
                    'duration_seconds': round(time.monotonic() - start, 3), 'usage': usage}
