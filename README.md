# Trabalho Prático 3 — Qualidade de Serviço na Internet

Sistema modular de Funções de Rede Virtualizadas (VNFs) para classificação DiffServ, controlo de acessos, policiamento/agendamento e monitorização de tráfego em tempo real sobre o emulador de redes **CORE**.

Concebido para demonstrar políticas de Qualidade de Serviço (QoS) sob congestionamento e proteger fluxos sensíveis (como VoIP e Vídeo) face a tráfego *best-effort* numa topologia em árvore representativa de uma rede de acesso e agregação.

---

## Visão Geral

Este repositório implementa uma cadeia de serviços VNF composta por quatro módulos independentes em Python, interligados na topologia **CORE** (`src/tp3.xml`) com 15 nós (6 *routers* e 9 *hosts*) e um enlace gargalo de `10 Mbit/s` entre `policer` e `monitor`:

![Topologia de rede](img/net_top.png)

Sequência da cadeia de VNFs:

```text
n1..n6 -> c1/c2/c3 (Classificador DSCP) -> firewall (Controlo de Acesso) -> policer (Token Bucket + tc HTB) -> monitor (Prometheus/Grafana) -> VoIP / Video / Dados
```

---

## Pré-requisitos

- Sistema operativo Linux (com servidor X11 para a interface gráfica do CORE).
- Emulador de redes **CORE** com encaminhamento `OSPFv2` (`zebra` e `ospfd`).
- **Python 3** com o pacote `NetfilterQueue` (`src/requirements.txt`).
- Utilitários de rede: `iptables`, `iproute2` (`tc`), `iperf3`, `iputils-ping`, `curl`.
- **Docker** e **Docker Compose** (para a stack Prometheus/Grafana da monitorização e execução opcional do `policer` em contentor).

---

## Quickstart

### Arrancar o CORE

- **Ambiente com CORE em contentor:** executar `./start.sh [diretoria_core]`, que verifica Docker, Docker Compose e X11 e inicia a interface gráfica do CORE.
- **VM Ubuntu com CORE instalado localmente:** abrir diretamente `src/tp3.xml` no CORE e iniciar a sessão.

### Iniciar as VNFs

Os módulos podem ser arrancados manualmente nos respetivos nós CORE (ou através dos serviços personalizados em `src/custom_services/`):

1. **Classificadores (`c1`, `c2`, `c3`):** ativar `NFQUEUE` com `src/nfqueue_activate.sh` e iniciar `python3 -m classifier.app` a partir de `src/`.
2. **Firewall (`firewall`):** ativar `NFQUEUE` para TCP, UDP e ICMP com `src/nfqueue_activate.sh tcp udp icmp` e iniciar `python3 -m firewall.app` a partir de `src/`.
3. **Policer (`policer`):** arrancar via Docker no host (`sudo bash src/policer/iniciar.sh`) ou diretamente em Python no nó `policer` (`python3 src/policer/policer.py`).
4. **Monitorização (`monitor` e host):** iniciar o exportador no nó `monitor` e a stack Prometheus/Grafana no host através de `src/monitor/monitor.sh`.

---

## Arquitetura e Componentes VNF

| Módulo / Diretoria | Nó(s) CORE | Papel na Cadeia QoS | Implementação e Ficheiros Principais |
| --- | --- | --- | --- |
| `src/classifier/` | `c1`, `c2`, `c3` | Classificação DiffServ | Interceta pacotes TCP/UDP via `NFQUEUE 0` (`app.py`, `tags.py`) e marca os 6 bits DSCP (`EF`, `AF31`, `DF`) preservando os 2 bits ECN. |
| `src/firewall/` | `firewall` | Controlo de Acessos | Filtra pacotes TCP/UDP/ICMP via `NFQUEUE 0` (`app.py`, `rules.py`), bloqueando P2P interno e portas/destinos não autorizados, mantendo OSPF e diagnóstico ICMP para os servidores. |
| `src/policer/` | `policer` | Policiamento e Agendamento | Policiamento *Token Bucket* por classe DSCP para UDP/TCP (`NFQUEUE 12` com `--queue-bypass`) e escalonamento `tc` HTB + `pfifo` em `eth1` (`policer.py`, `token_bucket.py`, `Dockerfile`, `iniciar.sh`, `parar.sh`). |
| `src/monitor/` | `monitor` | Monitorização e Telemetria | Exportador HTTP (`exporter.py`), sonda paralela `iperf3` + `ping -Q` (`probe.py`), processamento (`results.py`), script `monitor.sh` e stack Prometheus/Grafana (`compose.yaml`, `grafana/dashboards/qosi.json`). |
| `src/utils/` e scripts em `src/` | Todos os nós | Suporte e Gestão `NFQUEUE` | Manipulação de pacotes IPv4 (`src/utils/packets/packet_managment.py`), topologia (`src/tp3.xml`), serviços CORE (`src/custom_services/`) e scripts `src/nfqueue_activate.sh`, `src/nfqueue_deactivate.sh` e `src/check_iptables.sh`. |

