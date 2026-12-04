"""Streamlit Web App for Offline Greek Polytonic-to-Monotonic & OCR/Spell Correction."""

from __future__ import annotations

import csv
import io
import time
import zipfile
from pathlib import Path

import streamlit as st

from fix_greek_book import ChangeRecord, GreekBookCorrector, format_duration

MAX_FILES = 10
APP_DIR = Path(__file__).resolve().parent
DICT_DIR = APP_DIR / "dictionaries"


@st.cache_resource(show_spinner="Φόρτωση ελληνικού λεξικού (el_GR)...")
def load_corrector(strip_page_numbers: bool) -> GreekBookCorrector:
    """Load and cache the dictionary engine once across sessions."""
    return GreekBookCorrector(
        dict_dir=DICT_DIR,
        strip_page_numbers=strip_page_numbers,
    )


def decode_uploaded_bytes(raw_bytes: bytes, filename: str) -> tuple[str, str, str]:
    """Decode uploaded .txt bytes using UTF-8, UTF-8-SIG, or Windows-1253 fallback."""
    newline = "\r\n" if b"\r\n" in raw_bytes else "\n"
    for encoding in ("utf-8", "utf-8-sig", "cp1253"):
        try:
            text = raw_bytes.decode(encoding)
            if encoding == "utf-8" and text.startswith("\ufeff"):
                text = text.lstrip("\ufeff")
                return text, "utf-8-sig", newline
            return text, encoding, newline
        except UnicodeDecodeError:
            continue
    raise ValueError(
        f"Μη υποστηριζόμενη κωδικοποίηση για το αρχείο '{filename}'. "
        "Αναμένεται UTF-8, UTF-8-SIG ή Windows-1253."
    )


