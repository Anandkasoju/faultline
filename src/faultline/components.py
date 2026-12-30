"""Map NHTSA component names onto one set of system names.

Complaints, recalls and investigations use different vocabularies, and the vocabulary has
changed over the years. Without this step a recall for "SERVICE BRAKES, HYDRAULIC:..." would
never match a complaint filed under "SERVICE BRAKES".
"""

ALIASES = {
    "FUEL/PROPULSION SYSTEM": "FUEL SYSTEM",
    "ENGINE AND ENGINE COOLING": "ENGINE",
    "VISIBILITY/WIPER": "VISIBILITY",
    "ELECTRONIC STABILITY CONTROL (ESC)": "ELECTRONIC STABILITY CONTROL",
    "COMMUNICATIONS": "COMMUNICATION",
}

# Too vague to define a cluster or to match a recall.
UNSPECIFIC = {
    "",
    "UNKNOWN OR OTHER",
    "OTHER",
    "OTHER/UNKNOWN",
    "OTHER/I AM NOT SURE",
    "NONE",
    "UNKNOWN",
}


def normalize(detail: str) -> str:
    system = " ".join(detail.upper().split(":")[0].split(",")[0].split())
    return ALIASES.get(system, system)
