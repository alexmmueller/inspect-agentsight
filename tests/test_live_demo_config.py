import yaml
from examples import live_demo


def test_live_demo_sandbox_stays_running_for_docker_exec():
    assert hasattr(live_demo, 'agent_compose'), 'live demo has no validated idle-container configuration'
    service = yaml.safe_load(live_demo.agent_compose())['services']['default']
    assert service['command'] == ['sleep', 'infinity']
    assert service['user'] == '65534:65534'
    assert service['init'] is True


def test_live_demo_disables_sandbox_network():
    service = yaml.safe_load(live_demo.agent_compose())['services']['default']
    assert service.get('network_mode') == 'none'


def test_provider_accepts_network_disabled_configuration(tmp_path):
    import json
    from inspect_agentsight.sandbox import _settings
    compose = tmp_path / 'compose.yaml'
    compose.write_text('services:\n  default:\n    image: python:3.12-slim-bookworm\n    network_mode: none\n')
    config = tmp_path / 'agentsight.json'
    config.write_text(json.dumps({'compose': 'compose.yaml', 'run_id': 'test',
                                  'evidence_root': 'evidence', 'backend': 'unused_test_backend'}))
    assert _settings(str(config)).compose == str(compose)
