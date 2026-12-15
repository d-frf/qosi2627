# VNF de Classificação DiffServ (`src/classifier/`)

Executa nos *routers* de acesso `c1`, `c2` e `c3`, intercetando tráfego IPv4 TCP e UDP na cadeia `PREROUTING` (`NFQUEUE 0`) para marcar os 6 bits DSCP no campo ToS de cada pacote. A manipulação é feita por `PacketManager` (`src/utils/packets/packet_managment.py`), que preserva os 2 bits ECN e recalcula o *checksum* IPv4 sempre que o ToS é alterado.

## Ficheiros

| Ficheiro | Função |
| --- | --- |
| `app.py` | Liga-se à `NFQUEUE 0`, invoca `classify()`, mantém contadores em memória (`EF`, `AF31`, `DF`, `ignored`, `errors`) e imprime o resumo ao encerrar. |
| `tags.py` | Define `TAGS`, `IP_LIST`, `decidir_classe()` e `classify()` com base em IP, protocolo e porta (classificação *Multi-Field*). |

## Regras de Marcação DSCP (`tags.py`)

| Classe / Protocolo | Critério (IP, protocolo e porta) | Etiqueta DiffServ | DSCP / ToS |
| --- | --- | --- | --- |
| VoIP | `10.0.13.20`, porta `5201` (UDP ou TCP) | `EF` | `46` / `0xb8` |
| Vídeo | `10.0.11.20`, porta `5202` (UDP ou TCP) | `AF31` | `26` / `0x68` |
| Dados e restante tráfego | `10.0.12.20`, porta `5203` (TCP) e outros fluxos TCP/UDP | `DF` | `0` / `0x00` |
| ICMP (`0x01`) e OSPF (`0x59`) | Ignorados (ToS inalterado) | — | Preserva `-Q` do `ping` e encaminhamento OSPF |

## Como executar (nos nós `c1`, `c2` e `c3` do CORE)

A partir da diretoria `src/`:

```bash
# 1. Ativar encaminhamento de TCP e UDP para NFQUEUE 0
./nfqueue_activate.sh

# 2. Arrancar o classificador (adicionar --debug apenas para testes pontuais, não sob carga)
python3 -m classifier.app
```

Para terminar de forma limpa (imprimindo os contadores finais) e remover as regras `iptables`:

```bash
# Parar com Ctrl+C (SIGINT) ou SIGTERM e depois executar:
./nfqueue_deactivate.sh
```

Para inspecionar as regras ativas da tabela `mangle`, pode usar `./check_iptables.sh`.
