import os, socket, smtplib, django
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "kamla_industries.settings")
django.setup()
from django.conf import settings as s

print("backend :", s.EMAIL_BACKEND)
print("host    :", getattr(s, "EMAIL_HOST", None), "port:", getattr(s, "EMAIL_PORT", None))
print("use_tls :", getattr(s, "EMAIL_USE_TLS", None), " use_ssl:", getattr(s, "EMAIL_USE_SSL", None))
print("user    :", s.EMAIL_HOST_USER, " password length:", len(s.EMAIL_HOST_PASSWORD))

for port in (587, 465):
    try:
        socket.create_connection(("smtp.gmail.com", port), timeout=10).close()
        print(port, "reachable")
    except Exception as e:
        print(port, "NOT reachable:", repr(e))

try:
    if s.EMAIL_PORT == 465:
        c = smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=20)
    else:
        c = smtplib.SMTP("smtp.gmail.com", 587, timeout=20)
    c.set_debuglevel(1)
    if s.EMAIL_PORT != 465:
        c.starttls()
    c.login(s.EMAIL_HOST_USER, s.EMAIL_HOST_PASSWORD)
    print("LOGIN OK")
    c.quit()
except Exception as e:
    print("FAILED:", repr(e))