# VNF de Monitorização (`src/monitor/`)

Recolhe métricas em tempo real no router `monitor` (ID 14) com **Python + Prometheus + Grafana** através da rede de controlo do CORE (`ctrl0`, `172.31.250.0/24`).

## Ficheiros

| Ficheiro | Função |
| --- | --- |
| `exporter.py`, `exporter.json` | Recolhe `ip -s link` e resultados de ensaios; expõe `/metrics` e `/healthz` na porta `9100`. |
| `probe.py` | Executa `iperf3` e **`ping` em paralelo** (com o DSCP da classe) para medir o RTT real sob carga; suporta `--bitrate` para variar o débito UDP. |
| `results.py` | Lê JSON `iperf3` (compatível com `iperf3 3.9` UDP) e `ping`; exporta CSV e tabela resumo. |
| `monitor.sh` | Comando único para gerir exportador, Prometheus/Grafana, servidores, ensaios e exportação. |
| `compose.yaml`, `prometheus/`, `grafana/` | Stack Prometheus + Grafana com dashboard provisionado (7 painéis). |
| `tests/test_monitor.py` | Testes unitários do exportador, importador, sonda e script. |

## Pré-requisitos na VM Ubuntu

```bash
sudo apt update
sudo apt install -y python3 iproute2 iperf3 iputils-ping curl
```

*(Pressupõe CORE e Docker Engine + Compose instalados. Se o `iperf3` perguntar por serviço permanente, escolher **Não**.)*

## Como usar passo a passo

### 1. Iniciar a topologia no CORE
Abrir `src/tp3.xml` no CORE e iniciar a sessão.
- `controlnet` está pré-configurado como `172.31.250.0/24` (o router `monitor` recebe `172.31.250.14` em `ctrl0`). Confirmar no router `monitor` com `ip -4 addr show ctrl0`.
- A ligação `policer <-> monitor` está limitada a `10 Mbit/s` (valor refletido em `exporter.json`).

### 2. Iniciar o exportador (no terminal do router `monitor`)

```bash
bash /caminho/para/qosi2627/src/monitor/monitor.sh exportador start
```

### 3. Iniciar Prometheus e Grafana (no terminal normal da VM Ubuntu)

```bash
cd /caminho/para/qosi2627
bash src/monitor/monitor.sh stack iniciar 172.31.250.14
bash src/monitor/monitor.sh stack estado 172.31.250.14
```

Abrir no browser da VM:
- **Grafana:** `http://127.0.0.1:3000` (`admin` / `qosi-fase2`) → **Dashboards → QoSI → QoSI - Monitorização**
- **Prometheus:** `http://127.0.0.1:9090/targets` (confirmar alvo `UP`)

### 4. Iniciar os servidores nos recetores CORE

- Terminal **VoIP**: `bash /caminho/para/qosi2627/src/monitor/monitor.sh servidor voip`
- Terminal **Video**: `bash /caminho/para/qosi2627/src/monitor/monitor.sh servidor video`
- Terminal **Dados**: `bash /caminho/para/qosi2627/src/monitor/monitor.sh servidor dados`

### 5. Executar os ensaios (nos emissores CORE)

**Modo isolado** (Voz, Vídeo e Dados em sequência, 3 repetições × 60 s no terminal `n1`):
```bash
bash /caminho/para/qosi2627/src/monitor/monitor.sh testar --cenario baseline-iso --emissor n1 --repeticoes 3 --duracao 60
```

**Modo simultâneo** (as 3 classes ao mesmo tempo, lançadas em 3 terminais CORE):
- Terminal **`n1`**: `bash /caminho/para/qosi2627/src/monitor/monitor.sh testar --cenario baseline-sim --emissor n1 --classe voip --repeticoes 3 --duracao 60`
- Terminal **`n3`**: `bash /caminho/para/qosi2627/src/monitor/monitor.sh testar --cenario baseline-sim --emissor n3 --classe video --repeticoes 3 --duracao 60`
- Terminal **`n5`**: `bash /caminho/para/qosi2627/src/monitor/monitor.sh testar --cenario baseline-sim --emissor n5 --classe dados --repeticoes 3 --duracao 60`

*(Para uma verificação rápida antes dos ensaios de 60 s, usar `--repeticoes 1 --duracao 10`. Para retomar a partir de uma repetição específica caso alguma falhe, usar `--inicio 2 --repeticoes 2`.)*

### 6. Exportar CSV, consultar resumo e parar (na VM Ubuntu)

```bash
bash src/monitor/monitor.sh exportar
bash src/monitor/monitor.sh resumo
bash src/monitor/monitor.sh stack parar
```

No router `monitor`:
```bash
bash /caminho/para/qosi2627/src/monitor/monitor.sh exportador stop
```

## Testes unitários

```bash
python3 -B -m unittest discover -s src/monitor/tests -v
```
