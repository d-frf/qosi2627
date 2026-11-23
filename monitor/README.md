# Monitorização — fase 2

Implementação da parte de monitorização: **Python + Prometheus + Grafana**.


## Executar com os scripts

Os scripts e este README estão na pasta `monitor` do repositório `qosi2627`. Nos exemplos, a pasta da VM é `/home/core/Downloads/qosi2627`; noutro computador, substituir pelo caminho real. Não é necessário copiar para `/opt` nem instalar pacotes com `pip`.

| Script | Terminal onde executar | Função |
| --- | --- | --- |
| `vm.sh` | Ubuntu normal, fora dos nós CORE | Preparar dependências, iniciar/verificar Prometheus e Grafana, exportar/guardar resultados e parar contentores |
| `service.sh` (já existia) | Router `monitor` | Iniciar, consultar ou parar o exportador |
| `servidor.sh` | Recetor `VoIP`, `Video` ou `Dados` | Iniciar o servidor iperf3 do recetor |
| `testar.sh` | Emissor `n1` a `n6` | Executar as três classes de tráfego e as repetições em sequência |

### 1. Preparar no Ubuntu

Na primeira utilização, no **terminal normal do Ubuntu**:

```bash
cd ~/Downloads/qosi2627
bash monitor/vm.sh preparar
```

Pressupõe Docker Engine e Compose já instalados. Instala as ferramentas do Ubuntu, executa os testes, descarrega as imagens e valida a configuração do Prometheus. Não instala CORE nem Docker. Se o iperf3 perguntar pelo serviço permanente, escolher **Não**. Não é preciso repetir a preparação a cada arranque.

No CORE, abrir `tp3.xml` e seguir a configuração da rede de controlo no passo 2. Os scripts não abrem a topologia nem alteram encaminhamento ou políticas dos colegas.

### 2. Configurar a rede de controlo e iniciar o exportador

Antes de executar comandos no monitor, configurar a rede de controlo na **janela do CORE**. O `vm.sh preparar` não cria `ctrl0`.

Se a sessão estiver em execução, pará-la no CORE. Com a sessão parada, abrir **Session → Options** e procurar **controlnet / Control Network**. Na VM usada nos testes, preencher com:

```text
172.31.250.0/24
```

Usar esse prefixo apenas se estiver livre: no terminal normal do Ubuntu, `ip -4 route` permite consultar as redes já usadas. Se o campo já estiver preenchido com uma rede livre, manter a configuração existente. Confirmar as opções, guardar o cenário e iniciar a sessão CORE. Guardar esta configuração evita ter de a introduzir de novo ao abrir a mesma cópia do cenário.

Abrir o **terminal do router chamado monitor**, não o terminal normal do Ubuntu nem o emissor n6. Primeiro confirmar que a interface foi criada:

```bash
ip -4 addr show ctrl0
```

Se aparecer `Device "ctrl0" does not exist`, não continuar ainda: confirmar o nó onde foi executado o comando e a configuração da rede de controlo; a sessão tem de ter sido iniciada depois da configuração. Este comando apenas consulta a interface, não a cria.

Anotar o IPv4 real de `ctrl0`, sem `/24`. Na sessão anterior foi `172.31.250.14`; confirmar antes de o reutilizar. Só depois, no mesmo **terminal do monitor**, iniciar o exportador:

```bash
bash /home/core/Downloads/qosi2627/monitor/service.sh start
```

Se foi necessário parar e reiniciar a sessão CORE, voltar a iniciar o exportador e os servidores dos recetores nos passos seguintes, mesmo que já tivessem sido iniciados na sessão anterior.

### 3. Ligar a visualização no Ubuntu

No **terminal normal do Ubuntu**, usando o IP real:

```bash
cd ~/Downloads/qosi2627
bash monitor/vm.sh iniciar 172.31.250.14
bash monitor/vm.sh verificar 172.31.250.14
```

