"""Interprétation des conventions observées le 31/10/2026 dans les 97 TEI.

Point de remplacement futur : read_corpus(Project) -> Corpus. Le générateur
ne connaît ni lxml, ni les noms des éléments TEI. Aucun fichier source n’est écrit.
Le parcours des structures et l’alignement @corresp reprennent le principe de
outils/tei2html.py, en préservant aussi titres, paragraphes et repères intercalés.
"""
from collections import defaultdict
from html import escape as esc
from pathlib import Path
import re
from urllib.parse import unquote, urlsplit

from lxml import etree as ET

from .model import Corpus, Issue, Row, Unit

T = "{http://www.tei-c.org/ns/1.0}"
NS = {"t": T[1:-1]}
XI = "{http://www.w3.org/2001/XInclude}include"
XID = "{http://www.w3.org/XML/1998/namespace}id"
LANG = "{http://www.w3.org/XML/1998/namespace}lang"
KNOWN = set("text body div p s head trailer note quote title foreign hi milestone pb cb fw lb "
            "sic corr unclear gap choice abbr expan lg l ref seg name num date emph supplied del add "
            "list item orig reg".split())
# Les numéros internes font partie des URL et des sélections déjà enregistrées.
NAMED_PARTS = {
    2: {
        "lp": (1, "Livre introductif"),
        "ni": (2, "De l'état de nature innocente"),
        "nl-l1": (3, "De l'état de nature déchue, livre I"),
        "nl-l2": (4, "De l'état de nature déchue, livre II"),
        "nl-l3": (5, "De l'état de nature déchue, livre III"),
        "nl-l4": (6, "De l'état de nature déchue, livre IV"),
        "np-l1": (7, "De l'état de pure nature, livre I"),
        "np-l2": (8, "De l'état de pure nature, livre II"),
        "np-l3": (9, "De l'état de pure nature, livre III"),
    },
    3: {
        **{f"gc-l{book}": (book, f"De la grâce du Christ Sauveur, livre {roman}")
           for book, roman in enumerate(("I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X"), 1)},
        "pa": (11, "Parallèle et balance de l’erreur des Marseillais"),
    },
}


def tag(e):
    return ET.QName(e).localname if isinstance(e.tag, str) else ""


def safe_http_url(value):
    """URL http(s) absolue, sans caractère de contrôle ; utilisé pour les liens Gallica (@facs)."""
    value = (value or "").strip()
    try:
        url = urlsplit(value)
        url.port
    except ValueError:
        return False
    return bool(url.scheme in ("http", "https") and url.hostname) and not re.search(r"[\s\\\x00-\x1f\x7f]", value)


def content_text(e, *, link_refs=False):
    """Texte sans notes ni repères ; la notice peut conserver les liens TEI."""
    name = tag(e)
    if name in ("note", "pb", "cb", "milestone", "fw"):
        return ""
    if name == "gap":
        return "[…]"
    if name == "choice":
        chosen = next((c for c in e if tag(c) in ("abbr", "sic", "orig")), None)
        if chosen is not None:
            return content_text(chosen, link_refs=link_refs)
    if link_refs and e.tag == T + "ref":
        target = e.get("target", "").strip()
        try:
            url = urlsplit(target)
            url.port  # Valide le port lorsqu’il est fourni.
        except ValueError:
            url = None
        if (url and url.scheme in ("http", "https") and url.hostname
                and not re.search(r"[\s\\\x00-\x1f\x7f]", target)):
            return f'<a href="{esc(target)}" rel="noreferrer">{esc(clean(e) or target)}</a>'
    literal = esc if link_refs else str
    result = literal(e.text or "")
    for ch in e:
        result += content_text(ch, link_refs=link_refs) + literal(ch.tail or "")
    return result


def clean(e, *, link_refs=False):
    return " ".join(content_text(e, link_refs=link_refs).split()) if e is not None else ""


def metadata(root):
    header = root.find(T + "teiHeader")
    if header is None:
        return {}
    def text(path):
        return clean(header.find(path, NS))
    people = header.findall(".//t:respStmt", NS)
    contributors = [f"{clean(p.find(T + 'name'))} — {clean(p.find(T + 'resp'))}" for p in people]
    editor = next((clean(p.find(T + "name")) for p in people
                   if "direction" in clean(p.find(T + "resp")).lower()), "")
    return {"title": text(".//t:titleStmt/t:title"), "author": text(".//t:titleStmt/t:author"),
            "editor": editor, "contributors": contributors,
            "source_edition": text(".//t:sourceDesc"),
            "languages": [e.get("ident") for e in header.findall(".//t:language", NS) if e.get("ident")]}


