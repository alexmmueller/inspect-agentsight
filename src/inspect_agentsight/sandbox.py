"""Optional native sandbox provider, pinned to Inspect's Docker internals.

The capture backend is separately supplied trusted host code. No mock/live
fallback is provided. Sensor resources are never sandbox environments.
"""
from dataclasses import dataclass, field
import logging
import importlib
from importlib.metadata import version
import json
from pathlib import Path
from typing import Any, Mapping, Protocol

import anyio
import yaml
from inspect_ai.log._samples import sample_active
from inspect_ai.util import sandboxenv
from inspect_ai.util._sandbox.docker.docker import DockerSandboxEnvironment as Docker
from inspect_ai.util._sandbox.docker.compose import compose_ps


@dataclass(frozen=True)
class Settings:
    compose: str
    run_id: str
    evidence_root: Path
    backend: str
    backend_options: Mapping[str, Any]


@dataclass(frozen=True)
class Binding:
    run_id: str
    sample_id: str | int
    epoch: int
    eval_id: str
    project: str


@dataclass(frozen=True)
class ContainerIdentity:
    container_id: str
    host_id: str
    host_pid: int


def is_framework_identity_probe(cmd, *, marked):
    # Exact read-only Inspect housekeeping, never an arbitrary framework shell.
    expected = ['/bin/sh', '-c',
        'inspect_image_path=${PATH-}\nPATH=/usr/sbin:/usr/bin:/sbin:/bin\nexport PATH\nunset CDPATH\n'
        'while read k v; do case "$k" in Uid:|CapEff:) echo "$k $v";; esac; done < /proc/self/status; '
        'if [ -e /proc/self/setgroups ]; then read s < /proc/self/setgroups; else s=allow; fi; echo "setgroups: $s"', 'sh']
    return marked is True and cmd == expected


class Controller(Protocol):
    async def start(self, containers: Mapping[str, str]) -> Mapping[str, ContainerIdentity]: ...
    async def snapshot(self, *, complete: bool) -> None: ...
    async def stop(self, *, interrupted: bool) -> None: ...


def _settings(config) -> Settings:
    if version("inspect-ai") != "0.3.297":
        raise RuntimeError("agentsight provider requires inspect-ai==0.3.297 private APIs")
    if not isinstance(config, str):
        raise ValueError("agentsight requires an operator-owned JSON config path")
    path = Path(config).resolve()
    if path.stat().st_size > 65536:
        raise ValueError("agentsight config exceeds 64 KiB")
    data = json.loads(path.read_text())
    compose = (path.parent / data["compose"]).resolve()
    document = yaml.safe_load(compose.read_text())
    allowed = {"image", "build", "command", "entrypoint", "environment", "working_dir", "user",
               "read_only", "init", "healthcheck", "depends_on", "labels", "x-default", "x-local",
               "restart", "stop_grace_period", "mem_limit", "cpus", "pids_limit", "network_mode"}
    if not isinstance(document, dict) or set(document) - {"services", "version"} or not document.get("services"):
        raise ValueError("agentsight supports ordinary services only; no external sensor in agent Compose")
    for service in document["services"].values():
        if not isinstance(service, dict) or set(service) - allowed:
            raise ValueError("agentsight supports ordinary services only; mounts/privileges/network namespaces forbidden")
        if "network_mode" in service and service["network_mode"] != "none":
            raise ValueError("only network_mode: none is permitted; host/shared namespaces forbidden")
    evidence = (path.parent / data["evidence_root"]).resolve()
    if not data["run_id"] or not data["backend"]:
        raise ValueError("explicit run_id and live backend module required")
    return Settings(str(compose), data["run_id"], evidence, data["backend"], data.get("backend_options", {}))


@dataclass
class _Session:
    controller: Controller
    binding: Binding
    stopped: bool = False
    failed: bool = False
    lock: Any = field(default_factory=anyio.Lock)

    async def stop(self, *, interrupted):
        if not self.stopped:
            await self.controller.stop(interrupted=interrupted)
            self.stopped = True


async def _cleanup(actions, original=None):
    """Try every teardown action under bounded shielding; keep primary errors."""
    error = original
    for action in actions:
        try:
            with anyio.fail_after(30, shield=True):
                await action()
        except BaseException as secondary:
            if error is None:
                error = secondary
            else:
                error.add_note(f"agentsight cleanup failure: {type(secondary).__name__}: {secondary}")
                logging.getLogger(__name__).error("agentsight cleanup failed", exc_info=secondary)
    if original is None and error is not None:
        raise error


