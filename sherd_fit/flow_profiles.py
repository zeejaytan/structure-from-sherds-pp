"""Named desktop comparisons. Keep this module free of numeric dependencies."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Profile:
    title: str
    models: tuple[str, ...]
    help: str
    context: str | tuple[str, ...] = "standard"

    def context_for(self, model):
        slot = self.models.index(model)
        if isinstance(self.context, str):
            return self.context
        return self.context[slot]


PROFILES = {
    "none": Profile("Geometry only", (), "Fit the scans without running a learned model."),
    "garf-worn": Profile("GARF · worn", ("garf-lora",),
                         "Suggest rigid positions using the wear-trained GARF adapter."),
    "sections": Profile("GARF · whole sections", ("garf-lora",),
                        "Move fitted sections as one with worn GARF. Slow, experimental.", "sections"),
    "explore": Profile("GARF · extended search", ("garf-lora",),
                       "Try loose pieces in broad and local groups, then move fitted sections. "
                       "Slow. Each random start votes once.", "explore"),
    "combined": Profile("GARF + TORA + MOCA · extended", ("garf-lora", "tora", "moca"),
                        "Run extended worn GARF, base TORA on whole sections and MOCA on the pile. "
                        "Allow extra time.", ("explore", "sections", "standard")),
    "tora-worn": Profile("TORA · worn", ("tora-lora",),
                         "Predict point movements with the wear-trained TORA adapter, then fit rigid pieces."),
    "paired": Profile("Both worn models", ("garf-lora", "tora-lora"),
                      "Check the same scans with both implementations of wear training."),
    "sorted": Profile("MOCA then GARF · worn", ("moca", "garf-lora"),
                      "Use MOCA to suggest which sherds to show GARF together. Groups can be wrong.",
                      "sorted"),
    "compare": Profile("Base, worn and MOCA",
                       ("garf", "garf-lora", "tora", "tora-lora", "moca"),
                       "Compare both versions of GARF and TORA with the same random starts. "
                       "Inspect MOCA groups separately."),
    "garf": Profile("GARF · base", ("garf",), "Predict one rigid movement per sherd."),
    "tora": Profile("TORA · base", ("tora",), "Fit rigid sherds to predicted point movements."),
    "moca": Profile("MOCA", ("moca",),
                    "Inspect possible vessel groups and positions without supplying the vessel count."),
    "local": Profile("GARF · local worn", ("garf-lora",),
                     "Test small groups chosen from the breaks. Slower on large trays.", "local"),
    "centred": Profile("GARF then TORA · worn", ("garf-lora", "tora-lora"),
                       "Use GARF to estimate TORA’s reference position in each group. Experimental.",
                       "centred"),
    "local-pair": Profile("GARF · compare local", ("garf", "garf-lora"),
                          "Compare base and worn GARF on the same small groups.", "local"),
    "free": Profile("TORA · free worn", ("tora-lora",),
                    "Allow the largest piece to move as well. Experimental.", "free"),
}


def model_request(models="none", draws=3, extend=False):
    if (models not in PROFILES or type(draws) is not int or not 1 <= draws <= 10
            or type(extend) is not bool or (models == "none" and extend)):
        raise ValueError("choose a model comparison and 1 to 10 draws")
    if models == "none":
        return None
    return dict(models=models, draws=draws, extend=extend)
