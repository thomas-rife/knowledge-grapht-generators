"""One iteration of EM for batches of flips from two hidden coins."""
from __future__ import annotations

from math import comb

from ..core import FILL_BLANK, MCQ, STEPS, Generator, InvalidProblem, Option, Param, Problem, Step, Table


def _nearby(answer: float) -> list:
    return [answer + offset for offset in (0.05, -0.05, 0.1, -0.1, 0.15, -0.15)
            if 0 < answer + offset < 1]


def _model(rng) -> tuple[list[float], list[float]]:
    prior_tenths = rng.choice((2, 3, 4, 6, 7, 8))
    priors = [prior_tenths / 10, (10 - prior_tenths) / 10]
    biases = [weight / 10 for weight in rng.sample(range(2, 9), 2)]
    return priors, biases


def _likelihoods(heads: int, flips: int, biases: list[float]) -> list[float]:
    return [comb(flips, heads) * bias ** heads * (1 - bias) ** (flips - heads)
            for bias in biases]


def _responsibility(heads: int, flips: int, priors: list[float], biases: list[float]) -> float:
    a, b = _likelihoods(heads, flips, biases)
    prior_a, prior_b = priors
    return prior_a * a / (prior_a * a + prior_b * b)


class ExpectationStep(Generator):
    id = "em.e_step"
    summary = "Compute the posterior responsibility of a hidden coin for a batch of flips."
    concepts = ("expectation-maximization", "e-step", "posterior-responsibility")
    misconceptions = {
        "unnormalized": "Uses the prior times the likelihood without dividing by the total probability.",
        "ignored_prior": "Normalizes the likelihoods as if the two coins had equal prior probabilities.",
        "ignored_data": "Keeps the prior probability of coin A without using the observed flips.",
        "other_component": "Computes the posterior responsibility of coin B instead of coin A.",
    }
    formats = (MCQ, FILL_BLANK, STEPS)
    abs_tol = 0.0005
    params = {"flips": Param("Number of flips in the observed batch", 2, 8)}
    levels = {"easy": {"flips": 2}, "medium": {"flips": 4}, "hard": {"flips": 7}}

    def generate(self, rng, level) -> Problem:
        flips = level["flips"]
        if not isinstance(flips, int):
            raise ValueError("flips must be a whole number")
        heads = rng.randint(1, flips - 1)
        priors, biases = _model(rng)
        problem = Problem(
            prompt=(
                f"For each batch, choose one hidden coin and use it for every flip. This batch has {heads} "
                f"heads in {flips} flips. In the E-step, what is the probability that coin A generated "
                "this batch, given the current model below? Give a decimal to 3 places."
            ),
            data={"heads": heads, "flips": flips, "priors": priors, "biases": biases},
            tables=[Table("Current model", ["Coin", "Prior", "P(heads | coin)"],
                          [[coin, f"{prior:.1f}", f"{bias:.1f}"]
                           for coin, prior, bias in zip("AB", priors, biases)])],
        )
        answer = self.solve(problem)
        if not 0.05 < answer < 0.95 or abs(answer - priors[0]) < 0.02:
            raise InvalidProblem("the responsibility is extreme or the evidence has little effect")
        return problem

    def solve(self, problem: Problem) -> float:
        return _responsibility(**problem.data)

    def answer_options(self, problem: Problem, answer: float, rng) -> list:
        data = problem.data
        a, b = _likelihoods(data["heads"], data["flips"], data["biases"])
        prior_a = data["priors"][0]
        return [
            Option(prior_a * a, "unnormalized"),
            Option(a / (a + b), "ignored_prior"),
            Option(prior_a, "ignored_data"),
            Option(1 - answer, "other_component"),
        ] + _nearby(answer)

    def explain(self, problem: Problem, answer: float) -> list:
        data = problem.data
        heads, flips = data["heads"], data["flips"]
        biases = data["biases"]
        steps, joint = [], []
        for coin, prior, bias, likelihood in zip("AB", data["priors"], biases, _likelihoods(heads, flips, biases)):
            steps.append(Step(f"P(batch | {coin})", likelihood,
                              f"C({flips}, {heads}) × {bias:.1f}^{heads} × {1 - bias:.1f}^{flips - heads}"))
            joint.append(prior * likelihood)
            steps.append(Step(f"P({coin}, batch)", joint[-1], f"{prior:.1f} × {likelihood:.4g}", ask=True))
        evidence = sum(joint)
        steps.append(Step("P(batch)", evidence, "Sum the two joint probabilities.", ask=True))
        steps.append(Step("P(A | batch)", answer, f"{joint[0]:.4g} ÷ {evidence:.4g}"))
        return steps


