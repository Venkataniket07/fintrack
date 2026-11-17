# backend/data

## weak_passwords.bloom
A Bloom filter of passwords from public breaches, read by `app/password_strength.py` when a new password is set. It holds
bits only, so the passwords themselves are not in the repository. 683,295 passwords of 12 or more characters (the shortest
a new password can be), normalised as `password_strength.normalise` does; about 1 in 100,000 other passwords is refused by
mistake. A password already set is never checked. It is the offline backup: when the computer is online, `app/breach_online.py`
also asks Have I Been Pwned (first 5 characters of the SHA-1 only), which is how a new password is checked against a
current list; this file stays as it was built.

Built from `Passwords/Common-Credentials/Pwdb_top-10000000.txt` of [SecLists](https://github.com/danielmiessler/SecLists)
(MIT licence, Copyright (c) 2018 Daniel Miessler), a list of the 10,000,000 most common passwords from public breaches.

To rebuild it (the app never downloads anything), save a list of one password per line and run, from `backend/`:

    python -m app.tools.build_password_filter PATH_TO_LIST

The same list always gives the same file. Check the size with `git diff --stat` before committing a new one.
