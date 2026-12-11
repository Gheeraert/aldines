"""Sélection du lecteur de corpus selon `project.data["reader"]` : point d'entrée
unique pour build.py et __main__.py, afin qu'aucun des deux lecteurs ne connaisse
l'autre."""
from . import augustinus, portroyal


def read_corpus(project):
    if project.data.get("reader") == "port-royal":
        return portroyal.read_corpus(project)
    return augustinus.read_corpus(project)
