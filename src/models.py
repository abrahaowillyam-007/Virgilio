"""
Modelos de dados do Projeto Virgílio
Sistema de Catálogo de Importações
"""
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Optional, Any
from enum import Enum
import uuid


class TipoDeclaracao(Enum):
    DI = "DI"  # Declaração de Importação (modelo antigo)
    DUIMP = "DUIMP"  # Declaração Única de Importação (modelo novo)


class StatusProcessamento(Enum):
    PENDENTE = "pendente"
    EM_PROCESSAMENTO = "em_processamento"
    CONCLUIDO = "concluido"
    ERRO = "erro"


class NivelConfianca(Enum):
    ALTA = "alta"          # > 85% - Auditor reporta
    MEDIA = "media"        # 60-85% - Auditor ignora (modo conservador)
    BAIXA = "baixa"        # < 60% - Auditor ignora


# =============================================================================
# MODELOS DE DADOS EXTRAÍDOS
# =============================================================================

@dataclass
class ItemImportacao:
    """Representa um item dentro de uma DI/DUIMP"""
    descricao: str
    ncm: str
    quantidade: float
    unidade_medida: str
    valor_fob_usd: float = 0.0
    valor_cif_usd: float = 0.0
    peso_liquido_kg: float = 0.0
    fornecedor: str = ""
    fornecedor_endereco: str = ""  # Logradouro/endereço do fornecedor
    pais_origem: str = ""
    numero_adicao: int = 0  # Número da adição na DI

    def __post_init__(self):
        # Normaliza NCM removendo pontos e espaços
        self.ncm_original = self.ncm
        self.ncm = self.ncm.replace(".", "").replace(" ", "").strip()

    @property
    def ncm_formatado(self) -> str:
        """Retorna NCM no formato XXXX.XX.XX"""
        ncm = self.ncm.zfill(8)
        return f"{ncm[:4]}.{ncm[4:6]}.{ncm[6:8]}"


@dataclass
class DeclaracaoImportacao:
    """Representa uma DI ou DUIMP completa"""
    numero: str
    tipo: TipoDeclaracao
    data_registro: date
    importador_cnpj: str
    importador_nome: str
    itens: list[ItemImportacao] = field(default_factory=list)

    # Dados adicionais
    valor_total_fob: float = 0.0
    valor_total_cif: float = 0.0
    peso_total_kg: float = 0.0

    # Metadados
    arquivo_origem: str = ""
    processado_em: Optional[datetime] = None
    id_processamento: str = field(default_factory=lambda: str(uuid.uuid4())[:8])

    @property
    def total_itens(self) -> int:
        return len(self.itens)

    @property
    def ncms_unicos(self) -> set[str]:
        return {item.ncm for item in self.itens}

    @property
    def empresa_normalizada(self) -> str:
        """Retorna nome da empresa normalizado para uso como nome de arquivo"""
        nome = self.importador_nome.strip()
        # Remove caracteres especiais
        for char in ['/', '\\', ':', '*', '?', '"', '<', '>', '|']:
            nome = nome.replace(char, '')
        return nome[:50]  # Limita tamanho


# =============================================================================
# MODELOS DE CONSOLIDAÇÃO
# =============================================================================

