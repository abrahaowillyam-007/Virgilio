"""
Serviço de Pesquisa de Fornecedores
Busca informações de endereço/logradouro de fornecedores na internet
"""
import json
import re
from pathlib import Path
from typing import Optional, Dict
from datetime import datetime
import requests
from urllib.parse import quote_plus


class PesquisaFornecedor:
    """
    Serviço para pesquisar informações de fornecedores na internet.
    Usa cache local para evitar pesquisas repetidas.
    """

    def __init__(self, diretorio_cache: Path = None):
        self.diretorio_cache = diretorio_cache or Path("data/cache")
        self.diretorio_cache.mkdir(parents=True, exist_ok=True)
        self.arquivo_cache = self.diretorio_cache / "fornecedores_cache.json"
        self.cache: Dict[str, dict] = self._carregar_cache()

    def _carregar_cache(self) -> Dict[str, dict]:
        """Carrega cache de fornecedores pesquisados"""
        if self.arquivo_cache.exists():
            try:
                with open(self.arquivo_cache, 'r', encoding='utf-8') as f:
                    return json.load(f)
            except:
                pass
        return {}

    def _salvar_cache(self):
        """Salva cache de fornecedores"""
        with open(self.arquivo_cache, 'w', encoding='utf-8') as f:
            json.dump(self.cache, f, ensure_ascii=False, indent=2)

    def _gerar_chave_cache(self, nome: str, pais: str) -> str:
        """Gera chave única para o cache"""
        return f"{nome.lower().strip()}|{pais.lower().strip()}"

    def pesquisar_endereco(self, nome_fornecedor: str, pais_origem: str) -> Optional[str]:
        """
        Pesquisa o endereço de um fornecedor na internet.

        Args:
            nome_fornecedor: Nome da empresa fornecedora
            pais_origem: País de origem do fornecedor

        Returns:
            Endereço encontrado ou None
        """
        if not nome_fornecedor:
            return None

        # Verificar cache
        chave = self._gerar_chave_cache(nome_fornecedor, pais_origem)
        if chave in self.cache:
            return self.cache[chave].get('endereco')

        # Fazer pesquisa na web
        endereco = self._pesquisar_web(nome_fornecedor, pais_origem)

        # Salvar no cache
        self.cache[chave] = {
            'nome': nome_fornecedor,
            'pais': pais_origem,
            'endereco': endereco,
            'data_pesquisa': datetime.now().isoformat()
        }
        self._salvar_cache()

        return endereco

    def _pesquisar_web(self, nome: str, pais: str) -> Optional[str]:
        """
        Faz a pesquisa na web pelo endereço do fornecedor.
        Usa DuckDuckGo HTML para evitar necessidade de API key.
        """
        try:
            # Construir query de pesquisa
            query = f"{nome} {pais} address company"
            url = f"https://html.duckduckgo.com/html/?q={quote_plus(query)}"

            headers = {
                'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36'
            }

            response = requests.get(url, headers=headers, timeout=10)

            if response.status_code == 200:
                # Extrair possíveis endereços do HTML
                endereco = self._extrair_endereco_html(response.text, nome, pais)
                return endereco

        except Exception as e:
            print(f"Erro na pesquisa web: {e}")

        return None

    def _extrair_endereco_html(self, html: str, nome: str, pais: str) -> Optional[str]:
        """
        Extrai possível endereço do HTML de resultados de busca.
        Procura por padrões comuns de endereço.
        """
        # Padrões comuns de endereço
        padroes = [
            # Endereço com número e rua
            r'(\d+[A-Za-z]?\s+[\w\s,]+(?:Street|St|Road|Rd|Avenue|Ave|Boulevard|Blvd|Lane|Ln|Drive|Dr)[\w\s,]*(?:Suite|Ste|Floor|Fl|Room|Rm)?\s*\d*)',
            # Endereço chinês/asiático
            r'((?:Room|Rm|Unit|Floor|Fl)\s*\d+[A-Za-z]?[\w\s,]+(?:Building|Tower|Plaza|Centre|Center)[\w\s,]+)',
            # Endereço com cidade e país
            r'([\w\s]+,\s*[\w\s]+,\s*(?:China|Hong Kong|Taiwan|Vietnam|India|Korea|Japan|Thailand|Indonesia|Malaysia))',
        ]

        for padrao in padroes:
            matches = re.findall(padrao, html, re.IGNORECASE)
            if matches:
                # Retornar o primeiro match que parece válido
                for match in matches:
                    endereco = match.strip()
                    # Verificar se tem tamanho razoável
                    if 20 < len(endereco) < 200:
                        return endereco

        return None

    def pesquisar_lote(self, fornecedores: list) -> Dict[str, str]:
        """
        Pesquisa endereços de múltiplos fornecedores.

        Args:
            fornecedores: Lista de dicts com 'nome' e 'pais'

        Returns:
            Dicionário com nome -> endereço
        """
        resultados = {}

        for forn in fornecedores:
            nome = forn.get('nome', '')
            pais = forn.get('pais', '')

            if nome:
                endereco = self.pesquisar_endereco(nome, pais)
                resultados[nome] = endereco or "Não encontrado"

        return resultados

    def obter_cache(self) -> Dict[str, dict]:
        """Retorna todo o cache de fornecedores"""
        return self.cache.copy()

    def limpar_cache(self):
        """Limpa o cache de fornecedores"""
        self.cache = {}
        self._salvar_cache()
