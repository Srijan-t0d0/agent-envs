# Shop corpus

Invented customers, orders and support messages for one shop, with the checks a
dataset needs before environments are built on it. Standard library only.

```sh
python -m shop_corpus generate runs/corpus/original --households 50000
python -m shop_corpus check runs/corpus/original
SHOP_CORPUS_KEY="$(openssl rand -hex 16)" \
  python -m shop_corpus anonymize runs/corpus/original runs/corpus/published
python -m shop_corpus benchmark runs/corpus/original
```

Results below are from 50,000 households: 87,313 customers, 217,826 orders and
108,830 messages, measured on a laptop on 28 December 2026.

## Quality

`check` reports repeated ids, broken links, messages about somebody else's order and
messages sent before their order. Tests damage a sound corpus in each of these ways
and expect it to be caught. `split_for_household` keeps a household on one side of a
training/evaluation split, so relatives never end up on both.

## Anonymization

Ids, names, emails and phones become stand-ins made with a secret key. One person gets
the same stand-in everywhere, so records stay linked. Message text is cleaned with the
sender's known details first, because no pattern recognises a name, and then with
patterns for other people's emails, phones and postcodes. The copy is not written if
any original identifier is left or any link is broken.

| | Before | After |
| --- | --- | --- |
| People unique on postcode and birth year | 96.5% | 0.0% |
| Smallest group sharing both | 1 | 728 |
| Orders unique on date and amount | 99.1% | 99.1% |

**This is not safe to call anonymous.** Someone who knows the day and price of one
purchase can still find that customer. Fixing it means blurring dates or amounts,
which would break tasks that depend on them. Three more limits:

- Whoever has the key can redo the mapping, so this is pseudonymization until the
  key is destroyed.
- A name of somebody who is not the sender stays in the text.
- The messages come from six templates. Real messages would be harder to clean.

## Loading and searching (SQLite)

| Load | Rows per second |
| --- | --- |
| One commit per row (first 2,000 rows) | 3,070 |
| One transaction | 626,736 |

| Query | Median ms | p95 ms |
| --- | --- | --- |
| Messages of a customer, no index | 9.9 | 12.8 |
| Messages of a customer, index | 0.03 | 0.15 |
| Text, full scan | 23.0 | 26.8 |
| Text, full-text index | 0.08 | 0.22 |

Building both indexes took 0.44 s. Each query ran 30 times with different arguments,
on a warm cache with one reader; nothing here measures concurrent use. The full-text
index matches whole words, while the scan also finds parts of words.

| Module | Job |
| --- | --- |
| `records.py` | The three record types and their files |
| `generate.py` | Makes a corpus from a seed |
| `quality.py` | Finds broken records; splits by household |
| `anonymize.py` | Replaces identities and blurs the rest |
| `privacy_risk.py` | Measures what anonymizing missed |
| `storage.py` | Tables, indexes and queries |
| `benchmark.py` | Times them |
