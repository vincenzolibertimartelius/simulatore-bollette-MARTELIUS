import streamlit as st
import os
from datetime import datetime
from google import genai
from google.genai import types
from pydantic import BaseModel
from fpdf import FPDF
from pypdf import PdfReader
import io

st.set_page_config(page_title="Simulatore Bollette AI (Gemini)", page_icon="⚡", layout="wide")

class DatiBolletta(BaseModel):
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
    spesa_trasporto_attuale: float
    spesa_oneri_attuale: float
    spesa_accise_attuale: float
    spesa_iva_attuale: float
    indice_pun_psv_periodo: float
    canone_rai_attuale: float
    tipo_tariffa_attuale: str
    prezzo_unitario_attuale: float
    commercializzazione_annua_attuale: float
    dispacciamento_attuale: float
    totale_bolletta_attuale: float

class DatiCTE(BaseModel):
    nome_offerta: str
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
    "Nord Occidentale (Piemonte, Valle d'Aosta, Liguria)": {"addizionale_reg": 0.0258},
    "Nord Orientale (Lombardia, Trentino-AA, Veneto, Friuli-VG, Emilia-Romagna)": {"addizionale_reg": 0.0258},
    "Centrale (Toscana, Umbria, Marche)": {"addizionale_reg": 0.0310},
    "Centro-Sud Orientale (Abruzzo, Molise, Puglia, Basilicata)": {"addizionale_reg": 0.0258},
    "Centro-Sud Occidentale (Lazio, Campania)": {"addizionale_reg": 0.0310},
    "Meridionale (Calabria, Sicilia, Sardegna)": {"addizionale_reg": 0.0258},
}

