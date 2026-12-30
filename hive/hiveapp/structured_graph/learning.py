"""Spark 0.20. Keep all three terminology policies available for replay."""

METHOD = "fusion"


def choose(vocabulary):
    return vocabulary.decide(learn_links=True, learn_vectors=True)


def usage(vocabulary):
    return vocabulary.decide(learn_links=True, learn_vectors=False)


def vectors(vocabulary):
    return vocabulary.decide(learn_links=False, learn_vectors=True)


POLICIES = {"usage": usage, "vectors": vectors, "fusion": choose}
