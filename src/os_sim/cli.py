import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path
from .config import Config
from .core import SimulationEngine
from .workload import WorkloadLoader


def build_parser():
    parser = argparse.ArgumentParser(description='Simulador didatico de SO')
    parser.add_argument('--workload', help='JSON da carga')
    parser.add_argument('--interactive', action='store_true', help='terminal interativo')
    parser.add_argument('--no-open', action='store_true', help='nao abre o navegador')
    defaults = Config()
    choices = {'scheduler': ['fcfs','rr','priority','aging'], 'page_policy': ['fifo','lru','clock'],
               'disk_policy': ['fcfs','sstf','scan']}
    for key, default in asdict(defaults).items():
        flag = '--' + key.replace('_', '-')
        if type(default) is bool:
            parser.add_argument(flag, action='store_true', default=default)
        elif key in choices:
            parser.add_argument(flag, choices=choices[key], default=default)
        else:
            parser.add_argument(flag, type=int, default=default)
    parser.add_argument('--log', type=Path, help='exporta JSONL')
    parser.add_argument('--metrics', type=Path, help='exporta JSON')
    parser.add_argument('--html', type=Path, help='exporta interface grafica interativa offline')
    parser.add_argument('--quiet', action='store_true', help='nao imprime eventos')
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        c = Config(**{key: getattr(args, key) for key in asdict(Config())})
        if args.interactive:
            from .interactive import InteractiveShell
            return InteractiveShell(config=c, workload=args.workload, no_open=args.no_open).cmdloop() or 0
        if not args.workload:
            raise ValueError('--workload is required unless --interactive is used')
        engine = SimulationEngine(WorkloadLoader().load(args.workload), config=c, capture=args.html is not None)
        report = engine.run()
        records = [asdict(r) for r in engine.get_records()]
        outputs = [p.resolve() for p in (args.log,args.metrics,args.html) if p is not None]
        if len(outputs) != len(set(outputs)) or Path(args.workload).resolve() in outputs:
            raise ValueError('output paths must be distinct and cannot overwrite workload')
        for p in (args.log,args.metrics,args.html):
            if p is not None:
                p.parent.mkdir(parents=True, exist_ok=True)
        if args.log:
            args.log.write_text(''.join(json.dumps(r, ensure_ascii=False)+'\n' for r in records), encoding='utf-8')
        if args.metrics:
            args.metrics.write_text(json.dumps(report, indent=2, ensure_ascii=False)+'\n', encoding='utf-8')
        if args.html:
            from .viewer import export_html
            export_html(engine, args.html)
            if not args.no_open:
                import webbrowser
                if not webbrowser.open(args.html.resolve().as_uri()):
                    print('aviso: navegador nao disponivel', file=sys.stderr)
        print(f'scheduler={c.scheduler} workload={args.workload}')
        if not args.quiet:
            for r in engine.get_records():
                p = f' process={r.process_id}' if r.process_id is not None else ''
                t = f' thread={r.thread_id}' if r.thread_id is not None else ''
                print(f'[t={r.time}] {r.event_type.value}{p}{t} | {r.description}')
        for path in outputs:
            print(f'arquivo gerado: {path}')
        print(f'final_clock={engine.clock.now}')
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return 0
    except (OSError, ValueError, TypeError, KeyError) as exc:
        print(f'error: {exc}', file=sys.stderr)
        return 2
