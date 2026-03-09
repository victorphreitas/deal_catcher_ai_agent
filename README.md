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

---

## Conformidade com requisitos do cliente (auditoria)

O motor de cálculo (`src/calculator.py`) e o mapeamento da API (`src/api_client.py`) foram alinhados aos requisitos de análise de risco de crise **apenas com base em balanço patrimonial (HGB/IFRS)**:

- **Debt-to-Assets:** Ratio (Verbindlichkeiten + Rueckstellungen) / Bilanzsumme calculado e incluído no Bloco 1 (Solvência), na tabela **Ratio Overview** (coluna D/A) e nas métricas enviadas ao LLM.
- **Dados reais da API:** Quando a API OpenRegister fornecer os campos `short_term_liabilities`, `receivables`, `trade_payables`, `intangibles`, `current_assets`, `other_assets` ou `accruals`, eles são mapeados para o modelo. Na ausência deles, usam-se fallbacks (ex.: 50% do passivo total para curto prazo, 0 para recebíveis/fornecedores).
- **Abnormal growth (Working Capital — Bloco 4):** Apenas crescimento **superior a 25% ano a ano** (ou crescimento a partir de zero) em recebíveis, estoques ou fornecedores gera pontos. Critério explícito no código (`WORKING_CAPITAL_GROWTH_THRESHOLD_PCT`).
- **Abnormal growth (Balance Sheet Quality — Bloco 5):** Crescimento anormal em **Sonstige Vermögensgegenstände** (other assets) ou **Rechnungsabgrenzungsposten** (accruals), definido como crescimento > 25% YoY ou passagem de zero para positivo, adiciona pontos dentro do teto de 5 do bloco.
- **Auto-escalação:** Se Equity ≤ 0 e (Current Ratio < 1 ou NWC < 0) → score mínimo 70. **Sem passivo de curto prazo (kv=0):** equity ≤ 0 por si só dispara score mínimo 70 (situação crítica).
- **Lacunas de dados:** Quando Forderungen_LuL e Verbindlichkeiten_LuL estão ausentes (zerados) em todos os anos, a narrative inclui menção para o LLM indicar que a avaliação de Working Capital está limitada pela falta de dados.
