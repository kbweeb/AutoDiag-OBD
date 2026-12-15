"""
Understanding what the driver tells us ("I crashed into a taxi yesterday, the front is smashed").

  * Incident type: a trained text classifier (character + word n-grams -> logistic regression). Character
    n-grams make it tolerant of typos ("crashd", "acident") and spelling variants. It is trained on
    sentences generated from many phrasings, including Ghanaian English ("I jammed a trotro", "the car
    entered gutter"), and evaluated on hand-written sentences it never saw (data/incident_eval.json).
  * Where it was hit, how badly, and when: rules, because these are a small closed vocabulary and the
    rules are easy to read and fix.

Train:  python -m app.ml.incident_text      (writes models/incident_model.joblib, takes seconds)
"""
import json
import random
import re
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

import joblib
import numpy as np

from .incidents import INCIDENT_IDS

BASE = Path(__file__).resolve().parents[2]
MODEL_FILE = BASE / "models" / "incident_model.joblib"
EVAL_FILE = BASE / "data" / "incident_eval.json"
NONE = "none"
LABELS = INCIDENT_IDS + [NONE]
MIN_CONFIDENCE = 0.45

# ------------------------------------------------------------------ training sentence generator

_THINGS = ["a taxi", "a trotro", "a tro tro", "another car", "a truck", "a wall", "a pole", "a tree", "a bus",
           "an okada", "a motorbike", "a car in front of me", "the gate", "a barrier", "a pickup", "a goat",
           "a cow", "a dog", "the car ahead", "a parked car", "a kia", "a lorry", "a road sign", "a pillar"]
_DRIVER = ["I", "i", "My brother", "My wife", "My driver", "We", "My son", "The driver"]
_PRE = ["", "", "", "Hello, ", "Please help, ", "Hi ", "So ", "Yesterday was bad. ", "Boss, ", "Charley, "]
_TIME = ["", "", "", " yesterday", " this morning", " last night", " two days ago", " last week", " on Monday",
         " 3 days ago", " today", " on Friday", " a week ago", " some days ago", " earlier today"]
_TAIL = ["", "", "", " and now the engine light is on", " and now it is overheating", " and now it makes noise",
         " now it shakes", ". what is wrong?", ". what should I check?", ". is it safe to drive?",
         " and the temperature is going up", " and now it pulls to the left", " since then it is not the same",
         " and now it won't start well", ". the airbag light is on", " and coolant is leaking"]

