"""
Script de Teste do Pipeline Virgílio
Testa a extração de dados dos PDFs de exemplo
"""
import sys
from pathlib import Path

# Adicionar src ao path
sys.path.insert(0, str(Path(__file__).parent))

from src.agents.leitor import Leitor
from src.agents.analista import Analista
from src.agents.auditor import Auditor
from src.agents.tabeliao import Tabeliao

# Diretórios
DIRETORIO_BASE = Path(__file__).parent
DIRETORIO_UPLOADS = DIRETORIO_BASE / "data" / "uploads"
DIRETORIO_NCM = DIRETORIO_BASE / "data" / "receita_federal"
DIRETORIO_OUTPUT = DIRETORIO_BASE / "output"
DIRETORIO_OUTPUT.mkdir(exist_ok=True)


def testar_leitor():
    """Testa a extração de dados com o Leitor"""
    print("\n" + "=" * 60)
    print("TESTE DO AGENTE LEITOR")
    print("=" * 60)

    leitor = Leitor()
    resultados = []

    # Processar cada PDF
    pdfs = list(DIRETORIO_UPLOADS.glob("*.pdf"))
    print(f"\nEncontrados {len(pdfs)} PDFs para processar")

    for pdf in pdfs:
        print(f"\n{'─' * 40}")
        print(f"Processando: {pdf.name}")
        print("─" * 40)

        declaracao = leitor.executar(pdf)

        if declaracao:
            print(f"✅ Tipo: {declaracao.tipo.value}")
            print(f"✅ Número: {declaracao.numero}")
            print(f"✅ Data: {declaracao.data_registro}")
            print(f"✅ Importador: {declaracao.importador_nome}")
            print(f"✅ CNPJ: {declaracao.importador_cnpj}")
            print(f"✅ Total de itens: {declaracao.total_itens}")
            print(f"✅ Valor FOB Total: USD {declaracao.valor_total_fob:,.2f}")
            print(f"✅ Peso Total: {declaracao.peso_total_kg:,.2f} kg")

            print(f"\n📦 Itens extraídos:")
            for i, item in enumerate(declaracao.itens[:5], 1):  # Primeiros 5
                print(f"   {i}. NCM: {item.ncm}")
                print(f"      Descrição: {item.descricao[:60]}...")
                print(f"      Fornecedor: {item.fornecedor[:40]}..." if item.fornecedor else "")
                print(f"      Qtd: {item.quantidade} {item.unidade_medida}")
                print(f"      Valor: USD {item.valor_fob_usd:,.2f}")

            if declaracao.total_itens > 5:
                print(f"   ... e mais {declaracao.total_itens - 5} itens")

            resultados.append(declaracao)
        else:
            print(f"❌ Falha ao processar {pdf.name}")

    return resultados


def testar_analista(declaracoes):
    """Testa a consolidação com o Analista"""
    print("\n" + "=" * 60)
    print("TESTE DO AGENTE ANALISTA")
    print("=" * 60)

    analista = Analista()

    # Processar cada declaração
    for declaracao in declaracoes:
        print(f"\nConsolidando: {declaracao.numero}")
        analista.executar(declaracao)

    # Mostrar estatísticas
    stats = analista.obter_estatisticas()
    print(f"\n📊 Estatísticas:")
    print(f"   Total de empresas: {stats['total_empresas']}")
    print(f"   Total de declarações: {stats['total_declaracoes']}")
    print(f"   Total de NCMs únicos: {stats['total_ncms_unicos']}")
    print(f"   Total de produtos: {stats['total_produtos']}")

    # Listar empresas
    empresas = analista.listar_empresas()
    print(f"\n🏢 Empresas encontradas:")
    for empresa in empresas:
        print(f"\n   {empresa.nome} ({empresa.cnpj})")
        print(f"   └─ {empresa.total_declaracoes} declarações, {empresa.total_ncms} NCMs, {empresa.total_produtos} produtos")
        for ncm, produtos in sorted(empresa.produtos_por_ncm.items()):
            print(f"      NCM {ncm}: {len(produtos)} produtos")
            for prod in produtos[:2]:
                print(f"         • {prod.descricao[:50]}...")

    return analista


