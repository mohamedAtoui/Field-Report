"""Read exact dependency pins without treating version ranges as installed versions."""

import re
import tomllib


def normalize(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def exact_pin(requirement: str, package: str) -> str | None:
    match = re.match(r"\s*([\w.-]+)(?:\[[^]]+\])?\s*==\s*([^\s;,#]+)", requirement)
    if match and normalize(match[1]) == normalize(package) and "*" not in match[2]:
        return match[2]
    return None


def pinned_version(documents: dict[str, str], package: str) -> tuple[str | None, str]:
    found: set[str] = set()
    sources = []
    for path, text in documents.items():
        pins = []
        try:
            if path.endswith("pyproject.toml"):
                data = tomllib.loads(text)
                pins = [
                    exact_pin(value, package)
                    for value in data.get("project", {}).get("dependencies", [])
                ]
            elif path.endswith("uv.lock"):
                data = tomllib.loads(text)
                pins = [
                    row.get("version")
                    for row in data.get("package", [])
                    if normalize(row.get("name", "")) == normalize(package)
                ]
            else:
                pins = [exact_pin(line, package) for line in text.splitlines()]
        except (tomllib.TOMLDecodeError, TypeError):
            continue
        values = {pin for pin in pins if pin}
        if values:
            sources.append(path)
            found.update(values)
    if len(found) == 1:
        return found.pop(), ", ".join(sources)
    return None, "conflicting pins" if found else "no exact pin found"