def _weighted_counts(batches: list) -> list:
    return [(heads * weight, flips * weight) for heads, flips, weight in batches]


class MaximizationStep(Generator):
    id = "em.m_step"
    summary = "Update a coin's heads probability from soft E-step responsibilities."
    concepts = ("expectation-maximization", "m-step", "weighted-maximum-likelihood")
    misconceptions = {
        "unweighted": "Pools the raw counts without weighting batches by their responsibilities for coin A.",
        "unweighted_trials": "Weights the heads but divides by the raw number of flips.",
        "equal_batch_sizes": "Averages the batch heads rates using only responsibilities, ignoring the batch sizes.",
        "other_component": "Uses the responsibilities for coin B rather than coin A.",
    }
    formats = (MCQ, FILL_BLANK, STEPS)
    abs_tol = 0.0005
    params = {"batches": Param("Number of batches with E-step responsibilities", 2, 6)}
    levels = {"easy": {"batches": 2}, "medium": {"batches": 3}, "hard": {"batches": 5}}

    def generate(self, rng, level) -> Problem:
        count = level["batches"]
        if not isinstance(count, int):
            raise ValueError("batches must be a whole number")
        priors, biases = _model(rng)
        batches = []
        for _ in range(count):
            flips = rng.randint(2, 7)
            bias = biases[0] if rng.random() < priors[0] else biases[1]
            heads = sum(rng.random() < bias for _ in range(flips))
            weight = round(_responsibility(heads, flips, priors, biases), 3)
            batches.append([heads, flips, weight])
        if any(not 0 < weight < 1 for _, _, weight in batches):
            raise InvalidProblem("a rounded responsibility is 0 or 1")
        heads, flips, _ = zip(*batches)
        problem = Problem(
            prompt=(
                "Each batch was generated by one of two hidden coins. The E-step gives the probability "
                "that coin A generated each batch. In the M-step, what is the updated probability "
                "of heads on an individual flip of coin A? Use the responsibilities as shown and "
                "give a decimal to 3 places."
            ),
            data={"batches": batches},
            tables=[Table("Observed counts and E-step responsibilities",
                          ["Batch", "Heads", "Flips", "P(A | batch)"],
                          [[str(i), str(h), str(n), f"{weight:.3f}"]
                           for i, (h, n, weight) in enumerate(batches, 1)])],
        )
        if len(set(flips)) == 1 or abs(self.solve(problem) - sum(heads) / sum(flips)) < 0.025:
            raise InvalidProblem("batch size or responsibility has little effect on the estimate")
        return problem

    def solve(self, problem: Problem) -> float:
        heads, flips = zip(*_weighted_counts(problem.data["batches"]))
        return sum(heads) / sum(flips)

    def answer_options(self, problem: Problem, answer: float, rng) -> list:
        batches = problem.data["batches"]
        heads, flips, weights = zip(*batches)
        return [
            Option(sum(heads) / sum(flips), "unweighted"),
            Option(sum(h * w for h, _, w in batches) / sum(flips), "unweighted_trials"),
            Option(sum(w * h / n for h, n, w in batches) / sum(weights), "equal_batch_sizes"),
            Option(sum(h * (1 - w) for h, _, w in batches) / sum(n * (1 - w) for _, n, w in batches),
                   "other_component"),
        ] + _nearby(answer)

    def explain(self, problem: Problem, answer: float) -> list:
        batches = problem.data["batches"]
        counts = _weighted_counts(batches)
        steps = [
            Step(f"Batch {i}: expected heads and flips for coin A",
                 work=f"{weight:.3f} × {heads} = {eh:.3f}; {weight:.3f} × {flips} = {ef:.3f}")
            for i, ((heads, flips, weight), (eh, ef)) in enumerate(zip(batches, counts), 1)
        ]
        head_counts, flip_counts = zip(*counts)
        heads, flips = sum(head_counts), sum(flip_counts)
        return steps + [
            Step("Total expected heads for coin A", heads, ask=True),
            Step("Total expected flips for coin A", flips, ask=True),
            Step("Updated P(heads | A)", answer, f"{heads:.3f} ÷ {flips:.3f}"),
        ]
