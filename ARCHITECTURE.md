# Arquitetura do Cérebro — Deal Catcher AI Agent

Este documento descreve as decisões de arquitetura do “cérebro” do agente: como o mock é carregado, como as métricas são calculadas em Python, como o LLM é integrado e como o ranking final é produzido. O objetivo é permitir que você analise a solução e pense em otimizações.

---

## 1. Visão geral do fluxo

```
mock_data.json → Pydantic (validação) → Motor de Cálculo (Python)
                                                    ↓
                                    CompanyFinancialSummary (narrative)
                                                    ↓
                                    LangChain + DragonLLM/Llama-Open-Finance-8B
                                                    ↓
                                    Score (0–100) + Justificativa
                                                    ↓
                                    Ordenação e impressão do ranking
```

- **Entrada:** apenas o arquivo `mock_data.json` (sem chamadas HTTP à API Handelsregister).
- **Saída:** ranking no console, do melhor para o pior, com score e justificativa por empresa.

---

## 2. Formato dos dados (mock e API)

A documentação da API Handelsregister (https://handelsregister.ai/de/documentation) descreve, entre outros, o recurso `financial_kpi` com campos como `year`, `revenue`, `net_income`, `employees`. O mock usa a nomenclatura em alemão dos demonstrativos (Bilanz/GuV), alinhada ao que a API pode retornar em outros endpoints (ex.: balanço/demonstrativos):

| Alemão (mock)     | Inglês / significado           |
| ----------------- | ------------------------------ |
| Umsatz            | Receita (revenue)              |
| Jahresueberschuss | Resultado líquido (net income) |
| Eigenkapital      | Patrimônio líquido (equity)    |
| Bilanzsumme       | Total do ativo (total assets)  |
| Verbindlichkeiten | Passivo (liabilities)          |

O código em `src/models.py` define:

- **YearlyFinancials:** um ano de dados (Umsatz, Jahresueberschuss, Eigenkapital, Bilanzsumme, Verbindlichkeiten).
- **CompanyRaw:** empresa com `company_id`, `name`, `industry`, `health_category_expected` e lista de `financials` (anos).

A função `load_mock_companies(path)` lê o JSON, valida com Pydantic e devolve uma lista de `CompanyRaw`. Qualquer desvio de tipo ou campo obrigatório é detectado na carga.

---

## 3. Motor de cálculo (Python)

O módulo `src/calculator.py` não usa o LLM; só matemática e regras fixas.

### 3.1 O que é calculado

Para cada empresa, o histórico de `financials` (ordenado por ano) é usado para:

1. **Tendências ano a ano (YoY)**  
   Para receita (Umsatz), lucro líquido (Jahresueberschuss) e patrimônio (Eigenkapital):
   - Variação percentual entre ano N e N+1: `(valor_N+1 - valor_N) / |valor_N| * 100`.
   - Casos especiais: se o valor anterior for 0, a variação é tratada (ex.: +100%, 0% ou -100%) para evitar divisão por zero.

2. **Margem líquida (%)**
   - Por ano: `Jahresueberschuss / Umsatz * 100` (só quando Umsatz ≠ 0).
   - São derivados: média no período e valor do último ano.

3. **ROE (%)**
   - Por ano: `Jahresueberschuss / Eigenkapital * 100` **apenas quando Eigenkapital > 0** (empresas com patrimônio negativo ou zero não entram no cálculo de ROE médio/último ano).

4. **Dívida / Patrimônio (Debt/Equity)**
   - Por ano: `Verbindlichkeiten / Eigenkapital` **apenas quando Eigenkapital > 0**.
   - Média e último ano são expostos; quando o patrimônio é negativo ou zero, o ratio fica `None` (evita interpretações enganosas).

### 3.2 Resumo estruturado para o LLM

O motor monta um **narrativo em texto** (`CompanyFinancialSummary.narrative`) que contém:

- Nome, ID e indústria da empresa.
- Período (primeiro e último ano).
- Série histórica de receita, lucro líquido e patrimônio, com as tendências YoY já calculadas.
- KPIs agregados: margem líquida (média e último ano), ROE (média e último ano), Debt/Equity (média e último ano), com “N/A” quando não aplicável.

Assim, o LLM **não** precisa fazer contas; ele recebe a “história” financeira e os indicadores já calculados e só precisa interpretar e dar score + justificativa.

### 3.3 Decisões de desenho

- **Cálculos determinísticos em Python:** métricas e tendências são 100% reproduzíveis e testáveis sem LLM.
- **Tratamento de edge cases:** divisão por zero e patrimônio negativo/zero são tratados de forma explícita (ROE e D/E não são inventados para anos inválidos).
- **Narrativa única:** um único texto por empresa concentra tudo que o modelo precisa, reduzindo tokens e mantendo o prompt simples.

---

## 4. Integração com o LLM (cérebro semântico)

### 4.1 Papel do LLM

O Python entrega **factos e números**; o LLM adiciona **interpretação** e **julgamento**:

- Considera a combinação de tendências (crescimento de receita vs. lucro vs. patrimônio).
- Considera níveis e evolução de margem, ROE e alavancagem.
- Produz um **score de 0 a 100** e uma **justificativa** orientada a M&A ou investimento.

Isso separa claramente: **lógica numérica** no Python, **lógica semântica** no LLM.

### 4.2 Stack: LangChain + Hugging Face

- **Modelo:** DragonLLM/Llama-Open-Finance-8B (Hugging Face), especializado em domínio financeiro e multilingue (incl. alemão).
- **Carregamento:** `transformers` (`AutoModelForCausalLM`, `AutoTokenizer`) + `pipeline("text-generation", ...)`.
- **LangChain:** `HuggingFacePipeline` (de `langchain_community` ou `langchain_huggingface`) envolve o pipeline; o fluxo é montado com `PromptTemplate` + LLM + `StrOutputParser()`.

A **chain** recebe um dicionário com a chave `narrative` (o texto do `CompanyFinancialSummary`). O template também recebe uma instrução de formato para a resposta (pedir “SCORE:” e “JUSTIFICATION:”), para facilitar o parsing.

### 4.3 Formato da resposta e parsing

O prompt pede ao modelo que responda em duas linhas:

1. `SCORE: <número inteiro de 0 a 100>`
2. `JUSTIFICATION: <texto curto>`

O módulo `llm_brain.py` usa expressões regulares para:

- Extrair o número após “SCORE:” e limitá-lo ao intervalo [0, 100].
- Extrair o texto após “JUSTIFICATION:” até o próximo bloco ou fim da resposta.

Se o modelo não seguir o formato, um valor default (ex.: 50) é usado para o score e toda a resposta pode ser usada como justificativa, para evitar quebras.

### 4.4 Uso de recursos

- O modelo é “gated” no Hugging Face: é necessário aceitar a licença na página do modelo e, em muitos casos, fazer `huggingface-cli login`.
- `device_map="auto"` e `torch_dtype="auto"` permitem usar GPU se disponível e ajustar o tipo de dados.
- Para máquinas com pouca VRAM, pode-se trocar para uma versão quantizada (ex.: DragonLLM/Llama-Open-Finance-8B-FP8) e, se necessário, usar `bitsandbytes` para carga em 8/4 bits; a arquitetura da chain permanece a mesma.

---

## 5. Ranqueamento e saída

- **Entrada:** lista de `LLMScoreResult` (uma por empresa), cada um com `score` e `justification`.
- **Ordenação:** por `score` decrescente (melhor oportunidade primeiro).
- **Saída:** impressão no console, em formato legível, com posição no ranking, nome, ID, score e justificativa.

Nenhuma persistência (ficheiros, base de dados) é feita nesta etapa; o foco é validar o cérebro (dados → métricas → LLM → ranking).

---

## 6. Como a lógica matemática interage com o LLM

1. **Python** lê o mock, valida com Pydantic e garante que só entram anos e números coerentes.
2. **Python** calcula, para cada empresa, tendências YoY e KPIs (margem, ROE, D/E), com regras fixas e tratamento de edge cases.
3. **Python** monta um único texto (narrative) por empresa com essa “história” e os números já processados.
4. **LangChain** envia esse texto ao LLM com um prompt que pede score e justificativa para M&A/investimento.
5. **LLM** gera texto livre; **Python** extrai score e justificativa via regex e monta `LLMScoreResult`.
6. **Python** ordena os resultados por score e imprime o ranking.

Em resumo: **toda a matemática e consistência dos dados ficam no Python**; o **LLM só interpreta o resumo já calculado** e devolve uma nota e um texto. Isso mantém o sistema auditável (você pode inspecionar os inputs do LLM) e permite trocar o modelo ou o prompt sem reescrever o motor de cálculo.

---

## 7. Possíveis otimizações

- **Prompt:** Ajustar o texto do sistema/instruções para encorajar respostas mais estáveis no formato “SCORE:” / “JUSTIFICATION:”, ou usar few-shot examples.
- **Parsing:** Se o modelo suportar structured output (JSON), pedir `{"score": int, "justification": str}` e usar um parser JSON em vez de regex.
- **Batch:** Avaliar várias empresas em uma única chamada (uma narrative por empresa no mesmo prompt) para reduzir chamadas ao modelo, trocando por prompts maiores e parsing mais cuidadoso.
- **Cache:** Guardar resultados do LLM por `company_id` (ou hash do narrative) para não reavaliar o mesmo resumo em execuções repetidas.
- **Métricas adicionais:** Incluir no narrative outros indicadores (ex.: liquidez, variação da Bilanzsumme) se o mock ou a API passarem a expor esses campos.
- **Modelo:** Testar a versão quantizada (FP8/8b) ou outro modelo financeiro do Hugging Face mantendo a mesma interface (narrative in → score + justification out).

Com isso, você tem uma base clara para evoluir o algoritmo e o fluxo do Deal Catcher sem perder o controle sobre a parte numérica e sobre o que o LLM realmente recebe e devolve.
