"""One-time passphrases for approving allocations."""
import hashlib
import hmac
import secrets

WORDS = ("monsoon teak mango river boat coconut paddy jackfruit lotus heron pepper cardamom "
         "ferry harbour lantern banyan kite tiger elephant peacock spice canal lagoon hill "
         "palm rubber tea coffee cashew ginger lily jasmine coral pearl drum anchor bridge "
         "cloud thunder rainbow orchid otter kingfisher hornbill mynah parrot falcon cobra "
         "sandal ivory saffron tamarind banana cotton silk copper bronze amber jade onyx").split()


def new_passphrase():
    return f"{secrets.choice(WORDS)}-{secrets.choice(WORDS)}-{secrets.randbelow(90) + 10}"


def digest(phrase, salt):
    return hashlib.sha256((salt + phrase.strip().lower()).encode()).hexdigest()


def make():
    phrase, salt = new_passphrase(), secrets.token_hex(8)
    return phrase, salt, digest(phrase, salt)


def check(phrase, salt, h):
    return hmac.compare_digest(digest(phrase or "", salt), h)
