"""Command line: generate, check, anonymize and benchmark a corpus."""

import argparse
import os
from pathlib import Path

from shop_corpus.anonymize import anonymize_corpus
from shop_corpus.benchmark import run_benchmark
from shop_corpus.generate import generate_corpus
from shop_corpus.privacy_risk import (
    find_leaks,
    first_name_leaks,
    share_of_orders_unique,
    share_unique,
    smallest_group,
)
from shop_corpus.quality import find_problems
from shop_corpus.records import Corpus, read_corpus, write_corpus

KEY_VARIABLE = "SHOP_CORPUS_KEY"


def print_sizes(corpus: Corpus) -> None:
    print(
        f"{len(corpus.customers):,} customers, {len(corpus.orders):,} orders,"
        f" {len(corpus.messages):,} messages"
    )


def anonymize_folder(source: Path, target: Path) -> None:
    """Write the anonymized corpus only if no original identifier is left in it."""
    key = os.environ.get(KEY_VARIABLE)
    if key is None:
        raise SystemExit(f"set {KEY_VARIABLE} to a secret of at least 16 characters")
    original = read_corpus(source)
    published = anonymize_corpus(original, key.encode())
    leaks = find_leaks(original, published)
    name_leaks = first_name_leaks(original, published)
    problems = find_problems(published)
    if leaks or name_leaks or problems:
        raise SystemExit(
            f"not written: {len(leaks)} identifiers and {name_leaks} names left,"
            f" {len(problems)} broken records"
        )
    write_corpus(published, target)
    for label, corpus in (("before", original), ("after", published)):
        print(
            f"{label}: {share_unique(corpus.customers):.1%} of people are unique on"
            f" postcode and birth year (smallest group"
            f" {smallest_group(corpus.customers)}); {share_of_orders_unique(corpus):.1%}"
            " of orders are unique on date and amount"
        )


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m shop_corpus")
    commands = parser.add_subparsers(dest="command", required=True)
    generate = commands.add_parser("generate", help="write a new corpus")
    generate.add_argument("folder", type=Path)
    generate.add_argument("--households", type=int, default=2_000)
    generate.add_argument("--seed", type=int, default=11)
    check = commands.add_parser("check", help="look for broken records")
    check.add_argument("folder", type=Path)
    anonymize = commands.add_parser("anonymize", help="write an anonymized copy")
    anonymize.add_argument("source", type=Path)
    anonymize.add_argument("target", type=Path)
    benchmark = commands.add_parser("benchmark", help="time loading and searching")
    benchmark.add_argument("folder", type=Path)
    options = parser.parse_args()

    if options.command == "generate":
        corpus = generate_corpus(options.households, options.seed)
        write_corpus(corpus, options.folder)
        print_sizes(corpus)
    elif options.command == "check":
        corpus = read_corpus(options.folder)
        print_sizes(corpus)
        problems = find_problems(corpus)
        print("\n".join(problems) or "no problems")
        raise SystemExit(1 if problems else 0)
    elif options.command == "anonymize":
        anonymize_folder(options.source, options.target)
    else:
        print(run_benchmark(read_corpus(options.folder)))


if __name__ == "__main__":
    main()
