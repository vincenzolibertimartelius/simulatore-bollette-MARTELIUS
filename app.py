import streamlit as st
import os
import io
import time
import hashlib
import json
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pypdf import PdfReader, PdfWriter
from datetime import datetime
from google import genai
from google.genai import types
from pydantic import BaseModel
from fpdf import FPDF

def leggi_segreto(chiave, default=""):
    try:
        return st.secrets.get(chiave, os.environ.get(chiave, default))
    except Exception:
        return os.environ.get(chiave, default)

def leggi_utenti():
    try:
        return leggi_utenti()
    except Exception:
        return {}

def leggi_profilo_utente(username_key):
    try:
        raw_prof = st.secrets.get("profili", {})
        profili = {str(k).strip().lower(): str(v) for k, v in dict(raw_prof).items()}
        chiave = str(username_key).strip().lower()
        riga = profili.get(chiave, "")
        if not riga:
            return ("", "", "")
        parti = [x.strip() for x in riga.split("|")]
        nome = parti[0] if len(parti) > 0 else ""
        tel = parti[1] if len(parti) > 1 else ""
        mail = parti[2] if len(parti) > 2 else ""
        return (nome, tel, mail)
    except Exception:
        return ("", "", "")

st.set_page_config(page_title="Simulatore Bollette AI - Martelius", page_icon="⚡", layout="wide")

class DatiBolletta(BaseModel):
    intestatario: str
    cf_piva: str
    pod_pdr: str
    nome_offerta_attuale: str
    codice_offerta_attuale: str
    scadenza_offerta_attuale: str
    tipologia: str
    uso: str
    regione: str
    indirizzo_fornitura: str
    periodo_riferimento: str
    mesi_fatturati: float
    potenza_kw: float
    consumo_totale: float
    consumo_f1: float
    consumo_f2: float
    consumo_f3: float
    consumo_annuo_stimato: float
    spesa_materia_attuale: float
    spesa_quota_fissa_vendita_attuale: float
    spesa_trasporto_attuale: float
    spesa_oneri_attuale: float
    spesa_quota_potenza_attuale: float
    spesa_accise_attuale: float
    spesa_iva_attuale: float
    canone_rai_attuale: float
    indice_pun_psv_periodo: float
    tipo_tariffa_attuale: str
    prezzo_unitario_attuale: float
    commercializzazione_annua_attuale: float
    dispacciamento_attuale: float
    totale_bolletta_attuale: float

class DatiCTE(BaseModel):
    nome_offerta: str
    codice_offerta: str
    tipo_prezzo: str
    prezzo_f0_o_smc: float
    prezzo_f1: float
    prezzo_f2: float
    prezzo_f3: float
    quota_fissa_annua: float
    perdite_rete_incluse: bool
    durata_condizioni: str
    penali_recesso: str
    obblighi_vincoli: str
    bonus_note: str
    formula_prezzo: str

AMBITI_GAS = {
    "Lombardia (Addizionale Regionale abolita = 0)": {"addizionale_reg": 0.0000, "scaglioni": (0.044, 0.175, 0.170, 0.150)},
    "Nord Occidentale (Piemonte, Valle d'Aosta, Liguria)": {"addizionale_reg": 0.0258, "scaglioni": (0.044, 0.175, 0.170, 0.150)},
    "Nord Orientale (Veneto, Trentino-AA, Friuli-VG, Emilia-Romagna)": {"addizionale_reg": 0.0258, "scaglioni": (0.044, 0.175, 0.170, 0.150)},
    "Centrale (Toscana, Umbria, Marche)": {"addizionale_reg": 0.0310, "scaglioni": (0.038, 0.135, 0.120, 0.100)},
    "Centro-Sud Orientale (Abruzzo, Molise, Puglia, Basilicata)": {"addizionale_reg": 0.0258, "scaglioni": (0.038, 0.135, 0.120, 0.100)},
    "Centro-Sud Occidentale (Lazio, Campania)": {"addizionale_reg": 0.0310, "scaglioni": (0.038, 0.135, 0.120, 0.100)},
    "Meridionale (Calabria, Sicilia, Sardegna)": {"addizionale_reg": 0.0258, "scaglioni": (0.038, 0.135, 0.120, 0.100)},
}

def calcola_accisa_gas(smc, mesi_fatt, ambito_nome, is_domestico):
    if smc <= 0:
        return 0.0
    dati_amb = AMBITI_GAS[ambito_nome]
    add_reg = dati_amb["addizionale_reg"]
    if not is_domestico:
        return smc * (0.0125 + add_reg)
    # Scaglioni annui riproporzionati ai mesi fatturati: 0-120, 121-480, 481-1560, >1560
    f = max(mesi_fatt, 1.0) / 12.0
    s1, s2, s3 = 120.0 * f, 480.0 * f, 1560.0 * f
    a1, a2, a3, a4 = dati_amb["scaglioni"]
    acc = 0.0
    q1 = min(smc, s1)
    acc += q1 * a1
    if smc > s1:
        q2 = min(smc - s1, s2 - s1)
        acc += q2 * a2
    if smc > s2:
        q3 = min(smc - s2, s3 - s2)
        acc += q3 * a3
    if smc > s3:
        q4 = smc - s3
        acc += q4 * a4
    return acc + (smc * add_reg)

def registra_su_google_sheets(dati_log):
    webhook_url = leggi_segreto("GOOGLE_SHEET_WEBHOOK", "")
    if not webhook_url:
        return
    chiave_univoca = hashlib.md5(json.dumps(dati_log, sort_keys=True).encode("utf-8")).hexdigest()
    if st.session_state.get("ultimo_log_inviato") == chiave_univoca:
        return
    try:
        req = urllib.request.Request(
            webhook_url,
            data=json.dumps(dati_log).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST"
        )
        urllib.request.urlopen(req, timeout=4)
        st.session_state["ultimo_log_inviato"] = chiave_univoca
    except Exception:
        pass

