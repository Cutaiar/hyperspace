"""Helpers the graph resize tests share with other test modules."""


FACTORY_FRAME = (("shape.1", "scene.geometry"), ("scene", "composite.8.under"),
                 ("hands.1", "scene.8.geometry"),
                 ("scene.8", "composite.8.over"), ("composite.8", "composite.9.under"),
                 ("hands.1.guide", "composite.9.over"), ("hands.1", "hands.1.guide.hands"),
                 ("composite.9", "output.all.image"))
