"""Forward likelihood, backward likelihood, and Viterbi decoding for small discrete HMMs."""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass

from ..core import FILL_BLANK, MCQ, STEPS, Generator, InvalidProblem, Option, Param, Problem, Step, Table, normalize

PARAMS = {
    "states": Param("Number of hidden states", 2, 3),
    "length": Param("Number of observations", 2, 5),
}
LEVELS = {
    "easy": {"states": 2, "length": 2},
    "medium": {"states": 2, "length": 4},
    "hard": {"states": 3, "length": 5},
}


@dataclass
class HMM:
    # Probabilities are integer tenths. At time t (one-based), forward and
    # Viterbi scores have denominator 100**t; backward scores use 100**(T - t).
    initial: list[int]
    transitions: list[list[int]]
    emissions: list[list[int]]
    observations: list[int]

    @property
    def states(self) -> str:
        return "ABC"[:len(self.initial)]

    def initial_scores(self) -> list[int]:
        return [prior * emission[self.observations[0]] for prior, emission in zip(self.initial, self.emissions)]

    def incoming(self, previous: list[int], state: int) -> list[int]:
        return [score * row[state] for score, row in zip(previous, self.transitions)]

    def forward(self) -> list[list[int]]:
        rows = [self.initial_scores()]
        for obs in self.observations[1:]:
            rows.append([sum(self.incoming(rows[-1], state)) * emission[obs]
                         for state, emission in enumerate(self.emissions)])
        return rows

    def outgoing(self, following: list[int], state: int, obs: int) -> list[int]:
        return [transition * emission[obs] * score
                for transition, emission, score in zip(self.transitions[state], self.emissions, following)]

    def backward(self) -> list[list[int]]:
        rows = [[1] * len(self.states)]
        for obs in reversed(self.observations[1:]):
            rows.append([sum(self.outgoing(rows[-1], state, obs)) for state in range(len(self.states))])
        return rows[::-1]

    def viterbi(self) -> tuple[list[list[int]], list[list[list[int]]]]:
        scores, parents = [self.initial_scores()], []
        for obs in self.observations[1:]:
            row, back = [], []
            for state, emission in enumerate(self.emissions):
                incoming = self.incoming(scores[-1], state)
                best = max(incoming)
                row.append(best * emission[obs])
                back.append([i for i, score in enumerate(incoming) if score == best])
            scores.append(row)
            parents.append(back)
        return scores, parents


def _distribution(rng, states: int) -> list[int]:
    cuts = [0, *sorted(rng.sample(range(1, 10), states - 1)), 10]
    return [end - start for start, end in zip(cuts, cuts[1:])]


def _problem(rng, level, question: str) -> Problem:
    states, length = level["states"], level["length"]
    if not isinstance(states, int) or not isinstance(length, int):
        raise ValueError("states and length must be whole numbers")
    model = HMM(
        initial=_distribution(rng, states),
        transitions=[_distribution(rng, states) for _ in range(states)],
        emissions=[[10 - one, one] for one in rng.sample(range(2, 9), states)],
        observations=[rng.randrange(2) for _ in range(length)],
    )
    sequence = ", ".join(map(str, model.observations))
    return Problem(
        prompt=f"The hidden Markov model below emitted {sequence}, in that order. {question}",
        data=asdict(model),
        tables=[
            Table("Initial state probabilities", list(model.states), [[f"{p / 10:.1f}" for p in model.initial]]),
            Table("Transition probabilities", ["From / To", *model.states],
                  [[s, *(f"{p / 10:.1f}" for p in row)] for s, row in zip(model.states, model.transitions)]),
            Table("Emission probabilities", ["State", "P(0 | state)", "P(1 | state)"],
                  [[s, f"{zero / 10:.1f}", f"{one / 10:.1f}"]
                   for s, (zero, one) in zip(model.states, model.emissions)]),
        ],
    )


