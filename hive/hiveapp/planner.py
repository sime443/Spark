"""Task planning rules shared by the local service and a future peer transport."""
import re
from textwrap import shorten


def checklist_pieces(criteria):
    """Return editable (title, done_when) pairs for two to 24 unchecked outcomes."""
    pieces = []
    for row in criteria.splitlines():
        line = re.sub(r"^\s*(?:[-*+]\s+|\d+[.)]\s+)?", "", row).strip()
        if not line or re.match(r"^\[[xX]\](?:\s|$)", line):
            continue
        line = re.sub(r"^\[ \]\s*", "", line).strip()
        if not line:
            continue
        title, separator, outcome = line.partition(" | ")
        title = title.strip()
        if len(title) > 160:
            title = shorten(title, width=160, placeholder="…")
        pieces.append((title, outcome.strip() if separator else line))
    return pieces if 2 <= len(pieces) <= 24 else []


def assign_members(member_ids, unfinished_counts, number_of_tasks):
    """Return one owner ID per task in input task order, without modifying the snapshot."""
    ids = sorted(set(member_ids))
    if number_of_tasks < 0 or (number_of_tasks and not ids):
        raise ValueError("Assignments need a nonnegative task count and eligible members.")
    loads = {ident: unfinished_counts.get(ident, 0) for ident in ids}
    owners = []
    for _ in range(number_of_tasks):
        person = min(ids, key=lambda ident: (loads[ident], ident))
        loads[person] += 1
        owners.append(person)
    return owners
