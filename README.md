# Simulador didático de sistemas operacionais — entrega final

Disciplina de Sistemas Operacionais, Prof. Maurício Acconcia Dias. Integrantes: Isaac Loureiro Eigenheer (RA 115095) e Samuel Prado Costa (RA 115116).

Evolução da MA1 em Python: uma CPU lógica, processos/threads, escalonamento FCFS/RR/prioridades/aging, paginação FIFO/LRU/Clock, dispositivos FCFS/SSTF/SCAN, sistema de arquivos hierárquico com blocos encadeados, descritores locais e tabela global, cache LRU e journal de redo. A interface gráfica é um replay HTML interativo. Não é um SO de hardware: todos os recursos e tempos são simulados, sem processos ou threads reais para a lógica do escalonamento.

## Instalação e execução

Requisito: Python **3.12 ou superior**. O núcleo e a CLI dependem somente da biblioteca padrão; `pytest` é uma dependência de desenvolvimento. O gráfico funciona em navegador moderno, sem servidor. Os experimentos originais do artigo usaram Python 3.13.5. Na auditoria final, a suíte foi executada com Python 3.14.6 e pytest 9.1.1; o ambiente virtual existente contém pytest 9.2.0.

```bash
python -m venv .venv
# Linux/macOS:
source .venv/bin/activate
# Windows PowerShell (em vez do source):
# .venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
python -m os_sim --workload workloads/verification_fcfs.json --scheduler fcfs
python -m pytest -q
python -m compileall -q src
```

Resultado esperado: **90 testes aprovados**; a carga de verificação termina em `final_clock=7` e T1, T2 e T3 terminam em 4, 6 e 7. O comando `os-sim` é um alias instalado para `python -m os_sim`. Se quiser executar sem instalação, use `PYTHONPATH=src python -m os_sim ...` no Unix ou `$env:PYTHONPATH="src"` no PowerShell.

## Demonstração integrada (recomendada)

```bash
python -m os_sim --workload workloads/demo_replay.json --scheduler rr --quantum 3 --context-cost 1 --page-policy lru --frames 3 --disk-policy sstf --cache-blocks 4 --journal --log results/demo_replay.jsonl --metrics results/demo_replay.json --html results/demo_replay.html
```

O HTML abre automaticamente no navegador padrão; acrescente `--no-open` para apenas gerá-lo. O painel permite reproduzir/pausar a execução, avançar ou voltar por snapshot, procurar eventos, ver o Gantt de CPU, estados, fila de prontos, molduras, paginador e dispositivos. Ele apresenta o traço da execução selecionada; para mudar uma política ou carga, rode novamente a CLI. A interface não tem conexão de rede nem dependência JavaScript externa. Os snapshots são registrados depois de cada evento agendado (podem agrupar vários registros instantâneos do mesmo evento). Sem `--html`, não são guardados snapshots ou intervalos gráficos.

Com a configuração acima, espera-se clock final 79, CPU útil 32/79, 21 trocas de contexto, 7 faltas de página em 8 referências, 45 trilhas de deslocamento do disco, 3 acertos de cache, 3 commits de journal e 0 erros de arquivos. A carga realiza duas leituras do mesmo arquivo para demonstrar os acertos de cache. Os cartões mostram os valores acumulados no snapshot selecionado. A CLI sempre mostra as métricas; `--quiet` omite somente as linhas de eventos no console.

![Replay real do cenário integrado, no snapshot de clock 33](docs/replay.png)

## Terminal interativo

```bash
python -m os_sim --interactive
python -m os_sim --interactive --workload workloads/mixed.json --scheduler rr --no-open
```

Use `help` ou `help COMANDO` para consultar a sintaxe. Exemplo de construção e demonstração:

```text
process P1 0 1
thread P1 T1
op P1 T1 CPU 3
op P1 T1 MEM 67
op P1 T1 IO char true
op P1 T1 CPU 2
export carga.json
config frames 2
mkdir /dados
cd /dados
touch nota
open nota arquivo rw
write arquivo "ola mundo"
close arquivo
cat nota
step
ps
threads
mem
queues
devices
metrics
until 5
run
gui replay.html
reset
exit
```

