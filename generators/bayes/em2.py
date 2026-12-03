"""Symbolic EM for a Bayes net with one hidden node: assemble the E-step posterior and the M-step CPT update.

These are symbolic questions: no numbers, the answer is an expression.
Notation: x is a free value of X, x_t is X's observed value in row t, h′ is the summed-out copy of the hidden
value, I(x, x_t) is the indicator, Σ_t sums over the T rows of data.
"""
from __future__ import annotations

from ..core import MCQ, STEPS, Diagram, Generator, InvalidProblem, Option, Param, Problem, Step, Table
from ..graphs import DAG, draw

NAMES = "ABCDEF"


# ---------- graph ----------

def _graph(rng, nodes: int, max_parents: int) -> dict:
    """Random DAG in topological order A, B, C, ...; returns {node: sorted parents}."""
    names = NAMES[:nodes]
    parents = {names[0]: []}
    for i, name in enumerate(names[1:], 1):
        k = rng.randint(0 if i > 1 else 1, min(max_parents, i))
        parents[name] = sorted(rng.sample(names[:i], k))
    # reject disconnected graphs (union-find over undirected edges)
    root = {n: n for n in names}

    def find(n):
        while root[n] != n:
            n = root[n]
        return n
    for child, ps in parents.items():
        for p in ps:
            root[find(p)] = find(child)
    if len({find(n) for n in names}) > 1:
        raise InvalidProblem("graph is disconnected")
    return parents


def _children(parents: dict, node: str) -> list:
    return [c for c, ps in parents.items() if node in ps]


def _edges(parents: dict) -> str:
    return ", ".join(f"{p} → {c}" for c, ps in parents.items() for p in ps)


def _graph_diagram(parents: dict, hidden: str) -> Diagram:
    dag = DAG(tuple(parents), tuple((p, child) for child, ps in parents.items() for p in ps))
    return draw(dag, observed=[n for n in parents if n != hidden], query=hidden)


def _graph_table(parents: dict, hidden: str) -> Table:
    return Table("Bayes net (every row t has all observed nodes filled in)",
                 ["Node", "Parents", "Status"],
                 [[n, ", ".join(ps) or "—", "hidden" if n == hidden else "observed"]
                  for n, ps in parents.items()])


# ---------- formatting ----------

def _fmt(hidden: str, prime: tuple = ()):
    """Value formatter: hidden stays free (or primed), observed nodes get _t."""
    def f(var):
        v = var.lower()
        if var in prime:
            return v + "′"
        return v if var == hidden else v + "_t"
    return f


def _cpt(var: str, ps: list, fmt) -> str:
    return f"P({fmt(var)} | {', '.join(fmt(p) for p in ps)})" if ps else f"P({fmt(var)})"


def _product(factors: list, fmt) -> str:
    return " ".join(_cpt(v, ps, fmt) for v, ps in factors)


def _indicator(var: str) -> str:
    return f"I({var.lower()}, {var.lower()}_t)"


def _posterior(parents: dict, hidden: str) -> str:
    observed = [n for n in parents if n != hidden]
    return f"P({hidden.lower()} | {', '.join(n.lower() + '_t' for n in observed)})"


def _sum(terms: list) -> str:
    return "Σ_t (" + " ".join(terms) + ")" if terms else "T"


# ---------- E-step pieces ----------

def _e_factors(parents: dict, hidden: str) -> list:
    """The hidden node's own CPT and each child's CPT; every other CPT cancels."""
    return [(hidden, parents[hidden])] + [(c, parents[c]) for c in _children(parents, hidden)]


def _e_expression(num_factors, den_factors, hidden, *, sum_vars=None, prefix="", over_t=False):
    sum_vars = sum_vars or [hidden]
    num = prefix + _product(num_factors, _fmt(hidden))
    product = _product(den_factors, _fmt(hidden, tuple(sum_vars)))
    under = ",".join(v.lower() + "′" for v in sum_vars)
    den = f"Σ_{{{under}}} ({product})"
    if over_t:
        num, den = _sum([num]), _sum([den])
    return f"{num} / {den}"


def _split_parents(factors: list) -> list:
    """Misconception: P(x | p, q) written as P(x | p) P(x | q)."""
    out = []
    for v, ps in factors:
        out += [(v, [p]) for p in ps] if len(ps) > 1 else [(v, ps)]
    return out


