"""
Parser para Declaração de Importação (DI) - Modelo Antigo
"""
import re
from pathlib import Path
from datetime import datetime
from typing import Optional

from .base import BaseParser, ParserFactory
from ..models import DeclaracaoImportacao, ItemImportacao, TipoDeclaracao


class DIParser(BaseParser):
    """Parser específico para DI (modelo antigo)"""

    # Padrões regex para extração de dados
    # TODO: Ajustar padrões após análise de PDFs reais
    PADRAO_NUMERO_DI = r"(?:DI|Declaração de Importação)[:\s]*(\d{2}/\d{7}-\d)"
    PADRAO_DATA = r"Data de Registro[:\s]*(\d{2}/\d{2}/\d{4})"
    PADRAO_CNPJ = r"CNPJ[:\s]*(\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2})"
    PADRAO_NCM = r"NCM[:\s]*(\d{4}\.\d{2}\.\d{2}|\d{8})"

    def detectar_tipo(self, arquivo_pdf: Path) -> bool:
        """Verifica se o PDF é uma DI (modelo antigo)"""
        try:
            texto = self.extrair_texto_pdf(arquivo_pdf)
            # DI antiga geralmente contém "Declaração de Importação" e não "DUIMP"
            eh_di = "declaração de importação" in texto.lower()
            nao_eh_duimp = "duimp" not in texto.lower()
            return eh_di and nao_eh_duimp
        except Exception as e:
            self.log_erro(f"Erro ao detectar tipo: {e}")
            return False

    def parse(self, arquivo_pdf: Path) -> Optional[DeclaracaoImportacao]:
        """Processa um PDF de DI e extrai os dados estruturados"""
        self.limpar_logs()

        try:
            texto = self.extrair_texto_pdf(arquivo_pdf)
            tabelas = self.extrair_tabelas_pdf(arquivo_pdf)

            # Extrair dados básicos da declaração
            numero = self._extrair_numero_di(texto)
            if not numero:
                self.log_erro("Não foi possível extrair o número da DI")
                return None

            data_registro = self._extrair_data_registro(texto)
            cnpj, nome = self._extrair_importador(texto)
            itens = self._extrair_itens(texto, tabelas)

            declaracao = DeclaracaoImportacao(
                numero=numero,
                tipo=TipoDeclaracao.DI,
                data_registro=data_registro,
                importador_cnpj=cnpj or "",
                importador_nome=nome or "",
                itens=itens,
                arquivo_origem=str(arquivo_pdf)
            )

            return declaracao

        except Exception as e:
            self.log_erro(f"Erro ao processar DI: {e}")
            return None

    def _extrair_numero_di(self, texto: str) -> Optional[str]:
        """Extrai o número da DI do texto"""
        match = re.search(self.PADRAO_NUMERO_DI, texto, re.IGNORECASE)
        if match:
            return match.group(1)
        # Tentar padrão alternativo
        # TODO: Adicionar mais padrões após análise de PDFs reais
        return None

    def _extrair_data_registro(self, texto: str) -> datetime:
        """Extrai a data de registro da DI"""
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
        # Esta é a parte mais complexa e depende do formato exato do PDF
        self.log_aviso("Extração de itens pendente - aguardando PDFs de exemplo")
        return itens


# Registrar o parser na factory
ParserFactory.registrar_parser(DIParser)