def unit_identity(value):
    """Lit une identité numérique ou vérifie une partie nommée dans la table."""
    numeric = re.search(r"(?:^|\.)t(\d+)\.l(\d+)\.([sc])(\d+)(?=\.|$)", value)
    if numeric:
        tome, book, kind, number = numeric.groups()
        book = int(book)
        return int(tome), f"l{book}", book, kind, int(number), f"Livre {book}"
    named = re.search(r"(?:^|\.)t(\d+)\.([a-z][a-z0-9]*)(?:\.l(\d+))?\.c(\d+)(?=\.|$)", value)
    if named:
        tome, code, sub_book, number = named.groups()
        tome = int(tome)
        books = NAMED_PARTS.get(tome, {})
        part = code if sub_book is None else f"{code}-l{int(sub_book)}"
        if part not in books:
            if code in books:
                reason = f"la partie « {code} » ne comporte pas de livres"
            elif any(key.startswith(f"{code}-l") for key in books):
                reason = (f"la partie « {code} » exige un numéro de livre" if sub_book is None
                          else f"livre {int(sub_book)} hors table pour la partie « {code} »")
            else:
                reason = f"code de partie inconnu « {code} » au tome {tome}"
            raise ValueError(f"Identité Augustinus « {value} » invalide : {reason}.")
        book, book_label = books[part]
        return tome, part, book, "c", int(number), book_label
    return None