`load CAMINHO` carrega uma carga; `process ID CHEGADA PRIORIDADE`, `thread PID TID` e `op` constroem cargas. `op` aceita CPU, MEM, IO e FS (para FS, forneça o objeto JSON entre aspas simples). Use aspas para argumentos com espaços; em caminhos Windows prefira barras `/`. `export` valida e salva a carga para `python -m os_sim --workload carga.json`. Configuração e carga só podem mudar antes de começar; `reset` descarta a execução e libera a edição. `step` processa um evento agendado; `until` inclui eventos no instante indicado sem adiantar o relógio vazio. As métricas parciais usam valores nulos para tempos ainda indisponíveis.

`pwd`, `ls`, `cd`, `mkdir`, `touch`, `open`, `read`, `write`, `close`, `cat` e `rm` acessam apenas arquivos simulados. `open CAMINHO ALIAS [r|w|rw]` cria descritor no PCB próprio da sessão; `read ALIAS [TAMANHO]` e `write ALIAS TEXTO` usam seu cursor. Operações de arquivos são eventos no relógio atual e podem processar antes eventos já agendados nesse instante. Elas não são incluídas na carga exportada. A sessão funciona sem carga: consultas e operações de arquivos anteriores ao início da carga preservam arquivos e descritores durante sua configuração. Consultas não processam eventos da carga. Depois de usar o sistema de arquivos, alterações de `block_size`, `disk_blocks`, `cache_blocks` ou `journal` exigem `reset`; o reset descarta arquivos e descritores simulados, mantém a carga e a configuração e retorna ao diretório raiz. O replay de `gui` apresenta histórico parcial ou concluído, nunca controle ao vivo. `load`, `export` e `gui` usam caminhos reais apenas para importação e exportação explícitas.

## Parâmetros

| Parâmetro | Padrão | Significado |
|---|---:|---|
| `--workload` | obrigatório no batch | Caminho do JSON externo |
| `--interactive` | desligado | Abre o terminal persistente |
| `--no-open` | desligado | Não abre o replay automaticamente |
| `--scheduler` | fcfs | fcfs, rr, priority, aging (menor número = maior prioridade) |
| `--quantum` | 3 | Limite de CPU útil por despacho RR; inteiro positivo |
| `--context-cost` | 0 | Custo lógico de cada despacho; inteiro não negativo |
| `--aging-interval` | 5 | Período que reduz em 1 a prioridade efetiva de quem aguarda |
| `--page-size` | 64 | Bytes por página e moldura |
| `--frames` | 3 | Número de molduras físicas |
| `--page-policy` | fifo | fifo, lru, clock |
| `--fault-time` | 4 | Tempo de serviço serializado de cada falta de página |
| `--block-time` | 5 | Tempo-base de serviço do disco |
| `--char-time` | 3 | Tempo de serviço do dispositivo de caractere |
| `--disk-policy` | fcfs | fcfs, sstf, scan (aplicada apenas ao dispositivo de bloco) |
| `--tracks` | 100 | Trilhas numeradas de 0 a tracks-1 |
| `--disk-head` | 50 | Posição inicial da cabeça do disco |
| `--seek-cost` | 1 | Custo por trilha percorrida (0 para serviço fixo) |
| `--block-size` | 16 | Bytes por bloco de arquivo |
| `--disk-blocks` | 64 | Capacidade em blocos do sistema de arquivos lógico |
| `--cache-blocks` | 0 | Capacidade do cache LRU de blocos; 0 desativa |
| `--journal` | desligado | Habilita journal de redo simplificado |
| `--seed` | 42 | Semente registrada; as cargas fornecidas não usam aleatoriedade |
| `--log` | — | Exporta eventos em JSONL |
| `--metrics` | — | Exporta métricas em JSON |
| `--html` | — | Gera replay interativo HTML |
| `--quiet` | desligado | Omite eventos no console, mantém métricas |

