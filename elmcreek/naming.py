"""The farm and quarry names shown in the server layout."""
from dataclasses import dataclass

from .services import Refused

DEFAULT_FARM, DEFAULT_QUARRY = "Elmcreek", "Elm Creek Rock"


def clean(value, suffix):
    """Tidy a typed name. "Stonefield Quarry" and "Stonefield" mean the same."""
    words = value.split()
    if len(words) > 1 and words[-1].lower() == suffix:
        words = words[:-1]
    name = " ".join(words)
    if not 2 <= len(name) <= 30 or not all(c.isalnum() or c in " '-&." for c in name):
        raise Refused("Names need 2 to 30 letters, numbers, spaces or ' - & .")
    return name


@dataclass(frozen=True)
class Names:
    farm: str = DEFAULT_FARM
    quarry: str = DEFAULT_QUARRY

    @property
    def quarry_category(self):
        return f"⛏️ {self.quarry.upper()} QUARRY"

    @property
    def sawmill_category(self):
        # The sawmill follows the farm's name.
        farm = "Elm Creek" if self.farm == DEFAULT_FARM else self.farm
        return f"🌲 {farm.upper()} SAWMILL"

    @property
    def main_voice(self):
        return f"🎙️│{self.farm.replace(' ', '-')}-Main-Farm"

    @property
    def welcome_topic(self):
        return f"Welcome to the {self.farm} Farming Community."