_TEMPLATES = {
    "collision": [
        "{d} crashed into {x}{t}", "{d} hit {x}{t}", "{d} jammed {x}{t}", "{d} bashed {x}{t}",
        "{d} had an accident{t}", "{d} was in an accident{t}", "{d} had a small accident with {x}{t}",
        "{x} hit my car from behind{t}", "{x} rammed into my car{t}", "someone hit my car{t}",
        "my car was hit{t}", "{x} knocked my car{t}", "{d} collided with {x}{t}", "{d} rear-ended {x}{t}",
        "{d} got rear ended{t}", "{x} t-boned us{t}", "{d} had a head-on collision{t}", "the car somersaulted{t}",
        "the car rolled over{t}", "my car flipped{t}", "{d} ran into {x}{t}", "{d} smashed the front{t}",
        "{d} reversed into {x}{t}", "{d} had a fender bender{t}", "{d} crashed{t}", "car crash{t}",
        "accident{t}, front bumper damaged", "{x} jammed me from the side{t}", "{d} was involved in a collision{t}",
        "my front is damaged after hitting {x}{t}", "{d} lost control and hit {x}{t}", "{d} knocked {x}{t}",
        "{d} had a crash, the airbags deployed{t}", "{d} bumped into {x}{t}", "{d} scraped {x}{t}",
        "the car was hit on the driver side{t}", "{x} hit the passenger side{t}", "{d} struck {x}{t}",
        "{x} drove into the back of me{t}", "{x} drove into my car{t}", "{d} drove into {x}{t}",
        "{x} crashed into us{t}", "the car tumbled several times{t}", "the car turned over{t}",
        "{x} side-swiped my car{t}", "{x} reversed into my car{t}", "my car was damaged in a crash{t}",
    ],
    "underbody_strike": [
        "{d} hit a pothole{t}", "{d} hit a big pothole{t}", "{d} drove over a rock{t}", "{d} hit the kerb{t}",
        "{d} hit the curb hard{t}", "the car entered gutter{t}", "{d} fell into a gutter{t}", "{d} entered a gutter{t}",
        "the car scraped the ground{t}", "{d} bottomed out on a speed bump{t}", "{d} hit a speed bump too fast{t}",
        "something hit under the car{t}", "{d} drove over a stone and heard a bang under the engine{t}",
        "{d} hit a ditch{t}", "the sump hit a rock{t}", "{d} climbed the pavement{t}", "the car hit the ground hard{t}",
        "{d} drove into a hole on the road{t}", "{d} hit something under the car{t}", "the belly of the car hit a stone{t}",
    ],
    "flood": [
        "{d} drove through flood water{t}", "{d} drove through a flood{t}", "the car went into deep water{t}",
        "{d} crossed a flooded road{t}", "water entered the engine{t}", "the car was submerged{t}",
        "the car stalled in water{t}", "the rain flooded the road and {d} drove through it{t}",
        "water came inside the car{t}", "{d} drove through a river{t}", "the car was in the flood{t}",
        "{d} passed through water up to the doors{t}", "my car got flooded{t}", "{d} drove in heavy rain through deep water{t}",
        "the water was above the bumper{t}", "the car drank water{t}", "flood water got into the car{t}",
    ],
    "overheat_event": [
        "the engine overheated{t}", "the car overheated{t}", "my car boiled over{t}", "steam came out of the bonnet{t}",
        "{d} kept driving while the temperature was in the red{t}", "the temperature gauge went to the red{t}",
        "smoke came from the radiator{t}", "the coolant boiled{t}", "the engine got too hot and stopped{t}",
        "{d} drove with no coolant{t}", "the radiator was boiling{t}", "the car heated up and stopped{t}",
        "the engine was very hot and smoking{t}", "temperature went to maximum and {d} continued driving{t}",
        "the temperature needle went to the top{t}", "the gauge hit the top and {d} kept going{t}",
        "the temperature light came on and {d} drove on{t}",
    ],
    "bad_fuel": [
        "{d} put diesel in my petrol car{t}", "{d} put petrol in a diesel car{t}", "{d} used the wrong fuel{t}",
        "{d} bought fuel from a roadside seller{t}", "{d} bought fuel in gallons from the roadside{t}",
        "the fuel was bad{t}", "{d} think the fuel was adulterated{t}", "{d} filled the tank with kerosene mixed fuel{t}",
        "after refuelling the car started misbehaving{t}", "the filling station sold bad fuel{t}",
        "since {d} bought fuel the car is jerking{t}", "there was water in the fuel{t}", "{d} got contaminated fuel{t}",
        "{d} filled at a new station and now it knocks{t}",
    ],
    "ran_out_of_fuel": [
        "{d} ran out of fuel{t}", "the car ran out of petrol{t}", "the fuel finished on the road{t}",
        "{d} ran the tank dry{t}", "the tank went empty and the car stopped{t}", "{d} ran out of gas{t}",
        "fuel finished and {d} pushed the car{t}", "the car stopped because there was no fuel{t}",
        "{d} drove on reserve until it died{t}", "{d} ran out of diesel{t}",
    ],
    "battery_jump": [
        "the battery died{t}", "{d} jump started the car{t}", "the battery was flat{t}", "{d} had to jump the car{t}",
        "{d} boosted the car with another car{t}", "the car would not start so {d} jumped it{t}",
        "{d} connected the jumper cables wrong{t}", "the battery went down{t}", "{d} changed the battery{t}",
        "the battery was dead and {d} used cables{t}", "{d} left the lights on and the battery died{t}",
        "battery low, {d} pushed the car to start{t}", "{d} disconnected the battery{t}",
    ],
    "long_storage": [
        "the car was parked for 3 months", "the car has been sitting for a long time", "{d} didn't drive it for weeks",
        "the car was parked for a year", "{d} just came back from travel and the car was parked", "the car stood for months",
        "{d} haven't used the car since January", "the car was garaged for a long time", "it was parked for 6 months",
        "the car was abandoned for some time", "{d} have not driven it in ages", "it sat in the house for long",
    ],
    "recent_service": [
        "the mechanic changed the oil{t}", "{d} just did a service{t}", "{d} took it to the mechanic{t}",
        "the mechanic worked on it{t}", "{d} replaced the radiator{t}", "{d} changed the spark plugs{t}",
        "after the service the light came on", "{d} did a full service{t}", "the fitter repaired the engine{t}",
        "the mechanic fixed the car{t} and now there is a new problem", "{d} replaced the water pump{t}",
        "{d} had the timing belt changed{t}", "the garage changed the coolant{t}", "{d} installed a new battery{t}",
        "since the mechanic touched it{t} it is worse", "{d} fixed the gearbox{t}",
    ],
    NONE: [
        "the car shakes at idle", "the engine light is on", "it smells like fuel", "white smoke from the exhaust",
        "it won't start in the morning", "what is wrong with my car", "check my car please", "it makes noise when I brake",
        "the temperature goes high in traffic", "the car is jerking", "it vibrates at high speed", "the AC is not cold",
        "it uses too much fuel", "the car is slow when climbing", "there is a knocking sound", "the steering is hard",
        "black smoke when accelerating", "the car stalls at traffic lights", "is my car okay", "how is the engine",
        "the idle is rough", "the gear is slipping", "the car hesitates", "squealing noise from the engine",
        "the battery light is on", "it is consuming oil", "the fuel gauge is not working", "the car pulls to the right",
        "the temperature is high", "my car is overheating", "the car is losing power", "diagnose my car",
        "it is making a whining noise", "the car is hard to start", "there is a burning smell", "the brakes squeak",
        "car shaking at traffic light", "check engine light came on", "what does P0301 mean", "fuel consumption is high",
        "the car feels weak", "is it safe to drive", "give me a full check", "how many km until service",
        "the engine is noisy", "the radiator fan is always running", "the car smells like coolant",
        "is it safe for a long journey", "can I travel far with it", "should I take it on a long trip",
        "can it make it to Kumasi", "is the car good for a long drive", "how long can I drive it like this",
    ],
}


