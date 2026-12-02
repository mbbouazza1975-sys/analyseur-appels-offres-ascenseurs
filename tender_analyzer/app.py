# -*- coding: utf-8 -*-
"""Interface graphique de l'analyseur d'appels d'offres ascenseurs (PySide6). 100 % hors ligne, sans IA."""
from __future__ import annotations

import datetime as dt
import html
import sys
import traceback
from pathlib import Path

import pymupdf
from PySide6.QtCore import Qt, QThread, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QFont, QGuiApplication, QImage, QPainter, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QDialog, QFileDialog, QHBoxLayout, QHeaderView,
                               QLabel, QLineEdit, QListWidget, QMainWindow, QMessageBox, QProgressBar, QPushButton,
                               QScrollArea, QSplitter, QStyle, QSystemTrayIcon, QTableWidget, QTableWidgetItem,
                               QTabWidget, QTextBrowser, QTextEdit, QVBoxLayout, QWidget, QCheckBox)

from . import __version__
from .dossier import analyser_dossier, date_limite, fichiers_a_analyser
from .export_excel import exporter_excel
from .export_html import exporter_html
from .extraction import dossier_application, extraire, trouver_tessdata
from .moteur import CATEGORIES, NIVEAUX, Analyse, Resultat, analyser_documents, decouper_phrases, email_questions, norm

TITRE = "ANALYSEUR D'APPELS D'OFFRES ASCENSEURS"
BLEU = "#1F3864"
COUL_NIVEAU = {"CRITIQUE": "#F8CBAD", "ÉLEVÉ": "#FCE4D6", "MOYEN": "#FFF2CC", "FAIBLE": "#E2EFDA", "INFO": "#FFFFFF"}
COUL_STATUT = {"TROUVÉ": "#C6EFCE", "À CONFIRMER": "#FFEB9C", "NON TROUVÉ": "#FFC7CE"}

STYLE = f"""
QMainWindow, QWidget {{ font-family: 'Segoe UI'; font-size: 10pt; }}
QPushButton {{ background: {BLEU}; color: white; border: none; padding: 7px 14px; border-radius: 4px; }}
QPushButton:hover {{ background: #2E5597; }}
QPushButton:disabled {{ background: #9AA5B8; }}
QPushButton#analyser {{ background: #C00000; font-size: 12pt; font-weight: bold; padding: 10px; }}
QPushButton#analyser:hover {{ background: #E00000; }}
QPushButton#dossier {{ background: #990F3D; font-size: 12pt; font-weight: bold; padding: 12px; }}
QPushButton#dossier:hover {{ background: #B5194F; }}
QPushButton#secondaire {{ background: #E7ECF5; color: {BLEU}; }}
QTabBar::tab {{ padding: 7px 12px; }}
QTabBar::tab:selected {{ background: {BLEU}; color: white; }}
QHeaderView::section {{ background: {BLEU}; color: white; padding: 4px; border: none; }}
QListWidget {{ border: 2px dashed #9AA5B8; border-radius: 6px; }}
"""


# ============================================================ travail en arrière-plan
class Travailleur(QThread):
    progression = Signal(int, int, str)
    termine = Signal(object)
    erreur = Signal(str)

    def __init__(self, fichiers: list[Path], tessdata: str | None):
        super().__init__()
        self.fichiers, self.tessdata = fichiers, tessdata

    def run(self):
        try:
            docs = []
            for i, f in enumerate(self.fichiers, 1):
                self.progression.emit(i - 1, len(self.fichiers) + 1, f"Lecture : {f.name}")
                docs.append(extraire(f, self.tessdata))
            self.progression.emit(len(self.fichiers), len(self.fichiers) + 1, "Analyse par règles…")
            self.termine.emit(analyser_documents(docs))
        except Exception:  # noqa: BLE001
            self.erreur.emit(traceback.format_exc())