@dataclass
class ProdutoConsolidado:
    """Produto consolidado de múltiplas DIs/DUIMPs"""
    descricao: str
    ncm: str
    fornecedor: str
    quantidade_total: float = 0.0
    unidade_medida: str = ""
    valor_total_usd: float = 0.0
    ocorrencias: list[str] = field(default_factory=list)  # Lista de números de DI/DUIMP
    ocorrencias_di: list[str] = field(default_factory=list)  # Apenas DIs (não cadastradas)
    ocorrencias_duimp: list[str] = field(default_factory=list)  # Apenas DUIMPs (cadastradas)

    # Chave única para identificação
    _chave: str = field(init=False)

    def __post_init__(self):
        self._chave = f"{self.ncm}|{self.descricao.lower()[:50]}|{self.fornecedor.lower()}"

    @property
    def num_ocorrencias(self) -> int:
        return len(self.ocorrencias)

    @property
    def chave(self) -> str:
        return self._chave

    @property
    def cadastrado_sicomex(self) -> bool:
        """Retorna True se o produto tem pelo menos uma DUIMP (cadastrado no SICOMEX)"""
        return len(self.ocorrencias_duimp) > 0

    @property
    def status_cadastro(self) -> str:
        """Retorna o status de cadastro no SICOMEX"""
        # Se tem DUIMP (mesmo tendo DI também), está CADASTRADO
        if self.ocorrencias_duimp:
            return "CADASTRADO"
        else:
            return "NÃO CADASTRADO"

    def adicionar_ocorrencia(self, numero_di: str, quantidade: float, valor: float, tipo: str = "DI"):
        """Adiciona uma ocorrência deste produto"""
        if numero_di not in self.ocorrencias:
            self.ocorrencias.append(numero_di)
            # Separar por tipo
            if tipo == "DUIMP" or "BR" in numero_di.upper():
                if numero_di not in self.ocorrencias_duimp:
                    self.ocorrencias_duimp.append(numero_di)
            else:
                if numero_di not in self.ocorrencias_di:
                    self.ocorrencias_di.append(numero_di)
        self.quantidade_total += quantidade
        self.valor_total_usd += valor


@dataclass
class FornecedorConsolidado:
    """Fornecedor consolidado de múltiplas DIs/DUIMPs"""
    nome: str
    pais_origem: str = ""
    logradouro: str = ""  # Endereço/logradouro do fornecedor
    ocorrencias_di: list[str] = field(default_factory=list)
    ocorrencias_duimp: list[str] = field(default_factory=list)
    produtos: list[str] = field(default_factory=list)  # Lista de descrições de produtos

    @property
    def cadastrado_sicomex(self) -> bool:
        """Retorna True se o fornecedor tem pelo menos uma DUIMP"""
        return len(self.ocorrencias_duimp) > 0

    @property
    def status_cadastro(self) -> str:
        """Retorna o status de cadastro no SICOMEX"""
        if self.ocorrencias_duimp:
            return "CADASTRADO"
        else:
            return "NÃO CADASTRADO"

    @property
    def total_ocorrencias(self) -> int:
        return len(set(self.ocorrencias_di + self.ocorrencias_duimp))

    def adicionar_ocorrencia(self, numero_di: str, tipo: str = "DI", produto: str = ""):
        """Adiciona uma ocorrência deste fornecedor"""
        if tipo == "DUIMP" or "BR" in numero_di.upper():
            if numero_di not in self.ocorrencias_duimp:
                self.ocorrencias_duimp.append(numero_di)
        else:
            if numero_di not in self.ocorrencias_di:
                self.ocorrencias_di.append(numero_di)

        # Rastrear produtos do fornecedor
        if produto and produto not in self.produtos:
            self.produtos.append(produto)


@dataclass
class EmpresaConsolidada:
    """Dados consolidados de uma empresa importadora"""
    cnpj: str
    nome: str
    nome_arquivo: str  # Nome normalizado para arquivo
    produtos_por_ncm: dict[str, list[ProdutoConsolidado]] = field(default_factory=dict)
    fornecedores: dict[str, FornecedorConsolidado] = field(default_factory=dict)  # Fornecedores consolidados
    declaracoes_processadas: list[str] = field(default_factory=list)  # Números das DIs
    ultima_atualizacao: datetime = field(default_factory=datetime.now)

    @property
    def total_ncms(self) -> int:
        return len(self.produtos_por_ncm)

    @property
    def total_produtos(self) -> int:
        return sum(len(produtos) for produtos in self.produtos_por_ncm.values())

    @property
    def total_declaracoes(self) -> int:
        return len(self.declaracoes_processadas)

    @property
    def total_fornecedores(self) -> int:
        return len(self.fornecedores)

    @property
    def fornecedores_cadastrados(self) -> list[FornecedorConsolidado]:
        return [f for f in self.fornecedores.values() if f.cadastrado_sicomex]

    @property
    def fornecedores_nao_cadastrados(self) -> list[FornecedorConsolidado]:
        return [f for f in self.fornecedores.values() if not f.cadastrado_sicomex]