def crea_pdf_report(dati, logo_path=None):
    pdf = FPDF()
    pdf.add_page()
    pdf.set_auto_page_break(auto=True, margin=15)

    y_start = 12
    contatti_parts = [x for x in [dati.get("azienda"), dati.get("consulente_nome"), dati.get("consulente_tel"), dati.get("consulente_email")] if x]
    riga_consulente = "  |  ".join(contatti_parts)

    if logo_path and os.path.exists(logo_path):
        pdf.image(logo_path, x=12, y=y_start, w=38)
        pdf.set_xy(55, y_start + 1)
        pdf.set_font("Helvetica", "B", 15)
        pdf.set_text_color(20, 60, 120)
        pdf.cell(0, 7, "SIMULAZIONE COMPARATIVA FORNITURA", ln=True, align="L")
        pdf.set_x(55)
        pdf.set_font("Helvetica", "", 9)
        pdf.set_text_color(90, 90, 90)
        pdf.cell(0, 5, f"Data: {datetime.now().strftime('%d/%m/%Y')}  |  Utenza: {dati['tipologia'].upper()}", ln=True, align="L")
        if riga_consulente:
            pdf.set_x(55)
            pdf.set_font("Helvetica", "B", 8.5)
            pdf.set_text_color(40, 40, 40)
            pdf.cell(0, 5, riga_consulente, ln=True, align="L")
        pdf.ln(10)
    else:
        pdf.set_font("Helvetica", "B", 17)
        pdf.set_text_color(20, 60, 120)
        pdf.cell(0, 9, "SIMULAZIONE COMPARATIVA FORNITURA", ln=True, align="C")
        pdf.set_font("Helvetica", "", 9.5)
        pdf.set_text_color(90, 90, 90)
        pdf.cell(0, 5, f"Data: {datetime.now().strftime('%d/%m/%Y')}  |  Utenza: {dati['tipologia'].upper()}", ln=True, align="C")
        if riga_consulente:
            pdf.set_font("Helvetica", "B", 9)
            pdf.set_text_color(40, 40, 40)
            pdf.cell(0, 5, riga_consulente, ln=True, align="C")
        pdf.ln(6)

    pdf.set_draw_color(200, 210, 225)
    pdf.line(10, pdf.get_y(), 200, pdf.get_y())
    pdf.ln(5)

    pdf.set_font("Helvetica", "B", 12)
    pdf.set_text_color(0, 0, 0)
    pdf.cell(0, 8, "1. Riepilogo Fornitura Analizzata", ln=True)
    pdf.set_font("Helvetica", "", 10)
    if dati["cliente"]:
        pdf.cell(0, 6, f"Cliente: {dati['cliente']}", ln=True)
    if dati.get("indirizzo"):
        pdf.cell(0, 6, f"Indirizzo di fornitura: {dati['indirizzo']}", ln=True)
    pdf.cell(0, 6, f"Periodo fatturato: {dati['periodo']} ({dati['mesi']} mesi)", ln=True)
    unita = "kWh" if dati["tipologia"] == "Luce" else "Smc"
    pdf.cell(0, 6, f"Consumo nel periodo: {dati['consumo']:.0f} {unita}", ln=True)
    pdf.cell(0, 6, f"Offerta proposta: {dati['offerta']} ({dati['tipo_prezzo']})", ln=True)
    pdf.ln(5)

    pdf.set_font("Helvetica", "B", 12)
    pdf.cell(0, 8, "2. Sintesi Risparmio Stimato", ln=True)

    pdf.set_fill_color(225, 245, 230)
    pdf.set_font("Helvetica", "B", 11)
    pdf.cell(63, 12, f"Periodo: {dati['diff_periodo']:+.2f} EUR", border=1, fill=True, align="C")
    pdf.cell(63, 12, f"Mensile: {dati['risparmio_mensile']:+.2f} EUR/mese", border=1, fill=True, align="C")
    pdf.cell(64, 12, f"Annuale: {dati['risparmio_annuo']:+.2f} EUR/anno", border=1, fill=True, align="C", ln=True)
    pdf.ln(6)

    pdf.set_font("Helvetica", "B", 12)
    pdf.cell(0, 8, "3. Comparazione Dettagliata Voce per Voce", ln=True)

    pdf.set_fill_color(235, 242, 250)
    pdf.set_font("Helvetica", "B", 10)
    pdf.cell(85, 8, "Voce di Spesa", border=1, fill=True)
    pdf.cell(35, 8, "Attuale", border=1, fill=True, align="R")
    pdf.cell(35, 8, "Simulata", border=1, fill=True, align="R")
    pdf.cell(35, 8, "Differenza", border=1, fill=True, align="R", ln=True)

    pdf.set_font("Helvetica", "", 10)
    for voce in dati["tabella_voci"]:
        pdf.cell(85, 7, voce["Voce"], border="B")
        pdf.cell(35, 7, f"{voce['Attuale']:.2f} EUR", border="B", align="R")
        pdf.cell(35, 7, f"{voce['Simulata']:.2f} EUR", border="B", align="R")
        pdf.cell(35, 7, f"{voce['Differenza']:+.2f} EUR", border="B", align="R", ln=True)

    pdf.set_font("Helvetica", "B", 10)
    pdf.set_fill_color(245, 247, 250)
    pdf.cell(85, 9, "TOTALE BOLLETTA (IVA inclusa)", border="T", fill=True)
    pdf.cell(35, 9, f"{dati['tot_attuale']:.2f} EUR", border="T", fill=True, align="R")
    pdf.cell(35, 9, f"{dati['tot_simulato']:.2f} EUR", border="T", fill=True, align="R")
    pdf.cell(35, 9, f"{dati['diff_periodo']:+.2f} EUR", border="T", fill=True, align="R", ln=True)

    def pulisci(txt):
        return str(txt).replace("€", "EUR").replace("’", "'").replace("“", '"').replace("”", '"').encode("latin-1", "replace").decode("latin-1")

    pdf.ln(6)
    pdf.set_x(10)
    pdf.set_font("Helvetica", "B", 12)
    pdf.set_text_color(0, 0, 0)
    pdf.cell(190, 8, "4. Condizioni Contrattuali dell'Offerta Proposta", ln=True)
    pdf.set_fill_color(248, 249, 252)
    pdf.set_font("Helvetica", "", 9)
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
            pdf.multi_cell(190, 6, f"{etichetta}: {val}", border=1, fill=True)

    pdf.ln(6)
    pdf.set_font("Helvetica", "I", 8)
    pdf.set_text_color(110, 110, 110)
    pdf.multi_cell(0, 4, "Nota: Simulazione elaborata sulla base dei consumi storici fatturati, delle condizioni economiche dell'offerta selezionata e dei corrispettivi regolamentati ARERA.")

    return bytes(pdf.output())

