"""
Envio de relatório executivo por e-mail (SMTP Gmail).
Variáveis .env: SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD, EMAIL_FROM.
"""
from __future__ import annotations

import os
import smtplib
import socket
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Any, List, Optional
from urllib.parse import quote_plus, quote

# Mapeamento categoria EN → DE e cor de fundo (exigido em Alemão)
CATEGORY_DE = {
    "Acute Crisis": "Akute Krise",
    "At Risk": "Gefährdet",
    "Strained": "Angespannt",
    "Stable": "Stabil",
}
CATEGORY_BG = {
    "Acute Crisis": "#dc3545",
    "Akute Krise": "#dc3545",
    "At Risk": "#fd7e14",
    "Gefährdet": "#fd7e14",
    "Strained": "#ffc107",
    "Angespannt": "#ffc107",
    "Stable": "#28a745",
    "Stabil": "#28a745",
}


def _category_de(category: str) -> str:
    return CATEGORY_DE.get(category, category)


def _category_bg(category: str) -> str:
    de = _category_de(category)
    return CATEGORY_BG.get(de, CATEGORY_BG.get(category, "#6c757d"))


def build_google_contact_search_url(company_name: str, city: str = "", address: str = "") -> str:
    """
    Gera URL de busca no Google para contatos da empresa.
    Query: {Nome_da_Empresa}+{Cidade}+{Endereco}+Kontakt (espaços → +, URL safe).
    """
    parts = [company_name, city, address, "Kontakt"]
    cleaned = [str(p).strip() for p in parts if p and str(p).strip()]
    if not cleaned:
        return "https://www.google.com/search?q=Kontakt"
    query = " ".join(cleaned)
    encoded = quote_plus(query).replace("%20", "+")
    return f"https://www.google.com/search?q={encoded}"


def build_outreach_mailto_link(
    draft_body: str,
    company_name: str,
    recipient_email: Optional[str] = None,
) -> str:
    """
    Converte o rascunho de outreach em link mailto:.
    Assunto: "Vertrauliche Anfrage: Strategischer Austausch – [Nome da Empresa]".
    Usa urllib.parse.quote com encoding UTF-8 para subject e body (URL-safe; suporta Umlauts ä, ö, ü).
    """
    subject = f"Vertrauliche Anfrage: Strategischer Austausch – {company_name}"
    encoded_subject = quote(subject, safe="", encoding="utf-8")
    body_normalized = (draft_body or "").replace("\r\n", "\n").replace("\n", "\r\n")
    encoded_body = quote(body_normalized, safe="", encoding="utf-8")
    addr = (recipient_email or "").strip() or ""
    if addr:
        return f"mailto:{quote(addr, safe='', encoding='utf-8')}?subject={encoded_subject}&body={encoded_body}"
    return f"mailto:?subject={encoded_subject}&body={encoded_body}"


def _format_net_income_eur(value: Any) -> str:
    """Formata Net Income em EUR (separador de milhares) ou 'Nicht ausgewiesen'."""
    if value is None:
        return "Nicht ausgewiesen"
    try:
        v = float(value)
    except (TypeError, ValueError):
        return "Nicht ausgewiesen"
    s = f"{v:,.2f}"
    sign = "-" if s.startswith("-") else ""
    if sign:
        s = s[1:]
    whole, _, dec = s.partition(".")
    whole_eur = whole.replace(",", ".")
    return f"€ {sign}{whole_eur},{dec}"