def _drop_one_parent(factors: list, hidden: str) -> list:
    """Misconception: a multi-parent CPT loses a parent (only in the denominator copy)."""
    out, done = [], False
    for v, ps in factors:
        if not done and len(ps) > 1:
            keep = [p for p in ps if p != hidden][:-1] + ([hidden] if hidden in ps else [])
            if v == hidden:
                keep = ps[:-1]
            out.append((v, sorted(keep)))
            done = True
        else:
            out.append((v, ps))
    return out


class ExpressionEStep(Generator):
    id = "em.e_step_formula"
    summary = "Assemble the E-step posterior of a hidden Bayes-net node as a fraction of CPTs."
    concepts = ("expectation-maximization", "e-step", "posterior-inference", "bayes-net-factorization")
    misconceptions = {
        "unnormalized": "Writes only the numerator and forgets to divide by the sum over the hidden value.",
        "observed_indicators": "Multiplies in indicators I(x, x_t) for observed nodes; the E-step never uses indicators.",
        "summed_observed": "Sums over the observed nodes in the denominator as well as the hidden node.",
        "sum_over_rows": "Adds a Σ_t over data rows; the E-step is computed for one row at a time.",
        "missing_child": "Leaves out a child's CPT, which still depends on the hidden value.",
        "missing_own_cpt": "Leaves out the hidden node's own CPT (its prior or its CPT given its parents).",
        "split_parents": "Splits a multi-parent CPT P(x | p, q) into P(x | p) P(x | q).",
        "dropped_parent": "Copies the numerator into the denominator but drops a parent from a multi-parent CPT.",
    }
    formats = (MCQ, STEPS)
    params = {
        "nodes": Param("Number of nodes in the Bayes net", 3, 6),
        "max_parents": Param("Most parents any node may have", 1, 3),
    }
    levels = {"easy": {"nodes": 3, "max_parents": 1},
              "medium": {"nodes": 4, "max_parents": 2},
              "hard": {"nodes": 5, "max_parents": 2}}

    def generate(self, rng, level) -> Problem:
        nodes, max_parents = level["nodes"], level["max_parents"]
        if not isinstance(nodes, int) or not isinstance(max_parents, int):
            raise ValueError("nodes and max_parents must be whole numbers")
        parents = _graph(rng, nodes, max_parents)
        hidden = rng.choice(list(parents))
        if not _children(parents, hidden):
            raise InvalidProblem("a hidden leaf has a trivial posterior")
        factors = _e_factors(parents, hidden)
        if max_parents > 1 and nodes >= 5 and all(len(ps) < 2 for _, ps in factors):
            raise InvalidProblem("hard problems need a multi-parent CPT in the posterior")
        h = hidden.lower()
        problem = Problem(
            prompt=(
                f"Edges: {_edges(parents)}. Node {hidden} is hidden; every other node is observed in each row t. "
                f"In the E-step, which expression equals the posterior {_posterior(parents, hidden)}? "
                f"Use {h} for the free value, {h}′ for the summed-out copy, and x_t for observed values."
            ),
            data={"parents": parents, "hidden": hidden},
            diagram=_graph_diagram(parents, hidden),
            tables=[_graph_table(parents, hidden)],
        )
        return problem

    def solve(self, problem: Problem) -> str:
        parents, hidden = problem.data["parents"], problem.data["hidden"]
        factors = _e_factors(parents, hidden)
        return _e_expression(factors, factors, hidden)

    def answer_options(self, problem: Problem, answer: str, rng) -> list:
        parents, hidden = problem.data["parents"], problem.data["hidden"]
        factors = _e_factors(parents, hidden)
        observed_in_formula = sorted({v for v, ps in factors for v in [v, *ps]} - {hidden})
        options = [
            Option(_product(factors, _fmt(hidden)), "unnormalized"),
            Option(_e_expression(factors, factors, hidden,
                                 prefix=" ".join(_indicator(v) for v in observed_in_formula) + " "),
                   "observed_indicators"),
            Option(_e_expression(factors, factors, hidden, sum_vars=[hidden, *observed_in_formula]),
                   "summed_observed"),
            Option(_e_expression(factors, factors, hidden, over_t=True), "sum_over_rows"),
        ]
        if len(factors) > 1:
            dropped = factors[:-1]
            options.append(Option(_e_expression(dropped, dropped, hidden), "missing_child"))
            options.append(Option(_e_expression(factors[1:], factors[1:], hidden), "missing_own_cpt"))
        if any(len(ps) > 1 for _, ps in factors):
            split = _split_parents(factors)
            options.append(Option(_e_expression(split, split, hidden), "split_parents"))
            options.append(Option(_e_expression(factors, _drop_one_parent(factors, hidden), hidden),
                                  "dropped_parent"))
        rng.shuffle(options)
        return options

    def explain(self, problem: Problem, answer: str) -> list:
        parents, hidden = problem.data["parents"], problem.data["hidden"]
        factors = _e_factors(parents, hidden)
        fmt = _fmt(hidden)
        cancelled = [_cpt(v, ps, fmt) for v, ps in parents.items() if (v, ps) not in factors]
        num, den = answer.split(" / ")
        return [
            Step(f"{hidden}'s own CPT", work=_cpt(hidden, parents[hidden], fmt)
                 + (" (a root, so its prior stays)" if not parents[hidden] else " (given ALL its parents)")),
            Step(f"Children of {hidden} and their CPTs", work=_product(factors[1:], fmt)
                 + " (each given ALL its parents, observed values plugged in)"),
            Step("CPTs that cancel", work=(", ".join(cancelled) or "none")
                 + f" (no {hidden} inside, so they appear on top and bottom and cancel)"),
            Step("Numerator", num, "Multiply the CPTs that mention the hidden node.", ask=True),
            Step("Denominator", den, f"Exact copy with {hidden.lower()} primed, summed over {hidden.lower()}′ only.",
                 ask=True),
            Step(f"Posterior {_posterior(parents, hidden)}", answer, "Numerator ÷ denominator. No indicators, no Σ_t."),
        ]


