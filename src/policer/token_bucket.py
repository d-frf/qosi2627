"""Algoritmo Token Bucket para limitação de débito por classe DiffServ."""

from time import monotonic


class TokenBucket:
    def __init__(self, taxa_mbps, burst_bytes, relogio=monotonic):
        if taxa_mbps <= 0 or burst_bytes <= 0:
            raise ValueError("A taxa e o burst devem ser positivos.")

        # Os pacotes são medidos em bytes; a taxa é fornecida em Mbit/s decimais.
        self.taxa_bytes_segundo = taxa_mbps * 1_000_000 / 8
        self.capacidade = burst_bytes
        self.saldo = float(burst_bytes)
        self.relogio = relogio
        self.ultima_atualizacao = relogio()

    def permitir(self, tamanho_bytes):
        if tamanho_bytes <= 0:
            raise ValueError("O tamanho do pacote deve ser positivo.")

        agora = self.relogio()
        tempo_decorrido = max(0.0, agora - self.ultima_atualizacao)
        credito = tempo_decorrido * self.taxa_bytes_segundo
        self.saldo = min(self.capacidade, self.saldo + credito)
        self.ultima_atualizacao = agora

        if tamanho_bytes > self.saldo:
            return False

        self.saldo -= tamanho_bytes
        return True
