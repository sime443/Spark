"""Keep two model suggestions and add complementary title or graph evidence."""

METHOD = "coverage"


def choose(a, b, c, rare):
    corroborated = [i for i in c[2:] if i in a or i in b]
    return c[:2] + (a[:1] if rare else []) + corroborated + b + a + c


def rrf(a, b, c, rare):
    def score(i):
        ranks = tuple(rows.index(i) + 1 if i in rows else 4 for rows in (c, b, a))
        return (
            sum(1 / (10 + rank) for rank in sorted(ranks) if rank <= 3),
            *(-r for r in ranks),
        )

    return sorted(dict.fromkeys(c + b + a), key=score, reverse=True)


def rotation(a, b, c, rare):
    order = []
    while len(order) < len(set(c + b + a)):
        for rows in (c, b, a):
            for i in rows:
                if i not in order:
                    order.append(i)
                    break
    return order


POLICIES = {"coverage": choose, "rrf": rrf, "rotation": rotation}
