# Estado atual do projeto — OpenRegister, Cérebro e E-mail

Documentação do fluxo atual do Deal Catcher AI Agent: da API OpenRegister ao cérebro (cálculo + LLM) e ao envio de e-mail. Use este documento para montar prompts das próximas funcionalidades.

---

## Visão geral do fluxo

O ponto de entrada principal é **main.py**. O fluxo é linear:

**Busca API → Enriquecimento (cache + mapper) → Cálculo → LLM → Ranking no terminal → Filtro para e-mail → Envio SMTP**

```
.env (OPENREGISTER_API_KEY, TARGET_KEYWORDS, SEARCH_BATCH_SIZE, SEND_EMAIL, EMAIL_TO, SMTP_*)
    ↓
OpenRegisterClient.search_target_companies()  →  POST /v1/search/company
    ↓
Para cada company_id: get_company_financials()  →  cache ou GET /v1/company/{id}
    ↓
map_api_response_to_company_raw()  →  lista de CompanyRaw
    ↓
calculator.compute_summary(c)  →  CompanyFinancialSummary (score, narrative)
    ↓
llm_brain.analyze_company(summary, chain)  →  LLMScoreResult (relatório executivo)
    ↓
Ordenação por score (maior crise primeiro)
    ↓
Impressão RANKING FINAL no terminal (todas as empresas)
    ↓
Filtro: Score >= 30 e Net Income <= 1M EUR  →  send_executive_report(filtered, EMAIL_TO)
```

---

## 1. Conexão com a API OpenRegister

**Módulo:** `src/api_client.py`  
**Classe:** `OpenRegisterClient`

- **Inicialização:** usa `OPENREGISTER_API_KEY` do `.env`; cache em `cache_empresas.json` (path configurável).
- **Variáveis de ambiente:**
  - `OPENREGISTER_API_KEY` — obrigatória
  - `SEARCH_BATCH_SIZE` — máximo de empresas por busca (default 10)
  - `TARGET_KEYWORDS` — palavras-chave separadas por vírgula (ex.: "Gefahrengut, Tankstellenlogistik"). Se vazia, busca sem filtro de texto.

**Métodos:**

| Método | Descrição |
|--------|-----------|
| `search_target_companies(page, per_page)` | POST `/v1/search/company`. Filtros: net_income max 100.000.000 (1M EUR), active true. Se TARGET_KEYWORDS existir, uma chamada por keyword com `query: { value: keyword }`, resultados unificados por company_id (OR), limitados a per_page. |
| `get_company_financials(company_id)` | GET `/v1/company/{company_id}`. Antes consulta cache; se hit retorna (dados, True), senão chama API, grava cache, retorna (dados, False). |

**Mapper:** `map_api_response_to_company_raw(company_id, api_response)` — converte resposta bruta (lista `indicators` em centavos) para `CompanyRaw`: ano a ano em EUR, campos do balanço em alemão, e `net_income_eur` do último ano (t). Retorna None se não houver indicators válidos.

---

## 2. Fluxo no main.py (passo a passo)

1. Inicializa `OpenRegisterClient()`, lê `_get_search_batch_size()` e `_get_target_keywords()`.
2. Chama `client.search_target_companies(page=1, per_page=search_batch_size)` → lista de itens (id/company_id, name, etc.).
3. Para cada item: `get_company_financials(company_id)` → dados ou cache. Se data is None, ignora. Senão `map_api_response_to_company_raw(company_id, data)` → CompanyRaw ou None. Só empresas com CompanyRaw válido entram em `companies`.
4. **Cérebro — Cálculo:** `summaries = [compute_summary(c) for c in companies]` (`calculator.compute_summary`). Crisis Score 0–100 e categoria (Stable, Strained, At Risk, Acute Crisis) determinístico a partir do balanço; monta CompanyFinancialSummary (métricas, tabela, narrative para o LLM).
5. **Cérebro — LLM:** `chain = _build_llm_chain()` (ReportGenerator: Qwen opcional → Gemini → OpenAI → mock). Para cada summary, `analyze_company(summary, chain)` gera relatório executivo e retorna LLMScoreResult (score/categoria do Python + texto do LLM). O main preenche `result.last_year_net_income_eur` a partir de company.
6. Ordenação: `results.sort(key=lambda r: r.score, reverse=True)` — maior crise primeiro.
7. **Terminal:** impressão do RANKING FINAL para **todas** as empresas: nome, ID, score, categoria, Net Income (letztes Jahr), provider, resumo, sinais de alerta, ratio overview, diagnósticos, lacunas, próximos passos.
8. **E-mail:** Só se EMAIL_TO e SEND_EMAIL true. Filtro: Score >= 30 e Net Income (ano t) <= 1.000.000 EUR (usa company.financials[-1].net_income). Se lista filtrada vazia → mensagem no terminal (e-mail não enviado). Senão `send_executive_report(filtered_for_email, recipient)`.

