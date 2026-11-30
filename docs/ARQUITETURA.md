# Arquitetura final

O desenho mantém os componentes de MA1 (`LogicalClock`, `Event`, `EventQueue`, `SimulationEngine`, `Process`, `Thread`, `PCB`, `TCB`, `SchedulingPolicy`, `FCFSPolicy`, `WorkloadLoader`). A versão final acrescenta políticas e serviços como objetos compostos. Consulte `DIAGRAMA_CLASSES.puml` e `DIAGRAMA_CLASSES.svg`.

## Organização

| Módulo | Responsabilidade |
|---|---|
| `config.py` | Configuração imutável e validação |
| `core/` | Clock, fila heap por tempo/sequência, tipos/registros de eventos e coordenação |
| `domain/` | Processos e threads, PCB/TCB, operação e transições válidas |
| `scheduling/` | Estratégias CPU, contrato de fila, quantum e aging |
| `memory.py` | PageTable/PageEntry, Frame, PageRequest, MemoryManager e políticas de substituição |
| `devices.py` | IORequest, Device, política de escolha de disco |
| `filesystem.py` | FCB de arquivo/diretório, DataBlock, OpenFile, cache, journal e operações |
| `metrics.py` | Timing e agregação de métricas |
| `workload/` | Leitura/validação JSON e construção de objetos |
| `cli.py`, `viewer.py` | Interface textual/exportação e interface HTML offline |

## Fluxo causal

1. `WorkloadLoader` valida a carga e constrói os objetos, `SimulationEngine` agenda chegadas e registra configuração.
2. O clock avança para o próximo evento. Chegadas geram admissão, inserção na fila READY e estado agregado do processo.
3. CPU livre e fila não vazia iniciam troca de contexto. Ao concluir o custo, a política seleciona uma thread. O TCB preserva o contador de programa, instrução e surto restante. O PCB acumula os ticks de todas as threads.
4. Um surto agenda seu término ou esgotamento de quantum; uma referência ou syscall é processada no instante corrente. Preempção volta à fila. Falta de página ou I/O bloqueante retira a thread da CPU e empilha sua continuação lógica.
5. Paginador ou dispositivo agenda conclusão. A falta carrega ou encontra a página, traduz o endereço, conclui a referência e devolve a thread à fila. I/O gera interrupção e deposita resultado no mailbox, desbloqueando somente uma solicitação bloqueante.
6. As operações de arquivo acessam o PCB e a tabela global. Um descritor aponta para OpenFile, que contém FCB, modo e cursor; o FCB contém primeiro bloco, tamanho e metadados. Os blocos são encadeados por `next_block`. O cache mantém conteúdo de blocos lidos; escrita atualiza cópias residentes, remoção invalida. Journal prepara pós-imagem privada, confirma e publica; recuperação usa apenas commits.
7. Ao fim das operações, a thread termina. O processo termina quando todas as suas threads terminaram e então libera molduras e descritores. As solicitações assíncronas pendentes são drenadas. O motor gera métricas e, quando solicitado, snapshots para replay.

## Máquina de estados

```mermaid
stateDiagram-v2
  [*] --> NEW
  NEW --> READY: admissão
  READY --> RUNNING: despacho
  RUNNING --> READY: quantum
  RUNNING --> BLOCKED: I/O bloqueante ou falta
  BLOCKED --> READY: conclusão/interrupção
  RUNNING --> TERMINATED: fim das operações
  TERMINATED --> [*]
```

A prioridade do estado agregado do processo é TERMINATED (todas terminadas), RUNNING (alguma executa), READY (alguma pronta), BLOCKED (alguma bloqueada e nenhuma pronta/executando), NEW (antes da admissão). A thread é a única unidade escalonável. A espera de processo conta o estado agregado READY; a de thread mede a fila efetiva.

## Invariantes e convenções

