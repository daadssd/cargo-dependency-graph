import json
import tempfile
import unittest
from pathlib import Path

from src.dependency_graph import DependencyGraph, GraphError, load_test_repository


class DependencyGraphTests(unittest.TestCase):
    def setUp(self):
        self.graph = DependencyGraph({
            "A": ["B", "C"],
            "B": ["D"],
            "C": ["D"],
            "D": [],
        })

    def test_reachable_graph_uses_transitive_dependencies(self):
        result = self.graph.reachable_graph("A")
        self.assertEqual(set(result), {"A", "B", "C", "D"})

    def test_reverse_dependencies(self):
        self.assertEqual(self.graph.reverse_dependencies("D"), {"A", "B", "C"})

    def test_cycle_detection(self):
        graph = DependencyGraph({"A": ["B"], "B": ["C"], "C": ["A"]})
        self.assertTrue(graph.find_cycles("A"))

    def test_acyclic_graph(self):
        self.assertEqual(self.graph.find_cycles("A"), [])

    def test_load_test_repository(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "repo.json"
            path.write_text(json.dumps({"A": ["B"], "B": []}), encoding="utf-8")
            self.assertEqual(load_test_repository(path), {"A": ["B"], "B": []})


if __name__ == "__main__":
    unittest.main()
