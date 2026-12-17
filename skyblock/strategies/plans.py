"""Every strategy run once, for one rebuild of the workbook."""

from dataclasses import dataclass, field

from . import craft, flip, forge


@dataclass
class Plans:
    forge: list = field(default_factory=list)
    forge_unpriced: list = field(default_factory=list)
    routes: list = field(default_factory=list)        # forge.RouteUse for every priced recipe
    craft: list = field(default_factory=list)
    books_left_out: int = 0
    active: list = field(default_factory=list)
    patient: list = field(default_factory=list)


def run(profiles, recipes, settings, mayor_reduction, names, xp_costs):
    """`profiles` maps product ID to profile; `names` maps item ID to name."""
    forge_rows, unpriced, routes = forge.run(recipes, profiles, settings, mayor_reduction, names)
    craft_rows, left_out = craft.run(recipes, profiles, settings, xp_costs)
    return Plans(forge=forge_rows, forge_unpriced=unpriced, routes=routes, craft=craft_rows,
                 books_left_out=left_out, active=flip.active(profiles, settings),
                 patient=flip.patient(profiles, settings))
