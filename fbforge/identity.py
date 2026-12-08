# fbforge/fbforge/identity.py
import random
import secrets
import string
from dataclasses import dataclass

FEMALE = [
    "maya", "sofia", "elena", "aurelia", "camila", "isabela", "nadia", "lucia",
    "amara", "priya", "chiara", "marisol", "talia", "noemi", "esme", "daniela",
    "renata", "bianca", "adriana", "greta", "ines", "leila", "yasmin", "naomi",
    "vivian", "monica", "carmen", "dalia", "freya", "hazel", "iris", "june",
]

MALE = [
    "marcus", "diego", "tomas", "andre", "rafael", "mateo", "elias", "jonas",
    "luca", "nikolai", "omar", "santiago", "victor", "wesley", "xavier", "adrian",
    "bruno", "cesar", "darius", "emil", "felix", "gabriel", "hugo", "ivan",
    "julian", "karim", "leon", "milan", "noah", "oscar", "pablo", "quentin",
]

LAST = [
    "navaro", "delgado", "moretti", "hayes", "okafor", "silva", "kowalski", "reyes",
    "haddad", "vance", "mendoza", "castellanos", "lindqvist", "abara", "petrov",
    "mcclain", "ferrante", "santoro", "blackwood", "voss", "kimura", "alcazar",
    "duarte", "serrano", "calloway", "ishikawa", "marchetti", "valdez", "rourke",
    "salazar", "tanaka", "vecchio",
]


@dataclass
class Profile:
    email: str
    phone: str
    password: str
    first_name: str
    last_name: str
    day: str
    month: str
    year: str
    sex: str  # "1" female, "2" male


def random_password(length=16):
    core = string.ascii_letters + string.digits
    rng = secrets.SystemRandom()
    while True:
        body = "".join(secrets.choice(core) for _ in range(max(8, length - 3)))
        tail = (
            secrets.choice(string.ascii_uppercase)
            + secrets.choice(string.digits)
            + secrets.choice("!@#$%^&*")
        )
        chars = list(body + tail)
        rng.shuffle(chars)
        pw = "".join(chars)
        if any(c.islower() for c in pw) and any(c.isupper() for c in pw) and any(c.isdigit() for c in pw):
            return pw


def _name(value):
    value = value.strip()
    return value[:1].upper() + value[1:] if value else value


def build_profile(account):
    sex = str(account.get("sex") or random.choice(["1", "2"]))
    first = account.get("first_name") or random.choice(FEMALE if sex == "1" else MALE)
    last = account.get("last_name") or random.choice(LAST)
    return Profile(
        email=(account.get("email") or "").strip(),
        phone=(account.get("phone") or "").strip(),
        password=(account.get("password") or random_password()).strip(),
        first_name=_name(first),
        last_name=_name(last),
        day=str(account.get("day") or random.randint(1, 28)),
        month=str(account.get("month") or random.randint(1, 12)),
        year=str(account.get("year") or random.randint(1984, 2001)),
        sex=sex,
    )
