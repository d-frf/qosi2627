# VNF de Policiamento e Agendamento (`src/policer/`)

Executa no router `policer` (ID 12, `eth0 = 10.0.9.2`, `eth1 = 10.0.10.1`) — **em contentor Docker** (a partir do host) ou **diretamente em Python** dentro do nó no CORE — aplicando sobre tráfego **UDP e TCP** no sentido `eth0 -> eth1`:

1. **Policiamento por classe DSCP** (Token Bucket em Python + `NFQUEUE 12` com `--queue-bypass`): lê os 6 bits DSCP (`dados[1] >> 2`, ignorando ECN e sem modificar o pacote) e descarta excedentes com baldes independentes por classe.
2. **Agendamento prioritário (`tc` HTB + `pfifo`)** na saída `eth1` (gargalo de `10 Mbit/s`), garantindo prioridade máxima para VoIP (`EF`), intermédia para Vídeo (`AF31`) e menor prioridade para Dados (`DF`).

## Política configurada em `policer.py`

| Classe | DSCP (ToS) | Token Bucket | Burst | Fila HTB garantida | Prioridade / Fila |
| --- | --- | --- | --- | --- | --- |
| `voip` | `46` (`0xb8`, `EF`) | `1.0 Mbit/s` | `15 000 B` | `1.0 Mbit/s` (`ceil 10`) | `prio 0` · `pfifo 20` |
| `video` | `26` (`0x68`, `AF31`) | `6.5 Mbit/s` | `75 000 B` | `6.5 Mbit/s` (`ceil 10`) | `prio 1` · `pfifo 50` |
| `dados` | `0` (`0x00`, `DF`) | `3.0 Mbit/s` | `50 000 B` | `2.5 Mbit/s` (`ceil 10`) | `prio 2` · `pfifo 50` |

*(Os filtros `tc u32` usam máscara `0xfc`, pelo que o `ping -Q 0xb8/0x68/0x00` atravessa a mesma fila HTB da respetiva classe sem consumir tokens do policer.)*

## Como executar (com a sessão CORE aberta)

O mesmo `policer.py` suporta **duas formas de execução** (escolhe a que for mais prática para o teu ambiente):

### Opção A — Com Docker (no terminal normal do Linux/VM, fora do CORE)

Executar na **pasta raiz `qosi2627`** (no host, onde há acesso à Internet para construir a imagem; o `iniciar.sh` deteta automaticamente o namespace do router `policer`):

```bash
# 1. Construir a imagem Docker (1.ª vez ou sempre que alterar policer.py)
sudo docker build -t qos-policer:3 src/policer

# 2. Iniciar o policer
sudo bash src/policer/iniciar.sh

# 3. Consultar logs
sudo docker logs qos-policer-n12

# 4. Parar (envia SIGTERM, remove regras iptables/tc e grava CSV/JSON em src/policer/resultados/)
sudo bash src/policer/parar.sh
```

### Opção B — Sem Docker (diretamente no terminal do router `policer` no CORE)

Útil quando o ambiente do CORE já tem `NetfilterQueue`, `iptables` e `iproute2` (`tc`) instalados e não se pretende usar Docker:

```bash
python3 /caminho/para/qosi2627/src/policer/policer.py
```

Para parar, usar `Ctrl+C` (ou `SIGTERM`): o script remove automaticamente as regras `iptables` e `tc` e grava os ficheiros CSV/JSON em `src/policer/resultados/`.

### Verificação no router `policer` (válido para ambas as opções)

```bash
iptables -t mangle -vnL QOS_POLICER
tc -s class show dev eth1
```

> **Nota:** para os ensaios de otimização (Fase 3), basta ajustar `POLITICAS` / `LINK_MBPS` no topo de `policer.py` (se usar a Opção A, reconstruir a imagem com `docker build`). Se precisar de repetir o Baseline depois de encerrar o policer, reinicie a sessão no CORE.

## Teste isolado sem classificador/firewall

Enquanto o classificador não estiver ativo, pode marcar o campo ToS diretamente no `iperf3` (`-S`):

```bash
iperf3 -c 10.0.13.20 -p 5201 -u -b 64000 -l 160 -S 0xb8 -t 30   # n1 -> VoIP (EF)
iperf3 -c 10.0.11.20 -p 5202 -u -b 6M -l 1200 -S 0x68 -t 30     # n3 -> Vídeo (AF31)
iperf3 -c 10.0.12.20 -p 5203 -S 0x00 -t 30                      # n5 -> Dados (DF)
```

## Testes unitários

```bash
python3 src/policer/testar.py
```