def crea_pdf_report(dati, logo_path=None):
    def pulisci(txt):
        return str(txt).replace("€", "EUR").replace("’", "'").replace("“", '"').replace("”", '"').encode("latin-1", "replace").decode("latin-1")

    pdf = FPDF()
    pdf.set_margins(10, 8, 10)
    pdf.add_page()
    pdf.set_auto_page_break(auto=False)

    y_start = 8
    contatti_parts = [pulisci(x) for x in [dati.get("azienda"), dati.get("consulente_nome"), dati.get("consulente_tel"), dati.get("consulente_email")] if x]
    riga_consulente = "  |  ".join(contatti_parts)

    if logo_path and os.path.exists(logo_path):
        pdf.image(logo_path, x=10, y=y_start, w=34)
        pdf.set_xy(48, y_start)
        pdf.set_font("Helvetica", "B", 13.5)
        pdf.set_text_color(20, 60, 120)
        pdf.cell(152, 6, "SIMULAZIONE COMPARATIVA FORNITURA", ln=True, align="L")
        pdf.set_x(48)
        pdf.set_font("Helvetica", "", 8.5)
        pdf.set_text_color(90, 90, 90)
        pdf.cell(152, 4.5, f"Data: {datetime.now().strftime('%d/%m/%Y')}  |  Utenza: {dati['tipologia'].upper()}", ln=True, align="L")
        if riga_consulente:
            pdf.set_x(48)
            pdf.set_font("Helvetica", "B", 8)
            pdf.set_text_color(40, 40, 40)
            pdf.multi_cell(152, 4, riga_consulente, align="L")
        pdf.set_y(max(pdf.get_y() + 2, 24))
    else:
        pdf.set_font("Helvetica", "B", 15)
        pdf.set_text_color(20, 60, 120)
        pdf.cell(0, 7, "SIMULAZIONE COMPARATIVA FORNITURA", ln=True, align="C")
        pdf.set_font("Helvetica", "", 8.5)
        pdf.set_text_color(90, 90, 90)
        pdf.cell(0, 4.5, f"Data: {datetime.now().strftime('%d/%m/%Y')}  |  Utenza: {dati['tipologia'].upper()}", ln=True, align="C")
        if riga_consulente:
            pdf.set_font("Helvetica", "B", 8)
            pdf.set_text_color(40, 40, 40)
            pdf.cell(0, 4.5, riga_consulente, ln=True, align="C")
        pdf.ln(2)

    pdf.set_draw_color(200, 210, 225)
    pdf.line(10, pdf.get_y(), 200, pdf.get_y())
    pdf.ln(2.5)

    pdf.set_font("Helvetica", "B", 10.5)
    pdf.set_text_color(0, 0, 0)
    pdf.cell(0, 5.5, "1. Riepilogo Fornitura Analizzata", ln=True)
    pdf.set_font("Helvetica", "", 8.8)

    riga1 = []
    if dati.get("cliente"):
        riga1.append(f"Cliente: {dati['cliente']}")
    if dati.get("cf_piva"):
        riga1.append(f"CF / P.IVA: {dati['cf_piva']}")
    if riga1:
        pdf.cell(0, 4.6, pulisci("  |  ".join(riga1)), ln=True)

    if dati.get("indirizzo"):
        pdf.cell(0, 4.6, pulisci(f"Indirizzo di fornitura: {dati['indirizzo']}"), ln=True)

    tel_txt = pulisci(dati.get("cliente_tel", "")).strip() or "____________________"
    mail_txt = pulisci(dati.get("cliente_email", "")).strip() or "______________________________"
    pdf.set_x(10)
    pdf.cell(0, 4.6, f"Recapiti cliente: Tel: {tel_txt}  |  Email: {mail_txt}", ln=True)
    pdf.set_x(10)

    iban_val = pulisci(dati.get("cliente_iban", "")).strip()
    pdf.cell(0, 4.6, f"IBAN (Addebito SDD): {iban_val if iban_val else '____________________________________________________'}", ln=True)

    unita = "kWh" if dati["tipologia"] == "Luce" else "Smc"
    pod_lbl = "POD" if dati["tipologia"] == "Luce" else "PDR"
    pod_val = pulisci(dati.get("pod_pdr", "")).strip() or "Non rilevato"
    pdf.cell(0, 4.6, pulisci(f"{pod_lbl}: {pod_val}  |  Periodo: {dati['periodo']} ({dati['mesi']} mesi)  |  Consumo: {dati['consumo']:.0f} {unita}"), ln=True)

    off_att_parts = []
    if dati.get("nome_offerta_attuale"):
        off_att_parts.append(dati["nome_offerta_attuale"])
    if dati.get("codice_offerta_attuale"):
        off_att_parts.append(f"Cod: {dati['codice_offerta_attuale']}")
    if dati.get("scadenza_offerta_attuale"):
        off_att_parts.append(f"Scad. CE: {dati['scadenza_offerta_attuale']}")
    if off_att_parts:
        pdf.cell(0, 4.6, pulisci("Offerta attuale: " + "  |  ".join(off_att_parts)), ln=True)

    cod_cte_txt = f"  |  Cod. Offerta: {dati['codice_offerta_cte']}" if dati.get("codice_offerta_cte") else ""
    pdf.cell(0, 4.6, pulisci(f"Offerta proposta: {dati['offerta']} ({dati['tipo_prezzo']}){cod_cte_txt}"), ln=True)
    pdf.ln(2)

    pdf.set_font("Helvetica", "B", 10.5)
    pdf.cell(0, 5.5, "2. Sintesi Risparmio Stimato", ln=True)
    pdf.set_fill_color(225, 245, 230)
    pdf.set_font("Helvetica", "B", 9.5)
    pdf.cell(63, 8.5, f"Periodo: {dati['diff_periodo']:+.2f} EUR", border=1, fill=True, align="C")
    pdf.cell(63, 8.5, f"Mensile: {dati['risparmio_mensile']:+.2f} EUR/mese", border=1, fill=True, align="C")
    pdf.cell(64, 8.5, f"Annuale: {dati['risparmio_annuo']:+.2f} EUR/anno", border=1, fill=True, align="C", ln=True)
    pdf.ln(2.5)

    pdf.set_font("Helvetica", "B", 10.5)
    pdf.cell(0, 5.5, "3. Comparazione Dettagliata Voce per Voce", ln=True)
    pdf.set_fill_color(235, 242, 250)
    pdf.set_font("Helvetica", "B", 8.8)
    pdf.cell(94, 6, "Voce di Spesa", border=1, fill=True)
    pdf.cell(32, 6, "Attuale", border=1, fill=True, align="R")
    pdf.cell(32, 6, "Simulata", border=1, fill=True, align="R")
    pdf.cell(32, 6, "Differenza", border=1, fill=True, align="R", ln=True)

    pdf.set_font("Helvetica", "", 8.8)
    for voce in dati["tabella_voci"]:
        pdf.cell(94, 5.2, pulisci(voce["Voce"]), border="B")
        pdf.cell(32, 5.2, f"{voce['Attuale']:.2f} EUR", border="B", align="R")
        pdf.cell(32, 5.2, f"{voce['Simulata']:.2f} EUR", border="B", align="R")
        pdf.cell(32, 5.2, f"{voce['Differenza']:+.2f} EUR", border="B", align="R", ln=True)

    pdf.set_font("Helvetica", "B", 9)
    pdf.set_fill_color(245, 247, 250)
    pdf.cell(94, 6.5, "TOTALE BOLLETTA (IVA inclusa)", border="T", fill=True)
    pdf.cell(32, 6.5, f"{dati['tot_attuale']:.2f} EUR", border="T", fill=True, align="R")
    pdf.cell(32, 6.5, f"{dati['tot_simulato']:.2f} EUR", border="T", fill=True, align="R")
    pdf.cell(32, 6.5, f"{dati['diff_periodo']:+.2f} EUR", border="T", fill=True, align="R", ln=True)

    pdf.ln(2.5)
    pdf.set_x(10)
    pdf.set_font("Helvetica", "B", 10)
    pdf.set_text_color(0, 0, 0)
    pdf.cell(190, 5, "4. Condizioni Contrattuali dell'Offerta Proposta", ln=True)
    pdf.set_fill_color(248, 249, 252)
    pdf.set_font("Helvetica", "", 7.2)
    for etichetta, chiave in [
        ("Struttura costi e formula CTE", "formula_prezzo"),
        ("Durata condizioni economiche", "durata_condizioni"),
        ("Penali / Corrispettivi di recesso", "penali_recesso"),
        ("Obblighi e modalita richieste", "obblighi_vincoli"),
        ("Sconti / Bonus previsti", "bonus_note"),
    ]:
        val = pulisci(dati.get(chiave, ""))
        if val and val.lower() != "nessuno":
            pdf.set_x(10)
            pdf.multi_cell(190, 3.6, f"{etichetta}: {val}", border=1, fill=True)

    pdf.ln(2.5)
    pdf.set_x(10)
    pdf.set_font("Helvetica", "B", 9.5)
    pdf.set_text_color(20, 60, 120)
    pdf.cell(190, 5, "5. Accettazione Preventivo & Trattamento Dati Personali (GDPR)", ln=True)

    pdf.set_x(10)
    pdf.set_font("Helvetica", "", 6.4)
    pdf.set_text_color(55, 55, 55)
    az_nome = pulisci(dati.get("azienda") or "Martelius")
    testo_gdpr = (
        f"INFORMATIVA PRIVACY (Art. 13 Reg. UE 2016/679 - GDPR): I dati personali, di contatto e bancari (IBAN) sopra riportati sono trattati da {az_nome}, "
        "in qualita di Titolare del trattamento, esclusivamente per l'elaborazione della presente simulazione comparativa, la consulenza energetica "
        "e l'eventuale predisposizione della proposta contrattuale di fornitura e mandato di addebito diretto SDD. I dati non saranno diffusi a terzi "
        "non autorizzati e saranno conservati per il tempo strettamente necessario alle finalita indicate. L'interessato puo esercitare in ogni momento "
        "i diritti di accesso, rettifica, cancellazione e opposizione (artt. 15-22 GDPR) contattando il Titolare del trattamento."
    )
    pdf.multi_cell(190, 3.1, testo_gdpr, border=1)

    pdf.ln(1.5)
    pdf.set_x(10)
    pdf.set_font("Helvetica", "B", 7)
    pdf.set_text_color(0, 0, 0)
    pdf.multi_cell(
        190, 3.4,
        "ACCETTAZIONE: Il/La sottoscritto/a dichiara di aver ricevuto e preso visione della presente simulazione e delle condizioni economiche "
        "dell'offerta indicata, di aver letto l'informativa privacy GDPR e di accettare il preventivo."
    )

    pdf.ln(2.5)
    pdf.set_font("Helvetica", "", 8)
    y_firme = pdf.get_y()
    pdf.set_xy(10, y_firme)
    pdf.cell(90, 4.5, f"Luogo e Data: _____________________, {datetime.now().strftime('%d/%m/%Y')}", ln=False)
    pdf.set_xy(105, y_firme)
    pdf.cell(95, 4.5, "Firma del Cliente per accettazione e consenso GDPR:", ln=True)

    pdf.ln(6)
    y_linee = pdf.get_y()
    pdf.set_xy(10, y_linee)
    pdf.cell(90, 4, "Firma Consulente: __________________________", ln=False)
    pdf.set_xy(105, y_linee)
    pdf.cell(95, 4, "___________________________________________", ln=True)

    pdf.ln(2)
    pdf.set_font("Helvetica", "I", 6.5)
    pdf.set_text_color(110, 110, 110)
    pdf.cell(190, 3.5, "Nota tecnica: Simulazione elaborata sulla base dei consumi storici fatturati, delle condizioni economiche dell'offerta selezionata e dei corrispettivi ARERA.", ln=True)
    return bytes(pdf.output())

