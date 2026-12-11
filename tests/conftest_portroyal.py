"""Fixtures d’un mini-corpus JPR (2 unités) : une avec des repères matériels
(pb/fw/lb) dans la couche modernisée, une avec del/add/list dans l’original."""
import json

UNIT_1 = '''<TEI xmlns="http://www.tei-c.org/ns/1.0" xml:id="j1.test1"><teiHeader><fileDesc><titleStmt>
<title>Journal, test 1</title><author>Religieuses de Port-Royal</author></titleStmt>
<publicationStmt><p>Travail en cours</p></publicationStmt><sourceDesc><p>Manuscrit de test</p></sourceDesc></fileDesc></teiHeader>
<text><body>
<div type="edition" subtype="original" xml:lang="fr" xml:id="o.j1.test1">
<pb n="1r" facs="https://gallica.bnf.fr/ark:/12148/test/f1.item"/>
<fw type="folio" place="top-right">1</fw>
<head><s xml:id="o.j1.test1.s001"><lb n="1"/>25. May 1679.</s></head>
<p><s xml:id="o.j1.test1.s002"><lb n="2"/>Nous avons receu une lettre.</s></p>
</div>
<div type="edition" subtype="modernise" xml:lang="fr" xml:id="m.j1.test1">
<pb n="1r"/>
<fw type="folio" place="top-right">1</fw>
<head><s xml:id="m.j1.test1.s001" corresp="#o.j1.test1.s001">25 mai 1679.</s></head>
<p><s xml:id="m.j1.test1.s002" corresp="#o.j1.test1.s002">Nous avons reçu une lettre.</s></p>
<pb n="1v"/>
</div>
</body></text></TEI>'''

UNIT_2 = '''<TEI xmlns="http://www.tei-c.org/ns/1.0" xml:id="j1.test2"><teiHeader><fileDesc><titleStmt>
<title>Journal, test 2</title><author>Religieuses de Port-Royal</author></titleStmt>
<publicationStmt><p>Travail en cours</p></publicationStmt><sourceDesc><p>Manuscrit de test</p></sourceDesc></fileDesc></teiHeader>
<text><body>
<div type="edition" subtype="original" xml:lang="fr" xml:id="o.j1.test2">
<pb n="2r" facs="https://gallica.bnf.fr/ark:/12148/test/f2.item"/>
<head><s xml:id="o.j1.test2.s001">Liste des présentes.</s></head>
<list>
<item><s xml:id="o.j1.test2.s002">1. <del rend="strikethrough">Agnès</del> <add place="above">Angélique</add> de Saint-Jean.</s></item>
<item><s xml:id="o.j1.test2.s003">2. Marie <del rend="vertical-line">Dorothée</del> <add place="margin">corrigée</add>.</s></item>
</list>
<p><s xml:id="o.j1.test2.s004">Elle citait <foreign xml:lang="la" rend="underline">sine fide impossibile est placere Deo</foreign>.</s></p>
</div>
<div type="edition" subtype="modernise" xml:lang="fr" xml:id="m.j1.test2">
<head><s xml:id="m.j1.test2.s001" corresp="#o.j1.test2.s001">Liste des présentes.</s></head>
<list>
<item><s xml:id="m.j1.test2.s002" corresp="#o.j1.test2.s002">1. Angélique de Saint-Jean.</s></item>
<item><s xml:id="m.j1.test2.s003" corresp="#o.j1.test2.s003">2. Marie, corrigée.</s></item>
</list>
<p><s xml:id="m.j1.test2.s004" corresp="#o.j1.test2.s004">Elle citait « sine fide impossibile est placere Deo ».</s></p>
</div>
</body></text></TEI>'''

MANIFEST = {
    "corpus": "journal-port-royal-test",
    "schema": "jpr-units/1",
    "tomes": [{"tome": 1, "label": "Tome I", "shelfmark": "BnF Français 00000",
               "ark": "ark:/00000/test", "gallica": "https://gallica.bnf.fr/ark:/00000/test",
               "span": "mai 1679", "master": "jpr.xml", "units": 2, "sentences": 4}],
    "units": [
        {"id": "j1.test1", "file": "jpr-test1.xml", "tome": 1, "tome_label": "Tome I", "group": "1679",
         "year": 1679, "month": 5, "kind": "Registre", "label": "Mai 1679", "title": "Mai 1679",
         "folios": "1r-1v", "route": "t1/1679-05/", "sentences": 2,
         "first_facs": "https://gallica.bnf.fr/ark:/12148/test/f1.item",
         "original_div": "o.j1.test1", "modernise_div": "m.j1.test1"},
        {"id": "j1.test2", "file": "jpr-test2.xml", "tome": 1, "tome_label": "Tome I", "group": "1679",
         "year": 1679, "month": 5, "kind": "Pièces insérées", "label": "Mai 1679 — pièces insérées",
         "title": "Mai 1679, pièces insérées", "folios": "2r", "route": "t1/1679-05-pieces/", "sentences": 2,
         "first_facs": "https://gallica.bnf.fr/ark:/12148/test/f2.item",
         "original_div": "o.j1.test2", "modernise_div": "m.j1.test2"},
    ],
}


def write_jpr_corpus(tmp_path):
    source = tmp_path / "tei"
    source.mkdir()
    (source / "jpr-test1.xml").write_text(UNIT_1, encoding="utf-8")
    (source / "jpr-test2.xml").write_text(UNIT_2, encoding="utf-8")
    (source / "jpr.xml").write_text(
        '''<teiCorpus xmlns="http://www.tei-c.org/ns/1.0" xmlns:xi="http://www.w3.org/2001/XInclude">
<xi:include href="jpr-test1.xml"/><xi:include href="jpr-test2.xml"/></teiCorpus>''', encoding="utf-8")
    manifest_path = tmp_path / "jpr-units.json"
    manifest_path.write_text(json.dumps(MANIFEST, ensure_ascii=False, indent=2), encoding="utf-8")
    return source, manifest_path