class TravailleurDossier(QThread):
    """Analyse d'un dossier complet + enregistrement automatique des rapports Excel et HTML dans ce dossier."""
    progression = Signal(int, int, str)
    termine = Signal(object)   # (Analyse, chemin_xlsx, chemin_html)
    erreur = Signal(str)

    def __init__(self, dossier: Path, fichiers: list[Path], tessdata: str | None):
        super().__init__()
        self.dossier, self.fichiers, self.tessdata = dossier, fichiers, tessdata

    def run(self):
        try:
            res = analyser_dossier(self.dossier, tessdata=self.tessdata, fichiers=self.fichiers,
                                   progression=lambda i, n, t: self.progression.emit(i, n, t))
            self.termine.emit(res)
        except PermissionError as e:
            self.erreur.emit("Impossible d'enregistrer le rapport dans le dossier (fichier ouvert dans Excel "
                             f"ou dossier en lecture seule) :\n{e}")
        except Exception:  # noqa: BLE001
            self.erreur.emit(traceback.format_exc())


# ============================================================ liste de fichiers (glisser-déposer)
class ListeFichiers(QListWidget):
    def __init__(self):
        super().__init__()
        self.setAcceptDrops(True)
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.chemins: list[Path] = []

    def ajouter(self, chemins: list[str]):
        for f in fichiers_a_analyser(chemins):   # formats pris en charge, sous-dossiers, rapports exclus
            if f not in self.chemins:
                self.chemins.append(f)
                self.addItem(f"{f.name}    —    {f.parent}")

    def retirer_selection(self):
        for item in sorted(self.selectedItems(), key=lambda it: self.row(it), reverse=True):
            i = self.row(item)
            self.takeItem(i)
            del self.chemins[i]

    def vider(self):
        self.clear()
        self.chemins = []

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dragMoveEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        self.ajouter([u.toLocalFile() for u in e.mimeData().urls()])
        e.acceptProposedAction()

    def paintEvent(self, e):
        super().paintEvent(e)
        if self.count() == 0:
            p = QPainter(self.viewport())
            p.setPen(QColor("#7F7F7F"))
            p.drawText(self.viewport().rect(), Qt.AlignCenter | Qt.TextWordWrap,
                       "Glissez-déposez ici les documents\nde l'appel d'offres\n(PDF, Word, Excel, texte, images)\n\n"
                       "ou un dossier complet")


# ============================================================ visionneuse de page
class Visionneuse(QDialog):
    def __init__(self, parent, r: Resultat):
        super().__init__(parent)
        self.r = r
        self.setWindowTitle(f"{r.fichier} — {r.localisation}")
        self.resize(1000, 900)
        lay = QVBoxLayout(self)
        info = QLabel(f"<b>{html.escape(r.element)}</b> : {html.escape(r.valeur)}   "
                      f"<span style='background:{COUL_STATUT.get(r.statut, '#fff')}'>&nbsp;{r.statut}&nbsp;</span>"
                      f"<br><i>{html.escape(r.remarque)}</i>")
        info.setWordWrap(True)
        lay.addWidget(info)
        self.zone = QScrollArea()
        self.zone.setWidgetResizable(True)
        lay.addWidget(self.zone, 1)
        nav = QHBoxLayout()
        self.b_prec, self.b_suiv = QPushButton("◀ Page précédente"), QPushButton("Page suivante ▶")
        self.lbl_page = QLabel()
        nav.addWidget(self.b_prec)
        nav.addWidget(self.lbl_page, 1, Qt.AlignCenter)
        nav.addWidget(self.b_suiv)
        lay.addLayout(nav)
        ext = QTextEdit()
        ext.setReadOnly(True)
        ext.setMaximumHeight(160)
        ext.setPlainText("EXTRAIT ORIGINAL :\n" + r.extrait)
        lay.addWidget(ext)
        self.b_prec.clicked.connect(lambda: self.afficher(self.page - 1))
        self.b_suiv.clicked.connect(lambda: self.afficher(self.page + 1))
        self.pdf = None
        if r.est_pdf and r.chemin and Path(r.chemin).exists():
            self.pdf = pymupdf.open(r.chemin)  # lecture seule, jamais enregistré
            self.afficher(max(r.page, 1))
        else:
            self.b_prec.hide()
            self.b_suiv.hide()
            self.afficher_texte()

    def _rectangles(self, page):
        rects = []
        cibles = [self.r.surligner]
        coeur = self.r.extrait.split("»» ", 1)[-1].split(" ««", 1)[0]
        cibles += [coeur[:60], coeur[:35]]
        for c in cibles:
            c = (c or "").strip()
            if len(c) < 3:
                continue
            try:
                rects = page.search_for(c)
            except Exception:  # noqa: BLE001
                rects = []
            if rects:
                break
        return rects

    def afficher(self, n: int):
        if not self.pdf or not 1 <= n <= self.pdf.page_count:
            return
        self.page = n
        page = self.pdf[n - 1]
        zoom = 1.6
        pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom))
        img = QImage(pix.samples, pix.width, pix.height, pix.stride,
                     QImage.Format_RGBA8888 if pix.alpha else QImage.Format_RGB888).copy()
        qpix = QPixmap.fromImage(img)
        if n == self.r.page:
            p = QPainter(qpix)
            for rc in self._rectangles(page):
                p.fillRect(int(rc.x0 * zoom) - 2, int(rc.y0 * zoom) - 2, int(rc.width * zoom) + 4,
                           int(rc.height * zoom) + 4, QColor(255, 230, 0, 110))
            p.end()
        lbl = QLabel()
        lbl.setPixmap(qpix)
        lbl.setAlignment(Qt.AlignHCenter)
        self.zone.setWidget(lbl)
        self.lbl_page.setText(f"Page {n} / {self.pdf.page_count}" + ("   (page du résultat)" if n == self.r.page else ""))

    def afficher_texte(self):
        doc = extraire(Path(self.r.chemin)) if self.r.chemin and Path(self.r.chemin).exists() else None
        texte = ""
        if doc:
            page = next((p for p in doc.pages if p.numero == self.r.page), doc.pages[0] if doc.pages else None)
            texte = page.texte if page else ""
        h = html.escape(texte)
        cible = html.escape((self.r.surligner or "").strip())
        if cible and cible in h:
            h = h.replace(cible, f"<span style='background:#FFE600'>{cible}</span>", 1)
        t = QTextEdit()
        t.setReadOnly(True)
        t.setHtml(f"<pre style='white-space:pre-wrap;font-family:Segoe UI'>{h}</pre>")
        self.zone.setWidget(t)
        self.lbl_page.setText(self.r.localisation)

    def closeEvent(self, e):
        if self.pdf:
            self.pdf.close()
        super().closeEvent(e)


