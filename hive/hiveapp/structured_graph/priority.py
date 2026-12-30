"""Spark 0.19. Expose all three first-pick policies in the release."""

from .priority_common import graph_priorities, independent, topic_match

METHOD = "hybrid"


def choose(query, pool, titles, uses, lists, old):
    yield topic_match(query, pool, titles, uses)
    yield from graph_priorities(pool, lists, uses)
    yield independent(lists, uses)


def order(query, pool, titles, uses, lists, old):
    for choice in graph_priorities(pool, lists, uses):
        if choice.task in old:
            yield choice


def topics(query, pool, titles, uses, lists, old):
    yield topic_match(query, pool, titles, uses)
    yield independent(lists, uses)


POLICIES = {"order": order, "topics": topics, METHOD: choose}
