from __future__ import annotations

import json
import re
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Iterable


class GraphError(Exception):
    """Ошибка входных данных или получения графа зависимостей."""


def load_test_repository(path: str | Path) -> dict[str, list[str]]:
    """Загружает тестовый граф из JSON: {"A": ["B", "C"], "B": []}."""
    file_path = Path(path)
    if not file_path.is_file():
        raise GraphError(f"Файл тестового репозитория не найден: {file_path}")
    try:
        raw = json.loads(file_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise GraphError(f"Некорректный JSON в {file_path}: {exc}") from exc
    if not isinstance(raw, dict):
        raise GraphError("Корень JSON должен быть объектом вида {\"A\": [\"B\"]}.")
    graph: dict[str, list[str]] = {}
    for package, dependencies in raw.items():
        if not isinstance(package, str) or not package:
            raise GraphError("Имена пакетов должны быть непустыми строками.")
        if not isinstance(dependencies, list) or not all(
            isinstance(item, str) and item for item in dependencies
        ):
            raise GraphError(f"Зависимости пакета '{package}' должны быть списком строк.")
        graph[package] = list(dict.fromkeys(dependencies))
    for deps in list(graph.values()):
        for dependency in deps:
            graph.setdefault(dependency, [])
    return graph


class DependencyGraph:
    def __init__(self, adjacency: dict[str, Iterable[str]]):
        self.adjacency = {
            node: list(dict.fromkeys(neighbors))
            for node, neighbors in adjacency.items()
        }
        for neighbors in list(self.adjacency.values()):
            for node in neighbors:
                self.adjacency.setdefault(node, [])

    def reachable_graph(self, root: str) -> dict[str, list[str]]:
        """Итеративный DFS без рекурсии; возвращает достижимую часть графа."""
        if root not in self.adjacency:
            raise GraphError(f"Пакет '{root}' не найден в графе.")
        visited: set[str] = set()
        result: dict[str, list[str]] = {}
        stack = [root]
        while stack:
            node = stack.pop()
            if node in visited:
                continue
            visited.add(node)
            neighbors = self.adjacency.get(node, [])
            result[node] = list(neighbors)
            for neighbor in reversed(neighbors):
                if neighbor not in visited:
                    stack.append(neighbor)
        return result

    def reverse_dependencies(self, target: str) -> set[str]:
        if target not in self.adjacency:
            raise GraphError(f"Пакет '{target}' не найден в графе.")
        reverse: dict[str, list[str]] = {node: [] for node in self.adjacency}
        for package, dependencies in self.adjacency.items():
            for dependency in dependencies:
                reverse.setdefault(dependency, []).append(package)
        found: set[str] = set()
        stack = list(reverse.get(target, []))
        while stack:
            package = stack.pop()
            if package == target or package in found:
                continue
            found.add(package)
            stack.extend(reverse.get(package, []))
        return found

    def find_cycles(self, root: str) -> list[list[str]]:
        """Поиск циклов итеративным DFS с тремя цветами вершин."""
        graph = self.reachable_graph(root)
        WHITE, GRAY, BLACK = 0, 1, 2
        color = {node: WHITE for node in graph}
        parent: dict[str, str] = {}
        cycles: list[list[str]] = []
        cycle_keys: set[tuple[str, ...]] = set()

        for start in graph:
            if color[start] != WHITE:
                continue
            color[start] = GRAY
            stack: list[tuple[str, int]] = [(start, 0)]
            while stack:
                node, index = stack[-1]
                neighbors = graph.get(node, [])
                if index >= len(neighbors):
                    color[node] = BLACK
                    stack.pop()
                    continue
                neighbor = neighbors[index]
                stack[-1] = (node, index + 1)
                if neighbor not in color:
                    continue
                if color[neighbor] == WHITE:
                    parent[neighbor] = node
                    color[neighbor] = GRAY
                    stack.append((neighbor, 0))
                elif color[neighbor] == GRAY:
                    path = [neighbor]
                    current = node
                    while current != neighbor and current in parent:
                        path.append(current)
                        current = parent[current]
                    path.append(neighbor)
                    path.reverse()
                    key = tuple(path)
                    if key not in cycle_keys:
                        cycle_keys.add(key)
                        cycles.append(path)
        return cycles

    def print_edges(self, root: str) -> None:
        graph = self.reachable_graph(root)
        for package in sorted(graph):
            deps = ", ".join(sorted(graph[package])) or "(нет)"
            print(f"{package} -> {deps}")

    def print_tree(self, root: str) -> None:
        """Печать дерева с защитой от повторного обхода циклов."""
        seen = {root}
        print(root)
        stack: list[tuple[str, str, bool]] = [
            (child, "", i == len(self.adjacency.get(root, [])) - 1)
            for i, child in reversed(list(enumerate(self.adjacency.get(root, []))))
        ]
        while stack:
            node, prefix, is_last = stack.pop()
            branch = "└── " if is_last else "├── "
            print(prefix + branch + node)
            if node in seen:
                print(prefix + ("    " if is_last else "│   ") + "↳ уже показан")
                continue
            seen.add(node)
            children = self.adjacency.get(node, [])
            next_prefix = prefix + ("    " if is_last else "│   ")
            for i, child in reversed(list(enumerate(children))):
                stack.append((child, next_prefix, i == len(children) - 1))


class CargoClient:
    """Минимальный клиент crates.io без Cargo и сторонних библиотек."""

    def __init__(self, repository_url: str = "https://crates.io"):
        self.repository_url = repository_url.rstrip("/")
        self.api_base = self.repository_url
        if self.repository_url.endswith("/"):
            self.api_base = self.repository_url.rstrip("/")

    def _get_json(self, url: str) -> dict:
        request = urllib.request.Request(
            url,
            headers={
                "User-Agent": "student-cargo-dependency-graph/1.0 (educational project)",
                "Accept": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=15) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            raise GraphError(f"HTTP {exc.code} при запросе {url}") from exc
        except urllib.error.URLError as exc:
            raise GraphError(f"Не удалось подключиться к {url}: {exc.reason}") from exc
        except json.JSONDecodeError as exc:
            raise GraphError(f"Сервер вернул некорректный JSON: {url}") from exc

    def _crate_info(self, name: str) -> dict:
        safe_name = urllib.parse.quote(name, safe="")
        return self._get_json(f"{self.api_base}/api/v1/crates/{safe_name}")

    @staticmethod
    def _version_tuple(version: str) -> tuple[int, int, int]:
        match = re.match(r"^(\d+)\.(\d+)\.(\d+)", version)
        if not match:
            return (0, 0, 0)
        return tuple(map(int, match.groups()))

    @classmethod
    def _matches_requirement(cls, version: str, requirement: str) -> bool:
        requirement = requirement.strip()
        if not requirement or requirement == "*":
            return True
        actual = cls._version_tuple(version)
        if actual == (0, 0, 0):
            return False
        # Поддержка наиболее распространённых требований Cargo:
        # ^1.2.3, ~1.2.3, >=1.2.3, =1.2.3 и простого 1.2.3.
        if requirement.startswith(">="):
            return actual >= cls._version_tuple(requirement[2:].strip())
        if requirement.startswith(">"):
            return actual > cls._version_tuple(requirement[1:].strip())
        if requirement.startswith("="):
            return actual == cls._version_tuple(requirement[1:].strip())
        if requirement.startswith("~"):
            wanted = cls._version_tuple(requirement[1:])
            return actual >= wanted and actual[:2] == wanted[:2]
        if requirement.startswith("^"):
            wanted = cls._version_tuple(requirement[1:])
            if wanted[0] > 0:
                return actual >= wanted and actual[0] == wanted[0]
            if wanted[1] > 0:
                return actual >= wanted and actual[:2] == wanted[:2]
            return actual >= wanted and actual[:3] == wanted[:3]
        wanted = cls._version_tuple(requirement)
        return actual == wanted if wanted != (0, 0, 0) else True

    def resolve_version(self, name: str, requirement: str) -> str:
        data = self._crate_info(name)
        versions = data.get("versions", [])
        candidates = [
            item for item in versions
            if not item.get("yanked", False)
            and self._matches_requirement(item.get("num", ""), requirement)
        ]
        if not candidates:
            raise GraphError(
                f"Не удалось подобрать версию пакета '{name}' под требование '{requirement}'."
            )
        candidates.sort(key=lambda item: self._version_tuple(item.get("num", "")), reverse=True)
        return candidates[0]["num"]

    def direct_dependencies(self, name: str, version: str = "latest") -> list[dict]:
        if version == "latest":
            version = self.resolve_version(name, "*")
        safe_name = urllib.parse.quote(name, safe="")
        safe_version = urllib.parse.quote(version, safe="")
        data = self._get_json(
            f"{self.api_base}/api/v1/crates/{safe_name}/{safe_version}/dependencies"
        )
        dependencies = []
        for item in data.get("dependencies", []):
            if item.get("kind") in (None, "normal", "build", "dev"):
                dependencies.append(item)
        return dependencies

    def build_graph(self, root_name: str, root_version: str = "latest") -> DependencyGraph:
        resolved_root = (
            self.resolve_version(root_name, "*")
            if root_version == "latest"
            else root_version
        )
        adjacency: dict[str, list[str]] = {}
        resolved: dict[str, str] = {root_name: resolved_root}
        visited: set[tuple[str, str]] = set()
        stack: list[tuple[str, str]] = [(root_name, resolved_root)]

        while stack:
            package, version = stack.pop()
            key = (package, version)
            if key in visited:
                continue
            visited.add(key)
            deps = self.direct_dependencies(package, version)
            names: list[str] = []
            for dep in deps:
                dep_name = dep.get("crate_id")
                requirement = dep.get("req", "*")
                if not dep_name:
                    continue
                names.append(dep_name)
                if dep_name not in resolved:
                    resolved[dep_name] = self.resolve_version(dep_name, requirement)
                dep_key = (dep_name, resolved[dep_name])
                if dep_key not in visited:
                    stack.append(dep_key)
            adjacency[package] = list(dict.fromkeys(names))
        return DependencyGraph(adjacency)