# ============================================================ fenêtre principale
COLONNES = ["Élément", "Valeur", "Statut", "Niveau", "Fichier", "Page", "Extrait original", "Remarque", "Ma note"]


class Fenetre(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"{TITRE} {__version__} — analyse hors ligne des appels d'offres ascenseurs (sans IA)")
        self.resize(1500, 900)
        self.analyse: Analyse | None = None
        self.tessdata = trouver_tessdata()
        self.tables: dict[str, QTableWidget] = {}

        central = QWidget()
        self.setCentralWidget(central)
        racine = QVBoxLayout(central)
        entete = QLabel(f"<span style='font-size:18pt;font-weight:bold;color:{BLEU}'>{TITRE}</span>"
                        "<span style='color:#7F7F7F'>   —   Appels d'offres • Modernisation • Contrats de maintenance"
                        "   —   100 % hors ligne, sans IA</span>")
        racine.addWidget(entete)

        split = QSplitter(Qt.Horizontal)
        racine.addWidget(split, 1)

        # ---- colonne gauche : documents
        gauche = QWidget()
        lg = QVBoxLayout(gauche)
        self.b_dossier = QPushButton("Analyser un dossier…")
        self.b_dossier.setObjectName("dossier")
        self.b_dossier.setToolTip("Choisir le dossier de l'appel d'offres : tous les documents (sous-dossiers compris) "
                                  "sont analysés et les rapports Excel + HTML sont enregistrés dans ce dossier.")
        self.b_dossier.clicked.connect(self.analyser_un_dossier)
        lg.addWidget(self.b_dossier)
        lr = QLabel("<small style='color:#7F7F7F'>Rapports « Rapport analyse - … » enregistrés automatiquement "
                    "dans le dossier choisi.</small>")
        lr.setWordWrap(True)
        lg.addWidget(lr)
        lg.addWidget(QLabel("<b>Ou : documents un par un (glisser-déposer)</b>"))
        self.liste = ListeFichiers()
        lg.addWidget(self.liste, 1)
        bl = QHBoxLayout()
        for txt, fn in (("+ Fichiers", self.choisir_fichiers), ("+ Dossier", self.choisir_dossier)):
            b = QPushButton(txt)
            b.clicked.connect(fn)
            bl.addWidget(b)
        lg.addLayout(bl)
        bl2 = QHBoxLayout()
        for txt, fn in (("Retirer", self.liste.retirer_selection), ("Vider", self.liste.vider)):
            b = QPushButton(txt)
            b.setObjectName("secondaire")
            b.clicked.connect(fn)
            bl2.addWidget(b)
        lg.addLayout(bl2)
        lg.addWidget(QLabel("<b>2. Lancer l'analyse</b>"))
        self.b_analyser = QPushButton("ANALYSER L'APPEL D'OFFRES")
        self.b_analyser.setObjectName("analyser")
        self.b_analyser.clicked.connect(self.lancer)
        lg.addWidget(self.b_analyser)
        self.barre = QProgressBar()
        self.barre.hide()
        lg.addWidget(self.barre)
        self.lbl_prog = QLabel()
        self.lbl_prog.setWordWrap(True)
        self.lbl_prog.hide()
        lg.addWidget(self.lbl_prog)
        lg.addWidget(QLabel("<b>3. Exporter</b>"))
        self.b_excel = QPushButton("Exporter le rapport Excel")
        self.b_excel.clicked.connect(self.exporter)
        self.b_html = QPushButton("Exporter le rapport HTML")
        self.b_html.clicked.connect(self.exporter_page)
        self.b_mail = QPushButton("Copier l'e-mail des questions")
        self.b_mail.clicked.connect(self.copier_email)
        self.b_rapport = QPushButton("Ouvrir le dernier rapport")
        self.b_rapport.setObjectName("secondaire")
        self.b_rapport.clicked.connect(self.ouvrir_rapport)
        for b in (self.b_excel, self.b_html, self.b_mail, self.b_rapport):
            b.setEnabled(False)
            lg.addWidget(b)
        ocr = ("OCR : disponible (PDF scannés lus)" if self.tessdata else
               "OCR : NON installé — les pages scannées seront signalées « NON ANALYSÉE ».")
        lo = QLabel(f"<small style='color:#7F7F7F'>{ocr}<br>Règles : regles.yaml (modifiable)</small>")
        lo.setWordWrap(True)
        lg.addWidget(lo)
        split.addWidget(gauche)

        # ---- colonne droite : résultats
        droite = QWidget()
        ld = QVBoxLayout(droite)
        self.alertes = QLabel("Déposez les documents puis cliquez sur ANALYSER.")
        self.alertes.setWordWrap(True)
        self.alertes.setTextFormat(Qt.RichText)
        self.alertes.setStyleSheet("padding:8px;background:#F2F2F2;border-radius:6px;")
        ld.addWidget(self.alertes)
        filtre = QHBoxLayout()
        self.filtre_txt = QLineEdit()
        self.filtre_txt.setPlaceholderText("Filtrer les résultats affichés (mot, valeur, fichier…)")
        self.filtre_txt.textChanged.connect(self.filtrer)
        self.filtre_imp = QCheckBox("Seulement CRITIQUE / ÉLEVÉ")
        self.filtre_imp.stateChanged.connect(self.filtrer)
        filtre.addWidget(self.filtre_txt, 1)
        filtre.addWidget(self.filtre_imp)
        ld.addLayout(filtre)
        self.onglets = QTabWidget()
        ld.addWidget(self.onglets, 1)
        aide = QLabel("<small>Double-cliquez sur une ligne pour ouvrir la page source avec le passage surligné. "
                      "La colonne « Ma note » est modifiable et reprise dans l'export.</small>")
        ld.addWidget(aide)
        split.addWidget(droite)
        split.setSizes([360, 1140])

        self.resume = QTextBrowser()  # résumé décisionnel : 1er onglet
        self.resume.setOpenLinks(False)
        self.onglets.addTab(self.resume, "Résumé")
        self.t_synthese = self._table(["Rubrique", "Valeur", "Statut", "Source"])
        self.onglets.addTab(self.t_synthese, "Synthèse")
        for cat in CATEGORIES:
            self._onglet_categorie(cat)
        self.t_questions = self._table(["Priorité", "Question proposée", "Raison", "Source", "Risque sans réponse"])
        self.onglets.addTab(self.t_questions, "Questions au client")
        rech = QWidget()
        lr = QVBoxLayout(rech)
        self.rech_txt = QLineEdit()
        self.rech_txt.setPlaceholderText("Recherche plein texte dans tous les documents (Entrée)…")
        self.rech_txt.returnPressed.connect(self.rechercher)
        lr.addWidget(self.rech_txt)
        self.t_rech = self._table(["Fichier", "Page", "Phrase"])
        self.t_rech.cellDoubleClicked.connect(self.ouvrir_recherche)
        lr.addWidget(self.t_rech, 1)
        self.onglets.addTab(rech, "Recherche")
        self.statusBar().showMessage("Prêt — aucune donnée ne quitte cet ordinateur.")
        self.dernier_html: Path | None = None
        self.travail = None
        self.tray = None
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray = QSystemTrayIcon(self.style().standardIcon(QStyle.SP_FileDialogDetailedView), self)
            self.tray.setToolTip(TITRE)
            self.tray.messageClicked.connect(self.ouvrir_rapport)
            self.tray.show()

    def _onglet_categorie(self, cat: str, position: int | None = None) -> QTableWidget:
        t = self._table(COLONNES)
        t.cellDoubleClicked.connect(lambda row, col, t=t: self.ouvrir(t, row))
        t.itemChanged.connect(self.note_modifiee)
        self.tables[cat] = t
        if position is None:
            self.onglets.addTab(t, cat)
        else:
            self.onglets.insertTab(position, t, cat)
        return t

    # ------------------------------------------------------------ helpers tables
    def _table(self, colonnes):
        t = QTableWidget(0, len(colonnes))
        t.setHorizontalHeaderLabels(colonnes)
        t.setWordWrap(True)
        t.setAlternatingRowColors(False)
        t.setSelectionBehavior(QAbstractItemView.SelectRows)
        t.verticalHeader().setVisible(False)
        h = t.horizontalHeader()
        h.setSectionResizeMode(QHeaderView.Interactive)
        h.setStretchLastSection(True)
        return t

    @staticmethod
    def _item(texte, editable=False, fond=None, gras=False):
        it = QTableWidgetItem(str(texte))
        if not editable:
            it.setFlags(it.flags() & ~Qt.ItemIsEditable)
        if fond:
            it.setBackground(QColor(fond))
        if gras:
            f = QFont()
            f.setBold(True)
            it.setFont(f)
        return it

    # ------------------------------------------------------------ actions fichiers
    def choisir_fichiers(self):
        fs, _ = QFileDialog.getOpenFileNames(self, "Choisir les documents", str(Path.home() / "Documents"),
                                             "Documents (*.pdf *.docx *.xlsx *.xlsm *.txt *.csv *.png *.jpg *.jpeg *.tif *.tiff)"
                                             ";;Tous (*.*)")
        self.liste.ajouter(fs)

    def choisir_dossier(self):
        d = QFileDialog.getExistingDirectory(self, "Choisir le dossier de l'appel d'offres", str(Path.home() / "Documents"))
        if d:
            self.liste.ajouter([d])

    # ------------------------------------------------------------ analyse
    def _occupe(self, oui: bool):
        for b in (self.b_analyser, self.b_dossier):
            b.setEnabled(not oui)
        self.barre.setVisible(oui)
        self.lbl_prog.setVisible(oui)
        if oui:
            self.barre.setValue(0)
            self.lbl_prog.setText("Préparation…")

    def lancer(self):
        if self.travail is not None and self.travail.isRunning():
            return
        if not self.liste.chemins:
            QMessageBox.information(self, TITRE, "Ajoutez d'abord les documents de l'appel d'offres.")
            return
        self._occupe(True)
        self.travail = Travailleur(list(self.liste.chemins), self.tessdata)
        self.travail.progression.connect(self.progres)
        self.travail.termine.connect(self.fin_analyse)
        self.travail.erreur.connect(self.echec)
        self.travail.start()

    def analyser_un_dossier(self, dossier: str | None = None):
        if self.travail is not None and self.travail.isRunning():
            return
        if not dossier:
            dossier = QFileDialog.getExistingDirectory(self, "Choisir le dossier de l'appel d'offres",
                                                       str(Path.home() / "Documents"))
        if not dossier:
            return
        d = Path(dossier)
        fichiers = fichiers_a_analyser([d])
        if not fichiers:
            QMessageBox.information(self, TITRE, f"Aucun document pris en charge dans ce dossier :\n{d}\n\n"
                                                 "Formats : PDF, Word, Excel, texte, images.")
            return
        self.liste.vider()
        self.liste.ajouter([str(f) for f in fichiers])
        self._occupe(True)
        self.travail = TravailleurDossier(d, fichiers, self.tessdata)
        self.travail.progression.connect(self.progres)
        self.travail.termine.connect(self.fin_dossier)
        self.travail.erreur.connect(self.echec)
        self.travail.start()

    def progres(self, i, n, txt):
        self.barre.setMaximum(n)
        self.barre.setValue(i)
        self.lbl_prog.setText(txt)
        self.statusBar().showMessage(txt)

    def echec(self, tb):
        self._occupe(False)
        journaliser(tb)
        QMessageBox.critical(self, TITRE, "Erreur pendant l'analyse :\n\n" + tb[-1500:])

    def fin_analyse(self, an: Analyse):
        self._occupe(False)
        self.afficher(an)

    def fin_dossier(self, res):
        an, xlsx, page = res
        self._occupe(False)
        self.afficher(an)
        self.dernier_html = Path(page)
        self.b_rapport.setEnabled(True)
        dl = date_limite(an)
        msg = (f"Analyse terminée : {len(an.resultats)} résultats, date limite {dl or 'non trouvée'}.\n"
               f"Rapport enregistré dans {Path(page).parent}")
        self.statusBar().showMessage(msg.replace("\n", " — "))
        self.notifier(msg, Path(page), Path(xlsx))

    def notifier(self, msg: str, page: Path, xlsx: Path):
        if self.tray is not None and self.tray.supportsMessages():
            self.tray.showMessage(TITRE, msg + "\n(cliquez ici pour ouvrir le rapport)",
                                  QSystemTrayIcon.Information, 15000)
            QApplication.alert(self)
            return
        boite = QMessageBox(QMessageBox.Information, TITRE, msg, parent=self)
        b_page = boite.addButton("Ouvrir le rapport", QMessageBox.AcceptRole)
        b_dos = boite.addButton("Ouvrir le dossier", QMessageBox.ActionRole)
        boite.addButton("Fermer", QMessageBox.RejectRole)
        boite.exec()
        if boite.clickedButton() is b_page:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(page)))
        elif boite.clickedButton() is b_dos:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(page.parent)))

    def ouvrir_rapport(self):
        if self.dernier_html and self.dernier_html.exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.dernier_html)))

    def afficher(self, an: Analyse):
        self.analyse = an
        self.b_excel.setEnabled(True)
        self.b_html.setEnabled(True)
        self.b_mail.setEnabled(True)
        # catégories ajoutées par le moteur : nouvel onglet avant « Questions au client »
        for r in an.resultats:
            if r.categorie not in self.tables:
                self._onglet_categorie(r.categorie, self.onglets.indexOf(self.t_questions))
        # alertes
        lignes = []
        for niv, txt in an.alertes:
            coul = {"CRITIQUE": "#C00000", "ÉLEVÉ": "#C55A11", "MOYEN": "#7F6000"}.get(niv, "#375623")
            lignes.append(f"<span style='color:{coul};font-weight:bold'>■ {niv}</span> &nbsp;{html.escape(txt)}")
        self.alertes.setText("<br>".join(lignes) or "Aucune alerte.")
        self.alertes.setStyleSheet("padding:8px;background:#FFF5F5;border:2px solid #C00000;border-radius:6px;"
                                   if any(n == "CRITIQUE" for n, _ in an.alertes) else
                                   "padding:8px;background:#F2F2F2;border-radius:6px;")
        # résumé décisionnel
        fonds = {"ALERTE": ("#FBE5E5", "#990F3D"), "ATTENTION": ("#FDF0E3", "#8A3D0A"), "OK": ("#E3F2E6", "#1E6B34")}
        lr = ["<h3 style='margin:4px 0 8px'>Résumé décisionnel — faut-il répondre ?</h3>"]
        for titre, par in an.resume_texte:  # le texte rédigé d'abord
            lr.append(f"<p style='font-size:11pt;margin:0 0 8px'><b style='color:#990F3D'>{html.escape(titre)}.</b> "
                      f"{html.escape(par)}</p>")
        lr.append("<table cellspacing='0' cellpadding='6' width='100%' style='font-size:10.5pt'>")
        for rub, txt, sig in an.resume:
            fond, coul = fonds.get(sig, ("#FFFFFF", "#1F2326"))
            lr.append(f"<tr><td width='190' style='background:{fond};color:{coul};font-weight:bold;"
                      f"border-bottom:1px solid #E3E0DC'>{html.escape(rub)}</td>"
                      f"<td style='background:{fond};border-bottom:1px solid #E3E0DC'>{html.escape(txt)}</td></tr>")
        lr.append("</table><p style='color:#7A7F85;font-size:9pt'>Calculé par règles, sans IA, à partir des données "
                  "des onglets suivants : à vérifier avant décision.</p>")
        self.resume.setHtml("".join(lr))
        # synthèse
        t = self.t_synthese
        t.setRowCount(0)
        for rub, val, st, src in an.synthese:
            row = t.rowCount()
            t.insertRow(row)
            t.setItem(row, 0, self._item(rub, gras=True))
            t.setItem(row, 1, self._item(val))
            t.setItem(row, 2, self._item(st, fond=COUL_STATUT.get(st)))
            t.setItem(row, 3, self._item(src))
        t.setColumnWidth(0, 260)
        t.setColumnWidth(1, 560)
        t.setColumnWidth(2, 110)
        t.resizeRowsToContents()
        # catégories
        for cat, t in self.tables.items():
            rs = an.par_categorie(cat)
            t.blockSignals(True)
            t.setRowCount(0)
            for r in rs:
                row = t.rowCount()
                t.insertRow(row)
                vals = [r.element, r.valeur, r.statut, r.niveau, r.fichier, r.localisation, r.extrait, r.remarque, r.note]
                for c, v in enumerate(vals):
                    fond = COUL_STATUT.get(v) if c == 2 else COUL_NIVEAU.get(v) if c == 3 else None
                    it = self._item(v, editable=(c == 8), fond=fond, gras=(c == 0))
                    if c == 0:
                        it.setData(Qt.UserRole, r)
                    t.setItem(row, c, it)
            for c, w in enumerate([230, 260, 105, 85, 190, 80, 520, 260, 200]):
                t.setColumnWidth(c, w)
            t.resizeRowsToContents()
            t.blockSignals(False)
            i = self.onglets.indexOf(t)
            nb_imp = sum(1 for r in rs if r.niveau in ("CRITIQUE", "ÉLEVÉ"))
            self.onglets.setTabText(i, f"{cat} ({len(rs)})" + (" ⚠" if nb_imp and cat not in ("Inventaire",) else ""))
        # questions
        t = self.t_questions
        t.setRowCount(0)
        for q in an.questions:
            row = t.rowCount()
            t.insertRow(row)
            for c, v in enumerate([q.priorite, q.question, q.raison, q.source, q.risque]):
                t.setItem(row, c, self._item(v, fond=COUL_NIVEAU.get(v) if c == 0 else None))
        for c, w in enumerate([90, 560, 280, 240, 260]):
            t.setColumnWidth(c, w)
        t.resizeRowsToContents()
        self.onglets.setTabText(self.onglets.indexOf(t), f"Questions au client ({len(an.questions)})")
        self.onglets.setCurrentIndex(0)
        self.filtrer()
        pna = sum(len(d.pages_non_analysees) for d in an.documents)
        self.statusBar().showMessage(f"Analyse terminée — {len(an.documents)} document(s), {an.nb_phrases} phrases lues, "
                                     f"{len(an.resultats)} résultats, {pna} page(s) non analysée(s).")

    # ------------------------------------------------------------ interactions
    def filtrer(self, *_):
        txt = norm(self.filtre_txt.text().strip())
        imp = self.filtre_imp.isChecked()
        for t in self.tables.values():
            for row in range(t.rowCount()):
                ligne = norm(" ".join(t.item(row, c).text() for c in range(t.columnCount()) if t.item(row, c)))
                niv = t.item(row, 3).text() if t.item(row, 3) else ""
                cache = (txt and txt not in ligne) or (imp and niv not in ("CRITIQUE", "ÉLEVÉ"))
                t.setRowHidden(row, bool(cache))

    def note_modifiee(self, item: QTableWidgetItem):
        if item.column() != 8:
            return
        t = item.tableWidget()
        r = t.item(item.row(), 0).data(Qt.UserRole)
        if r is not None:
            r.note = item.text()

    def ouvrir(self, t: QTableWidget, row: int):
        it = t.item(row, 0)
        r = it.data(Qt.UserRole) if it else None
        if r is not None and r.chemin:
            Visionneuse(self, r).exec()

    def rechercher(self):
        if not self.analyse:
            return
        cible = norm(self.rech_txt.text().strip())
        t = self.t_rech
        t.setRowCount(0)
        if len(cible) < 2:
            return
        self._rech = []
        for d in self.analyse.documents:
            for p in d.pages:
                if not p.analysee:
                    continue
                for ph in decouper_phrases(p.texte):
                    if cible in norm(ph):
                        row = t.rowCount()
                        t.insertRow(row)
                        t.setItem(row, 0, self._item(d.nom))
                        t.setItem(row, 1, self._item(p.label))
                        t.setItem(row, 2, self._item(ph))
                        self._rech.append(Resultat("Recherche", self.rech_txt.text(), "", "", extrait="»» " + ph + " ««",
                                                   fichier=d.nom, chemin=d.chemin, page=p.numero, localisation=p.label,
                                                   est_pdf=p.est_pdf, surligner=self.rech_txt.text()))
        t.setColumnWidth(0, 260)
        t.setColumnWidth(1, 90)
        t.resizeRowsToContents()
        self.statusBar().showMessage(f"{t.rowCount()} phrase(s) trouvée(s).")

    def ouvrir_recherche(self, row, _col):
        if 0 <= row < len(getattr(self, "_rech", [])):
            Visionneuse(self, self._rech[row]).exec()

    def exporter(self):
        if not self.analyse:
            return
        dossier = dossier_application() / "rapports"
        dossier.mkdir(exist_ok=True)
        defaut = dossier / f"Analyse_AO_{dt.datetime.now():%Y-%m-%d_%Hh%M}.xlsx"
        chemin, _ = QFileDialog.getSaveFileName(self, "Enregistrer le rapport Excel", str(defaut), "Excel (*.xlsx)")
        if not chemin:
            return
        try:
            exporter_excel(self.analyse, chemin)
        except PermissionError:
            QMessageBox.warning(self, TITRE, "Impossible d'enregistrer : le fichier est peut-être ouvert dans Excel.")
            return
        if QMessageBox.question(self, TITRE, f"Rapport enregistré :\n{chemin}\n\nL'ouvrir maintenant ?") == QMessageBox.Yes:
            import os
            os.startfile(chemin)  # noqa: S606

    def exporter_page(self):
        if not self.analyse:
            return
        dossier = dossier_application() / "rapports"
        dossier.mkdir(exist_ok=True)
        defaut = dossier / f"Rapport analyse - {dt.datetime.now():%Y-%m-%d_%Hh%M}.html"
        chemin, _ = QFileDialog.getSaveFileName(self, "Enregistrer le rapport HTML", str(defaut), "Page web (*.html)")
        if not chemin:
            return
        try:
            exporter_html(self.analyse, chemin, titre=Path(chemin).stem)
        except OSError as e:
            QMessageBox.warning(self, TITRE, f"Impossible d'enregistrer :\n{e}")
            return
        self.dernier_html = Path(chemin)
        self.b_rapport.setEnabled(True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(chemin))

    def copier_email(self):
        if self.analyse:
            QGuiApplication.clipboard().setText(email_questions(self.analyse))
            QMessageBox.information(self, TITRE, "E-mail des questions copié : collez-le dans Outlook (Ctrl+V).\n"
                                                 "Relisez et retirez les questions inutiles avant envoi.")


# ============================================================ démarrage
def journaliser(texte: str):
    try:
        with open(dossier_application() / "erreurs.log", "a", encoding="utf-8") as f:
            f.write(f"\n=== {dt.datetime.now():%d/%m/%Y %H:%M:%S} ===\n{texte}\n")
    except OSError:
        pass


def main():
    app = QApplication(sys.argv)
    app.setApplicationName(TITRE)
    app.setStyleSheet(STYLE)

    def hook(t, v, tb):
        txt = "".join(traceback.format_exception(t, v, tb))
        journaliser(txt)
        QMessageBox.critical(None, TITRE, "Erreur inattendue (détails dans erreurs.log) :\n\n" + txt[-1200:])

    sys.excepthook = hook
    w = Fenetre()
    w.show()
    if len(sys.argv) > 1:
        w.liste.ajouter(sys.argv[1:])
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