# =============================================================================
# MODELOS DE NCM (RECEITA FEDERAL)
# =============================================================================

@dataclass
class NCMReceita:
    """NCM da tabela oficial da Receita Federal"""
    codigo: str
    descricao: str
    descricao_concatenada: str  # Hierarquia completa
    data_inicio: Optional[date] = None
    data_fim: Optional[date] = None
    ato_legal: str = ""

    # Campos derivados
    _codigo_limpo: str = field(init=False)
    _hierarquia: list[str] = field(init=False)

    def __post_init__(self):
        self._codigo_limpo = self.codigo.replace(".", "").replace(" ", "").strip()
        # Extrai hierarquia da descrição concatenada
        self._hierarquia = [
            linha.strip()
            for linha in self.descricao_concatenada.split('\n')
            if linha.strip()
        ]

    @property
    def codigo_limpo(self) -> str:
        return self._codigo_limpo

    @property
    def hierarquia(self) -> list[str]:
        return self._hierarquia

    @property
    def capitulo(self) -> str:
        """Retorna o capítulo (2 primeiros dígitos)"""
        return self._codigo_limpo[:2]

    @property
    def posicao(self) -> str:
        """Retorna a posição (4 primeiros dígitos)"""
        return self._codigo_limpo[:4]

    def contem_termo(self, termo: str) -> bool:
        """Verifica se o termo está na descrição concatenada"""
        return termo.lower() in self.descricao_concatenada.lower()


# =============================================================================
# MODELOS DE AUDITORIA
# =============================================================================

@dataclass
class InconsistenciaFiscal:
    """Resultado de análise de inconsistência fiscal"""
    ncm_utilizado: str
    ncm_sugerido: Optional[str]
    descricao_produto: str
    motivo: str
    confianca: NivelConfianca
    impacto_estimado: str = ""
    dis_afetadas: list[str] = field(default_factory=list)

    # Detalhes da análise
    descricao_ncm_atual: str = ""
    descricao_ncm_sugerido: str = ""

    @property
    def deve_reportar(self) -> bool:
        """Em modo conservador, só reporta alta confiança"""
        return self.confianca == NivelConfianca.ALTA


@dataclass
class RelatorioAuditoria:
    """Relatório completo de auditoria de uma empresa"""
    empresa: str
    cnpj: str
    data_geracao: datetime = field(default_factory=datetime.now)
    inconsistencias: list[InconsistenciaFiscal] = field(default_factory=list)
    total_ncms_analisados: int = 0
    total_produtos_analisados: int = 0

    @property
    def total_inconsistencias(self) -> int:
        return len([i for i in self.inconsistencias if i.deve_reportar])

    @property
    def inconsistencias_por_ncm(self) -> dict[str, list[InconsistenciaFiscal]]:
        resultado = {}
        for inc in self.inconsistencias:
            if inc.deve_reportar:
                if inc.ncm_utilizado not in resultado:
                    resultado[inc.ncm_utilizado] = []
                resultado[inc.ncm_utilizado].append(inc)
        return resultado


# =============================================================================
# MODELOS DE MENSAGENS ENTRE AGENTES
# =============================================================================

class TipoMensagem(Enum):
    DADOS_EXTRAIDOS = "dados_extraidos"
    DADOS_ANALISADOS = "dados_analisados"
    AUDITORIA_CONCLUIDA = "auditoria_concluida"
    ERRO = "erro"
    AVISO = "aviso"
    LOG = "log"


@dataclass
class Mensagem:
    """Mensagem trocada entre agentes"""
    origem: str           # "leitor", "analista", "auditor", "tabeliao"
    destino: str
    tipo: TipoMensagem
    payload: Any
    timestamp: datetime = field(default_factory=datetime.now)
    id_documento: str = ""  # Rastrear qual DI está sendo processada
    id_mensagem: str = field(default_factory=lambda: str(uuid.uuid4())[:8])

    def __str__(self):
        return f"[{self.timestamp.strftime('%H:%M:%S')}] {self.origem} → {self.destino}: {self.tipo.value}"
