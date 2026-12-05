# Policiamento por cliente no CORE

Esta revisão usa os seis IPs confirmados na VM. Cada cliente tem um balde
independente de 6 Mbit/s e burst de 75 000 bytes. O âmbito atual é UDP/IPv4
no sentido firewall -> n12 -> monitor, entrando por eth0 e saindo por eth1.

## Ficheiros

| Ficheiro | Função |
| --- | --- |
| token_bucket.py | Calcula o saldo e decide se o pacote cabe. |
| policer.py | Recebe os pacotes, aplica a política, gere regras e guarda os totais. |
| Dockerfile | Constrói a imagem e inicia policer.py por defeito. |
| iniciar.sh | Encontra a rede do n12 e inicia a VNF em segundo plano. |
| parar.sh | Encerra a VNF e mostra os resultados. |
| testar.py | Verifica o algoritmo sem tráfego real. |

## IPs configurados

| Nó | IP de origem | Taxa |
| --- | --- | --- |
| n1 | 10.0.0.20 | 6 Mbit/s |
| n2 | 10.0.1.20 | 6 Mbit/s |
| n3 | 10.0.3.20 | 6 Mbit/s |
| n4 | 10.0.4.20 | 6 Mbit/s |
| n5 | 10.0.6.20 | 6 Mbit/s |
| n6 | 10.0.7.20 | 6 Mbit/s |

Todos os serviços de um cliente consomem o seu balde, desde que sejam UDP
e atravessem as interfaces selecionadas. Os seis limites somam 36 Mbit/s,
dependendo da capacidade da rede. Pacotes de outros IPs seguem as restantes
regras de rede. O programa conserva o DSCP recebido.

## Primeira instalação na VM

Encerre o policer anterior depois de retirar as regras manuais, como nos testes.
A nova execução também remove as regras manuais exatas usadas anteriormente.
Mantenha a topologia iniciada no CORE.

Depois de copiar este pacote para a VM, extraia-o para a pasta pessoal.
Preserve os ficheiros atuais antes de copiar a revisão para o projeto.

```bash
cd ~
unzip policer_revisado.zip
cp -a ~/qosi2627-main/policer ~/policer_backup_$(date +%Y%m%d_%H%M%S)
cp ~/policer_revisado/{token_bucket.py,policer.py,Dockerfile,iniciar.sh,parar.sh,testar.py,LEIA-ME.md,.dockerignore} ~/qosi2627-main/policer/
cd ~/qosi2627-main/policer
python3 testar.py
sudo docker build -t qos-policer:2 .
sudo bash iniciar.sh
```

O script de arranque identifica o namespace pelos IPs 10.0.9.2/24 e
10.0.10.1/24. O Python confirma a correspondência com eth0 e eth1 antes de
instalar regras. Assim, o arranque acompanha mudanças de PID entre sessões.

As permissões SYS_ADMIN, SYS_PTRACE e NET_ADMIN e a opção de AppArmor são
as usadas na ligação ao namespace que já foi validada na VM do utilizador.
O contentor partilha a rede do n12, enquanto o código fica na imagem Docker.

## Uso diário

```bash
cd ~/qosi2627-main/policer
sudo bash iniciar.sh
sudo docker logs qos-policer-n12
```

No terminal do n12 pode consultar as regras e os seus contadores.

```bash
iptables -t mangle -vnL QOS_POLICER
```

Para terminar, execute na VM.

```bash
sudo bash parar.sh
```

O Python recebe SIGTERM, remove a ligação da cadeia FORWARD e a cadeia
QOS_POLICER, desliga a fila e grava os resultados. Ctrl+C também passa por
essa limpeza se executar o programa em primeiro plano.

As regras são geridas pelo programa. Evite acrescentar novamente as regras
manuais de NFQUEUE durante esta execução.

## Resultados

