"""
Agente LEITOR - Extração de dados de PDFs de DI e DUIMP
Calibrado com exemplos reais de documentos
"""
import re
from pathlib import Path
from datetime import datetime
from typing import Optional
import pdfplumber

from .base import BaseAgent
from ..models import (
    Mensagem, TipoMensagem, DeclaracaoImportacao,
    ItemImportacao, TipoDeclaracao
)


class Leitor(BaseAgent):
    """
    Agente responsável pela primeira filtragem de dados.
    Extrai informações brutas dos PDFs de DI e DUIMP.

    Formatos suportados:
    - DI: Número formato XX/XXXXXXX-X (ex: 25/1904333-3)
    - DUIMP: Número formato XXBRXXXXXXXXXXXX-X (ex: 26BR0000045463-0)
    """

    def __init__(self):
        super().__init__("leitor")

        # =====================================================================
        # PADRÕES PARA DI (MODELO ANTIGO)
        # Baseado em: ExtratoDI - 2025-09-11T090512.828.pdf
        # =====================================================================
        self.padroes_di = {
            "numero": [
                r"Declaração:\s*(\d{2}/\d{7}-\d)",
                r"(?:DI|Declaração de Importação)[:\s]*(\d{2}/\d{7}-\d)",
                r"(\d{2}/\d{7}-\d)"
            ],
            "data_registro": [
                r"Data do Registro:\s*(\d{2}/\d{2}/\d{4})",
                r"Data de Registro[:\s]*(\d{2}/\d{2}/\d{4})"
            ],
            "importador_cnpj": [
                r"CNPJ:\s*(\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2})",
                r"Importador\s*CNPJ:\s*(\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2})"
            ],
            "importador_nome": [
                r"CNPJ:\s*\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}\s+([A-ZÁÉÍÓÚÀÈÌÒÙÂÊÎÔÛÃÕÇ\s\-\.]+(?:LTDA|S\.?A\.?|ME|EPP|EIRELI))",
                r"Importador\s*CNPJ:\s*\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}\s+(.+?)(?:\n|Adquirente)"
            ],
            "quantidade_adicoes": r"Quantidade de Adições:\s*(\d+)",
            "vmle": r"VMLE:\s*(?:DOLAR[^0-9]*)?([\d\.,]+)",
            "frete": r"Frete:\s*(?:DOLAR[^0-9]*)?([\d\.,]+)"
        }

        # Padrão para extrair adições da DI
        self.padrao_adicao_di = r"""
            Adição:\s*[\d/\-]+\s*/\s*(\d+).*?  # Número da adição
            (?:Exportador|Nome):\s*(.+?)\n.*?   # Fornecedor
            País\s*de\s*Origem:\s*(.+?)\n.*?    # País
            NCM\s+(\d{4}\.\d{2}\.\d{2}).*?      # NCM
            Peso\s*Líquido[^:]*:\s*([\d\.,]+).*?  # Peso
            Descrição\s*Detalhada.*?
            Qtde:\s*([\d\.,]+)\s*(\w+).*?       # Quantidade e unidade
            (?:VUCV|Valor).*?([\d\.,]+).*?     # Valor unitário
            REF\.?:\s*(.+?)(?:\s*-\s*|\n)(.+?)(?=Qtde:|Imposto|$)  # Ref e descrição
        """

        # =====================================================================
        # PADRÕES PARA DUIMP (MODELO NOVO)
        # Baseado em: DUIMP-BL NASVIT28888.pdf
        # =====================================================================
        self.padroes_duimp = {
            "numero": [
                r"Extrato da Duimp\s+(\d{2}BR\d{10}-\d)",
                r"DUIMP[:\s]*(\d{2}BR\d{10}-\d)",
                r"(\d{2}BR\d{10}-\d)"
            ],
            "data_registro": [
                r"Declaração registrada.*?(\d{2}/\d{2}/\d{4})",
                r"Data.*?registro.*?(\d{2}/\d{2}/\d{4})"
            ],
            "importador_cnpj": [
                r"CNPJ do importador:\s*(\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2})",
                r"(\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2})"
            ],
            "importador_nome": [
                r"Nome do importador:\s*(.+?)(?:\n|Endereço)",
                r"CNPJ do importador:.*?Nome do importador:\s*(.+?)\n"
            ],
            "vmle": r"VMLE\s*[\.:]+\s*(?:USD)?\s*([\d\.,]+)",
            "frete": r"Frete\s*Internacional\s*(?:USD)?[:\s]*([\d\.,]+)"
        }

    def processar(self, mensagem: Mensagem) -> Optional[Mensagem]:
        """Processa mensagem recebida"""
        return None

    def executar(self, arquivo_pdf: Path) -> Optional[DeclaracaoImportacao]:
        """
        Executa a extração de dados de um PDF.
        Detecta automaticamente se é DI ou DUIMP.
        """
        self.log(f"Iniciando leitura de: {arquivo_pdf.name}")

        try:
            # Extrair texto completo do PDF
            texto_completo = self._extrair_texto_pdf(arquivo_pdf)

            if not texto_completo:
                self.log("PDF vazio ou não legível", "error")
                return None

            # Detectar tipo de declaração
            tipo = self._detectar_tipo(texto_completo)
            self.log(f"Tipo detectado: {tipo.value}")

            # Processar conforme o tipo
            if tipo == TipoDeclaracao.DUIMP:
                declaracao = self._processar_duimp(texto_completo, arquivo_pdf)
            else:
                declaracao = self._processar_di(texto_completo, arquivo_pdf)

            if declaracao:
                self.log(f"Declaração {declaracao.numero} processada: {declaracao.total_itens} itens")

                # Enviar para próximo agente
                self.enviar_mensagem(
                    destino="analista",
                    tipo=TipoMensagem.DADOS_EXTRAIDOS,
                    payload=declaracao,
                    id_documento=declaracao.numero
                )

            return declaracao

        except Exception as e:
            self.log(f"Erro na extração: {e}", "error")
            import traceback
            self.log(traceback.format_exc(), "error")
            return None

    def _extrair_texto_pdf(self, arquivo_pdf: Path) -> str:
        """Extrai todo o texto do PDF"""
        texto_completo = []

        with pdfplumber.open(arquivo_pdf) as pdf:
            for pagina in pdf.pages:
                texto = pagina.extract_text()
                if texto:
                    texto_completo.append(texto)

        return "\n\n--- NOVA PÁGINA ---\n\n".join(texto_completo)

    def _detectar_tipo(self, texto: str) -> TipoDeclaracao:
        """Detecta se é DI ou DUIMP"""
        texto_lower = texto.lower()

        # DUIMP tem padrões específicos
        if "duimp" in texto_lower or "extrato da duimp" in texto_lower:
            return TipoDeclaracao.DUIMP

        if re.search(r"\d{2}BR\d{10}-\d", texto):
            return TipoDeclaracao.DUIMP

        return TipoDeclaracao.DI

    # =========================================================================
    # PROCESSAMENTO DE DI (MODELO ANTIGO)
    # =========================================================================

    def _processar_di(self, texto: str, arquivo_pdf: Path) -> Optional[DeclaracaoImportacao]:
        """Processa uma DI (modelo antigo)"""
        self.log("Processando como DI (modelo antigo)")

        # Extrair dados básicos
        numero = self._extrair_campo(texto, self.padroes_di["numero"])
        data_registro = self._extrair_data(texto, self.padroes_di["data_registro"])
        cnpj = self._extrair_campo(texto, self.padroes_di["importador_cnpj"])
        nome = self._extrair_nome_empresa_di(texto, cnpj)

        if not numero:
            # Tentar extrair do nome do arquivo
            match = re.search(r"(\d{2}/\d{7}-\d)", arquivo_pdf.name)
            if match:
                numero = match.group(1)
            else:
                numero = f"DI-{datetime.now().strftime('%Y%m%d%H%M%S')}"

        self.log(f"DI: {numero}, Empresa: {nome}")

        # Extrair itens (adições)
        itens = self._extrair_itens_di(texto)

        # Criar declaração
        declaracao = DeclaracaoImportacao(
            numero=numero,
            tipo=TipoDeclaracao.DI,
            data_registro=data_registro,
            importador_cnpj=cnpj or "",
            importador_nome=nome or "",
            itens=itens,
            arquivo_origem=str(arquivo_pdf),
            processado_em=datetime.now()
        )

        # Calcular totais
        declaracao.valor_total_fob = sum(i.valor_fob_usd for i in itens)
        declaracao.peso_total_kg = sum(i.peso_liquido_kg for i in itens)

        return declaracao

    def _extrair_nome_empresa_di(self, texto: str, cnpj: str) -> Optional[str]:
        """Extrai nome da empresa na DI"""
        if cnpj:
            # Procurar nome após o CNPJ
            padrao = rf"{re.escape(cnpj)}\s+([A-ZÁÉÍÓÚÀÈÌÒÙÂÊÎÔÛÃÕÇ][A-ZÁÉÍÓÚÀÈÌÒÙÂÊÎÔÛÃÕÇ\s\-\.&]+)"
            match = re.search(padrao, texto)
            if match:
                nome = match.group(1).strip()
                # Limpar nome
                nome = re.sub(r'\s+', ' ', nome)
                return nome[:100]

        return self._extrair_campo(texto, self.padroes_di["importador_nome"])

    def _extrair_itens_di(self, texto: str) -> list[ItemImportacao]:
        """
        Extrai itens/adições da DI.

        Estrutura da DI (formato completo):
        - Cada Adição tem: NCM, Fornecedor, País, Peso, Valor total (VCMV)
        - Dentro de cada Adição, há múltiplas linhas de quantidade:
          Qtde: 6.500,00000 PECAS VUCV: 0,4460957 DOLAR DOS EUA
          REF.: KTS-C-1023 - DESCRIÇÃO DO PRODUTO...

        Estrutura da DI (formato resumido):
        - Apenas 1 adição, informações condensadas
        - REF no formato: -N/REGISTRO:--8038----/REF.:-MOBILE-SCREEN-FILM---
        """
        itens = []

        # Dividir por adições (formato padrão: "Adição: XX/XXXXXXX-X / 001")
        partes = re.split(r"Adição:\s*[\d/\-]+\s*/\s*(\d+)", texto)

        # Se não encontrou adições no formato padrão, tentar formato resumido
        if len(partes) <= 1:
            return self._extrair_itens_di_resumido(texto)

        for i in range(1, len(partes), 2):
            if i + 1 >= len(partes):
                break

            num_adicao = partes[i]
            conteudo = partes[i + 1]

            # Extrair NCM
            ncm_match = re.search(r"NCM\s+(\d{4}\.\d{2}\.\d{2})", conteudo)
            ncm = ncm_match.group(1) if ncm_match else ""

            # Extrair fornecedor
            fornec_match = re.search(r"(?:Exportador|Nome):\s*(.+?)(?:\n|País)", conteudo, re.DOTALL)
            fornecedor = fornec_match.group(1).strip() if fornec_match else ""

            # Extrair país
            pais_match = re.search(r"País\s*de\s*Origem:\s*(.+?)(?:\n|$)", conteudo)
            pais = pais_match.group(1).strip() if pais_match else ""

            # Extrair peso total da adição
            peso_match = re.search(r"Peso\s*Líquido[^:]*:\s*([\d\.,]+)", conteudo)
            peso_total = self._converter_numero(peso_match.group(1)) if peso_match else 0

            # Extrair valor total VCMV da adição
            vcmv_match = re.search(r"VCMV:\s*([\d\.,]+)", conteudo)
            valor_total = self._converter_numero(vcmv_match.group(1)) if vcmv_match else 0

            # ===== EXTRAIR MÚLTIPLAS LINHAS DE QUANTIDADE =====
            # Formato 1: Qtde: 6.500,00000 PECAS VUCV: 0,4460957 DOLAR DOS EUA
            #            REF.: KTS-C-1023 - DESCRIÇÃO...
            # Formato 2: Qtde: 3,00000 PECAS VUCV: 105,4092039 DOLAR DOS EUA
            #            REF. TEC343010000-008 - DESCRIÇÃO...
            # Formato 3: Qtde: 47.520,00000 UNIDADE VUCV: 0,1654588 DOLAR DOS EUA
            #            COD. WSDA24110096 - DESCRIÇÃO...

            # Encontrar todas as linhas "Qtde:" seguidas de "REF.", "REF.:" ou "COD."
            padrao_qtde = r"Qtde:\s*([\d\.,]+)\s*(\w+)\s+VUCV:\s*([\d\.,]+)[^\n]*\n\s*(?:REF\.?:?|COD\.?:?)\s*(.+?)(?=\nQtde:|\nImposto|\n\n|$)"
            matches = re.findall(padrao_qtde, conteudo, re.DOTALL)

            if matches:
                qtd_total_linhas = sum(self._converter_numero(m[0]) for m in matches)

                for qtd_str, unidade, vucv_str, descricao_raw in matches:
                    quantidade = self._converter_numero(qtd_str)
                    vucv = self._converter_numero(vucv_str)

                    # Limpar descrição (remover quebras de linha extras)
                    descricao = re.sub(r'\s+', ' ', descricao_raw.strip())[:200]

                    # Calcular valor proporcional
                    valor_item = quantidade * vucv if vucv > 0 else (valor_total * quantidade / qtd_total_linhas if qtd_total_linhas > 0 else valor_total)
                    peso_item = peso_total * quantidade / qtd_total_linhas if qtd_total_linhas > 0 else peso_total

                    item = ItemImportacao(
                        descricao=descricao,
                        ncm=ncm,
                        quantidade=quantidade,
                        unidade_medida=unidade.upper(),
                        valor_fob_usd=valor_item,
                        peso_liquido_kg=peso_item,
                        fornecedor=fornecedor,
                        pais_origem=pais,
                        numero_adicao=int(num_adicao)
                    )
                    itens.append(item)
            else:
                # Fallback 1: Tentar extrair descrição do formato padrão
                desc_match = re.search(r"REF\.?:?\s*(.+?)(?=Imposto|$)", conteudo, re.DOTALL)

                # Fallback 2: Formato condensado com traços
                # Ex: -N/REGISTRO:--8038----/REF.:-MOBILE-SCREEN-FILM----------------
                if not desc_match or len(desc_match.group(1).strip()) < 5:
                    desc_match = re.search(r"/REF\.?:?-*(.+?)(?:-{3,}|$)", conteudo)

                if desc_match:
                    descricao = desc_match.group(1).strip()
                    # Limpar traços do formato condensado
                    descricao = re.sub(r'-+', ' ', descricao)
                    descricao = re.sub(r'\s+', ' ', descricao).strip()[:200]
                else:
                    descricao = f"Adição {num_adicao}"

                # Tentar extrair quantidade do formato condensado ou padrão
                qtd_match = re.search(r"Qtde:\s*([\d\.,]+)\s*(\w+)", conteudo)
                if qtd_match:
                    quantidade = self._converter_numero(qtd_match.group(1))
                    unidade = qtd_match.group(2).upper()
                else:
                    quantidade = 1
                    unidade = "UN"

                item = ItemImportacao(
                    descricao=descricao,
                    ncm=ncm,
                    quantidade=quantidade,
                    unidade_medida=unidade,
                    valor_fob_usd=valor_total,
                    peso_liquido_kg=peso_total,
                    fornecedor=fornecedor,
                    pais_origem=pais,
                    numero_adicao=int(num_adicao)
                )
                itens.append(item)

        self.log(f"Extraídos {len(itens)} itens da DI")
        return itens

    def _extrair_itens_di_resumido(self, texto: str) -> list[ItemImportacao]:
        """
        Extrai itens de DI em formato resumido (sem seções de Adição padrão).
        Formato condensado: -N/REGISTRO:--8038----/REF.:-MOBILE-SCREEN-FILM---
        """
        itens = []

        # Extrair NCM
        ncm_match = re.search(r"NCM[\s:]+(\d{4}\.\d{2}\.\d{2})", texto)
        ncm = ncm_match.group(1) if ncm_match else ""

        # Extrair fornecedor (formato resumido pode não ter)
        fornec_match = re.search(r"(?:Exportador|Nome):\s*(.+?)(?:\n|País)", texto, re.DOTALL)
        fornecedor = fornec_match.group(1).strip() if fornec_match else ""

        # Extrair país
        pais_match = re.search(r"País\s*(?:de\s*)?(?:Aquisição|Origem):\s*(.+?)(?:\n|$)", texto)
        pais = pais_match.group(1).strip() if pais_match else ""

        # Extrair peso
        peso_match = re.search(r"Peso\s*Líquido[^:]*:\s*([\d\.,]+)", texto)
        peso = self._converter_numero(peso_match.group(1)) if peso_match else 0

        # Extrair valor VMLE ou VMLD
        vmle_match = re.search(r"VMLE[:\s]+(?:DOLAR[^0-9]*)?([\d\.,]+)", texto)
        if not vmle_match:
            vmle_match = re.search(r"VMLD[:\s]+(?:DOLAR[^0-9]*)?([\d\.,]+)", texto)
        valor = self._converter_numero(vmle_match.group(1)) if vmle_match else 0

        # Extrair descrição do formato condensado
        # Formato: -N/REGISTRO:--8038----/REF.:-MOBILE-SCREEN-FILM---
        desc_match = re.search(r"/REF\.?:?-*(.+?)(?:-{3,}|\n|$)", texto)
        if desc_match:
            descricao = desc_match.group(1).strip()
            descricao = re.sub(r'-+', ' ', descricao)
            descricao = re.sub(r'\s+', ' ', descricao).strip()[:200]
        else:
            descricao = "Item importado"

        # Extrair quantidade se disponível
        qtd_match = re.search(r"Qtde[:\s]+([\d\.,]+)\s*(\w+)", texto)
        if qtd_match:
            quantidade = self._converter_numero(qtd_match.group(1))
            unidade = qtd_match.group(2).upper()
        else:
            quantidade = 1
            unidade = "UN"

        if ncm or descricao:
            item = ItemImportacao(
                descricao=descricao,
                ncm=ncm,
                quantidade=quantidade,
                unidade_medida=unidade,
                valor_fob_usd=valor,
                peso_liquido_kg=peso,
                fornecedor=fornecedor,
                pais_origem=pais,
                numero_adicao=1
            )
            itens.append(item)

        self.log(f"Extraídos {len(itens)} itens da DI (formato resumido)")
        return itens

    # =========================================================================
    # PROCESSAMENTO DE DUIMP (MODELO NOVO)
    # =========================================================================

    def _processar_duimp(self, texto: str, arquivo_pdf: Path) -> Optional[DeclaracaoImportacao]:
        """Processa uma DUIMP (modelo novo)"""
        self.log("Processando como DUIMP (modelo novo)")

        # Extrair dados básicos
        numero = self._extrair_campo(texto, self.padroes_duimp["numero"])
        cnpj = self._extrair_campo(texto, self.padroes_duimp["importador_cnpj"])

        # Extrair nome (separado do CNPJ)
        # Formato: "Nome do importador:\n CONEXAO IMPORTADORA E EXPORTADORA LTDA"
        nome_match = re.search(
            r"Nome do importador:\s*\n?\s*(.+?)(?:\n|Endereço)",
            texto,
            re.DOTALL
        )
        if nome_match:
            nome = nome_match.group(1).strip()
            nome = re.sub(r'\s+', ' ', nome)
            # Remover CNPJ do início se presente
            nome = re.sub(r'^\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}\s*', '', nome)
        else:
            nome = self._extrair_campo(texto, self.padroes_duimp["importador_nome"]) or ""

        # Extrair data do histórico (formato: "23/01/2026, Declaração registrada")
        data_match = re.search(r"(\d{2}/\d{2}/\d{4}),?\s*(?:\d{2}:\d{2})?\s*Declaração registrada", texto)
        if data_match:
            data_registro = datetime.strptime(data_match.group(1), "%d/%m/%Y").date()
        else:
            # Tentar outro formato
            data_match2 = re.search(r"Declaração registrada\s+[\d\.\-]+\s+(\d{2}/\d{2}/\d{4})", texto)
            if data_match2:
                data_registro = datetime.strptime(data_match2.group(1), "%d/%m/%Y").date()
            else:
                data_registro = datetime.now().date()

        if not numero:
            match = re.search(r"(\d{2}BR\d{10}-\d)", arquivo_pdf.name)
            if match:
                numero = match.group(1)
            else:
                numero = f"DUIMP-{datetime.now().strftime('%Y%m%d%H%M%S')}"

        self.log(f"DUIMP: {numero}, Empresa: {nome}")

        # Extrair itens
        itens = self._extrair_itens_duimp(texto)

        # Criar declaração
        declaracao = DeclaracaoImportacao(
            numero=numero,
            tipo=TipoDeclaracao.DUIMP,
            data_registro=data_registro,
            importador_cnpj=cnpj or "",
            importador_nome=nome or "",
            itens=itens,
            arquivo_origem=str(arquivo_pdf),
            processado_em=datetime.now()
        )

        # Calcular totais
        declaracao.valor_total_fob = sum(i.valor_fob_usd for i in itens)
        declaracao.peso_total_kg = sum(i.peso_liquido_kg for i in itens)

        return declaracao

    def _extrair_itens_duimp(self, texto: str) -> list[ItemImportacao]:
        """
        Extrai itens da DUIMP.

        Estrutura do PDF DUIMP (campos em linhas separadas):
        - Código do produto: Versão:
          1 - REF.: DESCRIÇÃO DO PRODUTO
        - NCM:
          6106.2000 - - DESCRIÇÃO DO NCM
        - País de origem: Número de Identificação:
          Hong Kong - HK CÓDIGO
        - Código do Exportador Estrangeiro: Versão:
          CÓDIGO - NOME DO EXPORTADOR
        - Unidade estatística: Quantidade na unidade estatística:
          UNIDADE QUANTIDADE
        - Peso líquido (kg): Quantidade na unidade comercializada:
          PESO QUANTIDADE
        - Valor total na condição de venda:
          VALOR
        """
        itens = []

        # Dividir por itens (Item 00001, Item 00002, etc.)
        partes = re.split(r"(?:Extrato da Duimp[^:]+:\s*)?Item\s+(\d{5})", texto)

        for i in range(1, len(partes), 2):
            if i + 1 >= len(partes):
                break

            num_item = partes[i]
            conteudo = partes[i + 1]

            # ===== NCM =====
            # Formato multi-linha:
            # NCM:
            # 6106.2000 - - DE FIBRAS SINTÉTICAS
            ncm_match = re.search(r"NCM:\s*\n\s*(\d{4}\.\d{4}|\d{4}\.\d{2}\.\d{2})", conteudo)
            ncm = ncm_match.group(1) if ncm_match else ""
            # Normalizar NCM (6106.2000 -> 6106.20.00)
            if ncm and len(ncm.replace(".", "")) == 8:
                ncm_limpo = ncm.replace(".", "")
                ncm = f"{ncm_limpo[:4]}.{ncm_limpo[4:6]}.{ncm_limpo[6:8]}"

            # ===== DESCRIÇÃO DO PRODUTO =====
            # Formato multi-linha:
            # Código do produto: Versão:
            # 1 - REF.: CV-Y1080 - VESTUÁRIO SENDO: CAMISA FEMININA, 1
            # DE USO ADULTO,...
            desc_match = re.search(
                r"Código do produto:\s*Versão:\s*\n\s*\d+\s*-\s*(.+?)(?=\s*\d+\s*\n\s*NCM:|\nNCM:)",
                conteudo,
                re.DOTALL
            )
            if desc_match:
                descricao = desc_match.group(1).strip()
                descricao = re.sub(r'\s+', ' ', descricao)
                # Remover número da versão que aparece no final (ex: "CAMISA, 1" -> "CAMISA")
                descricao = re.sub(r',?\s*\d+\s*$', '', descricao)[:200]
            else:
                descricao = f"Item {num_item}"

            # ===== FORNECEDOR/EXPORTADOR =====
            # Formato multi-linha:
            # Código do Exportador Estrangeiro: Versão:
            # OPE_2 - XINLIN INTERNACIONAL TRADE (HK) IMPORT AND 1
            # EXPORT CO., LIMITED
            fornec_match = re.search(
                r"Código do Exportador Estrangeiro:\s*Versão:\s*\n\s*\S+\s*-\s*(.+?)(?=\s*\d+\s*\n|\nEndereço:)",
                conteudo,
                re.DOTALL
            )
            if fornec_match:
                fornecedor = fornec_match.group(1).strip()
                fornecedor = re.sub(r'\s+', ' ', fornecedor)[:100]
            else:
                fornecedor = ""

            # ===== ENDEREÇO DO FORNECEDOR =====
            # Formato multi-linha:
            # Endereço:
            # ROOM 2105, 21/F, FUTURA PLAZA, 111-113 HOW MING STREET, KWUN TONG, KOWLOON, HONG KONG
            endereco_match = re.search(
                r"Endereço:\s*\n\s*(.+?)(?=\n\s*País de origem:|\n\s*\n)",
                conteudo,
                re.DOTALL
            )
            if endereco_match:
                fornecedor_endereco = endereco_match.group(1).strip()
                fornecedor_endereco = re.sub(r'\s+', ' ', fornecedor_endereco)[:200]
            else:
                fornecedor_endereco = ""

            # ===== PAÍS DE ORIGEM =====
            # Formato multi-linha:
            # País de origem: Número de Identificação (CPF/CNPJ/TIN):
            # Hong Kong - HK OPE_2
            pais_match = re.search(
                r"País de origem:[^\n]*\n\s*(.+?)\s*-\s*[A-Z]{2}",
                conteudo
            )
            if pais_match:
                pais = pais_match.group(1).strip()
            else:
                pais = ""

            # ===== QUANTIDADE E UNIDADE =====
            # Formato multi-linha:
            # Unidade estatística: Quantidade na unidade estatística:
            # UNIDADE 1.296,00000
            qtd_unid_match = re.search(
                r"Unidade estatística:\s*Quantidade na unidade estatística:\s*\n\s*(\w+)\s+([\d\.,]+)",
                conteudo
            )
            if qtd_unid_match:
                unidade = qtd_unid_match.group(1).upper()[:10]
                quantidade = self._converter_numero(qtd_unid_match.group(2))
            else:
                unidade = "UN"
                quantidade = 1

            # Normalizar unidade
            if unidade == "UNIDADE":
                unidade = "UN"

            # ===== PESO LÍQUIDO =====
            # Formato multi-linha:
            # Peso líquido (kg): Quantidade na unidade comercializada:
            # 189,00000 1.296,00000
            peso_match = re.search(
                r"Peso líquido \(kg\):[^\n]*\n\s*([\d\.,]+)",
                conteudo
            )
            peso = self._converter_numero(peso_match.group(1)) if peso_match else 0

            # ===== VALOR FOB =====
            # Formato multi-linha:
            # Valor total na condição de venda:
            # 1.201,00
            valor_match = re.search(
                r"Valor total na condição de venda:\s*\n\s*([\d\.,]+)",
                conteudo
            )
            valor = self._converter_numero(valor_match.group(1)) if valor_match else 0

            if ncm or descricao:
                item = ItemImportacao(
                    descricao=descricao,
                    ncm=ncm,
                    quantidade=quantidade,
                    unidade_medida=unidade,
                    valor_fob_usd=valor,
                    peso_liquido_kg=peso,
                    fornecedor=fornecedor,
                    fornecedor_endereco=fornecedor_endereco,
                    pais_origem=pais,
                    numero_adicao=int(num_item)
                )
                itens.append(item)

        self.log(f"Extraídos {len(itens)} itens da DUIMP")
        return itens

    # =========================================================================
    # UTILITÁRIOS
    # =========================================================================

    def _extrair_campo(self, texto: str, padroes) -> Optional[str]:
        """Extrai um campo usando lista de padrões regex"""
        if isinstance(padroes, str):
            padroes = [padroes]

        for padrao in padroes:
            match = re.search(padrao, texto, re.IGNORECASE | re.MULTILINE)
            if match:
                return match.group(1).strip()

        return None

    def _extrair_data(self, texto: str, padroes) -> datetime:
        """Extrai e converte data"""
        data_str = self._extrair_campo(texto, padroes)

        if data_str:
            try:
                return datetime.strptime(data_str, "%d/%m/%Y").date()
            except ValueError:
                pass

        return datetime.now().date()

    def _converter_numero(self, valor: str) -> float:
        """Converte string para número"""
        if not valor:
            return 0

        try:
            # Remover pontos de milhar e trocar vírgula por ponto
            texto = valor.strip()

            # Se tem ponto e vírgula, ponto é milhar
            if "." in texto and "," in texto:
                texto = texto.replace(".", "").replace(",", ".")
            # Se só tem vírgula, é decimal
            elif "," in texto:
                texto = texto.replace(",", ".")

            return float(texto)
        except (ValueError, TypeError):
            return 0
