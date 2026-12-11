"""Un JSON lisible, des chemins relatifs au projet, aucune écriture dans les TEI."""
from copy import deepcopy
from dataclasses import dataclass
import json
import math
from pathlib import Path
import re
from urllib.parse import urlsplit


class ProjectError(ValueError):
    pass


MARKDOWN_SUFFIXES = {".md", ".markdown"}
IMAGE_SUFFIXES = (".jpg", ".jpeg", ".png", ".webp")

DEFAULTS = {
    "schema_version": 1,
    "reader": "augustinus",
    "corpus": {"id": "augustinus", "title": "", "subtitle": "Édition numérique bilingue",
               "author": "", "editor": "", "contributors": [],
               "institution": "Université de Rouen Normandie", "laboratory": "CEREdI",
               "description": "", "source_edition": "", "source_edition_url": "", "languages": ["la", "fr"],
               "status": "Édition en cours", "license": None, "citation": None,
               "identifiers": [], "publication_date": None, "version": "0.1"},
    "sources": {"directory": "tei/t1", "master": "tei/t1/aug-t1.xml", "manifest": None, "selection": None},
    "layers": {"original": {"label": "Texte latin", "lang": "la"},
               "translation": {"label": "Traduction française", "lang": "fr"}},
    "editorial": {"resources": [], "credits": None, "home_image": None,
                  "home_caption": "Augustinus, tome I, Paris, 1641.\nNumérisation Google Books.",
                  "home_alt": "Frontispice gravé montrant saint Augustin brandissant un cœur enflammé, "
                              "entouré de figures ecclésiastiques.",
                  "home_intro": "Le traité majeur de Cornelius Jansenius (1585–1638) sur la nature humaine, "
                                "la grâce et la controverse pélagienne, dans une édition numérique.",
                  "home_edition": "Le texte latin de l’Augustinus, établi et présenté dans une édition numérique.",
                  "home_resources": "Présentation de l’œuvre, articles, bibliographie et documents complémentaires."},
    "reading": {"default_mode": "bilingual", "show_marginalia": True, "show_notes": True,
                "show_page_numbers": True, "show_column_markers": True,
                "show_uncertainties": True, "show_sentence_ids": False},
    "appearance": {"theme": "light", "font": "EB Garamond", "font_size": 20,
                   "line_height": 1.65, "content_width": 1200, "column_ratio": 50,
                   "text_align": "left"},
    "publication": {"output": "publication", "base_path": "/", "origin": ""},
    "books": {},
}


@dataclass
class Project:
    path: Path
    data: dict

    def resolve(self, value):
        return (self.path.parent / value).resolve()

    @property
    def directory(self):
        return self.resolve(self.data["sources"]["directory"])

    @property
    def master(self):
        return self.resolve(self.data["sources"]["master"])

    @property
    def output(self):
        return self.resolve(self.data["publication"]["output"])

    def save(self):
        validate(self.data)
        # Une sauvegarde de projet ne peut pas écraser un fichier scientifique.
        if self.path.suffix.lower() != ".json" or self.path.is_relative_to(self.directory):
            raise ProjectError("Enregistrer le projet JSON hors du dossier TEI.")
        tmp = self.path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        tmp.replace(self.path)