- A CPU só executa uma thread e não executa carga durante o custo de contexto.
- Uma thread BLOCKED não está na fila READY; retornos têm causa registrada e o TCB preserva o progresso. Não há busy wait.
- Uma moldura ocupada pertence a exatamente um par processo/página; a substituição invalida a tabela da vítima antes de mapear a nova página. A política é substituível e não conhece o motor.
- Cada dispositivo possui no máximo uma requisição ativa. FCFS usa entrada, SSTF minimiza distância com desempate por ID, SCAN respeita direção e extremos. O paginador também atende uma falta por vez.
- A tabela de arquivos abertos global contém uma entrada por abertura; descritores locais apontam para entradas válidas e são liberados no fechamento. Permissões simples são verificadas. Blocos de dados não são compartilhados entre arquivos.
- Eventos empatados usam sequência crescente; prioridades empatadas, ordem de entrada. O motor permite somente uma execução por instância.
- `CONFIG`, `PROCESS_STATE`, `THREAD_READY`, `DISPATCH`, `CONTEXT_START/END`, `PREEMPT`, `THREAD_BLOCKED`, `PAGE_*`, `MEMORY_TRANSLATE`, `IO_*`, `INTERRUPT`, `FS_*`, `THREAD_TERMINATED` e `PROCESS_TERMINATED` tornam as transições rastreáveis.

## Matriz de rastreabilidade

| Requisito (especificação) | Implementação | Evidência |
|---|---|---|
| §§ 2–4: eventos e estados | core + domain | testes core/domínio, verificação FCFS |
| § 4.3: três políticas e custo | scheduling + engine | E1, E2, testes de ordenação e quantum |
| § 5: paginação e FIFO | memory + engine | E3, E4, verificação memória |
| § 6: dispositivos, interrupção e async | devices + TCB mailbox | verificação I/O, E6, E9 |
| § 7: arquivos e tabelas | filesystem + PCB | verificação arquivos, E7, E8 |
| § 8: CLI e cargas | cli, config, loader | 11 cargas, testes de validação |
| § 9: log, métricas e experimentos | event, metrics, scripts/experiments.py | 23 execuções, artigo |
| § 10: testes | tests/unit, tests/integration | suíte automatizada + regressão MA1 |
| § 11: documentação | README, UML e artigo IEEE | pacote de entrega |
| § 13: extensões | LRU/Clock, aging, SSTF/SCAN, cache/journal, viewer | E4–E9, testes unitários e QA Chromium |

## Limitações

Modelo de uma CPU; paginação sem TLB, espaço de endereçamento esparso não limitado por tamanho de processo, sem páginas sujas nem custo separado de escrita. Não há proteção por usuário/grupo, sincronização entre threads, arquivo persistente físico, DMA, ou sistema de arquivos ligado implicitamente à fila do disco. O journal de pós-imagem é didático, não possui truncamento/checkpoint e seu replay é offline, com descritores fechados. A representação encadeada facilita crescimento sem área contígua, mas exige percorrer a cadeia e guardar ponteiros por bloco. A interface guarda snapshots completos (custo de memória cresce com eventos e entidades). A semente é registrada, mas nenhuma carga contém aleatoriedade.

## Terminal e execução incremental

`SimulationEngine.step()` processa um evento agendado e seus registros instantâneos; `until()` respeita a ordenação por tempo e sequência e `run()` utiliza o mesmo mecanismo. Métricas parciais consideram trabalho decorrido e deixam indefinidos os tempos de conclusão e resposta ainda indisponíveis.

`InteractiveShell` mantém a carga editável e um PCB de sessão independente dos processos da carga. Operações de arquivos passam pela mesma implementação do núcleo, como eventos no clock atual; descritores, permissões, cache, blocos e journal são compartilhados com a simulação. O PCB da sessão não é escalonado e não aparece nas métricas de processos. `reset` descarta recursos e descritores da sessão. As operações interativas não integram o JSON exportado, portanto reproduzir o cenário completo requer repetir esses comandos. A captura de snapshots consome memória proporcional ao histórico. O HTML é replay offline de um histórico parcial ou final, não uma conexão ao simulador.

Na preparação interativa, eventos de arquivos são processados no clock atual sem consumir eventos da carga. Alterações da carga preservam o sistema de arquivos e o PCB da sessão; `run`, `step` ou `until` iniciam a execução da carga. Após operações de arquivos, alterações da geometria, cache ou journal exigem `reset`, que preserva carga e configuração, mas descarta os recursos da sessão.
