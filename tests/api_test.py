import requests
import json

# Substitua pela sua chave real
API_KEY = "sk_live_Mrb7RAtrcKv2eFcD2dYBMG"
URL = "https://api.openregister.de/v1/search/company"

# Montando a query combinando as duas regras
payload = {
    "filters": [
        {
            # Regra 1: Lucro Líquido <= 1.000.000 EUR (em centavos)
            "field": "net_income",
            "max": "100000000"
        },
        {
            # Regra 2: Apenas empresas ativas
            "field": "active",
            "value": "true" 
        }
    ],
    # Pegando os 10 primeiros resultados para testar
    "pagination": {
        "page": 1,
        "per_page": 10
    }
}

headers = {
    "Authorization": f"Bearer {API_KEY}",
    "Content-Type": "application/json"
}

print("Buscando empresas (Filtros: Lucro <= 1M EUR E Ativas)...\n")

response = requests.post(URL, json=payload, headers=headers)

if response.status_code == 200:
    data = response.json()
    total_encontrado = data['pagination']['total_results']
    
    print(f"✅ SUCESSO! Encontramos {total_encontrado} empresas que se encaixam nas DUAS regras.\n")
    print("--- TOP 10 RESULTADOS ---")
    
    for i, company in enumerate(data['results']):
        # Usando .get() para evitar erro se a empresa não tiver o campo preenchido
        nome = company.get('name', 'N/A')
        comp_id = company.get('company_id', 'N/A')
        legal_form = company.get('legal_form')
        forma_legal = legal_form.upper() if legal_form else 'N/A'
        tribunal = company.get('register_court', 'N/A')

        print(f"{i+1}. Nome: {nome}")
        print(f"   ID: {comp_id}")
        print(f"   Forma Legal: {forma_legal}")
        print(f"   Tribunal: {tribunal}")
        print("-" * 30)
else:
    print(f"❌ Erro na requisição: {response.status_code}")
    print(response.text)