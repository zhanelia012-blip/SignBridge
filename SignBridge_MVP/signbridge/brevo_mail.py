"""SignBridge installer settings and TLS-only Brevo mail delivery for Windows."""
import base64
import ctypes
from ctypes import wintypes
from email.message import EmailMessage
import json
import os
from pathlib import Path
import re
import smtplib
import ssl
import tempfile

HOST = "smtp-relay.brevo.com"
PORT = 587
DEFAULT_FROM = os.environ.get("SIGNBRIDGE_BREVO_FROM", "")
DEFAULT_USER = os.environ.get("SIGNBRIDGE_BREVO_USER", "")


class MailError(ValueError):
    pass


def gmail(address):
    value = address.strip().lower()
    if len(value) > 254 or not re.fullmatch(r"[a-z0-9]+(?:\.[a-z0-9]+)*(?:\+[a-z0-9._-]+)?@(?:gmail|googlemail)\.com", value):
        raise MailError("Gmail адресін толық енгізіңіз. Мысалы, atym@gmail.com.")
    return value


def config_file():
    return Path(os.environ.get("LOCALAPPDATA", Path.home()/".local/share")) / "SignBridge" / "brevo.json"


def _read(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        if not isinstance(data, dict):
            raise ValueError
        return data
    except (OSError, ValueError):
        raise MailError("Пошта бапталмаған. Компьютер иесі setup_brevo_windows.bat файлын ашуы керек.") from None


def _sender(address):
    if not isinstance(address,str) or len(address)>254 or not re.fullmatch(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}",address):
        raise MailError("Brevo-да расталған жіберуші поштасын енгізіңіз.")
    return address


def _check(fields):
    if (fields.get("mode")!="smtp" or fields.get("host")!=HOST or fields.get("port")!=PORT
            or fields.get("security")!="starttls" or not fields.get("password_dpapi")):
        raise MailError("Brevo SMTP үшін 587 порты, STARTTLS және сақталған SMTP кілті қажет.")
    _sender(fields.get("sender"))
    if not re.fullmatch(r"[^\s@]+@smtp-brevo\.com",fields.get("username") or "",re.I):
        raise MailError("Brevo SMTP пайдаланушысының логинін тексеріңіз.")
    return fields


def _transport(configuration):
    if configuration.get("source") == "sproutspeak":
        return _check(_read(config_file().parent.parent / "SproutSpeak" / "mail-config.json"))
    if configuration.get("source") == "own":
        return _check(configuration)
    raise MailError("Brevo жіберушісін таңдаңыз.")


def status():
    config=_read(config_file())
    fields=_transport(config)
    return dict(source=config["source"], owner=gmail(config["owner"]), sender=fields["sender"], username=fields["username"])


def _protect(data, decrypt=False):
    if os.name!="nt":
        raise MailError("Жергілікті SMTP кілтін сақтау үшін Windows қажет.")
    class Blob(ctypes.Structure):
        _fields_=[("size",wintypes.DWORD),("ptr",ctypes.POINTER(ctypes.c_ubyte))]
    buffer=ctypes.create_string_buffer(data)
    src=Blob(len(data),ctypes.cast(buffer,ctypes.POINTER(ctypes.c_ubyte)))
    dst=Blob()
    lib=ctypes.WinDLL("crypt32",use_last_error=True)
    fn=lib.CryptUnprotectData if decrypt else lib.CryptProtectData
    fn.argtypes=[ctypes.POINTER(Blob),ctypes.c_void_p,ctypes.c_void_p,ctypes.c_void_p,ctypes.c_void_p,wintypes.DWORD,ctypes.POINTER(Blob)]
    fn.restype=wintypes.BOOL
    kernel=ctypes.WinDLL("kernel32",use_last_error=True)
    kernel.LocalFree.argtypes=[ctypes.c_void_p]
    kernel.LocalFree.restype=ctypes.c_void_p
    try:
        if not fn(ctypes.byref(src),None,None,None,None,1,ctypes.byref(dst)):
            raise MailError("SMTP кілті осы Windows пайдаланушысында ашылмады. Өз кілтіңізді қайта сақтаңыз.")
        return ctypes.string_at(dst.ptr,dst.size)
    finally:
        ctypes.memset(buffer,0,len(data))
        if dst.ptr:
            ctypes.memset(dst.ptr,0,dst.size)
            kernel.LocalFree(dst.ptr)


def configure(source, owner, sender="", username="", key=""):
    config={"source":source,"owner":gmail(owner)}
    if source=="own":
        if key:
            if len(key)>512 or not key.isascii() or any(c.isspace() for c in key):
                raise MailError("Brevo SMTP кілтін тексеріңіз.")
            encrypted=base64.b64encode(_protect(key.encode("ascii"))).decode("ascii")
        else:
            previous=_read(config_file()) if config_file().exists() else {}
            if previous.get("source")!="own" or previous.get("username")!=username.strip() or previous.get("sender")!=sender.strip():
                raise MailError("Осы компьютерге жасалған бөлек Brevo SMTP кілтін енгізіңіз.")
            encrypted=previous.get("password_dpapi","")
        config.update(mode="smtp",sender=sender.strip(),username=username.strip(),host=HOST,port=PORT,security="starttls",
                      password_dpapi=encrypted)
    _transport(config)
    path=config_file()
    path.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w",dir=path.parent,encoding="utf8",delete=False) as f:
        tmp=Path(f.name)
        json.dump(config,f)
    try:
        os.replace(tmp,path)
    finally:
        tmp.unlink(missing_ok=True)


def _smtp(code=None, recipient=None):
    fields=_transport(_read(config_file()))
    try:
        with smtplib.SMTP(HOST,PORT,timeout=12) as smtp:
            smtp.ehlo()
            smtp.starttls(context=ssl.create_default_context())
            smtp.ehlo()
            smtp.login(fields["username"], _protect(base64.b64decode(fields["password_dpapi"],validate=True),True).decode())
            if code is not None:
                msg=EmailMessage()
                msg["From"],msg["To"],msg["Subject"]=fields["sender"],recipient,"SignBridge — кіруді растау коды"
                msg.set_content(f"SignBridge қосымшасына кіру коды: {code}\n\nКод 10 минут жарамды. Оны ешкімге бермеңіз. "
                                "Егер кодты сұрамаған болсаңыз, бұл хатты елемеңіз.")
                if smtp.send_message(msg):
                    raise MailError("Brevo алушының адресін қабылдамады.")
    except MailError:
        raise
    except smtplib.SMTPAuthenticationError:
        raise MailError("Brevo кілтті қабылдамады. Жіберушінің SMTP баптауын тексеріңіз.") from None
    except (OSError,smtplib.SMTPException,ValueError):
        raise MailError("Brevo-мен байланыс орнамады немесе хат қабылданбады. Кейінірек қайталаңыз.") from None


def check_connection():
    """Check credentials without a recipient, a MAIL command or a message."""
    _smtp()


def send_code(recipient, code):
    if not re.fullmatch(r"[0-9]{6}",code):
        raise ValueError("Код алты цифрдан тұруы керек.")
    _smtp(code, gmail(recipient))
