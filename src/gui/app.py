"""
Interface Gráfica do Projeto Virgílio
Sistema de Catálogo de Importações com Agentes Especializados
"""
import streamlit as st
from pathlib import Path
from datetime import datetime
import tempfile
import sys

# Adicionar o diretório src ao path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from src.agents import Orquestrador, Leitor, Analista, Auditor, Tabeliao
from src.models import TipoMensagem

# Configuração da página
st.set_page_config(
    page_title="Virgílio - Catálogo de Importações",
    page_icon="📦",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Caminhos
DIRETORIO_BASE = Path(__file__).parent.parent.parent
DIRETORIO_NCM = DIRETORIO_BASE / "data" / "receita_federal"
DIRETORIO_OUTPUT = DIRETORIO_BASE / "output"
DIRETORIO_UPLOADS = DIRETORIO_BASE / "data" / "uploads"

# Garantir que diretórios existam
DIRETORIO_OUTPUT.mkdir(parents=True, exist_ok=True)
DIRETORIO_UPLOADS.mkdir(parents=True, exist_ok=True)


def inicializar_orquestrador():
    """Inicializa o orquestrador com todos os agentes"""
    if "orquestrador" not in st.session_state:
        orquestrador = Orquestrador()

        # Criar agentes
        leitor = Leitor()
        analista = Analista()

        # Carregar tabela NCM se disponível
        arquivo_ncm = None
        for arquivo in DIRETORIO_NCM.glob("*.xlsx"):
            arquivo_ncm = arquivo
            break

        auditor = Auditor(arquivo_ncm=arquivo_ncm)
        tabeliao = Tabeliao(diretorio_saida=DIRETORIO_OUTPUT, arquivo_ncm=arquivo_ncm)

        # Registrar agentes
        orquestrador.registrar_agente(leitor)
        orquestrador.registrar_agente(analista)
        orquestrador.registrar_agente(auditor)
        orquestrador.registrar_agente(tabeliao)

        st.session_state.orquestrador = orquestrador
        st.session_state.analista = analista
        st.session_state.auditor = auditor
        st.session_state.tabeliao = tabeliao
        st.session_state.logs = []

        # Callback para capturar logs
        def capturar_log(mensagem):
            st.session_state.logs.append({
                "timestamp": mensagem.timestamp.strftime("%H:%M:%S"),
                "origem": mensagem.origem,
                "destino": mensagem.destino,
                "tipo": mensagem.tipo.value
            })

        orquestrador.registrar_callback(capturar_log)

    return st.session_state.orquestrador


def main():
    # Inicializar
    orquestrador = inicializar_orquestrador()

    # Header
    st.title("📦 Virgílio")
    st.markdown("**Sistema de Catálogo de Importações com Análise Fiscal**")

    # Sidebar
    with st.sidebar:
        st.header("🤖 Agentes")

        # Status dos agentes
        for nome in ["leitor", "analista", "auditor", "tabeliao"]:
            if nome in orquestrador.agentes:
                st.success(f"✅ {nome.title()}")
            else:
                st.error(f"❌ {nome.title()}")

        st.divider()

        # Estatísticas do Analista
        if "analista" in st.session_state:
            stats = st.session_state.analista.obter_estatisticas()
            st.header("📊 Estatísticas")
            st.metric("Empresas", stats["total_empresas"])
            st.metric("Declarações", stats["total_declaracoes"])
            st.metric("NCMs", stats["total_ncms_unicos"])
            st.metric("Produtos", stats["total_produtos"])

        st.divider()

        # Status do Auditor
        if "auditor" in st.session_state:
            stats_auditor = st.session_state.auditor.obter_estatisticas()
            st.header("⚖️ Auditor")
            st.info(f"Modo: {stats_auditor['modo']}")
            st.metric("NCMs Carregados", stats_auditor["ncms_carregados"])

        st.divider()

        # Configurações
        st.header("⚙️ Configurações")

        if st.button("🗑️ Limpar Dados", type="secondary"):
            for key in list(st.session_state.keys()):
                del st.session_state[key]
            st.rerun()

    # Tabs principais
    tab_upload, tab_empresas, tab_auditoria, tab_logs = st.tabs([
        "📤 Upload de DIs",
        "🏢 Empresas",
        "⚖️ Auditoria",
        "📝 Logs"
    ])

    with tab_upload:
        render_upload_tab(orquestrador)

    with tab_empresas:
        render_empresas_tab()

    with tab_auditoria:
        render_auditoria_tab()

    with tab_logs:
        render_logs_tab()


def render_upload_tab(orquestrador):
    """Tab de upload de arquivos PDF"""
    st.header("Upload de Declarações de Importação")

    st.info("""
    **Pipeline de Processamento:**
    1. 🔍 **Leitor** → Extrai dados do PDF
    2. 📊 **Analista** → Organiza por NCM e empresa
    3. ⚖️ **Auditor** → Verifica inconsistências fiscais (modo conservador)
    4. 📝 **Tabelião** → Registra na planilha da empresa
    """)

    col1, col2 = st.columns(2)

    with col1:
        st.subheader("📄 Upload de PDFs")

        uploaded_files = st.file_uploader(
            "Arraste ou selecione arquivos PDF (DI ou DUIMP)",
            type=["pdf"],
            accept_multiple_files=True,
            key="pdf_uploader"
        )

        if uploaded_files:
            if st.button("🚀 Processar Arquivos", type="primary"):
                progress_bar = st.progress(0)
                status_text = st.empty()

                for i, uploaded_file in enumerate(uploaded_files):
                    status_text.text(f"Processando: {uploaded_file.name}")

                    # Salvar arquivo temporariamente
                    arquivo_temp = DIRETORIO_UPLOADS / uploaded_file.name
                    with open(arquivo_temp, "wb") as f:
                        f.write(uploaded_file.getbuffer())

                    # Processar através do orquestrador
                    resultado = orquestrador.processar_documento(arquivo_temp)

                    if resultado["status"] == "concluido":
                        st.success(f"✅ {uploaded_file.name} processado!")
                        if "arquivo_saida" in resultado:
                            st.info(f"📁 Salvo em: {resultado['arquivo_saida']}")
                    else:
                        st.error(f"❌ Erro em {uploaded_file.name}: {resultado.get('erros', ['Erro desconhecido'])}")

                    progress_bar.progress((i + 1) / len(uploaded_files))

                status_text.text("✅ Processamento concluído!")

    with col2:
        st.subheader("📋 Arquivos Gerados")

        # Listar arquivos de saída
        arquivos_saida = list(DIRETORIO_OUTPUT.glob("*.xlsx"))

        if arquivos_saida:
            for arquivo in arquivos_saida:
                col_nome, col_download = st.columns([3, 1])
                with col_nome:
                    st.text(arquivo.name)
                with col_download:
                    with open(arquivo, "rb") as f:
                        st.download_button(
                            "📥",
                            data=f.read(),
                            file_name=arquivo.name,
                            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                            key=f"download_{arquivo.name}"
                        )
        else:
            st.info("Nenhum arquivo gerado ainda. Faça upload de PDFs para começar.")


def render_empresas_tab():
    """Tab de visualização por empresa"""
    st.header("Empresas Cadastradas")

    if "analista" not in st.session_state:
        st.info("Nenhuma empresa processada ainda.")
        return

    empresas = st.session_state.analista.listar_empresas()

    if not empresas:
        st.info("📤 Faça upload de DIs/DUIMPs na aba 'Upload' para visualizar empresas.")
        return

    # Selector de empresa
    empresa_selecionada = st.selectbox(
        "Selecione uma empresa:",
        options=empresas,
        format_func=lambda e: f"{e.nome} ({e.cnpj})"
    )

    if empresa_selecionada:
        st.divider()

        # Info da empresa
        col1, col2, col3 = st.columns(3)
        with col1:
            st.metric("DIs/DUIMPs", empresa_selecionada.total_declaracoes)
        with col2:
            st.metric("NCMs", empresa_selecionada.total_ncms)
        with col3:
            st.metric("Produtos", empresa_selecionada.total_produtos)

        st.divider()

        # NCMs
        st.subheader("📦 Produtos por NCM")

        for ncm, produtos in sorted(empresa_selecionada.produtos_por_ncm.items()):
            with st.expander(f"NCM: {ncm} ({len(produtos)} produtos)"):
                for prod in produtos:
                    st.markdown(f"""
                    **{prod.descricao}**
                    - Fornecedor: {prod.fornecedor}
                    - Quantidade Total: {prod.quantidade_total:,.2f} {prod.unidade_medida}
                    - Valor Total: ${prod.valor_total_usd:,.2f}
                    - Ocorrências: {prod.num_ocorrencias} DIs ({', '.join(prod.ocorrencias[:3])}{'...' if len(prod.ocorrencias) > 3 else ''})
                    """)
                    st.divider()

        # Botões para gerar relatórios
        st.divider()
        st.subheader("📄 Exportar Relatórios")

        col_btn1, col_btn2 = st.columns(2)

        with col_btn1:
            if st.button("📋 Relatório Interno", key=f"html_{empresa_selecionada.cnpj}"):
                arquivo_html = st.session_state.tabeliao.gerar_relatorio_html(empresa_selecionada)
                st.success(f"✅ Relatório gerado!")

                with open(arquivo_html, "r", encoding="utf-8") as f:
                    st.download_button(
                        "📥 Download Interno",
                        data=f.read(),
                        file_name=arquivo_html.name,
                        mime="text/html",
                        key=f"dl_interno_{empresa_selecionada.cnpj}"
                    )

        with col_btn2:
            if st.button("🎁 Relatório para Cliente", key=f"cliente_{empresa_selecionada.cnpj}"):
                arquivo_cliente = st.session_state.tabeliao.gerar_relatorio_cliente_html(empresa_selecionada)
                st.success(f"✅ Relatório do cliente gerado!")

                with open(arquivo_cliente, "r", encoding="utf-8") as f:
                    st.download_button(
                        "📥 Download Cliente",
                        data=f.read(),
                        file_name=arquivo_cliente.name,
                        mime="text/html",
                        key=f"dl_cliente_{empresa_selecionada.cnpj}"
                    )


def render_auditoria_tab():
    """Tab de auditoria fiscal"""
    st.header("⚖️ Auditoria Fiscal")

    st.info("""
    **Modo Conservador Ativo**
    O auditor só reporta inconsistências com **alta certeza** (>85% de confiança).
    Isso evita falsos positivos e garante que cada alerta merece atenção.
    """)

    if "auditor" not in st.session_state:
        st.warning("Auditor não inicializado.")
        return

    auditor = st.session_state.auditor

    # Configuração da tabela NCM
    st.subheader("📋 Tabela de NCMs da Receita Federal")

    arquivo_ncm_atual = auditor.arquivo_ncm
    if arquivo_ncm_atual:
        st.success(f"✅ Tabela carregada: {arquivo_ncm_atual.name}")
        st.metric("NCMs disponíveis", len(auditor.tabela_ncm))
    else:
        st.warning("⚠️ Tabela NCM não carregada")

        uploaded_ncm = st.file_uploader(
            "Upload da tabela de NCMs (XLSX)",
            type=["xlsx"],
            key="ncm_uploader"
        )

        if uploaded_ncm:
            arquivo_temp = DIRETORIO_NCM / uploaded_ncm.name
            with open(arquivo_temp, "wb") as f:
                f.write(uploaded_ncm.getbuffer())

            auditor.carregar_tabela_ncm(arquivo_temp)
            st.success(f"✅ Tabela carregada: {len(auditor.tabela_ncm)} NCMs")
            st.rerun()

    st.divider()

    # Resultados de auditoria por empresa
    st.subheader("📊 Resultados de Auditoria")

    if "analista" in st.session_state:
        empresas = st.session_state.analista.listar_empresas()

        for empresa in empresas:
            # Executar auditoria sob demanda
            with st.expander(f"🏢 {empresa.nome}"):
                if st.button(f"Executar Auditoria", key=f"audit_{empresa.cnpj}"):
                    with st.spinner("Analisando..."):
                        relatorio = auditor.executar(empresa)

                        if relatorio:
                            st.metric("NCMs Analisados", relatorio.total_ncms_analisados)
                            st.metric("Produtos Analisados", relatorio.total_produtos_analisados)
                            st.metric("Inconsistências (Alta Confiança)", relatorio.total_inconsistencias)

                            if relatorio.total_inconsistencias > 0:
                                st.warning("⚠️ Inconsistências encontradas:")
                                for inc in relatorio.inconsistencias:
                                    if inc.deve_reportar:
                                        st.error(f"""
                                        **NCM:** {inc.ncm_utilizado}
                                        **Produto:** {inc.descricao_produto[:100]}
                                        **Motivo:** {inc.motivo}
                                        **Sugestão:** {inc.ncm_sugerido or 'Revisar classificação'}
                                        """)
                            else:
                                st.success("✅ Nenhuma inconsistência de alta confiança encontrada!")
                        else:
                            st.info("Auditoria não disponível (tabela NCM não carregada)")
    else:
        st.info("Nenhuma empresa processada ainda.")


def render_logs_tab():
    """Tab de logs do sistema"""
    st.header("📝 Logs do Sistema")

    if "logs" not in st.session_state or not st.session_state.logs:
        st.info("Nenhum log registrado ainda.")
        return

    # Filtros
    col1, col2 = st.columns(2)
    with col1:
        filtro_agente = st.multiselect(
            "Filtrar por agente:",
            options=["leitor", "analista", "auditor", "tabeliao", "orquestrador"],
            default=[]
        )

    # Exibir logs
    logs = st.session_state.logs

    if filtro_agente:
        logs = [l for l in logs if l["origem"] in filtro_agente]

    # Ordenar por timestamp (mais recente primeiro)
    logs = sorted(logs, key=lambda x: x["timestamp"], reverse=True)

    for log in logs[:100]:  # Limitar a 100 logs
        cor = {
            "leitor": "🔍",
            "analista": "📊",
            "auditor": "⚖️",
            "tabeliao": "📝",
            "orquestrador": "🎯"
        }.get(log["origem"], "📌")

        st.text(f"{log['timestamp']} {cor} [{log['origem']}] → {log['destino']}: {log['tipo']}")

    # Botão para limpar logs
    if st.button("🗑️ Limpar Logs"):
        st.session_state.logs = []
        st.rerun()


if __name__ == "__main__":
    main()
