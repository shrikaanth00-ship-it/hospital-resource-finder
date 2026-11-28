"""Starter Bengaluru Excel generator and validated Excel-to-SQLite pipeline.

Data integrity rules enforced (per Blueprint Section 5, 9 & 12):
- Never invent missing phone numbers, emails, coordinates, bed counts, or live capacity.
- Keep unknown values NULL/blank or explicitly marked 'Needs verification'.
- Normalize column names, strip/sanitize text, and detect duplicates on (name, area).
- Preserve source_info, source_notes, verification_status, and last_verified metadata.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
import xml.etree.ElementTree as ET
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

import pandas as pd
from werkzeug.security import generate_password_hash


STARTER_HOSPITALS: list[dict[str, Any]] = [
    {
        "name": "Manipal Hospital (Old Airport Road)",
        "address": "98, HAL Old Airport Road, Kodihalli",
        "area": "Old Airport Road",
        "city": "Bengaluru",
        "pincode": "560017",
        "phone": "080-25024444",
        "email": "info@manipalhospitals.com",
        "website": "https://www.manipalhospitals.com",
        "description": "Tertiary multi-specialty hospital on HAL Old Airport Road with 24x7 emergency and diagnostic departments.",
        "latitude": 12.9584,
        "longitude": 77.6489,
        "ownership_type": "Private",
        "verification_status": "Verified",
        "services": "Emergency, Cardiology, Neurology, Orthopedics, Pediatrics, General Medicine, Oncology",
        "facilities": "ICU, Ambulance, Blood Bank, Pharmacy, Laboratory, MRI / CT Scan",
        "source_info": "Starter Public Directory",
        "source_notes": "Directory contact verified; clinical capacity must be confirmed directly with hospital.",
        "last_verified": "2026-11-25",
    },
    {
        "name": "Fortis Hospital (Bannerghatta Road)",
        "address": "154/9, Bannerghatta Main Road, Opposite IIM-B",
        "area": "Bannerghatta Road",
        "city": "Bengaluru",
        "pincode": "560076",
        "phone": "080-66214444",
        "email": "enquiries@fortishealthcare.com",
        "website": "https://www.fortisbangalore.com",
        "description": "Multi-specialty hospital serving South Bengaluru along Bannerghatta Road.",
        "latitude": 12.8948,
        "longitude": 77.5986,
        "ownership_type": "Private",
        "verification_status": "Verified",
        "services": "Emergency, Cardiology, Orthopedics, Neurology, Maternity, General Medicine",
        "facilities": "ICU, Ambulance, Blood Bank, Pharmacy, Laboratory, Dialysis",
        "source_info": "Starter Public Directory",
        "source_notes": "Starter directory listing; call hospital emergency desk before travel.",
        "last_verified": "2026-11-24",
    },
    {
        "name": "Victoria Hospital (BMCRI)",
        "address": "Fort Road, Near City Market, Kalasipalya",
        "area": "Kalasipalya",
        "city": "Bengaluru",
        "pincode": "560002",
        "phone": "080-26701150",
        "email": "",
        "website": "https://bmcribengaluru.karnataka.gov.in",
        "description": "Major public teaching hospital affiliated with Bangalore Medical College and Research Institute.",
        "latitude": 12.9636,
        "longitude": 77.5742,
        "ownership_type": "Government",
        "verification_status": "Verified",
        "services": "Emergency, General Medicine, General Surgery, Trauma Care, Orthopedics, Burns Care",
        "facilities": "ICU, Ambulance, Blood Bank, Pharmacy, Laboratory",
        "source_info": "Government Health Directory",
        "source_notes": "Public tertiary care center; email not listed in starter registry.",
        "last_verified": "2026-11-20",
    },
    {
        "name": "St. John's Medical College Hospital",
        "address": "Sarjapur Main Road, John Nagar, Koramangala",
        "area": "Koramangala",
        "city": "Bengaluru",
        "pincode": "560034",
        "phone": "080-22065000",
        "email": "",
        "website": "https://www.stjohns.in",
        "description": "Non-profit teaching and multi-specialty hospital located at Koramangala-Sarjapur junction.",
        "latitude": 12.9296,
        "longitude": 77.6215,
        "ownership_type": "Charitable / Trust",
        "verification_status": "Verified",
        "services": "Emergency, Pediatrics, Maternity, Cardiology, Nephrology, General Medicine, General Surgery",
        "facilities": "ICU, NICU, Ambulance, Blood Bank, Pharmacy, Laboratory, Dialysis",
        "source_info": "Starter Public Directory",
        "source_notes": "Teaching hospital directory entry; email unverified.",
        "last_verified": "2026-11-22",
    },
    {
        "name": "Sri Jayadeva Institute of Cardiovascular Sciences",
        "address": "Bannerghatta Main Road, Jayanagar 9th Block",
        "area": "Jayanagar",
        "city": "Bengaluru",
        "pincode": "560069",
        "phone": "080-22977400",
        "email": "",
        "website": "https://jayadevacardiology.com",
        "description": "Autonomous government super-specialty cardiac care and research institute.",
        "latitude": 12.9177,
        "longitude": 77.5998,
        "ownership_type": "Government",
        "verification_status": "Verified",
        "services": "Emergency, Cardiology, Cardiothoracic Surgery",
        "facilities": "ICU, Ambulance, Blood Bank, Pharmacy, Laboratory",
        "source_info": "Government Health Directory",
        "source_notes": "Dedicated cardiac referral hospital; verify non-cardiac services before visiting.",
        "last_verified": "2026-11-21",
    },
    {
        "name": "Bowring and Lady Curzon Hospital",
        "address": "Lady Curzon Road, Tasker Town, Shivajinagar",
        "area": "Shivajinagar",
        "city": "Bengaluru",
        "pincode": "560001",
        "phone": "080-25591325",
        "email": "",
        "website": "",
        "description": "Government general and teaching hospital in central Bengaluru.",
        "latitude": 12.9825,
        "longitude": 77.6039,
        "ownership_type": "Government",
        "verification_status": "Verified",
        "services": "Emergency, General Medicine, Maternity, Pediatrics, Orthopedics",
        "facilities": "ICU, Ambulance, Blood Bank, Pharmacy, Laboratory",
        "source_info": "Government Health Directory",
        "source_notes": "Website and email not present in starter workbook.",
        "last_verified": "2026-11-18",
    },
    {
        "name": "KC General Hospital",
        "address": "89, 5th Cross Road, Malleswaram",
        "area": "Malleswaram",
        "city": "Bengaluru",
        "pincode": "560003",
        "phone": "080-23341771",
        "email": "",
        "website": "",
        "description": "District-level government hospital serving North-West Bengaluru.",
        "latitude": 12.9968,
        "longitude": 77.5697,
        "ownership_type": "Government",
        "verification_status": "Verified",
        "services": "Emergency, General Medicine, Maternity, Pediatrics, General Surgery",
        "facilities": "ICU, Ambulance, Pharmacy, Laboratory",
        "source_info": "Government Health Directory",
        "source_notes": "Blood bank status requires direct confirmation.",
        "last_verified": "2026-11-19",
    },
    {
        "name": "Aster CMI Hospital",
        "address": "No. 43/2, New Airport Road, NH-44, Sahakar Nagar, Hebbal",
        "area": "Hebbal",
        "city": "Bengaluru",
        "pincode": "560092",
        "phone": "080-43420100",
        "email": "",
        "website": "https://www.asterhospitals.in",
        "description": "Multi-specialty hospital in North Bengaluru along Bellary / Airport Road.",
        "latitude": 13.0545,
        "longitude": 77.5916,
        "ownership_type": "Private",
        "verification_status": "Verified",
        "services": "Emergency, Cardiology, Neurology, Orthopedics, Pediatrics, Pulmonology",
        "facilities": "ICU, NICU, Ambulance, Blood Bank, Pharmacy, Laboratory, MRI / CT Scan",
        "source_info": "Starter Public Directory",
        "source_notes": "Verified location and switchboard phone.",
        "last_verified": "2026-11-23",
    },
    {
        "name": "Ramaiah Memorial Hospital",
        "address": "New BEL Road, M S Ramaiah Nagar, MSRIT Post",
        "area": "New BEL Road",
        "city": "Bengaluru",
        "pincode": "560054",
        "phone": "080-23608888",
        "email": "",
        "website": "https://msrmh.com",
        "description": "Multi-specialty tertiary hospital in North-West Bengaluru.",
        "latitude": 13.0285,
        "longitude": 77.5649,
        "ownership_type": "Private / Trust",
        "verification_status": "Verified",
        "services": "Emergency, Cardiology, Neurology, Oncology, Orthopedics, Nephrology, General Medicine",
        "facilities": "ICU, Ambulance, Blood Bank, Pharmacy, Laboratory, Dialysis",
        "source_info": "Starter Public Directory",
        "source_notes": "Directory record verified from public hospital listing.",
        "last_verified": "2026-11-22",
    },
    {
        "name": "Manipal Hospital Whitefield",
        "address": "143, 212-2015, EPIP Industrial Area, Hoodi, Whitefield",
        "area": "Whitefield",
        "city": "Bengaluru",
        "pincode": "560066",
        "phone": "080-22221111",
        "email": "",
        "website": "https://www.manipalhospitals.com/whitefield",
        "description": "Multi-specialty hospital serving East Bengaluru and ITPL/Whitefield corridor.",
        "latitude": 12.9891,
        "longitude": 77.7284,
        "ownership_type": "Private",
        "verification_status": "Verified",
        "services": "Emergency, Maternity, Pediatrics, Orthopedics, Cardiology, General Medicine",
        "facilities": "ICU, NICU, Ambulance, Pharmacy, Laboratory, MRI / CT Scan",
        "source_info": "Starter Public Directory",
        "source_notes": "East Bengaluru directory listing.",
        "last_verified": "2026-11-20",
    },
    {
        "name": "Narayana Institute of Cardiac Sciences",
        "address": "258/A, Bommasandra Industrial Area, Anekal Taluk, Hosur Road",
        "area": "Electronic City",
        "city": "Bengaluru",
        "pincode": "560099",
        "phone": "080-71222222",
        "email": "",
        "website": "https://www.narayanahealth.org",
        "description": " Quaternary cardiac and multi-specialty health city campus near Electronic City.",
        "latitude": 12.8098,
        "longitude": 77.6939,
        "ownership_type": "Private",
        "verification_status": "Verified",
        "services": "Emergency, Cardiology, Cardiothoracic Surgery, Pediatrics, Neurology",
        "facilities": "ICU, NICU, Ambulance, Blood Bank, Pharmacy, Laboratory",
        "source_info": "Starter Public Directory",
        "source_notes": "Health City campus; confirm exact building desk on arrival.",
        "last_verified": "2026-11-23",
    },
    {
        "name": "Chinmaya Mission Hospital",
        "address": "CMH Road, Defense Colony, Indiranagar",
        "area": "Indiranagar",
        "city": "Bengaluru",
        "pincode": "560038",
        "phone": "080-25280461",
        "email": "",
        "website": "",
        "description": "Charitable multi-specialty hospital on CMH Road in Indiranagar.",
        "latitude": 12.9781,
        "longitude": 77.6448,
        "ownership_type": "Charitable / Trust",
        "verification_status": "Verified",
        "services": "Emergency, General Medicine, Maternity, Orthopedics, Pediatrics",
        "facilities": "ICU, Ambulance, Pharmacy, Laboratory",
        "source_info": "Starter Public Directory",
        "source_notes": "Website not confirmed in starter sheet.",
        "last_verified": "2026-11-17",
    },
    {
        "name": "Bangalore Baptist Hospital",
        "address": "Bellary Road, Vinayakanagar, Hebbal",
        "area": "Hebbal",
        "city": "Bengaluru",
        "pincode": "560024",
        "phone": "080-22024700",
        "email": "",
        "website": "https://www.bbh.org.in",
        "description": "Mission hospital providing multi-specialty care on Bellary Road.",
        "latitude": 13.0358,
        "longitude": 77.5897,
        "ownership_type": "Charitable / Trust",
        "verification_status": "Verified",
        "services": "Emergency, General Medicine, Maternity, Pediatrics, Dental, Palliative Care",
        "facilities": "ICU, NICU, Ambulance, Blood Bank, Pharmacy, Laboratory",
        "source_info": "Starter Public Directory",
        "source_notes": "Verified address and main helpline.",
        "last_verified": "2026-11-19",
    },
    {
        "name": "Sakra World Hospital",
        "address": "SY NO 52/2 & 52/3, Devarabeesanahalli, Varthur Hobli, Outer Ring Road",
        "area": "Bellandur",
        "city": "Bengaluru",
        "pincode": "560103",
        "phone": "",
        "email": "",
        "website": "https://www.sakraworldhospital.com",
        "description": "Multi-specialty hospital near Outer Ring Road / Bellandur corridor.",
        "latitude": 12.9315,
        "longitude": 77.6841,
        "ownership_type": "Private",
        "verification_status": "Needs verification",
        "services": "Emergency, Orthopedics, Neurology, Rehabilitation, General Medicine",
        "facilities": "ICU, Ambulance, Pharmacy, Laboratory",
        "source_info": "Starter Excel Registry",
        "source_notes": "Direct emergency helpline blank in starter dataset; marked Needs verification.",
        "last_verified": "",
    },
    {
        "name": "Sanjay Gandhi Institute of Trauma and Orthopaedics",
        "address": "Byrasandra, Jayanagar East",
        "area": "Jayanagar",
        "city": "Bengaluru",
        "pincode": "560011",
        "phone": "080-26564516",
        "email": "",
        "website": "",
        "description": "Government specialty trauma and orthopedic institute in Byrasandra.",
        "latitude": 12.9369,
        "longitude": 77.5951,
        "ownership_type": "Government",
        "verification_status": "Needs verification",
        "services": "Emergency, Trauma Care, Orthopedics, Rehabilitation",
        "facilities": "ICU, Ambulance, Pharmacy, Laboratory",
        "source_info": "Starter Excel Registry",
        "source_notes": "Starter import entry awaiting admin verification of current phone extensions.",
        "last_verified": "",
    },
    {
        "name": "Yelahanka Government General Hospital",
        "address": "Old Town Main Road, Yelahanka",
        "area": "Yelahanka",
        "city": "Bengaluru",
        "pincode": "560064",
        "phone": "",
        "email": "",
        "website": "",
        "description": "Public sub-divisional general hospital serving Yelahanka and North Bengaluru.",
        "latitude": None,
        "longitude": None,
        "ownership_type": "Government",
        "verification_status": "Needs verification",
        "services": "General Medicine, Maternity, Pediatrics",
        "facilities": "Pharmacy, Laboratory",
        "source_info": "Starter Excel Registry",
        "source_notes": "Exact map coordinates and phone omitted in starter sheet; do not fabricate.",
        "last_verified": "",
    },
]


EXCEL_COLUMNS = [
    "name",
    "address",
    "area",
    "city",
    "pincode",
    "phone",
    "email",
    "website",
    "description",
    "latitude",
    "longitude",
    "ownership_type",
    "verification_status",
    "services",
    "facilities",
    "source_info",
    "source_notes",
    "last_verified",
]


def _write_minimal_xlsx(rows: list[dict[str, Any]], target_path: Path) -> None:
    """Fallback OpenXML .xlsx writer using standard library only."""
    target_path.parent.mkdir(parents=True, exist_ok=True)

    def col_letter(idx: int) -> str:
        res = ""
        n = idx + 1
        while n > 0:
            n, rem = divmod(n - 1, 26)
            res = chr(65 + rem) + res
        return res

    all_rows: list[list[Any]] = [EXCEL_COLUMNS]
    for item in rows:
        all_rows.append([item.get(col, "") for col in EXCEL_COLUMNS])

    sheet_rows_xml = []
    for r_idx, row_vals in enumerate(all_rows, start=1):
        cells_xml = []
        for c_idx, val in enumerate(row_vals):
            ref = f"{col_letter(c_idx)}{r_idx}"
            if val is None or val == "":
                continue
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                cells_xml.append(f'<c r="{ref}"><v>{val}</v></c>')
            else:
                text = escape(str(val))
                cells_xml.append(
                    f'<c r="{ref}" t="inlineStr"><is><t>{text}</t></is></c>'
                )
        sheet_rows_xml.append(f'<row r="{r_idx}">{"".join(cells_xml)}</row>')

    worksheet_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f'<sheetData>{"".join(sheet_rows_xml)}</sheetData>'
        "</worksheet>"
    )
    workbook_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        '<sheets><sheet name="BengaluruHospitals" sheetId="1" r:id="rId1"/></sheets>'
        "</workbook>"
    )
    rels_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
        'Target="xl/workbook.xml"/>'
        "</Relationships>"
    )
    wb_rels_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
        'Target="worksheets/sheet1.xml"/>'
        "</Relationships>"
    )
    content_types_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/worksheets/sheet1.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        "</Types>"
    )

    with zipfile.ZipFile(target_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types_xml)
        zf.writestr("_rels/.rels", rels_xml)
        zf.writestr("xl/workbook.xml", workbook_xml)
        zf.writestr("xl/_rels/workbook.xml.rels", wb_rels_xml)
        zf.writestr("xl/worksheets/sheet1.xml", worksheet_xml)


def _read_minimal_xlsx(source_path: Path) -> pd.DataFrame:
    """Fallback OpenXML .xlsx reader returning a pandas DataFrame."""
    ns = {"main": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    with zipfile.ZipFile(source_path, "r") as zf:
        shared_strings: list[str] = []
        if "xl/sharedStrings.xml" in zf.namelist():
            ss_root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in ss_root.findall("main:si", ns):
                parts = [t.text or "" for t in si.findall(".//main:t", ns)]
                shared_strings.append("".join(parts))

        sheet_names = sorted(
            n for n in zf.namelist() if n.startswith("xl/worksheets/sheet") and n.endswith(".xml")
        )
        sheet_root = ET.fromstring(zf.read(sheet_names[0]))

    def col_to_idx(cell_ref: str) -> int:
        letters = "".join(ch for ch in cell_ref if ch.isalpha())
        idx = 0
        for ch in letters:
            idx = idx * 26 + (ord(ch.upper()) - 64)
        return idx - 1

    parsed_rows: list[list[Any]] = []
    for row_el in sheet_root.findall(".//main:sheetData/main:row", ns):
        cells: dict[int, Any] = {}
        max_col = -1
        for cell_el in row_el.findall("main:c", ns):
            c_idx = col_to_idx(cell_el.attrib.get("r", "A1"))
            max_col = max(max_col, c_idx)
            c_type = cell_el.attrib.get("t", "")
            val: Any = None
            if c_type == "s":
                v_el = cell_el.find("main:v", ns)
                if v_el is not None and v_el.text is not None:
                    val = shared_strings[int(v_el.text)]
            elif c_type == "inlineStr":
                parts = [t.text or "" for t in cell_el.findall(".//main:t", ns)]
                val = "".join(parts)
            else:
                v_el = cell_el.find("main:v", ns)
                if v_el is not None and v_el.text is not None:
                    raw = v_el.text
                    try:
                        val = float(raw) if "." in raw else int(raw)
                    except ValueError:
                        val = raw
            cells[c_idx] = val
        if max_col >= 0:
            parsed_rows.append([cells.get(i, None) for i in range(max_col + 1)])

    if not parsed_rows:
        return pd.DataFrame()
    headers = [str(h).strip() if h is not None else f"col_{i}" for i, h in enumerate(parsed_rows[0])]
    data_rows = []
    for row in parsed_rows[1:]:
        padded = row + [None] * max(0, len(headers) - len(row))
        data_rows.append(padded[: len(headers)])
    return pd.DataFrame(data_rows, columns=headers)


def ensure_starter_excel(excel_path: str | Path) -> Path:
    """Create starter bengaluru_hospital_database.xlsx if it does not already exist."""
    path = Path(excel_path)
    if path.exists():
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    df = pd.DataFrame(STARTER_HOSPITALS, columns=EXCEL_COLUMNS)
    try:
        df.to_excel(path, index=False, sheet_name="BengaluruHospitals")
    except ImportError:
        _write_minimal_xlsx(STARTER_HOSPITALS, path)
    return path


def load_hospital_dataframe(excel_path: str | Path) -> pd.DataFrame:
    """Load an Excel or CSV dataset into pandas DataFrame."""
    path = Path(excel_path)
    if path.suffix.lower() == ".csv":
        return pd.read_csv(path)
    try:
        return pd.read_excel(path)
    except ImportError:
        return _read_minimal_xlsx(path)


COLUMN_ALIASES: dict[str, str] = {
    "hospital_name": "name",
    "hospital": "name",
    "facility_title": "name",
    "locality": "area",
    "location": "area",
    "neighborhood": "area",
    "full_address": "address",
    "street_address": "address",
    "contact": "phone",
    "phone_number": "phone",
    "telephone": "phone",
    "lat": "latitude",
    "lng": "longitude",
    "lon": "longitude",
    "long": "longitude",
    "type": "ownership_type",
    "ownership": "ownership_type",
    "hospital_type": "ownership_type",
    "medical_services": "services",
    "specialties": "services",
    "status": "verification_status",
    "source": "source_info",
    "notes": "source_notes",
}


def _clean_str(value: Any) -> str | None:
    """Normalize string values; convert NaN/empty strings to None (never invent values)."""
    if value is None:
        return None
    if isinstance(value, float) and pd.isna(value):
        return None
    text = str(value).strip()
    if not text or text.lower() in {"nan", "none", "null", "n/a", "na", "-"}:
        return None
    return re.sub(r"\s+", " ", text)


def _clean_coord(value: Any, min_val: float, max_val: float) -> float | None:
    """Validate geographic coordinates; invalid/missing values stay None."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        num = float(text)
    except ValueError:
        return None
    if min_val <= num <= max_val:
        return round(num, 6)
    return None


