"""Map each concept only to its intended vocabulary."""

DOMAINS = {
    "symptoms": "diagnoses",
    "diagnoses": "diagnoses",
    "procedures": "procedures",
    "medications": "medications",
}


def domain_for(category):
    return DOMAINS.get(category.lower())


def valid_hits(ids, count):
    return [i for i in ids if 0 <= i < count]