if "APP_PASSWORD" in st.secrets:
    if "autenticato" not in st.session_state:
        st.session_state["autenticato"] = False
    if not st.session_state["autenticato"]:
        st.title("🔒 Accesso Riservato - Simulatore Bollette")
        pwd = st.text_input("Inserisci la password di accesso:", type="password")
        if st.button("Entra", type="primary"):
            if pwd == st.secrets["APP_PASSWORD"]:
                st.session_state["autenticato"] = True
                st.rerun()
            else:
                st.error("Password non corretta.")
        st.stop()

st.sidebar.title("⚙️ Configurazione & Brand")
api_key = st.sidebar.text_input("Gemini API Key (AI Studio)", value=st.secrets.get("GEMINI_API_KEY", os.environ.get("GEMINI_API_KEY", "")), type="password")
@st.cache_data(ttl=3600)
def ottieni_modelli_disponibili(chiave):
    if not chiave:
        return ["gemini-3.5-flash-lite"]
    try:
        c = genai.Client(api_key=chiave)
        lista = [m.name.replace("models/", "") for m in c.models.list() if "gemini" in m.name and "flash" in m.name]
        return lista if lista else ["gemini-3.5-flash-lite"]
    except Exception:
        return ["gemini-3.5-flash-lite"]

# --- SISTEMA DI ACCESSO MULTI-UTENTE (ADMIN vs COLLABORATORI) ---
admin_pwd = st.secrets.get("ADMIN_PASSWORD", os.environ.get("ADMIN_PASSWORD", ""))
utenti_dict = dict(st.secrets.get("utenti", {}))
user_pwd_legacy = st.secrets.get("USER_PASSWORD", os.environ.get("USER_PASSWORD", ""))

if admin_pwd or utenti_dict or user_pwd_legacy:
    if "ruolo" not in st.session_state:
        st.session_state["ruolo"] = None
        st.session_state["utente_loggato"] = ""
    if st.session_state["ruolo"] is None:
        st.title("🔒 Accesso Gestionale - Simulatore Bollette")
        col_l1, col_l2 = st.columns([1, 1])
        with col_l1:
            username_in = st.text_input("Nome Utente (scrivi 'admin' per Amministratore)", value="")
            pwd_in = st.text_input("Password:", type="password")
            if st.button("Entra", type="primary"):
                u_clean = username_in.strip().lower()
                if admin_pwd and pwd_in == admin_pwd and u_clean in ["", "admin", "amministratore"]:
                    st.session_state["ruolo"] = "admin"
                    st.session_state["utente_loggato"] = "Amministratore"
                    st.rerun()
                elif u_clean in utenti_dict and pwd_in == utenti_dict[u_clean]:
                    st.session_state["ruolo"] = "consulente"
                    st.session_state["utente_loggato"] = username_in.strip().title()
                    st.rerun()
                elif user_pwd_legacy and pwd_in == user_pwd_legacy:
                    st.session_state["ruolo"] = "consulente"
                    st.session_state["utente_loggato"] = username_in.strip().title() or "Consulente"
                    st.rerun()
                else:
                    st.error("Nome utente o password non corretti.")
        st.stop()
else:
    st.session_state["ruolo"] = "admin"
    st.session_state["utente_loggato"] = "Amministratore"

is_admin = (st.session_state["ruolo"] == "admin")
utente_corrente = st.session_state.get("utente_loggato", "")

