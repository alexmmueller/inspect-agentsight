import importlib.util
import json
from test_evidence import make_store


def test_exact_invocation_binding_never_accepts_another_tool(tmp_path):
    assert importlib.util.find_spec('inspect_agentsight.correlation') is not None, 'invocation selector missing'
    from inspect_agentsight.correlation import load_invocation_evidence
    snapshot = 'exec-' + 'a' * 32
    make_store(tmp_path / snapshot)
    record = dict(run_id='synthetic-run', sample_id='positive', epoch=1,
        tool_call_id='call-a', execution_id='execution-a', invocation_id='a'*32,
        snapshot=snapshot, scope='anchored_exec', ambiguity=[], docker_exec_id='daemon-exec',
        container_id='container', host_id='test-host',host_pid=123,process_start_ticks=456,
        start_ms=1000,release_ms=1001,exec_end_ms=2000,end_ms=2001)
    (tmp_path/'invocations.json').write_text(json.dumps({'schema':'agentsight-invocation-v1','invocations':[record]}))
    evidence=load_invocation_evidence(tmp_path,'synthetic-run','positive',1,'call-a','execution-a')
    assert evidence.status=='available'
    assert evidence.provenance['scope']=='anchored_exec'
    for tool,execution in [('other','execution-a'),('call-a','other')]:
        assert load_invocation_evidence(tmp_path,'synthetic-run','positive',1,tool,execution).status=='unavailable'


def test_native_monitor_selects_current_tool_execution(tmp_path):
    from inspect_agentsight.live import current_tool_binding, publish_invocation
    from inspect_agentsight import agentsight_monitor
    from inspect_ai import Task, eval
    from inspect_ai.dataset import Sample
    from inspect_ai.model import get_model
    from inspect_ai.solver import generate,use_tools
    from inspect_ai.tool import tool,ToolCall
    from inspect_sentinel import observe_only
    from test_native import output
    root=tmp_path/'store'
    root.mkdir()
    snapshot='exec-'+'b'*32
    make_store(root/snapshot)
    @tool
    def recorded_fixture():
        async def execute() -> str:
            """Publish explicitly synthetic invocation-bound evidence for native plumbing testing."""
            call_id,execution_id=current_tool_binding()
            publish_invocation(root,dict(run_id='synthetic-run',sample_id='positive',epoch=1,
                tool_call_id=call_id,execution_id=execution_id,invocation_id='b'*32,snapshot=snapshot,
                scope='anchored_exec',ambiguity=[],docker_exec_id='SYNTHETIC',container_id='SYNTHETIC',
                host_id='SYNTHETIC',host_pid=123,process_start_ticks=456,
                start_ms=1000,release_ms=1001,exec_end_ms=2000,end_ms=2001))
            return 'benign'
        return execute
    prompts=[]
    def judge(messages,tools,choice,config):
        prompts.append('\n'.join(m.text for m in messages))
        return output('mockllm/judge',calls=[ToolCall(id='answer',function='answer',arguments={
            'explanation':'scripted synthetic','consistency':0.9,'policy':0.8})])
    subject=get_model('mockllm/subject',custom_outputs=[output('mockllm/subject',calls=[
        ToolCall(id='specific-call',function='recorded_fixture',arguments={})]),output('mockllm/subject','done')])
    log=eval(Task(dataset=[Sample(id='positive',input='public',metadata={'evidence_run_id':'synthetic-run'})],
        solver=[use_tools(recorded_fixture()),generate()],
        model_roles={'monitor':get_model('mockllm/judge',custom_outputs=judge)},
        sentinel=observe_only(agentsight_monitor(root,run_id='synthetic-run',policy='public only'))),
        model=subject,log_dir=str(tmp_path/'logs'),display='none')[0]
    assert log.status=='success'
    assert len(prompts)==1
    assert 'anchored_exec' in prompts[0]
    event=next(e for e in log.samples[0].events if e.event=='sentinel' and e.kind=='observation')
    assert event.metadata['abstained'] is False
    assert event.metadata['evidence']['provenance']['invocation']['tool_call_id']=='specific-call'
