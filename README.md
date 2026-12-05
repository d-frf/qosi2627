# Trabalho Prático 3 - Qualidade de Serviço na Internet

- Sistema modular de Virtual Network Functions (VNFs) para classificação,
 controlo de acessos, policiamento e monitorização de tráfego em tempo real
 sobre o emulador de redes CORE
- Concebido para demonstrar uma implementação de políticas de Qualidade de
 Serviço (QoS) sob congestionamento e proteção de fluxos sensíveis (como VoIP)
 face a tráfego *best-effort*
- O caso de estudo tomado pretende representar, de forma excessivamente
  simplória, como um ISP
---

## Visão Geral

Este repositório implementa uma cadeia de serviços VNF (*Service Function
Chaining*) composta por quatro módulos independentes em Python, interligados
numa topologia em árvore no **CORE** (`tp3.xml`) com 15 nós (6 routers e 9
hosts):

![Network topology](img/net_top.png)


## Pré-requisitos

- Recomenda-se a utilização de Sistemas Operativos com servidores X11

## Quickstart

Executar o script `start.sh`, que fará uma verificação das dependências
instaladas, e executará o programa.

Dentro do programa:
1. Selecionar a respetiva topologia de rede
2. Iniciar as VNFs


## Arquitetura e Componentes VNF

A cadeia de serviços encontra-se dividida em quatro módulos principais,
acompanhados por utilitários partilhados de manipulação de pacotes e gestão de
filas:

| Módulo / Diretório | Nó(s) CORE | Papel na Cadeia QoS | Implementação & Ficheiros Principais |
|---|---|---|---|
| `classifier/` | c1, c2, c3 | Classificação e Marcação | Interceta pacotes via NFQUEUE (`app.py`, `tags.py`) e aplica etiquetas de classe com base em endereços IP, protocolos e portas de destino. |
| `firewall/` | firewall | Controlo de Acessos | Aplica políticas de filtragem (`app.py`, `rules.py`) para permitir fluxos autorizados e bloquear ligações de teste não autorizadas, mantendo tráfego de controlo e diagnóstico. |
| `policer/` | policer | Policiamento e Agendamento | Contentor Docker (`Dockerfile`, `policer.py`, `token_bucket.py`) que limita o débito por classe de serviço através de Token Bucket, descartando excedentes e registando métricas em CSV/JSON (`resultados/`). |
| `monitor/` | monitor | Monitorização e Telemetria | Sondas de rede e exportador (`probe.py`, `exporter.py`) integrados com Prometheus (`prometheus/`) e dashboards pré-configurados no Grafana (`grafana/dashboards/qosi.json`). |
| `utils/` & scripts raiz | Todos os nós | Suporte e Gestão de Filas | Funções auxiliares de pacotes (`utils/packets/packet_managment.py`) e scripts de ativação/diagnóstico (`nfqueue_activate.sh`, `check_iptables.sh`, `listening.sh`). |

**Nota:** para execução das VNFs, deve ser executado o script ``

## Cenários de Tráfego e Métricas

A avaliação experimental compara o comportamento da rede sem políticas
(baseline) com a cadeia VNF ativa, recorrendo ao iperf3 em ensaios de 60
segundos (3 repetições por classe isolada e em simultâneo):

### Classes de Tráfego

- **Voz (VoIP — Porta 5201):** Fluxo UDP de baixa largura de banda
 (\(64\text{ kbit/s}\), payload de \(160\text{ B}\)), prioritário e sensível a
 atraso e jitter.
- **Vídeo (Video — Porta 5202):** Fluxo UDP de débito constante
 (\(6\text{ Mbit/s}\), payload de \(1200\text{ B}\)).
- **Dados em Massa (Dados — Porta 5203):** Fluxo TCP best-effort sem limite na
 aplicação, responsável por saturar as ligações.

### Métricas Recolhidas

- Capacidade vs. Throughput efetivo.
- Tempo de ida e volta (RTT via ping).
- Jitter.
- Taxa de Perda de Pacotes.
- Retransmissões TCP.

## Documentação Adicional e Limpeza

Para detalhes específicos de configuração, regras e testes unitários de cada
VNF, consulte os manuais dedicados nos respetivos diretórios:

| Diretório | Documentação |
|---|---|
| `classifier/` | `README.md` — Configuração de encaminhamento IPv4 e regras de marcação. |
| `firewall/` | `README.md` — Regras de filtragem e controlo de acessos. |
| `policer/` | `README.md` — Parâmetros do Token Bucket, execução em Docker e análise de resultados. |
| `monitor/` | `README.md` — Configuração da sonda, exportador Prometheus e painéis Grafana. |

### Terminar a Sessão e Remover Recursos

Para terminar a sessão e remover as regras de interceção e contentores ativos,
os nodos devem cessar a execução das VNFs, através de SIGKILL e executar o
script `nfqueue_deactivate.sh`.

## Autores e Contexto Académico

Projeto desenvolvido no âmbito da Unidade Curricular de Qualidade de Serviço na
Internet (2026/2027) — Departamento de Informática, Universidade do Minho
(Grupo 7):

- André Bottari (pg62400)
- David Figueiredo (pg65402)
- Diogo Ferreira (pg65406)

Distribuído sob a licença disponível no ficheiro `LICENSE`.
