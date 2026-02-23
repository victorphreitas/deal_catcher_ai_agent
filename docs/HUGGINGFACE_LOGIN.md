# Modelo gated e login no Hugging Face

O modelo **DragonLLM/Llama-Open-Finance-8B** usado neste projeto é **gated**. Este documento explica o que isso significa, como usar em desenvolvimento e em produção, e os passos para fazer o login.

---

## O que é um modelo "gated"?

No Hugging Face, **gated** significa que o repositório do modelo tem **restrição de acesso**: você só pode baixar ou usar o modelo depois de:

1. **Aceitar a licença** do modelo na página do repositório (e às vezes informar nome/email).
2. **Autenticar-se** na sua conta Hugging Face ao baixar (via token ou `huggingface-cli login`).

Isso é comum em modelos baseados em **Llama** (Meta): a licença da Meta exige que o Hugging Face só libere o uso após aceite explícito dos termos. O DragonLLM/Llama-Open-Finance-8B é derivado do Llama 3.1, por isso é gated.

**Resumo:** gated = acesso controlado por licença + autenticação; não é pago nem inacessível, é só um passo a mais antes de usar.

---

## Posso usar no meu projeto final?

**Sim.** Depois de aceitar a licença e configurar a autenticação, você pode usar o modelo normalmente no seu projeto (local ou servidor).

- **Uso local:** Recomenda-se um ficheiro `.env` na raiz com `HUGGING_FACE_HUB_TOKEN`; o `main.py` carrega-o ao arrancar. Alternativa: `huggingface-cli login`.
- **Uso em produção / CI:** Use variável de ambiente `HUGGING_FACE_HUB_TOKEN` ou `HF_TOKEN` (ou um `.env` carregado pelo seu ambiente). O `transformers`/`huggingface_hub` usam o token automaticamente.
- **Licença:** Verifique o texto da licença do modelo (Llama 3.1 / DragonLLM) para uso comercial, se o seu projeto for comercial. Em muitos casos uso interno e até comercial é permitido sob condições da licença.

Nenhuma alteração de código é obrigatória: basta que o ambiente tenha o token configurado (ou o `huggingface-cli login` já feito) quando o modelo for baixado/carregado.

---

## Como fazer o login para o modelo funcionar

Fluxo em 3 partes: **conta + aceitar licença + autenticação no ambiente onde você roda o projeto**.

### 1. Conta no Hugging Face

- Acesse [huggingface.co](https://huggingface.co) e crie uma conta (ou faça login).

### 2. Aceitar a licença do modelo

- Abra: [https://huggingface.co/DragonLLM/Llama-Open-Finance-8B](https://huggingface.co/DragonLLM/Llama-Open-Finance-8B).
- Na página, deve aparecer um aviso de que o modelo é gated e um botão tipo **"Agree and access repository"** (ou similar).
- Clique, leia os termos e aceite. Às vezes pedem nome/email; preencha se exigido.
- Depois disso, a sua conta fica autorizada a acessar esse repositório.

### 3. Autenticação no ambiente (onde você roda o projeto)

Você precisa que o ambiente onde executa `python main.py` tenha um **token de acesso** válido. Três formas:

#### Opção A – Arquivo .env (recomendado)

1. Em [huggingface.co/settings/tokens](https://huggingface.co/settings/tokens), crie um token com permissão **Read**.
2. Na raiz do projeto, copie o exemplo e edite:
   ```bash
   cp .env.example .env
   ```
3. Abra `.env` e preencha com o seu token:
   ```
   HUGGING_FACE_HUB_TOKEN=hf_xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
   ```
4. O `main.py` carrega o `.env` ao arrancar (via `python-dotenv`). O ficheiro `.env` está no `.gitignore` — não o commite.

#### Opção B – Login via CLI

1. Instale: `pip install huggingface_hub`
2. Execute: `huggingface-cli login` e cole o token quando pedir.
3. O token fica salvo em `~/.cache/huggingface/token`.

#### Opção C – Variável de ambiente (servidor, CI)

Defina no ambiente onde o código roda:
```bash
export HUGGING_FACE_HUB_TOKEN="hf_xxxxxxxx"
```
(ou `HF_TOKEN` — ambos são aceitos.)

---

## Verificação rápida

- Com token configurado (CLI ou env), ao rodar `main.py` a primeira vez o script vai baixar o modelo.
- Se aparecer erro **401** ou **403**, a licença não foi aceita ou o token está errado/inválido — confira os passos 2 e 3.
- Se a licença estiver aceita e o token correto, o modelo sobe e o ranking roda normalmente.

---

## Resumo

| Pergunta                  | Resposta                                                                                                                                 |
|---------------------------|------------------------------------------------------------------------------------------------------------------------------------------|
| O que é modelo gated?     | Modelo com acesso restrito: é preciso aceitar a licença na página do modelo e estar autenticado (token) para baixar/usar.                |
| Posso usar no projeto final? | Sim. Use token em variável de ambiente em produção; localmente pode usar `huggingface-cli login` uma vez.                              |
| Como fazer o login?       | (1) Aceitar licença na página do DragonLLM/Llama-Open-Finance-8B; (2) Criar token em Settings → Access Tokens; (3) Colocar o token em `.env` como `HUGGING_FACE_HUB_TOKEN` (recomendado), ou `huggingface-cli login`, ou variável de ambiente. |
