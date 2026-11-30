"""Persistent command shell over the simulated engine (never the host filesystem for FS commands)."""
import cmd
import json
import posixpath
import shlex
import webbrowser
from dataclasses import asdict, replace
from pathlib import Path

from .config import Config
from .core import SimulationEngine
from .domain import Operation, OperationType
from .workload import WorkloadLoader
from .viewer import export_html


class InteractiveShell(cmd.Cmd):
    intro = 'Simulador interativo. Digite help para comandos.'
    prompt = 'os-sim> '

    def __init__(self, config=None, workload=None, no_open=False, **kwargs):
        super().__init__(**kwargs)
        self.config = config or Config()
        self.no_open = no_open
        self.data = {'processes': []}
        self.engine = None
        self._dirty = False
        self.cwd = '/'
        if workload:
            self.do_load(str(workload))

    def onecmd(self, line):
        try:
            return super().onecmd(line)
        except (ValueError, TypeError, KeyError, IndexError, OSError, RuntimeError) as exc:
            self.stdout.write(f'erro: {exc}\n')

    def emptyline(self):
        pass

    def default(self, line):
        self.stdout.write('comando desconhecido; use help\n')

    def out(self, value):
        self.stdout.write(json.dumps(value, ensure_ascii=False, indent=2, default=str) + '\n')

    def args(self, arg, minimum=0, maximum=None):
        parts = shlex.split(arg, posix=True)
        if len(parts) < minimum or (maximum is not None and len(parts) > maximum):
            raise ValueError('argumentos inválidos; consulte help')
        return parts

    def editable(self):
        if self.engine and self.engine._ran:
            raise ValueError('use reset antes de editar a carga ou configuração')
        self._dirty = True

    def ensure(self, start=False):
        if self.engine is None or self._dirty:
            try:
                processes = WorkloadLoader()._build_processes(self.data) if self.data['processes'] else []
            except ValueError:
                if start:
                    raise
                processes = []
            new = SimulationEngine(processes, config=self.config, capture=True, allow_empty=True)
            if self.engine is not None:
                old = self.engine
                if old.session_pcb.process_id in {p.process_id for p in processes}:
                    raise ValueError('identificador reservado para a sessão; use outro ID')
                fs_fields = ('block_size', 'disk_blocks', 'cache_blocks', 'journal')
                if all(getattr(old.config, key) == getattr(self.config, key) for key in fs_fields):
                    new.fs, new.session_pcb = old.fs, old.session_pcb
                new._records, new.snapshots = old._records, old.snapshots
            self.engine = new
            self._dirty = False
        elif start and self.data['processes'] and not self.engine.processes:
            WorkloadLoader()._build_processes(self.data)
        return self.engine

    def do_load(self, arg):
        """load CAMINHO: carregar carga JSON antes de executar."""
        path, = self.args(arg, 1, 1)
        data = json.loads(Path(path).read_text(encoding='utf-8'))
        WorkloadLoader()._build_processes(data)
        if self.engine and any(p['id'] == self.engine.session_pcb.process_id for p in data['processes']):
            raise ValueError('identificador reservado para a sessão; use outro ID')
        self.editable()
        self.data = data
        self.stdout.write('carga carregada\n')

    def do_config(self, arg):
        """config [CHAVE VALOR]: consultar ou alterar configuração antes da execução."""
        a = self.args(arg, 0, 2)
        if not a:
            return self.out(asdict(self.config))
        if len(a) != 2 or a[0] not in asdict(self.config):
            raise ValueError('use config CHAVE VALOR')
        old = getattr(self.config, a[0])
        if type(old) is bool:
            if a[1].lower() not in ('true', 'false', '1', '0'):
                raise ValueError('valor booleano: true ou false')
            value = a[1].lower() in ('true', '1')
        else:
            value = int(a[1]) if type(old) is int else a[1]
        config = replace(self.config, **{a[0]: value})
        if (self.engine and a[0] in ('block_size', 'disk_blocks', 'cache_blocks', 'journal')
                and value != old and self.engine.get_records()):
            raise ValueError('alteração do sistema de arquivos exige reset')
        self.editable()
        self.config = config

    def do_process(self, arg):
        """process ID CHEGADA PRIORIDADE: adicionar processo à carga."""
        pid, arrival, priority = self.args(arg, 3, 3)
        if (not pid.strip() or any(p['id'] == pid for p in self.data['processes'])
                or (self.engine and pid == self.engine.session_pcb.process_id)):
            raise ValueError('identificador de processo inválido ou duplicado')
        arrival, priority = int(arrival), int(priority)
        if arrival < 0:
            raise ValueError('chegada deve ser não negativa')
        self.editable()
        self.data['processes'].append({'id': pid, 'arrival_time': arrival, 'priority': priority, 'threads': []})

    def do_thread(self, arg):
        """thread PID TID: adicionar thread a um processo."""
        pid, tid = self.args(arg, 2, 2)
        if not tid.strip() or any(t['id'] == tid for p in self.data['processes'] for t in p['threads']):
            raise ValueError('identificador de thread inválido ou duplicado')
        process = next((p for p in self.data['processes'] if p['id'] == pid), None)
        if process is None:
            raise ValueError('processo inexistente')
        self.editable()
        process['threads'].append({'id': tid, 'bursts': []})

    def do_op(self, arg):
        """op PID TID CPU DURAÇÃO | MEM ENDEREÇO | IO block|char true|false [TRILHA] | FS JSON."""
        a = self.args(arg, 4)
        pid, tid, kind = a[:3]
        thread = next((t for p in self.data['processes'] if p['id'] == pid for t in p['threads'] if t['id'] == tid), None)
        if thread is None:
            raise ValueError('thread inexistente')
        x = a[3:]
        if kind.upper() == 'CPU' and len(x) == 1:
            op = {'type': 'CPU', 'duration': int(x[0])}
        elif kind.upper() == 'MEM' and len(x) == 1:
            op = {'type': 'MEM', 'address': int(x[0])}
        elif kind.upper() == 'IO' and len(x) in (2, 3) and x[1].lower() in ('true', 'false'):
            op = {'type': 'IO', 'device': x[0], 'blocking': x[1].lower() == 'true'}
            if len(x) == 3:
                op['track'] = int(x[2])
        elif kind.upper() == 'FS' and len(x) == 1:
            op = {'type': 'FS', **json.loads(x[0])}
        else:
            raise ValueError('operação inválida; consulte help op')
        WorkloadLoader()._operation(op, 'op')
        self.editable()
        thread['bursts'].append(op)

    def do_export(self, arg):
        """export CAMINHO: validar e salvar carga reproduzível em JSON."""
        path, = self.args(arg, 1, 1)
        WorkloadLoader()._build_processes(self.data)
        target = Path(path).resolve()
        target.write_text(json.dumps(self.data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        self.stdout.write(f'carga gerada: {target}\n')

    def do_run(self, arg):
        """run: executar eventos restantes."""
        self.args(arg, 0, 0)
        e = self.ensure(start=True)
        self.out(e.report() if e.finished else e.run())

    def do_step(self, arg):
        """step: executar próximo evento agendado."""
        self.args(arg, 0, 0)
        e = self.ensure(start=True)
        event = e.step()
        self.stdout.write(f'{event.type.value if event else "fim"} t={e.clock.now}\n')

    def do_until(self, arg):
        """until TEMPO: executar eventos até o tempo inclusive."""
        t, = self.args(arg, 1, 1)
        target = int(t)
        if target < 0:
            raise ValueError('tempo deve ser não negativo')
        self.ensure(start=True).until(target)
        self.stdout.write(f'clock={self.engine.clock.now}\n')

    def do_ps(self, arg):
        """ps: listar processos."""
        self.args(arg, 0, 0)
        self.out([{'pid': p.process_id, 'state': p.state.value} for p in self.ensure().processes])

    def do_threads(self, arg):
        """threads: listar threads."""
        self.args(arg, 0, 0)
        self.out([{'pid': p.process_id, 'tid': t.thread_id, 'state': t.state.value} for p in self.ensure().processes for t in p.threads])

    def do_mem(self, arg):
        """mem: mostrar tabelas de páginas e molduras."""
        self.args(arg, 0, 0)
        e = self.ensure()
        self.out({'policy': e.config.page_policy, 'frames': [asdict(f) if f else None for f in e.memory.frames], 'pages': {p: {n: asdict(v) for n, v in table.entries.items()} for p, table in e.memory.tables.items()}})

    def do_queues(self, arg):
        """queues: mostrar filas de prontos e do paginador."""
        self.args(arg, 0, 0)
        e = self.ensure()
        self.out({'ready': [f'{t.process_id}/{t.thread_id}' for t in e.scheduler.waiting()], 'pager': [asdict(r) for r in e.memory.queue]})

    def do_devices(self, arg):
        """devices: mostrar requisições ativas e pendentes."""
        self.args(arg, 0, 0)
        self.out({name: {'active': asdict(d.active) if d.active else None, 'queue': [asdict(r) for r in d.queue]} for name, d in self.ensure().devices.items()})

    def do_metrics(self, arg):
        """metrics: mostrar métricas acumuladas."""
        self.args(arg, 0, 0)
        self.out(self.ensure().report())

    def do_gui(self, arg):
        """gui [CAMINHO]: gerar e abrir replay do histórico atual."""
        a = self.args(arg, 0, 1)
        path = Path(a[0] if a else 'replay.html').resolve()
        e = self.ensure()
        path.parent.mkdir(parents=True, exist_ok=True)
        export_html(e, path)
        self.stdout.write(f'replay gerado: {path}\n')
        if not self.no_open and not webbrowser.open(path.as_uri()):
            self.stdout.write('aviso: navegador não disponível\n')

    def do_reset(self, arg):
        """reset: descartar estado e reiniciar cenário atual."""
        self.args(arg, 0, 0)
        self.engine = None
        self._dirty = False
        self.cwd = '/'
        self.stdout.write('cenário reiniciado\n')

    def do_exit(self, arg):
        """exit: encerrar terminal."""
        self.args(arg, 0, 0)
        return True

    def do_EOF(self, arg):
        self.stdout.write('\n')
        return True

    def path(self, name):
        return posixpath.normpath(posixpath.join(self.cwd, name))

    def fs(self, action, **kwargs):
        return self.ensure().interactive_file(Operation(OperationType.FS, action=action, **kwargs))

    def do_pwd(self, arg):
        """pwd: mostrar diretório simulado atual."""
        self.args(arg, 0, 0)
        self.stdout.write(self.cwd + '\n')

    def do_ls(self, arg):
        """ls [CAMINHO]: listar diretório simulado."""
        a = self.args(arg, 0, 1)
        self.out(self.fs('list', path=self.path(a[0] if a else '.')))

    def do_cd(self, arg):
        """cd CAMINHO: alterar diretório simulado."""
        name, = self.args(arg, 1, 1)
        path = self.path(name)
        self.fs('list', path=path)
        self.cwd = path

    def do_mkdir(self, arg):
        """mkdir CAMINHO [PERMISSÕES]: criar diretório simulado."""
        a = self.args(arg, 1, 2)
        self.out(self.fs('mkdir', path=self.path(a[0]), permissions=a[1] if len(a) > 1 else 'rw'))

    def do_touch(self, arg):
        """touch CAMINHO [PERMISSÕES]: criar arquivo simulado."""
        a = self.args(arg, 1, 2)
        self.out(self.fs('create', path=self.path(a[0]), permissions=a[1] if len(a) > 1 else 'rw'))

    def do_open(self, arg):
        """open CAMINHO ALIAS [r|w|rw]: abrir descritor simulado."""
        a = self.args(arg, 2, 3)
        self.out(self.fs('open', path=self.path(a[0]), fd=a[1], mode=a[2] if len(a) > 2 else 'r'))

    def do_read(self, arg):
        """read ALIAS [TAMANHO]: ler a partir do cursor do descritor."""
        a = self.args(arg, 1, 2)
        size = int(a[1]) if len(a) > 1 else 0
        if size < 0:
            raise ValueError('tamanho deve ser não negativo')
        self.out(self.fs('read', fd=a[0], size=size))

    def do_write(self, arg):
        """write ALIAS TEXTO: escrever no descritor; use aspas para espaços."""
        alias, data = self.args(arg, 2, 2)
        self.out(self.fs('write', fd=alias, data=data))

    def do_close(self, arg):
        """close ALIAS: fechar descritor."""
        alias, = self.args(arg, 1, 1)
        self.out(self.fs('close', fd=alias))

    def do_cat(self, arg):
        """cat CAMINHO: abrir, ler e fechar arquivo simulado."""
        name, = self.args(arg, 1, 1)
        e = self.ensure()
        alias = '__cat__'
        while alias in e.session_pcb.file_aliases:
            alias += '_'
        self.fs('open', path=self.path(name), fd=alias, mode='r')
        try:
            self.out(self.fs('read', fd=alias))
        finally:
            self.fs('close', fd=alias)

    def do_rm(self, arg):
        """rm CAMINHO: remover arquivo ou diretório vazio simulado."""
        name, = self.args(arg, 1, 1)
        self.out(self.fs('remove', path=self.path(name)))