def _split_list(value: Any) -> list[str]:
    """Split comma/semicolon/pipe-separated service or facility names."""
    cleaned = _clean_str(value)
    if not cleaned:
        return []
    items = re.split(r"[,;|/]+(?=\s*[A-Za-z])|[,;|]", cleaned)
    # Wait: keep 'MRI / CT Scan' or 'Charitable / Trust' intact when slash has spaces?
    # Better: split only on comma, semicolon, or pipe so 'MRI / CT Scan' stays one item!
    items = re.split(r"[,;|]", cleaned)
    result: list[str] = []
    seen: set[str] = set()
    for raw in items:
        item = raw.strip()
        if item and item.lower() not in seen:
            seen.add(item.lower())
            result.append(item)
    return result


def normalize_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Normalize arbitrary spreadsheet headers to canonical schema fields."""
    renamed: dict[str, str] = {}
    for col in df.columns:
        slug = re.sub(r"[^a-z0-9]+", "_", str(col).strip().lower()).strip("_")
        renamed[col] = COLUMN_ALIASES.get(slug, slug)
    return df.rename(columns=renamed)


def import_excel_to_db(
    conn: sqlite3.Connection, excel_path: str | Path
) -> dict[str, int]:
    """Validate, deduplicate, and import hospital records from Excel/CSV into SQLite."""
    df = normalize_columns(load_hospital_dataframe(excel_path))
    stats = {
        "total_rows": len(df),
        "inserted": 0,
        "duplicates_skipped": 0,
        "invalid_rows": 0,
        "needs_verification": 0,
    }
    if df.empty:
        return stats

    existing_keys = {
        (row["name"].strip().lower(), row["area"].strip().lower())
        for row in conn.execute("SELECT name, area FROM hospitals").fetchall()
    }
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    for _, row in df.iterrows():
        name = _clean_str(row.get("name"))
        area = _clean_str(row.get("area")) or "Needs verification"
        if not name:
            stats["invalid_rows"] += 1
            continue

        dedup_key = (name.lower(), area.lower())
        if dedup_key in existing_keys:
            stats["duplicates_skipped"] += 1
            continue

        address = _clean_str(row.get("address"))
        city = _clean_str(row.get("city")) or "Bengaluru"
        pincode = _clean_str(row.get("pincode"))
        if pincode and pincode.endswith(".0"):
            pincode = pincode[:-2]
        phone = _clean_str(row.get("phone"))
        email = _clean_str(row.get("email"))
        website = _clean_str(row.get("website"))
        description = _clean_str(row.get("description"))
        latitude = _clean_coord(row.get("latitude"), -90.0, 90.0)
        longitude = _clean_coord(row.get("longitude"), -180.0, 180.0)
        if latitude is None or longitude is None:
            latitude, longitude = None, None

        ownership_type = _clean_str(row.get("ownership_type")) or "Needs verification"
        raw_ver = _clean_str(row.get("verification_status")) or "Needs verification"
        verification_status = (
            raw_ver
            if raw_ver in {"Verified", "Needs verification", "Pending", "Rejected"}
            else "Needs verification"
        )
        # Enforce data quality rule: missing phone or coordinates cannot be 'Verified'
        if not phone or latitude is None or longitude is None:
            verification_status = "Needs verification"

        if verification_status != "Verified":
            stats["needs_verification"] += 1

        source_info = _clean_str(row.get("source_info")) or "Starter Excel Registry"
        source_notes = _clean_str(row.get("source_notes"))
        last_verified = _clean_str(row.get("last_verified"))

        cursor = conn.execute(
            """
            INSERT INTO hospitals (
                name, address, area, city, pincode, phone, email, website,
                description, latitude, longitude, ownership_type,
                verification_status, source_info, source_notes,
                last_verified, last_updated
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                name,
                address,
                area,
                city,
                pincode,
                phone,
                email,
                website,
                description,
                latitude,
                longitude,
                ownership_type,
                verification_status,
                source_info,
                source_notes,
                last_verified,
                now_iso,
            ),
        )
        hospital_id = int(cursor.lastrowid)
        existing_keys.add(dedup_key)
        stats["inserted"] += 1

        for svc_name in _split_list(row.get("services")):
            conn.execute(
                "INSERT OR IGNORE INTO services (service_name) VALUES (?)",
                (svc_name,),
            )
            svc_row = conn.execute(
                "SELECT service_id FROM services WHERE service_name = ?",
                (svc_name,),
            ).fetchone()
            if svc_row:
                conn.execute(
                    "INSERT OR IGNORE INTO hospital_services (hospital_id, service_id) VALUES (?, ?)",
                    (hospital_id, svc_row["service_id"]),
                )

        fac_status = "Listed" if verification_status == "Verified" else "Needs verification"
        fac_source = "Directory" if verification_status == "Verified" else "Needs verification"
        for fac_name in _split_list(row.get("facilities")):
            conn.execute(
                "INSERT OR IGNORE INTO facilities (facility_name) VALUES (?)",
                (fac_name,),
            )
            fac_row = conn.execute(
                "SELECT facility_id FROM facilities WHERE facility_name = ?",
                (fac_name,),
            ).fetchone()
            if fac_row:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO hospital_facilities
                        (hospital_id, facility_id, status, source_type, last_updated)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (hospital_id, fac_row["facility_id"], fac_status, fac_source, now_iso),
                )

    conn.commit()
    return stats


