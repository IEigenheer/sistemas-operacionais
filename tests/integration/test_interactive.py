import io
import json
from dataclasses import asdict
from pathlib import Path

from os_sim.cli import main
from os_sim.core import SimulationEngine
from os_sim.interactive import InteractiveShell
from os_sim.workload import WorkloadLoader

ROOT = Path(__file__).parents[2]
WORKLOAD = ROOT / 'workloads' / 'mixed.json'


def test_incremental_matches_batch():
    batch = SimulationEngine(WorkloadLoader().load(WORKLOAD), capture=True)
    expected = batch.run()
    stepped = SimulationEngine(WorkloadLoader().load(WORKLOAD), capture=True)
    stepped.until(0)
    while not stepped.finished:
        stepped.step()
    assert stepped.report() == expected
    assert stepped.get_records() == batch.get_records()
    assert stepped.snapshots == batch.snapshots
    assert stepped.cpu_intervals == batch.cpu_intervals


def test_browser_open_and_suppression(tmp_path, monkeypatch, capsys):
    opened = []
    monkeypatch.setattr('webbrowser.open', lambda url: opened.append(url) or True)
    html = tmp_path / 'visualização.html'
    args = ['--workload', str(WORKLOAD), '--html', str(html), '--quiet']
    assert main(args) == 0
    assert opened == [html.resolve().as_uri()]
    assert str(html.resolve()) in capsys.readouterr().out
    assert main(args + ['--no-open']) == 0
    assert len(opened) == 1


def test_shell_build_export_and_filesystem(tmp_path):
    output = io.StringIO()
    shell = InteractiveShell(stdout=output, no_open=True)
    for line in ['process P 2 1', 'thread P T', 'op P T CPU 2', 'op P T MEM 3',
                 'op P T IO char true', 'mkdir /dados', 'cd /dados', 'touch x',
                 'open x a rw', 'write a "olá mundo"', 'close a', 'cat x', 'ls',
                 'step', 'metrics', 'run', 'cat x']:
        shell.onecmd(line)
    assert 'erro:' not in output.getvalue()
    assert output.getvalue().count('olá mundo') == 2
    assert shell.engine.session_pcb.file_aliases == {}
    assert not (tmp_path / 'dados').exists()
    assert shell.engine.finished
    assert any(r.process_id == '<session>' and r.event_type.value == 'FS_WRITE' for r in shell.engine.get_records())
    destination = tmp_path / 'workload.json'
    shell.onecmd(f'export "{destination.as_posix()}"')
    assert len(WorkloadLoader().load(destination)) == 1
    assert json.loads(destination.read_text(encoding='utf-8')) == shell.data
    shell.onecmd('reset')
    assert shell.engine is None


def test_shell_invalid_commands_and_partial_report():
    output = io.StringIO()
    shell = InteractiveShell(stdout=output, no_open=True)
    shell.onecmd(f'load "{WORKLOAD.as_posix()}"')
    shell.onecmd('metrics')
    shell.onecmd('until -1')
    shell.onecmd('open /missing a')
    shell.onecmd('nonsense')
    assert 'erro:' in output.getvalue()
    assert 'comando desconhecido' in output.getvalue()
    assert shell.engine.report()['threads'][0]['finish'] is None


def test_session_files_permissions_journal_and_full_disk():
    from os_sim.config import Config
    out = io.StringIO()
    shell = InteractiveShell(config=Config(block_size=2, disk_blocks=1, cache_blocks=1, journal=True), stdout=out, no_open=True)
    for line in ['touch /file', 'open /file a rw', 'write a hi', 'write a xx', 'close a',
                 'cat /file', 'cat /file', 'touch /readonly r', 'open /readonly denied w']:
        shell.onecmd(line)
    assert 'disk full' in out.getvalue()
    assert 'open denied' in out.getvalue()
    assert out.getvalue().count('hi') >= 2
    assert shell.engine.fs.cache.hits >= 1
    assert sum(kind == 'COMMIT' for _, kind, _, _ in shell.engine.fs.journal.records) == 3
    assert len(shell.engine.fs.disk) == 1
    assert len(shell.engine.fs.open_table) == 0


def test_same_time_fs_is_ordered_and_partial_cpu_is_elapsed():
    from os_sim.domain import Operation, OperationType
    from os_sim.core import EventType
    data = {'processes': [
        {'id': 'P', 'arrival_time': 0, 'priority': 0, 'threads': [{'id': 'T', 'bursts': [{'type': 'CPU', 'duration': 10}]}]},
        {'id': 'Q', 'arrival_time': 5, 'priority': 0, 'threads': [{'id': 'U', 'bursts': [{'type': 'CPU', 'duration': 1}]}]},
    ]}
    engine = SimulationEngine(WorkloadLoader()._build_processes(data), capture=True)
    engine._start()  # Once execution starts, same-time workload events precede session events.
    engine.interactive_file(Operation(OperationType.FS, action='mkdir', path='/a'))
    records = engine.get_records()
    assert next(i for i, r in enumerate(records) if r.event_type is EventType.PROCESS_ARRIVAL) < next(i for i, r in enumerate(records) if r.event_type is EventType.FS_MKDIR)
    engine.until(5)
    report = engine.report()
    assert report['cpu_time'] == 5
    assert report['idle_time'] == 0
    assert report['threads'][0]['cpu'] == 5
    assert report['threads'][0]['finish'] is None


def test_partial_replay_without_workload(tmp_path):
    out = io.StringIO()
    shell = InteractiveShell(stdout=out, no_open=True)
    shell.onecmd('touch /x')
    html = tmp_path / 'replay.html'
    shell.onecmd(f'gui "{html.as_posix()}"')
    assert html.exists()
    assert 'não controla a simulação' in html.read_text(encoding='utf-8')
    assert 'erro:' not in out.getvalue()


def test_preparation_preserves_files_descriptors_and_does_not_run_workload():
    out = io.StringIO()
    shell = InteractiveShell(stdout=out, no_open=True)
    for line in ['ls', 'ps', 'mem', 'devices', 'invalid', 'until -1',
                 'mkdir /d', 'touch /d/f', 'open /d/f a rw', 'write a hello',
                 'process P1 0 1', 'thread P1 T1', 'op P1 T1 CPU 1', 'ls /d']:
        shell.onecmd(line)
    assert shell.data['processes'][0]['id'] == 'P1'
    assert shell.engine.clock.now == 0 and not shell.engine._ran
    assert not any(r.event_type.value == 'PROCESS_ARRIVAL' for r in shell.engine.get_records())
    assert 'a' in shell.engine.session_pcb.file_aliases
    shell.onecmd('write a !')
    shell.onecmd('close a')
    shell.onecmd('cat /d/f')
    assert 'hello!' in out.getvalue()
    shell.onecmd('run')
    assert shell.engine.finished
    shell.onecmd('reset')
    assert shell.engine is None and shell.cwd == '/'
    assert shell.data['processes'][0]['id'] == 'P1'
    shell.onecmd('ls /d')
    assert 'not found' in out.getvalue().lower()


def test_incompatible_fs_config_requires_reset_without_losing_resources():
    out = io.StringIO()
    shell = InteractiveShell(stdout=out, no_open=True)
    for line in ['touch /x', 'open /x a rw', 'config block_size 32', 'write a text']:
        shell.onecmd(line)
    assert 'exige reset' in out.getvalue()
    assert shell.config.block_size == 16
    assert 'a' in shell.engine.session_pcb.file_aliases
