"""Collect candidate repositories by the libraries they declare, never by how their code looks.

Run with python -m repo_evidence.corpus.candidates OUTPUT.csv. Needs the GitHub CLI, signed in.
"""

import argparse
import csv
import json
from pathlib import Path
import re
import subprocess
import time


QUERIES = {
    "java": (("pom.xml", "build.gradle"), {
        "jwt": ("io.jsonwebtoken jjwt", "com.auth0 java-jwt"),
        "http": ("spring-cloud-starter-openfeign", "spring-boot-starter-webflux spring-boot-starter-web"),
        "messaging": ("spring-kafka", "spring-boot-starter-amqp"),
    }),
    "python": (("requirements.txt", "pyproject.toml"), {
        "jwt": ("PyJWT fastapi", "PyJWT flask", "python-jose fastapi", "PyJWT django"),
        "http": ("httpx fastapi", "requests flask"),
        "messaging": ("kafka-python", "confluent-kafka", "aiokafka", "pika"),
    }),
}
FIELDS = ("repository", "language", "commit", "jwt", "http", "messaging")


def github_search(query, page):
    command = ["gh", "api", "-X", "GET", "search/code", "-f", "q=" + query, "-f", "per_page=100", "-f", f"page={page}"]
    for _ in range(5):
        reply = subprocess.run(command, capture_output=True, text=True, encoding="utf-8")
        if reply.returncode == 0:
            time.sleep(6.5)  # Code search allows about ten requests a minute.
            return json.loads(reply.stdout)["items"]
        time.sleep(25)
    raise RuntimeError(f"GitHub search failed for {query!r}: {reply.stderr.strip()[:300]}")


def collect(search=github_search, pages=2):
    """One row per repository and language, with the declared libraries that found it."""
    rows = {}
    for language, (filenames, technologies) in QUERIES.items():
        for technology, libraries in technologies.items():
            for library in libraries:
                for filename in filenames:
                    for page in range(1, pages + 1):
                        items = search(f"{library} filename:{filename}", page)
                        for item in items:
                            commit = re.search(r"/blob/([0-9a-f]{40})/", item["html_url"])
                            # Forks and build files of nested modules would repeat other candidates.
                            if item["path"] != filename or item["repository"]["fork"] or not commit:
                                continue
                            name = item["repository"]["full_name"]
                            row = rows.setdefault((language, name), {"commit": commit[1]})
                            row.setdefault(technology, set()).add(library)
                        if len(items) < 100:
                            break
    return [{"repository": name, "language": language, "commit": row["commit"],
             **{t: "; ".join(sorted(row.get(t, ()))) for t in FIELDS[3:]}}
            for (language, name), row in sorted(rows.items())]


def main():
    parser = argparse.ArgumentParser(description="Collect candidate repositories by declared library.")
    parser.add_argument("output", type=Path, help="new CSV file")
    parser.add_argument("--pages", type=int, default=2, help="result pages of 100 per query")
    args = parser.parse_args()
    if args.output.exists():
        parser.error(f"{args.output} already exists")
    rows = collect(pages=args.pages)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    print(f"Saved {len(rows)} candidates to {args.output}")


if __name__ == "__main__":
    main()