@st.cache_data(ttl=3600)
def ottieni_modelli_disponibili(chiave):
    if not chiave or not str(chiave).startswith("AIza"):
        return ["gemini-3.8-flash"]
    try:
        c = genai.Client(api_key=chiave)
        lista = [m.name.replace("models/", "") for m in c.models.list() if "gemini" in m.name and "flash" in m.name]
        return lista if lista else ["gemini-3.8-flash"]
    except Exception:
        return ["gemini-3.8-flash"]

admin_pwd = leggi_segreto("ADMIN_PASSWORD", "")
utenti_dict = leggi_utenti()
user_pwd_legacy = leggi_segreto("USER_PASSWORD", "")

if admin_pwd or utenti_dict or user_pwd_legacy:
    if "ruolo" not in st.session_state:
        st.session_state["ruolo"] = None
        st.session_state["utente_loggato"] = ""
        st.session_state["username_key"] = ""
    if st.session_state["ruolo"] is None:
        st.title("🔒 Accesso Gestionale - Simulatore Bollette")
        col_l1, col_l2 = st.columns([1, 1])
        with col_l1:
            username_in = st.text_input("Nome Utente (scrivi 'admin' per Amministratore)", key="login_user")
            pwd_in = st.text_input("Password:", type="password", key="login_pwd")
            if st.button("Entra", type="primary", key="login_btn"):
                u_clean = username_in.strip().lower()
                if admin_pwd and pwd_in == admin_pwd and u_clean in ["", "admin", "amministratore"]:
                    st.session_state["ruolo"] = "admin"
                    st.session_state["utente_loggato"] = "Amministratore"
                    st.session_state["username_key"] = "admin"
                    st.rerun()
                elif u_clean in utenti_dict and pwd_in == utenti_dict[u_clean]:
                    st.session_state["ruolo"] = "consulente"
                    st.session_state["utente_loggato"] = username_in.strip().title()
                    st.session_state["username_key"] = u_clean
                    st.rerun()
                elif user_pwd_legacy and pwd_in == user_pwd_legacy:
                    st.session_state["ruolo"] = "consulente"
                    st.session_state["utente_loggato"] = username_in.strip().title()
                    st.session_state["username_key"] = u_clean or "Consulente"
                    st.rerun()
                else:
                    st.error("Nome utente o password non corretti.")
        st.stop()
else:
    st.session_state["ruolo"] = "admin"
    st.session_state["utente_loggato"] = "Amministratore"
    st.session_state["username_key"] = "admin"

is_admin = (st.session_state["ruolo"] == "admin")
utente_corrente = st.session_state.get("utente_loggato", "")

