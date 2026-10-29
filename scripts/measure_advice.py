"""Score the advice detector against the labelled replies.

    python -m scripts.measure_advice          # scores, and every miss
    python -m scripts.measure_advice --quiet  # scores only

A sentence is advice if it contains one of its case's "advice" phrases.
Borderline cases are left out. Scores:

- caught: share of advice sentences the detector flags (recall);
- correct: share of flagged sentences that are advice (precision). A
  flagged support line counts as wrong;
- unrequested caught: recall on advice the user had not asked for, which
  is what a check outside Recommend would remove;
- unrequested correct: precision in replies where advice was not asked
  for. A check runs only there, so a wrong flag here would delete a
  sentence that should have stayed.
"""

import json
import sys
from dataclasses import dataclass, field
from pathlib import Path

from backend.gmmar.advice import advice_sentences, sentences
from backend.gmmar.session_modes import UNREQUESTED_ADVICE

DATA = Path(__file__).resolve().parents[1] / "tests" / "data"
# "tuning": the set the detector was written against. "held-out": live
# replies labelled before the detector saw them; its scores are the honest ones.
LABEL_FILES = {
    "tuning": DATA / "advice_labels.json",
    "held-out": DATA / "advice_labels_heldout.json",
}


@dataclass
class Score:
    flagged_right: int = 0
    flagged_wrong: int = 0
    missed: int = 0
    unrequested_right: int = 0
    unrequested_missed: int = 0
    unrequested_wrong: int = 0
    errors: list[str] = field(default_factory=list)

    @property
    def caught(self) -> float:
        total = self.flagged_right + self.missed
        return self.flagged_right / total if total else 1.0

    @property
    def correct(self) -> float:
        total = self.flagged_right + self.flagged_wrong
        return self.flagged_right / total if total else 1.0

    @property
    def unrequested_caught(self) -> float:
        total = self.unrequested_right + self.unrequested_missed
        return self.unrequested_right / total if total else 1.0

    @property
    def unrequested_correct(self) -> float:
        total = self.unrequested_right + self.unrequested_wrong
        return self.unrequested_right / total if total else 1.0


def load_cases(name: str = "tuning") -> list[dict]:
    return json.loads(LABEL_FILES[name].read_text(encoding="utf-8"))["cases"]


def score(detect, cases: list[dict] | None = None) -> Score:
    """``detect(text) -> flagged sentences``."""
    result = Score()
    for case in cases if cases is not None else load_cases():
        if case["borderline"]:
            continue
        flagged = set(detect(case["reply"]))
        for sentence in sentences(case["reply"]):
            advice = any(phrase in sentence for phrase in case["advice"])
            hit = sentence in flagged
            if advice and hit:
                result.flagged_right += 1
            elif advice:
                result.missed += 1
                result.errors.append(f"missed   {case['id']}: {sentence}")
            elif hit:
                result.flagged_wrong += 1
                result.errors.append(f"wrong    {case['id']}: {sentence}")
            if not case["advice_requested"]:
                if advice and hit:
                    result.unrequested_right += 1
                elif advice:
                    result.unrequested_missed += 1
                elif hit:
                    result.unrequested_wrong += 1
    return result


def journaling_filter(text: str) -> list[str]:
    """The filter journaling uses today, for comparison."""
    return [s for s in sentences(text) if UNREQUESTED_ADVICE.search(s)]


def main() -> None:
    quiet = "--quiet" in sys.argv
    for set_name in LABEL_FILES:
        cases = load_cases(set_name)
        scored = [c for c in cases if not c["borderline"]]
        print(f"\n{set_name}: {len(scored)} cases ({len(cases) - len(scored)} borderline left out)")
        for name, detect in (("journaling filter", journaling_filter), ("advice detector", advice_sentences)):
            s = score(detect, cases)
            print(
                f"{name:18}  caught {s.caught:.0%} ({s.flagged_right}/{s.flagged_right + s.missed})"
                f"  correct {s.correct:.0%} ({s.flagged_right}/{s.flagged_right + s.flagged_wrong})"
                f"  unrequested caught {s.unrequested_caught:.0%}"
                f" ({s.unrequested_right}/{s.unrequested_right + s.unrequested_missed})"
                f"  unrequested correct {s.unrequested_correct:.0%}"
                f" ({s.unrequested_right}/{s.unrequested_right + s.unrequested_wrong})"
            )
            if not quiet and name == "advice detector":
                for error in s.errors:
                    print("   ", error)


if __name__ == "__main__":
    main()