# ---------- M-step pieces ----------

def _m_terms(parents: dict, hidden: str, target: str) -> tuple[list, list]:
    """Complete-data counts with the hidden node's indicator swapped for its posterior."""
    post = _posterior(parents, hidden)
    family = [target, *parents[target]]
    num = [_indicator(v) for v in family if v != hidden] + ([post] if hidden in family else [])
    den = [_indicator(p) for p in parents[target] if p != hidden] + ([post] if hidden in parents[target] else [])
    return num, den


class ExpressionMStep(Generator):
    id = "em.m_step_formula"
    summary = "Assemble the M-step update of a CPT from expected counts, with posteriors for the hidden node."
    concepts = ("expectation-maximization", "m-step", "expected-counts", "maximum-likelihood-cpt")
    misconceptions = {
        "indicator_for_hidden": "Keeps I(h, h_t) for the hidden node, which is never observed.",
        "cpt_not_posterior": "Uses the hidden node's CPT given its parents instead of its posterior given all observed nodes.",
        "partial_posterior": "Conditions the posterior only on observed nodes in this family, not on every observed node.",
        "denominator_T": "Divides by T even though the CPT is conditional on parents.",
        "counted_child": "Divides by the count of the child instead of the count of its parents.",
        "dropped_posterior": "Removes the hidden parent's posterior from the denominator along with the child's indicator.",
        "spurious_posterior": "Multiplies in the hidden posterior although the hidden node is not in this CPT.",
        "no_sum": "Leaves out Σ_t; the M-step always sums expected counts over the data rows.",
        "ignored_child": "Counts only the parents in both parts and ignores the value of the child.",
    }
    formats = (MCQ, STEPS)
    params = {
        "nodes": Param("Number of nodes in the Bayes net", 3, 6),
        "max_parents": Param("Most parents any node may have", 1, 3),
    }
    levels = {"easy": {"nodes": 3, "max_parents": 1},
              "medium": {"nodes": 4, "max_parents": 2},
              "hard": {"nodes": 5, "max_parents": 2}}

    def generate(self, rng, level) -> Problem:
        nodes, max_parents = level["nodes"], level["max_parents"]
        if not isinstance(nodes, int) or not isinstance(max_parents, int):
            raise ValueError("nodes and max_parents must be whole numbers")
        parents = _graph(rng, nodes, max_parents)
        hidden = rng.choice(list(parents))
        if not _children(parents, hidden):
            raise InvalidProblem("a hidden leaf drops out of the other updates")
        touching = [n for n in parents if n == hidden or hidden in parents[n]]
        # mostly CPTs that involve the hidden node; sometimes a fully observed one as a check
        pool = touching if rng.random() < 0.8 else [n for n in parents if n not in touching]
        if not pool:
            raise InvalidProblem("no CPT of the requested kind")
        target = rng.choice(pool)
        cpt = _cpt(target, parents[target], lambda v: v.lower())
        return Problem(
            prompt=(
                f"Edges: {_edges(parents)}. Node {hidden} is hidden; every other node is observed in each of the "
                f"T rows. The E-step gave the posterior {_posterior(parents, hidden)} for every row t. "
                f"In the M-step, which expression is the updated {cpt}?"
            ),
            data={"parents": parents, "hidden": hidden, "target": target},
            diagram=_graph_diagram(parents, hidden),
            tables=[_graph_table(parents, hidden)],
        )

    def solve(self, problem: Problem) -> str:
        num, den = _m_terms(**problem.data)
        return f"{_sum(num)} / {_sum(den)}"

    def answer_options(self, problem: Problem, answer: str, rng) -> list:
        parents, hidden, target = (problem.data[k] for k in ("parents", "hidden", "target"))
        num, den = _m_terms(parents, hidden, target)
        post = _posterior(parents, hidden)
        family = [target, *parents[target]]
        swap = lambda terms, new: [new if t == post else t for t in terms]
        options = [
            Option(f"{' '.join(num)} / ({' '.join(den) or 'T'})", "no_sum"),
            Option(f"{_sum(den)} / {_sum(den)}", "ignored_child"),
        ]
        child_piece = [post] if target == hidden else [_indicator(target)]
        if child_piece != num:
            options.append(Option(f"{_sum(num)} / {_sum(child_piece)}", "counted_child"))
        if den:
            options.append(Option(f"{_sum(num)} / T", "denominator_T"))
        if hidden in family:
            options.append(Option(f"{_sum(swap(num, _indicator(hidden)))} / {_sum(swap(den, _indicator(hidden)))}",
                                  "indicator_for_hidden"))
            own_cpt = _cpt(hidden, parents[hidden], _fmt(hidden))
            options.append(Option(f"{_sum(swap(num, own_cpt))} / {_sum(swap(den, own_cpt))}", "cpt_not_posterior"))
            local = sorted(v for v in family if v != hidden)
            blanket = {v for node, ps in _e_factors(parents, hidden) for v in (node, *ps)} - {hidden}
            if local and blanket.difference(local):
                partial = f"P({hidden.lower()} | {', '.join(v.lower() + '_t' for v in local)})"
                options.append(Option(f"{_sum(swap(num, partial))} / {_sum(swap(den, partial))}", "partial_posterior"))
        if hidden in parents[target]:
            options.append(Option(f"{_sum(num)} / {_sum([t for t in den if t != post])}", "dropped_posterior"))
        if hidden not in family:
            options.append(Option(f"{_sum(num + [post])} / {_sum(den + [post])}", "spurious_posterior"))
        rng.shuffle(options)
        return options

    def explain(self, problem: Problem, answer: str) -> list:
        parents, hidden, target = (problem.data[k] for k in ("parents", "hidden", "target"))
        family = [target, *parents[target]]
        complete_num = [_indicator(v) for v in family]
        complete_den = [_indicator(p) for p in parents[target]]
        num, den = _m_terms(parents, hidden, target)
        swap_note = (f"Replace I({hidden.lower()}, {hidden.lower()}_t) with the E-step posterior "
                     f"{_posterior(parents, hidden)}." if hidden in family
                     else f"{hidden} is not in this CPT, so nothing is replaced; it's plain counting.")
        return [
            Step("Complete-data counting formula",
                 work=f"{_sum(complete_num)} / {_sum(complete_den)}"
                 + ("  (a root: divide by T)" if not parents[target] else "  (child-and-parents ÷ parents)")),
            Step("Swap the hidden indicator", work=swap_note),
            Step("Numerator", _sum(num), "Expected count of the child value together with its parent values.",
                 ask=True),
            Step("Denominator", _sum(den), "Drop the child's piece, keep the parent pieces, and use T for a root.",
                 ask=True),
            Step("Update", answer, "Always Σ_t on top and bottom (or T for a root)."),
        ]
