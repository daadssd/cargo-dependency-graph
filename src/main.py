from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from dependency_graph import CargoClient, DependencyGraph, GraphError, load_test_repository


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Инструмент анализа графа зависимостей пакетов Rust/Cargo."
    )
    parser.add_argument("--package", required=True, help="Имя анализируемого пакета")
    parser.add_argument(
        "--repository",
        default="https://crates.io",
        help="URL репозитория Cargo (по умолчанию https://crates.io)",
    )
    parser.add_argument("--test-repo", help="Путь к JSON-файлу тестового репозитория")
    parser.add_argument(
        "--test-mode",
        action="store_true",
        help="Работать с тестовым репозиторием вместо сетевого источника",
    )
    parser.add_argument("--version", default="latest", help="Версия пакета (по умолчанию latest)")
    parser.add_argument(
        "--ascii-tree",
        action="store_true",
        help="Дополнительно вывести зависимости в виде ASCII-дерева",
    )
    parser.add_argument(
        "--reverse",
        action="store_true",
        help="Показать обратные зависимости анализируемого пакета",
    )
    parser.add_argument(
        "--config-only",
        action="store_true",
        help="Вывести параметры и завершить работу (демонстрация этапа 1)",
    )
    return parser


def print_config(args: argparse.Namespace) -> None:
    values = {
        "package": args.package,
        "repository": args.repository,
        "test_repo": args.test_repo or "(не задан)",
        "test_mode": args.test_mode,
        "version": args.version,
        "ascii_tree": args.ascii_tree,
        "reverse": args.reverse,
        "config_only": args.config_only,
    }
    print("Параметры запуска:")
    for key, value in values.items():
        print(f"{key} = {value}")


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    print_config(args)

    if args.config_only:
        return 0

    try:
        if args.test_mode:
            if not args.test_repo:
                raise GraphError("Для --test-mode необходимо указать --test-repo.")
            graph_data = load_test_repository(args.test_repo)
            graph = DependencyGraph(graph_data)
            root = args.package
            if root not in graph_data:
                raise GraphError(
                    f"Пакет '{root}' отсутствует в тестовом репозитории. "
                    f"Доступные пакеты: {', '.join(sorted(graph_data))}"
                )
        else:
            client = CargoClient(args.repository)
            graph = client.build_graph(args.package, args.version)
            root = args.package

        if args.reverse:
            result = graph.reverse_dependencies(root)
            print(f"\nОбратные зависимости для {root}:")
            if result:
                for name in sorted(result):
                    print(f"  {name}")
            else:
                print("  Не найдены.")
        else:
            print(f"\nГраф зависимостей для {root}:")
            graph.print_edges(root)
            if args.ascii_tree:
                print("\nASCII-дерево:")
                graph.print_tree(root)

        cycles = graph.find_cycles(root)
        if cycles:
            print("\nОбнаружены циклы:")
            for cycle in cycles:
                print("  " + " -> ".join(cycle))
        else:
            print("\nЦиклические зависимости не обнаружены.")
        return 0

    except (GraphError, OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"Ошибка: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