def _build_html(results: List[Any]) -> str:
    """Gera HTML executivo: tabela de resumo + blocos detalhados por empresa (tudo em Alemão)."""
    rows = []
    for r in results:
        cat_de = _category_de(getattr(r, "category", ""))
        bg = _category_bg(getattr(r, "category", ""))
        name = getattr(r, "company_name", "") or "—"
        cid = getattr(r, "company_id", "") or "—"
        score = getattr(r, "score", 0)
        jahres_str = "GEHEIM / GESCHÜTZT" if getattr(r, "is_profit_hidden", False) else _format_net_income_eur(getattr(r, "last_year_net_income_eur", None))
        rows.append(
            f'<tr><td>{_escape(name)}</td><td>{_escape(cid)}</td>'
            f'<td style="background:{bg};color:#fff;font-weight:bold;">{score}</td>'
            f'<td style="background:{bg};color:#fff;">{_escape(cat_de)}</td>'
            f'<td>{_escape(jahres_str)}</td></tr>'
        )
    table_rows = "\n".join(rows)

    blocks = []
    for r in results:
        name = getattr(r, "company_name", "") or "—"
        kurzfazit = getattr(r, "executive_summary", "") or "—"
        signals = getattr(r, "top_warning_signals", []) or []
        signals_li = "".join(f"<li>{_escape(s)}</li>" for s in signals)
        is_hidden = getattr(r, "is_profit_hidden", False)
        jahresergebnis = "GEHEIM / GESCHÜTZT" if is_hidden else _format_net_income_eur(getattr(r, "last_year_net_income_eur", None))
        analyst_note = ""
        if is_hidden:
            analyst_note = """
                <div class="analyst-note">
                    <p><strong>💡 Analysten-Hinweis:</strong> Ertragsdaten (GuV) nicht im Kurzbilanz enthalten. Aufgrund des Krisen-Scores empfehlen wir die manuelle Recherche im amtlichen Unternehmensregister.</p>
                    <p><a href="https://www.unternehmensregister.de/de" target="_blank" rel="noopener noreferrer" class="register-link">https://www.unternehmensregister.de/de</a></p>
                </div>"""
        # Kontakt & Management
        address_fmt = (getattr(r, "address_formatted", None) or "").strip()
        mgmt_names = getattr(r, "management_names", None) or []
        email_val = getattr(r, "email", None)
        if email_val and isinstance(email_val, str):
            email_val = email_val.strip() or None
        website_val = getattr(r, "website", None)
        if website_val and isinstance(website_val, str):
            website_val = website_val.strip() or None
        linkedin_val = getattr(r, "linkedin_url", None)
        if linkedin_val and isinstance(linkedin_val, str):
            linkedin_val = linkedin_val.strip() or None
        show_smart_link = not email_val and not website_val
        smart_url = build_google_contact_search_url(
            getattr(r, "company_name", "") or "",
            "",
            address_fmt,
        ) if show_smart_link else ""
        mgmt_lines = "".join(
            f'<li>👤 Geschäftsführer: {_escape(n)}</li>' for n in mgmt_names if n
        )
        kontakt_lines = []
        if mgmt_lines:
            kontakt_lines.append(f"<p><strong>Geschäftsführung:</strong></p><ul class=\"kontakt-list\">{mgmt_lines}</ul>")
        if address_fmt:
            kontakt_lines.append(f"<p><strong>Adresse:</strong> {_escape(address_fmt)}</p>")
        if email_val:
            kontakt_lines.append(f'<p><strong>E-Mail:</strong> <a href="mailto:{_escape(email_val)}" class="kontakt-link">{_escape(email_val)}</a></p>')
        if website_val:
            kontakt_lines.append(f'<p><strong>Website:</strong> <a href="{_escape(website_val)}" target="_blank" rel="noopener noreferrer" class="kontakt-link">{_escape(website_val)}</a></p>')
        if linkedin_val:
            kontakt_lines.append(f'<p><strong>LinkedIn:</strong> <a href="{_escape(linkedin_val)}" target="_blank" rel="noopener noreferrer" class="kontakt-link">{_escape(linkedin_val)}</a></p>')
        if show_smart_link and smart_url:
            kontakt_lines.append(
                f'<p class="smart-link-wrap"><a href="{_escape(smart_url)}" target="_blank" rel="noopener noreferrer" class="smart-link">🔍 Kontakte bei Google recherchieren</a></p>'
            )
        kontakt_block = "\n".join(kontakt_lines) if kontakt_lines else "<p>—</p>"
        outreach_draft = getattr(r, "outreach_draft", None)
        outreach_mailto = ""
        if outreach_draft and isinstance(outreach_draft, str) and outreach_draft.strip():
            outreach_mailto = build_outreach_mailto_link(
                outreach_draft.strip(),
                getattr(r, "company_name", "") or "",
                email_val,
            )
        outreach_button = ""
        if outreach_mailto:
            outreach_button = (
                f'<p class="outreach-wrap"><a href="{_escape(outreach_mailto)}" class="outreach-button">📧 Outreach-Entwurf öffnen</a></p>'
            )
        blocks.append(
            f"""
            <div class="block">
                <h3>{_escape(name)}</h3>
                <p class="highlight"><strong>Jahresergebnis (letztes Jahr):</strong> {_escape(jahresergebnis)}</p>
                {analyst_note}
                <p><strong>Zusammenfassung:</strong> {_escape(kurzfazit)}</p>
                <p><strong>Top-Warnsignale:</strong></p>
                <ul>{signals_li or "<li>—</li>"}</ul>
                <div class="kontakt-section">
                    <p class="kontakt-title"><strong>📍 Kontakt &amp; Management</strong></p>
                    {kontakt_block}
                    {outreach_button}
                </div>
            </div>
            """
        )
    detail_blocks = "\n".join(blocks)

    html = f"""
<!DOCTYPE html>
<html lang="de">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Krisenerkennung Report</title>
    <style>
        body {{ font-family: 'Segoe UI', system-ui, sans-serif; margin: 0; padding: 24px; background: #f5f5f5; color: #1a1a1a; }}
        .container {{ max-width: 900px; margin: 0 auto; background: #fff; border-radius: 8px; box-shadow: 0 2px 8px rgba(0,0,0,.08); overflow: hidden; }}
        .header {{ background: linear-gradient(135deg, #1e3a5f 0%, #2d5a87 100%); color: #fff; padding: 24px 32px; }}
        .header h1 {{ margin: 0; font-size: 1.5rem; font-weight: 600; }}
        .header p {{ margin: 8px 0 0; opacity: .9; font-size: .95rem; }}
        .content {{ padding: 32px; }}
        h2 {{ margin: 0 0 20px; font-size: 1.15rem; color: #1e3a5f; border-bottom: 2px solid #e0e0e0; padding-bottom: 8px; }}
        table {{ width: 100%; border-collapse: collapse; font-size: .9rem; table-layout: fixed; }}
        .table-wrapper {{ width: 100%; overflow-x: auto; -webkit-overflow-scrolling: touch; display: block; margin-bottom: 32px; }}
        th {{ text-align: left; padding: 12px 14px; background: #1e3a5f; color: #fff; font-weight: 600; word-break: break-word; overflow-wrap: break-word; white-space: normal; }}
        td {{ padding: 12px 14px; border-bottom: 1px solid #eee; word-break: break-word; overflow-wrap: break-word; white-space: normal; }}
        @media screen and (max-width: 600px) {{
            th, td {{ padding: 8px 10px; }}
            th {{ font-size: 12px; }}
            .table-wrapper table {{ font-size: .85rem; }}
        }}
        tr:nth-child(even) {{ background: #fafafa; }}
        .block {{ margin-bottom: 28px; padding: 20px; background: #fafafa; border-radius: 6px; border-left: 4px solid #2d5a87; }}
        .block h3 {{ margin: 0 0 12px; font-size: 1.05rem; color: #1e3a5f; }}
        .block p {{ margin: 0 0 8px; line-height: 1.5; }}
        .block ul {{ margin: 8px 0 0; padding-left: 20px; }}
        .block li {{ margin: 4px 0; }}
        .block .highlight {{ background: #e8f4fc; padding: 8px 10px; border-radius: 4px; margin: 0 0 8px; }}
        .analyst-note {{ background: #fff8e6; border-left: 4px solid #e6a800; padding: 12px 14px; margin: 12px 0; border-radius: 4px; }}
        .analyst-note p {{ margin: 0 0 8px; line-height: 1.5; }}
        .analyst-note p:last-child {{ margin-bottom: 0; }}
        .register-link {{ color: #1e3a5f; font-weight: bold; text-decoration: underline; }}
        .register-link:hover {{ text-decoration: none; }}
        .kontakt-section {{ margin-top: 16px; padding-top: 12px; border-top: 1px solid #e0e0e0; }}
        .kontakt-title {{ margin: 0 0 8px; color: #1e3a5f; font-size: .95rem; }}
        .kontakt-list {{ margin: 4px 0 0; padding-left: 20px; }}
        .kontakt-link {{ color: #2d5a87; text-decoration: underline; }}
        .kontakt-link:hover {{ text-decoration: none; }}
        .smart-link-wrap {{ margin: 10px 0 0; }}
        .smart-link {{ display: inline-block; background: #2d5a87; color: #fff; padding: 8px 14px; border-radius: 6px; text-decoration: none; font-weight: 600; }}
        .smart-link:hover {{ background: #1e3a5f; color: #fff; }}
        .outreach-wrap {{ margin: 14px 0 0; }}
        .outreach-button {{ display: inline-block; background: #28a745; color: #fff; padding: 10px 16px; border-radius: 6px; text-decoration: none; font-weight: 600; }}
        .outreach-button:hover {{ background: #218838; color: #fff; }}
        .footer {{ padding: 16px 32px; background: #f0f0f0; font-size: .8rem; color: #666; }}
    </style>
</head>
<body>
    <div class="container">
        <div class="header">
            <h1>M&A Alert: Distressed Assets — Krisenerkennung Report</h1>
            <p>Zusammenfassung und Top-Warnsignale nach Unternehmensanalyse (Bilanz).</p>
        </div>
        <div class="content">
            <h2>Übersicht</h2>
            <div class="table-wrapper" style="width: 100%; overflow-x: auto; -webkit-overflow-scrolling: touch; display: block;">
            <table width="100%" style="width: 100%; table-layout: fixed; border-collapse: collapse;">
                <thead><tr><th>Unternehmen</th><th>ID</th><th>Krisen-Score</th><th>Kategorie</th><th>Jahresergebnis</th></tr></thead>
                <tbody>
                {table_rows}
                </tbody>
            </table>
            </div>
            <h2>Detailblöcke</h2>
            {detail_blocks}
        </div>
        <div class="footer">
            Automatisch generiert durch Deal Catcher AI Agent. Vertraulich.
        </div>
    </div>
</body>
</html>
"""
    return html.strip()