def _typo(word: str, rng: random.Random) -> str:
    if len(word) < 4:
        return word
    i = rng.randrange(1, len(word) - 1)
    op = rng.random()
    if op < 0.33:
        return word[:i] + word[i + 1:]                       # drop a letter
    if op < 0.66:
        return word[:i] + word[i + 1] + word[i] + word[i + 2:]  # swap
    return word[:i] + word[i] + word[i:]                     # double a letter


def generate(n_per_label: int = 1500, seed: int = 0) -> tuple[list[str], list[str]]:
    rng = random.Random(seed)
    texts, labels = [], []
    for label, templates in _TEMPLATES.items():
        for _ in range(n_per_label):
            s = rng.choice(templates).format(d=rng.choice(_DRIVER), x=rng.choice(_THINGS), t=rng.choice(_TIME))
            s = rng.choice(_PRE) + s + (rng.choice(_TAIL) if label != NONE else "")
            if rng.random() < 0.3:
                s = s.lower()
            if rng.random() < 0.25:
                s = " ".join(_typo(w, rng) if rng.random() < 0.2 else w for w in s.split())
            texts.append(s)
            labels.append(label)
    return texts, labels


def build_classifier():
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import FeatureUnion, Pipeline

    return Pipeline([
        ("features", FeatureUnion([
            ("chars", TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 5), sublinear_tf=True, min_df=2)),
            ("words", TfidfVectorizer(analyzer="word", ngram_range=(1, 2), sublinear_tf=True, min_df=2)),
        ])),
        ("clf", LogisticRegression(C=4.0, max_iter=3000, class_weight="balanced")),
    ])


def evaluate(model, path: Path = EVAL_FILE) -> dict:
    cases = json.loads(path.read_text(encoding="utf-8"))
    preds = [classify_with(model, c["text"])[0] for c in cases]
    wrong = [{"text": c["text"], "expected": c["incident"], "got": p}
             for c, p in zip(cases, preds) if p != c["incident"]]
    return {"cases": len(cases), "accuracy": round(1 - len(wrong) / len(cases), 3), "wrong": wrong}


FRESH_EVAL_FILE = BASE / "data" / "incident_eval_fresh.json"


def main():
    texts, labels = generate()
    model = build_classifier().fit(texts, labels)
    report = {"handWritten": evaluate(model), "fresh": evaluate(model, FRESH_EVAL_FILE)}
    print(f"trained on {len(texts)} generated sentences")
    for name, r in report.items():
        print(f"{name} test set: {r['accuracy']:.0%} of {r['cases']}")
        for w in r["wrong"]:
            print(f"  wrong: {w['text']!r} -> {w['got']} (expected {w['expected']})")
    MODEL_FILE.parent.mkdir(exist_ok=True)
    joblib.dump({"model": model, "labels": LABELS, "eval": report}, MODEL_FILE, compress=3)
    print(f"saved {MODEL_FILE}")


# ------------------------------------------------------------------ inference

_model_cache: dict = {}


def load_model():
    if "m" not in _model_cache:
        _model_cache["m"] = joblib.load(MODEL_FILE)["model"] if MODEL_FILE.exists() else None
    return _model_cache["m"]


def classify_with(model, text: str) -> tuple[str, float]:
    proba = model.predict_proba([text])[0]
    classes = list(model.classes_)
    order = np.argsort(-proba)
    best = classes[order[0]]
    if best != NONE and proba[order[0]] < MIN_CONFIDENCE:
        return NONE, float(proba[order[0]])
    return best, float(proba[order[0]])


def classify(text: str) -> tuple[str, float]:
    model = load_model()
    if model is None or not text or not text.strip():
        return NONE, 0.0
    return classify_with(model, text)


