"""
Base Agent e Orquestrador do Projeto Virgílio
"""
from abc import ABC, abstractmethod
from datetime import datetime
from typing import Optional, Callable
from pathlib import Path
import logging

from ..models import Mensagem, TipoMensagem

# Configurar logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)


class BaseAgent(ABC):
    """Classe base para todos os agentes"""

    def __init__(self, nome: str):
        self.nome = nome
        self.logger = logging.getLogger(f"virgilio.{nome}")
        self._orquestrador: Optional['Orquestrador'] = None
        self.historico_mensagens: list[Mensagem] = []

    def registrar_orquestrador(self, orquestrador: 'Orquestrador'):
        """Registra o orquestrador para comunicação"""
        self._orquestrador = orquestrador

    def enviar_mensagem(self, destino: str, tipo: TipoMensagem, payload, id_documento: str = ""):
        """Envia mensagem para outro agente via orquestrador"""
        if not self._orquestrador:
            self.logger.error("Orquestrador não registrado!")
            return

        mensagem = Mensagem(
            origem=self.nome,
            destino=destino,
            tipo=tipo,
            payload=payload,
            id_documento=id_documento
        )

        self.historico_mensagens.append(mensagem)
        self._orquestrador.rotear_mensagem(mensagem)

    def log(self, mensagem: str, nivel: str = "info"):
        """Registra log e envia para o orquestrador"""
        getattr(self.logger, nivel)(mensagem)

        if self._orquestrador:
            self.enviar_mensagem(
                destino="orquestrador",
                tipo=TipoMensagem.LOG,
                payload={"mensagem": mensagem, "nivel": nivel}
            )

    @abstractmethod
    def processar(self, mensagem: Mensagem) -> Optional[Mensagem]:
        """Processa uma mensagem recebida"""
        pass

    @abstractmethod
    def executar(self, *args, **kwargs):
        """Executa a tarefa principal do agente"""
        pass


class Orquestrador:
    """
    Orquestrador central que coordena a comunicação entre agentes.
    Implementa o padrão de barramento de mensagens.
    """

    def __init__(self):
        self.agentes: dict[str, BaseAgent] = {}
        self.fila_mensagens: list[Mensagem] = []
        self.historico: list[Mensagem] = []
        self.logger = logging.getLogger("virgilio.orquestrador")
        self.callbacks: list[Callable[[Mensagem], None]] = []

    def registrar_agente(self, agente: BaseAgent):
        """Registra um agente no orquestrador"""
        self.agentes[agente.nome] = agente
        agente.registrar_orquestrador(self)
        self.logger.info(f"Agente '{agente.nome}' registrado")

    def registrar_callback(self, callback: Callable[[Mensagem], None]):
        """Registra callback para receber notificações de mensagens"""
        self.callbacks.append(callback)

    def rotear_mensagem(self, mensagem: Mensagem):
        """Roteia uma mensagem para o agente destino"""
        self.historico.append(mensagem)
        self.logger.debug(str(mensagem))

        # Notificar callbacks
        for callback in self.callbacks:
            try:
                callback(mensagem)
            except Exception as e:
                self.logger.error(f"Erro em callback: {e}")

        # Rotear para agente destino
        if mensagem.destino in self.agentes:
            agente = self.agentes[mensagem.destino]
            try:
                resposta = agente.processar(mensagem)
                if resposta:
                    self.rotear_mensagem(resposta)
            except Exception as e:
                self.logger.error(f"Erro ao processar mensagem em {mensagem.destino}: {e}")
                self._enviar_erro(mensagem.origem, str(e), mensagem.id_documento)

    def _enviar_erro(self, destino: str, erro: str, id_documento: str):
        """Envia mensagem de erro"""
        mensagem = Mensagem(
            origem="orquestrador",
            destino=destino,
            tipo=TipoMensagem.ERRO,
            payload={"erro": erro},
            id_documento=id_documento
        )
        self.rotear_mensagem(mensagem)

    def processar_documento(self, arquivo_pdf: Path) -> dict:
        """
        Processa um documento PDF através do pipeline completo.
        Retorna o resultado consolidado.
        """
        self.logger.info(f"Iniciando processamento de: {arquivo_pdf.name}")

        resultado = {
            "arquivo": str(arquivo_pdf),
            "status": "iniciado",
            "etapas": [],
            "erros": [],
            "dados": None
        }

        try:
            # 1. Leitor extrai dados brutos
            if "leitor" not in self.agentes:
                raise ValueError("Agente Leitor não registrado")

            leitor = self.agentes["leitor"]
            dados_brutos = leitor.executar(arquivo_pdf)

            if not dados_brutos:
                resultado["status"] = "erro"
                resultado["erros"].append("Falha na extração de dados")
                return resultado

            resultado["etapas"].append("leitor_ok")

            # 2. Analista organiza por NCM
            if "analista" in self.agentes:
                analista = self.agentes["analista"]
                dados_organizados = analista.executar(dados_brutos)
                resultado["etapas"].append("analista_ok")
            else:
                dados_organizados = dados_brutos

            # 3. Auditor verifica inconsistências
            if "auditor" in self.agentes:
                auditor = self.agentes["auditor"]
                relatorio_auditoria = auditor.executar(dados_organizados)
                resultado["etapas"].append("auditor_ok")
                resultado["auditoria"] = relatorio_auditoria
            else:
                relatorio_auditoria = None

            # 4. Tabelião registra na planilha
            if "tabeliao" in self.agentes:
                tabeliao = self.agentes["tabeliao"]
                arquivo_saida = tabeliao.executar(dados_organizados, relatorio_auditoria)
                resultado["etapas"].append("tabeliao_ok")
                resultado["arquivo_saida"] = arquivo_saida

            resultado["status"] = "concluido"
            resultado["dados"] = dados_organizados

        except Exception as e:
            self.logger.error(f"Erro no processamento: {e}")
            resultado["status"] = "erro"
            resultado["erros"].append(str(e))

        return resultado

    def obter_estatisticas(self) -> dict:
        """Retorna estatísticas do orquestrador"""
        return {
            "agentes_registrados": list(self.agentes.keys()),
            "total_mensagens": len(self.historico),
            "mensagens_por_tipo": self._contar_por_tipo(),
            "mensagens_por_agente": self._contar_por_agente()
        }

    def _contar_por_tipo(self) -> dict:
        contagem = {}
        for msg in self.historico:
            tipo = msg.tipo.value
            contagem[tipo] = contagem.get(tipo, 0) + 1
        return contagem

    def _contar_por_agente(self) -> dict:
        contagem = {}
        for msg in self.historico:
            contagem[msg.origem] = contagem.get(msg.origem, 0) + 1
        return contagem
