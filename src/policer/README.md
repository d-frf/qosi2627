# VNF de Policiamento e Agendamento (`src/policer/`)

Executa num **contentor Docker** ligado ao namespace de rede do router `policer` (ID 12, `eth0 = 10.0.9.2`, `eth1 = 10.0.10.1`), aplicando sobre tráfego **UDP e TCP** no sentido `eth0 -> eth1`:

1. **Policiamento por classe DSCP** (Token Bucket em Python + `NFQUEUE 12` com `--queue-bypass`): lê os 6 bits DSCP (`dados[1] >> 2`, ignorando ECN e sem modificar o pacote) e descarta excedentes com baldes independentes por classe.
2. **Agendamento prioritário (`tc` HTB + `pfifo`)** na saída `eth1` (gargalo de `10 Mbit/s`), garantindo prioridade máxima para VoIP (`EF`), intermédia para Vídeo (`AF31`) e menor prioridade para Dados (`DF`).

## Política configurada em `policer.py`

| Classe | DSCP (ToS) | Token Bucket | Burst | Fila HTB garantida | Prioridade / Fila |
| --- | --- | --- | --- | --- | --- |
| `voip` | `46` (`0xb8`, `EF`) | `1.0 Mbit/s` | `15 000 B` | `1.0 Mbit/s` (`ceil 10`) | `prio 0` · `pfifo 20` |
| `video` | `26` (`0x68`, `AF31`) | `6.5 Mbit/s` | `75 000 B` | `6.5 Mbit/s` (`ceil 10`) | `prio 1` · `pfifo 50` |
| `dados` | `0` (`0x00`, `DF`) | `3.0 Mbit/s` | `50 000 B` | `2.5 Mbit/s` (`ceil 10`) | `prio 2` · `pfifo 50` |

*(Os filtros `tc u32` usam máscara `0xfc`, pelo que o `ping -Q 0xb8/0x68/0x00` atravessa a mesma fila HTB da respetiva classe sem consumir tokens do policer.)*

## Utilização na VM Ubuntu (com a sessão CORE aberta)

Construir a imagem Docker (sempre que alterar `policer.py`):

```bash
sudo docker build -t qos-policer:3 src/policer
```

Iniciar, consultar logs e parar (envia `SIGTERM`, remove regras `iptables` e `tc` e grava CSV/JSON em `src/policer/resultados/`):

```bash
sudo bash src/policer/iniciar.sh
sudo docker logs qos-policer-n12
sudo bash src/policer/parar.sh
```

Para consultar regras e filas no terminal do router `policer`:

```bash
iptables -t mangle -vnL QOS_POLICER
tc -s class show dev eth1
```

> **Nota:** para os ensaios de otimização (Fase 3), basta ajustar `POLITICAS` / `LINK_MBPS` no topo de `policer.py` e reconstruir a imagem com `docker build`. Se precisar de repetir o Baseline depois de encerrar o policer, reinicie a sessão no CORE.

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
