# Deux corpus, deux lecteurs : comment Aldines les distingue

## Situation

Depuis la branche `jpr`, Aldines sait publier deux corpus distincts sans que
l'un affecte l'autre :

- l'*Augustinus* (latin / traduction française), publié depuis l'origine ;
- le *Journal de l'abbaye de Port-Royal* (BnF, Français 17774-17779),
  transcription originale / version modernisée, ajouté par cette branche.

La branche `main` n'a reçu aucune modification : tout le travail décrit ici
est sur `jpr`, proposé par la pull request.

## La clé qui fait la différence : `reader`

Un seul réglage du projet JSON décide quel corpus est en face d'Aldines :

```json
{ "reader": "augustinus" }   // ou absent : comportement actuel, inchangé
{ "reader": "port-royal" }   // lecteur dédié au Journal de Port-Royal
```

Un petit module d'aiguillage, `aldines/reader.py`, lit cette clé et appelle
l'un ou l'autre lecteur :

```python
def read_corpus(project):
    if project.data.get("reader") == "port-royal":
        return portroyal.read_corpus(project)
    return augustinus.read_corpus(project)
```

`aldines/build.py` et `aldines/__main__.py` passent toujours par cette
fonction : ils n'ont donc jamais besoin de savoir eux-mêmes quel corpus est
chargé, ni de contenir un `if` sur le nom du projet.

## Ce que chaque lecteur regarde pour reconnaître une unité

La vraie différence entre les deux lecteurs est **la façon dont ils
retrouvent l'identité d'une unité TEI** (son tome, son chapitre ou son mois,
son libellé, sa route de publication) :

| | `aldines/augustinus.py` | `aldines/portroyal.py` |
|---|---|---|
| Identité d'une unité | déduite du motif `xml:id`, par exemple `t1.l01.s01` (tome 1, livre 1, section 1) | recherchée dans un **manifeste JSON externe** (`jpr-units.json`), à partir de l'`xml:id` de l'unité |
| Couches TEI lues | `div[@type="edition"]` / `div[@type="translation"]` | `div[@subtype="original"]` / `div[@subtype="modernise"]` |
| Si l'identité est introuvable | erreur bloquante | erreur bloquante (« unité absente du manifeste ») |

Concrètement, `aldines/config.py` exige que `sources.manifest` pointe vers un
fichier JSON (`jpr-units.json`) dès que `reader` vaut `"port-royal"`. Ce
manifeste donne, pour chaque unité, son tome, son année (ou « Liste et
annexes »), son libellé humain et sa route de publication (`t6/1679-05/`,
`t1/liste/`…). C'est lui qui fait tout le travail que le motif `tN.lNN.sNN`
fait pour l'Augustinus.

Tout le reste — lecture XML sécurisée, résolution des `xi:include`,
alignement des phrases par `@corresp`/`xml:id`, rendu HTML des balises TEI —
est **partagé** : `portroyal.py` réutilise directement les mêmes fonctions
qu'`augustinus.py` (classe `Reader`, méthode `_unit`, classe `Inline`). Un
simple drapeau « mode manuscrit » change quelques détails de rendu propres au
manuscrit (folios liés à Gallica, pas de saut de ligne `<br>`, biffures,
ajouts en interligne…) sans toucher au rendu de l'Augustinus, qui n'active
jamais ce drapeau.

## Ce que ça implique pour la personne qui utilise Aldines

- **Rien à installer ni à choisir en ligne de commande.** Les commandes
  `python -m aldines check …`, `build …`, `serve …` sont identiques pour les
  deux corpus. C'est uniquement le contenu du fichier projet JSON qui
  déclenche l'un ou l'autre comportement.
- **Le projet Augustinus existant fonctionne sans aucune modification** :
  comme `reader` vaut `"augustinus"` par défaut (absence de la clé), les
  anciens projets JSON continuent de se comporter exactement comme avant.
- **Publier le Journal de Port-Royal demande un projet JSON qui le déclare
  explicitement**, avec au minimum :
  ```json
  {
    "reader": "port-royal",
    "sources": { "manifest": "jpr-units.json", "master": "tei/jpr.xml", "directory": "tei" },
    "layers": {
      "original": { "label": "Texte original", "lang": "fr" },
      "translation": { "label": "Texte modernisé", "lang": "fr" }
    }
  }
  ```
  Sans cela (par exemple si on oublie `reader` ou `sources.manifest`),
  Aldines retombe sur le comportement Augustinus et échoue à trouver les
  unités, puisque les `xml:id` du Journal de Port-Royal (`j6.a1679.m05p`…) ne
  suivent pas le motif `tN.lNN.[sc]NN`.
- La clé `layers` pilote les libellés affichés (sélecteur de lecture,
  en-têtes de colonnes, page de recherche, `lang` HTML des deux colonnes) :
  elle permet d'afficher « Texte original / Texte modernisé » au lieu de
  « Latin / Français » sans toucher au code.
- **Ce n'est pas un système générique de corpus arbitraires.** Un troisième
  corpus avec sa propre logique d'identification demanderait d'écrire un
  nouveau module lecteur sur le modèle de `portroyal.py`, puis d'ajouter sa
  valeur à la liste acceptée par `reader` dans `aldines/config.py`. Il n'y a
  ni découverte automatique de schéma TEI, ni adaptateur universel.

## Vérifications effectuées

- `python -m aldines check ../aldines-jpr/aldines-jpr.json` : 438 unités,
  20 437 phrases, 0 erreur, 0 avertissement.
- `python -m aldines build ../aldines-jpr/aldines-jpr.json` : site généré
  dans `../publication-jpr`, sans occurrence de « Augustinus », « Latin » ni
  `lang="la"` hors des passages réellement latins (`foreign xml:lang="la"`).
- Suite de tests complète : 57 tests passés (dont 7 nouveaux pour le lecteur
  Port-Royal, `tests/test_portroyal.py`), 3 ignorés (corpus scientifique
  privé absent de ce dépôt). Les tests Augustinus existants (47) sont
  inchangés et toujours au vert.
