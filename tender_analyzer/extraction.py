# -*- coding: utf-8 -*-
"""Extraction du texte des documents, page par page. Aucune IA, aucun réseau.

Les documents originaux sont ouverts en lecture seule et ne sont jamais modifiés.
"""
from __future__ import annotations

import hashlib
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

import pymupdf

EXT_PDF = {".pdf"}
EXT_DOCX = {".docx", ".docm"}
EXT_DOC = {".doc"}
EXT_XLSX = {".xlsx", ".xlsm"}
EXT_TXT = {".txt", ".csv", ".md"}
EXT_IMG = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp"}
EXT_ACCEPTEES = EXT_PDF | EXT_DOCX | EXT_DOC | EXT_XLSX | EXT_TXT | EXT_IMG

STATUT_OK = "OK"
STATUT_OCR = "OK (OCR)"
STATUT_A_OCR = "NON ANALYSÉE – page scannée, OCR indisponible"
STATUT_VIDE = "Page vide"
STATUT_ERREUR = "NON ANALYSÉE – erreur d'extraction"

MIN_CARACTERES = 25  # en dessous : la page est considérée sans texte


@dataclass
class Page:
    fichier: str          # nom du fichier
    chemin: str           # chemin complet
    numero: int           # n° de page PDF (1..n) ou n° de bloc
    label: str            # « p. 3 », « bloc 2 (§ 31-60) », « feuille Métré »
    texte: str
    statut: str
    est_pdf: bool = False
    tableau: list | None = None  # lignes d'un tableur : [(n° de ligne, [cellules, "" si vide])]

    @property
    def analysee(self) -> bool:
        return self.statut in (STATUT_OK, STATUT_OCR)


@dataclass
class DocumentExtrait:
    chemin: str
    nom: str
    type: str
    pages: list[Page] = field(default_factory=list)
    statut: str = "OK"
    erreur: str = ""
    sha256: str = ""
    doublon_de: str = ""

    @property
    def nb_pages(self) -> int:
        return len(self.pages)

    @property
    def pages_non_analysees(self) -> list[Page]:
        return [p for p in self.pages if not p.analysee and p.statut != STATUT_VIDE]


# ---------------------------------------------------------------- OCR (tessdata)
def dossier_application() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent.parent


