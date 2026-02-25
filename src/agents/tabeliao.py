"""
Agente TABELIÃO - Documentação e exportação
Uma planilha por empresa, uma aba por NCM
"""
from typing import Optional, Dict
from pathlib import Path
from datetime import datetime
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, Alignment, PatternFill, Border, Side, numbers
from openpyxl.comments import Comment
from openpyxl.utils import get_column_letter
import pandas as pd

from .base import BaseAgent
from ..models import (
    Mensagem, TipoMensagem, EmpresaConsolidada,
    RelatorioAuditoria, ProdutoConsolidado
)
from ..services.pesquisa_fornecedor import PesquisaFornecedor


class Tabeliao(BaseAgent):
    """
    Agente responsável pela documentação e exportação.
    Cria UMA PLANILHA POR EMPRESA com uma aba para cada NCM.
    """

    def __init__(self, diretorio_saida: Path = None, arquivo_ncm: Path = None):
        super().__init__("tabeliao")
        self.diretorio_saida = diretorio_saida or Path("output")
        self.diretorio_saida.mkdir(parents=True, exist_ok=True)

        # Tabela de descrições NCM
        self.descricoes_ncm: Dict[str, str] = {}
        if arquivo_ncm and arquivo_ncm.exists():
            self._carregar_descricoes_ncm(arquivo_ncm)

        # Serviço de pesquisa de fornecedores
        self.pesquisa_fornecedor = PesquisaFornecedor()

        # Estilos
        self.estilo_cabecalho = {
            "font": Font(bold=True, color="FFFFFF"),
            "fill": PatternFill(start_color="366092", end_color="366092", fill_type="solid"),
            "alignment": Alignment(horizontal="center", vertical="center", wrap_text=True),
            "border": Border(
                left=Side(style='thin'),
                right=Side(style='thin'),
                top=Side(style='thin'),
                bottom=Side(style='thin')
            )
        }

        self.estilo_dados = {
            "alignment": Alignment(vertical="center", wrap_text=True),
            "border": Border(
                left=Side(style='thin'),
                right=Side(style='thin'),
                top=Side(style='thin'),
                bottom=Side(style='thin')
            )
        }

        self.estilo_alerta = {
            "fill": PatternFill(start_color="FFEB9C", end_color="FFEB9C", fill_type="solid")
        }

    def processar(self, mensagem: Mensagem) -> Optional[Mensagem]:
        """Processa mensagem recebida do Auditor"""
        if mensagem.tipo == TipoMensagem.AUDITORIA_CONCLUIDA:
            payload = mensagem.payload
            empresa = payload.get("empresa")
            relatorio = payload.get("relatorio")

            if empresa:
                arquivo = self.executar(empresa, relatorio)
                return Mensagem(
                    origem=self.nome,
                    destino="orquestrador",
                    tipo=TipoMensagem.LOG,
                    payload={"arquivo_gerado": str(arquivo)},
                    id_documento=mensagem.id_documento
                )
        return None

    def executar(
        self,
        empresa: EmpresaConsolidada,
        relatorio: RelatorioAuditoria = None
    ) -> Path:
        """
        Executa a geração/atualização da planilha da empresa.
        """
        self.log(f"Gerando planilha para: {empresa.nome}")

        # Definir caminho do arquivo
        nome_arquivo = f"{empresa.nome_arquivo}.xlsx"
        arquivo_saida = self.diretorio_saida / nome_arquivo

        # Carregar ou criar workbook
        if arquivo_saida.exists():
            self.log(f"Atualizando planilha existente: {nome_arquivo}")
            wb = load_workbook(arquivo_saida)
        else:
            self.log(f"Criando nova planilha: {nome_arquivo}")
            wb = Workbook()
            # Remover sheet padrão
            if "Sheet" in wb.sheetnames:
                del wb["Sheet"]

        # Atualizar/criar aba RESUMO
        self._criar_aba_resumo(wb, empresa)

        # Criar/atualizar aba para cada NCM
        for ncm, produtos in empresa.produtos_por_ncm.items():
            self._criar_aba_ncm(wb, ncm, produtos)

        # Criar aba AUDITORIA se houver relatório com inconsistências
        if relatorio and relatorio.total_inconsistencias > 0:
            self._criar_aba_auditoria(wb, relatorio)

        # Salvar
        wb.save(arquivo_saida)
        self.log(f"Planilha salva: {arquivo_saida}")

        return arquivo_saida

    def _criar_aba_resumo(self, wb: Workbook, empresa: EmpresaConsolidada):
        """Cria ou atualiza aba de resumo"""
        nome_aba = "RESUMO"

        if nome_aba in wb.sheetnames:
            ws = wb[nome_aba]
            ws.delete_rows(1, ws.max_row)
        else:
            ws = wb.create_sheet(nome_aba, 0)

        # Título
        ws.merge_cells('A1:D1')
        ws['A1'] = f"CATÁLOGO DE IMPORTAÇÕES - {empresa.nome}"
        ws['A1'].font = Font(bold=True, size=14)
        ws['A1'].alignment = Alignment(horizontal="center")

        # Informações da empresa
        ws['A3'] = "CNPJ:"
        ws['B3'] = empresa.cnpj
        ws['A4'] = "Última Atualização:"
        ws['B4'] = datetime.now().strftime("%d/%m/%Y %H:%M")

        # Estatísticas
        ws['A6'] = "ESTATÍSTICAS"
        ws['A6'].font = Font(bold=True)

        ws['A7'] = "Total de DIs/DUIMPs:"
        ws['B7'] = empresa.total_declaracoes
        ws['A8'] = "Total de NCMs:"
        ws['B8'] = empresa.total_ncms
        ws['A9'] = "Total de Produtos:"
        ws['B9'] = empresa.total_produtos

        # Lista de NCMs
        ws['A11'] = "NCMs CADASTRADOS"
        ws['A11'].font = Font(bold=True)

        cabecalhos = ["NCM", "Descrição", "Qtd Produtos", "Qtd Total Importada"]
        for col, cab in enumerate(cabecalhos, 1):
            celula = ws.cell(row=12, column=col, value=cab)
            self._aplicar_estilo(celula, self.estilo_cabecalho)

        linha = 13
        for ncm, produtos in sorted(empresa.produtos_por_ncm.items()):
            qtd_produtos = len(produtos)
            qtd_total = sum(p.quantidade_total for p in produtos)

            # NCM como número (remover pontos e converter)
            ncm_limpo = ncm.replace(".", "").replace(" ", "")
            celula_ncm = ws.cell(row=linha, column=1)
            try:
                celula_ncm.value = int(ncm_limpo)
            except ValueError:
                celula_ncm.value = ncm_limpo

            # Adicionar hyperlink para a aba do NCM
            nome_aba = ncm[:31]  # Nome da aba (máx 31 caracteres)
            celula_ncm.hyperlink = f"#'{nome_aba}'!A1"
            celula_ncm.font = Font(color="0563C1", underline="single")  # Estilo de link

            # Usar descrição concatenada da tabela da Receita Federal
            descricao_ncm = self._obter_descricao_ncm(ncm)
            ws.cell(row=linha, column=2, value=descricao_ncm)
            ws.cell(row=linha, column=3, value=qtd_produtos)
            ws.cell(row=linha, column=4, value=qtd_total)

            for col in range(2, 5):  # Não aplicar estilo no NCM (já tem estilo de link)
                self._aplicar_estilo(ws.cell(row=linha, column=col), self.estilo_dados)

            linha += 1

        # Ajustar larguras
        ws.column_dimensions['A'].width = 15
        ws.column_dimensions['B'].width = 40
        ws.column_dimensions['C'].width = 15
        ws.column_dimensions['D'].width = 20

    def _criar_aba_ncm(self, wb: Workbook, ncm: str, produtos: list[ProdutoConsolidado]):
        """Cria ou atualiza aba de um NCM específico"""
        # Nome da aba (máximo 31 caracteres)
        nome_aba = ncm[:31]

        if nome_aba in wb.sheetnames:
            ws = wb[nome_aba]
            ws.delete_rows(1, ws.max_row)
        else:
            ws = wb.create_sheet(nome_aba)

        # Título com NCM e descrição
        descricao_ncm = self._obter_descricao_ncm(ncm)
        ws.merge_cells('A1:E1')
        ws['A1'] = f"NCM: {ncm} - {descricao_ncm}"
        ws['A1'].font = Font(bold=True, size=12)

        # Cabeçalhos
        cabecalhos = ["Produto", "Fornecedor", "Qtd Total", "Valor Total (USD)", "Ocorrências"]
        for col, cab in enumerate(cabecalhos, 1):
            celula = ws.cell(row=3, column=col, value=cab)
            self._aplicar_estilo(celula, self.estilo_cabecalho)

        # Dados
        linha = 4
        for produto in produtos:
            ws.cell(row=linha, column=1, value=produto.descricao)
            ws.cell(row=linha, column=2, value=produto.fornecedor)
            ws.cell(row=linha, column=3, value=produto.quantidade_total)
            ws.cell(row=linha, column=4, value=produto.valor_total_usd)

            # Célula de ocorrências com número e comentário detalhado
            celula_ocorr = ws.cell(row=linha, column=5, value=produto.num_ocorrencias)

            # Adicionar comentário com lista de DIs
            if produto.ocorrencias:
                lista_dis = "\n".join(produto.ocorrencias)
                comentario = Comment(
                    f"DIs/DUIMPs:\n{lista_dis}",
                    "Virgílio"
                )
                comentario.width = 200
                comentario.height = 100 + (len(produto.ocorrencias) * 15)
                celula_ocorr.comment = comentario

            # Aplicar estilos
            for col in range(1, 6):
                self._aplicar_estilo(ws.cell(row=linha, column=col), self.estilo_dados)

            linha += 1

        # Ajustar larguras
        ws.column_dimensions['A'].width = 50
        ws.column_dimensions['B'].width = 30
        ws.column_dimensions['C'].width = 12
        ws.column_dimensions['D'].width = 18
        ws.column_dimensions['E'].width = 12

    def _criar_aba_auditoria(self, wb: Workbook, relatorio: RelatorioAuditoria):
        """Cria aba de auditoria com inconsistências encontradas"""
        nome_aba = "AUDITORIA"

        if nome_aba in wb.sheetnames:
            ws = wb[nome_aba]
            ws.delete_rows(1, ws.max_row)
        else:
            ws = wb.create_sheet(nome_aba)

        # Título
        ws.merge_cells('A1:F1')
        ws['A1'] = "RELATÓRIO DE AUDITORIA FISCAL"
        ws['A1'].font = Font(bold=True, size=14, color="C00000")
        ws['A1'].alignment = Alignment(horizontal="center")

        # Info
        ws['A3'] = f"Data da Análise: {relatorio.data_geracao.strftime('%d/%m/%Y %H:%M')}"
        ws['A4'] = f"NCMs Analisados: {relatorio.total_ncms_analisados}"
        ws['A5'] = f"Produtos Analisados: {relatorio.total_produtos_analisados}"
        ws['A6'] = f"Inconsistências Encontradas: {relatorio.total_inconsistencias}"

        ws['A8'] = "MODO: CONSERVADOR (apenas inconsistências com alta certeza)"
        ws['A8'].font = Font(italic=True, color="666666")

        # Cabeçalhos
        cabecalhos = ["NCM Atual", "Produto", "NCM Sugerido", "Motivo", "DIs Afetadas", "Ação Recomendada"]
        for col, cab in enumerate(cabecalhos, 1):
            celula = ws.cell(row=10, column=col, value=cab)
            self._aplicar_estilo(celula, self.estilo_cabecalho)
            celula.fill = PatternFill(start_color="C00000", end_color="C00000", fill_type="solid")

        # Dados - apenas inconsistências de alta confiança
        linha = 11
        for inc in relatorio.inconsistencias:
            if not inc.deve_reportar:
                continue

            ws.cell(row=linha, column=1, value=inc.ncm_utilizado)
            ws.cell(row=linha, column=2, value=inc.descricao_produto[:100])
            ws.cell(row=linha, column=3, value=inc.ncm_sugerido or "Verificar")
            ws.cell(row=linha, column=4, value=inc.motivo)
            ws.cell(row=linha, column=5, value=len(inc.dis_afetadas))
            ws.cell(row=linha, column=6, value="Revisar classificação fiscal")

            # Comentário com DIs afetadas
            if inc.dis_afetadas:
                celula_dis = ws.cell(row=linha, column=5)
                comentario = Comment(
                    f"DIs Afetadas:\n" + "\n".join(inc.dis_afetadas),
                    "Virgílio - Auditor"
                )
                celula_dis.comment = comentario

            # Aplicar estilos com alerta
            for col in range(1, 7):
                celula = ws.cell(row=linha, column=col)
                self._aplicar_estilo(celula, self.estilo_dados)
                celula.fill = PatternFill(start_color="FFEB9C", end_color="FFEB9C", fill_type="solid")

            linha += 1

        # Ajustar larguras
        ws.column_dimensions['A'].width = 15
        ws.column_dimensions['B'].width = 40
        ws.column_dimensions['C'].width = 15
        ws.column_dimensions['D'].width = 50
        ws.column_dimensions['E'].width = 12
        ws.column_dimensions['F'].width = 25

    def _aplicar_estilo(self, celula, estilo: dict):
        """Aplica estilo a uma célula"""
        for attr, valor in estilo.items():
            setattr(celula, attr, valor)

    def _carregar_descricoes_ncm(self, arquivo: Path):
        """Carrega descrições de NCM da tabela da Receita Federal"""
        self.log(f"Carregando descrições NCM de: {arquivo}")
        try:
            # Pular 5 linhas (4 de cabeçalho + 1 com nomes das colunas)
            df = pd.read_excel(arquivo, skiprows=5, header=None)
            # Colunas: 0=Codigo, 1=Descricao, 2=Descricao_Concatenada, 3-7=outros

            # Filtrar apenas NCMs de produto (8 dígitos no formato XXXX.XX.XX)
            df['Codigo_Str'] = df[0].astype(str)
            df_produtos = df[df['Codigo_Str'].str.match(r'^\d{4}\.\d{2}\.\d{2}$', na=False)]

            for _, row in df_produtos.iterrows():
                codigo = str(row[0]).replace(".", "")
                # Usar descrição concatenada (coluna 2) - hierarquia completa
                descricao_concat = str(row[2]) if pd.notna(row[2]) else ""
                # Fallback para descrição simples (coluna 1) se concatenada estiver vazia
                if not descricao_concat or descricao_concat == "nan":
                    descricao_concat = str(row[1]) if pd.notna(row[1]) else ""
                # Limpar quebras de linha para exibição
                descricao_concat = descricao_concat.replace("\n", " | ")
                self.descricoes_ncm[codigo] = descricao_concat

            self.log(f"Carregadas {len(self.descricoes_ncm)} descrições de NCM")
        except Exception as e:
            self.log(f"Erro ao carregar descrições NCM: {e}", "warning")

    def _obter_descricao_ncm(self, ncm: str) -> str:
        """Obtém descrição concatenada de um NCM"""
        ncm_limpo = ncm.replace(".", "").replace(" ", "")
        return self.descricoes_ncm.get(ncm_limpo, "")

    def gerar_relatorio_html(
        self,
        empresa: EmpresaConsolidada,
        relatorio: RelatorioAuditoria = None
    ) -> Path:
        """Gera relatório em HTML"""
        self.log(f"Gerando relatório HTML para: {empresa.nome}")

        html = f"""
<!DOCTYPE html>
<html lang="pt-BR">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Relatório - {empresa.nome}</title>
    <style>
        body {{ font-family: Arial, sans-serif; margin: 20px; }}
        h1 {{ color: #366092; }}
        h2 {{ color: #4472C4; border-bottom: 2px solid #4472C4; padding-bottom: 5px; }}
        table {{ border-collapse: collapse; width: 100%; margin-bottom: 20px; }}
        th {{ background-color: #366092; color: white; padding: 10px; text-align: left; }}
        td {{ border: 1px solid #ddd; padding: 8px; }}
        tr:nth-child(even) {{ background-color: #f2f2f2; }}
        .alerta {{ background-color: #FFEB9C; }}
        .stats {{ display: flex; gap: 20px; margin-bottom: 20px; }}
        .stat-box {{ background: #f0f0f0; padding: 15px; border-radius: 5px; }}
        .stat-number {{ font-size: 24px; font-weight: bold; color: #366092; }}
    </style>
</head>
<body>
    <h1>Catálogo de Importações - {empresa.nome}</h1>
    <p><strong>CNPJ:</strong> {empresa.cnpj}</p>
    <p><strong>Gerado em:</strong> {datetime.now().strftime('%d/%m/%Y %H:%M')}</p>

    <div class="stats">
        <div class="stat-box">
            <div class="stat-number">{empresa.total_declaracoes}</div>
            <div>DIs/DUIMPs</div>
        </div>
        <div class="stat-box">
            <div class="stat-number">{empresa.total_ncms}</div>
            <div>NCMs</div>
        </div>
        <div class="stat-box">
            <div class="stat-number">{empresa.total_produtos}</div>
            <div>Produtos</div>
        </div>
    </div>
"""

        # Seção de NCMs
        html += "<h2>Produtos por NCM</h2>"

        for ncm, produtos in sorted(empresa.produtos_por_ncm.items()):
            html += f"<h3>NCM: {ncm}</h3>"
            html += """
            <table>
                <tr>
                    <th>Produto</th>
                    <th>Fornecedor</th>
                    <th>Qtd Total</th>
                    <th>Valor (USD)</th>
                    <th>Ocorrências</th>
                </tr>
"""
            for prod in produtos:
                html += f"""
                <tr>
                    <td>{prod.descricao}</td>
                    <td>{prod.fornecedor}</td>
                    <td>{prod.quantidade_total:,.2f}</td>
                    <td>${prod.valor_total_usd:,.2f}</td>
                    <td>{prod.num_ocorrencias}</td>
                </tr>
"""
            html += "</table>"

        # Seção de Auditoria
        if relatorio and relatorio.total_inconsistencias > 0:
            html += "<h2>Auditoria Fiscal</h2>"
            html += f"<p><em>Modo Conservador - {relatorio.total_inconsistencias} inconsistências de alta certeza</em></p>"
            html += """
            <table>
                <tr>
                    <th>NCM Atual</th>
                    <th>Produto</th>
                    <th>Motivo</th>
                    <th>Sugestão</th>
                </tr>
"""
            for inc in relatorio.inconsistencias:
                if inc.deve_reportar:
                    html += f"""
                <tr class="alerta">
                    <td>{inc.ncm_utilizado}</td>
                    <td>{inc.descricao_produto[:80]}</td>
                    <td>{inc.motivo}</td>
                    <td>{inc.ncm_sugerido or 'Verificar'}</td>
                </tr>
"""
            html += "</table>"

        html += """
</body>
</html>
"""

        # Salvar arquivo
        nome_arquivo = f"{empresa.nome_arquivo}_relatorio.html"
        arquivo_saida = self.diretorio_saida / nome_arquivo

        with open(arquivo_saida, 'w', encoding='utf-8') as f:
            f.write(html)

        self.log(f"Relatório HTML salvo: {arquivo_saida}")
        return arquivo_saida

    def gerar_relatorio_cliente_html(
        self,
        empresa: EmpresaConsolidada
    ) -> Path:
        """
        Gera relatório HTML para o CLIENTE com:
        - Lista de fornecedores
        - Produtos por NCM
        - Diferenciação: DI (não cadastrado) vs DUIMP (cadastrado no SICOMEX)
        """
        self.log(f"Gerando relatório para cliente: {empresa.nome}")

        # Usar fornecedores consolidados da empresa
        fornecedores_cadastrados = empresa.fornecedores_cadastrados
        fornecedores_nao_cadastrados = empresa.fornecedores_nao_cadastrados
        total_fornecedores = empresa.total_fornecedores

        # Pesquisar endereços dos fornecedores não cadastrados
        if fornecedores_nao_cadastrados:
            self.log(f"Pesquisando endereços de {len(fornecedores_nao_cadastrados)} fornecedores não cadastrados...")
            for forn in fornecedores_nao_cadastrados:
                if not forn.logradouro or forn.logradouro == "":
                    endereco = self.pesquisa_fornecedor.pesquisar_endereco(forn.nome, forn.pais_origem)
                    if endereco:
                        forn.logradouro = endereco
                        self.log(f"  Encontrado endereço para: {forn.nome[:30]}...")

        # Contar produtos por status
        total_cadastrados = 0
        total_nao_cadastrados = 0
        for produtos in empresa.produtos_por_ncm.values():
            for prod in produtos:
                status = prod.status_cadastro
                if status == "CADASTRADO":
                    total_cadastrados += 1
                else:
                    total_nao_cadastrados += 1

        html = f"""
<!DOCTYPE html>
<html lang="pt-BR">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Catálogo de Produtos - {empresa.nome}</title>
    <style>
        * {{ box-sizing: border-box; }}
        body {{
            font-family: 'Segoe UI', Arial, sans-serif;
            margin: 0;
            padding: 20px;
            background-color: #f5f5f5;
            color: #333;
        }}
        .container {{ max-width: 1200px; margin: 0 auto; }}

        /* Header */
        .header {{
            background: linear-gradient(135deg, #1e3a5f 0%, #2d5a87 100%);
            color: white;
            padding: 30px;
            border-radius: 10px;
            margin-bottom: 30px;
        }}
        .header h1 {{ margin: 0 0 10px 0; font-size: 28px; }}
        .header p {{ margin: 5px 0; opacity: 0.9; }}

        /* Stats Cards */
        .stats-grid {{
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
            gap: 20px;
            margin-bottom: 30px;
        }}
        .stat-card {{
            background: white;
            padding: 20px;
            border-radius: 10px;
            box-shadow: 0 2px 10px rgba(0,0,0,0.1);
            text-align: center;
        }}
        .stat-card .number {{ font-size: 36px; font-weight: bold; color: #1e3a5f; }}
        .stat-card .label {{ color: #666; margin-top: 5px; }}
        .stat-card.cadastrado {{ border-left: 4px solid #28a745; }}
        .stat-card.nao-cadastrado {{ border-left: 4px solid #dc3545; }}
        .stat-card.parcial {{ border-left: 4px solid #ffc107; }}

        /* Sections */
        .section {{
            background: white;
            border-radius: 10px;
            padding: 25px;
            margin-bottom: 30px;
            box-shadow: 0 2px 10px rgba(0,0,0,0.1);
        }}
        .section h2 {{
            color: #1e3a5f;
            border-bottom: 2px solid #1e3a5f;
            padding-bottom: 10px;
            margin-top: 0;
        }}

        /* Fornecedores Grid */
        .fornecedores-grid {{
            display: grid;
            grid-template-columns: repeat(auto-fill, minmax(300px, 1fr));
            gap: 15px;
        }}
        .fornecedor-card {{
            background: #f8f9fa;
            padding: 15px;
            border-radius: 8px;
            border-left: 3px solid #2d5a87;
        }}

        /* NCM Section */
        .ncm-header {{
            background: #1e3a5f;
            color: white;
            padding: 15px 20px;
            border-radius: 8px 8px 0 0;
            margin-top: 20px;
        }}
        .ncm-header h3 {{ margin: 0; }}
        .ncm-header .descricao {{ font-size: 12px; opacity: 0.8; margin-top: 5px; }}

        /* Table */
        table {{
            width: 100%;
            border-collapse: collapse;
            margin-top: 0;
        }}
        th {{
            background-color: #2d5a87;
            color: white;
            padding: 12px;
            text-align: left;
            font-weight: 600;
        }}
        td {{
            padding: 12px;
            border-bottom: 1px solid #e0e0e0;
        }}
        tr:hover {{ background-color: #f8f9fa; }}

        /* Status Badges */
        .status {{
            padding: 4px 12px;
            border-radius: 20px;
            font-size: 11px;
            font-weight: bold;
            text-transform: uppercase;
        }}
        .status.cadastrado {{
            background-color: #d4edda;
            color: #155724;
        }}
        .status.nao-cadastrado {{
            background-color: #f8d7da;
            color: #721c24;
        }}
        .status.parcial {{
            background-color: #fff3cd;
            color: #856404;
        }}

        /* Legend */
        .legenda {{
            display: flex;
            gap: 30px;
            padding: 15px;
            background: #f8f9fa;
            border-radius: 8px;
            margin-bottom: 20px;
            flex-wrap: wrap;
        }}
        .legenda-item {{
            display: flex;
            align-items: center;
            gap: 8px;
        }}

        /* Footer */
        .footer {{
            text-align: center;
            padding: 20px;
            color: #666;
            font-size: 12px;
        }}

        /* Print styles */
        @media print {{
            body {{ background: white; }}
            .section {{ box-shadow: none; border: 1px solid #ddd; }}
        }}
    </style>
</head>
<body>
    <div class="container">
        <!-- Header -->
        <div class="header">
            <h1>Catálogo de Produtos Importados</h1>
            <p><strong>Empresa:</strong> {empresa.nome}</p>
            <p><strong>CNPJ:</strong> {empresa.cnpj}</p>
            <p><strong>Gerado em:</strong> {datetime.now().strftime('%d/%m/%Y às %H:%M')}</p>
        </div>

        <!-- Stats Cards -->
        <div class="stats-grid">
            <div class="stat-card">
                <div class="number">{empresa.total_declaracoes}</div>
                <div class="label">Declarações Processadas</div>
            </div>
            <div class="stat-card">
                <div class="number">{total_fornecedores}</div>
                <div class="label">Fornecedores</div>
            </div>
            <div class="stat-card">
                <div class="number">{empresa.total_ncms}</div>
                <div class="label">NCMs Diferentes</div>
            </div>
            <div class="stat-card">
                <div class="number">{empresa.total_produtos}</div>
                <div class="label">Produtos Únicos</div>
            </div>
            <div class="stat-card cadastrado">
                <div class="number">{total_cadastrados}</div>
                <div class="label">Cadastrados SICOMEX</div>
            </div>
            <div class="stat-card nao-cadastrado">
                <div class="number">{total_nao_cadastrados}</div>
                <div class="label">Não Cadastrados</div>
            </div>
        </div>

        <!-- Legenda -->
        <div class="legenda">
            <div class="legenda-item">
                <span class="status cadastrado">CADASTRADO</span>
                <span>Produto/Fornecedor com DUIMP - já registrado no SICOMEX</span>
            </div>
            <div class="legenda-item">
                <span class="status nao-cadastrado">NÃO CADASTRADO</span>
                <span>Produto/Fornecedor apenas com DI - necessita cadastro no SICOMEX</span>
            </div>
        </div>

        <!-- Fornecedores Cadastrados -->
        <div class="section">
            <h2>Fornecedores Cadastrados no SICOMEX ({len(fornecedores_cadastrados)})</h2>
            <div class="fornecedores-grid">
"""
        if fornecedores_cadastrados:
            for forn in sorted(fornecedores_cadastrados, key=lambda x: x.nome):
                html += f"""
                <div class="fornecedor-card" style="border-left-color: #28a745;">
                    <strong>{forn.nome}</strong>
                    <div style="font-size: 12px; color: #666; margin-top: 5px;">
                        {forn.pais_origem if forn.pais_origem else ""}
                        <br><span class="status cadastrado">CADASTRADO</span>
                        <span style="margin-left: 10px;">DUIMPs: {len(forn.ocorrencias_duimp)}</span>
                    </div>
                </div>
"""
        else:
            html += """
                <p style="color: #666;">Nenhum fornecedor cadastrado no SICOMEX ainda.</p>
"""
        html += f"""
            </div>
        </div>

        <!-- Fornecedores NÃO Cadastrados -->
        <div class="section">
            <h2>Fornecedores NÃO Cadastrados - Pendentes SICOMEX ({len(fornecedores_nao_cadastrados)})</h2>
"""
        if fornecedores_nao_cadastrados:
            html += """
            <table>
                <thead>
                    <tr>
                        <th style="width: 30%">Fornecedor</th>
                        <th style="width: 15%">País de Origem</th>
                        <th style="width: 35%">Logradouro/Endereço</th>
                        <th style="width: 10%">DIs</th>
                        <th style="width: 10%">Status</th>
                    </tr>
                </thead>
                <tbody>
"""
            for forn in sorted(fornecedores_nao_cadastrados, key=lambda x: x.nome):
                html += f"""
                    <tr>
                        <td><strong>{forn.nome}</strong></td>
                        <td>{forn.pais_origem if forn.pais_origem else '<em style="color:#999">Não informado</em>'}</td>
                        <td>{forn.logradouro if forn.logradouro else '<em style="color:#999">Não informado</em>'}</td>
                        <td>{len(forn.ocorrencias_di)}</td>
                        <td><span class="status nao-cadastrado">PENDENTE</span></td>
                    </tr>
"""
            html += """
                </tbody>
            </table>
"""
        else:
            html += """
            <p style="color: #28a745; font-weight: bold;">Todos os fornecedores já estão cadastrados no SICOMEX!</p>
"""
        html += """
        </div>

        <!-- Produtos por NCM -->
        <div class="section">
            <h2>Produtos por NCM</h2>
"""
        for ncm, produtos in sorted(empresa.produtos_por_ncm.items()):
            descricao_ncm = self._obter_descricao_ncm(ncm)
            # Truncar descrição se muito longa
            desc_truncada = descricao_ncm[:150] + "..." if len(descricao_ncm) > 150 else descricao_ncm

            html += f"""
            <div class="ncm-header">
                <h3>NCM: {ncm}</h3>
                <div class="descricao">{desc_truncada}</div>
            </div>
            <table>
                <thead>
                    <tr>
                        <th style="width: 35%">Produto</th>
                        <th style="width: 20%">Fornecedor</th>
                        <th style="width: 10%">Qtd Total</th>
                        <th style="width: 12%">Valor (USD)</th>
                        <th style="width: 10%">Status</th>
                        <th style="width: 13%">Declarações</th>
                    </tr>
                </thead>
                <tbody>
"""
            for prod in produtos:
                status = prod.status_cadastro
                status_class = status.lower().replace(" ", "-").replace("ã", "a")

                # Montar info de declarações
                dis_info = []
                if prod.ocorrencias_duimp:
                    dis_info.append(f"DUIMP: {len(prod.ocorrencias_duimp)}")
                if prod.ocorrencias_di:
                    dis_info.append(f"DI: {len(prod.ocorrencias_di)}")
                dis_texto = " | ".join(dis_info) if dis_info else f"{prod.num_ocorrencias}"

                html += f"""
                    <tr>
                        <td>{prod.descricao[:100]}{'...' if len(prod.descricao) > 100 else ''}</td>
                        <td>{prod.fornecedor[:50]}{'...' if len(prod.fornecedor) > 50 else ''}</td>
                        <td>{prod.quantidade_total:,.0f} {prod.unidade_medida}</td>
                        <td>${prod.valor_total_usd:,.2f}</td>
                        <td><span class="status {status_class}">{status}</span></td>
                        <td>{dis_texto}</td>
                    </tr>
"""
            html += """
                </tbody>
            </table>
"""
        html += f"""
        </div>

        <!-- Footer -->
        <div class="footer">
            <p>Relatório gerado pelo Sistema Virgílio - Catálogo de Importações</p>
            <p>{empresa.nome} - CNPJ: {empresa.cnpj}</p>
        </div>
    </div>
</body>
</html>
"""

        # Salvar arquivo
        nome_arquivo = f"{empresa.nome_arquivo}_catalogo_cliente.html"
        arquivo_saida = self.diretorio_saida / nome_arquivo

        with open(arquivo_saida, 'w', encoding='utf-8') as f:
            f.write(html)

        self.log(f"Relatório cliente HTML salvo: {arquivo_saida}")
        return arquivo_saida
