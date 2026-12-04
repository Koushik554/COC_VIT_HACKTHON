"""The detector's class list. FROZEN: the index of each name is its YOLO class id.

Training (ml/), pre-labelling (ml/gemini_prelabel.py) and inference (perception/yolo_detector.py)
all use this list, so a model trained today still maps correctly tomorrow.
Only ever APPEND new classes at the end; never reorder or delete (that would silently
relabel every trained model and dataset).
"""
CLASSES = [
    "town_hall", "clan_castle", "cannon", "archer_tower", "mortar", "air_defense", "wizard_tower",
    "air_sweeper", "hidden_tesla", "bomb_tower", "x_bow", "inferno_tower", "eagle_artillery",
    "scattershot", "gold_storage", "elixir_storage", "dark_storage", "gold_mine", "elixir_collector",
    "army_camp", "barracks", "laboratory", "spell_factory", "builder_hut", "wall",
]
CLASS_ID = {name: i for i, name in enumerate(CLASSES)}