# --- BARRA LATERALE DIFFERENZIATA PER RUOLO ---
if is_admin:
    st.sidebar.success(f"👑 Admin: {utente_corrente}")
    st.sidebar.title("⚙️ Impostazioni Sistema")
    api_key = st.sidebar.text_input("Gemini API Key (AI Studio)", value=st.secrets.get("GEMINI_API_KEY", os.environ.get("GEMINI_API_KEY", "")), type="password")
    modelli_attivi = ottieni_modelli_disponibili(api_key)
    modello_scelto = st.sidebar.selectbox("Modello Gemini", modelli_attivi)

    st.sidebar.subheader("🏢 Brand & Logo Aziendale")
    intestazione_azienda = st.sidebar.text_input("Azienda / Brand su PDF", value=st.secrets.get("AZIENDA_NOME", "Martelius"))
    logo_upload = st.sidebar.file_uploader("Carica Logo Aziendale (PNG/JPG)", type=["png", "jpg", "jpeg"])
    if logo_upload:
        with open("logo.png", "wb") as f:
            f.write(logo_upload.read())
        st.sidebar.success("Logo aggiornato!")

    st.sidebar.subheader("📂 Gestione Archivio CTE")
    cat_gest = st.sidebar.selectbox("Cartella da gestire:", [
        "CTE ENERGIA DOM", "CTE GAS DOM", "CTE ENERGIA AU", "CTE GAS AU"
    ])
    path_gest = f"./CTE/{cat_gest}"
    os.makedirs(path_gest, exist_ok=True)
    nuove_cte = st.sidebar.file_uploader("Aggiungi nuovi PDF CTE", type=["pdf"], accept_multiple_files=True)
    if nuove_cte:
        for file_c in nuove_cte:
            with open(os.path.join(path_gest, file_c.name), "wb") as f:
                f.write(file_c.read())
        st.sidebar.success(f"Caricate {len(nuove_cte)} CTE in {cat_gest}!")
        st.rerun()

    esistenti = sorted([f for f in os.listdir(path_gest) if f.lower().endswith(".pdf")])
    if esistenti:
        da_eliminare = st.sidebar.selectbox("Rimuovi CTE obsoleta:", ["-- Seleziona --"] + esistenti)
        if da_eliminare != "-- Seleziona --" and st.sidebar.button("🗑️ Elimina CTE selezionata"):
            os.remove(os.path.join(path_gest, da_eliminare))
            st.sidebar.warning(f"Eliminata: {da_eliminare}")
            st.rerun()
else:
    st.sidebar.info(f"👤 Consulente: {utente_corrente}")
    api_key = st.secrets.get("GEMINI_API_KEY", os.environ.get("GEMINI_API_KEY", ""))
    modello_scelto = "gemini-3.5-flash-lite"
    intestazione_azienda = st.secrets.get("AZIENDA_NOME", "Martelius")
    st.sidebar.markdown(f"**Azienda:** {intestazione_azienda}")

st.sidebar.subheader("📇 I tuoi Recapiti su PDF")
default_nome_cons = "" if is_admin else utente_corrente
consulente_nome = st.sidebar.text_input("Nome e Cognome Consulente", value=default_nome_cons, placeholder="Es. Mario Rossi")
consulente_tel = st.sidebar.text_input("Telefono / WhatsApp", placeholder="Es. +39 333 1234567")
consulente_email = st.sidebar.text_input("Email", placeholder="Es. m.rossi@martelius.it")

logo_attivo = next((f for f in os.listdir(".") if f.lower() in ["logo.png", "logo.jpg", "logo.jpeg"]), None)
if logo_attivo:
    st.sidebar.image(logo_attivo, width=130)

if admin_pwd or utenti_dict or user_pwd_legacy:
    if st.sidebar.button("🚪 Esci / Cambia Utente"):
        st.session_state["ruolo"] = None
        st.session_state["utente_loggato"] = ""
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

def estrai_testo_pdf(file_bytes):
    reader = PdfReader(io.BytesIO(file_bytes))
    testo = []
    for i, page in enumerate(reader.pages[:6]):
        txt = page.extract_text() or ""
        if txt.strip():
            testo.append(f"--- PAGINA {i+1} ---\n{txt}")
    return "\n".join(testo)