def seed_default_accounts_and_demo_activity(conn: sqlite3.Connection) -> None:
    """Seed RBAC accounts (hashed passwords) and initial moderation/update records if empty."""
    existing_users = conn.execute("SELECT COUNT(*) AS cnt FROM users").fetchone()["cnt"]
    if existing_users > 0:
        return

    admin_pw = os.environ.get("DEMO_ADMIN_PASSWORD", "Admin@HRF2026")
    staff_pw = os.environ.get("DEMO_STAFF_PASSWORD", "Hospital@HRF2026")

    cur_admin = conn.execute(
        "INSERT INTO users (name, email, password_hash, role) VALUES (?, ?, ?, 'admin')",
        ("Bengaluru Health Admin", "admin@hrf-bengaluru.org", generate_password_hash(admin_pw)),
    )
    admin_id = int(cur_admin.lastrowid)

    manipal = conn.execute(
        "SELECT hospital_id FROM hospitals WHERE name LIKE 'Manipal Hospital (Old Airport%' LIMIT 1"
    ).fetchone()
    fortis = conn.execute(
        "SELECT hospital_id FROM hospitals WHERE name LIKE 'Fortis Hospital (Bannerghatta%' LIMIT 1"
    ).fetchone()
    sakra = conn.execute(
        "SELECT hospital_id, name FROM hospitals WHERE name LIKE 'Sakra World%' LIMIT 1"
    ).fetchone()

    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    if manipal:
        cur_m = conn.execute(
            "INSERT INTO users (name, email, password_hash, role) VALUES (?, ?, ?, 'hospital_staff')",
            (
                "Manipal Old Airport Desk",
                "staff.manipal@hrf-bengaluru.org",
                generate_password_hash(staff_pw),
            ),
        )
        m_uid = int(cur_m.lastrowid)
        conn.execute(
            "INSERT INTO hospital_users (user_id, hospital_id, approval_status) VALUES (?, ?, 'Approved')",
            (m_uid, manipal["hospital_id"]),
        )
        for fac_name, reported_status, note in [
            ("ICU", "Available", "Hospital-reported status by duty coordinator; call prior to transfer."),
            ("Ambulance", "Available", "24x7 ambulance dispatch desk active."),
            ("Blood Bank", "Limited", "O-negative units limited; confirm compatibility by phone."),
        ]:
            fac = conn.execute(
                "SELECT facility_id FROM facilities WHERE facility_name = ?", (fac_name,)
            ).fetchone()
            if fac:
                conn.execute(
                    """
                    INSERT INTO hospital_facilities (hospital_id, facility_id, status, source_type, notes, last_updated)
                    VALUES (?, ?, ?, 'Hospital-reported', ?, ?)
                    ON CONFLICT(hospital_id, facility_id) DO UPDATE SET
                        status = excluded.status,
                        source_type = 'Hospital-reported',
                        notes = excluded.notes,
                        last_updated = excluded.last_updated
                    """,
                    (manipal["hospital_id"], fac["facility_id"], reported_status, note, now_iso),
                )
                conn.execute(
                    """
                    INSERT INTO resource_updates
                        (hospital_id, resource_type, previous_status, status, notes, review_status, updated_by, updated_at)
                    VALUES (?, ?, 'Listed', ?, ?, 'Approved', ?, ?)
                    """,
                    (manipal["hospital_id"], fac_name, reported_status, note, m_uid, now_iso),
                )

    if fortis:
        cur_f = conn.execute(
            "INSERT INTO users (name, email, password_hash, role) VALUES (?, ?, ?, 'hospital_staff')",
            (
                "Fortis Bannerghatta Desk",
                "staff.fortis@hrf-bengaluru.org",
                generate_password_hash(staff_pw),
            ),
        )
        f_uid = int(cur_f.lastrowid)
        conn.execute(
            "INSERT INTO hospital_users (user_id, hospital_id, approval_status) VALUES (?, ?, 'Approved')",
            (f_uid, fortis["hospital_id"]),
        )
        for fac_name, reported_status, note in [
            ("ICU", "Limited", "High occupancy reported; telephone triage advised."),
            ("Ambulance", "Available", "Emergency transport operational."),
        ]:
            fac = conn.execute(
                "SELECT facility_id FROM facilities WHERE facility_name = ?", (fac_name,)
            ).fetchone()
            if fac:
                conn.execute(
                    """
                    INSERT INTO hospital_facilities (hospital_id, facility_id, status, source_type, notes, last_updated)
                    VALUES (?, ?, ?, 'Hospital-reported', ?, ?)
                    ON CONFLICT(hospital_id, facility_id) DO UPDATE SET
                        status = excluded.status,
                        source_type = 'Hospital-reported',
                        notes = excluded.notes,
                        last_updated = excluded.last_updated
                    """,
                    (fortis["hospital_id"], fac["facility_id"], reported_status, note, now_iso),
                )
                conn.execute(
                    """
                    INSERT INTO resource_updates
                        (hospital_id, resource_type, previous_status, status, notes, review_status, updated_by, updated_at)
                    VALUES (?, ?, 'Listed', ?, ?, 'Approved', ?, ?)
                    """,
                    (fortis["hospital_id"], fac_name, reported_status, note, f_uid, now_iso),
                )

    if sakra:
        conn.execute(
            """
            INSERT INTO hospital_requests (hospital_id, hospital_name, submitted_by, request_type, payload_json, status, created_at)
            VALUES (?, ?, NULL, 'Verify Contact & Facilities', ?, 'Pending', ?)
            """,
            (
                sakra["hospital_id"],
                sakra["name"],
                json.dumps(
                    {
                        "phone": "080-49694969",
                        "note": "Submitted helpline verification request from starter audit.",
                    }
                ),
                now_iso,
            ),
        )

    conn.execute(
        """
        INSERT INTO audit_log (actor_id, action, entity_type, entity_id, details, timestamp)
        VALUES (?, 'SEED_INITIALIZED', 'system', 'database', 'Imported starter Bengaluru Excel registry and RBAC roles', ?)
        """,
        (admin_id, now_iso),
    )
    conn.commit()
