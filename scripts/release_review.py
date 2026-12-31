"""Signed review of a specific encoded movie. Private key belongs to an independent reviewer."""
import argparse
import base64
import hashlib
import json
import math
import os
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from story_review import specific


def canonical(obj):
    return json.dumps(obj,sort_keys=True,separators=(",",":"),allow_nan=False).encode()


def digest(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for data in iter(lambda:stream.read(2**20),b""):
            h.update(data)
    return h.hexdigest()


def load(path):
    return Path(path).read_text(encoding="utf-8-sig")


def validate(packet, notes):
    if not specific(notes.get("decision")):
        raise ValueError("Describe the release decision and remaining trade-offs")
    if notes.get("packet") != hashlib.sha256(canonical(packet)).hexdigest():
        raise ValueError("Review is for another edition")
    if notes.get("issues") != []:
        raise ValueError("Unresolved review issues")
    reviews = notes.get("chapters",{})
    if set(reviews) != set(packet["chapters"]):
        raise ValueError("Missing or unexpected chapter review")
    seen = set()
    for cid, ch in packet["chapters"].items():
        for area in AREAS:
            response = reviews[cid].get(area,{})
            text = response.get("observation","").strip().casefold()
            at = response.get("at")
            if (not specific(text) or len(text)<20 or text in seen or not isinstance(at,(int,float))
                    or not math.isfinite(at) or not ch["start"] <= at < ch["end"]):
                raise ValueError(f"{cid}: supply an original time-specific observation for {area}")
            seen.add(text)
    if set(notes.get("findings",{})) != set(packet["findings"]):
        raise ValueError("Address all flagged frames and mix notes")
    if any(not specific(t) for t in notes.get("findings",{}).values()):
        raise ValueError("Explain each accepted creative exception")


AREAS = ("story_retention","source_relevance","visual_mobile","motion_timing",
         "foley_ambience","speech_and_music","encoded_playback")


def template(packet):
    return dict(packet=hashlib.sha256(canonical(packet)).hexdigest(),decision="",issues=[],
                findings={k:"" for k in packet["findings"]},
                chapters={cid:{a:dict(at=None,observation="") for a in AREAS} for cid in packet["chapters"]})


def verify(packet, signed, public):
    if not isinstance(public,Ed25519PublicKey):
        raise ValueError("Expected a trusted Ed25519 reviewer key")
    try:
        public.verify(base64.b64decode(signed["signature"],validate=True),canonical(signed["notes"]))
    except InvalidSignature as exc:
        raise ValueError("Independent reviewer signature invalid") from exc
    validate(packet,signed["notes"])


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("action",choices=("init","sign"))
    p.add_argument("--key",type=Path,required=True,help="Private key held outside the production account")
    p.add_argument("--packet",type=Path)
    p.add_argument("--notes",type=Path)
    args=p.parse_args()
    if args.action=="init":
        key=Ed25519PrivateKey.generate()
        pub=args.key.with_suffix(".pub")
        if args.key.exists() or pub.exists() or pub==args.key:
            p.error("Choose new private and public key paths")
        with os.fdopen(os.open(args.key,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600),"wb") as f:
            f.write(key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,
                                      serialization.NoEncryption()))
        pub.write_bytes(key.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo))
        print(f"Share only the public key {pub}")
        return
    if not (args.packet and args.notes):
        p.error("Sign requires --packet and --notes after independent inspection")
    packet=json.loads(load(args.packet))
    notes=json.loads(load(args.notes))
    validate(packet,notes)
    for name, expected in packet["files"].items():
        path=(args.packet.parent/name).resolve()
        if not path.is_relative_to(args.packet.parent.resolve()) or digest(path)!=expected:
            raise ValueError("Review asset changed: "+name)
    key=serialization.load_pem_private_key(args.key.read_bytes(),password=None)
    signed=dict(notes=notes,signature=base64.b64encode(key.sign(canonical(notes))).decode())
    verify(packet,signed,key.public_key())
    args.packet.with_name("review.signed.json").write_text(json.dumps(signed,indent=2),encoding="utf8")


if __name__=="__main__":
    main()