---

## 3. Modelos de dados (resumo)

- **CompanyRaw** (`src/models.py`): company_id, name, industry, financials (lista YearlyFinancials), net_income_eur (opcional, ano t).
- **YearlyFinancials:** campos do balanço (Bilanzsumme, Eigenkapital, Verbindlichkeiten, etc.) + net_income opcional (EUR).
- **CompanyFinancialSummary** (`src/calculator.py`): saída do cálculo (score, categoria, narrative, métricas, tabelas).
- **LLMScoreResult** (`src/llm_brain.py`): resultado final por empresa (identificação, score, category, executive_summary, top_warning_signals, diagnósticos, last_year_net_income_eur, provider).

---

## 4. E-mail

**Módulo:** `src/email_service.py`

- Função: `send_executive_report(results, recipient_email)`.
- Config SMTP via .env (SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD, EMAIL_FROM).
- Assunto: "Distressed M&A Alert: Krisenerkennung Report".
- HTML (alemão): tabela de resumo (Unternehmen, ID, Krisen-Score, Kategorie com cores); blocos por empresa com Jahresergebnis (Net Income), Kurzfazit e Top Warnsignale.
- Recebe apenas a lista **já filtrada** (Score >= 30 e Net Income <= 1M EUR); não aplica filtro internamente.

---

## 5. Funcionalidades atuais (checklist para o prompt)

- Busca OpenRegister com filtros net_income e active e opcionalmente TARGET_KEYWORDS (OR por keyword).
- Tamanho da busca configurável por SEARCH_BATCH_SIZE.
- Cache local por company_id em cache_empresas.json; uso transparente em get_company_financials.
- Mapeamento API → CompanyRaw (indicators → YearlyFinancials em EUR + net_income_eur ano t).
- Cálculo determinístico do Crisis Score (0–100) e categoria apenas com balanço.
- LLM em cascata (Qwen → Gemini → OpenAI → mock) para relatório executivo; score não é recalculado pelo LLM.
- Ranking completo no terminal para todas as empresas, com Net Income (letztes Jahr) exibido.
- Filtro para e-mail: Score >= 30 e Net Income <= 1M EUR; envio só se houver ao menos um resultado; HTML com tabela e blocos (Jahresergebnis, Kurzfazit, Warnsignale).

---

## 6. Outros módulos (fora do fluxo principal)

- `src/openregister_api.py` e `src/openregister_client.py`: outro cliente OpenRegister (requests vs SDK); não usados pelo main.py atual.
- `src/crisis_pipeline.py` + `src/crisis_agent.py`: pipeline alternativo (OpenRegisterAPI + CacheManager + analyze_crisis placeholder); entrada por `scripts/run_crisis_pipeline.py`. Não usa o mesmo fluxo do main (sem calculator/llm_brain do cérebro atual).
- `src/cache_manager.py`: cache em processed_companies.json usado pelo crisis_pipeline, não pelo main (que usa o cache dentro de OpenRegisterClient).

---

## 7. Próximos passos possíveis (para montar o prompt)

Com esse estado claro, você pode pedir por exemplo:

- Novos filtros na busca ou no critério de e-mail.
- Unificar o crisis_pipeline ao mesmo fluxo do cérebro/email.
- Novas seções no HTML do e-mail ou no relatório do terminal.
- Outra fonte de dados (ex.: mock) além da OpenRegister no mesmo fluxo.
- Logs, métricas ou persistência (ex.: salvar ranking em JSON/DB) antes ou depois do e-mail.

Descreva a funcionalidade desejada no próximo prompt para receber alterações concretas nos arquivos listados acima.
