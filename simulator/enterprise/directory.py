"""The people and the computers of a company: always the same for a scenario, whatever the day."""

import ipaddress
from dataclasses import dataclass
from functools import lru_cache
from random import Random

from simulator import engine

FIRST = (
    "Alessia",
    "Andrea",
    "Anna",
    "Antonio",
    "Barbara",
    "Carla",
    "Chiara",
    "Claudio",
    "Cristina",
    "Daniele",
    "Davide",
    "Elena",
    "Elisa",
    "Emanuele",
    "Enrico",
    "Fabio",
    "Federica",
    "Filippo",
    "Francesca",
    "Gabriele",
    "Giacomo",
    "Giorgia",
    "Giovanni",
    "Giulia",
    "Ilaria",
    "Irene",
    "Laura",
    "Lorenzo",
    "Luca",
    "Lucia",
    "Marco",
    "Marta",
    "Matteo",
    "Michele",
    "Monica",
    "Nicola",
    "Paola",
    "Paolo",
    "Pietro",
    "Roberta",
    "Sara",
    "Simone",
    "Sofia",
    "Stefano",
    "Valentina",
    "Vittorio",
)
LAST = (
    "Amato",
    "Barone",
    "Basile",
    "Battaglia",
    "Bellini",
    "Benedetti",
    "Bernardi",
    "Bruno",
    "Caputo",
    "Carbone",
    "Caruso",
    "Cattaneo",
    "Colonna",
    "Coppola",
    "Costa",
    "DAmico",
    "DeAngelis",
    "DeSantis",
    "DiMarco",
    "Donati",
    "Esposito",
    "Fabbri",
    "Farina",
    "Ferrara",
    "Ferraro",
    "Fiore",
    "Fontana",
    "Galli",
    "Gatti",
    "Gentile",
    "Giordano",
    "Grassi",
    "Grasso",
    "Greco",
    "Guerra",
    "Leone",
    "Lombardi",
    "Longo",
    "Mancini",
    "Marchetti",
    "Mariani",
    "Marini",
    "Marino",
    "Martinelli",
    "Martini",
    "Mazza",
    "Messina",
    "Montanari",
    "Monti",
    "Morelli",
    "Moretti",
    "Negri",
    "Orlando",
    "Pagano",
    "Palmieri",
    "Palumbo",
    "Parisi",
    "Pellegrini",
    "Piras",
    "Ricci",
    "Rinaldi",
    "Riva",
    "Rizzi",
    "Rizzo",
    "Romano",
    "Rossetti",
    "Ruggiero",
    "Russo",
    "Sala",
    "Sanna",
    "Santoro",
    "Serra",
    "Silvestri",
    "Sorrentino",
    "Testa",
    "Valentini",
    "Villa",
    "Vitale",
)
IT = "IT"


@dataclass(frozen=True)
class Machine:
    name: str
    ip: str


@dataclass(frozen=True)
class Person:
    user: str
    name: str
    department: str
    computer: Machine
    home_ip: str  # where they work from some days


@dataclass(frozen=True)
class Company:
    """`servers` by what they do: files, domain, backup, scanner, management, exposed, critical."""

    code: str
    domain: str
    city: str
    office_ip: str
    people: tuple[Person, ...]
    admins: tuple[Person, ...]
    servers: dict[str, Machine]
    supplier: str

    def upn(self, user: str) -> str:
        return f"{user}@{self.domain}"

    def admin_account(self, person: Person) -> str:
        """An administrator works with a second account of their own."""
        return f"adm.{person.user.split('.')[1]}"


def public_address(rng: Random) -> str:
    return f"{rng.choice((45, 91, 102, 185, 193))}.{rng.randrange(20, 250)}.{rng.randrange(1, 255)}.{rng.randrange(2, 250)}"


@lru_cache(maxsize=16)
def company(seed: int, o: engine.Organization) -> Company:
    rng = engine._rng(seed, o.code, "directory")  # noqa: SLF001 - same reproducible generator
    surnames = rng.sample(LAST, o.people)
    workstations = o.network.network_address + 256 * 20
    people = []
    for i, surname in enumerate(surnames):
        first = rng.choice(FIRST)
        computer = Machine(f"{o.code}-{'LAP' if rng.random() < 0.6 else 'WS'}-{1041 + i * 3}", str(workstations + 21 + i))
        department = IT if i < 3 else rng.choice(o.departments)
        people.append(
            Person(
                f"{first[0]}.{surname}".lower(),
                f"{first} {surname}",
                department,
                computer,
                f"{rng.choice((79, 82, 87, 151))}.{rng.randrange(10, 60)}.{rng.randrange(1, 255)}.{rng.randrange(2, 250)}",
            )
        )
    servers = {
        role: Machine(name, str(ipaddress.IPv4Address(o.network.network_address + 256 * 4 + 10 + n)))
        for n, (role, name) in enumerate(o.servers.items())
    }
    return Company(o.code, o.domain, o.city, o.office_ip, tuple(people), tuple(people[:3]), servers, o.supplier)
