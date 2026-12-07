"""One-time challenges for the local desktop terminal. Only verifiers reach SQLite."""
import hashlib
import hmac
import re
import secrets
import sqlite3
import time

from .brevo_mail import gmail


def _digest(code, salt):
    return hashlib.scrypt(code.encode("ascii"),salt=salt,n=16384,r=8,p=1,dklen=32)


class EmailCodes:
    def __init__(self, connection):
        self.db=connection
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS email_codes(
                ticket TEXT PRIMARY KEY, address TEXT NOT NULL, bucket TEXT NOT NULL,
                salt BLOB NOT NULL, verifier BLOB NOT NULL, issued INTEGER NOT NULL,
                state TEXT NOT NULL, failures INTEGER NOT NULL DEFAULT 0);
            CREATE INDEX IF NOT EXISTS email_code_rate ON email_codes(bucket, issued);
            CREATE TABLE IF NOT EXISTS email_profiles(
                id INTEGER PRIMARY KEY, address TEXT NOT NULL UNIQUE, local_key TEXT UNIQUE);
        """)

    def begin(self, address):
        address=gmail(address)
        bucket=address.split("@")[0].split("+")[0].replace(".","")
        now=int(time.time())
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            self.db.execute("DELETE FROM email_codes WHERE issued <= ?",(now-86400,))
            count,last=self.db.execute("SELECT count(*),max(issued) FROM email_codes WHERE bucket=? AND issued>?",
                                       (bucket,now-3600)).fetchone()
            if last is not None and now-last < 60:
                raise ValueError(f"Жаңа кодты {max(1,60-now+last)} секундтан кейін сұрата аласыз.")
            if count>=5 or self.db.execute("SELECT count(*) FROM email_codes WHERE issued>?",(now-3600,)).fetchone()[0]>=30:
                raise ValueError("Хат сұрату шегіне жеттіңіз. Кейінірек қайталаңыз.")
            ticket=secrets.token_urlsafe(32)
            code=f"{secrets.randbelow(1000000):06d}"
            salt=secrets.token_bytes(16)
            self.db.execute("UPDATE email_codes SET state='closed' WHERE bucket=? AND state IN ('pending','sent')",(bucket,))
            self.db.execute("INSERT INTO email_codes VALUES(?,?,?,?,?,?,'pending',0)",
                            (ticket,address,bucket,salt,_digest(code,salt),now))
        return ticket,code

    def delivered(self,ticket):
        with self.db:
            return self.db.execute("UPDATE email_codes SET state='sent' WHERE ticket=? AND state='pending' AND issued>?",
                                   (ticket,int(time.time())-600)).rowcount==1

    def cancel(self,ticket):
        if ticket:
            with self.db:
                self.db.execute("UPDATE email_codes SET state='closed' WHERE ticket=? AND state IN ('pending','sent')",(ticket,))

    def verify(self,ticket,code,registration=None):
        if not re.fullmatch(r"[0-9]{6}",code):
            raise ValueError("Хаттағы алты цифрды енгізіңіз.")
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            row=self.db.execute("SELECT address,salt,verifier,failures FROM email_codes "
                                "WHERE ticket=? AND state='sent' AND issued>?",(ticket,int(time.time())-600)).fetchone()
            if not row:
                raise ValueError("Бұл код жарамсыз. Жаңа код сұратыңыз.")
            address,salt,verifier,failures=row
            valid=hmac.compare_digest(_digest(code,salt),verifier)
            if not valid:
                self.db.execute("UPDATE email_codes SET failures=failures+1,state=? WHERE ticket=?",
                                ("closed" if failures>=4 else "sent",ticket))
            else:
                self.db.execute("INSERT INTO email_profiles(address) VALUES(?) ON CONFLICT(address) DO NOTHING",(address,))
                profile_id,key=self.db.execute("SELECT id,local_key FROM email_profiles WHERE address=?",(address,)).fetchone()
                if registration:
                    if key:
                        raise ValueError("Бұл Gmail тіркелген. Кіру бетінде Gmail кодымен кіріңіз.")
                    key,display,rsalt,ver,kind=registration
                    try:
                        self.db.execute("INSERT INTO local_accounts(name_key,display_name,salt,pin_hash,credential_kind) VALUES(?,?,?,?,?)",
                                        (key,display,rsalt,ver,kind))
                    except sqlite3.IntegrityError:
                        raise ValueError("Бұл логин тіркелген. Басқа логин таңдаңыз.") from None
                    self.db.execute("UPDATE email_profiles SET local_key=? WHERE address=?",(key,address))
                elif key:
                    display=self.db.execute("SELECT display_name FROM local_accounts WHERE name_key=?",(key,)).fetchone()[0]
                else:
                    display=f"Gmail · {address} · №{profile_id}"
                self.db.execute("UPDATE email_codes SET state='used' WHERE ticket=?",(ticket,))
        if not valid:
            raise ValueError("Код бес рет қате енгізілді. Жаңа код сұратыңыз." if failures>=4 else "Код сәйкес келмейді.")
        return display,address