def trouver_tessdata() -> str | None:
    """Cherche un dossier tessdata contenant fra/nld. PyMuPDF embarque le moteur Tesseract :
    seuls les fichiers de langue sont nécessaires."""
    candidats = [dossier_application() / "tessdata"]
    if getattr(sys, "_MEIPASS", None):
        candidats.append(Path(sys._MEIPASS) / "tessdata")
    if os.environ.get("TESSDATA_PREFIX"):
        candidats.append(Path(os.environ["TESSDATA_PREFIX"]))
    candidats += [Path(r"C:\Program Files\Tesseract-OCR\tessdata"),
                  Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Tesseract-OCR" / "tessdata"]
    for c in candidats:
        if c.is_dir() and (c / "fra.traineddata").exists():
            return str(c)
    return None


def langues_ocr(tessdata: str) -> str:
    langs = [l for l in ("fra", "nld", "eng") if (Path(tessdata) / f"{l}.traineddata").exists()]
    return "+".join(langs) or "fra"


def _ocr_page(page: "pymupdf.Page", tessdata: str) -> str:
    tp = page.get_textpage_ocr(language=langues_ocr(tessdata), dpi=300, full=True, tessdata=tessdata)
    return page.get_text("text", textpage=tp)


# ---------------------------------------------------------------- utilitaires
def sha256_fichier(chemin: Path) -> str:
    h = hashlib.sha256()
    with open(chemin, "rb") as f:
        for bloc in iter(lambda: f.read(1 << 20), b""):
            h.update(bloc)
    return h.hexdigest()


def lister_fichiers(chemins: list[str]) -> list[Path]:
    """Développe les dossiers (récursivement) et garde les extensions acceptées."""
    resultat: list[Path] = []
    for c in chemins:
        p = Path(c)
        if p.is_dir():
            for f in sorted(p.rglob("*")):
                if f.is_file() and not f.name.startswith("~$"):
                    resultat.append(f)
        elif p.is_file():
            resultat.append(p)
    vus, uniques = set(), []
    for f in resultat:
        k = str(f.resolve()).lower()
        if k not in vus:
            vus.add(k)
            uniques.append(f)
    return uniques


# ---------------------------------------------------------------- extracteurs
def _extraire_pdf(doc: DocumentExtrait, tessdata: str | None) -> None:
    with pymupdf.open(doc.chemin) as pdf:
        if pdf.needs_pass:
            doc.statut = "NON ANALYSÉ – PDF protégé par mot de passe"
            return
        for i, page in enumerate(pdf, start=1):
            label = f"p. {i}"
            try:
                texte = page.get_text("text", sort=True)
            except Exception as e:  # noqa: BLE001
                doc.pages.append(Page(doc.nom, doc.chemin, i, label, "", f"{STATUT_ERREUR} ({e})", True))
                continue
            if len(texte.strip()) >= MIN_CARACTERES:
                doc.pages.append(Page(doc.nom, doc.chemin, i, label, texte, STATUT_OK, True))
                continue
            a_du_contenu = bool(page.get_images()) or bool(page.get_drawings())
            if not a_du_contenu and not texte.strip():
                doc.pages.append(Page(doc.nom, doc.chemin, i, label, texte, STATUT_VIDE, True))
                continue
            if tessdata:
                try:
                    texte_ocr = _ocr_page(page, tessdata)
                    statut = STATUT_OCR if len(texte_ocr.strip()) >= MIN_CARACTERES else STATUT_VIDE
                    doc.pages.append(Page(doc.nom, doc.chemin, i, label, texte_ocr, statut, True))
                    continue
                except Exception as e:  # noqa: BLE001
                    doc.pages.append(Page(doc.nom, doc.chemin, i, label, texte, f"{STATUT_ERREUR} OCR ({e})", True))
                    continue
            doc.pages.append(Page(doc.nom, doc.chemin, i, label, texte, STATUT_A_OCR, True))


def _extraire_image(doc: DocumentExtrait, tessdata: str | None) -> None:
    if not tessdata:
        doc.pages.append(Page(doc.nom, doc.chemin, 1, "image", "", STATUT_A_OCR))
        return
    with pymupdf.open(doc.chemin) as img:
        pdfbytes = img.convert_to_pdf()
    with pymupdf.open("pdf", pdfbytes) as pdf:
        texte = _ocr_page(pdf[0], tessdata)
    statut = STATUT_OCR if len(texte.strip()) >= MIN_CARACTERES else STATUT_VIDE
    doc.pages.append(Page(doc.nom, doc.chemin, 1, "image", texte, statut))


def _extraire_docx(doc: DocumentExtrait) -> None:
    import docx  # python-docx
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    d = docx.Document(doc.chemin)
    elements: list[str] = []
    # en-têtes / pieds de page (souvent : référence du marché)
    for s in d.sections:
        for part in (s.header, s.footer):
            t = "\n".join(p.text for p in part.paragraphs if p.text.strip())
            if t and t not in elements:
                elements.append(t)
    for enfant in d.element.body.iterchildren():
        tag = enfant.tag.rsplit("}", 1)[-1]
        if tag == "p":
            t = Paragraph(enfant, d).text
            if t.strip():
                elements.append(t)
        elif tag == "tbl":
            for row in Table(enfant, d).rows:
                cellules, vues = [], set()
                for c in row.cells:
                    ct = c.text.strip()
                    if ct and ct not in vues:
                        vues.add(ct)
                        cellules.append(ct)
                if cellules:
                    elements.append(" | ".join(cellules))
    TAILLE = 30
    for n, debut in enumerate(range(0, max(len(elements), 1), TAILLE), start=1):
        bloc = elements[debut:debut + TAILLE]
        texte = "\n\n".join(bloc)
        label = f"bloc {n} (§ {debut + 1}-{debut + len(bloc)})"
        statut = STATUT_OK if texte.strip() else STATUT_VIDE
        doc.pages.append(Page(doc.nom, doc.chemin, n, label, texte, statut))


def texte_doc_word97(data_word: bytes, data_table: bytes) -> str:
    """Texte d'un .doc Word 97-2003 via la table des pièces (CLX / PlcPcd) — format MS-DOC."""
    import struct
    fc_clx, lcb_clx = struct.unpack_from("<II", data_word, 0x01A2)
    clx = data_table[fc_clx:fc_clx + lcb_clx]
    i = 0
    while i < len(clx) and clx[i] == 0x01:  # Prc (propriétés) : ignorées
        i += 3 + struct.unpack_from("<H", clx, i + 1)[0]
    if i >= len(clx) or clx[i] != 0x02:
        raise ValueError("table des pièces introuvable")
    lcb = struct.unpack_from("<I", clx, i + 1)[0]
    plc = clx[i + 5:i + 5 + lcb]
    n = (lcb - 4) // 12
    cps = struct.unpack_from(f"<{n + 1}I", plc, 0)
    morceaux = []
    for k in range(n):
        fc = struct.unpack_from("<I", plc, (n + 1) * 4 + k * 8 + 2)[0]
        nb = cps[k + 1] - cps[k]
        if fc & 0x40000000:
            debut = (fc & 0x3FFFFFFF) // 2
            morceaux.append(data_word[debut:debut + nb].decode("cp1252", errors="replace"))
        else:
            morceaux.append(data_word[fc:fc + 2 * nb].decode("utf-16-le", errors="replace"))
    return nettoyer_texte_word("".join(morceaux))


def nettoyer_texte_word(t: str) -> str:
    """Caractères spéciaux Word : champs, cellules de tableau, sauts de page, tirets insécables."""
    sortie, pile = [], []  # pile des champs : True = on est dans le code du champ (masqué)
    for c in t:
        if c == "\x13":
            pile.append(True)
            continue
        if c == "\x14":
            if pile:
                pile[-1] = False
            continue
        if c == "\x15":
            if pile:
                pile.pop()
            continue
        if pile and pile[-1]:
            continue
        sortie.append(c)
    t = "".join(sortie)
    t = t.replace("\x07", " | \n").replace("\r", "\n").replace("\x0b", "\n").replace("\x0c", "\n\n")
    t = t.replace("\x1e", "-").replace("\x1f", "").replace("\x01", "").replace("\x08", "").replace("\x02", "")
    t = re.sub(r"(?: \| \n){2,}", " | \n\n", t)
    return t


def _extraire_doc(doc: DocumentExtrait) -> None:
    import struct

    import olefile

    with olefile.OleFileIO(doc.chemin) as ole:
        wd = ole.openstream("WordDocument").read()
        flags = struct.unpack_from("<H", wd, 0x0A)[0]
        if flags & 0x0100:
            doc.statut = "NON ANALYSÉ – document Word protégé par mot de passe"
            return
        table = "1Table" if flags & 0x0200 else "0Table"
        texte = texte_doc_word97(wd, ole.openstream(table).read())
    paragraphes = [p.strip() for p in re.split(r"\n", texte) if p.strip()]
    TAILLE = 30
    for n, debut in enumerate(range(0, max(len(paragraphes), 1), TAILLE), start=1):
        bloc = paragraphes[debut:debut + TAILLE]
        t = "\n\n".join(bloc)
        doc.pages.append(Page(doc.nom, doc.chemin, n, f"bloc {n} (§ {debut + 1}-{debut + len(bloc)})", t,
                              STATUT_OK if t.strip() else STATUT_VIDE))


def _cellule(v) -> str:
    """Valeur de cellule en texte, comme l'affiche le tableur (entiers sans « .0 », dates JJ/MM/AAAA)."""
    import datetime as _dt
    if v is None:
        return ""
    if isinstance(v, _dt.datetime):
        return v.strftime("%d/%m/%Y")
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v).strip()


