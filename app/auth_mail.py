"""SMTP delivery with an explicit, development-only capture mode."""
from email.message import EmailMessage
import os
from pathlib import Path
import smtplib
import ssl
import tempfile


def send_code(config, recipient, code, expiry):
    message = EmailMessage()
    message['Subject'] = 'Your Worship Manager sign-in code'
    message['From'] = config.get('AUTH_MAIL_FROM') or 'development@localhost'
    message['To'] = recipient
    message.set_content(f'Your sign-in code is: {code}\n\n'
                        f'It expires in {expiry // 60} minutes and can only be used once.\n'
                        'If you did not request this code, you can ignore this email.\n')
    if config['AUTH_MAIL_MODE'] == 'capture':
        if not config['AUTH_DEVELOPMENT']:
            raise RuntimeError('Email capture is available only in development')
        directory = Path(config['AUTH_CAPTURE_DIRECTORY'])
        directory.mkdir(parents=True, exist_ok=True)
        fd, filename = tempfile.mkstemp(prefix='otp-', suffix='.eml', dir=directory)
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            stream.write(message.as_string())
        return
    if config['AUTH_MAIL_MODE'] != 'smtp' or not config.get('AUTH_MAIL_FROM') or not config.get('AUTH_MAIL_PASSWORD'):
        raise RuntimeError('Email delivery is not configured')
    with smtplib.SMTP('smtp.gmail.com', 587, timeout=config['AUTH_MAIL_TIMEOUT']) as smtp:
        smtp.ehlo()
        smtp.starttls(context=ssl.create_default_context())
        smtp.ehlo()
        smtp.login(config['AUTH_MAIL_FROM'], config['AUTH_MAIL_PASSWORD'])
        smtp.send_message(message)
