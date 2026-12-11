"""The demo issuer: "OfferSeal Demo Labs (fictional)", served by the app itself.

The key comes from OFFERSEAL_DEMO_KEY (a PEM) when set, so printed demo QR codes keep working across
restarts. Without it a new key is made at start-up, which is fine for scanning off a screen.
"""

from __future__ import annotations

from dataclasses import dataclass

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from offerseal.proof import jws, keys
from offerseal.proof.college import PlacementFile
from offerseal.proof.company import HiringFile

KID = "demo-2026-12"
ORG = "OfferSeal Demo Labs (fictional)"
CLAIMS = {
    "jti": "DEMO-0001",
    "iat": 1796083200,  # 2026-12-01
    "doc": "offer",
    "name": "Ananya Rao",
    "role": "Software Engineering Intern",
    "start": "2027-01-11",
    "pay": "INR 25,000 per month",
}

LETTER = """OfferSeal Demo Labs (fictional)
This is a demonstration letter. The company and the person are made up.

Ref: DEMO-0001
Date: 1 December 2026

Dear Ananya Rao,

We are pleased to offer you the position of Software Engineering Intern at OfferSeal Demo Labs.
Your internship starts on 11 January 2027 and runs for six months.
You will receive a stipend of INR {pay} per month.

Your selection followed the technical interview held on 20 November 2026.
We never charge candidates any fee at any stage of hiring.
Please confirm your acceptance within 7 days by replying to careers@{domain}.

For questions, write to careers@{domain}.

Priya Menon
Head of People, OfferSeal Demo Labs (fictional)
"""


@dataclass(frozen=True)
class Demo:
    domain: str
    key: Ed25519PrivateKey

    @property
    def file(self) -> HiringFile:
        return HiringFile.model_validate(
            {
                "version": "0.1",
                "updated": "2026-12-01",
                "organisation": {"name": ORG, "careers_page": f"https://{self.domain}/demo"},
                "email_domains": [self.domain],
                "phone_numbers": [{"number": "+91 90000 00000", "channels": ["call", "whatsapp"]}],
                "agencies": [{"name": "Example Staffing (fictional)", "domain": "staffing.example"}],
                "job_portals": [],
                "never_charges_candidates": True,
                "keys": [keys.jwk_entry(self.key, KID, start="2026-12-01")],
            }
        )

    @property
    def college(self) -> PlacementFile:
        """The demo college's recruiter list, served at this domain's /.well-known/placements.json."""
        return PlacementFile.model_validate(
            {
                "version": "0.1",
                "updated": "2026-12-01",
                "college": "OfferSeal Demo College (fictional)",
                "contact": f"placements@{self.domain}",
                "recruiters": [
                    {
                        "name": ORG,
                        "aliases": ["OfferSeal Demo Labs"],
                        "domains": [self.domain],
                        "visited": "2026-11-20",
                        "roles": ["Software Engineering Intern"],
                    },
                    {
                        "name": "Quanta Analytics (fictional)",
                        "aliases": ["Quanta Analytics"],
                        "domains": ["quanta.example"],
                        "visited": "2026-09-03",
                        "roles": ["Research Intern", "Data Analyst Intern"],
                    },
                    {
                        "name": "Brightpath (fictional)",
                        "aliases": ["Brightpath"],
                        "domains": ["brightpath.example"],
                        "visited": "2026-10-14",
                        "roles": ["Graduate Trainee"],
                    },
                ],
            }
        )

    @property
    def code(self) -> str:
        return jws.sign({"iss": self.domain, **CLAIMS}, self.key, KID)

    def letter(self, edited: bool = False) -> str:
        return LETTER.format(pay="52,000" if edited else "25,000", domain=self.domain)


def make_demo(domain: str, pem: str | None) -> Demo:
    key = keys.load_private(pem.encode()) if pem else keys.new_key()
    return Demo(domain=domain, key=key)
