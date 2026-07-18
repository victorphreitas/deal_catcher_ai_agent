"""
Modelos Pydantic para o mock_data.json (apenas Balanço Patrimonial / HGB).
Mapeia os campos em alemão do balanço para estruturas tipadas e validadas.
"""
from __future__ import annotations

from pathlib import Path
from typing import Optional

import json
from pydantic import BaseModel, Field


# --- Dados brutos (formato do mock: apenas balanço) ---

class YearlyFinancials(BaseModel):
    """Um ano de dados do balanço patrimonial (nomenclatura alemã HGB/IFRS)."""
    year: int = Field(..., ge=2000, le=2030)
    Bilanzsumme: float = Field(..., description="Total do ativo / Total assets")
    Eigenkapital: float = Field(..., description="Patrimônio líquido / Equity")
    Rueckstellungen: float = Field(default=0, description="Provisões")
    Verbindlichkeiten: float = Field(..., description="Passivo total / Total liabilities")
    Kurzfristige_Verbindlichkeiten: float = Field(..., description="Passivo de curto prazo")
    Verbindlichkeiten_LuL: float = Field(default=0, description="Fornecedores / Trade payables")
    Umlaufvermoegen: float = Field(..., description="Ativo circulante / Current assets")
    Vorraete: float = Field(default=0, description="Estoques / Inventories")
    Forderungen_LuL: float = Field(default=0, description="Contas a receber / Trade receivables")
    Kassenbestand: Optional[float] = Field(default=None, description="Caixa e equivalentes; nulo = dado não disponível")
    Immaterielle_Vermoegensgegenstaende: float = Field(default=0, description="Ativos intangíveis")
    net_income: Optional[float] = Field(default=None, description="Jahresergebnis / Net Income (EUR); opcional, preenchido pelo mapper da API")
    # Optional balance sheet quality (API may provide; used for abnormal-growth checks in Bloco 5)
    Sonstige_Vermoegensgegenstaende: float = Field(default=0, description="Sonstige Vermögensgegenstände / Other assets")
    Rechnungsabgrenzungsposten: float = Field(default=0, description="Rechnungsabgrenzungsposten / Accruals and deferred items")


class CompanyRaw(BaseModel):
    """Uma empresa no formato do mock_data.json (lista de financials por ano)."""
    company_id: str
    name: str
    industry: str
    health_category_expected: str = Field(default="", description="Apenas referência")
    financials: list[YearlyFinancials] = Field(..., min_length=1)
    net_income_eur: Optional[float] = Field(
        default=None,
        description="Jahresergebnis (Net Income) do ano mais recente (t) em EUR; preenchido pelo mapper da API",
    )
    # Contato e gestão (preenchidos pelo mapper da API quando disponíveis)
    address_formatted: str = Field(default="", description="Endereço formatado (address.formatted_value)")
    management_names: list[str] = Field(default_factory=list, description="Nomes de diretores/proprietários (representation DIRECTOR/OWNER)")
    email: Optional[str] = Field(default=None, description="E-mail de contato")
    website: Optional[str] = Field(default=None, description="URL do site")
    linkedin_url: Optional[str] = Field(default=None, description="URL do LinkedIn (contact.social_media.linkedin)")
    # Extended company metadata (populated by API mapper; absent in mock data)
    legal_form: Optional[str] = None
    active: Optional[bool] = None
    founded_year: Optional[int] = None
    status: Optional[str] = None
    publications: list[dict] = Field(default_factory=list)
    liquidation_date: Optional[str] = Field(default=None, description="Data de início da liquidação (representation role=LIQUIDATOR, start_date)")


def load_mock_companies(path: str | Path) -> list[CompanyRaw]:
    """Carrega e valida o JSON de mock; retorna lista de CompanyRaw."""
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"Mock data não encontrado: {p}")
    with open(p, "r", encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, list):
        raise ValueError("mock_data.json deve ser uma lista de empresas.")
    return [CompanyRaw.model_validate(item) for item in data]
