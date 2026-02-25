# Projeto Virgílio - Sistema de Catálogo de Importações

## Contexto do Projeto
Sistema para processamento de Declarações de Importação (DI e DUIMP) para empresas de importação que trazem produtos da China. O objetivo é criar um catálogo consolidado de produtos importados, classificados por NCM e Fornecedor, com análise fiscal integrada.

## Arquitetura de Agentes

O sistema utiliza 4 agentes especializados coordenados por um Orquestrador:

```
PDF ──▶ LEITOR ──▶ ANALISTA ──▶ AUDITOR ──▶ TABELIÃO ──▶ Excel/HTML
```

### 🔍 LEITOR (src/agents/leitor.py)
- **Função**: Extração de dados brutos de PDFs
- **Entrada**: Arquivo PDF (DI ou DUIMP)
- **Saída**: DeclaracaoImportacao
- **Responsabilidades**:
  - Detectar tipo de documento (DI vs DUIMP)
  - Extrair: número, data, importador, NCMs, produtos, valores
  - Lidar com diferentes layouts de PDF

### 📊 ANALISTA (src/agents/analista.py)
- **Função**: Organização e consolidação
- **Entrada**: DeclaracaoImportacao
- **Saída**: EmpresaConsolidada
- **Responsabilidades**:
  - Agrupar por empresa (CNPJ)
  - Organizar produtos por NCM
  - Consolidar quantidades e valores
  - Rastrear ocorrências em múltiplas DIs

### ⚖️ AUDITOR (src/agents/auditor.py) - MODO CONSERVADOR
- **Função**: Análise fiscal especializada
- **Entrada**: EmpresaConsolidada + Tabela NCM Receita
- **Saída**: RelatorioAuditoria
- **Modo**: CONSERVADOR (só reporta >85% confiança)
- **Responsabilidades**:
  - Validar NCMs na tabela oficial
  - Verificar compatibilidade descrição x NCM
  - Identificar termos contraditórios
  - Verificar capítulo correto
  - Sugerir correções com alta certeza

### 📝 TABELIÃO (src/agents/tabeliao.py)
- **Função**: Documentação e exportação
- **Entrada**: EmpresaConsolidada + RelatorioAuditoria
- **Saída**: Excel (uma planilha por empresa) + HTML
- **Responsabilidades**:
  - Uma planilha .xlsx por empresa
  - Uma aba por NCM
  - Comentários nas células com números das DIs
  - Aba RESUMO com estatísticas
  - Aba AUDITORIA com inconsistências
  - Relatórios HTML

## Estrutura de Saída (Excel)

```
[Empresa].xlsx
├── RESUMO (estatísticas gerais)
├── [NCM 8471.30.19] (produtos deste NCM)
├── [NCM 8544.42.00] (produtos deste NCM)
├── ...
└── AUDITORIA (inconsistências fiscais)
```

## Regras de Negócio

### Consolidação
- Produtos são agrupados por: NCM + Descrição similar + Fornecedor
- Cada DI nova adiciona ocorrência ao produto existente
- Totais são acumulados (quantidade, valor)

### Auditoria Fiscal (Modo Conservador)
- **Alta Confiança (>85%)**: REPORTA
  - NCM não existe na tabela oficial
  - Termos contraditórios (ex: "plástico" em NCM de "metal")
  - Capítulo claramente incompatível
- **Média Confiança (60-85%)**: IGNORA
  - Termos do produto não encontrados no NCM
- **Baixa Confiança (<60%)**: IGNORA

---

## Aprendizados do Projeto

### Parsing de PDFs
- DI antiga: formato "XX/XXXXXXX-X"
- DUIMP: formato "XXBRXXXXXXXXXXXXXX"
- Tabelas são mais confiáveis que texto corrido
- pdfplumber funciona bem para ambos os formatos

### Padrões de NCM
- NCMs de produto têm 8 dígitos (XXXX.XX.XX)
- Descrição concatenada é crucial para análise
- Capítulo (2 primeiros dígitos) define categoria geral

### Erros Comuns
<!-- Documentar erros encontrados e como foram resolvidos -->

### Otimizações Fiscais Identificadas
<!-- Documentar oportunidades de otimização encontradas -->

---

## Decisões Técnicas

| Data | Decisão | Motivo |
|------|---------|--------|
| 2026-02-24 | Python + Streamlit para GUI | Interface rápida, fácil deploy |
| 2026-02-24 | Arquitetura de 4 agentes | Separação de responsabilidades |
| 2026-02-24 | Auditor conservador | Evitar falsos positivos |
| 2026-02-24 | Uma planilha por empresa | Organização por cliente |
| 2026-02-24 | XLSX com descrição concatenada | Hierarquia completa para auditoria |
| 2026-02-24 | pdfplumber para parsing | Melhor extração de tabelas de PDFs |
| 2026-02-24 | openpyxl para Excel | Suporte a comentários nas células |

---

## Preferências do Usuário
- Auditor em modo CONSERVADOR (alta certeza apenas)
- Uma planilha por empresa importadora
- Comentários nas células com números das DIs
- Foco em otimização fiscal
- Interface gráfica para upload gradual de PDFs

---

## Como Executar

```bash
cd ~/Documents/GitHub/Virgílio
./run.sh
```

Ou manualmente:
```bash
cd ~/Documents/GitHub/Virgílio
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
streamlit run src/gui/app.py
```

---

## Próximos Passos
1. ✅ Estrutura de agentes implementada
2. ✅ Tabela NCM carregada
3. ⏳ Aguardando PDFs de exemplo (DI e DUIMP) para calibrar parsers
4. ⏳ Testar pipeline completo
5. ⏳ Ajustar regras de auditoria conforme feedback
