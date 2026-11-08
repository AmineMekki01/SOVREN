from app.domains.agents.services.analysis_activity import analysis_activity, with_analysis_history


def test_analysis_evidence_never_forwards_injected_urls_or_unknown_arguments():
    payload = analysis_activity('call-1', {
        'code': 'print(df.shape)', 'task': 'Count uploaded records',
        'dataframe_refs': [{'url': 'https://bucket.example/data?signature=private'}],
        'connector_password': 'private', 'result_ids': ['result-1'],
    })
    assert payload['id'] == 'analysis:call-1'
    assert payload['status'] == 'running'
    assert payload['tool_input'] == {
        'code': 'print(df.shape)', 'task': 'Count uploaded records', 'result_ids': ['result-1'],
    }
    assert 'private' not in str(payload)
    assert 'output' not in payload
    assert 'approval' not in payload
    assert 'cwd' not in payload


def test_returned_output_and_truncation_are_distinct_from_successful_verification():
    payload = analysis_activity('call', {'code': 'x' * 25000}, result='y' * 17000,
                                duration_ms=12, charts={'chart-1': {}},
                                files=[{'filename': 'records.csv', 'url': 'private'}])
    assert payload['status'] == 'completed'
    assert payload['input_truncated'] and payload['truncated']
    assert len(payload['tool_input']['code']) < 24100
    assert len(payload['output']) < 16100
    assert payload['data_files'] == ['records.csv']
    assert payload['chart_ids'] == ['chart-1']
    assert 'private' not in str(payload)
    assert analysis_activity('call', {}, result='Execution failed: missing column')['status'] == 'failed'


def test_credentials_are_redacted_and_the_user_is_told():
    payload = analysis_activity('call', {
        'code': 'password="sample-secret"\nprint("https://host.example/file?token=private")',
    }, result='Authorization: Bearer SAMPLE_TOKEN_1234')
    assert payload['redacted'] is True
    assert 'sample-secret' not in str(payload)
    assert 'private' not in str(payload)
    assert 'SAMPLE_TOKEN_1234' not in str(payload)


def test_legacy_history_keeps_distinct_calls_and_does_not_duplicate_public_events():
    rows = [
        {'tool': 'execute_code', 'tool_call_id': 'one', 'args': {'code': 'print(1)'}, 'result': '1'},
        {'tool': 'execute_code', 'tool_call_id': 'two', 'args': {'code': 'print(2)'}, 'result': '2'},
        {'activity': analysis_activity('one', {'code': 'print(1)'}, result='1')},
        {'tool': 'unknown_connector', 'args': {'password': 'private'}, 'result': 'private'},
    ]
    restored = with_analysis_history(rows)
    public = [row['activity'] for row in restored if 'activity' in row]
    assert [row['id'] for row in public] == ['analysis:one', 'analysis:two']
    assert public[-1]['output'] == '2'
    assert len(rows) == 4  # No mutation of persisted raw logs.
    assert with_analysis_history(restored) == restored


def test_missing_legacy_ids_do_not_overwrite_other_analysis_actions():
    public = with_analysis_history([
        {'tool': 'execute_code', 'args': {'code': 'print(1)'}},
        {'tool': 'execute_code', 'args': {'code': 'print(2)'}},
    ])
    ids = [row['activity']['id'] for row in public if 'activity' in row]
    assert len(set(ids)) == 2


def test_saved_provenance_excludes_data_and_storage_locations():
    payload = analysis_activity('call', {'code': 'print(df.shape)'}, result='480', results=[{
        'id': 'result-1', 'label': 'Ticket counts', 'description': 'All source rows',
        'code_sha256': 'abcd', 'data': {'sensitive': 'private-data'},
        'files': [{'id': 'file-1', 'version': '1234', 's3_key': 'private-storage'}],
    }])
    assert payload['saved_results'][0]['files'] == [{'id': 'file-1', 'version': '1234'}]
    assert payload['saved_results'][0]['id'] == 'result-1'
    assert 'private-data' not in str(payload)
    assert 'private-storage' not in str(payload)
    assert 'duration_ms' not in payload