class Reader:
    def __init__(self, project):
        self.project = project
        self.corpus = Corpus()
        self.ids = {}
        self.references = []
        self.origins = {}

    def issue(self, level, file, message, e=None):
        self.corpus.issues.append(Issue(level, Path(file).name, message, e.sourceline if e is not None else None))

    def parse(self, path, stack=()):
        path = path.resolve()
        if not path.is_relative_to(self.project.directory):
            self.issue("error", path, "Ressource hors du dossier TEI autorisé.")
            return None
        if path in stack:
            self.issue("error", path, "Cycle XInclude.")
            return None
        if not path.exists():
            self.issue("warning", path, "Inclusion absente : unité en cours d’établissement, ignorée.")
            return None
        try:
            parser = ET.XMLParser(resolve_entities=False, load_dtd=False, no_network=True,
                                  collect_ids=False, remove_comments=True, remove_pis=True)
            root = ET.parse(str(path), parser).getroot()
            if root.getroottree().docinfo.doctype:
                self.issue("error", path, "DOCTYPE et entités externes non autorisés.")
                return None
        except (OSError, ET.XMLSyntaxError) as exc:
            self.issue("error", path, f"Lecture XML impossible : {exc}")
            return None
        for e in root.iter():
            self.origins[e] = path
        for inc in list(root.iter(XI)):
            href = inc.get("href", "")
            parts = urlsplit(href)
            if (not href or parts.scheme or parts.netloc or parts.query or parts.fragment
                    or inc.get("parse", "xml") != "xml" or inc.get("xpointer")
                    or "\\" in href or ":" in href or Path(unquote(parts.path)).is_absolute()):
                self.issue("error", path, f"XInclude non pris en charge (XML local relatif requis) : {href}", inc)
                continue
            included = self.parse(path.parent / unquote(parts.path), (*stack, path))
            parent = inc.getparent()
            if included is not None:
                included.tail = (included.tail or "") + (inc.tail or "")
                parent.replace(inc, included)
            else:
                # Ne pas rendre le fallback comme s’il s’agissait d’un texte établi.
                parent.remove(inc)
        return root

    def inspect(self, root):
        for e in root.iter():
            if not isinstance(e.tag, str):
                continue
            path = self.origins.get(e, self.project.master)
            ident = e.get(XID)
            if ident:
                if ident in self.ids:
                    self.issue("error", path, f"xml:id dupliqué : {ident} (déjà dans {self.ids[ident]})", e)
                self.ids[ident] = path.name
            for attr in ("corresp", "target", "resp"):
                for ref in e.get(attr, "").split():
                    if ref.startswith("#"):
                        self.references.append((path, ref[1:], e))
        for path, ref, e in self.references:
            if ref not in self.ids:
                self.issue("warning", path, f"Référence interne inconnue : #{ref}", e)

    def unit(self, root):
        path = self.origins.get(root, self.project.master)
        ed = root.find(".//t:div[@type='edition']", NS)
        fr = root.find(".//t:div[@type='translation']", NS)
        if ed is None:
            self.issue("error", path, 'Aucun div type="edition".', root)
            return None
        # L’identité vient du TEI ; le nom de fichier n’est qu’un dernier recours.
        try:
            identity = unit_identity(ed.get(XID, "")) or unit_identity(path.stem.replace("-", "."))
        except ValueError as exc:
            self.issue("error", path, str(exc), ed)
            return None
        if identity is None:
            self.issue("error", path, "Identité Augustinus introuvable (tome/livre/section ou chapitre).", ed)
            return None
        return self._unit(root, path, ed, fr, identity, None)

    def _unit(self, root, path, ed, fr, identity, entry, *, manuscript=False):
        """Construction d’une unité, commune à l’Augustinus et aux lecteurs enfichables
        (`entry` vient alors du manifeste du projet ; `manuscript` adapte le rendu des
        repères matériels : folios Gallica, absence de <br> pour les sauts de ligne…)."""
        tome, part, book, kind, number, default_book_label = identity
        uid = entry["id"] if entry else f"t{tome}.l{book:02}.{kind}{number:02}"
        if entry:
            label = entry["label"]
        elif kind == "c" and number == 0:
            label = "Préface"
        else:
            label = f"{'Section' if kind == 's' else 'Chapitre'} {number}"
        book_label = (default_book_label if entry else
                      self.project.data.get("books", {}).get(f"t{tome}.{part}", default_book_label).strip())
        meta = metadata(root)
        source = root.find("./t:teiHeader//t:sourceDesc", NS)
        unit = Unit(uid, path, meta.get("title") or label,
                    entry["route"] if entry else f"t{tome}/l{book}/{kind}{number:02}/", tome, book, label,
                    book_label=book_label, metadata=meta, source_notice_html=clean(source, link_refs=True))
        for body in (ed, fr):
            if body is None:
                continue
            unknown = set()
            for e in body.iter():
                if tag(e) and (tag(e) not in KNOWN or not e.tag.startswith(T)) and e.tag != XI:
                    if e.tag not in unknown:
                        self.issue("warning", path, f"Élément non traité : {e.tag} ; contenu conservé.", e)
                        unknown.add(e.tag)
        latin = list(ed.iter(T + "s"))
        unit.sentences = len(latin)
        la_ids = {s.get(XID) for s in latin if s.get(XID)}
        mapping = defaultdict(list)
        orphan = []
        for sentence in fr.iter(T + "s") if fr is not None else []:
            refs = [r[1:] for r in sentence.get("corresp", "").split() if r.startswith("#")]
            valid = [r for r in refs if r in la_ids]
            if not valid:
                orphan.append(sentence)
                self.issue("warning", path, "Phrase française sans correspondance latine ; conservée en fin d’unité.", sentence)
            else:
                mapping[valid[0]].append(sentence)
                if len(valid) > 1:
                    self.issue("warning", path, "Correspondance française multiple : affichée auprès de la première phrase ciblée.", sentence)
        unit.translated = len({r[1:] for s in fr.iter(T + 's') for r in s.get('corresp', '').split()
                               if r.startswith('#') and r[1:] in la_ids}) if fr is not None else 0
        renderer = Inline(manuscript=manuscript)
        fheads = list(fr.iter(T + "head")) if fr is not None else []
        head_index = 0
        serial = 0
        generated_anchors = set()

        def available_anchor(base):
            anchor = base
            suffix = 1
            while anchor in self.ids or anchor in generated_anchors:
                anchor = f"{base}.{suffix}"
                suffix += 1
            generated_anchors.add(anchor)
            return anchor

        def emit(e, paragraph_style=""):
            nonlocal head_index, serial
            name = tag(e)
            ident = e.get(XID)
            serial += 1
            anchor = ident or available_anchor(f"{uid}.block{serial}")
            if name == "s":
                matches = mapping.get(ident, [])
                if not ident:
                    self.issue("warning", path, "Phrase latine sans xml:id : ancre locale de remplacement.", e)
                if not matches:
                    self.issue("warning", path, f"Phrase sans traduction : {anchor}", e)
                row = Row(anchor, renderer.render(e), " ".join(renderer.render(f) for f in matches)
                          or '<em class="missing">Traduction à venir</em>', clean(e),
                          " ".join(clean(f) for f in matches), style=paragraph_style)
                unit.rows.append(row)
            elif name == "head":
                fh = fheads[head_index] if head_index < len(fheads) else None
                head_index += 1
                unit.rows.append(Row(anchor, renderer.render(e), renderer.render(fh) if fh is not None else "", kind="heading"))
            elif name in ("div", "p", "trailer", "list", "item"):
                # list/item (JPR) sont parcourus comme des conteneurs structurels :
                # les <s> qu’ils contiennent restent alignés en phrases, pas en bloc.
                if e.get("rend") in ("epistola", "rubrica"):
                    style = e.get("rend")
                elif e.get("type") == "piece":
                    style = "piece"
                else:
                    style = ""
                if name in ("p", "trailer", "item"):
                    paragraph_style = style
                if name not in ("div", "list"):
                    unit.rows.append(Row(anchor, "", "", kind="paragraph " + style))
                if e.text and e.text.strip():
                    unit.rows.append(Row(available_anchor(f"{anchor}.text"), esc(e.text), "", kind="block"))
                for ch in e:
                    emit(ch, paragraph_style)
                    if ch.tail and ch.tail.strip():
                        anchor = available_anchor(f"{uid}.tail{len(unit.rows)}")
                        unit.rows.append(Row(anchor, esc(ch.tail), "", kind="block"))
            else:
                unit.rows.append(Row(anchor, renderer.render(e), "", kind="block"))
        emit(ed)
        for s in orphan:
            anchor = s.get(XID) or available_anchor(f"{uid}.orphan{len(unit.rows)}")
            unit.rows.append(Row(anchor, "", renderer.render(s), french_text=clean(s)))
        # Conserver aussi le texte français hors phrases et hors titres (rare).
        if fr is not None:
            extras = []
            def outside(e):
                if tag(e) in ("s", "head") or (manuscript and tag(e) in ("pb", "fw", "lb")):
                    # Repères matériels (folio, titre courant, début de ligne) : déjà
                    # affichés côté original, pas du texte dans la couche modernisée.
                    return
                if tag(e) not in ("div", "p", "trailer", "list", "item"):
                    extras.append(renderer.render(e))
                    return
                if e.text and e.text.strip():
                    extras.append(esc(e.text))
                for child in e:
                    outside(child)
                    if child.tail and child.tail.strip():
                        extras.append(esc(child.tail))
            outside(fr)
            if extras:
                unit.rows.append(Row(available_anchor(f"{uid}.fr.extra"), "", "".join(extras), kind="block"))
                self.issue("warning", path, "Texte français hors phrases alignées conservé en fin d’unité.", fr)
        # Les conteneurs non rendus (div, paragraphes français) gardent une ancre
        # au plus près de leur première phrase, sans déplacer les xml:id réels.
        rendered_ids = set(re.findall(r'\bid="([^"]+)"', "".join(r.latin + r.french for r in unit.rows)))
        row_ids = {r.anchor for r in unit.rows}
        for body in (ed, fr):
            if body is None:
                continue
            for e in body.iter():
                ident = e.get(XID)
                if ident and ident not in rendered_ids and ident not in row_ids:
                    first = next(e.iter(T + "s"), None)
                    target = first.get(XID) if first is not None else unit.rows[0].anchor
                    if first is not None and not target:
                        refs = first.get("corresp", "").split()
                        target = refs[0].lstrip("#") if refs else None
                    unit.aliases[ident] = target if target in row_ids else unit.rows[0].anchor
        return unit


