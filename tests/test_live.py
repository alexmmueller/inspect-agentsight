"""Synthetic boundary tests; never run Docker or claim live capture."""
import importlib.util
import json
from types import SimpleNamespace
import anyio
import pytest


def test_exec_anchor_is_daemon_exec_pid_not_container_init():
    assert importlib.util.find_spec('inspect_agentsight.live') is not None, 'exec-scoped backend missing'
    from inspect_agentsight.live import validate_exec
    expected = ['/bin/sh', '-c', 'kill -STOP "$$"; exec "$@"', 'host-token', '/bin/echo', 'hello']
    detail = {'ID': 'exec-id', 'ContainerID': 'container-id', 'Running': True, 'Pid': 987,
              'ProcessConfig': {'entrypoint': expected[0], 'arguments': expected[1:]}}
    assert validate_exec(detail, 'container-id', expected) == 987
    detail['ProcessConfig']['arguments'][-1] = 'changed'
    with pytest.raises(RuntimeError, match='anchor'):
        validate_exec(detail, 'container-id', expected)


def test_readiness_requires_post_attach_clock_sync():
    from inspect_agentsight.live import clock_anchors
    assert clock_anchors('Starting trace\n{}\n') == {}
    raw = json.dumps({'source':'diagnostic','data': {'event':'CLOCK_SYNC','phase':'start','mono_ns':123,'wall_time_ns':456}})
    assert clock_anchors(raw)['start']['mono_ns'] == 123


def test_native_tool_context_has_exact_execution_id(tmp_path):
    from inspect_agentsight.live import current_tool_binding
    from inspect_ai import Task, eval
    from inspect_ai.dataset import Sample
    from inspect_ai.model import get_model
    from inspect_ai.solver import generate, use_tools
    from inspect_ai.tool import tool, ToolCall
    from test_native import output
    found=[]
    @tool
    def benign_context():
        async def execute() -> str:
            """Record native tool context only; no sensor or shell."""
            found.append(current_tool_binding())
            return 'ok'
        return execute
    subject=get_model('mockllm/context', custom_outputs=[
        output('mockllm/context', calls=[ToolCall(id='trusted-call',function='benign_context',arguments={})]),
        output('mockllm/context','done')])
    log=eval(Task(dataset=[Sample(input='benign')],solver=[use_tools(benign_context()),generate()]),
             model=subject,log_dir=str(tmp_path/'logs'),display='none')[0]
    assert log.status=='success'
    event=next(e for e in log.samples[0].events if e.event=='tool')
    assert found==[('trusted-call',event.execution_id)]
    assert event.execution_id
