# VNF de Controlo de Acesso / Firewall (`src/firewall/`)

Executa no *router* de agregação `firewall` (ID 6), intercetando tráfego IPv4 TCP, UDP e ICMP via `NFQUEUE 0` antes de chegar ao nó `policer`, de modo a impedir que fluxos não autorizados consumam recursos no enlace gargalo de `10 Mbit/s`.

## Ficheiros

| Ficheiro | Função |
| --- | --- |
| `app.py` | Liga-se à `NFQUEUE 0`, aplica `verificar_pacote()`, aceita ou descarta cada pacote e regista contadores em memória (`aceites`, `p2p_bloqueado`, `porta_nao_autorizada`, `destino_nao_autorizado`, `erros`), apresentando o resumo ao encerrar. |
| `rules.py` | Implementa `check_for_p2p()` e `verificar_pacote()` com a política de filtragem e verificações funcionais em `_test_check_for_p2p()`. |

## Política de Filtragem (`rules.py`)

A função `verificar_pacote()` avalia cada pacote IPv4 pela seguinte ordem:

1. **Encaminhamento dinâmico (OSPF — `0x59`):** sempre aceite (`controlo_diagnostico`).
2. **Bloqueio P2P interno (`check_for_p2p()`):** qualquer pacote cuja origem e destino pertençam ambos ao domínio interno (`10.0.0.0/24` a `10.0.9.0/24`), incluindo ICMP, é descartado (`p2p_bloqueado`).
3. **Servidores autorizados (`10.0.11.20`, `10.0.12.20`, `10.0.13.20`):**
   - Pacotes ICMP de/para estes servidores são aceites (`controlo_diagnostico`).
   - Fluxos (e respetivo retorno) são aceites apenas nos tuplos autorizados:
     - VoIP (`10.0.13.20`): porta `5201` (UDP e TCP)
     - Vídeo (`10.0.11.20`): porta `5202` (UDP e TCP)
     - Dados (`10.0.12.20`): porta `5203` (TCP)
   - Restantes portas nesses servidores são descartadas (`porta_nao_autorizada`).
4. **Política por omissão:** qualquer outro destino fora da lista branca é descartado (`destino_nao_autorizado`).

## Como executar (no nó `firewall` do CORE)

A partir da diretoria `src/`:

```bash
# 1. Ativar encaminhamento de TCP, UDP e ICMP para NFQUEUE 0
./nfqueue_activate.sh tcp udp icmp

# 2. Arrancar a firewall (adicionar --debug apenas para depuração, não sob carga)
python3 -m firewall.app
```

Para terminar (registando o resumo de contadores) e limpar as regras `iptables`:

```bash
# Parar com Ctrl+C (SIGINT) ou SIGTERM e depois executar:
./nfqueue_deactivate.sh
```

## Validação Rápida

**Verificação funcional das regras P2P (fora do CORE, a partir de `src/`):**

```bash
python3 -m firewall.rules
```

**Validação na topologia CORE (a partir do terminal de `n1`, `10.0.0.20`):**

```bash
iperf3 -c 10.0.6.20 -p 5201 -t 5 --connect-timeout 3000   # P2P TCP -> bloqueado
ping -c 2 -W 1 10.0.6.20                                  # P2P ICMP -> 100% perda
iperf3 -c 10.0.12.20 -p 9999 -t 5 --connect-timeout 3000  # Porta não autorizada -> bloqueado
iperf3 -c 10.0.10.2 -p 5201 -t 5 --connect-timeout 3000   # Destino não autorizado -> bloqueado
ping -c 3 10.0.13.20                                      # ICMP para servidor VoIP -> 0% perda
```