A pasta `resultados/` contém um CSV e um JSON por execução.
O CSV tem uma linha por cliente, com pacotes e bytes aceites e descartados.
O JSON regista os horários UTC, os parâmetros e os contadores.
Os ficheiros são escritos ao encerrar normalmente a VNF.

Os contadores acumulam desde o arranque. Para separar experiências, pare e
reinicie a VNF entre ensaios. As contagens são relativas aos pacotes que
chegam ao Python. Perdas anteriores ao nó ou por saturação da NFQUEUE não
ficam incluídas nos seus descartes de Token Bucket.

Uma paragem forçada com SIGKILL, corte de energia ou falha da VM pode impedir
a gravação e a limpeza. Se isso acontecer, a próxima execução que conseguir
ligar a fila limpa as nossas regras antes de as reinstalar. Se o contentor
ficar com erro, consulte os logs e confirme a limpeza na rede do n12 antes
de o remover com `sudo docker rm qos-policer-n12` e iniciar de novo.

## Primeiro ensaio após a revisão

No Video, inicie um servidor, se ainda não existir nessa porta.

```bash
iperf3 -s -B 10.0.11.20 -p 5202
```

No n1, envie o mesmo tráfego já usado na validação anterior.

```bash
iperf3 -c 10.0.11.20 -p 5202 -u -b 8M -l 1200 -t 30
```

Espere cerca de 5,86 Mbit/s de dados úteis, porque o limite IP também conta
os cabeçalhos IPv4 e UDP. O resultado depende da capacidade e da carga da VM.
Depois pare a VNF e consulte os contadores e o CSV.

Repita a verificação nos restantes clientes. Teste também dois fluxos do mesmo
cliente em simultâneo. Eles devem partilhar os 6 Mbit/s daquele IP.

## Mudanças e critérios de simplicidade

- A classe TokenBucket conserva o algoritmo já testado.
- O teste saiu da classe para testar.py, que pode ser executado separadamente.
- Todos os IPs e parâmetros da política estão no início de policer.py.
- Há um único callback, sem threads de reposição e sem impressão por pacote.
- As validações de IPv4 evitam interpretar pacotes incompletos.
- As funções separam apenas tarefas com finalidade própria.
- O Dockerfile inicia o serviço em vez de executar a demonstração do algoritmo.
- O programa usa uma cadeia própria para preservar as regras das outras VNFs.
- O CSV é gravado no final para reduzir operações de disco durante o tráfego.

## Checklist

- [ ] Seis IPs confirmados e configurados no código.
- [ ] Token Bucket independente por IP.
- [ ] Contadores de pacotes e bytes.
- [ ] CSV e JSON por execução.
- [ ] Arranque com identificação automática do namespace.
- [ ] Instalação e remoção das regras pelo programa.
- [ ] Testes locais do algoritmo e do callback.
- [ ] Construir e executar esta revisão na VM do utilizador.
- [ ] Revalidar os seis clientes com tráfego real.
- [ ] Testar dois serviços simultâneos do mesmo cliente.
- [ ] Integrar e verificar as marcas de classificação, firewall e monitorização.
- [ ] Repetir experiências e comparar taxas e bursts.
- [ ] Guardar medições de throughput, perda, jitter e latência.
- [ ] Preparar gráficos, análise, Git e demonstração.

O âmbito atual das regras é UDP/IPv4. TCP, IPv6, sentido inverso, prioridade
de voz e curvas temporais de taxa exigem alterações e validação próprias.

Verificação antes da entrega: algoritmo, parsing IPv4, contadores, preservação
do pacote, limpeza e ordem das operações testados localmente com mocks.
Scripts de shell verificados com bash -n. Docker e CORE não estão disponíveis
no ambiente de criação, pelo que esta revisão ainda precisa de execução na VM.

Referências técnicas usadas na integração:
- https://github.com/oremanj/python-netfilterqueue
- https://www.rfc-editor.org/rfc/rfc3290.html
- https://man7.org/linux/man-pages/man1/nsenter.1.html
