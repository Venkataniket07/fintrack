# 1. New passwords are also checked online

## Context
FinTrack promised no network calls. A new password was checked against a short built-in list and a Bloom filter of
683,295 leaked passwords (`backend/data/weak_passwords.bloom`), a snapshot that gets older. The owner asked for the
check to use the internet when there is one, to stay current, and to keep the local list as the backup.

## Decision
`app/breach_online.py` asks Have I Been Pwned's range API when a password is set or changed, after the local rules pass.

- Only the first 5 characters of the password's SHA-1 are sent. The match against the returned hashes is made locally,
  and the request is padded, so neither the password nor its full hash leaves the machine. No identifier is sent.
- Standard library only, no new dependency: the packages for this are wrappers around the same single request.
- Any failure (no network, timeout, an error, an answer that is not a range, a redirect) means "could not check". The
  local rules decide, the network is left alone for 5 minutes, and setting a password never fails because of it.
- On by default (`FINTRACK_BREACH_CHECK=auto`); `off` never goes online. It is the only network call the app makes.
- A refusal from the online check says how many times the password has been seen in breaches.

## Consequences
- The README's "no network calls" is now "one network call", described where the password is set.
- The local filter stays, unchanged and not refreshed by the app: it is what judges a password when offline.
- A password is judged by a service the owner does not control; if it is down or blocked, the check degrades to the
  local list only. A machine that must never connect sets `FINTRACK_BREACH_CHECK=off`.
- Tests never reach the network: a fixture turns the check off, and the tests that use it replace the fetch.