def _extraire_xlsx(doc: DocumentExtrait) -> None:
    import openpyxl

    wb = openpyxl.load_workbook(doc.chemin, read_only=True, data_only=True)
    n = 0
    try:
        for ws in wb.worksheets:
            lignes, cellules = [], []
            for r, row in enumerate(ws.iter_rows(values_only=True), start=1):
                cel = [_cellule(v) for v in row]
                while cel and not cel[-1]:
                    cel.pop()
                vals = [v for v in cel if v]
                if vals:
                    lignes.append((r, f"L{r} : " + " | ".join(vals) + "."))
                    cellules.append((r, cel))
            for debut in range(0, max(len(lignes), 1), 200):
                n += 1
                bloc = lignes[debut:debut + 200]
                texte = "\n\n".join(t for _, t in bloc)
                plage = f" L{bloc[0][0]}-{bloc[-1][0]}" if bloc else ""
                statut = STATUT_OK if texte.strip() else STATUT_VIDE
                page = Page(doc.nom, doc.chemin, n, f"feuille « {ws.title} »{plage}", texte, statut)
                page.tableau = [c for c in cellules if bloc and bloc[0][0] <= c[0] <= bloc[-1][0]] or None
                doc.pages.append(page)
    finally:
        wb.close()


def _extraire_txt(doc: DocumentExtrait) -> None:
    brut = Path(doc.chemin).read_bytes()
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            texte = brut.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    lignes = texte.splitlines()
    for n, debut in enumerate(range(0, max(len(lignes), 1), 80), start=1):
        bloc = "\n".join(lignes[debut:debut + 80])
        doc.pages.append(Page(doc.nom, doc.chemin, n, f"lignes {debut + 1}-{debut + 80}", bloc,
                              STATUT_OK if bloc.strip() else STATUT_VIDE))


