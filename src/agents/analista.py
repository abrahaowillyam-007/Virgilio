"""
Agente ANALISTA - Organização e estruturação de dados
"""
from typing import Optional
from collections import defaultdict

from .base import BaseAgent
from ..models import (
    Mensagem, TipoMensagem, DeclaracaoImportacao,
    EmpresaConsolidada, ProdutoConsolidado, FornecedorConsolidado
)


class Analista(BaseAgent):
    """
    Agente responsável por organizar e estruturar os dados extraídos.
    Agrupa produtos por NCM e consolida informações de múltiplas DIs.
    """

    def __init__(self):
        super().__init__("analista")
        # Cache de empresas consolidadas
        self.empresas: dict[str, EmpresaConsolidada] = {}

    def processar(self, mensagem: Mensagem) -> Optional[Mensagem]:
        """Processa mensagem recebida do Leitor"""
        if mensagem.tipo == TipoMensagem.DADOS_EXTRAIDOS:
            declaracao = mensagem.payload
            if isinstance(declaracao, DeclaracaoImportacao):
                resultado = self.executar(declaracao)
                if resultado:
                    return Mensagem(
                        origem=self.nome,
                        destino="auditor",
                        tipo=TipoMensagem.DADOS_ANALISADOS,
                        payload=resultado,
                        id_documento=mensagem.id_documento
                    )
        return None

    def executar(self, declaracao: DeclaracaoImportacao) -> Optional[EmpresaConsolidada]:
        """
        Executa a análise e consolidação de uma declaração.
        Agrupa por empresa e NCM.
        """
        self.log(f"Analisando declaração: {declaracao.numero}")

        try:
            # Identificar empresa
            chave_empresa = self._normalizar_chave_empresa(
                declaracao.importador_cnpj,
                declaracao.importador_nome
            )

            # Obter ou criar empresa consolidada
            if chave_empresa not in self.empresas:
                self.empresas[chave_empresa] = EmpresaConsolidada(
                    cnpj=declaracao.importador_cnpj,
                    nome=declaracao.importador_nome,
                    nome_arquivo=declaracao.empresa_normalizada
                )
                self.log(f"Nova empresa registrada: {declaracao.importador_nome}")

            empresa = self.empresas[chave_empresa]

            # Verificar se declaração já foi processada
            if declaracao.numero in empresa.declaracoes_processadas:
                self.log(f"Declaração {declaracao.numero} já processada, pulando", "warning")
                return empresa

            # Processar itens (passando o tipo da declaração)
            tipo_declaracao = declaracao.tipo.value  # "DI" ou "DUIMP"
            for item in declaracao.itens:
                self._consolidar_item(empresa, item, declaracao.numero, tipo_declaracao)

            # Registrar declaração como processada
            empresa.declaracoes_processadas.append(declaracao.numero)

            self.log(f"Declaração consolidada. Total NCMs: {empresa.total_ncms}, Produtos: {empresa.total_produtos}")

            # Enviar para próximo agente
            self.enviar_mensagem(
                destino="auditor",
                tipo=TipoMensagem.DADOS_ANALISADOS,
                payload=empresa,
                id_documento=declaracao.numero
            )

            return empresa

        except Exception as e:
            self.log(f"Erro na análise: {e}", "error")
            return None

    def _normalizar_chave_empresa(self, cnpj: str, nome: str) -> str:
        """Cria chave única para identificar empresa"""
        if cnpj:
            # Usar CNPJ raiz (8 primeiros dígitos)
            cnpj_limpo = cnpj.replace(".", "").replace("/", "").replace("-", "")
            return cnpj_limpo[:8]
        else:
            # Fallback para nome normalizado
            return nome.lower().strip()[:20]

    def _consolidar_item(self, empresa: EmpresaConsolidada, item, numero_di: str, tipo: str = "DI"):
        """Consolida um item na estrutura da empresa"""
        ncm = item.ncm

        # Inicializar lista de produtos para o NCM se necessário
        if ncm not in empresa.produtos_por_ncm:
            empresa.produtos_por_ncm[ncm] = []

        # Procurar produto existente com mesma descrição e fornecedor
        produto_existente = self._encontrar_produto_similar(
            empresa.produtos_por_ncm[ncm],
            item.descricao,
            item.fornecedor
        )

        if produto_existente:
            # Atualizar produto existente
            produto_existente.adicionar_ocorrencia(
                numero_di,
                item.quantidade,
                item.valor_fob_usd,
                tipo
            )
        else:
            # Criar novo produto consolidado
            novo_produto = ProdutoConsolidado(
                descricao=item.descricao,
                ncm=ncm,
                fornecedor=item.fornecedor,
                quantidade_total=item.quantidade,
                unidade_medida=item.unidade_medida,
                valor_total_usd=item.valor_fob_usd,
                ocorrencias=[numero_di],
                ocorrencias_di=[numero_di] if tipo == "DI" else [],
                ocorrencias_duimp=[numero_di] if tipo == "DUIMP" else []
            )
            empresa.produtos_por_ncm[ncm].append(novo_produto)

        # Consolidar fornecedor
        self._consolidar_fornecedor(empresa, item, numero_di, tipo)

    def _consolidar_fornecedor(self, empresa: EmpresaConsolidada, item, numero_di: str, tipo: str = "DI"):
        """Consolida um fornecedor na estrutura da empresa"""
        if not item.fornecedor:
            return

        # Normalizar nome do fornecedor para chave
        chave_fornecedor = item.fornecedor.lower().strip()

        # Obter endereço do fornecedor (se disponível)
        endereco = getattr(item, 'fornecedor_endereco', '') or ''

        if chave_fornecedor not in empresa.fornecedores:
            # Criar novo fornecedor
            empresa.fornecedores[chave_fornecedor] = FornecedorConsolidado(
                nome=item.fornecedor,
                pais_origem=item.pais_origem or "",
                logradouro=endereco
            )

        fornecedor = empresa.fornecedores[chave_fornecedor]

        # Atualizar informações se estavam vazias
        if not fornecedor.pais_origem and item.pais_origem:
            fornecedor.pais_origem = item.pais_origem
        if not fornecedor.logradouro and endereco:
            fornecedor.logradouro = endereco

        # Adicionar ocorrência
        fornecedor.adicionar_ocorrencia(numero_di, tipo, item.descricao[:50])

    def _encontrar_produto_similar(
        self,
        produtos: list[ProdutoConsolidado],
        descricao: str,
        fornecedor: str
    ) -> Optional[ProdutoConsolidado]:
        """
        Encontra produto similar na lista.
        Usa comparação fuzzy para descrições parecidas.
        """
        descricao_norm = descricao.lower().strip()[:50]
        fornecedor_norm = fornecedor.lower().strip()

        for produto in produtos:
            # Comparação exata primeiro
            if (produto.descricao.lower().strip()[:50] == descricao_norm and
                produto.fornecedor.lower().strip() == fornecedor_norm):
                return produto

            # Comparação parcial (se descrição contém ou está contida)
            desc_produto = produto.descricao.lower().strip()
            if (descricao_norm in desc_produto or desc_produto in descricao_norm):
                if produto.fornecedor.lower().strip() == fornecedor_norm:
                    return produto

        return None

    def obter_empresa(self, cnpj: str = None, nome: str = None) -> Optional[EmpresaConsolidada]:
        """Obtém empresa consolidada por CNPJ ou nome"""
        if cnpj:
            chave = self._normalizar_chave_empresa(cnpj, "")
        elif nome:
            chave = self._normalizar_chave_empresa("", nome)
        else:
            return None

        return self.empresas.get(chave)

    def listar_empresas(self) -> list[EmpresaConsolidada]:
        """Lista todas as empresas consolidadas"""
        return list(self.empresas.values())

    def obter_estatisticas(self) -> dict:
        """Retorna estatísticas de consolidação"""
        total_empresas = len(self.empresas)
        total_declaracoes = sum(e.total_declaracoes for e in self.empresas.values())
        total_ncms = sum(e.total_ncms for e in self.empresas.values())
        total_produtos = sum(e.total_produtos for e in self.empresas.values())

        return {
            "total_empresas": total_empresas,
            "total_declaracoes": total_declaracoes,
            "total_ncms_unicos": total_ncms,
            "total_produtos": total_produtos,
            "empresas": [
                {
                    "nome": e.nome,
                    "cnpj": e.cnpj,
                    "declaracoes": e.total_declaracoes,
                    "ncms": e.total_ncms,
                    "produtos": e.total_produtos
                }
                for e in self.empresas.values()
            ]
        }
