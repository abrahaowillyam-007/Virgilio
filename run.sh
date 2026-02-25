#!/bin/bash
# Script para executar o Projeto Virgílio

cd "$(dirname "$0")"

# Verificar se o ambiente virtual existe
if [ ! -d "venv" ]; then
    echo "🔧 Criando ambiente virtual..."
    python3 -m venv venv
fi

# Ativar ambiente virtual
source venv/bin/activate

# Instalar dependências
echo "📦 Verificando dependências..."
pip install -q -r requirements.txt

# Executar aplicação
echo "🚀 Iniciando Virgílio..."
streamlit run src/gui/app.py --server.port 8501
