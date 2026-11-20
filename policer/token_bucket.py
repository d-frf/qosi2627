"""Decide se um pacote cabe no limite de taxa de um cliente."""

from time import monotonic


class TokenBucket:
    def __init__(self, taxa_mbps, burst_bytes, relogio=monotonic):
        if taxa_mbps <= 0 or burst_bytes <= 0:
            raise ValueError("A taxa e o burst devem ser positivos.")

        # Os pacotes são medidos em bytes. A configuração usa Mbit/s decimais.
        self.taxa_bytes_segundo = taxa_mbps * 1_000_000 / 8
        self.capacidade = burst_bytes
        self.saldo = float(burst_bytes)

        # monotonic mede intervalos sem depender de ajustes na hora do sistema.
        # Nos testes podemos fornecer um relógio controlado.
        self.relogio = relogio
        self.ultima_atualizacao = relogio()

    def permitir(self, tamanho_bytes):
        if tamanho_bytes <= 0:
            raise ValueError("O tamanho do pacote deve ser positivo.")

        agora = self.relogio()
        tempo_decorrido = agora - self.ultima_atualizacao

        # Reconstitui o saldo apenas quando chega um pacote, sem threads.
        credito = tempo_decorrido * self.taxa_bytes_segundo
        self.saldo = min(self.capacidade, self.saldo + credito)
        self.ultima_atualizacao = agora

        if tamanho_bytes > self.saldo:
            return False

        self.saldo -= tamanho_bytes
        return True