if is_admin:
    st.sidebar.success(f"👑 Admin: {utente_corrente}")
    st.sidebar.title("⚙️ Impostazioni Sistema")
    api_key = st.sidebar.text_input("Gemini API Key (AI Studio)", value=leggi_segreto("GEMINI_API_KEY", ""), type="password", key="sb_api")
    modelli_attivi = ottieni_modelli_disponibili(api_key)
    modello_scelto = st.sidebar.selectbox("Modello Gemini", modelli_attivi, key="sb_mod")

    st.sidebar.subheader("🏢 Brand & Logo Aziendale")
    intestazione_azienda = st.sidebar.text_input("Azienda / Brand su PDF", value=leggi_segreto("AZIENDA_NOME", "Martelius"), key="sb_az")
    logo_upload = st.sidebar.file_uploader("Carica Logo Aziendale (PNG/JPG)", type=["png", "jpg", "jpeg"], key="sb_logo")
    if logo_upload:
        with open("logo.png", "wb") as f:
            f.write(logo_upload.read())
        st.sidebar.success("Logo aggiornato!")

    st.sidebar.subheader("📂 Gestione Archivio CTE")
    root_cte_admin = next((d for d in os.listdir(".") if os.path.isdir(d) and d.lower() == "cte"), "CTE")
    cat_gest = st.sidebar.selectbox("Cartella da gestire:", ["CTE ENERGIA DOM", "CTE GAS DOM", "CTE ENERGIA AU", "CTE GAS AU"], key="sb_cat")
    path_gest = os.path.join(root_cte_admin, cat_gest)
    os.makedirs(path_gest, exist_ok=True)
    nuove_cte = st.sidebar.file_uploader("Aggiungi nuovi PDF CTE", type=["pdf"], accept_multiple_files=True, key="sb_up_cte")
    if nuove_cte:
        for file_c in nuove_cte:
            with open(os.path.join(path_gest, file_c.name), "wb") as f:
                f.write(file_c.read())
        st.sidebar.success(f"Caricate {len(nuove_cte)} CTE!")
        st.rerun()

    esistenti = sorted([f for f in os.listdir(path_gest) if f.lower().endswith(".pdf")])
    if esistenti:
        da_eliminare = st.sidebar.selectbox("Rimuovi CTE obsoleta:", ["-- Seleziona --"] + esistenti, key="sb_del_cte")
        if da_eliminare != "-- Seleziona --" and st.sidebar.button("🗑️ Elimina CTE selezionata", key="sb_btn_del"):
            os.remove(os.path.join(path_gest, da_eliminare))
            st.rerun()
else:
    st.sidebar.info(f"👤 Consulente: {utente_corrente}")
    api_key = leggi_segreto("GEMINI_API_KEY", "")
    modello_scelto = ottieni_modelli_disponibili(api_key)[0]
    intestazione_azienda = leggi_segreto("AZIENDA_NOME", "Martelius")
    st.sidebar.markdown(f"**Azienda:** {intestazione_azienda}")

st.sidebar.subheader("📇 I tuoi Recapiti su PDF")
u_key_attiva = st.session_state.get("username_key") or ("admin" if is_admin else utente_corrente.lower())
prof_nome, prof_tel, prof_mail = leggi_profilo_utente(u_key_attiva)
default_nome_cons = prof_nome if prof_nome else ("" if is_admin else utente_corrente)
consulente_nome = st.sidebar.text_input("Nome e Cognome Consulente", value=default_nome_cons, placeholder="Es. Mario Rossi", key=f"sb_cnome_{u_key_attiva}")
consulente_tel = st.sidebar.text_input("Telefono / WhatsApp", value=prof_tel, placeholder="Es. +39 333 1234567", key=f"sb_ctel_{u_key_attiva}")
consulente_email = st.sidebar.text_input("Email", value=prof_mail, placeholder="Es. m.rossi@martelius.it", key=f"sb_cmail_{u_key_attiva}")

logo_attivo = next((f for f in os.listdir(".") if f.lower() in ["logo.png", "logo.jpg", "logo.jpeg"]), None)
if logo_attivo:
    st.sidebar.image(logo_attivo, width=130)

if admin_pwd or utenti_dict or user_pwd_legacy:
    if st.sidebar.button("🚪 Esci / Cambia Utente", key="sb_logout"):
        st.session_state["ruolo"] = None
        st.session_state["utente_loggato"] = ""
        st.session_state["username_key"] = ""
        st.rerun()

if is_admin:
    st.sidebar.subheader("📊 Parametri ARERA / Indici")
    with st.sidebar.expander("Parametri Luce (ARERA / PUN)", expanded=False):
        pun_f0 = st.number_input("PUN Monorario (€/kWh)", value=0.115, format="%.4f")
        dispacciamento = st.number_input("Dispacciamento PD (€/kWh)", value=0.012, format="%.4f")
        trasporto_var_luce = st.number_input("Trasporto quota energia (€/kWh)", value=0.011, format="%.4f")
        trasporto_pot_luce = st.number_input("Trasporto quota potenza (€/kW/mese)", value=1.85, format="%.2f")
        trasporto_fissa_luce = st.number_input("Trasporto quota fissa (€/mese)", value=1.80, format="%.2f")
        oneri_luce = st.number_input("Oneri di sistema ASOS+ARIM (€/kWh)", value=0.031, format="%.4f")

    with st.sidebar.expander("Parametri Gas (ARERA / PSV)", expanded=False):
        psv_mese = st.number_input("Indice PSV (€/Smc)", value=0.390, format="%.4f")
        trasporto_var_gas = st.number_input("Trasporto e distribuzione (€/Smc)", value=0.145, format="%.4f")
        trasporto_fissa_gas = st.number_input("Trasporto quota fissa (€/mese)", value=6.50, format="%.2f")
        oneri_gas = st.number_input("Oneri di sistema gas (€/Smc)", value=0.035, format="%.4f")
else:
    pun_f0, dispacciamento, trasporto_var_luce, trasporto_pot_luce, trasporto_fissa_luce, oneri_luce = 0.115, 0.012, 0.011, 1.85, 1.80, 0.031
    psv_mese, trasporto_var_gas, trasporto_fissa_gas, oneri_gas = 0.390, 0.145, 6.50, 0.035

@st.cache_resource
def get_gemini_client(chiave_api):
    return genai.Client(api_key=chiave_api)

def riduci_pdf_pagine(file_bytes, max_pagine=2):
    try:
        reader = PdfReader(io.BytesIO(file_bytes))
        if len(reader.pages) <= max_pagine:
            return file_bytes
        writer = PdfWriter()
        for page in reader.pages[:max_pagine]:
            writer.add_page(page)
        out = io.BytesIO()
        writer.write(out)
        return out.getvalue()
    except Exception:
        return file_bytes

def estrai_testo_pdf(file_bytes, max_pagine=2):
    reader = PdfReader(io.BytesIO(file_bytes))
    testo = []
    for i, page in enumerate(reader.pages[:max_pagine]):
        txt = page.extract_text() or ""
        if txt.strip():
            testo.append(f"--- PAGINA {i+1} ---\n{txt}")
    return "\n".join(testo)

def chiama_gemini_strutturato(file_bytes, prompt, schema_class, chiave_api, mod_preferito, usa_visione=False):
    client = get_gemini_client(chiave_api)
    pdf_ridotto = riduci_pdf_pagine(file_bytes, max_pagine=2)
    testo_pdf = estrai_testo_pdf(pdf_ridotto, max_pagine=2)
    # Usa visione diretta quando richiesta (bollette) o se il PDF e una scansione/foto
    if not usa_visione and len(testo_pdf.strip()) > 150:
        contenuto = [f"{prompt}\n\nTESTO DOCUMENTO:\n{testo_pdf}"]
    else:
        contenuto = [types.Part.from_bytes(data=pdf_ridotto, mime_type="application/pdf"), prompt]
    modelli = list(dict.fromkeys([mod_preferito, "gemini-3.5-flash-lite", "gemini-2.5-flash", "gemini-3.8-flash"]))
    ultimo_errore = None
    for modello in modelli:
        for tentativo in range(2):
            try:
                response = client.models.generate_content(
                    model=modello,
                    contents=contenuto,
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json",
                        response_schema=schema_class,
                        temperature=0,
                    ),
                )
                return response.parsed
            except Exception as e:
                ultimo_errore = e
                msg = str(e)
                if "503" in msg or "429" in msg or "UNAVAILABLE" in msg:
                    time.sleep(1.0 * (tentativo + 1))
                    continue
                break
    raise RuntimeError(f"Errore API Gemini: {ultimo_errore}")