Todos os tempos são unidades lógicas inteiras. Geometria, quantum, tempos de serviço e aging precisam ser positivos; custo de contexto/seek, seed, posição inicial e cache podem ser zero. A posição inicial e as trilhas da carga devem estar na geometria configurada. Campos desconhecidos, tipos incorretos, IDs duplicados, valores inválidos e caminhos malformados produzem erro antes de gravar os resultados. Erros de operação de arquivo em tempo de simulação são registrados como `FS_ERROR` e a thread prossegue (como retorno de erro de uma chamada de sistema). A saída não pode sobrescrever a carga de entrada.

## Formato da carga JSON

O formato preserva o campo `bursts` da MA1 e o estende para operações. Cada processo possui `id`, `arrival_time` (>=0), `priority` (inteiro) e uma lista não vazia `threads`. Cada thread possui `id` único na carga e `bursts` não vazia contendo ao menos uma operação CPU. A ordem das listas é relevante para desempate. Não há necessidade de editar/recompilar o código para modificar a carga.

```json
{
  "processes": [
    {"id":"P1","arrival_time":0,"priority":2,"threads":[
      {"id":"T1","bursts":[
        {"type":"CPU","duration":2},
        {"type":"MEM","address":67},
        {"type":"IO","device":"char","blocking":false},
        {"type":"FS","action":"mkdir","path":"/dados"},
        {"type":"FS","action":"create","path":"/dados/a.txt","permissions":"rw"},
        {"type":"FS","action":"open","path":"/dados/a.txt","mode":"rw","fd":"a"},
        {"type":"FS","action":"write","fd":"a","data":"ola"},
        {"type":"FS","action":"close","fd":"a"},
        {"type":"CPU","duration":3}
      ]}
    ]}
  ]
}
```

| Tipo | Campos além de `type` | Semântica |
|---|---|---|
| CPU | `duration` inteiro >0 | Surto de CPU útil |
| MEM | `address` inteiro >=0 | Endereço lógico em bytes, espaço independente por processo |
| IO | `device`: `block` ou `char`; `blocking` booleano (padrão true); `track` inteiro >=0 (só block, padrão 0) | Solicitação ao dispositivo; conclusão gera interrupção |
| FS | `action` e campos abaixo | Operação síncrona de metadados/dados de custo lógico zero |

| Ação FS | Campos | Observações |
|---|---|---|
| `mkdir`, `create` | `path`, `permissions` (`r`, `w`, `rw`, ou `""`; padrão rw) | Pai deve existir e permitir escrita; cria diretório ou arquivo vazio |
| `open` | `path`, `fd`, `mode` (`r`, `w`, `rw`; padrão r) | `fd` é alias textual de um descritor numérico local (inicia em 3); não trunca |
| `read` | `fd`, `size` opcional (0 ou omitido = até EOF) | Lê bytes a partir do cursor e avança; log exibe UTF-8 com substituição de sequências parciais |
| `write` | `fd`, `data` string | Codifica UTF-8, escreve na posição atual sem truncar o restante, avança cursor |
| `close` | `fd` | Libera a associação local/global |
| `remove` | `path` | Rejeita arquivo aberto, raiz, objeto inexistente ou diretório não vazio |
| `list` | `path` | Lista nomes ordenados; requer diretório legível |

Caminhos absolutos, sem componentes `.` ou `..`. Diretórios requerem `r` para travessia/listagem e `w` no pai para alterar entradas. As permissões não distinguem usuários/grupos. Threads de um processo compartilham a tabela de descritores e aliases; processos distintos podem usar o mesmo alias ou número sem conflito. Aberturas distintas têm seus próprios cursores. Ao terminar o processo, descritores e molduras são liberados; os arquivos persistem dentro daquela simulação. A escrita não pode exceder a capacidade e não altera o arquivo em caso de disco cheio. A pilha lógica do TCB guarda a continuação de uma operação bloqueante e é esvaziada ao retornar. Os resultados assíncronos ficam no mailbox `TCB.io_results` indexado pelo ID da requisição; se a thread terminar antes, a entrega ainda é registrada, sem ressuscitá-la. A execução termina após drenar as requisições pendentes.

