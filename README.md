# Greek Book Corrector (Streamlit App)

Αυτός ο φάκελος είναι **αυτόνομος** και έτοιμος για ανέβασμα στο **Streamlit Community Cloud** ή για τοπική εκτέλεση.

## Περιεχόμενα
- `app.py` — Το web UI (1–10 `.txt` αρχεία, κουμπί **Process**, live πρόοδος, λήψη σε `.zip` ή μεμονωμένα αρχεία)
- `fix_greek_book.py` — Η μηχανή διόρθωσης
- `dictionaries/` — Τα αρχεία λεξικού `el_GR.dic` και `el_GR.aff`
- `requirements.txt` — Οι βιβλιοθήκες Python (`streamlit`, `regex`, `spylls`)
- `.streamlit/config.toml` — Ρυθμίσεις server (όριο 25 MB ανά αρχείο)

## Τοπική δοκιμή
```powershell
pip install -r requirements.txt
streamlit run app.py
```

## Ανέβασμα στο Streamlit Community Cloud (δωρεάν)
1. Ανεβάστε τα περιεχόμενα του φακέλου `streamlit/` σε ένα repository στο GitHub.
2. Μπείτε στο [share.streamlit.io](https://share.streamlit.io) και πατήστε **New app**.
3. Επιλέξτε το repository, branch (`main`) και **Main file path**: `app.py`, και πατήστε **Deploy**.
