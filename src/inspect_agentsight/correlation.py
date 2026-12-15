"""Select operator-side evidence for an actual native tool execution."""
import json
import os
import re
from pathlib import Path
from . import Evidence, _read, load_evidence


def matching_execution_id(step):
    from inspect_ai.log._transcript import transcript
    matches = [e for e in transcript().events if e.event == 'tool' and e.id == step.call.id
               and e.call_message_id == step.message_id]
    if len(matches) != 1 or not matches[0].execution_id:
        raise ValueError('native tool execution missing/ambiguous')
    return matches[0].execution_id


def load_invocation_evidence(root, run_id, sample_id, epoch, tool_call_id, execution_id):
    try:
        directory = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            index = json.loads(_read(directory, 'invocations.json'))
        finally:
            os.close(directory)
        if index['schema'] != 'agentsight-invocation-v1':
            raise ValueError('unsupported invocation sidecar')
        matches = [r for r in index['invocations'] if
                   r['run_id'] == run_id and type(r['sample_id']) is type(sample_id)
                   and r['sample_id'] == sample_id and r['epoch'] == epoch
                   and r['tool_call_id'] == tool_call_id and r['execution_id'] == execution_id]
        if len(matches) != 1:
            raise ValueError('exact invocation binding missing/ambiguous')
        record = matches[0]
        if (record['scope'] != 'anchored_exec' or record['ambiguity'] != [] or
                not re.fullmatch('[a-f0-9]{32}', record['invocation_id']) or
                record['snapshot'] != 'exec-' + record['invocation_id'] or
                any(not record.get(k) for k in ('docker_exec_id','container_id','host_id')) or
                any(type(record[k]) is not int or record[k] <= 0 for k in ('host_pid','process_start_ticks')) or
                not record['start_ms'] <= record['release_ms'] <= record['exec_end_ms'] <= record['end_ms']):
            raise ValueError('invalid/ambiguous process anchor or capture window')
        evidence = load_evidence(Path(root) / record['snapshot'], run_id, sample_id, epoch)
        if evidence.status != 'available':
            return evidence
        return Evidence('available', evidence.events, {**evidence.provenance,
                        'scope':'anchored_exec', 'invocation': record})
    except (OSError, ValueError, TypeError, KeyError) as error:
        return Evidence('unavailable', [], {'reason':str(error), 'scope':'anchored_exec'})