## Regras, métricas e limites

Veja [arquitetura](docs/ARQUITETURA.md), [UML](docs/DIAGRAMA_CLASSES.puml), [diagrama SVG](docs/DIAGRAMA_CLASSES.svg) e [artigo IEEE](docs/artigo_ieee.pdf). A política de prioridades e aging é **não preemptiva**: menor valor é mais prioritário, desempate por entrada na fila; aging usa `prioridade - floor((clock - entrada)/intervalo)`. O RR preempta quando esgota a CPU útil do quantum e ainda há operações a executar, inclusive ao atingir a fronteira de um surto. Cada restauração/despacho, incluindo o primeiro ou o retorno da mesma thread, conta como troca; seleção ocorre ao fim do custo, depois de eventos anteriores no mesmo clock. A fila de eventos ordena por `(tempo, sequência)`, e todos os eventos já agendados do mesmo instante são considerados antes de iniciar nova troca. Operações instantâneas ocorrem na ordem causal do evento que as desencadeia.

A memória usa substituição global; o endereço físico é `moldura * page_size + offset`, com `divmod(address,page_size)`. Cada referência conta apenas uma vez. Falta bloqueia a thread até a conclusão no paginador FCFS serializado, onde o acesso é satisfeito atomicamente. A página pode ser evictada antes do próximo despacho, mas a referência já foi atendida. A política Clock usa ponteiro circular e bit de referência; molduras livres têm preferência. O disco e o dispositivo de caractere têm filas independentes; custo do disco = tempo-base + distância * seek-cost. SCAN começa no sentido crescente e, se não houver requisição à frente, inclui o percurso até o extremo antes de inverter; não se move quando não há solicitações. O journal registra pós-imagens completas, commit lógico e replay apenas de transações confirmadas. Cache write-through, sem write-allocate. Arquivos não usam o dispositivo de bloco implicitamente; I/O físico é abstraído em operações IO explícitas. Cache/journal não acrescentam latência lógica, portanto são avaliados por acessos e recuperação, não por tempo real. Sem multiprocessamento, proteção de kernel, TLB, persistência física, sincronização de usuário ou recuperação física de falhas.

Métricas são calculadas do início em zero ao último evento (inclusive I/O não bloqueante pendente): retorno = término - chegada; espera por thread = soma dos intervalos READY (inclui troca antes do despacho); resposta = primeira utilização (despacho, inclusive operação instantânea) - chegada; CPU útil = soma de durações CPU / clock final; sobrecarga e ociosidade separadas; utilização de dispositivo = tempo ocupado / clock final; throughput = processos finalizados / clock final; falta = faltas/referências; trocas = quantidade de despachos e custo total. A espera de processo é o tempo em estado agregado READY, não a soma das esperas das threads; os resultados médios dos experimentos são por thread. Em todos os relatórios, proporções são frações entre 0 e 1.

## Cargas, testes e experimentos

| Arquivo em `workloads/` | Finalidade |
|---|---|
| `verification_fcfs.json` | MA1; FCFS sem troca: término 4, 6, 7 |
| `verification_io.json` | Duas threads, char bloqueante e não bloqueante; padrão: clock 7, dois interrupts |
| `verification_memory.json` | `--frames 1 --fault-time 2`: 4 referências, 3 faltas, 2 substituições, clock 8 |
| `verification_files.json` | Criar/listar/abrir/escrever/ler/fechar/remover; 1 erro proposital (leitura após fechamento) |
| `cpu_bound.json` | 5 processos CPU-bound, 46 unidades úteis |
| `io_bound.json` | 3 processos, 4 requisições de bloco e 2 de caractere |
| `mixed.json` | 3 processos / 4 threads; integra memória, CPU, arquivos e I/O |
| `memory_trace.json` | Traço fixo de 16 referências a 4 páginas |
| `aging_trace.json` | Tarefa de baixa prioridade e fluxo de tarefas prioritárias |
| `disk_trace.json` | Oito requisições assíncronas em trilhas fixas |
| `files_trace.json` | Três leituras do mesmo arquivo de 36 bytes |