def testar_auditor(analista):
    """Testa a auditoria fiscal"""
    print("\n" + "=" * 60)
    print("TESTE DO AGENTE AUDITOR")
    print("=" * 60)

    # Procurar tabela NCM
    arquivo_ncm = None
    for arq in DIRETORIO_NCM.glob("*.xlsx"):
        arquivo_ncm = arq
        break

    auditor = Auditor(arquivo_ncm=arquivo_ncm)
    stats = auditor.obter_estatisticas()
    print(f"\n⚖️ Modo: {stats['modo']}")
    print(f"   NCMs carregados: {stats['ncms_carregados']}")

    # Auditar cada empresa
    empresas = analista.listar_empresas()
    for empresa in empresas:
        print(f"\n{'─' * 40}")
        print(f"Auditando: {empresa.nome}")
        print("─" * 40)

        relatorio = auditor.executar(empresa)

        if relatorio:
            print(f"   NCMs analisados: {relatorio.total_ncms_analisados}")
            print(f"   Produtos analisados: {relatorio.total_produtos_analisados}")
            print(f"   Inconsistências (alta confiança): {relatorio.total_inconsistencias}")

            for inc in relatorio.inconsistencias:
                if inc.deve_reportar:
                    print(f"\n   ⚠️ NCM {inc.ncm_utilizado}:")
                    print(f"      Produto: {inc.descricao_produto[:50]}...")
                    print(f"      Motivo: {inc.motivo}")
        else:
            print("   ℹ️ Auditoria não disponível (tabela NCM não carregada)")

    return auditor


def testar_tabeliao(analista, auditor):
    """Testa a geração de planilhas"""
    print("\n" + "=" * 60)
    print("TESTE DO AGENTE TABELIÃO")
    print("=" * 60)

    # Procurar tabela NCM para descrições
    arquivo_ncm = None
    for arq in DIRETORIO_NCM.glob("*.xlsx"):
        arquivo_ncm = arq
        break

    tabeliao = Tabeliao(diretorio_saida=DIRETORIO_OUTPUT, arquivo_ncm=arquivo_ncm)

    # Gerar planilhas para cada empresa
    empresas = analista.listar_empresas()
    for empresa in empresas:
        print(f"\n{'─' * 40}")
        print(f"Gerando planilha: {empresa.nome}")
        print("─" * 40)

        # Obter relatório de auditoria se disponível
        relatorio = auditor.executar(empresa) if auditor.tabela_ncm else None

        arquivo = tabeliao.executar(empresa, relatorio)

        if arquivo:
            print(f"   ✅ Gerado: {arquivo}")
        else:
            print(f"   ❌ Falha ao gerar planilha")

    # Listar arquivos gerados
    print(f"\n📁 Arquivos gerados em {DIRETORIO_OUTPUT}:")
    for arq in DIRETORIO_OUTPUT.glob("*.xlsx"):
        print(f"   • {arq.name}")

    return tabeliao


def main():
    print("\n" + "🚀 " * 20)
    print("TESTE DO PIPELINE VIRGÍLIO")
    print("🚀 " * 20)

    # Teste 1: Leitor
    declaracoes = testar_leitor()

    if not declaracoes:
        print("\n❌ Nenhuma declaração extraída. Verifique os PDFs.")
        return

    # Teste 2: Analista
    analista = testar_analista(declaracoes)

    # Teste 3: Auditor
    auditor = testar_auditor(analista)

    # Teste 4: Tabelião
    tabeliao = testar_tabeliao(analista, auditor)

    print("\n" + "=" * 60)
    print("✅ TESTE CONCLUÍDO COM SUCESSO!")
    print("=" * 60)
    print(f"\nArquivos gerados em: {DIRETORIO_OUTPUT}")


if __name__ == "__main__":
    main()