@st.cache_data(ttl=86400, show_spinner=False)
def analizza_cte_cached(cte_bytes, file_hash, prompt, chiave_api, mod_preferito):
    return chiama_gemini_strutturato(cte_bytes, prompt, DatiCTE, chiave_api, mod_preferito, usa_visione=False)

st.title("⚡ Simulatore Bollette Luce & Gas")

root_cte = next((d for d in os.listdir(".") if os.path.isdir(d) and d.lower() == "cte"), "CTE")
os.makedirs(root_cte, exist_ok=True)
sottocartelle_esistenti = {d.upper(): os.path.join(root_cte, d) for d in os.listdir(root_cte) if os.path.isdir(os.path.join(root_cte, d))}

CARTELLE_CTE = {
    "CTE ENERGIA DOM (Energia Domestico)": sottocartelle_esistenti.get("CTE ENERGIA DOM", os.path.join(root_cte, "CTE ENERGIA DOM")),
    "CTE GAS DOM (Gas Domestico)": sottocartelle_esistenti.get("CTE GAS DOM", os.path.join(root_cte, "CTE GAS DOM")),
    "CTE ENERGIA AU (Energia Business / Altri Usi)": sottocartelle_esistenti.get("CTE ENERGIA AU", os.path.join(root_cte, "CTE ENERGIA AU")),
    "CTE GAS AU (Gas Business / Altri Usi)": sottocartelle_esistenti.get("CTE GAS AU", os.path.join(root_cte, "CTE GAS AU")),
}
for path_c in CARTELLE_CTE.values():
    os.makedirs(path_c, exist_ok=True)

default_cat_idx = 0
if "dati_bolletta" in st.session_state:
    b_tmp = st.session_state["dati_bolletta"]
    is_gas = "gas" in b_tmp.tipologia.lower()
    is_au = any(k in b_tmp.uso.lower() for k in ["altri", "business", "azienda", "impresa", "non domestico"])
    if not is_gas and not is_au:
        default_cat_idx = 0
    elif is_gas and not is_au:
        default_cat_idx = 1
    elif not is_gas and is_au:
        default_cat_idx = 2
    else:
        default_cat_idx = 3

col1, col2 = st.columns(2)
with col1:
    st.subheader("1. Carica Bolletta Cliente")
    file_bolletta = st.file_uploader("Trascina qui il PDF della bolletta", type=["pdf"])

with col2:
    st.subheader("2. Seleziona Categoria e CTE")
    categoria_scelta = st.selectbox("Categoria Offerta / Cartella:", list(CARTELLE_CTE.keys()), index=default_cat_idx)
    cartella_cte = CARTELLE_CTE[categoria_scelta]
    files_cte = sorted([f for f in os.listdir(cartella_cte) if f.lower().endswith(".pdf")])

    if files_cte:
        cte_scelta = st.selectbox(f"Offerte disponibili ({len(files_cte)}):", files_cte)
    else:
        st.warning(f"Nessun PDF nella cartella '{os.path.basename(cartella_cte)}'.")
        cte_scelta = None

if file_bolletta and cte_scelta and api_key:
    if st.button("🔍 Analizza Bolletta e CTE con Gemini", type="primary"):
        with st.spinner("Analisi rapida in corso (2-4 secondi)..."):
            prompt_bolletta = (
                "Analizza visivamente lo SCONTRINO DELL'ENERGIA di questa bolletta italiana. "
                "ATTENZIONE ALLA STRUTTURA DELLO SCONTRINO: ogni sezione ha un totale generale e sotto le righe 'di cui...'. "
                "Devi estrarre i SOTTO-IMPORTI 'di cui...' e NON il totale della sezione: "
                "1) spesa_materia_attuale: nella sezione QUOTA CONSUMI, leggi SOLO la riga 'di cui spesa per la vendita di energia elettrica/gas' (es. 166.95, NON il totale quota consumi 194.20); "
                "2) spesa_quota_fissa_vendita_attuale: nella sezione QUOTA FISSA E QUOTA POTENZA -> Quota fissa, leggi SOLO la riga 'di cui spesa per la vendita di energia elettrica/gas' (es. 24.19, NON il totale quota fissa 28.03); "
                "3) spesa_trasporto_attuale: SOMMA delle due righe 'di cui spesa per la rete e gli oneri generali di sistema' sotto Quota consumi (es. 27.25) E sotto Quota fissa (es. 3.84) -> totale es. 31.09 (ESCLUSA la quota potenza); "
                "4) spesa_oneri_attuale: 0 (gia sommato in spesa_trasporto_attuale); "
                "5) spesa_quota_potenza_attuale: nella sezione Quota potenza, leggi SOLO l'importo della Quota potenza / rete e oneri (es. 11.86 per la luce, 0 se gas); "
                "6) spesa_accise_attuale: 0 se nello scontrino c'e la voce unica 'ACCISE E IVA' (verra scorporata matematicamente), oppure l'importo delle sole accise se separate; "
                "7) spesa_iva_attuale: l'importo totale della riga 'ACCISE E IVA' (es. 33.34) oppure della sola IVA se separata; "
                "8) canone_rai_attuale: Canone di abbonamento alla televisione / RAI se presente (es. 9.00, altrimenti 0); "
                "9) totale_bolletta_attuale: il TOTALE DA PAGARE finale comprensivo di tutto (es. 276.43). "
                "Estrai inoltre dal Box dell'offerta e dallo Scontrino: intestatario (nome/ragione sociale), cf_piva (Codice Fiscale o Partita IVA), pod_pdr (codice POD per luce es. IT001E... o PDR per gas), nome_offerta_attuale (nome commerciale offerta attuale es. Enel Flex), codice_offerta_attuale (codice offerta ARERA alfanumerico nel Box dell'offerta), scadenza_offerta_attuale (data di scadenza delle condizioni economiche es. 28/02/2027, oppure Non indicata), tipologia ('Luce' o 'Gas'), "
                "uso ('Domestico residente', 'Domestico non residente' o 'Altri usi'), regione, indirizzo_fornitura completo, "
                "periodo_riferimento, mesi_fatturati (es. 2.0 per bimestrale / 61 giorni), potenza_kw (es. 3.0), consumo_totale (es. 569), "
                "consumo_f1, consumo_f2, consumo_f3, consumo_annuo_stimato, "
                "indice_pun_psv_periodo (PUN medio €/kWh o PSV medio €/Smc del periodo), tipo_tariffa_attuale ('Fisso' o 'Indicizzato'), "
                "prezzo_unitario_attuale (€/kWh o €/Smc), commercializzazione_annua_attuale (€/anno), dispacciamento_attuale (€/kWh)."
            )
            prompt_cte = (
                "Estrai in dettaglio tutte le condizioni economiche e contrattuali da questa CTE italiana. Indica: "
                "nome_offerta, codice_offerta (codice offerta ARERA alfanumerico della CTE, es. 000142...), tipo_prezzo ('Fisso' o 'Indicizzato'), prezzo_f0_o_smc (prezzo fisso oppure spread se indicizzato), "
                "prezzi F1/F2/F3 (se presenti, altrimenti uguali a prezzo_f0_o_smc), quota_fissa_annua (PCV o QVD in €/anno), "
                "perdite_rete_incluse (True se già incluse, False se escluse), "
                "durata_condizioni, penali_recesso, obblighi_vincoli, bonus_note, "
                "formula_prezzo (scrivi in modo chiaro la struttura economica e la formula di calcolo della CTE)."
            )
            bolletta_bytes = file_bolletta.getvalue()
            with open(os.path.join(cartella_cte, cte_scelta), "rb") as f_cte:
                cte_bytes = f_cte.read()
            cte_hash = hashlib.md5(cte_bytes).hexdigest()

            try:
                with ThreadPoolExecutor(max_workers=2) as executor:
                    fut_bolletta = executor.submit(chiama_gemini_strutturato, bolletta_bytes, prompt_bolletta, DatiBolletta, api_key, modello_scelto, True)
                    res_cte = analizza_cte_cached(cte_bytes, cte_hash, prompt_cte, api_key, modello_scelto)
                    res_bolletta = fut_bolletta.result()
                st.session_state["dati_bolletta"] = res_bolletta
                st.session_state["dati_cte"] = res_cte
            except Exception as err:
                st.error(f"Errore durante l'analisi: {err}")