---

## Cenários de Tráfego e Métricas

A avaliação experimental compara o comportamento da rede sem políticas (*baseline*) com a cadeia VNF ativa, em ensaios `iperf3` de 60 segundos (3 repetições por classe isolada e em simultâneo, além de cenários de degradação `tc netem`, sobrecarga de vídeo a 8 Mbit/s e otimização de parâmetros):

### Classes de Tráfego

- **Voz (VoIP — `10.0.13.20`, porta 5201 UDP/TCP):** fluxo UDP a 64 kbit/s, *payload* de 160 B (~50 pkt/s), marcado como `EF` (DSCP 46 / `0xb8`).
- **Vídeo (Video — `10.0.11.20`, porta 5202 UDP/TCP):** fluxo UDP a 6 Mbit/s (8 Mbit/s em sobrecarga), *payload* de 1200 B, marcado como `AF31` (DSCP 26 / `0x68`).
- **Dados em Massa (Dados — `10.0.12.20`, porta 5203 TCP):** fluxo TCP *best-effort* sem limite na aplicação, marcado como `DF` (DSCP 0 / `0x00`).

### Métricas Recolhidas

- Débito útil (*throughput*) e utilização das interfaces.
- Tempo de ida e volta (RTT via `ping -Q` paralelo com o DSCP da classe).
- *Jitter* (UDP).
- Taxa de perda de pacotes.
- Retransmissões TCP.

---

## Documentação Adicional

Para detalhes de configuração, regras, execução e testes de cada VNF, consulte os manuais dedicados:

| Módulo | Documentação |
| --- | --- |
| Classificador | [src/classifier/README.md](src/classifier/README.md) — Regras de marcação DSCP e execução em `c1`–`c3`. |
| Firewall | [src/firewall/README.md](src/firewall/README.md) — Regras de controlo de acessos, execução e validação. |
| Policer | [src/policer/README.md](src/policer/README.md) — Parâmetros do *Token Bucket* e `tc` HTB, execução (Docker ou direta) e testes. |
| Monitor | [src/monitor/README.md](src/monitor/README.md) — Exportador, Prometheus/Grafana, execução de ensaios e testes. |

---

## Terminar a Sessão e Limpar Regras

Para encerrar corretamente as VNFs, guardar contadores e remover regras `iptables`/`tc`:

1. Parar os processos do classificador e da firewall com `Ctrl+C` (`SIGINT`) ou `SIGTERM` (evitar `SIGKILL`, para permitir o registo do resumo final e libertação limpa da `NFQUEUE`) e executar `src/nfqueue_deactivate.sh` em `c1`, `c2`, `c3` e `firewall`.
2. Parar o policer com `sudo bash src/policer/parar.sh` (modo Docker) ou `Ctrl+C` (modo direto), o que remove automaticamente as regras `iptables` e `tc` e exporta os contadores CSV/JSON.
3. Parar o exportador e a stack Prometheus/Grafana através de `src/monitor/monitor.sh`.

---

## Autores e Contexto Académico

Projeto desenvolvido no âmbito da Unidade Curricular de **Qualidade de Serviço na Internet** (2026/2027) — Departamento de Informática, Universidade do Minho (**Grupo 7**):

- André Bottari (`pg62400`)
- David Figueiredo (`pg65402`)
- Diogo Ferreira (`pg65406`)

Distribuído sob a licença disponível em [LICENSE](LICENSE).