class ForwardLikelihood(Generator):
    id = "hmm.forward"
    summary = "Use the forward algorithm to compute the likelihood of an observation sequence."
    concepts = ("hidden-markov-models", "forward-algorithm", "sequence-likelihood")
    misconceptions = {
        "best_path": "Uses the single most likely path instead of summing over all hidden paths.",
        "best_final_state": "Uses only the largest final forward value instead of summing over final states.",
        "ignored_last_observation": "Stops one time step early and omits the final observation.",
        "independent_states": "Uses the initial state distribution at every time, ignoring transitions.",
        "only_first_observation": "Computes the probability of the first observation and ignores the rest.",
    }
    formats = (MCQ, FILL_BLANK, STEPS)
    abs_tol = 0.0005
    params, levels = PARAMS, LEVELS

    def generate(self, rng, level) -> Problem:
        problem = _problem(rng, level,
                           "Use the forward algorithm to find the probability of this entire observation sequence. "
                           "Keep full precision until the end and give a decimal to 3 places.")
        if self.solve(problem) < 0.005:
            raise InvalidProblem("the likelihood is too small to show at the requested precision")
        return problem

    def solve(self, problem: Problem) -> float:
        model = HMM(**problem.data)
        return sum(model.forward()[-1]) / 100 ** len(model.observations)

    def answer_options(self, problem: Problem, answer: float, rng) -> list:
        model = HMM(**problem.data)
        rows = model.forward()
        best, _ = model.viterbi()
        scale = 100 ** len(rows)
        independent = 1.0
        for obs in model.observations:
            independent *= sum(p * e[obs] for p, e in zip(model.initial, model.emissions)) / 100
        return [
            Option(max(best[-1]) / scale, "best_path"),
            Option(max(rows[-1]) / scale, "best_final_state"),
            Option(sum(rows[-2]) / (scale // 100), "ignored_last_observation"),
            Option(independent, "independent_states"),
            Option(sum(rows[0]) / 100, "only_first_observation"),
        ] + [answer + offset for offset in (0.02, 0.04, 0.06) if answer + offset < 1]

    def explain(self, problem: Problem, answer: float) -> list:
        model = HMM(**problem.data)
        rows = model.forward()
        steps = []
        for time, (obs, row) in enumerate(zip(model.observations, rows), 1):
            scale = 100 ** time
            for i, state in enumerate(model.states):
                emission = model.emissions[i][obs] / 10
                if time == 1:
                    work = f"π({state}) × P({obs} | {state}) = {model.initial[i] / 10:.1f} × {emission:.1f}"
                else:
                    terms = " + ".join(f"{prev / (scale // 100):.6g} × {trans[i] / 10:.1f}"
                                       for prev, trans in zip(rows[time - 2], model.transitions))
                    work = f"P({obs} | {state}) × sum of incoming probabilities = {emission:.1f} × ({terms})"
                steps.append(Step(f"α_{time}({state})", row[i] / scale, work, ask=time in (1, len(rows))))
        steps.append(Step("Sequence likelihood", answer, "Sum the final forward values over all states."))
        return steps


class BackwardLikelihood(Generator):
    id = "hmm.backward"
    summary = "Use the backward algorithm to find the likelihood of future observations given a hidden state."
    concepts = ("hidden-markov-models", "backward-algorithm", "sequence-likelihood")
    misconceptions = {
        "included_current_observation": "Multiplies by the current state's emission for an observation outside the suffix.",
        "best_next_state": "Keeps only the largest next-state contribution instead of summing over next states.",
        "skipped_next_observation": "Accounts for the transition but omits the next state's emission.",
        "used_terminal_value": "Uses the terminal value of 1 even though observations remain.",
    }
    formats = (MCQ, FILL_BLANK, STEPS)
    abs_tol = 0.0005
    params, levels = PARAMS, LEVELS

    def generate(self, rng, level) -> Problem:
        problem = _problem(rng, level, "Use the backward algorithm.")
        model = HMM(**problem.data)
        time = rng.randint(1, max(1, len(model.observations) - 2))
        state = rng.randrange(len(model.states))
        name = model.states[state]
        suffix = ", ".join(map(str, model.observations[time:]))
        problem.prompt += (
            f" Find β_{time}({name}): the probability of observing ({suffix}) after time {time}, "
            f"given that the hidden state at time {time} is {name}. "
            "Keep full precision until the end and give a decimal to 3 places."
        )
        problem.data = {"model": problem.data, "time": time, "state": state}
        if self.solve(problem) < 0.005:
            raise InvalidProblem("the likelihood is too small to show at the requested precision")
        return problem

    def solve(self, problem: Problem) -> float:
        model, time, state = self._unpack(problem)
        return model.backward()[time - 1][state] / 100 ** (len(model.observations) - time)

    def answer_options(self, problem: Problem, answer: float, rng) -> list:
        model, time, state = self._unpack(problem)
        following = model.backward()[time]
        scale = 100 ** (len(model.observations) - time)
        current = model.emissions[state][model.observations[time - 1]] / 10
        terms = model.outgoing(following, state, model.observations[time])
        skipped = sum(p * score for p, score in zip(model.transitions[state], following)) / (scale // 10)
        return [
            Option(answer * current, "included_current_observation"),
            Option(max(terms) / scale, "best_next_state"),
            Option(skipped, "skipped_next_observation"),
            Option(1.0, "used_terminal_value"),
        ] + [answer + offset for offset in (0.02, 0.04, 0.06) if answer + offset < 1]

    def explain(self, problem: Problem, answer: float) -> list:
        model, target, state = self._unpack(problem)
        rows = model.backward()
        end = len(rows)
        steps = [
            Step(f"Initialize β_{end}(s) for every state", 1, "No observations remain after the final time."),
            Step("Work backward", work="Sum over next states: transition × next emission × next backward value."),
        ]
        for time in range(end - 1, target - 1, -1):
            obs = model.observations[time]
            scale = 100 ** (end - time)
            following = rows[time]
            states = (state,) if time == target else range(len(model.states))
            for i in states:
                factors = [
                    f"{p / 10:.1f} × {e[obs] / 10:.1f} × {score / (scale // 100):.6g}"
                    for p, e, score in zip(model.transitions[i], model.emissions, following)
                ]
                if time == target:
                    terms = model.outgoing(following, i, obs)
                    for name, term, work in zip(model.states, terms, factors):
                        steps.append(Step(f"Contribution via state {name} at time {time + 1}",
                                          term / scale, work, ask=True))
                steps.append(Step(f"β_{time}({model.states[i]})", rows[time - 1][i] / scale, " + ".join(factors)))
        return steps

    @staticmethod
    def _unpack(problem: Problem) -> tuple[HMM, int, int]:
        data = problem.data
        return HMM(**data["model"]), data["time"], data["state"]


@dataclass(frozen=True)
class StatePath:
    """An ordered path, accepting compact or separated state labels."""
    states: str

    def __str__(self) -> str:
        return " → ".join(self.states)

    def accepts(self, response: str) -> bool:
        letters = re.sub(r"->|[\s,;→]", "", normalize(response))
        return letters == self.states.lower()


class ViterbiPath(Generator):
    id = "hmm.viterbi"
    summary = "Use the Viterbi algorithm to find the most likely ordered sequence of hidden states."
    concepts = ("hidden-markov-models", "viterbi-algorithm", "sequence-decoding")
    misconceptions = {
        "no_backtracking": "Picks the best prefix endpoint separately at every time instead of tracing one path.",
        "ignored_transitions": "Picks the state with the largest emission probability at every time.",
        "reversed_path": "Reports states in backtracking order instead of observation order.",
    }
    formats = (MCQ, FILL_BLANK, STEPS)
    params, levels = PARAMS, LEVELS

    def generate(self, rng, level) -> Problem:
        problem = _problem(rng, level,
                           "Use Viterbi to find the most likely hidden-state sequence. "
                           "Enter the state labels from first to last (e.g. A B A).")
        self.solve(problem)  # Retry ambiguous models before the harness constructs an answer.
        return problem

    def solve(self, problem: Problem) -> StatePath:
        model = HMM(**problem.data)
        scores, parents = model.viterbi()
        final = max(scores[-1])
        best = [i for i, score in enumerate(scores[-1]) if score == final]
        path = []
        for back in reversed([[]] + parents):
            if len(best) != 1:
                raise InvalidProblem("there is more than one most likely path")
            state = best[0]
            path.append(model.states[state])
            if back:
                best = back[state]
        return StatePath("".join(reversed(path)))

    def answer_options(self, problem: Problem, answer: StatePath, rng) -> list:
        model = HMM(**problem.data)
        scores, _ = model.viterbi()
        prefix = "".join(model.states[row.index(max(row))] for row in scores)
        emissions = "".join(model.states[max(range(len(model.states)), key=lambda i: model.emissions[i][obs])]
                            for obs in model.observations)
        shifted = answer.states.translate(str.maketrans(model.states, model.states[1:] + model.states[0]))
        return [
            Option(StatePath(prefix), "no_backtracking"),
            Option(StatePath(emissions), "ignored_transitions"),
            Option(StatePath(answer.states[::-1]), "reversed_path"),
            *[StatePath(answer.states[:i] + alternative + answer.states[i + 1:])
              for i, alternative in enumerate(shifted)],
            StatePath(shifted),
        ]

    def explain(self, problem: Problem, answer: StatePath) -> list:
        model = HMM(**problem.data)
        scores, parents = model.viterbi()
        steps = []
        for time, row in enumerate(scores, 1):
            obs = model.observations[time - 1]
            for i, state in enumerate(model.states):
                if time == 1:
                    work = f"π({state}) × P({obs} | {state})"
                else:
                    sources = " or ".join(model.states[j] for j in parents[time - 2][i])
                    work = f"P({obs} | {state}) × best incoming prefix score, from {sources}"
                steps.append(Step(f"δ_{time}({state})", row[i] / 100 ** time, work))
        for time in range(len(scores), 0, -1):
            work = "Pick the largest final score." if time == len(scores) else "Follow the backpointer."
            steps.append(Step(f"Best path: state at time {time}", answer.states[time - 1], work, ask=True))
        steps.append(Step("Most likely hidden path", answer, "Read the states in observation order."))
        return steps