def analizza_pdf_gemini(file_bytes, prompt, schema_class, client):
    testo_pdf = estrai_testo_pdf(file_bytes)
    contenuto = [f"{prompt}\n\nTESTO DOCUMENTO:\n{testo_pdf}"] if len(testo_pdf.strip()) > 100 else [types.Part.from_bytes(data=file_bytes, mime_type="application/pdf"), prompt]
    modelli = [modello_scelto] + [m for m in modelli_attivi if m != modello_scelto]
    ultimo_errore = None
    for modello in modelli:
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
            continue
    raise ultimo_errore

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

# Rileva automaticamente la cartella se la bolletta è già stata analizzata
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
        st.warning(f"Nessun PDF nella cartella '{os.path.basename(cartella_cte)}'. Inserisci lì i PDF di questa categoria.")
        cte_scelta = None

if file_bolletta and cte_scelta and api_key:
    if st.button("🔍 Analizza Bolletta e CTE con Gemini", type="primary"):
        client = genai.Client(api_key=api_key)
        with st.spinner("Lettura bolletta e analisi CTE con Gemini in corso..."):
            prompt_bolletta = (
                "Estrai tutti i dati dalla bolletta italiana allegata (guarda Bolletta Sintetica e Scontrino dell'energia). "
                "Indica tipologia ('Luce' o 'Gas'), uso, regione italiana, indirizzo_fornitura completo (via/piazza, civico, CAP, comune e provincia), periodo, numero di mesi fatturati, "
                "potenza kW (0 se gas), consumo totale fatturato, fasce F1/F2/F3 (0 se monorario o gas), "
                "consumo annuo stimato e le singole voci di spesa attuali in euro: "
                "spesa_materia_attuale (materia energia o gas), spesa_trasporto_attuale (trasporto e gestione contatore), "
                "spesa_oneri_attuale (oneri di sistema), spesa_accise_attuale (accise/imposte escluse IVA), "
                "spesa_iva_attuale (importo IVA), canone_rai_attuale (importo del Canone TV/RAI se addebitato nella bolletta luce, altrimenti 0), totale_bolletta_attuale e "
                "indice_pun_psv_periodo (valore medio in €/kWh del PUN per la luce oppure in €/Smc del PSV per il gas relativo al periodo fatturato), "
                "tipo_tariffa_attuale ('Fisso', 'Indicizzato' o 'Non specificato' dell'offerta attuale del cliente), "
                "prezzo_unitario_attuale (corrispettivo medio materia energia/gas applicato nella bolletta attuale in €/kWh o €/Smc, 0 se non leggibile), "
                "commercializzazione_annua_attuale (quota fissa vendita/PCV/QVD attuale riportata su base annua in €/anno, es. se 12€/mese scrivi 144, 0 se non leggibile), "
                "dispacciamento_attuale (corrispettivo di dispacciamento PD applicato dal fornitore attuale in €/kWh per la luce, 0 se gas o non leggibile)."
            )
            st.session_state["dati_bolletta"] = analizza_pdf_gemini(file_bolletta.read(), prompt_bolletta, DatiBolletta, client)

            with open(os.path.join(cartella_cte, cte_scelta), "rb") as f_cte:
                prompt_cte = (
                    "Estrai in dettaglio tutte le condizioni economiche e contrattuali da questa CTE italiana. Indica: "
                    "nome_offerta, tipo_prezzo ('Fisso' o 'Indicizzato'), prezzo_f0_o_smc (prezzo fisso oppure spread se indicizzato), "
                    "prezzi F1/F2/F3 (se presenti, altrimenti uguali a prezzo_f0_o_smc), quota_fissa_annua (PCV o QVD in €/anno), "
                    "perdite_rete_incluse (True se già incluse, False se escluse), "
                    "durata_condizioni (es. '12 mesi dalla data di attivazione' o '24 mesi'), "
                    "penali_recesso (segnala se ci sono penali per recesso anticipato e importo, oppure 'Nessuna penale di recesso'), "
                    "obblighi_vincoli (es. 'Addebito diretto SDD e bolletta digitale obbligatori', oppure 'Nessun vincolo particolare'), "
                    "bonus_note (eventuali sconti di benvenuto, bonus fedelta o attivazione, altrimenti 'Nessuno'), "
                    "formula_prezzo (scrivi in modo chiaro la struttura economica e la formula di calcolo della CTE, es. 'PUN + Spread 0,0180 €/kWh + Commercializzazione 10,00 €/mese (120 €/anno), oltre perdite di rete 10%' oppure 'Prezzo fisso 0,4200 €/Smc + QVD 12,00 €/mese')."
                )
                st.session_state["dati_cte"] = analizza_pdf_gemini(f_cte.read(), prompt_cte, DatiCTE, client)