def records_to_csv_bytes(records: list[ChangeRecord]) -> bytes:
    """Serialize change records to UTF-8 BOM CSV bytes for Excel compatibility."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["line_number", "original_token", "replacement_token", "status"])
    for rec in records:
        writer.writerow(
            [rec.line_number, rec.original_token, rec.replacement_token, rec.status]
        )
    return buf.getvalue().encode("utf-8-sig")


def main() -> None:
    st.set_page_config(
        page_title="Διόρθωση Ελληνικών Βιβλίων (.txt)",
        page_icon="📘",
        layout="centered",
    )

    st.title("📘 Διόρθωση Ελληνικών Βιβλίων (.txt)")
    st.markdown(
        "Ανεβάστε **από 1 έως 10 αρχεία `.txt`** (πολυτονικό ή/και OCR), πατήστε **Process** "
        "και κατεβάστε τα διορθωμένα αρχεία σε μονοτονικό."
    )

    with st.sidebar:
        st.header("Ρυθμίσεις")
        include_report = st.checkbox(
            "Συμπερίληψη αναφοράς αλλαγών (_report.csv)",
            value=True,
            help="Δημιουργεί CSV με όλες τις διορθώσεις και τις αμφίβολες λέξεις (συμβατό με Excel).",
        )
        strip_page_numbers = st.checkbox(
            "Αφαίρεση αριθμών σελίδας",
            value=False,
            help="Αφαιρεί γραμμές που περιέχουν μόνο τον αριθμό σελίδας.",
        )

    uploaded_files = st.file_uploader(
        "Επιλέξτε ή σύρετε 1 έως 10 αρχεία .txt",
        type=["txt"],
        accept_multiple_files=True,
    )

    if not uploaded_files:
        st.info("Ανεβάστε τουλάχιστον 1 αρχείο `.txt` για να ξεκινήσετε.")
        return

    file_count = len(uploaded_files)
    if file_count > MAX_FILES:
        st.error(
            f"Έχετε ανεβάσει {file_count} αρχεία. Το μέγιστο όριο είναι {MAX_FILES} αρχεία ανά εκτέλεση."
        )
        return

    st.caption(f"Επιλεγμένα αρχεία: **{file_count} / {MAX_FILES}**")

    if st.button("Process", type="primary", use_container_width=True):
        corrector = load_corrector(strip_page_numbers=strip_page_numbers)

        total_start = time.perf_counter()
        progress_bar = st.progress(0, text="Προετοιμασία...")
        status_text = st.empty()

        results: list[dict] = []
        errors: list[str] = []

        for idx, uploaded in enumerate(uploaded_files, start=1):
            book_start = time.perf_counter()
            raw_bytes = uploaded.getvalue()
            stem = Path(uploaded.name).stem

            def on_line_progress(current_line: int, total_lines: int) -> None:
                if total_lines <= 0:
                    return
                file_frac = current_line / total_lines
                overall_frac = ((idx - 1) + file_frac) / file_count
                pct = int(overall_frac * 100)
                book_pct = file_frac * 100.0
                elapsed_total = time.perf_counter() - total_start
                progress_bar.progress(
                    min(100, pct),
                    text=(
                        f"Αρχείο {idx}/{file_count}: {uploaded.name} "
                        f"({book_pct:.0f}%) | Συνολικός χρόνος: {format_duration(elapsed_total)}"
                    ),
                )

            try:
                text, detected_enc, detected_nl = decode_uploaded_bytes(
                    raw_bytes, uploaded.name
                )
                if not text.strip():
                    errors.append(f"Το αρχείο '{uploaded.name}' είναι κενό και παραλείφθηκε.")
                    continue

                status_text.caption(f"Επεξεργασία `{uploaded.name}`...")
                corrected_text, records, stats = corrector.process_text(
                    text, progress_callback=on_line_progress
                )

                normalized_output = corrected_text.replace("\r\n", "\n")
                if detected_nl == "\r\n":
                    normalized_output = normalized_output.replace("\n", "\r\n")

                out_txt_bytes = normalized_output.encode("utf-8")
                out_csv_bytes = (
                    records_to_csv_bytes(records) if include_report else None
                )
                book_elapsed = time.perf_counter() - book_start

                results.append(
                    {
                        "source_name": uploaded.name,
                        "out_txt_name": f"{stem}_corrected.txt",
                        "out_txt_bytes": out_txt_bytes,
                        "out_csv_name": f"{stem}_report.csv",
                        "out_csv_bytes": out_csv_bytes,
                        "encoding": detected_enc,
                        "stats": stats,
                        "elapsed": book_elapsed,
                    }
                )
            except Exception as exc:
                errors.append(f"Σφάλμα στο '{uploaded.name}': {exc}")

        total_elapsed = time.perf_counter() - total_start
        progress_bar.progress(
            100,
            text=f"Ολοκληρώθηκε σε {format_duration(total_elapsed)}!",
        )
        status_text.empty()

        zip_buf = io.BytesIO()
        with zipfile.ZipFile(zip_buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for item in results:
                zf.writestr(item["out_txt_name"], item["out_txt_bytes"])
                if item["out_csv_bytes"] is not None:
                    zf.writestr(item["out_csv_name"], item["out_csv_bytes"])

        st.session_state["last_results"] = results
        st.session_state["last_errors"] = errors
        st.session_state["last_zip"] = zip_buf.getvalue()
        st.session_state["last_total_elapsed"] = total_elapsed

    if "last_results" in st.session_state:
        results = st.session_state["last_results"]
        errors = st.session_state["last_errors"]
        total_elapsed = st.session_state["last_total_elapsed"]

        for err in errors:
            st.warning(err)

        if results:
            st.success(
                f"Ολοκληρώθηκε η επεξεργασία **{len(results)}** αρχείου/ων σε **{format_duration(total_elapsed)}**."
            )

            st.download_button(
                label=f"⬇️ Κατέβασμα όλων σε ZIP ({len(results)} αρχεία)",
                data=st.session_state["last_zip"],
                file_name="books_corrected.zip",
                mime="application/zip",
                type="primary",
                use_container_width=True,
            )

            st.divider()
            st.subheader("Αποτελέσματα ανά αρχείο")

            for i, item in enumerate(results):
                stats = item["stats"]
                with st.expander(
                    f"📄 {item['source_name']} → {item['out_txt_name']} ({format_duration(item['elapsed'])})",
                    expanded=(len(results) == 1),
                ):
                    c1, c2, c3, c4 = st.columns(4)
                    c1.metric("Λέξεις", f"{stats.total_greek_words:,}")
                    c2.metric("Πολυτονικό", f"{stats.polytonic_conversions:,}")
                    c3.metric("Διορθώσεις", f"{stats.auto_corrections:,}")
                    c4.metric("Αμφίβολες", f"{stats.ambiguous_skipped:,}")

                    dl_col1, dl_col2 = st.columns(2)
                    dl_col1.download_button(
                        label=f"⬇️ {item['out_txt_name']}",
                        data=item["out_txt_bytes"],
                        file_name=item["out_txt_name"],
                        mime="text/plain",
                        key=f"dl_txt_{i}_{item['out_txt_name']}",
                        use_container_width=True,
                    )
                    if item["out_csv_bytes"] is not None:
                        dl_col2.download_button(
                            label=f"📊 {item['out_csv_name']}",
                            data=item["out_csv_bytes"],
                            file_name=item["out_csv_name"],
                            mime="text/csv",
                            key=f"dl_csv_{i}_{item['out_csv_name']}",
                            use_container_width=True,
                        )


if __name__ == "__main__":
    main()
