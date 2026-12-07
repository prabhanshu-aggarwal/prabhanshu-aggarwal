"""A small, honest model of a grounded answer: retrieve, draft, verify every citation.

The "Grounded answers" card on the profile is drawn from this module, the same way the
city scene is drawn from the idempotent consumer: nothing in the animation is scripted
by hand except the draft itself.

    1. retrieve()  ranks the sources for a question with character-trigram TF-IDF
                   (a tiny stand-in for embeddings), after expanding acronyms like RAG.
    2. draft()     is the answer as a model might first write it: one claim per sentence,
                   each with a citation. One citation deliberately points at the wrong
                   source, because that is the failure worth testing for.
    3. verify()    checks each claim against the source it cites. A claim is supported
                   when most of its content words appear in that source. If the cited
                   source does not support it, the best supporting source is found and
                   the citation is corrected; if none supports it, the claim is flagged.

Run it to see the trace:  python3 scripts/grounded.py
"""
from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass

QUESTION = "Who can build our production RAG system?"
EXPANSIONS = {"rag": "retrieval augmented generation", "llm": "large language model", "api": "application programming interface"}
STOPWORDS = set("""a an and are as at be by for from has have he her his i in into is it its more of on or our over she
than that the their them they this to was we were what when where which who whom why will with can than so""".split())
SUPPORT_THRESHOLD = 0.6


@dataclass(frozen=True)
class Source:
    id: int
    title: str
    where: str
    text: str


@dataclass(frozen=True)
class Claim:
    text: str
    cited: int  # source id as drafted


@dataclass(frozen=True)
class Verdict:
    claim: Claim
    support: float  # support of the cited source
    status: str  # "supported", "corrected" or "unsupported"
    final: int | None  # source id after verification


def stem(word: str) -> str:
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 5 and word.endswith("ing"):
        return word[:-3]
    if len(word) > 4 and word.endswith("ed"):
        return word[:-2]
    if len(word) > 4 and word.endswith("es") and word[-3] in "sxz":
        return word[:-2]
    if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
        return word[:-1]
    return word


def content_words(text: str) -> list[str]:
    words = re.findall(r"[a-z0-9]+", text.lower())
    return [stem(w) for w in words if w not in STOPWORDS]


def expand(question: str) -> str:
    return " ".join(EXPANSIONS.get(w, w) for w in re.findall(r"[a-z0-9]+", question.lower()))


def _trigrams(text: str) -> Counter:
    grams: Counter = Counter()
    for word in content_words(text):
        padded = f" {word} "
        grams.update(padded[i:i + 3] for i in range(len(padded) - 2))
    return grams


def retrieve(question: str, sources: list[Source], k: int = 5) -> list[tuple[Source, float]]:
    """Rank sources by cosine similarity of TF-IDF weighted character trigrams."""
    docs = {s.id: _trigrams(s.text + " " + s.title) for s in sources}
    df: Counter = Counter()
    for grams in docs.values():
        df.update(grams.keys())
    n = len(sources)

    def weigh(grams: Counter) -> dict[str, float]:
        return {g: c * math.log(1 + n / df.get(g, 0.5)) for g, c in grams.items()}

    q = weigh(_trigrams(expand(question)))
    qn = math.sqrt(sum(v * v for v in q.values())) or 1.0
    ranked = []
    for s in sources:
        d = weigh(docs[s.id])
        dn = math.sqrt(sum(v * v for v in d.values())) or 1.0
        ranked.append((s, sum(q[g] * d.get(g, 0.0) for g in q) / (qn * dn)))
    return sorted(ranked, key=lambda t: -t[1])[:k]


def support(claim: str, source: Source) -> float:
    """Share of the claim's content words that appear in the source."""
    words = content_words(claim)
    have = set(content_words(source.text + " " + source.title))
    return sum(w in have for w in words) / max(1, len(words))


def verify(claims: list[Claim], sources: list[Source], threshold: float = SUPPORT_THRESHOLD) -> list[Verdict]:
    by_id = {s.id: s for s in sources}
    verdicts = []
    for claim in claims:
        score = support(claim.text, by_id[claim.cited]) if claim.cited in by_id else 0.0
        if score >= threshold:
            verdicts.append(Verdict(claim, score, "supported", claim.cited))
            continue
        best = max(sources, key=lambda s: support(claim.text, s))
        if support(claim.text, best) >= threshold:
            verdicts.append(Verdict(claim, score, "corrected", best.id))
        else:
            verdicts.append(Verdict(claim, score, "unsupported", None))
    return verdicts


def corpus(data: dict) -> list[Source]:
    """What the profile knows, each fact tied to where it comes from. Numbers are live."""
    return [
        Source(1, "Profile README", "github.com/prabhanshu-aggarwal",
               "Prabhanshu Aggarwal is a Senior AI Developer in Toronto, Canada. He builds retrieval-augmented generation "
               "applications, Python APIs and streaming data pipelines. His background in test automation shapes how he works: "
               "he cares about what happens when a model retrieves the wrong source or a service receives the same event twice."),
        Source(2, "Education", "Western University",
               "He earned an MSc in Computer Science at Western University, where he supported more than 100 students "
               "as a Python teaching assistant."),
        Source(3, "glyphroom", "github.com/prabhanshu-aggarwal/glyphroom",
               "glyphroom turns a selfie into a living portrait made of text characters and runs fully in the browser."),
        Source(4, "GitHub activity", "profile-data.json, refreshed daily",
               f"On GitHub since {data['created'][:4]}, with {data['commits']} commits across {data['repos_total']} "
               f"repositories and {data['pull_requests']} pull requests."),
        Source(5, "Data_Structure_and_Algo", "github.com/prabhanshu-aggarwal/Data_Structure_and_Algo",
               "Data structures and algorithms in Python: trees, graphs, sorting, recursion and threading."),
    ]


def draft(data: dict) -> list[Claim]:
    """The first draft of the answer. Claim 4 cites the wrong source on purpose."""
    return [
        Claim("Prabhanshu Aggarwal, a Senior AI Developer in Toronto.", 1),
        Claim("He builds retrieval-augmented generation applications, Python APIs and streaming data pipelines.", 1),
        Claim("His background in test automation means he checks what happens when a model retrieves the wrong source.", 1),
        Claim("He earned an MSc in Computer Science at Western University and supported more than 100 students "
              "as a Python teaching assistant.", 4),
        Claim(f"He has made {data['commits']} commits across {data['repos_total']} repositories on GitHub since "
              f"{data['created'][:4]}.", 4),
    ]


def run(data: dict, k: int = 4) -> tuple[list[tuple[Source, float]], list[Verdict]]:
    """Retrieve the top k sources, then verify the draft against those sources only."""
    ranked = retrieve(QUESTION, corpus(data), k)
    return ranked, verify(draft(data), [s for s, _ in ranked])


if __name__ == "__main__":
    import json
    from pathlib import Path

    saved = json.loads((Path(__file__).resolve().parent.parent / "assets" / "profile-data.json").read_text())
    ranked, verdicts = run(saved)
    print(f"Q: {QUESTION}\n   expanded: {expand(QUESTION)}\n")
    for source, score in ranked:
        print(f"  [{source.id}] {score:.3f}  {source.title}")
    print()
    for v in verdicts:
        arrow = f"[{v.claim.cited}]" + (f" -> [{v.final}]" if v.final != v.claim.cited else "")
        print(f"  {v.status:<11} support {v.support:.2f}  {arrow:<10} {v.claim.text}")
