# Como a matemática se conecta ao prompt do LLM (Distressed M&A)

## Objetivo

O agente passou a buscar a **“Tempestade Perfeita”**: empresas que estão **sangrando** (lucro negativo, receita em queda) e com **alto risco de insolvência** (dívida engolindo o patrimônio), mas com **valor de liquidação positivo** (ativos totais > dívida). Ou seja, ruins o suficiente para serem vendidas na baixa e com ativos que justifiquem compra para turnaround ou liquidação.

---

## 1. O que o Python calcula e envia ao LLM

O motor em `calculator.py` passa a calcular três blocos explícitos e a colocá-los na narrative:

1. **Sangramento de caixa**  
   - `cash_bleeding`: verdadeiro se (i) lucro líquido negativo e piorando ano a ano, ou (ii) lucro negativo e receita estagnada/em queda.  
   - `cash_bleeding_reason`: texto curto (“negative net income; net income worsening YoY; revenue flat or declining”) para o LLM interpretar.

2. **Risco de insolvência**  
   - `insolvency_risk`: CRITICAL (patrimônio negativo), HIGH (D/E ≥ 3), ELEVATED (D/E ≥ 1), LOW (D/E < 1).  
   - `insolvency_ratio_note`: número do D/E ou mensagem “negative equity; debt exceeds equity”.  
   Assim o LLM vê de forma explícita se a dívida está “engolindo” o patrimônio.

3. **Fator de salvação (valor de liquidação)**  
   - `liquidation_value_positive`: Bilanzsumme > Verbindlichkeiten no último ano.  
   - `asset_cover_ratio`: Bilanzsumme / Verbindlichkeiten.  
   Ou seja: mesmo quebrada, a empresa tem ativos que, em tese, cobrem a dívida se liquidados.

A narrative inclui ainda as séries de receita, lucro, patrimônio, ativos e passivos, mais a seção **“DISTRESSED M&A ASSESSMENT”** com esses três blocos. O LLM não inventa esses factos; ele só os interpreta.

---

## 2. O que o prompt pede ao LLM

O prompt define o papel: **investidor de ativos estressados (turnaround/liquidação)**. E define a **escala invertida**:

- **Score 100** = pior saúde financeira (sangramento + alto risco de insolvência) **e** melhor upside de liquidação (ativos cobrem a dívida) → **melhor alvo de compra na baixa**.
- **Score 0** = ou a empresa está saudável (sem oportunidade distressed) ou está ruim **sem** valor de salvamento (ativos não cobrem dívida) → **péssimo alvo**.

A justificativa deve focar em **viabilidade de turnaround** ou **valor de liquidação dos ativos frente ao endividamento**.

Ou seja: a **matemática** diz *o que está acontecendo* (sangramento, insolvência, ativos vs dívida). O **LLM** junta esses factos e responde *quão boa é a oportunidade de Distressed M&A* e *por quê* (turnaround vs liquidação).

---

## 3. Como o modelo diferencia “ruim sem salvação” de “ruim e ótimo alvo”

- **Ruim sem salvação**  
  - Sangramento e/ou insolvência alta, mas **liquidation_value_positive = False** (ativos ≤ dívida).  
  - Ou **asset_cover_ratio** baixo (ex.: 0,8).  
  O LLM vê na narrative que não há “fator de salvação” e tende a dar **score baixo** (0–40): risco alto sem upside claro de liquidação.

- **Ruim e ótimo alvo**  
  - Sangramento e/ou insolvência alta **e** **liquidation_value_positive = True**, com **asset_cover_ratio** > 1 (ex.: 1,2 ou 1,5).  
  O LLM vê que a empresa está em distress mas que os ativos cobrem (e superam) a dívida, e tende a dar **score alto** (70–100): oportunidade de compra na baixa para turnaround ou liquidação.

A **combinação** dos três blocos (sangramento + insolvência + valor de liquidação) é o que permite ao modelo separar “ruim e sem atrativo” de “ruim e alvo desejável” para o fundo de turnaround.
