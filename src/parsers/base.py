"""
Parser base para declarações de importação
"""
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Optional
import pdfplumber

from ..models import DeclaracaoImportacao, TipoDeclaracao


class BaseParser(ABC):
    """Classe base para parsers de DI e DUIMP"""

    def __init__(self):
        self.erros: list[str] = []
        self.avisos: list[str] = []

    @abstractmethod
    def parse(self, arquivo_pdf: Path) -> Optional[DeclaracaoImportacao]:
        """Processa um arquivo PDF e retorna a declaração estruturada"""
        pass

    @abstractmethod
    def detectar_tipo(self, arquivo_pdf: Path) -> bool:
        """Verifica se este parser é adequado para o arquivo"""
        pass

    def extrair_texto_pdf(self, arquivo_pdf: Path) -> str:
        """Extrai todo o texto de um PDF"""
        texto_completo = []
        with pdfplumber.open(arquivo_pdf) as pdf:
            for pagina in pdf.pages:
                texto = pagina.extract_text()
                if texto:
                    texto_completo.append(texto)
        return "\n".join(texto_completo)

    def extrair_tabelas_pdf(self, arquivo_pdf: Path) -> list:
        """Extrai todas as tabelas de um PDF"""
        tabelas = []
        with pdfplumber.open(arquivo_pdf) as pdf:
            for pagina in pdf.pages:
                tabelas_pagina = pagina.extract_tables()
                if tabelas_pagina:
                    tabelas.extend(tabelas_pagina)
        return tabelas

    def log_erro(self, mensagem: str):
        """Registra um erro durante o parsing"""
        self.erros.append(mensagem)

    def log_aviso(self, mensagem: str):
        """Registra um aviso durante o parsing"""
        self.avisos.append(mensagem)

    def limpar_logs(self):
        """Limpa os logs de erro e aviso"""
        self.erros = []
        self.avisos = []


class ParserFactory:
    """Factory para criar o parser adequado para cada tipo de arquivo"""

    _parsers: list[type[BaseParser]] = []

    @classmethod
    def registrar_parser(cls, parser_class: type[BaseParser]):
        """Registra um parser na factory"""
        cls._parsers.append(parser_class)

    @classmethod
    def criar_parser(cls, arquivo_pdf: Path) -> Optional[BaseParser]:
        """Cria o parser adequado para o arquivo"""
        for parser_class in cls._parsers:
            parser = parser_class()
            if parser.detectar_tipo(arquivo_pdf):
                return parser
        return None

    @classmethod
    def parse_arquivo(cls, arquivo_pdf: Path) -> Optional[DeclaracaoImportacao]:
        """Processa um arquivo automaticamente detectando o tipo"""
        parser = cls.criar_parser(arquivo_pdf)
        if parser:
            return parser.parse(arquivo_pdf)
        return None