def validate(data):
    if type(data.get("schema_version")) is not int or data["schema_version"] != 1:
        raise ProjectError("schema_version doit valoir 1.")
    for group in ("corpus", "sources", "editorial", "reading", "appearance", "publication", "layers"):
        if not isinstance(data.get(group), dict):
            raise ProjectError(f"{group} doit être un objet JSON.")
    if data.get("reader", "augustinus") not in ("augustinus", "port-royal"):
        raise ProjectError("reader : augustinus ou port-royal attendu.")
    manifest = data["sources"].get("manifest")
    if manifest is not None and (not isinstance(manifest, str) or not manifest.strip()):
        raise ProjectError("sources.manifest doit être un chemin de fichier JSON ou null.")
    if data.get("reader") == "port-royal" and not manifest:
        raise ProjectError("sources.manifest est requis pour le lecteur port-royal.")
    for key in ("original", "translation"):
        layer = data["layers"].get(key)
        if (not isinstance(layer, dict) or not isinstance(layer.get("label"), str) or not layer["label"].strip()
                or not isinstance(layer.get("lang"), str) or not re.fullmatch(r"[a-z]{2,8}", layer.get("lang", ""))):
            raise ProjectError(f"layers.{key} : label (texte) et lang (code de langue) requis.")
    books = data.get("books", {})
    if not isinstance(books, dict):
        raise ProjectError("books doit être un objet JSON.")
    for key, label in books.items():
        if not re.fullmatch(r"t\d+\.(?:l\d+|[a-z]{2,}(?:-l\d+)?)", key):
            raise ProjectError(f"books.{key} : clé de la forme t2.lp, t2.nl-l1 ou t1.l3 attendue.")
        if not isinstance(label, str) or not label.strip() or len(label) > 200:
            raise ProjectError(f"books.{key} : libellé non vide de 200 caractères au plus attendu.")
    for group, keys in {"sources": ["directory", "master"], "publication": ["output"]}.items():
        for key in keys:
            if not isinstance(data[group].get(key), str) or not data[group][key].strip():
                raise ProjectError(f"{group}.{key} : chemin requis.")
    for key, value in data["corpus"].items():
        if key in ("contributors", "identifiers", "languages"):
            if not isinstance(value, list) or any(not isinstance(v, str) for v in value):
                raise ProjectError(f"corpus.{key} doit être une liste de textes.")
        elif value is not None and not isinstance(value, str):
            raise ProjectError(f"corpus.{key} doit être un texte ou null.")
    scan_url = (data["corpus"].get("source_edition_url") or "").strip()
    if scan_url:
        try:
            url = urlsplit(scan_url)
            url.port  # Déclenche une erreur si le port fourni est invalide.
        except ValueError:
            url = None
        if (url is None or url.scheme not in ("http", "https") or not url.hostname
                or re.search(r"[\s\\\x00-\x1f\x7f]", scan_url)):
            raise ProjectError("Lien vers la numérisation : saisir une URL complète commençant par http:// ou https://.")
    selection = data["sources"].get("selection")
    if selection is not None and (not isinstance(selection, list) or any(not isinstance(v, str) for v in selection)):
        raise ProjectError("sources.selection doit être null (tout) ou une liste d’identifiants.")
    editorial = data["editorial"]
    resources, credits = editorial.get("resources"), editorial.get("credits")
    if not isinstance(resources, list) or any(not isinstance(path, str) or Path(path).suffix.lower() not in MARKDOWN_SUFFIXES
                                              for path in resources):
        raise ProjectError("Les ressources doivent être une liste de fichiers Markdown (.md ou .markdown).")
    if credits is not None and (not isinstance(credits, str) or Path(credits).suffix.lower() not in MARKDOWN_SUFFIXES):
        raise ProjectError("Projet et crédits : choisir un seul fichier Markdown (.md ou .markdown).")
    image = editorial.get("home_image")
    if image is not None and (not isinstance(image, str) or Path(image).suffix.lower() not in IMAGE_SUFFIXES):
        raise ProjectError("Visuel d’accueil : choisir une image JPEG, PNG ou WebP.")
    for key in ("home_caption", "home_alt", "home_intro", "home_edition", "home_resources"):
        if not isinstance(editorial.get(key), str):
            raise ProjectError(f"editorial.{key} doit être un texte.")
    for key in DEFAULTS["reading"]:
        if key != "default_mode" and type(data["reading"].get(key)) is not bool:
            raise ProjectError(f"reading.{key} doit être true ou false.")
    if data["reading"].get("default_mode") not in ("bilingual", "latin", "french"):
        raise ProjectError("reading.default_mode : bilingual, latin ou french attendu.")
    a = data["appearance"]
    if a.get("text_align") not in ("left", "justify"):
        raise ProjectError("appearance.text_align : left ou justify attendu.")
    if a.get("theme") not in ("light", "dark"):
        raise ProjectError("appearance.theme : light ou dark attendu.")
    if not isinstance(a.get("font"), str) or not re.fullmatch(r"[\w .-]{1,80}", a["font"]):
        raise ProjectError("appearance.font : nom de police simple attendu.")
    for key, low, high in [("font_size", 12, 36), ("line_height", 1.2, 2.5),
                           ("content_width", 600, 1800), ("column_ratio", 30, 70)]:
        v = a.get(key)
        if type(v) not in (int, float) or not math.isfinite(v) or not low <= v <= high:
            raise ProjectError(f"appearance.{key} doit être compris entre {low} et {high}.")
    base = data["publication"].get("base_path")
    if not isinstance(base, str) or not re.fullmatch(r"/(?:[A-Za-z0-9_-]+/)*", base):
        raise ProjectError("publication.base_path : / ou /sous-dossier/ attendu.")
    origin = data["publication"].get("origin", "")
    if origin != "":
        label = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
        pattern = rf"https?://{label}(?:\.{label})+(?::[0-9]{{1,5}})?/?"
        if not isinstance(origin, str) or not re.fullmatch(pattern, origin, re.ASCII | re.IGNORECASE):
            raise ProjectError("publication.origin : adresse HTTP(S) du domaine, sans sous-répertoire.")
        try:
            urlsplit(origin).port  # Vérifie que le port, s’il est fourni, est valide.
        except ValueError as exc:
            raise ProjectError("publication.origin : port invalide.") from exc


def load_project(path):
    path = Path(path).resolve()
    try:
        raw = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise ProjectError(f"Impossible de lire {path.name} : {exc}") from exc
    if not isinstance(raw, dict):
        raise ProjectError("Le projet doit être un objet JSON.")
    data = deepcopy(DEFAULTS)
    for key, value in raw.items():
        if isinstance(data.get(key), dict) and isinstance(value, dict):
            data[key].update(value)
        else:
            data[key] = value
    validate(data)
    return Project(path, data)
