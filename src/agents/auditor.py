"""
Agente AUDITOR - Análise fiscal especializada (MODO CONSERVADOR)
"""
from typing import Optional
from pathlib import Path
import pandas as pd

from .base import BaseAgent
from ..models import (
    Mensagem, TipoMensagem, EmpresaConsolidada,
    NCMReceita, InconsistenciaFiscal, RelatorioAuditoria,
    NivelConfianca
)


class Auditor(BaseAgent):
    """
    Agente responsável pela análise fiscal especializada.
    Opera em MODO CONSERVADOR: só reporta inconsistências com alta certeza (>85%).
    """

    # Limiar de confiança para reportar (modo conservador)
    LIMIAR_CONFIANCA = 0.85

    def __init__(self, arquivo_ncm: Path = None):
        super().__init__("auditor")
        self.tabela_ncm: dict[str, NCMReceita] = {}
        self.arquivo_ncm = arquivo_ncm

        # Carregar tabela NCM se disponível
        if arquivo_ncm and arquivo_ncm.exists():
            self._carregar_tabela_ncm(arquivo_ncm)

    def processar(self, mensagem: Mensagem) -> Optional[Mensagem]:
        """Processa mensagem recebida do Analista"""
        if mensagem.tipo == TipoMensagem.DADOS_ANALISADOS:
            empresa = mensagem.payload
            if isinstance(empresa, EmpresaConsolidada):
                relatorio = self.executar(empresa)
                if relatorio:
                    return Mensagem(
                        origem=self.nome,
                        destino="tabeliao",
                        tipo=TipoMensagem.AUDITORIA_CONCLUIDA,
                        payload={"empresa": empresa, "relatorio": relatorio},
                        id_documento=mensagem.id_documento
                    )
        return None

    def executar(self, empresa: EmpresaConsolidada) -> Optional[RelatorioAuditoria]:
        """
        Executa auditoria fiscal em modo conservador.
        Só reporta inconsistências com alta certeza.
        """
        self.log(f"Iniciando auditoria fiscal para: {empresa.nome}")

        if not self.tabela_ncm:
            self.log("Tabela NCM não carregada, pulando auditoria", "warning")
            return None

        relatorio = RelatorioAuditoria(
            empresa=empresa.nome,
            cnpj=empresa.cnpj
        )

        total_ncms = 0
        total_produtos = 0

        # Analisar cada NCM da empresa
        for ncm, produtos in empresa.produtos_por_ncm.items():
            total_ncms += 1

            for produto in produtos:
                total_produtos += 1

                # Verificar se NCM existe na tabela oficial
                ncm_oficial = self._buscar_ncm(ncm)

                if not ncm_oficial:
                    # NCM não existe - alta confiança de erro
                    inconsistencia = InconsistenciaFiscal(
                        ncm_utilizado=ncm,
                        ncm_sugerido=None,
                        descricao_produto=produto.descricao,
                        motivo=f"NCM {ncm} não encontrado na tabela oficial da Receita Federal",
                        confianca=NivelConfianca.ALTA,
                        dis_afetadas=produto.ocorrencias.copy()
                    )
                    relatorio.inconsistencias.append(inconsistencia)
                    continue

                # Verificar compatibilidade descrição x NCM
                analise = self._analisar_compatibilidade(produto, ncm_oficial)

                if analise["inconsistencia"]:
                    inconsistencia = InconsistenciaFiscal(
                        ncm_utilizado=ncm,
                        ncm_sugerido=analise.get("ncm_sugerido"),
                        descricao_produto=produto.descricao,
                        motivo=analise["motivo"],
                        confianca=analise["confianca"],
                        descricao_ncm_atual=ncm_oficial.descricao_concatenada[:200],
                        descricao_ncm_sugerido=analise.get("descricao_sugerido", ""),
                        dis_afetadas=produto.ocorrencias.copy()
                    )
                    relatorio.inconsistencias.append(inconsistencia)

        relatorio.total_ncms_analisados = total_ncms
        relatorio.total_produtos_analisados = total_produtos

        # Log resultado
        total_reportar = relatorio.total_inconsistencias
        self.log(f"Auditoria concluída: {total_ncms} NCMs, {total_produtos} produtos, {total_reportar} inconsistências (alta confiança)")

        # Enviar para tabelião
        self.enviar_mensagem(
            destino="tabeliao",
            tipo=TipoMensagem.AUDITORIA_CONCLUIDA,
            payload={"empresa": empresa, "relatorio": relatorio},
            id_documento=empresa.cnpj
        )

        return relatorio

    def _carregar_tabela_ncm(self, arquivo: Path):
        """Carrega tabela de NCMs da Receita Federal"""
        self.log(f"Carregando tabela NCM de: {arquivo}")

        try:
            df = pd.read_excel(arquivo, skiprows=4, header=None)
            df.columns = ['Codigo', 'Descricao', 'Descricao_Concatenada',
                         'Data_Inicio', 'Data_Fim', 'Ato_Legal', 'Numero', 'Ano']

            # Filtrar apenas NCMs de produto (8 dígitos)
            df['Codigo_Str'] = df['Codigo'].astype(str)
            df_produtos = df[df['Codigo_Str'].str.match(r'^\d{4}\.\d{2}\.\d{2}$', na=False)]

            for _, row in df_produtos.iterrows():
                ncm = NCMReceita(
                    codigo=str(row['Codigo']),
                    descricao=str(row['Descricao']) if pd.notna(row['Descricao']) else "",
                    descricao_concatenada=str(row['Descricao_Concatenada']) if pd.notna(row['Descricao_Concatenada']) else "",
                    ato_legal=str(row['Ato_Legal']) if pd.notna(row['Ato_Legal']) else ""
                )
                self.tabela_ncm[ncm.codigo_limpo] = ncm

            self.log(f"Carregados {len(self.tabela_ncm)} NCMs de produto")

        except Exception as e:
            self.log(f"Erro ao carregar tabela NCM: {e}", "error")

    def carregar_tabela_ncm(self, arquivo: Path):
        """Método público para carregar tabela NCM"""
        self.arquivo_ncm = arquivo
        self._carregar_tabela_ncm(arquivo)

    def _buscar_ncm(self, ncm: str) -> Optional[NCMReceita]:
        """Busca NCM na tabela oficial"""
        ncm_limpo = ncm.replace(".", "").replace(" ", "").strip()
        return self.tabela_ncm.get(ncm_limpo)

    def _analisar_compatibilidade(self, produto, ncm_oficial: NCMReceita) -> dict:
        """
        Analisa compatibilidade entre descrição do produto e NCM.
        MODO CONSERVADOR: só retorna inconsistência se tiver alta certeza.
        """
        resultado = {
            "inconsistencia": False,
            "confianca": NivelConfianca.BAIXA,
            "motivo": "",
            "ncm_sugerido": None,
            "descricao_sugerido": ""
        }

        descricao_produto = produto.descricao.lower()
        hierarquia_ncm = ncm_oficial.descricao_concatenada.lower()

        # REGRA 1: Verificar termos contraditórios (ALTA CONFIANÇA)
        contradicoes = self._verificar_contradicoes(descricao_produto, hierarquia_ncm)
        if contradicoes["encontrou"]:
            resultado["inconsistencia"] = True
            resultado["confianca"] = NivelConfianca.ALTA
            resultado["motivo"] = contradicoes["motivo"]
            return resultado

        # REGRA 2: Verificar capítulo incompatível (ALTA CONFIANÇA)
        capitulo_check = self._verificar_capitulo(descricao_produto, ncm_oficial)
        if capitulo_check["incompativel"]:
            resultado["inconsistencia"] = True
            resultado["confianca"] = NivelConfianca.ALTA
            resultado["motivo"] = capitulo_check["motivo"]
            resultado["ncm_sugerido"] = capitulo_check.get("ncm_sugerido")
            resultado["descricao_sugerido"] = capitulo_check.get("descricao_sugerido", "")
            return resultado

        # REGRA 3: Termos-chave do produto não encontrados na hierarquia
        # (MÉDIA CONFIANÇA - não reportar em modo conservador)
        termos_check = self._verificar_termos_chave(descricao_produto, hierarquia_ncm)
        if termos_check["divergencia"]:
            resultado["inconsistencia"] = True
            resultado["confianca"] = NivelConfianca.MEDIA  # Não será reportado
            resultado["motivo"] = termos_check["motivo"]

        return resultado

    def _verificar_contradicoes(self, descricao: str, hierarquia: str) -> dict:
        """
        Verifica termos mutuamente exclusivos.
        Ex: produto diz "plástico" mas NCM é de "metal"
        """
        # Pares de termos contraditórios
        contradicoes = [
            (["plástico", "plastico", "pvc", "polietileno", "polipropileno"],
             ["metal", "aço", "ferro", "alumínio", "cobre", "latão"]),
            (["madeira", "mdf", "compensado"],
             ["metal", "aço", "ferro", "plástico"]),
            (["tecido", "algodão", "poliéster", "têxtil"],
             ["metal", "plástico", "vidro"]),
            (["eletrônico", "circuito", "chip", "processador"],
             ["mecânico", "manual"]),
            (["líquido", "fluido", "óleo"],
             ["sólido", "pó", "granulado"]),
        ]

        for grupo_a, grupo_b in contradicoes:
            # Verificar se descrição tem termo do grupo A
            termo_desc = None
            for termo in grupo_a:
                if termo in descricao:
                    termo_desc = termo
                    break

            if termo_desc:
                # Verificar se hierarquia NCM tem termo do grupo B
                for termo in grupo_b:
                    if termo in hierarquia and termo not in descricao:
                        return {
                            "encontrou": True,
                            "motivo": f"Produto indica '{termo_desc}' mas NCM refere-se a '{termo}'"
                        }

        return {"encontrou": False, "motivo": ""}

    def _verificar_capitulo(self, descricao: str, ncm: NCMReceita) -> dict:
        """
        Verifica se o capítulo do NCM é compatível com o produto.
        Capítulos têm categorias bem definidas.
        """
        capitulo = ncm.capitulo

        # Mapeamento de capítulos para categorias de produtos
        capitulos_categorias = {
            "84": ["máquina", "motor", "bomba", "compressor", "equipamento", "aparelho"],
            "85": ["elétrico", "eletrônico", "cabo", "fio", "bateria", "celular", "computador"],
            "39": ["plástico", "pvc", "polietileno", "resina"],
            "73": ["ferro", "aço", "parafuso", "porca", "tubo de ferro"],
            "76": ["alumínio"],
            "90": ["instrumento", "medição", "óptico", "precisão"],
            "94": ["móvel", "mobília", "cadeira", "mesa", "armário", "luminária"],
            "87": ["veículo", "automóvel", "carro", "moto", "peça automotiva"],
            "40": ["borracha", "pneu", "vedação"],
        }

        # Verificar incompatibilidade óbvia
        if capitulo in capitulos_categorias:
            termos_esperados = capitulos_categorias[capitulo]
            termos_outros = []

            # Coletar termos de outros capítulos
            for cap, termos in capitulos_categorias.items():
                if cap != capitulo:
                    termos_outros.extend(termos)

            # Verificar se descrição tem termo de outro capítulo mas não do atual
            termo_outro_encontrado = None
            for termo in termos_outros:
                if termo in descricao:
                    termo_outro_encontrado = termo
                    break

            if termo_outro_encontrado:
                # Verificar se nenhum termo do capítulo atual está presente
                tem_termo_atual = any(termo in descricao for termo in termos_esperados)

                if not tem_termo_atual:
                    # Tentar sugerir capítulo correto
                    for cap, termos in capitulos_categorias.items():
                        if termo_outro_encontrado in termos:
                            return {
                                "incompativel": True,
                                "motivo": f"Produto indica '{termo_outro_encontrado}' (capítulo {cap}) mas está classificado no capítulo {capitulo}",
                                "ncm_sugerido": f"Verificar capítulo {cap}"
                            }

        return {"incompativel": False, "motivo": ""}

    def _verificar_termos_chave(self, descricao: str, hierarquia: str) -> dict:
        """
        Verifica se termos-chave do produto aparecem na hierarquia do NCM.
        Retorna confiança MÉDIA (não reportado em modo conservador).
        """
        # Extrair palavras significativas da descrição (> 4 caracteres)
        palavras = [p for p in descricao.split() if len(p) > 4]

        # Palavras genéricas a ignorar
        ignorar = ["para", "com", "sem", "tipo", "modelo", "marca", "unidade",
                   "peça", "item", "produto", "outros", "demais"]

        palavras_significativas = [p for p in palavras if p not in ignorar]

        if not palavras_significativas:
            return {"divergencia": False, "motivo": ""}

        # Verificar quantas palavras aparecem na hierarquia
        encontradas = sum(1 for p in palavras_significativas if p in hierarquia)
        taxa = encontradas / len(palavras_significativas) if palavras_significativas else 1

        if taxa < 0.2 and len(palavras_significativas) >= 3:
            return {
                "divergencia": True,
                "motivo": f"Termos do produto ({', '.join(palavras_significativas[:3])}) não encontrados na descrição do NCM"
            }

        return {"divergencia": False, "motivo": ""}

    def obter_estatisticas(self) -> dict:
        """Retorna estatísticas do auditor"""
        return {
            "modo": "CONSERVADOR",
            "limiar_confianca": self.LIMIAR_CONFIANCA,
            "ncms_carregados": len(self.tabela_ncm),
            "arquivo_ncm": str(self.arquivo_ncm) if self.arquivo_ncm else None
        }