if "dati_bolletta" in st.session_state and "dati_cte" in st.session_state:
    b = st.session_state["dati_bolletta"]
    c = st.session_state["dati_cte"]

    st.divider()
    st.subheader("3. Verifica Dati Estratti (Modificabili)")

    nc1, nc2, nc3 = st.columns(3)
    with nc1:
        nome_cliente = st.text_input("Cliente / Ragione Sociale", value=getattr(b, "intestatario", ""), placeholder="Es. Mario Rossi / Azienda Srl")
    with nc2:
        cf_piva_cliente = st.text_input("Codice Fiscale / Partita IVA", value=getattr(b, "cf_piva", ""), placeholder="Es. RSSMRA80A01H501U")
    with nc3:
        indirizzo_fornitura = st.text_input("Indirizzo di Fornitura", value=getattr(b, "indirizzo_fornitura", ""))

    nc4, nc5, nc6 = st.columns(3)
    with nc4:
        cliente_tel = st.text_input("Telefono / Cellulare Cliente", placeholder="Es. +39 333 1234567")
    with nc5:
        cliente_email = st.text_input("Email Cliente", placeholder="Es. cliente@email.it")
    with nc6:
        cliente_iban = st.text_input("IBAN Cliente (per addebito SDD - opzionale)", placeholder="Es. IT60X0542811101000000123456")

    c1, c2, c3 = st.columns(3)
    with c1:
        st.markdown("**Consumi e Fornitura**")
        tipologia = st.selectbox("Tipologia", ["Luce", "Gas"], index=0 if b.tipologia.lower() == "luce" else 1)
        pod_pdr = st.text_input("Codice POD (Luce) / PDR (Gas)", value=getattr(b, "pod_pdr", ""), placeholder="Es. IT001E...")
        mesi = st.number_input("Mesi fatturati", value=float(b.mesi_fatturati), step=0.5)
        consumo = st.number_input("Consumo fatturato (kWh o Smc)", value=float(b.consumo_totale))
        if tipologia == "Luce":
            potenza = st.number_input("Potenza impegnata (kW)", value=float(b.potenza_kw if b.potenza_kw > 0 else 3.0))
            residente = st.checkbox("Domestico Residente", value="residente" in b.uso.lower() and "non" not in b.uso.lower())
        else:
            ambito_scelto = st.selectbox("Ambito Regionale Gas", list(AMBITI_GAS.keys()))
        is_dom = "domestico" in b.uso.lower()
        aliquota_iva_pct = st.number_input(
            "Aliquota IVA Cliente (%)",
            min_value=0.0,
            max_value=22.0,
            value=10.0 if is_dom else 22.0,
            step=1.0,
            help="Preimpostata al 10% per Domestico e 22% per Business/Altri Usi. Modificabile (es. 0% per esenzioni o 22% per eccedenze)."
        )

    with c2:
        st.markdown("**Offerta & Voci Bolletta Attuale**")
        att_nome_off = st.text_input("Nome Offerta Attuale", value=getattr(b, "nome_offerta_attuale", ""))
        att_cod_off = st.text_input("Codice Offerta Attuale", value=getattr(b, "codice_offerta_attuale", ""))
        att_scad_off = st.text_input("Scadenza Condizioni Economiche", value=getattr(b, "scadenza_offerta_attuale", ""))
        att_tipo_off = st.text_input("Tipo Offerta Attuale", value=getattr(b, "tipo_tariffa_attuale", "Non specificato"))
        att_prezzo_u = st.number_input("Prezzo Materia Attuale (€/kWh o €/Smc)", value=float(getattr(b, "prezzo_unitario_attuale", 0.0)), format="%.4f")
        att_pcv_anno = st.number_input("Commercializzazione Attuale (€/anno)", value=float(getattr(b, "commercializzazione_annua_attuale", 0.0)))
        if tipologia == "Luce":
            att_disp = st.number_input("Dispacciamento Attuale in bolletta (€/kWh)", value=float(getattr(b, "dispacciamento_attuale", 0.0)), format="%.4f")
        att_materia = st.number_input("1. Spesa Vendita Energia/Gas (Consumi) (€)", value=float(b.spesa_materia_attuale))
        att_fissa_vendita = st.number_input("2. Quota Fissa Vendita / Comm. attuale (€)", value=float(getattr(b, "spesa_quota_fissa_vendita_attuale", 0.0)))
        att_trasporto_oneri = st.number_input("3. Trasporto, Contatore e Oneri attuali (€)", value=float(b.spesa_trasporto_attuale + b.spesa_oneri_attuale))
        att_potenza = st.number_input("4. Quota Potenza attuale (€)", value=float(getattr(b, "spesa_quota_potenza_attuale", 0.0)))
        can_estratto = float(getattr(b, "canone_rai_attuale", 0.0))
        tot_estratto = float(b.totale_bolletta_attuale)
        aliq = aliquota_iva_pct / 100.0

        # Calcolo netto lordo-IVA della bolletta attuale (escluso Canone RAI che e fuori campo IVA)
        netto_canone_att = max(0.0, tot_estratto - can_estratto)
        imponibile_con_accise_att = round(netto_canone_att / (1.0 + aliq), 2) if aliq > 0 else netto_canone_att
        iva_scorporata_att = round(netto_canone_att - imponibile_con_accise_att, 2)

        imp_voci_att = att_materia + att_fissa_vendita + att_trasporto_oneri + att_potenza
        acc_estratta = float(b.spesa_accise_attuale)
        iva_estratta = float(b.spesa_iva_attuale)

        if acc_estratta > 0 and iva_estratta > 0 and abs((imp_voci_att + acc_estratta + iva_estratta + can_estratto) - tot_estratto) < 1.0:
            att_accise = acc_estratta
            att_iva = iva_estratta
        else:
            att_accise = max(0.0, round(imponibile_con_accise_att - imp_voci_att, 2))
            att_iva = iva_scorporata_att

        st.caption(f"5. Accise attuali scorporate: **{att_accise:.2f} €**  |  6. IVA attuale ({aliquota_iva_pct:.0f}%): **{att_iva:.2f} €**")
        att_canone_rai = st.number_input("Canone RAI addebitato (€ - esente IVA)", value=can_estratto)
        tot_attuale = st.number_input("Totale bolletta attuale (€)", value=tot_estratto)

    with c3:
        st.markdown(f"**Offerta Proposta: {c.nome_offerta}**")
        cte_cod_off = st.text_input("Codice Offerta CTE", value=getattr(c, "codice_offerta", ""))
        tipo_prezzo = st.selectbox("Tipo Tariffa CTE", ["Fisso", "Indicizzato"], index=0 if c.tipo_prezzo.lower() == "fisso" else 1)
        val_default_indice = float(b.indice_pun_psv_periodo) if getattr(b, "indice_pun_psv_periodo", 0) > 0 else (pun_f0 if tipologia == "Luce" else psv_mese)
        indice_applicato = st.number_input(
            f"Indice {'PUN' if tipologia == 'Luce' else 'PSV'} del periodo (€/{'kWh' if tipologia == 'Luce' else 'Smc'})",
            value=val_default_indice,
            format="%.4f",
        )
        prezzo_cte = st.number_input("Prezzo Fisso o Spread CTE (€/kWh o €/Smc)", value=float(c.prezzo_f0_o_smc), format="%.4f")
        quota_fissa_anno = st.number_input("Commercializzazione CTE (€/anno)", value=float(c.quota_fissa_annua))
        if tipologia == "Luce":
            dispacciamento_sim = st.number_input("Dispacciamento ARERA / CTE (€/kWh)", value=float(dispacciamento), format="%.4f")
            perdite = st.checkbox("Perdite di rete già incluse nella CTE", value=c.perdite_rete_incluse)
        else:
            dispacciamento_sim = 0.0
            perdite = True
        tipo_sconto = st.selectbox("Tipo Sconto Manuale", ["Nessuno", "Importo fisso nel periodo (€)", "Sconto mensile (€/mese)", "Sconto % sulla Materia Energia/Gas"])
        valore_sconto = st.number_input("Valore Sconto (€ o %)", value=0.0, step=1.0, min_value=0.0) if tipo_sconto != "Nessuno" else 0.0

    st.markdown("**Dettaglio Economico e Condizioni Contrattuali CTE (Modificabili - verranno stampate sul PDF)**")
    unita_cte = "kWh" if tipologia == "Luce" else "Smc"
    indice_rif = f"PUN {indice_applicato:.4f}" if tipologia == "Luce" else f"PSV {indice_applicato:.4f}"
    nota_perdite = (" (perdite di rete incluse)" if perdite else " + perdite di rete (10%)") if tipologia == "Luce" else ""
    if tipo_prezzo == "Fisso":
        formula_auto = f"Prezzo Fisso {prezzo_cte:.4f} EUR/{unita_cte}{nota_perdite} + Quota fissa {quota_fissa_anno:.2f} EUR/anno ({quota_fissa_anno/12.0:.2f} EUR/mese)"
    else:
        formula_auto = f"Indicizzato ({indice_rif} + Spread {prezzo_cte:.4f} EUR/{unita_cte}){nota_perdite} + Quota fissa {quota_fissa_anno:.2f} EUR/anno ({quota_fissa_anno/12.0:.2f} EUR/mese)"

    formula_prezzo_txt = st.text_input("Struttura Costi e Formula di Calcolo CTE", value=f"{formula_auto} | {c.formula_prezzo}")
    cc1, cc2 = st.columns(2)
    with cc1:
        durata_condizioni = st.text_input("Durata Condizioni Economiche", value=c.durata_condizioni)
        penali_recesso = st.text_input("Penali / Recesso Anticipato", value=c.penali_recesso)
    with cc2:
        obblighi_vincoli = st.text_input("Obblighi / Modalità richieste (SDD, Web, ecc.)", value=c.obblighi_vincoli)
        bonus_note = st.text_input("Eventuali Bonus / Sconti", value=c.bonus_note)

    st.divider()
    st.subheader("4. Risultato Simulazione Comparativa")
    mantieni_arera = st.checkbox(
        "🔒 Mantieni Trasporto, Oneri, Quota Potenza e Accise identici alla bolletta attuale (Consigliato: sono tariffe regolamentate ARERA/Stato)",
        value=True
    )

    quota_fissa_vendita_sim = (quota_fissa_anno / 12.0) * mesi

    if tipologia == "Luce":
        prezzo_effettivo = prezzo_cte if tipo_prezzo == "Fisso" else (indice_applicato + prezzo_cte)
        moltiplicatore_perdite = 1.0 if perdite else 1.10
        vendita_consumi_sim = (consumo * prezzo_effettivo * moltiplicatore_perdite) + (consumo * dispacciamento_sim)
        # Accise: franchigia 150 kWh/mese solo per Domestico Residente con potenza <= 3 kW; per Non Residente si paga su tutti i kWh
        kwh_esenti = (150.0 * mesi) if (residente and potenza <= 3.0) else 0.0
        accise = max(0.0, consumo - kwh_esenti) * 0.0227

        if mantieni_arera and (att_trasporto_oneri + att_potenza) > 0:
            trasporto_oneri_sim = att_trasporto_oneri
            quota_potenza_sim = att_potenza
            if att_accise > 0 and ("residente" in b.uso.lower() and "non" not in b.uso.lower()) == residente:
                accise = att_accise
        else:
            # Tariffa TDNR: per Non Residente gli oneri fissi ARERA sono ~135 EUR/anno vs ~70 EUR/anno del Residente
            quota_fissa_oneri_tdnr = (70.0 / 12.0 * mesi) if residente else (135.0 / 12.0 * mesi)
            trasporto_oneri_sim = (consumo * trasporto_var_luce) + (trasporto_fissa_luce * mesi) + (consumo * oneri_luce) + quota_fissa_oneri_tdnr
            quota_potenza_sim = potenza * trasporto_pot_luce * mesi
    else:
        prezzo_effettivo = prezzo_cte if tipo_prezzo == "Fisso" else (indice_applicato + prezzo_cte)
        vendita_consumi_sim = consumo * prezzo_effettivo
        if mantieni_arera and (att_trasporto_oneri + att_accise) > 0:
            trasporto_oneri_sim = att_trasporto_oneri
            quota_potenza_sim = att_potenza
            accise = att_accise
        else:
            trasporto_oneri_sim = (consumo * trasporto_var_gas) + (trasporto_fissa_gas * mesi) + (consumo * oneri_gas)
            quota_potenza_sim = 0.0
            accise = calcola_accisa_gas(consumo, mesi, ambito_scelto, "domestico" in b.uso.lower())

    materia_tot_sim = vendita_consumi_sim + quota_fissa_vendita_sim

    if tipo_sconto == "Importo fisso nel periodo (€)":
        sconto_manuale = valore_sconto
    elif tipo_sconto == "Sconto mensile (€/mese)":
        sconto_manuale = valore_sconto * mesi
    elif tipo_sconto == "Sconto % sulla Materia Energia/Gas":
        sconto_manuale = materia_tot_sim * (valore_sconto / 100.0)
    else:
        sconto_manuale = 0.0

    imponibile = max(0.0, materia_tot_sim - sconto_manuale + trasporto_oneri_sim + quota_potenza_sim + accise)
    iva = imponibile * (aliquota_iva_pct / 100.0)
    canone_sim = 0.0 if (tipologia == "Luce" and not residente) else att_canone_rai
    totale_simulato = imponibile + iva + canone_sim

    differenza_periodo = totale_simulato - tot_attuale
    risparmio_mensile = (differenza_periodo / mesi) if mesi > 0 else 0.0
    risparmio_annuo = risparmio_mensile * 12.0

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Bolletta Attuale", f"{tot_attuale:.2f} €")
    m2.metric("Bolletta Simulata", f"{totale_simulato:.2f} €", delta=f"{differenza_periodo:+.2f} €", delta_color="inverse")
    m3.metric("Differenza Mensile", f"{risparmio_mensile:+.2f} €/mese")
    m4.metric("Differenza Annuale", f"{risparmio_annuo:+.2f} €/anno")

    tabella_voci = [
        {"Voce": "Spesa Vendita Energia / Gas (Consumi Offerta)", "Attuale": att_materia, "Simulata": vendita_consumi_sim, "Differenza": vendita_consumi_sim - att_materia},
        {"Voce": "Quota Fissa Vendita / Commercializzazione", "Attuale": att_fissa_vendita, "Simulata": quota_fissa_vendita_sim, "Differenza": quota_fissa_vendita_sim - att_fissa_vendita},
    ]
    if sconto_manuale > 0:
        tabella_voci.append({"Voce": "Sconto / Bonus Applicato", "Attuale": 0.0, "Simulata": -sconto_manuale, "Differenza": -sconto_manuale})
    tabella_voci.append(
        {"Voce": "Trasporto, Gestione Contatore e Oneri di Sistema", "Attuale": att_trasporto_oneri, "Simulata": trasporto_oneri_sim, "Differenza": trasporto_oneri_sim - att_trasporto_oneri}
    )
    if tipologia == "Luce" or att_potenza > 0 or quota_potenza_sim > 0:
        tabella_voci.append(
            {"Voce": "Quota Potenza (ARERA)", "Attuale": att_potenza, "Simulata": quota_potenza_sim, "Differenza": quota_potenza_sim - att_potenza}
        )
    tabella_voci.extend([
        {"Voce": "Accise e Imposte", "Attuale": att_accise, "Simulata": accise, "Differenza": accise - att_accise},
        {"Voce": "IVA", "Attuale": att_iva, "Simulata": iva, "Differenza": iva - att_iva},
    ])
    if att_canone_rai > 0 or canone_sim > 0:
        tabella_voci.append({"Voce": "Canone RAI (esente IVA)", "Attuale": att_canone_rai, "Simulata": canone_sim, "Differenza": canone_sim - att_canone_rai})

    st.markdown("**Confronto Dettagliato Voce per Voce (€)**")
    st.dataframe(
        tabella_voci,
        column_config={
            "Attuale": st.column_config.NumberColumn("Attuale (€)", format="%.2f €"),
            "Simulata": st.column_config.NumberColumn("Simulata (€)", format="%.2f €"),
            "Differenza": st.column_config.NumberColumn("Differenza (€)", format="%+.2f €"),
        },
        use_container_width=True,
        hide_index=True,
    )

    st.divider()
    dati_pdf = {
        "azienda": intestazione_azienda,
        "consulente_nome": consulente_nome,
        "consulente_tel": consulente_tel,
        "consulente_email": consulente_email,
        "cliente": nome_cliente,
        "cf_piva": cf_piva_cliente,
        "cliente_tel": cliente_tel,
        "cliente_email": cliente_email,
        "cliente_iban": cliente_iban.upper().strip(),
        "indirizzo": indirizzo_fornitura,
        "pod_pdr": pod_pdr,
        "nome_offerta_attuale": att_nome_off,
        "codice_offerta_attuale": att_cod_off,
        "scadenza_offerta_attuale": att_scad_off,
        "codice_offerta_cte": cte_cod_off,
        "tipologia": tipologia,
        "periodo": b.periodo_riferimento,
        "mesi": mesi,
        "consumo": consumo,
        "offerta": c.nome_offerta,
        "tipo_prezzo": tipo_prezzo,
        "tot_attuale": tot_attuale,
        "tot_simulato": totale_simulato,
        "diff_periodo": differenza_periodo,
        "risparmio_mensile": risparmio_mensile,
        "risparmio_annuo": risparmio_annuo,
        "tabella_voci": tabella_voci,
        "formula_prezzo": formula_prezzo_txt,
        "durata_condizioni": durata_condizioni,
        "penali_recesso": penali_recesso,
        "obblighi_vincoli": obblighi_vincoli,
        "bonus_note": bonus_note,
    }
    pdf_bytes = crea_pdf_report(dati_pdf, logo_attivo)
    nome_file_pdf = f"Simulazione_{tipologia}_{nome_cliente.replace(' ', '_') if nome_cliente else 'Cliente'}.pdf"

    def on_scarica_pdf():
        log_payload = {
            "timestamp": datetime.now().strftime("%d/%m/%Y %H:%M:%S"),
            "utente_login": utente_corrente,
            "consulente": consulente_nome or utente_corrente,
            "cliente": nome_cliente or "Non specificato",
            "cf_piva": cf_piva_cliente or "",
            "cliente_tel": cliente_tel or "",
            "cliente_email": cliente_email or "",
            "cliente_iban": cliente_iban.upper().strip() or "",
            "indirizzo": indirizzo_fornitura or "",
            "tipologia": f"{tipologia} ({'Domestico' if is_dom else 'Business'})",
            "consumo": round(float(consumo), 2),
            "mesi": float(mesi),
            "offerta": f"{c.nome_offerta} ({tipo_prezzo})",
            "tot_attuale": round(float(tot_attuale), 2),
            "tot_simulato": round(float(totale_simulato), 2),
            "risparmio_mensile": round(float(risparmio_mensile), 2),
            "risparmio_annuo": round(float(risparmio_annuo), 2),
        }
        registra_su_google_sheets(log_payload)

    st.button("🔄 Aggiorna Anteprima Dati nel PDF", help="Clicca qui dopo aver digitato Email o IBAN per fissarli nel PDF prima del download")
    st.download_button(
        label="🖨️ Scarica Simulazione Comparativa in PDF",
        data=pdf_bytes,
        file_name=nome_file_pdf,
        mime="application/pdf",
        type="primary",
        on_click=on_scarica_pdf,
    )
    if leggi_segreto("GOOGLE_SHEET_WEBHOOK", ""):
        st.caption("📊 Registro aziendale attivo: il preventivo viene salvato automaticamente su Google Sheets al download del PDF.")
elif not api_key:
    st.info("👈 Inserisci la tua Gemini API Key nella barra laterale a sinistra per iniziare.")
