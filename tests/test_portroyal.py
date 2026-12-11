from pathlib import Path

from lxml import html
import pytest

from aldines.build import build
from aldines.config import DEFAULTS, Project, load_project, ProjectError
from aldines.reader import read_corpus
from conftest_portroyal import write_jpr_corpus
from test_engine import assert_site_links


@pytest.fixture
def jpr_project(tmp_path):
    source, manifest_path = write_jpr_corpus(tmp_path)
    from copy import deepcopy
    data = deepcopy(DEFAULTS)
    data["reader"] = "port-royal"
    data["sources"].update(directory="tei", master="tei/jpr.xml", manifest=manifest_path.name)
    data["layers"] = {"original": {"label": "Texte original", "lang": "fr"},
                       "translation": {"label": "Texte modernisé", "lang": "fr"}}
    data["corpus"].update(id="jpr-test", title="Journal de l’abbaye de Port-Royal (test)",
                           author="Religieuses de Port-Royal", languages=["fr"])
    data["editorial"] = {"resources": [], "credits": None, "home_image": None,
                          "home_caption": "Manuscrit de test.", "home_alt": "Image de test.",
                          "home_intro": "Introduction de test.", "home_edition": "Édition de test.",
                          "home_resources": "Ressources de test."}
    data["publication"]["output"] = "publication"
    p = Project(tmp_path / "aldines.json", data)
    p.save()
    return load_project(p.path)


def test_check_reports_no_error_or_warning(jpr_project):
    corpus = read_corpus(jpr_project)
    assert not corpus.issues
    assert len(corpus.units) == 2
    assert sum(u.sentences for u in corpus.units) == 6
    assert [u.route for u in corpus.units] == ["t1/1679-05/", "t1/1679-05-pieces/"]
    assert [u.id for u in corpus.units] == ["j1.test1", "j1.test2"]
    assert [u.book_label for u in corpus.units] == ["1679", "1679"]


def test_unknown_unit_and_duplicate_route_are_errors(jpr_project, tmp_path):
    unit2 = jpr_project.directory / "jpr-test2.xml"
    unit2.write_text(unit2.read_text(encoding="utf-8").replace('xml:id="j1.test2"', 'xml:id="j1.inconnu"'),
                     encoding="utf-8")
    corpus = read_corpus(jpr_project)
    assert any("absente du manifeste" in str(i) for i in corpus.errors)

    unit2.write_text(unit2.read_text(encoding="utf-8").replace('xml:id="j1.inconnu"', 'xml:id="j1.test1"'),
                     encoding="utf-8")
    corpus = read_corpus(jpr_project)
    assert any("URL dupliquée" in str(i) for i in corpus.errors)


def test_manifest_is_required_for_port_royal_reader(jpr_project):
    jpr_project.data["sources"]["manifest"] = None
    with pytest.raises(ProjectError, match="manifest"):
        jpr_project.save()


def test_build_renders_folios_gallica_markup_and_layer_labels(jpr_project):
    result = build(jpr_project)
    assert_site_links(result.output)
    page = html.parse(str(result.output / "t1/1679-05/index.html"))
    assert page.xpath('//span[@class="page-marker"]/a[contains(@href, "gallica.bnf.fr")]')
    assert page.xpath('//span[@class="page-marker"]/@aria-label') == ["Folio du manuscrit"] * len(
        page.xpath('//span[@class="page-marker"]'))
    assert page.xpath('//span[@class="page-marker"]/a/text()')[0] == "fol. 1r"
    # Les pb/fw/lb de la couche modernisée ne doivent pas déclencher l’avertissement
    # « Texte français hors phrases alignées ».
    assert not page.xpath('//*[contains(text(), "Texte français hors phrases")]')
    assert page.xpath('//div[@class="latin"]/@lang') == ["fr"] * len(page.xpath('//div[@class="latin"]'))
    assert page.xpath('//div[@class="french"]/@lang') == ["fr"] * len(page.xpath('//div[@class="french"]'))
    assert page.xpath('//select[@id="reading-mode"]/option/text()') == [
        "Texte original · Texte modernisé", "Texte original", "Texte modernisé"]
    eyebrow = page.xpath('string(//p[@class="eyebrow"])')
    assert "TOME I" in eyebrow and "1679" in eyebrow
    assert "AUGUSTINUS" not in eyebrow


def test_build_renders_manuscript_specific_markup(jpr_project):
    result = build(jpr_project)
    page = html.parse(str(result.output / "t1/1679-05-pieces/index.html"))
    assert page.xpath('//span[@class="deleted"]/text()') == ["Agnès"]
    assert page.xpath('//span[@class="deleted-vertical"]/text()') == ["Dorothée"]
    assert page.xpath('//span[@class="added-above"]/text()') == ["Angélique"]
    assert page.xpath('//span[@class="added-margin"]/text()') == ["corrigée"]
    # Les sentences d’un <list>/<item> restent alignées en phrases (bloc), jamais
    # aplaties en un seul span inline.
    assert page.xpath('//div[@class="aligned-row sentence "]'
                      '/div[@class="latin"][contains(., "Angélique de Saint-Jean")]')
    assert not page.xpath('//span[contains(., "1. ") and contains(., "2. ")]')
    assert page.xpath('//span[@lang="la" and @class="underline"]/text()') == [
        "sine fide impossibile est placere Deo"]


def test_jpr_pages_avoid_augustinus_latin_and_stray_lang_la(jpr_project):
    result = build(jpr_project)
    forbidden = ("Augustinus", "Jansenius")
    for path in result.output.rglob("index.html"):
        text = path.read_text(encoding="utf-8")
        for word in forbidden:
            assert word not in text, (path, word)
        assert ">Latin<" not in text and ">latin<" not in text
        doc = html.parse(str(path))
        for lang in doc.xpath('//*[@lang="la"]'):
            assert lang.get("class") == "underline" or lang.xpath("ancestor::*[@class='underline']")


def test_contents_page_uses_jpr_navigation_labels_and_tome_metadata(jpr_project):
    result = build(jpr_project)
    page = html.parse(str(result.output / "contents/index.html"))
    assert page.xpath('//label[contains(., "Année")]')
    assert page.xpath('//label[contains(., "Mois / pièce")]')
    assert not page.xpath('//label[contains(., "Livre")]')
    assert page.xpath('//h2/text()') == ["Tome I"]
    tome_meta = page.xpath('string(//p[@class="tome-meta"])')
    assert "BnF Français 00000" in tome_meta and "mai 1679" in tome_meta
    assert page.xpath('//p[@class="tome-meta"]/a/@href') == ["https://gallica.bnf.fr/ark:/00000/test"]