class Inline:
    """Échappe tout texte ; seules les constructions HTML ci-dessous sont émises."""
    def __init__(self, *, manuscript=False):
        # Repères matériels d’un manuscrit (JPR) plutôt que d’un imprimé (Augustinus) :
        # folios liés à Gallica, sauts de ligne sans <br>.
        self.manuscript = manuscript

    def render(self, e):
        name = tag(e)
        value = esc(e.text or "") + "".join(self.render(c) + esc(c.tail or "") for c in e)
        ident = f' id="{esc(e.get(XID))}"' if e.get(XID) else ""
        lang = f' lang="{esc(e.get(LANG))}"' if e.get(LANG) else ""
        if name == "pb" and self.manuscript:
            n = esc(e.get("n", ""))
            facs = e.get("facs", "")
            folio = f'<a href="{esc(facs)}" rel="noreferrer">fol. {n}</a>' if safe_http_url(facs) else f"fol. {n}"
            return f'<span{ident} class="page-marker" aria-label="Folio du manuscrit">{folio}{value}</span>'
        if name in ("pb", "cb", "milestone", "fw"):
            cls = {"pb": "page-marker", "cb": "column-marker", "milestone": "column-marker", "fw": "material-marker"}[name]
            label = {"pb": "p. ", "cb": "col. ", "milestone": "", "fw": ""}[name]
            return f'<span{ident} class="{cls}" aria-label="Repère de l’imprimé">{label}{esc(e.get("n", ""))}{value}</span>'
        if name == "lb" and self.manuscript:
            return f'<span{ident} class="line-marker" data-line="{esc(e.get("n", ""))}">{value}</span>'
        if name == "lb":
            return f'<span{ident} class="line-break"></span>' if e.get("break") == "no" else f'<br{ident}>'
        if name == "note":
            marginal = e.get("place", "").startswith("margin")
            cls = "marginalia" if marginal else "note"
            note_type = e.get("type")
            label = "Manchette" if marginal else {"trad": "Traduction", "source": "Source"}.get(note_type, "Note")
            label += " " + e.get("n", "")
            kind = f' data-note-type="{note_type}"' if not marginal and note_type in ("trad", "source") else ""
            return (f'<span{ident} class="{cls}"><button type="button" class="note-call" aria-expanded="false">'
                    f'{esc(label.strip())}</button><span class="note-content"{kind} hidden>{value}</span></span>')
        if name == "choice":
            chosen = next((c for c in e if tag(c) in ("abbr", "sic", "orig")), None)
            alternative = next((c for c in e if tag(c) in ("expan", "corr", "reg")), None)
            if chosen is not None:
                title = f' title="{esc(clean(alternative))}"' if alternative is not None else ""
                value = self.render(chosen)
                # L’alternative reste inspectable, sans être ajoutée à la lecture.
                if alternative is not None and alternative.get(XID):
                    value += f'<span id="{esc(alternative.get(XID))}"></span>'
                return f'<abbr{ident}{title}>{value}</abbr>'
        if name == "gap":
            return f'<span{ident} class="uncertainty" title="Lacune : {esc(e.get("reason", "non précisée"))}">[…]</span>'
        if name == "ref":
            target = e.get("target", "")
            if target.startswith("#"):
                return f'<a{ident}{lang} href="{esc(target)}" data-tei-ref="{esc(target[1:])}">{value}</a>'
            if urlsplit(target).scheme in ("http", "https"):
                return f'<a{ident}{lang} href="{esc(target)}" rel="noreferrer">{value}</a>'
        if self.manuscript:
            # Éléments propres au manuscrit : non rendus ainsi pour l’Augustinus.
            if name == "del":
                vertical = e.get("rend") == "vertical-line"
                cls = "deleted-vertical" if vertical else "deleted"
                title = ' title="biffé d’un trait vertical"' if vertical else ""
                return f'<span{ident}{title} class="{cls}">{value}</span>'
            if name == "add":
                margin = e.get("place", "").startswith("margin")
                cls = "added-margin" if margin else "added-above"
                title = "" if margin else ' title="ajout interlinéaire"'
                return f'<span{ident}{title} class="{cls}">{value}</span>'
            if name == "supplied":
                return f'<span{ident} class="supplied">[{value}]</span>'
            if name == "unclear":
                return f'<span{ident} class="uncertainty" title="lecture incertaine">{value}</span>'
            if name == "list":
                return f'<ul{ident} class="tei-list">{value}</ul>'
            if name == "item":
                return f'<li{ident}>{value}</li>'
        cls = {"quote": "quotation", "title": "italic", "foreign": "italic", "emph": "italic",
               "sic": "uncertainty", "unclear": "uncertainty", "corr": "correction", "lg": "verse",
               "l": "verse-line", "supplied": "uncertainty", "del": "deleted"}.get(name, "")
        if name == "hi":
            cls = {"smallcaps": "smallcaps", "caps": "caps", "sup": "superscript", "underline": "underline",
                   "italic": "italic", "it": "italic"}.get(e.get("rend"), "")
        if name == "foreign" and e.get("rend") == "underline":
            cls = "underline"
        if e.get(LANG) == "grc":
            cls += " greek"
        if e.get("rend") == "indent":
            cls += " indent"
        return f'<span{ident}{lang} class="{cls.strip()}">{value}</span>'


def read_corpus(project):
    reader = Reader(project)
    if not project.master.is_file():
        reader.issue("error", project.master, "Fichier maître introuvable.")
        return reader.corpus
    root = reader.parse(project.master)
    if root is None:
        return reader.corpus
    reader.inspect(root)
    reader.corpus.metadata = metadata(root)
    roots = [root] if root.tag == T + "TEI" else list(root.iter(T + "TEI"))
    if root.tag not in (T + "TEI", T + "teiCorpus"):
        reader.issue("error", project.master, "Racine TEI ou teiCorpus attendue.", root)
    routes = set()
    for r in roots:
        unit = reader.unit(r)
        if unit:
            if unit.route in routes:
                reader.issue("error", unit.file, f"URL dupliquée : {unit.route}")
            routes.add(unit.route)
            reader.corpus.units.append(unit)
            for key, value in unit.metadata.items():
                if not reader.corpus.metadata.get(key):
                    reader.corpus.metadata[key] = value
    return reader.corpus
