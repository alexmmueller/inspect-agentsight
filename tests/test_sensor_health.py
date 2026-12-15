import json
from inspect_agentsight import live


def test_sensor_health_distinguishes_payloads_from_diagnostics():
    assert hasattr(live, 'sensor_health'), 'structured sensor health parsing missing'
    payload = json.dumps({'source':'process','data':{'filepath':'/usr/lib/warnings.py'}})
    assert live.sensor_health(payload) == ([], [])
    assert live.sensor_health('[now WARN runner] buffer loss detected')[0]
    assert live.sensor_health(json.dumps({'source':'diagnostic','data':{'lost_samples':1}}))[0]
    assert live.sensor_health(json.dumps({'source':'diagnostic','data':{'lost_samples':0}})) == ([], [])


def test_optional_btf_fallback_remains_visible_without_becoming_capture_loss():
    assert hasattr(live, 'sensor_health'), 'structured sensor health parsing missing'
    log = '\n'.join([
        '[now WARN runner] libbpf: BTF loading error: -EINVAL',
        '[now WARN runner] libbpf: -- BEGIN BTF LOAD LOG ---',
        '[now WARN runner] VAR dropped type_id=1',
        '[now WARN runner] -- END BTF LOAD LOG --',
        '[now WARN runner] libbpf: Error loading .BTF into kernel: -EINVAL. BTF is optional, ignoring.'
    ])
    issues, notices = live.sensor_health(log)
    assert not issues and notices == ['optional BTF metadata rejected; libbpf explicitly continued']
    assert live.sensor_health(log.splitlines()[0])[0]