# ------------------------------------------------------------------ details by rules

_ZONES = [
    ("rollover", r"roll(ed)?\s*over|flip(ped)?|somersault|overturn|upside down|summersault"),
    ("rear", r"from (the )?(behind|back|rear)|rear[\s-]?end|rear[\s-]?ended|\bback of (my|the) car|\brear\b|\bboot\b|\btrunk\b|revers(ed|ing) into|\bbehind\b"),
    ("left", r"driver'?s?[\s-]?side|\bleft\b"),
    ("right", r"passenger'?s?[\s-]?side|\bright side\b|\bright\b(?! now)"),
    ("side", r"\bside\b|t[\s-]?bone|\bdoor\b"),
    ("front", r"\bfront\b|head[\s-]?on|bonnet|\bhood\b|bumper|grille|headlight|radiator|windscreen|windshield"),
]
_DROVE_INTO = r"\b(i|we|he|she|they|driver|brother|wife|son)\b.{0,25}\b(crash(ed)?|hit|jam(med)?|bash(ed)?|ran|rammed|bumped|knock(ed)?|collided|struck|smashed)\b"
_SEVERE = r"airbags?\s*(went off|deploy|open|came out|burst|popped)|total(l)?ed|write[\s-]?off|serious|\bbad(ly)?\b|\bhard\b|\bbig\b|high speed|at speed|head[\s-]?on|roll|flip|somersault|smashed|wrecked|destroyed|crushed"
_MINOR = r"\bsmall\b|\bminor\b|\blight(ly)?\b|\bslight(ly)?\b|fender[\s-]?bender|scrape[ds]?|\btap(ped)?\b|\bbump(ed)?\b|scratch"
_NUM_WORDS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
              "eight": 8, "nine": 9, "ten": 10, "few": 3, "couple": 2, "some": 3, "several": 4}
_WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]


@dataclass
class IncidentText:
    type: str
    confidence: float
    zone: str | None = None
    zone_assumed: bool = False
    severity: str | None = None
    days_ago: int | None = None
    airbags: bool = False


def _zone(text: str, incident: str) -> tuple[str | None, bool]:
    if incident != "collision":
        return None, False
    t = text.lower()
    for zone, pattern in _ZONES:
        if re.search(pattern, t):
            return zone, False
    if re.search(_DROVE_INTO, t):
        return "front", True      # driving into something is almost always a front impact
    return None, False


def _severity(text: str, speed_kph: float | None) -> str | None:
    t = text.lower()
    if re.search(_SEVERE, t) or (speed_kph is not None and speed_kph >= 50):
        return "severe"
    if re.search(_MINOR, t) or (speed_kph is not None and speed_kph < 20):
        return "minor"
    return None


def _speed(text: str) -> float | None:
    m = re.search(r"(\d{2,3})\s*(km/?h|kph|kmh|km per hour|mph)", text.lower())
    if not m:
        return None
    v = float(m.group(1))
    return v * 1.609 if m.group(2) == "mph" else v


def days_ago(text: str, today: date) -> int | None:
    t = text.lower()
    if re.search(r"\b(today|this morning|this afternoon|this evening|tonight|just now|an hour ago|earlier today)\b", t):
        return 0
    if re.search(r"\b(yesterday|last night)\b", t):
        return 1
    m = re.search(r"\b(\d+|a|an|one|two|three|four|five|six|seven|eight|nine|ten|few|couple|some|several)\s+(of\s+)?(day|week|month)s?\s+ago\b", t)
    if m:
        n = int(m.group(1)) if m.group(1).isdigit() else _NUM_WORDS.get(m.group(1), 1)
        return n * {"day": 1, "week": 7, "month": 30}[m.group(3)]
    if re.search(r"\blast week\b", t):
        return 7
    if re.search(r"\blast month\b", t):
        return 30
    for i, name in enumerate(_WEEKDAYS):
        if re.search(rf"\b(on |last )?{name}\b", t):
            back = (today.weekday() - i) % 7
            return back or 7
    return None


def understand(text: str | None, today: date) -> IncidentText | None:
    """What the driver described, or None if it is not an incident (just symptoms or a question)."""
    if not text:
        return None
    incident, conf = classify(text)
    if incident == NONE:
        return None
    zone, assumed = _zone(text, incident)
    return IncidentText(
        type=incident, confidence=round(conf, 3), zone=zone, zone_assumed=assumed,
        severity=_severity(text, _speed(text)), days_ago=days_ago(text, today),
        airbags=bool(re.search(r"airbags?\s*(went off|deploy|open|came out|burst|popped)", text.lower())),
    )


if __name__ == "__main__":
    main()