`iniciar` só configura o alvo depois de confirmar que o exportador responde. Um contentor aparecer como `Started` não garante que o Prometheus já esteja a aceitar ligações. `verificar` exige saúde válida, os coletores esperados a 1, zero resultados inválidos e alvo UP; aguarda até 30 segundos pelo arranque da API, descoberta do alvo e primeira recolha. Se o serviço continuar indisponível, termina com uma mensagem clara e o comando para consultar os logs, sem tentar interpretar uma resposta vazia como JSON. O tempo pode ser ajustado com `PROMETHEUS_WAIT_SECONDS=60 bash monitor/vm.sh verificar 172.31.250.14`.

#### Endereços para abrir no Firefox da VM Ubuntu

| Página | Endereço a colocar na barra do Firefox | Para que serve |
| --- | --- | --- |
| **Grafana** | [http://127.0.0.1:3000](http://127.0.0.1:3000) | Ver os gráficos e as tabelas dos ensaios |
| **Alvos do Prometheus** | [http://127.0.0.1:9090/targets](http://127.0.0.1:9090/targets) | Confirmar que `qosi-monitor` está UP |

No Grafana, entrar com utilizador **admin** e palavra-passe inicial **qosi-fase2**, se ainda não foi alterada. Abrir **Dashboards → QoSI → QoSI - Monitorização (fase 2)**. Selecionar `node = monitor`, `interface = All`, `traffic_class = All` e o cenário apresentado por `testar.sh`. Manter a atualização automática em `5s` para acompanhar o tráfego.

Abrir estas páginas no **Firefox dentro da VM**, não no browser do Mac: `127.0.0.1` significa o próprio computador onde está o browser. Estes endereços continuam iguais se o IP de controlo do monitor mudar.

O IP **172.31.250.14** é o endereço de `ctrl0` confirmado na sessão anterior. É usado nos comandos `vm.sh iniciar` e `vm.sh verificar`. Não é o IP do Grafana. Para diagnóstico, também se pode abrir `http://172.31.250.14:9100/healthz` no Firefox da VM; deve mostrar `ok`. Se `ctrl0` receber outro endereço, substituir esse IP nos comandos e neste URL de diagnóstico.

### 4. Iniciar um servidor em cada recetor

No **terminal VoIP**:

```bash
bash /home/core/Downloads/qosi2627/monitor/servidor.sh voip
```

No **terminal Video**:

```bash
bash /home/core/Downloads/qosi2627/monitor/servidor.sh video
```

No **terminal Dados**:

```bash
bash /home/core/Downloads/qosi2627/monitor/servidor.sh dados
```

O script confirma o IP do recetor, escolhe a porta e inicia iperf3 com JSON. Manter os três terminais abertos. Não iniciar outro servidor numa porta já ocupada.

### 5. Executar os ensaios no emissor

No **terminal n1**:

```bash
bash /home/core/Downloads/qosi2627/monitor/testar.sh
```

Por omissão, executa nove ensaios: voz, vídeo e dados, nas repetições 1, 2 e 3, com 60 segundos de iperf3 e um ping auxiliar por ensaio. Demora cerca de dez minutos, podendo demorar mais. O nome de cenário automático `isolated-AAAAMMDD-HHMMSS` aparece no terminal; selecioná-lo no Grafana.

Verifica o IP do emissor e um ping a cada recetor. Recusa substituir qualquer ficheiro previsto já existente, incluindo originais e resultados parciais. Uma falha interrompe a sequência e mantém o que já foi guardado. O cenário é apenas uma etiqueta; registar as políticas realmente ativas.

Para escolher os parâmetros:

```bash
bash /home/core/Downloads/qosi2627/monitor/testar.sh \
  --cenario isolated-teste2 --emissor n1 --repeticoes 3 --duracao 60
```

Para uma verificação curta, usar outro cenário e `--repeticoes 1 --duracao 10`. Para outro emissor, abrir o seu terminal e indicar, por exemplo, `--emissor n2`. A opção `--inicio 2 --repeticoes 2` executa as repetições 2 e 3. Não retoma nem substitui ficheiros parciais: usar outro cenário ou repetição para repetir um ensaio falhado e preservar os originais.

### 6. Guardar e terminar

No **Ubuntu normal**:

```bash
cd ~/Downloads/qosi2627
bash monitor/vm.sh verificar 172.31.250.14
bash monitor/vm.sh guardar
```

`guardar` exporta o CSV e cria um arquivo novo `monitor-resultados-...tar.gz` em Downloads, com os originais, os JSON normalizados e `resumo.csv`. Para atualizar só o CSV, usar `bash monitor/vm.sh exportar`. Se houver uma falha de importação, o CSV anterior é preservado. Guardar também capturas e condições das políticas, que não são incluídas automaticamente.

No **monitor**, parar o exportador:

```bash
bash /home/core/Downloads/qosi2627/monitor/service.sh stop
```

Nos recetores, parar cada servidor com **Ctrl+C**. No **Ubuntu normal**:

```bash
bash monitor/vm.sh parar
```

Depois parar a sessão CORE. Os volumes e os resultados são mantidos. Todos os scripts novos aceitam `--help`, funcionam a partir de qualquer pasta e são chamados com `bash`, sem necessidade de `chmod`.

Os scripts usam `monitor/results`, conforme a configuração entregue. Se o grupo mudar `results_dir`, os caminhos de orquestração também terão de ser adaptados. Os IPs e portas correspondem ao `tp3.xml` atual.

## Arquitetura

```text
hosts n1…n6 → c1/c2/c3 → firewall → policer → monitor → Video/Dados/VoIP
                                             │
                                  exportador Python :9100
                                             │ ctrl0
                                  Prometheus na VM :9090
                                             │
                                    Grafana na VM :3000
```

O exportador executa dentro do namespace do router `monitor`. Consulta `ip -j -s link` e `tc -j -s qdisc/class show` sem alterar encaminhamento, tráfego, filas ou políticas. Prometheus e Grafana executam em contentores na VM Ubuntu. A rede de controlo do CORE transporta a recolha; `ctrl0` e `lo` ficam fora da seleção automática de interfaces.

O `tp3.xml` do Git já corresponde à topologia nova: **15 nós, 6 routers, 9 hosts e 14 ligações**. O router `monitor` tem ID 14 e está depois do `policer` (ID 12). O nome `n6` pertence agora a um emissor; não se deve executar o exportador nesse host.

| Interface do monitor | IPv4 local | Ligação a |
| --- | --- | --- |
| `eth0` | `10.0.7.2/24` | policer, `10.0.7.1` |
| `eth1` | `10.0.9.1/24` | Video, `10.0.9.20` |
| `eth2` | `10.0.10.1/24` | Dados, `10.0.10.20` |
| `eth3` | `10.0.11.1/24` | VoIP, `10.0.11.20` |

Os emissores são `n1=10.0.1.20`, `n2=10.0.0.20`, `n3=10.0.2.20`, `n4=10.0.3.20`, `n5=10.0.4.20` e `n6=10.0.5.20`. Os IPs coincidem com os seis clientes configurados no policer.

`exporter.json` seleciona explicitamente as quatro interfaces de dados. A rede de controlo ainda está vazia no XML: é necessário configurar `controlnet` na sessão e obter o IP de `ctrl0` antes de definir o alvo do Prometheus. `targets.json` permanece vazio até essa configuração, para não usar um IP de controlo que ainda não existe.

## Ficheiros

| Ficheiro | Função |
| --- | --- |
| `exporter.py`, `exporter.json` | Recolha no router e HTTP `/metrics`; configuração de interfaces e capacidades |
| `service.sh` | Arrancar, parar e consultar o processo dentro do router |
| `probe.py` | Ensaio num host emissor; guarda saída original e resultado normalizado |
| `results.py` | Importar JSON iperf3, texto ping e exportar CSV |
| `configure_target.py` | Configurar o IP de controlo do monitor no Prometheus |
| `compose.yaml`, `prometheus/`, `grafana/` | Serviços, fonte de dados e dashboard provisionado |
| `tests/test_monitor.py` | Testes dos cálculos, formatos e endpoint HTTP |

## Métricas

| Métrica | Origem e significado |
| --- | --- |
| `qosi_interface_bytes_total` | Contador por interface e sentido; `8 * rate(...[30s])` dá bit/s |
| `qosi_interface_packets_total`, `qosi_interface_dropped_total`, `qosi_interface_errors_total` | Contadores locais de interfaces, separados por RX/TX |
| `qosi_link_bandwidth_bits_per_second` | Capacidade declarada; omitida quando desconhecida |
| `qosi_tc_bytes_total`, `qosi_tc_packets_total`, `qosi_tc_drops_total`, `qosi_tc_overlimits_total`, `qosi_tc_requeues_total` | Contadores de cada qdisc/classe de saída, quando disponíveis |
| `qosi_tc_backlog_bytes`, `qosi_tc_backlog_packets` | Ocupação instantânea de cada fila, quando disponível |
| `qosi_test_throughput_bits_per_second` | Débito médio recebido no ensaio iperf3 |
| `qosi_test_jitter_seconds`, `qosi_test_packet_loss_ratio` | Jitter e fração de perda UDP do recetor iperf3 |
| `qosi_test_tcp_retransmits` | Total de retransmissões do emissor TCP, quando disponível |
| `qosi_test_rtt_*_seconds`, `qosi_test_icmp_packet_loss_ratio` | RTT e perda do ping auxiliar |
| `qosi_collector_success`, `qosi_snapshot_timestamp_seconds` | Estado dos coletores e instante da amostra |
| `qosi_result_files_invalid`, `qosi_test_recorded_timestamp_seconds` | Resultados inválidos e instante de importação de cada ensaio |

Bandwidth é um parâmetro de capacidade. Não se usa a velocidade anunciada pelo veth como capacidade da ligação emulada. O XML atual tem `bandwidth=0` nas 14 ligações, sem um limite explícito: `bandwidth_bps` mantém-se vazio. Os 6 Mbit/s do policer são uma política UDP por cliente e não a capacidade de `eth0` ou das outras ligações.

O throughput das interfaces inclui cabeçalhos e tráfego de encaminhamento. O throughput do iperf3 corresponde aos dados recebidos pela aplicação. Não somar RX e TX nem as interfaces do router para calcular throughput fim a fim: isso conta várias vezes o mesmo fluxo.

Em versões como iproute2 5.15, uma consulta `tc -j -s class show dev ethX` sem classes pode terminar com sucesso e sem texto. O exportador trata essa resposta como uma lista vazia apenas nessa consulta e se não houver mensagens em stderr. Comandos falhados e JSON inválido continuam a assinalar erro. Um coletor de classes a 1 indica consulta válida, mesmo que não existam classes; não são criadas métricas fictícias.

Os contadores `tc` pertencem ao nó onde corre o exportador. Descartes do `policer` a montante não aparecem automaticamente nas filas locais do `monitor`; para os obter, é preciso instrumentar o policer ou usar os contadores do colega. A perda UDP fim a fim vem do recetor. `overlimits` não equivale necessariamente a descarte. Não somar níveis da hierarquia de filas.

O policer atual usa Token Bucket em Python/NFQUEUE, por IP de origem, apenas para UDP/IPv4 no sentido firewall → policer → monitor. Os seus JSON/CSV são guardados ao parar a VNF em `policer/resultados`; não são importados automaticamente como resultados iperf3. Não copiar esses JSON para `monitor/results`, porque têm outro formato. No ensaio TCP, não se deve atribuir um limite ao policer que ele não aplica. Um fluxo UDP de vídeo a 6 Mbit/s de carga útil pode exceder o limite IP de 6 Mbit/s por causa dos cabeçalhos; voz e vídeo do mesmo cliente partilham o mesmo balde.

Os resultados são gauges identificados por `traffic_class`, `scenario`, `run`, `flow`, `source` e `protocol`: médias/totais finais, não séries de jitter em tempo real. O mesmo identificador atualiza o ensaio; usar outro `flow` para outro par origem–destino. Remover um ficheiro retira-o da exposição seguinte, mas o histórico já recolhido permanece no Prometheus durante sete dias.

Compatibilidade com iperf3 3.9: o resumo UDP `end.sum` do servidor pode apresentar bytes e throughput a zero apesar de existirem datagramas recebidos. Nesse caso, o importador recupera o throughput a partir da soma dos bytes dos intervalos do recetor não omitidos, dividida pela duração final recebida. Não usa a taxa pedida ao cliente nem intervalos do emissor. Sem evidência suficiente no JSON, rejeita a importação em vez de aceitar o zero contraditório. A gravação original em `raw/` é preservada; um resultado já importado pode ser corrigido voltando a executar a ação `iperf` com o mesmo cenário, classe, repetição e fluxo.

O ping do `probe.py` corre **depois** do iperf3: mede RTT ICMP auxiliar, sem medir atraso unidirecional ou latência da classe DSCP sob carga. Na fase 3, executar um ping identificado em paralelo se for necessário medir RTT durante congestionamento. Métricas não disponíveis são omitidas, em vez de inventar zeros.

## Apresentação no Grafana

O dashboard versão 2 coloca o valor medido na primeira coluna das tabelas e mostra apenas as etiquetas necessárias para identificar o ensaio. As unidades aplicam-se à coluna `Value`, usando um override específico; as etiquetas e a repetição conservam formato sem unidade. No painel de importação, a consulta converte o timestamp Unix de segundos para milissegundos antes de o apresentar como data. Isto corrige etiquetas `NaN` e repetições que apareciam indevidamente como `1 b/s`.

Para atualizar uma instalação existente, substituir apenas `monitor/grafana/dashboards/qosi.json`, reiniciar o serviço Grafana com `sudo docker compose restart grafana` a partir de `monitor` e recarregar a página no browser. Os resultados, o exportador e o Prometheus mantêm os dados existentes. A apresentação da versão 2 foi confirmada no Grafana da VM na sessão de 20 de novembro.

## Configuração

`exporter.json`:

- `node`: identificação do nó nas métricas; por omissão `monitor`.
- `interfaces: ["eth0", "eth1", "eth2", "eth3"]`: interfaces confirmadas no XML atual. A opção `[]` continua disponível para seleção automática numa topologia diferente.
- `bandwidth_bps: {}`: preencher apenas com capacidades reais. Exemplo de formato: `{"eth0": 5000000}` representa 5 Mbit/s; não configura a ligação e não deve ser copiado sem confirmar/aplicar esse limite no CORE.
- `interval_seconds: 5`: intervalo de recolha.
- `results_dir: "results"`: caminho relativo à configuração ou absoluto. Pode executar-se diretamente na pasta Git do disco da VM; confirmar que a pasta é visível nos nós antes dos ensaios.

Reiniciar o exportador após alterar a configuração. Mudanças no alvo do Prometheus são detetadas automaticamente em cerca de cinco segundos.

## Testes de desenvolvimento

Na raiz do Git:

```bash
python3 -B -m unittest discover -s monitor/tests -v
docker compose -f monitor/compose.yaml config --quiet
```

Também é possível chamar os scripts como módulos a partir da raiz do Git, por exemplo `python3 -m monitor.exporter --help` ou `python3 -m monitor.probe --help`. A execução direta por caminho continua disponível.

Os testes usam amostras sintéticas, sem fornecer resultados do projeto. Verificam emissor/recetor UDP, unidades, perdas, ausência de retransmissões, fluxos distintos, exclusão da rede de controlo, falhas e HTTP. O teste HTTP abre apenas um porto temporário em localhost.

Validação do exportador/importador: os 19 testes iniciais passaram na VM Ubuntu, incluindo HTTP real. As correções de compatibilidade UDP e da resposta vazia de tc acrescentaram seis testes, para um total de 25; após as correções, 24 passaram localmente e o teste de porta real ficou limitado pela sandbox. Na VM foram confirmados o alvo UP, os nove coletores a 1, o dashboard versão 2 e as três repetições de voz, vídeo e dados TCP, num total de nove ensaios iperf3 com pings auxiliares. O primeiro recetor TCP registou duração superior à pedida ao emissor; foi confirmado que o importador preserva o resumo original. Faltam os testes de integração das VNFs.

Os scripts acrescentam 14 testes de orquestração em `monitor/tests/test_scripts.py`, além dos 25 testes do exportador/importador. Usam comandos simulados, sem Docker, privilégios ou CORE, para verificar o nó correto, a interrupção após falhas, a preservação de resultados/arquivos e o arranque gradual do Prometheus. Uma falha de ligação à API não origina um traceback JSON. A validação local terminou com 38 testes aprovados e o teste HTTP real omitido pela sandbox. O arranque e os nove coletores dos scripts já foram confirmados na VM; a correção da espera pelo Prometheus ainda precisa de ser copiada e confirmada nessa VM.

