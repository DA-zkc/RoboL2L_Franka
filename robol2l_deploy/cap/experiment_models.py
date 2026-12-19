"""Persistent, local experiment model profiles. Secrets never enter run artifacts."""
import copy
import json
import os
import re
import tempfile
import time
from pathlib import Path
from urllib.parse import urlparse
from uuid import uuid4


class ModelConfigurationError(RuntimeError):
    """Safe configuration code, never a provider body or credential value."""


def validate_api_key(key):
    if not key:
        raise ModelConfigurationError('model_configuration_error_key_missing')
    if not isinstance(key, str) or not key.isascii() or any(ord(c) <= 32 or ord(c) == 127 for c in key):
        raise ModelConfigurationError('model_configuration_error_key_format')


class ModelProfiles:
    def __init__(self, path, defaults=None):
        self.path = Path(path)
        self.defaults = defaults or (lambda: {})

    def read(self):
        if self.path.exists():
            value = json.loads(self.path.read_text())
        else:
            cfg = self.defaults()
            value = {'mode': 'codex', 'codex_model': '', 'reasoning': 'medium',
                'provider': 'openai', 'profiles': {
                    'openai': {'base_url': cfg.get('base_url') or 'https://api.openai.com/v1',
                               'model': cfg.get('model', ''), 'api_key': '',
                               'api_key_env': cfg.get('api_key_env', 'ROBOT_MODEL_API_KEY')},
                    'claude': {'base_url': 'https://api.anthropic.com/v1', 'model': '',
                               'api_key': '', 'api_key_env': 'ANTHROPIC_API_KEY'}}}
        # Migrate the original two-provider form without renaming IDs or losing keys.
        for key, profile in value['profiles'].items():
            profile.pop('api_key', None)  # Never use legacy on-disk secrets.
            profile.setdefault('provider', key if key in ('openai', 'claude') else 'openai')
            if not profile.get('api_key_env'):
                profile['api_key_env'] = 'ANTHROPIC_API_KEY' if profile['provider'] == 'claude' else 'ROBOT_MODEL_API_KEY'
            profile.setdefault('name', 'OpenAI 默认 / Default' if key == 'openai' else 'Claude 默认 / Default')
            profile.setdefault('reasoning', value['reasoning'])
        value.setdefault('profile_id', value.get('provider', 'openai'))
        value['schema_version'] = 2
        return value

    def public(self):
        value = self.read()
        from robol2l_deploy.cap.official_agent import availability
        value.update(api_test_supported=True, coding_agents=availability(), review_timeout_s=300)
        for profile in value['profiles'].values():
            profile['key_saved'] = False
            profile['environment_key_loaded'] = bool(os.environ.get(profile.get('api_key_env', '')))
        return value

    def save(self, body):
        value = self.read()
        if set(body) - {'mode', 'provider', 'codex_model', 'reasoning', 'profile', 'clear_key',
                        'profile_id', 'profile_name', 'create_profile', 'profile_reasoning'}:
            raise ValueError('invalid_model_settings')
        for name in ('mode', 'codex_model', 'reasoning'):
            if name in body:
                value[name] = body[name]
        if value['mode'] not in ('codex', 'api', 'fixture'):
            raise ValueError('invalid_model_provider')
        if value['reasoning'] not in ('none', 'low', 'medium', 'high', 'xhigh') or not isinstance(value['codex_model'], str):
            raise ValueError('invalid_model_settings')
        if body.get('create_profile') is True:
            provider = body.get('provider', 'openai')
            key = uuid4().hex
            value['profiles'][key] = dict(name='', provider=provider,
                base_url='https://api.anthropic.com/v1' if provider == 'claude' else 'https://api.openai.com/v1',
                model='', api_key_env=('ANTHROPIC_API_KEY' if provider == 'claude' else 'ROBOT_MODEL_API_KEY'), reasoning=value['reasoning'])
        else:
            # Compatibility with the old provider selector; named UI always supplies an ID.
            key = body.get('profile_id', body.get('provider', value['profile_id']))
            if key not in value['profiles']: raise ValueError('model_profile_not_found')
        profile = value['profiles'][key]
        provider = body.get('provider', profile['provider'])
        if provider not in ('openai', 'claude'): raise ValueError('invalid_model_provider')
        if profile['provider'] != provider and (profile.get('api_key') or profile.get('api_key_env')):
            raise ValueError('create_new_profile_to_change_provider_with_saved_credentials')
        profile['provider'] = provider
        name = body.get('profile_name', profile['name'])
        if not isinstance(name, str) or not name.strip() or len(name.strip()) > 100:
            raise ValueError('profile_name_required_max_100')
        if any(p['name'].casefold() == name.strip().casefold() for k, p in value['profiles'].items() if k != key):
            raise ValueError('profile_name_already_exists')
        profile['name'] = name.strip()
        # `profile_reasoning` sets only this API profile; `reasoning` alone keeps its
        # original meaning (the Codex/global value, also copied to the profile).
        if 'profile_reasoning' in body:
            if body['profile_reasoning'] not in ('none', 'low', 'medium', 'high', 'xhigh'):
                raise ValueError('invalid_model_settings')
            profile['reasoning'] = body['profile_reasoning']
        elif 'reasoning' in body: profile['reasoning'] = body['reasoning']
        value.update(profile_id=key, provider=provider)
        supplied = body.get('profile', {})
        if not isinstance(supplied, dict) or set(supplied) - {'base_url', 'model', 'api_key_env', 'api_key'}:
            raise ValueError('invalid_model_profile')
        if supplied.get('api_key'):
            raise ValueError('model_keys_require_server_environment')
        for field, item in supplied.items():
            if field == 'api_key': continue
            if not isinstance(item, str): raise ValueError('invalid_model_profile')
            if field == 'api_key_env' and not re.fullmatch(r'[A-Z][A-Z0-9_]*_API_KEY', item.strip()):
                raise ValueError('invalid_key_environment_name')
            profile[field] = item.strip()
        url = urlparse(profile['base_url'])
        if url.scheme not in ('https', 'http') or not url.hostname or url.username or url.password or url.query or url.fragment:
            raise ValueError('invalid_model_endpoint')
        return self._write(value)

    def _write(self, value):
        value = copy.deepcopy(value)
        for profile in value['profiles'].values(): profile.pop('api_key', None)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, temporary = tempfile.mkstemp(dir=self.path.parent, prefix='.experiment-model-')
        try:
            with os.fdopen(fd, 'w') as stream:
                json.dump(value, stream, ensure_ascii=False, indent=2)
                stream.flush(); os.fsync(stream.fileno())
            os.replace(temporary, self.path)
        finally:
            if os.path.exists(temporary): os.unlink(temporary)
        return self.public()

    def delete(self, body):
        """Remove one named profile. The active profile must be reassigned explicitly."""
        if set(body) - {'delete_profile_id', 'profile_id', 'confirmed'} or body.get('confirmed') is not True:
            raise ValueError('explicit_profile_delete_confirmation_required')
        value = self.read()
        target = body.get('delete_profile_id')
        if target not in value['profiles']: raise ValueError('model_profile_not_found')
        if len(value['profiles']) < 2: raise ValueError('cannot_delete_last_model_profile')
        # Deleting the active profile requires naming the one that replaces it.
        selected = body.get('profile_id', value['profile_id'])
        if selected == target: raise ValueError('select_another_profile_before_deleting_the_active_one')
        if selected not in value['profiles']: raise ValueError('model_profile_not_found')
        del value['profiles'][target]
        value.update(profile_id=selected, provider=value['profiles'][selected]['provider'])
        return self._write(value)

    def model(self, synthetic):
        cfg = self.read()
        if cfg['mode'] == 'fixture':
            if not synthetic: raise ValueError('fixture_requires_mock_runtime')
            from robol2l_deploy.cap.model import FeedbackFixture
            return FeedbackFixture()
        if cfg['mode'] == 'codex':
            from robol2l_deploy.cap.official_agent import CodexPlanAgent
            from robol2l_deploy.cap.codex_model import configuration
            from robol2l_deploy.cap.experiment import DECISION_FIELDS
            settings = configuration()
            if cfg['codex_model']: settings['model'] = cfg['codex_model']
            settings['reasoning'] = cfg['reasoning']
            # Declare the experiment record fields, or the output schema drops them.
            return self.with_station_proxy(CodexPlanAgent(**settings, extra_fields=DECISION_FIELDS))
        return self._api_model(cfg)

    def with_station_proxy(self, model):
        port_file = self.path.with_name('openai-proxy-port')
        if port_file.is_file():
            port = port_file.read_text(encoding='ascii').strip()
            if not re.fullmatch(r'[0-9]{1,5}', port) or not 1 <= int(port) <= 65535:
                raise ModelConfigurationError('model_proxy_failed')
            model.station_proxy = 'http://127.0.0.1:' + port
        return model

    def _api_model(self, cfg):
        from robol2l_deploy.cap.official_agent import OfficialCodingAgent
        model = OfficialCodingAgent(cfg)
        # Existing station proxy applies only to the official OpenAI origin.
        if model.provider == 'openai' and model.connection_mode == 'proxy' and urlparse(model.base_url).netloc in ('api.openai.com', 'api.openai.com:443'):
            return self.with_station_proxy(model)
        return model

    def test_api(self, body):
        """Probe a saved profile without changing settings or using robot data."""
        if not isinstance(body, dict) or set(body) != {'profile_id'}:
            raise ValueError('invalid_model_test')
        cfg = self.read()
        key = body['profile_id']
        if not isinstance(key, str) or key not in cfg['profiles']:
            raise ValueError('model_profile_not_found')
        cfg.update(profile_id=key, provider=cfg['profiles'][key]['provider'])
        start = time.monotonic()
        code = 'ok'
        try:
            model = self._api_model(cfg)
            if not model.probe(): code = 'unexpected_model_response'
        except (RuntimeError, ValueError) as error:
            # Only expose our known codes. Never return provider bodies, URLs,
            # request headers or raw transport exceptions (which may contain keys).
            candidate = str(error)
            known = {'model_configuration_error_key_missing', 'model_configuration_error_key_format',
                     'model_configuration_error_model_missing', 'model_configuration_error_request_header',
                     'model_configuration_error_http_401', 'model_configuration_error_http_403',
                     'model_request_timeout', 'model_transport_failed', 'model_proxy_failed',
                     'model_tls_failed', 'model_connection_failed', 'invalid_model_json'}
            from robol2l_deploy.cap.official_agent import AGENT_ERRORS
            code = candidate if candidate in known | AGENT_ERRORS else 'model_test_failed'
            prefix = 'model_request_failed_http_'
            if candidate.startswith(prefix) and candidate[len(prefix):].isdigit():
                code = candidate
        return dict(ok=code == 'ok', code=code, elapsed_ms=round((time.monotonic()-start)*1000),
                    profile_id=key, profile_name=cfg['profiles'][key]['name'],
                    model=cfg['profiles'][key]['model'])


def ExperimentAPIModel(cfg):
    """Compatibility constructor for the official provider agent."""
    from robol2l_deploy.cap.official_agent import OfficialCodingAgent
    return OfficialCodingAgent(cfg)


def request_timeout():
    """Per-request budget for API models; same default and bounds as Codex."""
    try:
        value = int(os.environ.get('ROBOL2L_MODEL_TIMEOUT_S') or 900)
    except ValueError:
        value = 900
    return min(max(value, 30), 3600)


def decision_json(text):
    """Parse the decision object even when a model wraps it in fences or prose.

    Only the outermost {...} span is used; anything that is not a JSON object
    still fails, and the experiment returns it to the model without spending an
    attempt.
    """
    text = text.strip()
    try:
        value = json.loads(text)
    except ValueError:
        start, end = text.find('{'), text.rfind('}')
        if start < 0 or end <= start: raise
        value = json.loads(text[start:end + 1])
    if not isinstance(value, dict): raise ValueError('decision_not_object')
    return value
