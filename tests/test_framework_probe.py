from inspect_agentsight import sandbox as provider

PROBE = ['/bin/sh', '-c', 'inspect_image_path=${PATH-}\nPATH=/usr/sbin:/usr/bin:/sbin:/bin\nexport PATH\nunset CDPATH\nwhile read k v; do case "$k" in Uid:|CapEff:) echo "$k $v";; esac; done < /proc/self/status; if [ -e /proc/self/setgroups ]; then read s < /proc/self/setgroups; else s=allow; fi; echo "setgroups: $s"', 'sh']


def test_exact_framework_probe_is_not_an_agent_execution():
    assert hasattr(provider, 'is_framework_identity_probe'), 'framework probe handling missing'
    assert provider.is_framework_identity_probe(PROBE, marked=True)
    assert not provider.is_framework_identity_probe(PROBE, marked=False)
    assert not provider.is_framework_identity_probe(['/bin/sh', '-c', 'echo agent payload', 'sh'], marked=True)
    assert not provider.is_framework_identity_probe(PROBE + ['unexpected'], marked=True)