if "dati_bolletta" in st.session_state and "dati_cte" in st.session_state:
    b = st.session_state["dati_bolletta"]
    c = st.session_state["dati_cte"]

    st.divider()
    st.subheader("3. Verifica Dati Estratti (Modificabili)")

    nc1, nc2 = st.columns(2)
    with nc1:
        nome_cliente = st.text_input("Nome Cliente (opzionale, comparirà sul PDF)", placeholder="Es. Mario Rossi")
    with nc2:
        indirizzo_fornitura = st.text_input("Indirizzo di Fornitura (estratto dalla bolletta)", value=getattr(b, "indirizzo_fornitura", ""))

    c1, c2, c3 = st.columns(3)
    with c1:
        st.markdown("**Consumi e Fornitura**")
        tipologia = st.selectbox("Tipologia", ["Luce", "Gas"], index=0 if b.tipologia.lower() == "luce" else 1)
        mesi = st.number_input("Mesi fatturati", value=float(b.mesi_fatturati), step=0.5)
        consumo = st.number_input("Consumo fatturato (kWh o Smc)", value=float(b.consumo_totale))
        if tipologia == "Luce":
            potenza = st.number_input("Potenza impegnata (kW)", value=float(b.potenza_kw if b.potenza_kw > 0 else 3.0))
            residente = st.checkbox("Domestico Residente", value="residente" in b.uso.lower() and "non" not in b.uso.lower())
        else:
            ambito_scelto = st.selectbox("Ambito Regionale Gas", list(AMBITI_GAS.keys()))

    with c2:
        st.markdown("**Offerta & Voci Bolletta Attuale**")
        att_tipo_off = st.text_input("Tipo Offerta Attuale", value=getattr(b, "tipo_tariffa_attuale", "Non specificato"))
        att_prezzo_u = st.number_input("Prezzo Materia Attuale (€/kWh o €/Smc)", value=float(getattr(b, "prezzo_unitario_attuale", 0.0)), format="%.4f")
        att_pcv_anno = st.number_input("Commercializzazione Attuale (€/anno)", value=float(getattr(b, "commercializzazione_annua_attuale", 0.0)))
        if tipologia == "Luce":
            att_disp = st.number_input("Dispacciamento Attuale in bolletta (€/kWh)", value=float(getattr(b, "dispacciamento_attuale", 0.0)), format="%.4f", help="Valore effettivamente fatturato dal fornitore attuale, utile per verificare scostamenti rispetto ad ARERA.")
        att_materia = st.number_input("Spesa Materia Energia/Gas attuale (€)", value=float(b.spesa_materia_attuale))
        att_trasporto = st.number_input("Trasporto e Contatore attuale (€)", value=float(b.spesa_trasporto_attuale))
        att_oneri = st.number_input("Oneri di Sistema attuale (€)", value=float(b.spesa_oneri_attuale))
        att_accise = st.number_input("Accise/Imposte attuali (€)", value=float(b.spesa_accise_attuale))
        att_iva = st.number_input("IVA attuale (€)", value=float(b.spesa_iva_attuale))
        att_canone_rai = st.number_input("Canone RAI addebitato (€)", value=float(getattr(b, "canone_rai_attuale", 0.0)))
        tot_attuale = st.number_input("Totale bolletta attuale (€)", value=float(b.totale_bolletta_attuale))

    with c3:
        st.markdown(f"**Offerta Proposta: {c.nome_offerta}**")
        tipo_prezzo = st.selectbox("Tipo Tariffa CTE", ["Fisso", "Indicizzato"], index=0 if c.tipo_prezzo.lower() == "fisso" else 1)
        val_default_indice = float(b.indice_pun_psv_periodo) if getattr(b, "indice_pun_psv_periodo", 0) > 0 else (pun_f0 if tipologia == "Luce" else psv_mese)
        indice_applicato = st.number_input(
            f"Indice {'PUN' if tipologia == 'Luce' else 'PSV'} del periodo (€/{'kWh' if tipologia == 'Luce' else 'Smc'})",
            value=val_default_indice,
            format="%.4f",
            help="Estratto automaticamente per il mese della bolletta; modificabile."
        )
        prezzo_cte = st.number_input("Prezzo Fisso o Spread CTE (€/kWh o €/Smc)", value=float(c.prezzo_f0_o_smc), format="%.4f")
        quota_fissa_anno = st.number_input("Commercializzazione CTE (€/anno)", value=float(c.quota_fissa_annua))
        if tipologia == "Luce":
            dispacciamento_sim = st.number_input(
                "Dispacciamento ARERA / CTE (€/kWh)",
                value=float(dispacciamento),
                format="%.4f",
                help="Corrispettivo dispacciamento ARERA/Terna applicato nella simulazione (metti 0 se già incluso nel prezzo CTE)."
            )
            perdite = st.checkbox("Perdite di rete già incluse nella CTE", value=c.perdite_rete_incluse)
        else:
            dispacciamento_sim = 0.0
            perdite = True
        tipo_sconto = st.selectbox("Tipo Sconto Manuale", ["Nessuno", "Importo fisso nel periodo (€)", "Sconto mensile (€/mese)", "Sconto % sulla Materia Energia/Gas"])
        valore_sconto = st.number_input("Valore Sconto (€ o %)", value=0.0, step=1.0, min_value=0.0) if tipo_sconto != "Nessuno" else 0.0

    st.markdown("**Dettaglio Economico e Condizioni Contrattuali CTE (Modificabili - verranno stampate sul PDF)**")
    unita_cte = "kWh" if tipologia == "Luce" else "Smc"
    indice_rif = f"PUN {indice_applicato:.4f}" if tipologia == "Luce" else f"PSV {indice_applicato:.4f}"
    nota_perdite = ""
    if tipologia == "Luce":
        nota_perdite = " (perdite di rete incluse)" if perdite else " + perdite di rete (10%)"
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
        "🔒 Mantieni Trasporto, Oneri di Sistema e Accise identici alla bolletta attuale (Consigliato: sono tariffe regolamentate ARERA/Stato)",
        value=True
    )

    if tipologia == "Luce":
        prezzo_effettivo = prezzo_cte if tipo_prezzo == "Fisso" else (indice_applicato + prezzo_cte)
        moltiplicatore_perdite = 1.0 if perdite else 1.10
        materia_energia = (consumo * prezzo_effettivo * moltiplicatore_perdite) + (consumo * dispacciamento_sim) + ((quota_fissa_anno / 12.0) * mesi)

        if mantieni_arera and (att_trasporto + att_oneri + att_accise) > 0:
            trasporto = att_trasporto
            oneri = att_oneri
            accise = att_accise
        else:
            trasporto = (consumo * trasporto_var_luce) + (potenza * trasporto_pot_luce * mesi) + (trasporto_fissa_luce * mesi)
            oneri = consumo * oneri_luce
            kwh_esenti = (150.0 * mesi) if (residente and potenza <= 3.0) else 0.0
            accise = max(0.0, consumo - kwh_esenti) * 0.0227

        if tipo_sconto == "Importo fisso nel periodo (€)":
            sconto_manuale = valore_sconto
        elif tipo_sconto == "Sconto mensile (€/mese)":
            sconto_manuale = valore_sconto * mesi
        elif tipo_sconto == "Sconto % sulla Materia Energia/Gas":
            sconto_manuale = materia_energia * (valore_sconto / 100.0)
        else:
            sconto_manuale = 0.0
        imponibile = max(0.0, materia_energia - sconto_manuale + trasporto + oneri + accise)
        base_iva_att = att_materia + att_trasporto + att_oneri + att_accise
        aliquota_iva = (att_iva / base_iva_att) if (att_iva > 0 and base_iva_att > 0) else (0.10 if "domestico" in b.uso.lower() else 0.22)
        iva = imponibile * aliquota_iva
        canone_sim = att_canone_rai
        totale_simulato = imponibile + iva + canone_sim
    else:
        prezzo_effettivo = prezzo_cte if tipo_prezzo == "Fisso" else (indice_applicato + prezzo_cte)
        materia_energia = (consumo * prezzo_effettivo) + ((quota_fissa_anno / 12.0) * mesi)

        if mantieni_arera and (att_trasporto + att_oneri + att_accise) > 0:
            trasporto = att_trasporto
            oneri = att_oneri
            accise = att_accise
        else:
            trasporto = (consumo * trasporto_var_gas) + (trasporto_fissa_gas * mesi)
            oneri = consumo * oneri_gas
            accise = (consumo * 0.044) + (consumo * AMBITI_GAS[ambito_scelto]["addizionale_reg"])

        if tipo_sconto == "Importo fisso nel periodo (€)":
            sconto_manuale = valore_sconto
        elif tipo_sconto == "Sconto mensile (€/mese)":
            sconto_manuale = valore_sconto * mesi
        elif tipo_sconto == "Sconto % sulla Materia Energia/Gas":
            sconto_manuale = materia_energia * (valore_sconto / 100.0)
        else:
            sconto_manuale = 0.0
        imponibile = max(0.0, materia_energia - sconto_manuale + trasporto + oneri + accise)
        base_iva_att = att_materia + att_trasporto + att_oneri + att_accise
        aliquota_iva = (att_iva / base_iva_att) if (att_iva > 0 and base_iva_att > 0) else 0.10
        iva = imponibile * aliquota_iva
        canone_sim = att_canone_rai
        totale_simulato = imponibile + iva + canone_sim

    differenza_periodo = totale_simulato - tot_attuale
    risparmio_mensile = (-differenza_periodo / mesi) if mesi > 0 else 0.0
    risparmio_annuo = risparmio_mensile * 12.0

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Bolletta Attuale", f"{tot_attuale:.2f} €")
    m2.metric("Bolletta Simulata", f"{totale_simulato:.2f} €", delta=f"{differenza_periodo:+.2f} €", delta_color="inverse")
    m3.metric("Risparmio Mensile", f"{risparmio_mensile:+.2f} €/mese")
    m4.metric("Risparmio Annuale", f"{risparmio_annuo:+.2f} €/anno")

    tabella_voci = [
        {"Voce": "Spesa Materia Energia / Gas", "Attuale": att_materia, "Simulata": materia_energia, "Differenza": materia_energia - att_materia},
    ]
    if sconto_manuale > 0:
        tabella_voci.append({"Voce": "Sconto / Bonus Applicato", "Attuale": 0.0, "Simulata": -sconto_manuale, "Differenza": -sconto_manuale})
    tabella_voci.extend([
        {"Voce": "Trasporto e Gestione Contatore", "Attuale": att_trasporto, "Simulata": trasporto, "Differenza": trasporto - att_trasporto},
        {"Voce": "Oneri di Sistema", "Attuale": att_oneri, "Simulata": oneri, "Differenza": oneri - att_oneri},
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
        "indirizzo": indirizzo_fornitura,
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

    st.download_button(
        label="🖨️ Scarica Simulazione Comparativa in PDF",
        data=pdf_bytes,
        file_name=nome_file_pdf,
        mime="application/pdf",
        type="primary",
    )
elif not api_key:
    st.info("👈 Inserisci la tua Gemini API Key nella barra laterale a sinistra per iniziare.")
