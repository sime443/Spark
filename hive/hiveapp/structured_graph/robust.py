"""Spark 0.18 solution ranking. Keep all three comparison policies replayable."""

from .robust_common import lexical, structural

METHOD = "combined"


def choose(a, b, c, rare, links):
    return lexical(a, c, rare) or structural(b, c, links)


def title_check(a, b, c, rare, links):
    return lexical(a, c, rare)


def graph_check(a, b, c, rare, links):
    return structural(b, c, links)


POLICIES = {"lexical": title_check, "graph": graph_check, METHOD: choose}