Execute todos os experimentos reproduzíveis (23 execuções):

```bash
python scripts/experiments.py
# Ou escolha outro diretório de saída:
python scripts/experiments.py results/reproducao
```

O script fixa a semente 42, custo de troca 1 e os demais valores-base do Config, muda uma variável por comparação e produz `summary.csv`, JSON por execução, JSONL dos eventos e `replay_mixed.html`. São realizados: E1 políticas CPU, E2 quantum, E3 quantidade de molduras, E4 substituição de páginas, E5 aging, E6 escalonamento de disco, E7 cache, E8 journal (replay descartando transação não confirmada) e E9 integração mista e I/O-bound. Os dados brutos ficam em `results/` (ignorado pelo Git). O script `scripts/build_workloads.py` recria as cargas fixas distribuídas; não é necessário executá-lo para usar o simulador. O artigo contém os valores medidos e a interpretação. Em E9, `mixed.json` gera 0 acertos e 3 faltas de cache; `demo_replay.json` acrescenta uma segunda leitura e gera 3 acertos e 3 faltas.

Testes unitários cobrem estados, clock, fila de eventos, políticas, geometria, substituição, permissões, descritores, bloco cheio, cache e journal. Testes de integração verificam determinismo, término, métricas manuais, preempção, tradução, bloqueio/desbloqueio, mailbox assíncrono, liberação de recursos, carga inválida e exportação de log/JSON/HTML. O teste visual adicional foi feito no Chromium headless com o conteúdo HTML carregado no navegador, exercitando slider, botões, reprodução e filtro. O ambiente de validação não permitia navegação direta a `file://`, embora o HTML não necessite de servidor.

## Organização do repositório

O diretório `src/os_sim/` contém o núcleo, as políticas e a CLI; `tests/` reúne os testes; `workloads/` contém as cargas; `scripts/` reproduz os experimentos; e `docs/` reúne arquitetura, diagrama e artigo. O PDF e a fonte LaTeX do artigo são versionados. Para recompilá-lo, execute `pdflatex` duas vezes em `docs/` com a classe IEEEtran instalada.

Na reprodução desta entrega, os 90 testes passaram e as 23 execuções confirmaram os resultados apresentados no artigo. FCFS, RR e prioridade tiveram clocks 51, 62 e 51; FIFO com 3 molduras teve 14 faltas e LRU teve 12; as distâncias de disco FCFS, SSTF e SCAN foram 445, 135 e 143 trilhas. O cenário misto terminou em 79 unidades, com 7 faltas de página, 45 trilhas e recuperação do journal confirmada. O replay gerado foi aberto em Chrome headless, exercitando navegação, controle deslizante, filtro, reprodução e reinício.

## Referências e ferramentas de apoio

- M. A. Dias, *Especificação do trabalho prático: Simulador didático de sistemas operacionais*, material da disciplina, documento fornecido.
- I. L. Eigenheer e S. P. Costa, *Entrega MA1: Simulador didático de sistemas operacionais*, material fornecido; base em [GitHub](https://github.com/IEigenheer/sistemas-operacionais).
- R. H. Arpaci-Dusseau e A. C. Arpaci-Dusseau, *Operating Systems: Three Easy Pieces*, v. 1.10, 2023, [página oficial](https://pages.cs.wisc.edu/~remzi/OSTEP/).
- IEEEtran, classe LaTeX para artigo IEEE em duas colunas. Graphviz para renderizar UML e Chromium/Playwright somente para QA visual, não dependências de execução.
- ChatGPT e Codex auxiliaram o desenvolvimento, a revisão e a documentação do projeto, incluindo testes e análise dos experimentos. A especificação exige que o grupo revise a solução, compreenda integralmente o código e declare ferramentas de apoio antes da submissão.
