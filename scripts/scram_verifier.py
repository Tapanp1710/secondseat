"""Print a PostgreSQL SCRAM-SHA-256 verifier for a password read from an env file.

Lets us create database roles without the plaintext password ever leaving the
machine: Postgres stores and accepts the verifier directly.
Usage: python scripts/scram_verifier.py .secrets/local.env SS_API_PASSWORD
"""
import base64, hashlib, hmac, os, sys

def verifier(password: str, iterations: int = 4096) -> str:
    salt = os.urandom(16)
    salted = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, iterations)
    client_key = hmac.new(salted, b"Client Key", hashlib.sha256).digest()
    stored_key = hashlib.sha256(client_key).digest()
    server_key = hmac.new(salted, b"Server Key", hashlib.sha256).digest()
    b64 = lambda b: base64.b64encode(b).decode()
    return f"SCRAM-SHA-256${iterations}:{b64(salt)}${b64(stored_key)}:{b64(server_key)}"

if __name__ == "__main__":
    env = dict(l.strip().split("=", 1) for l in open(sys.argv[1]) if "=" in l)
    print(verifier(env[sys.argv[2]]))
