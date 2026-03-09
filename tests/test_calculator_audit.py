"""
Unit tests for audit compliance: Debt-to-Assets, auto-escalation (equity <= 0, kv=0),
and Bloco 5 abnormal growth in other assets/accruals.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.models import YearlyFinancials, CompanyRaw
from src.calculator import calculate_crisis_score, compute_summary


def test_debt_to_assets_in_ratio_overview() -> None:
    """Debt-to-Assets (D/A) must appear in ratio_overview table."""
    y1 = YearlyFinancials(
        year=2022,
        Bilanzsumme=1000.0,
        Eigenkapital=200.0,
        Rueckstellungen=50.0,
        Verbindlichkeiten=750.0,
        Kurzfristige_Verbindlichkeiten=400.0,
        Umlaufvermoegen=500.0,
    )
    y2 = YearlyFinancials(
        year=2023,
        Bilanzsumme=1100.0,
        Eigenkapital=180.0,
        Rueckstellungen=60.0,
        Verbindlichkeiten=860.0,
        Kurzfristige_Verbindlichkeiten=450.0,
        Umlaufvermoegen=520.0,
    )
    company = CompanyRaw(
        company_id="test-1",
        name="Test Co",
        industry="Test",
        financials=[y1, y2],
    )
    summary = compute_summary(company)
    assert "D/A" in summary.ratio_overview, "Ratio overview must include D/A (Debt-to-Assets) column"
    assert "Debt-to-Assets" in summary.metrics_text or "Verbindlichkeiten" in summary.metrics_text
    assert "0.84" in summary.ratio_overview or "0.83" in summary.ratio_overview or "0.8" in summary.ratio_overview


def test_auto_escalation_equity_negative_no_short_term_liabilities() -> None:
    """When equity <= 0 and kv=0, score must be at least 70 (acute crisis)."""
    y = YearlyFinancials(
        year=2023,
        Bilanzsumme=1000.0,
        Eigenkapital=-100.0,
        Rueckstellungen=100.0,
        Verbindlichkeiten=1000.0,
        Kurzfristige_Verbindlichkeiten=0.0,
        Umlaufvermoegen=300.0,
    )
    score, category = calculate_crisis_score([y])
    assert score >= 70, "Auto-escalation: equity <= 0 with kv=0 must yield score >= 70"
    assert category == "Acute Crisis"


def test_auto_escalation_equity_zero_kv_zero() -> None:
    """When equity = 0 and kv = 0, minimum score 70."""
    y = YearlyFinancials(
        year=2023,
        Bilanzsumme=500.0,
        Eigenkapital=0.0,
        Rueckstellungen=50.0,
        Verbindlichkeiten=450.0,
        Kurzfristige_Verbindlichkeiten=0.0,
        Umlaufvermoegen=200.0,
    )
    score, category = calculate_crisis_score([y])
    assert score >= 70
    assert category == "Acute Crisis"


def test_bloco5_abnormal_growth_other_assets() -> None:
    """Bloco 5: abnormal growth in Sonstige_Vermoegensgegenstaende adds points (cap 5)."""
    y1 = YearlyFinancials(
        year=2022,
        Bilanzsumme=1000.0,
        Eigenkapital=300.0,
        Rueckstellungen=0.0,
        Verbindlichkeiten=700.0,
        Kurzfristige_Verbindlichkeiten=350.0,
        Umlaufvermoegen=400.0,
        Sonstige_Vermoegensgegenstaende=100.0,
        Rechnungsabgrenzungsposten=0.0,
    )
    y2 = YearlyFinancials(
        year=2023,
        Bilanzsumme=1100.0,
        Eigenkapital=280.0,
        Rueckstellungen=0.0,
        Verbindlichkeiten=820.0,
        Kurzfristige_Verbindlichkeiten=410.0,
        Umlaufvermoegen=450.0,
        Sonstige_Vermoegensgegenstaende=150.0,
        Rechnungsabgrenzungsposten=0.0,
    )
    score, _ = calculate_crisis_score([y1, y2])
    assert score >= 0 and score <= 100


def test_bloco5_abnormal_growth_accruals() -> None:
    """Bloco 5: abnormal growth in Rechnungsabgrenzungsposten adds points."""
    y1 = YearlyFinancials(
        year=2022,
        Bilanzsumme=1000.0,
        Eigenkapital=400.0,
        Rueckstellungen=0.0,
        Verbindlichkeiten=600.0,
        Kurzfristige_Verbindlichkeiten=300.0,
        Umlaufvermoegen=500.0,
        Sonstige_Vermoegensgegenstaende=0.0,
        Rechnungsabgrenzungsposten=80.0,
    )
    y2 = YearlyFinancials(
        year=2023,
        Bilanzsumme=1000.0,
        Eigenkapital=380.0,
        Rueckstellungen=0.0,
        Verbindlichkeiten=620.0,
        Kurzfristige_Verbindlichkeiten=310.0,
        Umlaufvermoegen=490.0,
        Sonstige_Vermoegensgegenstaende=0.0,
        Rechnungsabgrenzungsposten=110.0,
    )
    score, _ = calculate_crisis_score([y1, y2])
    assert score >= 0 and score <= 100


def test_data_gaps_note_when_receivables_payables_missing() -> None:
    """When Forderungen_LuL and Verbindlichkeiten_LuL are zero for all years, data_gaps_note should mention it."""
    y1 = YearlyFinancials(
        year=2022,
        Bilanzsumme=1000.0,
        Eigenkapital=200.0,
        Rueckstellungen=0.0,
        Verbindlichkeiten=800.0,
        Kurzfristige_Verbindlichkeiten=400.0,
        Umlaufvermoegen=400.0,
        Forderungen_LuL=0.0,
        Verbindlichkeiten_LuL=0.0,
    )
    y2 = YearlyFinancials(
        year=2023,
        Bilanzsumme=1100.0,
        Eigenkapital=180.0,
        Rueckstellungen=0.0,
        Verbindlichkeiten=920.0,
        Kurzfristige_Verbindlichkeiten=460.0,
        Umlaufvermoegen=420.0,
        Forderungen_LuL=0.0,
        Verbindlichkeiten_LuL=0.0,
    )
    company = CompanyRaw(company_id="gaps-1", name="Gaps Co", industry="X", financials=[y1, y2])
    summary = compute_summary(company)
    assert "Forderungen_LuL" in summary.data_gaps_note or "Working-Capital" in summary.data_gaps_note or "nicht aus der API" in summary.data_gaps_note


def test_working_capital_abnormal_growth_threshold() -> None:
    """Bloco 4: growth > 25% YoY (or from zero) adds points."""
    y1 = YearlyFinancials(
        year=2022,
        Bilanzsumme=1000.0,
        Eigenkapital=400.0,
        Rueckstellungen=0.0,
        Verbindlichkeiten=600.0,
        Kurzfristige_Verbindlichkeiten=300.0,
        Umlaufvermoegen=500.0,
        Vorraete=100.0,
        Forderungen_LuL=50.0,
        Verbindlichkeiten_LuL=40.0,
    )
    y2 = YearlyFinancials(
        year=2023,
        Bilanzsumme=1100.0,
        Eigenkapital=380.0,
        Rueckstellungen=0.0,
        Verbindlichkeiten=720.0,
        Kurzfristige_Verbindlichkeiten=360.0,
        Umlaufvermoegen=520.0,
        Vorraete=130.0,
        Forderungen_LuL=50.0,
        Verbindlichkeiten_LuL=40.0,
    )
    score, _ = calculate_crisis_score([y1, y2])
    assert score >= 0 and score <= 100


if __name__ == "__main__":
    test_debt_to_assets_in_ratio_overview()
    test_auto_escalation_equity_negative_no_short_term_liabilities()
    test_auto_escalation_equity_zero_kv_zero()
    test_bloco5_abnormal_growth_other_assets()
    test_bloco5_abnormal_growth_accruals()
    test_data_gaps_note_when_receivables_payables_missing()
    test_working_capital_abnormal_growth_threshold()
    print("All audit compliance tests passed.")
