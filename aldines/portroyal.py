"""Lecteur enfichable du Journal de l'abbaye de Port-Royal (`reader: "port-royal"`).

Les couches `original`/`modernise`, l'alignement par `@corresp` et le rendu TEI
restent ceux d'augustinus.py (classe Reader, méthode `_unit`, classe Inline en
mode « manuscrit ») : seules l'identité, le libellé, le groupe et la route de
chaque unité viennent ici du manifeste (`sources.manifest`), au lieu du motif
`tN.lNN.[sc]NN` propre à l'Augustinus.
"""
import json

from .augustinus import NS, Reader as AugustinusReader, T, XID, metadata
from .config import ProjectError


class Reader(AugustinusReader):
    def __init__(self, project):
        super().__init__(project)
        manifest_path = project.resolve(project.data["sources"]["manifest"])
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as exc:
            raise ProjectError(f"Manifeste JPR illisible ({manifest_path.name}) : {exc}") from exc
        if not isinstance(manifest, dict) or not isinstance(manifest.get("units"), list):
            raise ProjectError(f"Manifeste JPR invalide ({manifest_path.name}) : clé « units » attendue.")
        self.units_by_id = {entry["id"]: entry for entry in manifest["units"]}
        self.tomes = manifest.get("tomes", [])

    def unit(self, root):
        path = self.origins.get(root, self.project.master)
        ed = root.find(".//t:div[@subtype='original']", NS)
        fr = root.find(".//t:div[@subtype='modernise']", NS)
        if ed is None:
            self.issue("error", path, 'Aucun div type="edition" subtype="original".', root)
            return None
        entry = self.units_by_id.get(root.get(XID))
        if entry is None:
            self.issue("error", path, f"Unité absente du manifeste : {root.get(XID)}", root)
            return None
        # Ordre de lecture du manifeste : Tome -> Groupe (année, ou « Liste et annexes ») -> Unité.
        groups = list(dict.fromkeys(u["group"] for u in self.units_by_id.values() if u["tome"] == entry["tome"]))
        identity = (entry["tome"], entry["group"], groups.index(entry["group"]) + 1, "u", 0, entry["group"])
        return self._unit(root, path, ed, fr, identity, entry, manuscript=True)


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
    reader.corpus.metadata["tomes"] = reader.tomes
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
