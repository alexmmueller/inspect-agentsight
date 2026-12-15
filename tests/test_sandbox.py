"""Provider lifecycle tests use an explicit TEST DOUBLE, not a live sensor."""
import importlib.util
import json
from types import SimpleNamespace

import anyio
import pytest
from inspect_ai.util._sandbox.docker.docker import DockerSandboxEnvironment as Docker
from inspect_ai.util._sandbox.docker.util import ComposeProject
from inspect_ai.util import ExecResult


def test_provider_registered_native_lifecycle(tmp_path, monkeypatch):
    assert importlib.util.find_spec("inspect_agentsight.sandbox") is not None, "native provider missing"
    from inspect_agentsight import sandbox as provider
    from inspect_ai.util._sandbox.registry import registry_find_sandboxenv
    assert registry_find_sandboxenv("agentsight") is provider.AgentSightSandboxEnvironment
    events = []
    compose = tmp_path / "compose.yaml"
    compose.write_text("services:\n  default:\n    image: test-only\n")
    config = tmp_path / "agentsight.json"
    config.write_text(json.dumps({"compose": str(compose), "run_id": "run-1",
        "evidence_root": str(tmp_path / "protected"), "backend": "test_backend"}))
    controller = SimpleNamespace()
    async def start(containers):
        events.append(("start", containers))
        return {name: provider.ContainerIdentity(cid, "test-linux-host", 123)
                for name, cid in containers.items()}
    async def snapshot(*, complete):
        events.append(("snapshot", complete))
    async def stop(*, interrupted):
        events.append(("stop", interrupted))
    controller.start, controller.snapshot, controller.stop = start, snapshot, stop
    async def check(settings):
        events.append(("check", settings.run_id))
    def create(settings, binding):
        events.append(("bind", binding))
        return controller
    monkeypatch.setattr(provider.importlib, "import_module", lambda _: SimpleNamespace(check=check, create_controller=create))
    active = SimpleNamespace(sample=SimpleNamespace(id="sample-a"), epoch=2, eval_id="native-eval")
    monkeypatch.setattr(provider, "sample_active", lambda: active)
    project = ComposeProject("test-project", str(compose), "sample-a", 2, None)
    docker = Docker("default", project, "/")
    async def task_init(cls, name, conf):
        events.append(("docker-task", conf))
    async def sample_init(cls, name, conf, metadata):
        return {"default": docker}
    async def cleanup(cls, *args):
        events.append(("docker-cleanup", args[-1]))
    async def ps(project):
        return [{"Service": "default", "ID": "a" * 64}]
    async def execute(self, *args, **kwargs):
        events.append(("exec", args[0]))
        return ExecResult(True, 0, "benign", "")
    monkeypatch.setattr(Docker, "task_init", classmethod(task_init))
    monkeypatch.setattr(Docker, "sample_init", classmethod(sample_init))
    monkeypatch.setattr(Docker, "sample_cleanup", classmethod(cleanup))
    monkeypatch.setattr(Docker, "exec", execute)
    monkeypatch.setattr(provider, "compose_ps", ps)
    async def run():
        cls = provider.AgentSightSandboxEnvironment
        await cls.task_init("task", str(config))
        envs = await cls.sample_init("task", str(config), {"evidence_run_id": "run-1"})
        assert list(envs) == ["default"]  # no privileged sensor environment
        assert isinstance(envs["default"], Docker)
        result = await envs["default"].exec(["echo", "test"])
        assert result.stdout == "benign"
        assert events[-1] == ("snapshot", True)  # finalized before caller receives result
        await cls.sample_cleanup("task", str(config), envs, False)
    anyio.run(run)
    binding = next(value for name, value in events if name == "bind")
    assert (binding.run_id, binding.sample_id, binding.epoch, binding.eval_id) == ("run-1", "sample-a", 2, "native-eval")
    assert events[-2:] == [("stop", False), ("docker-cleanup", False)]


@pytest.fixture
def harness(tmp_path, monkeypatch):
    from inspect_agentsight import sandbox as provider
    events, controllers = [], []
    mode = {"failure": None}
    active = SimpleNamespace(sample=SimpleNamespace(id="sample-a"), epoch=1, eval_id="eval-a")
    settings = provider.Settings("compose.yaml", "run-a", tmp_path, "test_backend", {})
    monkeypatch.setattr(provider, "_settings", lambda _: settings)
    monkeypatch.setattr(provider, "sample_active", lambda: active)
    class Capture:
        def __init__(self, binding):
            self.binding = binding
            self.stops = 0
        async def start(self, containers):
            events.append("start")
            if mode["failure"] == "start":
                raise RuntimeError("start failed")
            if mode["failure"] == "start_cancel":
                raise anyio.get_cancelled_exc_class()()
            return {name: provider.ContainerIdentity(cid, "host-a", 12) for name, cid in containers.items()}
        async def snapshot(self, *, complete):
            events.append(("snapshot", complete))
            if mode["failure"] in ("snapshot", "exec_and_stop"):
                raise RuntimeError("snapshot failed")
        async def stop(self, *, interrupted):
            events.append("stop")
            self.stops += 1
            if mode["failure"] == "exec_and_stop":
                raise RuntimeError("stop failed")
    def create(settings, binding):
        controller = Capture(binding)
        controllers.append(controller)
        return controller
    monkeypatch.setattr(provider.importlib, "import_module", lambda _: SimpleNamespace(create_controller=create))
    async def sample_init(cls, *args):
        project = ComposeProject("project-" + str(active.sample.id), "compose.yaml", active.sample.id, active.epoch, None)
        return {"default": Docker("default", project, "/")}
    async def cleanup(cls, *args):
        events.append("docker-cleanup")
    async def ps(project):
        return [{"Service": "default", "ID": "a" * 64}]
    async def execute(self, *args):
        events.append("exec")
        if mode["failure"] in ("exec", "exec_and_stop"):
            raise PermissionError("original exec failure")
        if mode["failure"] == "cancel":
            raise anyio.get_cancelled_exc_class()()
        return ExecResult(True, 0, "ok", "")
    monkeypatch.setattr(Docker, "sample_init", classmethod(sample_init))
    monkeypatch.setattr(Docker, "sample_cleanup", classmethod(cleanup))
    monkeypatch.setattr(Docker, "exec", execute)
    monkeypatch.setattr(provider, "compose_ps", ps)
    provider.AgentSightSandboxEnvironment._sessions = {}
    return SimpleNamespace(provider=provider, events=events, controllers=controllers,
                           active=active, mode=mode)


