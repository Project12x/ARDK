from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from animation_fsm import AnimationFSM, AnimationState, Transition
from genesis_anim_tree import export_tree


class Trees(unittest.TestCase):
    def setUp(self):
        self.graph = AnimationFSM("runner")
        for name in ("base", "run", "hit"):
            self.graph.add_state(AnimationState(name))
        self.run = self.graph.states["run"]
        self.run.metadata = dict(parent="base", frames=[[3, 2, 5]])

    def test_priority(self):
        self.graph.states["base"].add_transition(Transition("hit", "damage", 3))
        self.run.add_transition(Transition("base", "!move"))
        out = export_tree(self.graph, dict(move=1, damage=2))
        self.assertIn("{2, 0, 2, 0},\n    {0, 1, 0, 0}", out)
        self.assertIn("{3, 5, 2}", out)

    def test_bad_graphs(self):
        for meta in (dict(parent="run"), dict(parent="absent"), dict(frames=[]),
                     dict(frames=[[0, 0, 0]]), dict(frames=[[1, 2, 65536]])):
            self.run.metadata = meta
            with self.assertRaises(ValueError):
                export_tree(self.graph, {})

    def test_bad_edges(self):
        for cond in ("true;", "anim_complete", "unknown"):
            self.run.transitions = [Transition("base", cond)]
            with self.assertRaises(ValueError):
                export_tree(self.graph, {})