TIRETS = str.maketrans({"­": "-", "‐": "-", "‑": "-", "‒": "-", "−": "-",
                        "ﬁ": "fi", "ﬂ": "fl", " ": " ", " ": " ", " ": " "})


def nettoyer(doc: DocumentExtrait) -> None:
    """Uniformise tirets conditionnels, ligatures et espaces insécables (fréquents dans les PDF)."""
    for p in doc.pages:
        p.texte = p.texte.translate(TIRETS)


def extraire(chemin: Path, tessdata: str | None = None) -> DocumentExtrait:
    ext = chemin.suffix.lower()
    doc = DocumentExtrait(str(chemin), chemin.name, ext.lstrip(".").upper())
    try:
        doc.sha256 = sha256_fichier(chemin)
    except OSError as e:
        doc.statut, doc.erreur = "NON ANALYSÉ – fichier illisible", str(e)
        return doc
    try:
        if ext in EXT_PDF:
            _extraire_pdf(doc, tessdata)
        elif ext in EXT_DOCX:
            _extraire_docx(doc)
        elif ext in EXT_XLSX:
            _extraire_xlsx(doc)
        elif ext in EXT_TXT:
            _extraire_txt(doc)
        elif ext in EXT_IMG:
            _extraire_image(doc, tessdata)
        elif ext == ".doc":
            _extraire_doc(doc)
        elif ext == ".xls":
            doc.statut = "NON ANALYSÉ – ancien format : l'enregistrer en .xlsx"
        else:
            doc.statut = "Ignoré – format non pris en charge"
    except Exception as e:  # noqa: BLE001
        doc.statut, doc.erreur = "NON ANALYSÉ – erreur d'extraction", f"{type(e).__name__}: {e}"
    nettoyer(doc)
    if doc.statut == "OK" and doc.pages and not any(p.analysee for p in doc.pages):
        doc.statut = "NON ANALYSÉ – aucun texte exploitable (scan sans OCR ?)"
    elif doc.statut == "OK" and doc.pages_non_analysees:
        doc.statut = f"PARTIEL – {len(doc.pages_non_analysees)} page(s) non analysée(s)"
    return doc
