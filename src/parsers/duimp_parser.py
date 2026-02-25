"""
Parser para DUIMP (Declaração Única de Importação) - Modelo Novo
"""
import re
from pathlib import Path
from datetime import datetime
from typing import Optional

from .base import BaseParser, ParserFactory
from ..models import DeclaracaoImportacao, ItemImportacao, TipoDeclaracao


class DUIMPParser(BaseParser):
    """Parser específico para DUIMP (modelo novo)"""

    # Padrões regex para extração de dados
    # TODO: Ajustar padrões após análise de PDFs reais
    PADRAO_NUMERO_DUIMP = r"(?:DUIMP|Declaração Única)[:\s]*(\d+BR\d+)"
    PADRAO_DATA = r"Data de Registro[:\s]*(\d{2}/\d{2}/\d{4})"
    PADRAO_CNPJ = r"CNPJ[:\s]*(\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2})"
    PADRAO_NCM = r"NCM[:\s]*(\d{4}\.\d{2}\.\d{2}|\d{8})"

    def detectar_tipo(self, arquivo_pdf: Path) -> bool:
        """Verifica se o PDF é uma DUIMP"""
        try:
            texto = self.extrair_texto_pdf(arquivo_pdf)
            # DUIMP contém "DUIMP" ou "Declaração Única de Importação"
            return "duimp" in texto.lower() or "declaração única" in texto.lower()
        except Exception as e:
            self.log_erro(f"Erro ao detectar tipo: {e}")
            return False

    def parse(self, arquivo_pdf: Path) -> Optional[DeclaracaoImportacao]:
        """Processa um PDF de DUIMP e extrai os dados estruturados"""
        self.limpar_logs()

        try:
            texto = self.extrair_texto_pdf(arquivo_pdf)
            tabelas = self.extrair_tabelas_pdf(arquivo_pdf)

            # Extrair dados básicos da declaração
            numero = self._extrair_numero_duimp(texto)
            if not numero:
                self.log_erro("Não foi possível extrair o número da DUIMP")
                return None

            data_registro = self._extrair_data_registro(texto)
            cnpj, nome = self._extrair_importador(texto)
            itens = self._extrair_itens(texto, tabelas)

            declaracao = DeclaracaoImportacao(
                numero=numero,
                tipo=TipoDeclaracao.DUIMP,
                data_registro=data_registro,
                importador_cnpj=cnpj or "",
                importador_nome=nome or "",
                itens=itens,
                arquivo_origem=str(arquivo_pdf)
            )

            return declaracao

        except Exception as e:
            self.log_erro(f"Erro ao processar DUIMP: {e}")
            return None

    def _extrair_numero_duimp(self, texto: str) -> Optional[str]:
        """Extrai o número da DUIMP do texto"""
        match = re.search(self.PADRAO_NUMERO_DUIMP, texto, re.IGNORECASE)
        if match:
            return match.group(1)
        # Tentar padrão alternativo
        # TODO: Adicionar mais padrões após análise de PDFs reais
        return None

    def _extrair_data_registro(self, texto: str) -> datetime:
        """Extrai a data de registro da DUIMP"""
        match = re.search(self.PADRAO_DATA, texto, re.IGNORECASE)
        if match:
            try:
                return datetime.strptime(match.group(1), "%d/%m/%Y").date()
            except ValueError:
                pass
        self.log_aviso("Data de registro não encontrada, usando data atual")
        return datetime.now().date()

    def _extrair_importador(self, texto: str) -> tuple[Optional[str], Optional[str]]:
        """Extrai CNPJ e nome do importador"""
        cnpj_match = re.search(self.PADRAO_CNPJ, texto)
        cnpj = cnpj_match.group(1) if cnpj_match else None
        # TODO: Extrair nome do importador
        return cnpj, None

    def _extrair_itens(self, texto: str, tabelas: list) -> list[ItemImportacao]:
        """Extrai os itens da declaração"""
        itens = []
        # TODO: Implementar extração de itens após análise de PDFs reais
        # A DUIMP tem estrutura diferente da DI antiga
        self.log_aviso("Extração de itens pendente - aguardando PDFs de exemplo")
        return itens


# Registrar o parser na factory
ParserFactory.registrar_parser(DUIMPParser)
