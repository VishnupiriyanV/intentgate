"""Step 2 of the layer: find groups of tools a small model is likely to mix up.

Two tools are confusable when their descriptions embed close together, or when their names
end in the same action (music_set_volume / system_set_volume). Groups are connected components
of that graph. Callers can add or veto pairs by hand.
"""
import math

from . import ollama


def _norm(v):
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


def _action(name):
    parts = name.split("_")
    return "_".join(parts[-2:]) if len(parts) >= 2 else name


def default_namespace(name):
    """The tool's source. With MCP this is the server; here, the name prefix."""
    return name.split("_")[0]


def pairs(tools, threshold=0.75, extra=(), veto=(), namespace=default_namespace):
    """Return [(score, a, b)] for confusable tool pairs, highest first.

    Only pairs from *different* sources count: same action, different target
    (music volume vs system volume). Tools from one source are told apart by words,
    not by context, so they are left to the model."""
    names = [t["function"]["name"] for t in tools]
    docs = ["search_document: " + n.replace("_", " ") + ": " + t["function"]["description"]
            for n, t in zip(names, tools)]
    vecs = [_norm(v) for v in ollama.embed(docs)]
    veto = {frozenset(p) for p in veto}
    out = []
    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            a, b = names[i], names[j]
            if frozenset((a, b)) in veto:
                continue
            if namespace(a) == namespace(b):
                continue
            sim = sum(x * y for x, y in zip(vecs[i], vecs[j]))
            same_action = _action(a) == _action(b) and _action(a) != a
            if sim >= threshold or same_action:
                out.append((round(sim, 3), a, b))
    for a, b in extra:
        out.append((1.0, a, b))
    return sorted(out, reverse=True)


def groups(pair_list):
    """Connected components: {tool: frozenset(group)} for every tool in some pair."""
    parent = {}

    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for _, a, b in pair_list:
        parent[find(a)] = find(b)
    comps = {}
    for x in parent:
        comps.setdefault(find(x), set()).add(x)
    return {x: frozenset(comps[find(x)]) for x in parent}


def neighbors(pair_list):
    """{tool: [other tools it is directly confusable with, most similar first]}"""
    out = {}
    for sim, a, b in sorted(pair_list, reverse=True):
        out.setdefault(a, []).append(b)
        out.setdefault(b, []).append(a)
    return out