@pytest.mark.parametrize("failure", ["start", "start_cancel"])
def test_start_failure_stops_partial_sensor_and_cleans_docker(harness, failure):
    h = harness
    h.mode["failure"] = failure
    async def run():
        with pytest.raises(BaseException):
            await h.provider.AgentSightSandboxEnvironment.sample_init("task", "config", {"evidence_run_id": "run-a"})
        assert h.events[-2:] == ["stop", "docker-cleanup"]
    anyio.run(run)


@pytest.mark.parametrize("failure", ["exec", "cancel", "snapshot", "exec_and_stop"])
def test_exec_error_or_cancellation_exports_and_stops_without_hiding_original(harness, failure):
    h = harness
    async def run():
        envs = await h.provider.AgentSightSandboxEnvironment.sample_init("task", "config", {"evidence_run_id": "run-a"})
        h.mode["failure"] = failure
        expected = PermissionError if failure in ("exec", "exec_and_stop") else RuntimeError if failure == "snapshot" else anyio.get_cancelled_exc_class()
        with pytest.raises(expected) as caught:
            await envs["default"].exec(["test"])
        assert "stop" in h.events
        if failure in ("exec", "cancel", "exec_and_stop"):
            assert ("snapshot", False) in h.events
        if failure == "exec_and_stop":
            assert any("snapshot failed" in note for note in caught.value.__notes__)
            assert any("stop failed" in note for note in caught.value.__notes__)
    anyio.run(run)


def test_sessions_bind_separate_sample_epoch_and_project(harness):
    h = harness
    async def run():
        cls = h.provider.AgentSightSandboxEnvironment
        first = await cls.sample_init("task", "config", {"evidence_run_id": "run-a"})
        h.active.sample.id, h.active.epoch = "sample-b", 2
        second = await cls.sample_init("task", "config", {"evidence_run_id": "run-a"})
        assert first["default"]._capture is not second["default"]._capture
        a, b = [c.binding for c in h.controllers]
        assert (a.sample_id, a.epoch, a.project) == ("sample-a", 1, "project-sample-a")
        assert (b.sample_id, b.epoch, b.project) == ("sample-b", 2, "project-sample-b")
        await cls.sample_cleanup("task", "config", first, False)
        await second["default"].exec(["test"])
        assert h.controllers[0].stops == 1 and h.controllers[1].stops == 0
        await cls.sample_cleanup("task", "config", second, False)
    anyio.run(run)


@pytest.mark.parametrize("danger", [{"privileged": True}, {"volumes": ["/var/run/docker.sock:/var/run/docker.sock"]},
    {"pid": "host"}, {"use_api_socket": True}, {"cap_add": ["SYS_ADMIN"]}])
def test_agent_compose_cannot_include_sensor_privileges(tmp_path, danger):
    from inspect_agentsight.sandbox import _settings
    import yaml
    compose = tmp_path / "compose.yaml"
    compose.write_text(yaml.safe_dump({"services": {"default": {"image": "test", **danger}}}))
    config = tmp_path / "agentsight.json"
    config.write_text(json.dumps({"compose": "compose.yaml", "run_id": "run", "evidence_root": "protected", "backend": "live_backend"}))
    with pytest.raises(ValueError, match="ordinary"):
        _settings(str(config))


def test_cleanup_failure_still_releases_docker_and_is_visible(harness):
    h = harness
    async def run():
        cls = h.provider.AgentSightSandboxEnvironment
        envs = await cls.sample_init("task", "config", {"evidence_run_id": "run-a"})
        h.mode["failure"] = "exec_and_stop"
        with pytest.raises(RuntimeError, match="stop failed"):
            await cls.sample_cleanup("task", "config", envs, False)
        assert h.events[-1] == "docker-cleanup"
    anyio.run(run)


def test_cancel_scope_cleanup_is_shielded(harness):
    h = harness
    async def run():
        cls = h.provider.AgentSightSandboxEnvironment
        envs = await cls.sample_init("task", "config", {"evidence_run_id": "run-a"})
        original = h.controllers[0].stop
        async def yielding_stop(*, interrupted):
            await anyio.sleep(0)
            await original(interrupted=interrupted)
        h.controllers[0].stop = yielding_stop
        with anyio.CancelScope() as scope:
            scope.cancel()
            await cls.sample_cleanup("task", "config", envs, True)
        assert h.events[-2:] == ["stop", "docker-cleanup"]
    anyio.run(run)