def _escape(s: str) -> str:
    if not s:
        return ""
    return (
        str(s)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def send_executive_report(results: list, recipient_email: str) -> None:
    """
    Envia relatório executivo em HTML por SMTP (Gmail).
    Usa SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD, EMAIL_FROM do ambiente.
    """
    host = os.getenv("SMTP_HOST", "smtp.gmail.com").strip()
    port = int(os.getenv("SMTP_PORT", "587").strip() or "587")
    user = (os.getenv("SMTP_USER") or "").strip()
    password = (os.getenv("SMTP_PASSWORD") or "").strip()
    from_addr = (os.getenv("EMAIL_FROM") or user or "").strip()
    to_addr = (recipient_email or "").strip()

    if not user or not password:
        raise ValueError("SMTP_USER e SMTP_PASSWORD devem estar definidos no .env")
    if not to_addr:
        raise ValueError("recipient_email não pode ser vazio")

    subject = "M&A Alert: Distressed Assets – Krisenerkennung Report"
    html_body = _build_html(results)

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = from_addr
    msg["To"] = to_addr
    msg.attach(MIMEText(html_body, "html", "utf-8"))

    ipv4 = socket.getaddrinfo(host, port, socket.AF_INET)[0][4][0]
    with smtplib.SMTP(ipv4, port) as server:
        server.starttls()
        server.login(user, password)
        server.sendmail(from_addr, [to_addr], msg.as_string())
