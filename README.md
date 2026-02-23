# Deal Catcher AI Agent — Cérebro

Cérebro do agente: carrega dados financeiros do mock, calcula tendências e KPIs, avalia cada empresa com o LLM **DragonLLM/Llama-Open-Finance-8B** e imprime o ranking para M&A/investimento.

## Requisitos

- Python 3.11+
- **Modelo:** DragonLLM/Llama-Open-Finance-8B (Hugging Face). O repositório é **gated**: é necessário aceitar a licença e autenticar-se. **Recomendado:** use um ficheiro `.env` na raiz do projeto com o token (ver abaixo).
- GPU recomendada (o modelo tem ~8B parâmetros). Em CPU a inferência será lenta.

Para detalhes (o que é modelo gated, como criar o token, verificação), veja **[docs/HUGGINGFACE_LOGIN.md](docs/HUGGINGFACE_LOGIN.md)**.

## Instalação

```bash
cd "/home/victor/Desktop/Projects/Deal Catcher AI Agent"
python -m venv .venv
source .venv/bin/activate   # Linux/macOS
# .venv\Scripts\activate    # Windows
pip install -r requirements.txt
```

## Token Hugging Face (modelo gated)

Copie o ficheiro de exemplo e preencha o token:

```bash
cp .env.example .env
# Edite .env e coloque o seu token em HUGGING_FACE_HUB_TOKEN (crie em https://huggingface.co/settings/tokens)
```

O `main.py` carrega automaticamente o `.env` ao arrancar (via `python-dotenv`). O ficheiro `.env` não deve ser commitado (está no `.gitignore`).

## Execução

```bash
python main.py
```

O script:

1. Carrega `mock_data.json`
2. Calcula tendências (YoY) e métricas (margem, ROE, dívida/patrimônio)
3. Inicializa o LLM (primeira vez pode demorar para baixar o modelo)
4. Avalia cada empresa (score 0–100 + justificativa)
5. Ordena e imprime o ranking no console

## Estrutura

- **`mock_data.json`** — Dados simulados (10 empresas, 3 anos); formato alinhado à API Handelsregister.
- **`src/models.py`** — Modelos Pydantic e carga do mock.
- **`src/calculator.py`** — Motor de cálculo: tendências e KPIs por empresa.
- **`src/llm_brain.py`** — Integração LangChain + DragonLLM/Llama-Open-Finance-8B; score e justificativa.
- **`main.py`** — Orquestração e impressão do ranking.
- **`ARCHITECTURE.md`** — Explicação detalhada das decisões de arquitetura e da interação Python ↔ LLM.
- **`.env.example`** — Exemplo de variáveis de ambiente (token HF); copie para `.env` e preencha.
- **`docs/HUGGINGFACE_LOGIN.md`** — Modelo gated: o que é, como fazer login (.env, CLI ou variável de ambiente).

## Restrições desta etapa

- **Nenhuma** chamada HTTP à API Handelsregister; apenas `mock_data.json`.
- **Nenhuma** integração de e-mail; saída apenas no console.