@sandboxenv(name="agentsight")
class AgentSightSandboxEnvironment(Docker):
    _sessions: dict[tuple[str, str], list[_Session]] = {}

    @classmethod
    def config_files(cls):
        return ["agentsight.json"]

    @classmethod
    def is_docker_compatible(cls):
        return False  # config is our JSON envelope, not Compose itself

    @classmethod
    async def task_init_environment(cls, config, metadata):
        return await Docker.task_init_environment(_settings(config).compose, metadata)

    @classmethod
    async def task_init(cls, task_name, config):
        settings = _settings(config)
        backend = importlib.import_module(settings.backend)
        await backend.check(settings)  # unavailable must fail before Docker creation
        await Docker.task_init(task_name, settings.compose)

    @classmethod
    async def sample_init(cls, task_name, config, metadata):
        settings = _settings(config)
        active = sample_active()
        if active is None or metadata.get("evidence_run_id") != settings.run_id:
            raise RuntimeError("agentsight requires active sample and matching trusted evidence_run_id")
        environments = await Docker.sample_init(task_name, settings.compose, metadata)
        session = None
        try:
            project = next(iter(environments.values())).as_type(Docker)._project
            if (type(project.sample_id), project.sample_id, project.epoch) != (type(active.sample.id), active.sample.id, active.epoch):
                raise RuntimeError("Docker project sample binding mismatch")
            binding = Binding(settings.run_id, active.sample.id, active.epoch, active.eval_id, project.name)
            controller = importlib.import_module(settings.backend).create_controller(settings, binding)
            session = _Session(controller, binding)
            cls._sessions.setdefault((task_name, str(config)), []).append(session)
            entries = await compose_ps(project)
            containers = {entry["Service"]: entry["ID"] for entry in entries if entry["Service"] in environments}
            if set(containers) != set(environments) or len(containers) != len(entries):
                raise RuntimeError("ambiguous/missing sample container identities")
            identities = await controller.start(containers)
            if set(identities) != set(environments):
                raise RuntimeError("capture backend did not identify every sandbox environment")
            for name, identity in identities.items():
                if identity.container_id != containers[name] or not identity.host_id or type(identity.host_pid) is not int or identity.host_pid <= 0:
                    raise RuntimeError("capture backend returned invalid container/host identity")
            return {name: cls(environment, session) for name, environment in environments.items()}
        except BaseException as error:
            actions = [] if session is None else [lambda: session.stop(interrupted=True)]
            actions.append(lambda: Docker.sample_cleanup(task_name, settings.compose, environments, False))
            await _cleanup(actions, error)
            raise

    def __init__(self, environment: Docker, session: _Session):
        super().__init__(environment._service, environment._project, environment._working_dir)
        self._capture = session

    async def exec(self, cmd, input=None, cwd=None, env=None, user=None, timeout=None,
                   timeout_retry=True, concurrency=True):
        try:
            from inspect_ai.util._sandbox._framework_operation import in_framework_sandbox_operation
            framework_marked = in_framework_sandbox_operation()
        except ImportError:
            framework_marked = False
        if is_framework_identity_probe(cmd, marked=framework_marked):
            return await super().exec(cmd, input, cwd, env, user, timeout, timeout_retry, concurrency)
        session = self._capture
        async with session.lock:
            if session.failed or session.stopped:
                raise RuntimeError("agentsight capture is no longer available; refusing unmonitored exec")
            try:
                if getattr(session.controller, 'exec_scoped', False):
                    from .live import current_tool_binding
                    call_id, execution_id = current_tool_binding()
                    return await session.controller.execute(
                        super().exec, cmd, tool_call_id=call_id, execution_id=execution_id,
                        options=dict(input=input, cwd=cwd, env=env, user=user, timeout=timeout,
                                     timeout_retry=timeout_retry, concurrency=concurrency))
                result = await super().exec(cmd, input, cwd, env, user, timeout, timeout_retry, concurrency)
                await session.controller.snapshot(complete=True)
                return result
            except BaseException as error:
                logging.getLogger(__name__).error("AgentSight execution failed: %r", error)
                session.failed = True
                await _cleanup([
                    lambda: session.controller.snapshot(complete=False),
                    lambda: session.stop(interrupted=True)], error)
                raise

    @classmethod
    async def sample_cleanup(cls, task_name, config, environments, interrupted):
        session = next(iter(environments.values())).as_type(cls)._capture
        await _cleanup([
            lambda: session.stop(interrupted=interrupted or session.failed),
            lambda: Docker.sample_cleanup(task_name, _settings(config).compose, environments, interrupted)])

    @classmethod
    async def task_cleanup(cls, task_name, config, cleanup):
        sessions = cls._sessions.get((task_name, str(config)), [])
        actions = [lambda s=s: s.stop(interrupted=True) for s in sessions if not s.stopped]
        actions.append(lambda: Docker.task_cleanup(task_name, _settings(config).compose, cleanup))
        await _cleanup(actions)
        cls._sessions.pop((task_name, str(config)), None)
